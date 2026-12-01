"""T-55 F4 (높음): 한 계정이 하나뿐인 무거운 계산 자리를 대부분 차지 (피해자 성공 23–76 %) — 이제 사용자마다 계산 시간
예산 (움직이는 10분에 90초; 넘으면 429 heavy_budget + retry_after), 예산 절반을 넘은 사용자는 줄에서 양보, 예산 안의
사용자는 15초까지 기다림, 화면은 429 busy·heavy_budget 를 retry_after 를 따라 3번까지 다시 보냄 (web/src/api/retry.ts).

시험은 시간을 줄인 설정 (예산 4초 / 30초 창, 공격자 요청 하나 = 1초 계산, 피해자 = 0.2초) 으로 같은 비율을 본다.
DSN 은 ``ANALYSIS03_TEST_DSN`` 에서만.
"""

from __future__ import annotations

import statistics
import threading
import time
import uuid

import pytest
from accounts_fixtures import API, build_env
from store_fixtures import migrated_schema, pg_dsn, pg_schema, store  # noqa: F401

import dataprep
from server.data import save_workspace, store_raw_snapshot, workspace_body
from server.middleware import HeavyBudget, HeavyGate

ATTACK_S = 1.0
VICTIM_S = 0.2


@pytest.fixture
def slow_env(store, monkeypatch):  # noqa: F811
    import server.app as app_mod
    from server.accounts.context import principal

    original = app_mod.load_snapshot

    def patched(st_, project_id, snapshot_id, cache=None, *a, **kw):
        p = principal()
        if p is not None:
            time.sleep(ATTACK_S if p.user.email.startswith("attacker") else VICTIM_S)
        return original(st_, project_id, snapshot_id, cache, *a, **kw)

    monkeypatch.setattr(app_mod, "load_snapshot", patched)
    env = build_env(store, account_kw={"heavy_global": 1, "heavy_budget_s": 4.0, "heavy_budget_window_s": 30.0,
                                       "heavy_wait_s": 15.0, "heavy_timeout_s": 20.0})
    yield env
    env.close()


def _project(client, st):
    pid = client.post(API + "/projects", json={"name": "p"}).json()["id"]
    info, _ = store_raw_snapshot(st, uuid.UUID(pid), dataprep.Dataset({"a": [1.0, 2.0, 3.0], "b": [2.0, 1.0, 3.0]}))
    ws = workspace_body(st, uuid.UUID(pid))
    ws["current_snapshot_id"] = str(info.id)
    save_workspace(st, uuid.UUID(pid), ws)
    return pid, str(info.id)


def _with_retry(call):
    """화면의 재시도 규칙 (web/src/api/retry.ts): 429 busy·heavy_budget 는 retry_after (≤ 60초) 뒤 다시, 모두 3번."""
    waited = 0.0
    for attempt in range(3):
        r = call()
        if r.status_code != 429 or r.json()["error"]["code"] not in ("busy", "heavy_budget") or attempt == 2:
            return r, waited
        after = min(60, max(1, int(r.json()["error"]["detail"].get("retry_after", 5))))
        time.sleep(after)
        waited += after
    return r, waited


def test_budget_unit():
    now = [0.0]
    b = HeavyBudget(10.0, 60.0, clock=lambda: now[0])
    for t, d in ((1, 3.0), (5, 4.0), (9, 4.0)):
        now[0] = t
        b.record("u", d)
    assert b.used("u") == 11.0 and b.over("u") and not b.under_half("u")
    assert b.retry_after("u") == 52  # 첫 기록(1초에 끝남)이 61초에 빠지면 8초 < 10
    now[0] = 61.5
    assert not b.over("u") and b.used("u") == 8.0
    now[0] = 200
    assert b.used("u") == 0.0 and b.under_half("u")


def test_gate_prefers_users_under_half_budget():
    """자리가 비면 예산 절반 아래인 사용자의 요청이 먼저 (줄에 먼저 선 사용자보다도)."""
    import asyncio

    gate = HeavyGate(1, 1, 5.0)
    heavy_users = {"hog"}
    gate.priority = lambda u: u not in heavy_users

    async def scenario():
        assert await gate.acquire("first")
        order = []

        async def want(u):
            ok = await gate.acquire(u)
            order.append(u)
            await asyncio.sleep(0.01)
            gate.release(u)
            return ok

        tasks = [asyncio.ensure_future(want("hog")), asyncio.ensure_future(want("victim"))]
        await asyncio.sleep(0.05)
        gate.release("first")
        await asyncio.gather(*tasks)
        return order

    assert asyncio.run(scenario()) == ["victim", "hog"]


