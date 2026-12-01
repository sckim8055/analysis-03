"""F10 (C2): 작업 한도와 계획 실행.

- 기본 한도: 사용자마다 실행 중 1 (그대로), 대기(queued) 300. 사이트 대기열은 그보다 크다.
- 대기 작업 수만 사용자 한도로 센다 (실행 중 작업은 jobs_running 이 claim 에서 따로 막음).
- ``Store.enqueue_many``: 한 트랜잭션에서 모두 넣거나 하나도 넣지 않는다; 이미 대기·실행 중인 실행은 그 작업을 쓴다.
- 계획 실행 (``POST P/plan/run``): 한도를 넘으면 429 ``job_quota`` (detail: limit, queued, requested) 이고 작업이 하나도
  생기지 않는다. 기본 한도에서는 계획 전체가 한꺼번에 들어간다.
- 사용자 사이 공정: 한 사용자가 수십 개를 넣어도 다른 사용자의 작업이 먼저 실행된다.

DSN 은 ``ANALYSIS03_TEST_DSN`` 에서만 (없으면 건너뜀). 이메일은 example.org.
"""

from __future__ import annotations

import uuid

import pytest
from accounts_fixtures import API, build_env
from server_fixtures import S1_SAV, ingest_worker
from store_fixtures import migrated_schema, pg_dsn, pg_schema, store  # noqa: F401
from t54_helpers import upload_and_wait
from test_planner_server import GRAPH7
from test_server_e2e import MAPPING_VARS

import store as store_pkg
from server.settings import AccountSettings, Quotas

SAMPLE = "c" * 64


def test_default_job_quotas():
    q = Quotas()
    assert q.jobs_running == 1 and q.jobs_active == 120 and q.ingest_queued == 3  # T-52: 300 → 120, ingest 따로
    fields = AccountSettings.__dataclass_fields__
    assert fields["max_queue"].default > q.jobs_active  # 사이트 대기열이 한 사용자의 계획을 막지 않음


def _user(st, tag: str):
    u, _ = st.create_user(f"{tag}-{uuid.uuid4().hex[:6]}@example.org", password_hash=None, display_name=None,
                          terms_version="0123456789abcdef")
    return u


def _runs(st, pid, n: int, tag: str = "r") -> list:
    return [st.get_or_create_run(pid, SAMPLE, {"analysis": f"{tag}{i}"}, "0.1.0")[0] for i in range(n)]


def test_enqueue_many_is_all_or_nothing(store):  # noqa: F811
    u = _user(store, "many")
    p = store.create_project("p", owner_id=u.id)
    limits = store_pkg.JobLimits(u.id, max_active=5, max_per_day=100, max_queue=1000)
    runs = _runs(store, p.id, 6)
    items = [({"run_id": str(r.id)}, r.id) for r in runs]
    with pytest.raises(store_pkg.QuotaExceeded) as e:
        store.enqueue_many(p.id, "analysis", items, limits=limits)
    assert e.value.code == "job_quota" and e.value.detail == {"limit": 5, "queued": 0, "requested": 6}
    assert store.list_jobs(p.id) == []  # 하나도 넣지 않음
    assert store.user_usage(u.id)["jobs_today"] == 0  # 오늘 작업 수도 세지 않음
    got = store.enqueue_many(p.id, "analysis", items[:5], limits=limits)
    assert list(got) == [r.id for r in runs[:5]] and all(j.status == "queued" for j in got.values())
    # 같은 실행을 다시: 새 작업 없이 같은 작업 (한도에도 걸리지 않음)
    again = store.enqueue_many(p.id, "analysis", items[:5], limits=limits)
    assert {k: j.id for k, j in again.items()} == {k: j.id for k, j in got.items()}
    assert len(store.list_jobs(p.id)) == 5
    with pytest.raises(store_pkg.QuotaExceeded):
        store.enqueue_many(p.id, "analysis", items, limits=limits)  # 새로 하나 = 6 > 5
    assert len(store.list_jobs(p.id)) == 5
    with pytest.raises(store_pkg.InvalidArgument):
        store.enqueue_many(p.id, "analysis", [items[0], items[0]])
    other = _user(store, "other")
    with pytest.raises(store_pkg.NotFound):  # 남의 한도로 남의 프로젝트에 넣을 수 없음
        store.enqueue_many(p.id, "analysis", items[5:], limits=store_pkg.JobLimits(other.id, 10, 10, 1000))


def test_running_jobs_do_not_count_against_queue_quota(store):  # noqa: F811
    u = _user(store, "run")
    p = store.create_project("p", owner_id=u.id)
    limits = store_pkg.JobLimits(u.id, max_active=2, max_per_day=100, max_queue=1000)
    store.enqueue(p.id, "analysis", {}, limits=limits)
    store.enqueue(p.id, "analysis", {}, limits=limits)
    with pytest.raises(store_pkg.QuotaExceeded) as e:
        store.enqueue(p.id, "analysis", {}, limits=limits)
    assert e.value.detail == {"limit": 2, "queued": 2, "requested": 1}
    assert store.claim("w1", max_running_per_owner=1) is not None  # 하나가 실행 중으로
    usage = store.user_usage(u.id)
    assert (usage["jobs_queued"], usage["jobs_running"], usage["jobs_active"]) == (1, 1, 2)
    store.enqueue(p.id, "analysis", {}, limits=limits)  # 대기 1 + 1 ≤ 2
    assert store.claim("w2", max_running_per_owner=1) is None  # 실행 중 1 은 그대로 (사용자마다)


