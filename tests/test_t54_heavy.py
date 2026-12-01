"""T-54 N2: 무거운 계산의 시간 초과와 쉬는 시간, 업로드 한도의 자료에서 무거운 끝점 시간.

1. HeavyGate: 한 번의 시간 초과로는 쉬지 않는다. 5분 안에 두 번째면 쉰다 (HEAVY_COOLDOWN_S). 창 밖의 앞선 초과는 세지 않는다.
2. 실제 요청: 첫 시간 초과 503 의 retry_after = 1 (쉬지 않음) — 바로 다음 요청은 받음. 두 번째 503 은 retry_after = 쉬는
   시간이고 문구가 그렇게 말한다. 쉬는 동안의 429 는 남은 시간(≤ 쉬는 시간)을 retry_after 와 Retry-After 로 알린다 (예전:
   문구·retry_after 가 5초인데 실제로는 30초).
3. 업로드 한도(계정 모드 기본 셀 500,000 · 행 25,000)의 자료에서 가장 무거운 끝점들이 HEAVY_TIMEOUT_S 의 절반(10초) 안에
   끝난다 (캐시를 비운 최악 — 하위 프로세스마다 캐시가 따로임). 전체 측정표는 docs/accounts.md.
"""

from __future__ import annotations

import random
import time
import uuid

import pytest
from accounts_fixtures import API, build_env
from server.middleware import HeavyGate
from server.settings import Quotas
from store_fixtures import migrated_schema, pg_dsn, pg_schema, store  # noqa: F401


