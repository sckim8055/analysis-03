"""T-56 N3 (중간): 큰 JSON 본문을 API 부모의 이벤트 루프에서 풂 (5 계정 → 다른 사용자 p50 1.5초, RSS +0.5 GB).

- light 경로의 JSON 본문 한도 64 KiB (문서 1 MiB 는 그대로지만 ``PUT docs/*`` 는 heavy — 하위 프로세스에서 풂).
- JSON 모양 한도 (pydantic 전에): 중첩 32 단계·원소 20,000 개 → 422 ``json_too_complex``.
- 사용자마다 처리 중 요청 본문 바이트 2 MiB (업로드 제외) → 넘으면 429 ``busy``.

DSN 은 ``ANALYSIS03_TEST_DSN`` 에서만. 메모리 1 GB 를 넘게 잡지 않는다.
"""

from __future__ import annotations

import json
import statistics
import subprocess
import sys
import time

import pytest
from accounts_fixtures import API, COOKIE, build_env
from server.middleware import (
    JSON_MAX_DEPTH,
    JSON_MAX_ELEMENTS,
    LIGHT_JSON_BYTES,
    LIGHT_JSON_MAX_ELEMENTS,
    USER_BODY_INFLIGHT_BYTES,
    json_shape_error,
)
from server.routeclass import is_heavy
from store_fixtures import migrated_schema, pg_dsn, pg_schema, store  # noqa: F401
from test_t53_security import _req, live_server
from test_t55_responses import _rss_mb, _security

KIB = 1024


@pytest.fixture
def env(store):  # noqa: F811
    e = build_env(store)
    yield e
    e.close()


def test_shape_guard_unit():
    assert json_shape_error(b'{"a": [1, 2, 3], "s": "[[[[,,,,\\"]]]"}') is None
    assert json_shape_error(("[" * JSON_MAX_DEPTH + "]" * JSON_MAX_DEPTH).encode()) is None
    assert json_shape_error(("[" * (JSON_MAX_DEPTH + 1) + "]" * (JSON_MAX_DEPTH + 1)).encode()) == "depth"
    assert json_shape_error(json.dumps(list(range(JSON_MAX_ELEMENTS - 10))).encode()) is None
    assert json_shape_error(json.dumps(list(range(JSON_MAX_ELEMENTS + 10))).encode()) == "elements"
    # 문자열 안의 괄호·쉼표는 세지 않음
    assert json_shape_error(json.dumps({"t": "[" * 5000 + "," * 50000}).encode()) is None
    t0 = time.perf_counter()
    json_shape_error(json.dumps([{"k": "v" * 40, "n": i} for i in range(6000)]).encode())
    assert time.perf_counter() - t0 < 0.2


def test_limits_on_routes(env):
    u = env.register("n3@example.org")
    pid = u.post(API + "/projects", json={"name": "p"}).json()["id"]
    assert LIGHT_JSON_BYTES == 64 * KIB and not is_heavy("PATCH", f"/api/v1/projects/{pid}")
    assert is_heavy("PUT", f"/api/v1/projects/{pid}/docs/measurement_draft")  # 문서 1 MiB 는 heavy 경로
    r = u.patch(f"{API}/projects/{pid}", json={"name": "x" * (65 * KIB)})
    assert r.status_code == 413
    deep: object = 1
    for _ in range(40):
        deep = [deep]
    r = u.patch(f"{API}/projects/{pid}", json={"name": "q", "x": deep})
    assert r.status_code == 422 and r.json()["error"]["code"] == "json_too_complex"
    assert r.json()["error"]["detail"]["reason"] == "depth"
    r = u.patch(f"{API}/projects/{pid}", json={"name": "q", "x": [0] * (LIGHT_JSON_MAX_ELEMENTS + 1)})
    assert r.status_code == 422 and r.json()["error"]["detail"]["reason"] == "elements"
    assert r.json()["error"]["detail"]["max_elements"] == LIGHT_JSON_MAX_ELEMENTS
    r = u.patch(f"{API}/projects/{pid}", json={"name": "보통 이름"})
    assert r.status_code == 200
    # 사용자마다 처리 중 본문 바이트: 다른 요청들이 이미 2 MiB 가까이 쥐고 있으면 429
    sec = _security(env.app)
    uid = u.get(API + "/auth/me").json()["id"]
    sec.user_body_bytes[uid] = USER_BODY_INFLIGHT_BYTES - 10
    r = u.patch(f"{API}/projects/{pid}", json={"name": "또 다른 이름"})
    assert r.status_code == 429 and r.json()["error"]["code"] == "busy"
    del sec.user_body_bytes[uid]
    assert u.patch(f"{API}/projects/{pid}", json={"name": "또 다른 이름"}).status_code == 200
    assert sec.user_body_bytes == {}