def test_attacker_loops_victim_succeeds(slow_env, migrated_schema):  # noqa: F811
    env = slow_env
    attacker = env.register("attacker@example.org")
    victim = env.register("victim@example.org")
    ap, asid = _project(attacker, env.store)
    vp, vsid = _project(victim, env.store)
    stop = time.time() + 26
    att_codes: dict = {}
    lock = threading.Lock()
    a_clients = [attacker] + [env.client() for _ in range(3)]
    for c in a_clients[1:]:
        c.cookies.update(attacker.cookies)
    for c in a_clients:  # 공격자와 피해자는 다른 곳에서 (주소마다 분당 요청 한도는 이 시험의 대상이 아님)
        c.headers["cf-connecting-ip"] = "203.0.113.66"
    victim.headers["cf-connecting-ip"] = "198.51.100.20"

    def export_loop(c):
        while time.time() < stop:
            r = c.get(f"{API}/projects/{ap}/snapshots/{asid}/export.xlsx")
            key = r.status_code if r.status_code != 429 else r.json()["error"]["code"]
            with lock:
                att_codes[key] = att_codes.get(key, 0) + 1
            if r.status_code == 429:
                time.sleep(0.05)

    def change_loop(c):
        cur = asid
        n = 0
        while time.time() < stop:
            r = c.post(f"{API}/projects/{ap}/snapshots/{cur}/changes",
                       json={"operations": [{"op": "set_label", "params": {"column": "a", "label": f"L{n}"}}]})
            n += 1
            key = r.status_code if r.status_code != 429 else r.json()["error"]["code"]
            with lock:
                att_codes[key] = att_codes.get(key, 0) + 1
            if r.status_code == 201:
                cur = r.json()["snapshot_id"]
            else:
                time.sleep(0.05)

    threads = [threading.Thread(target=export_loop, args=(c,)) for c in a_clients[:3]]
    threads.append(threading.Thread(target=change_loop, args=(a_clients[3],)))
    for t in threads:
        t.start()
    time.sleep(1.0)
    results = []
    for _ in range(30):
        t0 = time.perf_counter()
        r, waited = _with_retry(lambda: victim.get(f"{API}/projects/{vp}/snapshots/{vsid}/rows"))
        results.append((r.status_code if r.status_code == 200 else r.json()["error"]["code"],
                        time.perf_counter() - t0, waited))
    for t in threads:
        t.join(30)
    ok = sum(1 for s, _d, _w in results if s == 200)
    lat = sorted(d for _s, d, _w in results)
    p95 = lat[int(0.95 * (len(lat) - 1))]
    print(f"\n[F4 measured] victim {ok}/30 succeeded (with client retry); latency median "
          f"{statistics.median(lat):.2f}s p95 {p95:.2f}s max {lat[-1]:.2f}s; attacker {att_codes}")
    assert ok >= 27, results
    assert att_codes.get("heavy_budget", 0) > 0  # 공격자는 예산에 걸림


def test_workspace_is_served_from_parent_cache_until_state_changes(store, migrated_schema):  # noqa: F811
    """F4: 프로젝트를 열 때의 GET …/workspace 는 상태 지문이 그대로면 부모 프로세스가 기억한 응답 (무거운 계산 없이).
    문서·스냅숏·작업이 바뀌면 지문이 바뀌어 다시 계산한다."""
    from test_t55_responses import _security

    env = build_env(store)
    try:
        u = env.register("ws@example.org")
        pid, sid = _project(u, env.store)
        url = f"{API}/projects/{pid}/workspace"
        first = u.get(url)
        assert first.status_code == 200
        sec = _security(env.app)
        hits0 = sec.workspace_hits
        again = u.get(url)
        assert again.status_code == 200 and again.json() == first.json() and sec.workspace_hits == hits0 + 1
        # 상태가 바뀜 (변경 → 새 스냅숏·변경 기록) → 다시 계산
        r = u.post(f"{API}/projects/{pid}/snapshots/{sid}/changes",
                   json={"operations": [{"op": "set_label", "params": {"column": "a", "label": "x"}}]})
        assert r.status_code == 201
        assert u.put(url, json={"current_snapshot_id": r.json()["snapshot_id"]}).status_code == 200
        third = u.get(url)
        assert sec.workspace_hits == hits0 + 1 and third.json()["current_snapshot_id"] == r.json()["snapshot_id"]
        # 다른 사용자는 이 기억을 쓸 수 없음 (사용자마다; 남의 프로젝트는 404)
        other = env.register("ws2@example.org")
        assert other.get(url).status_code == 404
    finally:
        env.close()
