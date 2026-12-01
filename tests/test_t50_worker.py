"""T-50 §4: 작업마다 하위 프로세스 (시간 한도·취소·비정상 종료) 와 사용자 사이 공정한 claim.

하위 프로세스는 spawn (Windows 와 같은 방식) 으로 띄운다. 저장소는 파일 키 저장소 (임시 폴더; 하위 프로세스도 같은 키를
읽음). Windows 에서는 이 시험을 돌려 보지 못했다 (보고서).
"""

from __future__ import annotations

import functools
import threading
import time
import uuid

import pytest
from store_fixtures import migrated_schema, pg_dsn, pg_schema  # noqa: F401
from t50_worker_helpers import handlers_for_tests, open_store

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


def _user(st, name: str):
    user, _ = st.create_user(f"{name}@example.org", password_hash=None, display_name=None, terms_version=TERMS)
    st.activate_user(user.id)
    return user


def _worker(st, **kw) -> IsolatedWorker:
    return IsolatedWorker(st, st.factory, handler_factory=handlers_for_tests, worker_id="w-test",
                          heartbeat_s=0.2, **kw)


def test_child_runs_job_and_reports_result(fstore):
    p = fstore.create_project("p")
    job = fstore.enqueue(p.id, "ingest", {"x": 1})
    w = _worker(fstore)
    done = w.run_once()
    assert done.id == job.id and done.status == "done"
    import os

    assert done.result["pid"] != os.getpid()  # 다른 프로세스에서 실행됨
    assert w.run_once() is None


def test_timeout_kills_child_and_worker_survives(fstore):
    p = fstore.create_project("p")
    slow = fstore.enqueue(p.id, "analysis", {"sleep": 60})
    quick = fstore.enqueue(p.id, "ingest", {})
    w = _worker(fstore, timeouts={"analysis": 2.0})
    assert w.run_once().id == quick.id  # T-52: 업로드 읽기(ingest)를 먼저 가져온다
    t0 = time.monotonic()
    out = w.run_once()
    assert time.monotonic() - t0 < 20
    assert out.id == slow.id and out.status == "failed" and out.error["code"] == "job_timeout"
    assert out.error["detail"] == {"timeout_s": 2.0}
    assert w.run_once() is None  # 워커는 계속 돈다


def test_cancel_kills_child(fstore):
    p = fstore.create_project("p")
    job = fstore.enqueue(p.id, "analysis", {"sleep": 60})
    w = _worker(fstore, timeouts={"analysis": 60.0})
    result = {}
    t = threading.Thread(target=lambda: result.setdefault("job", w.run_once()))
    t.start()
    for _ in range(200):
        if fstore.get_job(job.id).progress == 1:
            break
        time.sleep(0.05)
    assert fstore.get_job(job.id).progress == 1  # 진행 상황이 부모를 거쳐 기록됨
    fstore.request_cancel(job.id)
    t.join(20)
    assert not t.is_alive() and result["job"].status == "cancelled"


def test_child_crash_and_exception_are_recorded_without_data(fstore):
    p = fstore.create_project("p")
    crash = fstore.enqueue(p.id, "crash", {})
    boom = fstore.enqueue(p.id, "boom", {})
    w = _worker(fstore)
    out = w.run_once()
    assert out.id == crash.id and out.status == "failed" and out.error["code"] == "job_crashed"
    out = w.run_once()
    assert out.id == boom.id and out.status == "failed" and "secret-cell-value" not in str(out.error)
    assert out.error.get("incident_id")


def test_fair_claim_round_robin_across_three_users(fstore):
    users = [_user(fstore, n) for n in ("ua", "ub", "uc")]
    order = {}
    for u in users:  # A 의 작업 셋을 먼저 다 넣고, 다음 B, 다음 C
        p = fstore.create_project("p", owner_id=u.id)
        for i in range(3):
            j = fstore.enqueue(p.id, "ingest", {"i": i})
            order[j.id] = u.id
    seen = []
    for _ in range(9):
        j = fstore.claim("w1", max_running_per_owner=1)
        seen.append(order[j.id])
        fstore.finish(j.id, "w1", result={})
    ids = [u.id for u in users]
    assert seen == ids * 3  # 돌아가며 (가장 오래된 것 먼저였다면 A,A,A,B,…)
    assert fstore.claim("w1") is None


def test_claim_respects_running_limit_per_user(fstore):
    a, b = _user(fstore, "ra"), _user(fstore, "rb")
    pa = fstore.create_project("p", owner_id=a.id)
    pb = fstore.create_project("p", owner_id=b.id)
    for _ in range(3):
        fstore.enqueue(pa.id, "ingest", {})
    fstore.enqueue(pb.id, "ingest", {})
    j1 = fstore.claim("w1", max_running_per_owner=1)
    j2 = fstore.claim("w2", max_running_per_owner=1)
    assert {j1.project_id, j2.project_id} == {pa.id, pb.id}
    assert fstore.claim("w3", max_running_per_owner=1) is None  # A 는 이미 하나 실행 중, B 는 대기 없음
    fstore.set_quota_overrides(a.id, {"jobs_running": 2})
    assert fstore.claim("w3", max_running_per_owner=1).project_id == pa.id  # 관리자 재정의
    # 동시 claim 도 한도를 넘지 않는다
    c = _user(fstore, "rc")
    pc = fstore.create_project("p", owner_id=c.id)
    for _ in range(6):
        fstore.enqueue(pc.id, "ingest", {})
    got = []
    ts = [threading.Thread(target=lambda k=k: got.append(fstore.claim(f"x{k}", max_running_per_owner=1)))
          for k in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sum(1 for g in got if g is not None and g.project_id == pc.id) == 1


def test_enqueue_limits(fstore):
    u = _user(fstore, "lim")
    p = fstore.create_project("p", owner_id=u.id)
    limits = store_pkg.JobLimits(u.id, max_active=2, max_per_day=3, max_queue=100)
    fstore.enqueue(p.id, "analysis", {}, limits=limits)
    fstore.enqueue(p.id, "analysis", {}, limits=limits)
    with pytest.raises(store_pkg.QuotaExceeded) as e:
        fstore.enqueue(p.id, "analysis", {}, limits=limits)
    assert e.value.code == "job_quota"
    for j in fstore.list_jobs(p.id):
        fstore.request_cancel(j.id)
    fstore.enqueue(p.id, "analysis", {}, limits=limits)
    with pytest.raises(store_pkg.QuotaExceeded) as e:
        fstore.enqueue(p.id, "analysis", {}, limits=limits)
    assert e.value.code == "job_day_quota"
    other = _user(fstore, "lim2")
    with pytest.raises(store_pkg.NotFound):  # 다른 사용자의 한도로 남의 프로젝트에 넣을 수 없음
        fstore.enqueue(p.id, "ingest", {}, limits=store_pkg.JobLimits(other.id, 5, 5, 100))
    q = _user(fstore, "lim3")
    pq = fstore.create_project("p", owner_id=q.id)
    # T-52: 사이트 대기열 길이는 받아들이는 규칙이 아니다 — 넘어도 넣고, 관리자 알림 (한 시간에 한 번)만
    fstore.enqueue(pq.id, "ingest", {}, limits=store_pkg.JobLimits(q.id, 5, 5, max_queue=0))
    fstore.enqueue(pq.id, "analysis", {}, limits=store_pkg.JobLimits(q.id, 5, 5, max_queue=0))
    assert [e.action for e in fstore.list_security_audit(50)].count("alert.queue_length") == 1
    assert uuid.UUID(str(p.id))