def _worst_body() -> bytes:
    """light 경로 한도(64 KiB)와 모양 한도 바로 아래의 가장 비싼 본문: 원소 ~1,900 개 (긴 문자열 포함) + 중첩 30 단계."""
    nest: object = 0
    for _ in range(30):
        nest = [nest]
    pad = ["\\u00e9" * 5] * 1_200 + [0] * 700
    body = json.dumps({"name": "n", "pad": pad, "nest": nest}, separators=(",", ":")).encode()
    body = body[:-1] + b',"s":"' + b"x" * (LIGHT_JSON_BYTES - len(body) - 8) + b'"}'
    assert len(body) <= LIGHT_JSON_BYTES and json_shape_error(body, LIGHT_JSON_MAX_ELEMENTS) is None, len(body)
    return body


_ATTACKER = r"""
import http.client, json, sys, threading, time
spec = json.loads(sys.stdin.read())
body = spec["body"].encode()
counts = {}
lock = threading.Lock()
end = time.monotonic() + spec["seconds"]
def hammer(i, t):
    while time.monotonic() < end:
        c = http.client.HTTPConnection("127.0.0.1", spec["port"], timeout=20)
        try:
            c.request("PATCH", spec["api"] + "/projects/" + spec["pids"][i], body=body,
                      headers={"Host": "a03.example.org", "cf-connecting-ip": "198.51.100.%d" % (i * 10 + t),
                               "X-Requested-With": "a03", "Content-Type": "application/json",
                               "Cookie": spec["cookie_name"] + "=" + spec["cookies"][i]})
            st = c.getresponse().status
        except OSError:
            st = -1
        finally:
            c.close()
        with lock:
            counts[st] = counts.get(st, 0) + 1
ths = [threading.Thread(target=hammer, args=(i, t)) for i in range(5) for t in range(8)]
for th in ths: th.start()
for th in ths: th.join()
print(json.dumps(counts))
"""


def test_five_accounts_eight_threads_worst_bodies_do_not_slow_others(env):
    attackers = [env.register(f"n3att{i}@example.org") for i in range(5)]
    victim = env.register("n3victim@example.org")
    pids = [a.post(API + "/projects", json={"name": "p"}).json()["id"] for a in attackers]
    cookies = [a.cookies.get(COOKIE) for a in attackers]
    vcookie = victim.cookies.get(COOKIE)
    body = _worst_body()
    with live_server(env.app) as port:
        base = [_req(port, "GET", API + "/projects", ip="203.0.113.9", cookie=vcookie)[2] for _ in range(20)]
        rss0 = _rss_mb()
        # 공격자는 다른 프로세스 (시험 프로세스의 GIL 을 공격자 스레드가 쓰지 않게 — 실제 서버와 같은 조건)
        spec = json.dumps({"port": port, "pids": pids, "cookies": cookies, "cookie_name": COOKIE,
                           "api": API, "body": body.decode(), "seconds": 6.0})
        proc = subprocess.Popen([sys.executable, "-I", "-c", _ATTACKER], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
        proc.stdin.write(spec)
        proc.stdin.close()
        time.sleep(1.0)
        lat = []
        peak = rss0
        for _ in range(60):
            s, _p, dt, _c = _req(port, "GET", API + "/projects", ip="203.0.113.9", cookie=vcookie)
            assert s == 200
            lat.append(dt)
            peak = max(peak, _rss_mb())
            time.sleep(0.05)
        out = proc.stdout.read()
        proc.wait(30)
    counts = json.loads(out.strip().splitlines()[-1])
    lat.sort()
    p50, p95 = statistics.median(lat), lat[int(0.95 * len(lat)) - 1]
    growth = peak - rss0
    print(f"\n[N3 measured] 5 accounts × 8 threads of {len(body)} B worst-case JSON → statuses {counts}; victim GET "
          f"/projects p50 {p50 * 1000:.0f} ms p95 {p95 * 1000:.0f} ms (idle p50 {statistics.median(base) * 1000:.0f} ms); "
          f"process RSS growth {growth:.0f} MiB")
    assert p95 < 0.6, p95  # 2코어 CI 에서 다른 시험과 같이 돌면 0.3 을 넘기도 함 (단독 측정 0.24~0.30)
    assert growth < 100, growth
