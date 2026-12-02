"""T-56 N4 (중간): 올리고 지우기 되풀이 (초당 40 MB 의 일시적 DB 증가) — 사용자마다 하루 쓰기 예산 (업로드·스냅숏·
변경 기록·문서; 지운 자료도 셈) = 저장 한도 × 3, 넘으면 413 ``daily_write_quota`` (retry_after·reset_at), 내 계정에 표시.

DSN 은 ``ANALYSIS03_TEST_DSN`` 에서만.
"""

from __future__ import annotations

import os
import time
import uuid

import pytest
from accounts_fixtures import API, build_env
from server.settings import Quotas
from store.storage import WRITE_BUDGET_FACTOR, StoragePolicy
from store_fixtures import migrated_schema, pg_dsn, pg_schema, store  # noqa: F401

MIB = 1024 * 1024


@pytest.fixture
def small_env(store):  # noqa: F811
    e = build_env(store, account_kw={"quotas": Quotas(stored_bytes=2 * MIB)})
    yield e
    e.close()


def test_upload_delete_churn_stops_at_daily_write_budget(small_env):
    env = small_env
    u = env.register("churn@example.org")
    me = u.get(API + "/auth/me").json()
    assert me["daily_write_bytes"] == WRITE_BUDGET_FACTOR * 2 * MIB
    codes: dict = {}
    t0 = time.monotonic()
    last = None
    for i in range(20):
        rp = u.post(API + "/projects", json={"name": f"c{i}"})
        assert rp.status_code == 201, (i, rp.text, codes)
        pid = rp.json()["id"]
        content = b"a,b\n" + os.urandom(600_000).hex().encode()[:900_000] + b",1\n"  # 압축이 잘 안 되는 ~0.9 MB
        r = u.post(f"{API}/projects/{pid}/uploads", files={"file": ("c.csv", content, "text/csv")})
        codes[r.status_code] = codes.get(r.status_code, 0) + 1
        rd = u.request("DELETE", f"{API}/projects/{pid}", json={})
        assert rd.status_code == 200, rd.text
        if r.status_code == 413:
            last = r.json()["error"]
            if last["code"] == "daily_write_quota":
                break
    elapsed = time.monotonic() - t0
    assert last is not None and last["code"] == "daily_write_quota", (codes, last)
    d = last["detail"]
    assert d["limit_bytes"] == WRITE_BUDGET_FACTOR * 2 * MIB and 0 < d["retry_after"] <= 86400 and d["reset_at"]
    me = u.get(API + "/auth/me").json()
    written = me["usage"]["written_bytes_today"]
    assert me["usage"]["stored_bytes"] < 2 * MIB  # 모두 지웠음
    assert written <= me["daily_write_bytes"]
    # 다른 사용자는 영향 없음
    v = env.register("other@example.org")
    pid = v.post(API + "/projects", json={"name": "v"}).json()["id"]
    r = v.post(f"{API}/projects/{pid}/uploads", files={"file": ("v.csv", b"a,b\n1,2\n", "text/csv")})
    assert r.status_code in (201, 202), r.text
    print(f"\n[N4 measured] upload→delete churn: {codes} in {elapsed:.1f}s, stopped at {written / MIB:.2f} MiB written "
          f"(budget {me['daily_write_bytes'] / MIB:.0f} MiB = 3 × quota); retry_after {d['retry_after']} s")


def test_daily_write_budget_counts_docs_and_snapshots_and_moves(store, pg_dsn, migrated_schema):  # noqa: F811
    from store_fixtures import connect_raw

    u, _ = store.create_user("budget@example.org")
    u, _ = store.activate_user(u.id)
    store.set_storage_policy(StoragePolicy(MIB, 10 ** 12, 0, None))  # 한도 1 MiB → 하루 3 MiB
    import store as store_pkg

    n = 0
    with pytest.raises(store_pkg.QuotaExceeded) as e:
        for i in range(40):  # 문서 ~300 KB 를 넣고 프로젝트째 지우기 되풀이 (저장 한도에는 닿지 않음)
            q = store.create_project(f"d{i}", owner_id=u.id)
            store.put_doc(q.id, "measurement_draft", {"pad": os.urandom(150_000).hex()})
            store.delete_project(q.id)
            n += 1
    assert e.value.code == "daily_write_quota" and 8 <= n <= 11, (e.value.code, n)
    written = store.written_today(u.id)
    assert written <= 3 * MIB + 1024
    # 24시간 뒤 (조각을 옮김) 다시 쓸 수 있음
    with connect_raw(pg_dsn, migrated_schema) as conn:
        conn.execute("UPDATE rate_counter SET window_start = window_start - interval '25 hours' "
                     "WHERE key = %s", (f"write_day:{u.id}",))
    assert store.written_today(u.id) == 0
    q = store.create_project("q", owner_id=u.id)
    store.put_doc(q.id, "measurement_draft", {"x": 1})
    assert uuid.UUID(str(q.id))