def test_fairness_with_large_plan(store):  # noqa: F811
    """한 사용자가 40개를 넣은 뒤 다른 사용자가 1개를 넣어도, 그 작업이 앞 사용자의 나머지보다 먼저 실행된다."""
    a, b = _user(store, "fa"), _user(store, "fb")
    pa, pb = store.create_project("a", owner_id=a.id), store.create_project("b", owner_id=b.id)
    la = store_pkg.JobLimits(a.id, 300, 500, 3000)
    store.enqueue_many(pa.id, "analysis", [({"run_id": str(r.id)}, r.id) for r in _runs(store, pa.id, 40)], limits=la)
    jb = store.enqueue(pb.id, "analysis", {}, limits=store_pkg.JobLimits(b.id, 300, 500, 3000))
    first = store.claim("w1", max_running_per_owner=2)
    second = store.claim("w2", max_running_per_owner=2)
    assert first.project_id == pa.id  # 먼저 넣은 사용자 하나
    assert second.id == jb.id  # 그다음은 다른 사용자 (a 의 나머지 39 개보다 먼저)


def _ok(resp, status=200):
    assert resp.status_code == status, (resp.status_code, resp.text[:2000])
    return resp.json()


def _plan_project(client) -> tuple[str, str]:
    """S1 업로드 → 역할 → 표본 확정 → 매핑 → 모형 7 → 가설 → 계획 (test_planner_server 와 같은 단계)."""
    pid = _ok(client.post(f"{API}/projects", json={"name": "F10 계획"}), 201)["id"]
    up = _ok(upload_and_wait(client, pid, "s1.sav", S1_SAV.read_bytes()))  # T-54: 계정 모드 업로드는 202 → GET 로 기다림
    ops = []
    for name, sug in up["structure"]["suggested_roles"].items():
        if sug["role"] != "other":
            ops.append({"op": "set_role", "params": {"column": name, "role": sug["role"]}})
        if sug["role"] == "item":
            ops.append({"op": "set_scale", "params": {"column": name, "scale_min": sug["scale_min"],
                                                      "scale_max": sug["scale_max"]}})
    sid = _ok(client.post(f"{API}/projects/{pid}/snapshots/{up['snapshot']['id']}/changes",
                          json={"operations": ops}), 201)["snapshot_id"]
    assert _ok(client.post(f"{API}/projects/{pid}/snapshots/{sid}/confirm-sample", json={}))["confirmed"]
    mapping = {"sample_snapshot_id": sid, "variables": [
        {"name": n, "type": t, "sub_factors": [{"name": n, "items": [{"name": i, "reverse": i in rev} for i in items]}]}
        for n, t, items, rev in MAPPING_VARS]}
    _ok(client.put(f"{API}/projects/{pid}/docs/mapping", json={"body": mapping}))
    _ok(client.put(f"{API}/projects/{pid}/docs/model", json={"body": GRAPH7}))
    hl = _ok(client.post(f"{API}/projects/{pid}/model/hypotheses", json={"graph": GRAPH7}))["hypotheses"]
    _ok(client.put(f"{API}/projects/{pid}/docs/hypotheses", json={"body": {"hypotheses": hl}}))
    _ok(client.post(f"{API}/projects/{pid}/plan", json={"settings": {"boot": 1000}}))
    return pid, sid


@pytest.mark.parametrize("jobs_active", [5, None])
def test_plan_run_enqueues_atomically(store, migrated_schema, jobs_active):  # noqa: F811
    quotas = Quotas() if jobs_active is None else Quotas(jobs_active=jobs_active)
    env = build_env(store, account_kw={"quotas": quotas})
    try:
        c = env.register("planner@example.org")
        with ingest_worker(store):
            pid, sid = _plan_project(c)
        plan = _ok(c.get(f"{API}/projects/{pid}/plan"))["body"]
        n = len(plan["analyses"])
        assert n > 5  # 계획 하나가 작은 한도보다 많은 분석을 넣는다
        r = c.post(f"{API}/projects/{pid}/plan/run", json={"sample_snapshot_id": sid, "which": "all"})
        jobs = [j for j in store.list_jobs(uuid.UUID(pid)) if j.kind != "ingest"]
        if jobs_active is not None:
            assert r.status_code == 429, r.text
            err = r.json()["error"]
            assert err["code"] == "job_quota" and err["detail"] == {"limit": 5, "queued": 0, "requested": n}
            assert "아무 작업도 넣지 않았습니다" in err["message"]
            assert jobs == []  # 일부만 들어가지 않음
            assert _ok(c.get(f"{API}/auth/me"))["usage"]["jobs_today"] == 0  # T-52: 업로드 읽기는 따로 셈
        else:
            body = _ok(r, 202)
            assert len(body["analyses"]) == n and all(v["job_id"] for v in body["analyses"].values())
            assert len(jobs) == n and {j.status for j in jobs} == {"queued"}
            me = _ok(c.get(f"{API}/auth/me"))
            # T-52: 기본 120, 새 계정(확인 24시간 안)은 40
            assert me["usage"]["jobs_queued"] == n and me["quotas"]["jobs_active"] == 40
            again = _ok(c.post(f"{API}/projects/{pid}/plan/run", json={"sample_snapshot_id": sid, "which": "all"}), 202)
            assert {k: v["job_id"] for k, v in again["analyses"].items()} == \
                {k: v["job_id"] for k, v in body["analyses"].items()}  # 다시 눌러도 새 작업 없음
    finally:
        env.close()