def test_gate_cooldown_only_after_two_kills_in_window(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr("server.middleware.time.monotonic", lambda: now[0])
    gate = HeavyGate(1, 3, 0.0, cooldown_s=30.0, kills_for_cooldown=2, kill_window_s=300.0)
    assert gate.penalize("u") == 0.0 and gate.cooling("u") == 0.0  # 한 번: 쉬지 않음
    now[0] += 301  # 창 밖
    assert gate.penalize("u") == 0.0 and gate.cooling("u") == 0.0
    now[0] += 100
    assert gate.penalize("u") == 30.0  # 5분 안에 두 번째
    assert 29.9 < gate.cooling("u") <= 30.0
    now[0] += 31
    assert gate.cooling("u") == 0.0
    assert gate.penalize("u") == 0.0  # 쉬고 난 뒤에는 다시 처음부터
    assert gate.penalize("other") == 0.0  # 사용자마다 따로


@pytest.fixture
def slow_env(store, monkeypatch):  # noqa: F811
    import server.app as app_mod

    original = app_mod.load_snapshot

    def patched(st_, project_id, snapshot_id, cache=None, *a, **kw):
        from server.accounts.context import principal

        p = principal()
        if p is not None and p.user.email.startswith("slow"):
            time.sleep(2.5)
        return original(st_, project_id, snapshot_id, cache, *a, **kw)

    monkeypatch.setattr(app_mod, "load_snapshot", patched)
    env = build_env(store, account_kw={"heavy_timeout_s": 1.0, "heavy_wait_s": 3.0, "heavy_cooldown_s": 30.0})
    yield env
    env.close()


def _project_with_data(env, client, store):  # noqa: F811
    import dataprep
    from server.data import save_workspace, store_raw_snapshot, workspace_body

    pid = client.post(API + "/projects", json={"name": "p"}).json()["id"]
    info, _ = store_raw_snapshot(store, uuid.UUID(pid), dataprep.Dataset({"a": [1.0, 2.0], "b": [3.0, 4.0]}))
    ws = workspace_body(store, uuid.UUID(pid))
    ws["current_snapshot_id"] = str(info.id)
    save_workspace(store, uuid.UUID(pid), ws)
    return pid, str(info.id)


def test_single_timeout_does_not_cool_down_and_cooldown_text_is_honest(slow_env, migrated_schema):  # noqa: F811
    env = slow_env
    user = env.register("slow@example.org")
    pid, sid = _project_with_data(env, user, env.store)
    url = f"{API}/projects/{pid}/snapshots/{sid}/rows"
    r1 = user.get(url)
    assert r1.status_code == 503 and r1.json()["error"]["code"] == "heavy_timeout"
    assert r1.json()["error"]["detail"]["retry_after"] == 1 and r1.headers["retry-after"] == "1"
    assert "두 번" not in r1.json()["error"]["message"]
    time.sleep(2.0)  # 스레드에서 끝나지 않은 계산이 자리를 돌려줄 때까지 (하위 프로세스 묶음이면 바로 죽임)
    r2 = user.get(url)  # 쉬지 않으므로 받는다 → 다시 시간 초과 (5분 안에 두 번째)
    assert r2.status_code == 503 and r2.json()["error"]["code"] == "heavy_timeout"
    assert r2.json()["error"]["detail"]["retry_after"] == 30 and r2.headers["retry-after"] == "30"
    assert "30초" in r2.json()["error"]["message"]
    r3 = user.get(url)
    assert r3.status_code == 429
    err = r3.json()["error"]
    assert err["code"] == "busy" and err["detail"]["reason"] == "heavy_cooldown"
    assert 28 <= err["detail"]["retry_after"] <= 30 and r3.headers["retry-after"] == str(err["detail"]["retry_after"])
    assert f"{err['detail']['retry_after']}초" in err["message"]
    # 다른 사용자는 영향 없음
    other = env.register("fast@example.org")
    pid2, sid2 = _project_with_data(env, other, env.store)
    assert other.get(f"{API}/projects/{pid2}/snapshots/{sid2}/rows").status_code == 200


LIMIT_ROWS, LIMIT_COLS = 25_000, 20
HALF_TIMEOUT_S = 10.0


def test_quota_defaults_lowered_for_heavy_budget():
    q = Quotas()
    assert (q.upload_cells, q.upload_rows) == (500_000, 25_000)
    assert LIMIT_ROWS * LIMIT_COLS == q.upload_cells


def test_heaviest_endpoints_at_upload_limit_finish_within_half_timeout(store, migrated_schema):  # noqa: F811
    """25,000 × 20 (셀 한도) 에 열을 훑는 작업 299개 기록 (누적 한도 바로 아래) — 캐시를 비우고 잰다."""
    import dataprep
    import server.app as app_mod

    env = build_env(store)
    try:
        user = env.register("limit@example.org")
        pid = user.post(API + "/projects", json={"name": "p"}).json()["id"]
        rnd = random.Random(3)
        cols = {f"q{j}": [None if rnd.random() < 0.005 else float(rnd.randint(1, 5)) for _ in range(LIMIT_ROWS)]
                for j in range(LIMIT_COLS)}
        from server.data import store_raw_snapshot

        info, _ = store_raw_snapshot(store, uuid.UUID(pid), dataprep.Dataset(cols))
        sid = str(info.id)
        P = f"{API}/projects/{pid}/snapshots"
        ops = [{"op": "set_role", "params": {"column": c, "role": "item"}, "reason": "r"} for c in cols]
        ops += [{"op": "set_scale", "params": {"column": c, "scale_min": 1, "scale_max": 5}, "reason": "r"} for c in cols]
        scan = [{"op": "replace_values", "params": {"column": f"q{j % LIMIT_COLS}",
                                                     "mapping": [[None, 3]] if j < LIMIT_COLS else [[9, 8]]},
                 "reason": "r"} for j in range(app_mod.MAX_LOG_ROW_OPERATIONS - 1)]
        allops = ops + scan
        cache = env.app.fastapi.state.snapshot_cache
        times = {}

        def timed(label, fn):
            cache.clear()
            t0 = time.perf_counter()
            r = fn()
            times[label] = time.perf_counter() - t0
            assert r.status_code < 400, (label, r.status_code, r.text[:300])
            return r

        for i in range(0, len(allops), 200):
            r = timed(f"changes#{i // 200}", lambda i=i, s=sid: user.post(f"{P}/{s}/changes", json={
                "operator": "t", "operations": allops[i:i + 200]}))
            sid = r.json()["snapshot_id"]
        timed("snapshot", lambda: user.get(f"{P}/{sid}"))
        timed("impact", lambda: user.post(f"{P}/{sid}/changes/impact", json={"operator": "t", "operations": [
            {"op": "replace_values", "params": {"column": "q0", "mapping": [[5, 4]]}, "reason": "r"}]}))
        timed("export.xlsx", lambda: user.get(f"{P}/{sid}/export.xlsx"))
        timed("confirm", lambda: user.post(f"{P}/{sid}/confirm-sample", json={}))
        timed("workspace", lambda: user.get(f"{API}/projects/{pid}/workspace"))
        print({k: round(v, 2) for k, v in times.items()})
        slow = {k: round(v, 2) for k, v in times.items() if v >= HALF_TIMEOUT_S}
        assert not slow, f"한도의 자료에서 시간 한도의 절반을 넘음: {slow}"
    finally:
        env.close()


def test_analysis_variable_bound_in_accounts_mode():
    """T-54 (N2): 요청 안 변수 이름 수 (목록 안 문자열) — 300 개를 넘는 분석은 422 (계정 모드)."""
    from server.app import MAX_REQUEST_VARIABLES, _request_names

    req = {"type": "descriptives", "variables": [f"v{i}" for i in range(301)], "options": {"x": ["a", "v1"]}}
    assert len(_request_names(req)) == 302
    assert MAX_REQUEST_VARIABLES == 300
