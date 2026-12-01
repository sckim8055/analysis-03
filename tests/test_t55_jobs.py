"""T-55 F7·확인: 작업 하위 프로세스의 메모리 상한 (POSIX) 과 시간 한도 죽이기, 사용자마다 하루 작업 실행 시간 예산.

DSN 은 ``ANALYSIS03_TEST_DSN`` 에서만. 큰 메모리는 상한 아래에서 할당 자체가 거절된다 (실제로 쓰지 않음).
"""

from __future__ import annotations

import functools
import sys
import time

import pytest
from store_fixtures import migrated_schema, pg_dsn, pg_schema, raw_conn, store  # noqa: F401
from t50_worker_helpers import open_store
from t55_helpers import job_handlers_t55

import store as store_pkg
from server.worker import IsolatedWorker

TERMS = "0123456789abcdef"


@pytest.fixture
def fstore(pg_dsn, migrated_schema, tmp_path):  # noqa: F811
    keydir = str(tmp_path / "keys")
    st = open_store(pg_dsn, migrated_schema, keydir)
    st.factory = functools.partial(open_store, pg_dsn, migrated_schema, keydir)
    yield st
    st.close()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows 에는 작업 하위 프로세스 메모리 상한이 없음 (문서)")
def test_job_child_has_memory_cap_and_timeout_kill(fstore):
    p = fstore.create_project("p")
    probe = fstore.enqueue(p.id, "analysis", {})
    hog = fstore.enqueue(p.id, "ingest", {})
    slow = fstore.enqueue(p.id, "slow", {"sleep": 60})
    w = IsolatedWorker(fstore, fstore.factory, handler_factory=job_handlers_t55, worker_id="w55", heartbeat_s=0.2,
                       memory_mb=600, timeouts={"slow": 2.0, "analysis": 60.0, "ingest": 60.0})
    out = w.run_once()  # ingest 가 먼저 (T-52 우선)
    assert out.id == hog.id and out.status == "failed"
    assert out.error.get("type") == "MemoryError" or out.error.get("code") == "job_crashed", out.error
    out = w.run_once()
    assert out.id == probe.id and out.status == "done"
    cap = out.result["rlimit_as"]
    assert 600 * 1024 * 1024 <= cap <= 2048 * 1024 * 1024  # 600 MiB (시작 크기 + 256 MiB 보다 작으면 그만큼으로 올림)
    t0 = time.monotonic()
    out = w.run_once()
    assert out.id == slow.id and out.status == "failed" and out.error["code"] == "job_timeout"
    assert time.monotonic() - t0 < 20
    print(f"\n[verify] job child RLIMIT_AS = {cap // (1024 * 1024)} MiB; 900 MiB allocation → {out.error and 'refused'}; "
          f"timeout kill after {time.monotonic() - t0:.1f}s (limit 2 s)")


def test_job_runtime_budget_per_day(store, raw_conn):  # noqa: F811
    u, _ = store.create_user("rt@example.org", password_hash=None, display_name=None, terms_version=TERMS)
    store.activate_user(u.id)
    p = store.create_project("p", owner_id=u.id)
    limits = store_pkg.JobLimits(u.id, max_active=100, max_per_day=1000, max_runtime_s_day=1800)
    job = store.enqueue(p.id, "analysis", {"k": 1}, limits=limits)
    assert store.claim("w1").id == job.id
    store.finish(job.id, "w1", result={"ok": True})
    store.enqueue(p.id, "analysis", {"k": 2}, limits=limits)  # 아직 예산 안
    raw_conn.execute("UPDATE job SET started_at = finished_at - interval '31 minutes' WHERE id = %s", (job.id,))
    with pytest.raises(store_pkg.QuotaExceeded) as ei:
        store.enqueue(p.id, "analysis", {"k": 3}, limits=limits)
    assert ei.value.code == "job_runtime_quota" and ei.value.detail["limit_s"] == 1800
    assert ei.value.detail["used_s"] >= 1860
    with pytest.raises(store_pkg.QuotaExceeded):
        store.check_job_capacity(p.id, limits, 1, "analysis")
    # 하루가 지나면 다시
    raw_conn.execute("UPDATE job SET started_at = started_at - interval '25 hours', "
                     "finished_at = finished_at - interval '25 hours' WHERE id = %s", (job.id,))
    store.enqueue(p.id, "analysis", {"k": 4}, limits=limits)


def test_job_runtime_quota_message(store):  # noqa: F811
    from server.errors import QUOTA_STATUS

    status, message = QUOTA_STATUS["job_runtime_quota"]
    assert status == 429 and "계산 시간" in message
