"""T-55 F2 (심각): 큰 응답을 읽지 않는 클라이언트가 API 부모 프로세스 메모리에 응답을 통째로 붙잡음 (연결마다 ≈42 MB,
보내기 시간 한도 없음; profile 응답 44 MB) — 이제 JSON 응답 8 MiB 한도, profile 상위 50개·쪽 나누기, 응답은 64 KiB 조각으로
흐름 제어를 따라 보내고 (무거운 계산의 큰 본문은 암호화한 임시 파일에서), 보내기 시간 한도 뒤 닫음, 처리 중 수는 다 보낼
때까지, 사용자마다 동시 내려받기 2.

DSN 은 ``ANALYSIS03_TEST_DSN`` 에서만. 메모리 1 GB 를 넘게 잡지 않는다.
"""

from __future__ import annotations

import functools
import gc
import json
import os
import socket
import time
import uuid

import pytest
from accounts_fixtures import API, build_env, make_settings
from store_fixtures import migrated_schema, pg_dsn, pg_schema, store  # noqa: F401
from test_t53_security import HOST, live_server

import dataprep
from server.data import save_workspace, store_raw_snapshot, workspace_body
from server.heavy import read_spool, write_spool
from server.middleware import MAX_JSON_RESPONSE_BYTES, ResponseCap, SecurityMiddleware

MIB = 1024 * 1024


def _rss_mb() -> float:
    with open("/proc/self/status", encoding="ascii") as fh:
        for line in fh:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    return 0.0


def _security(app) -> SecurityMiddleware:
    node = getattr(app, "app", app)
    node = getattr(node, "middleware_stack", None) or node
    for _ in range(30):
        if isinstance(node, SecurityMiddleware):
            return node
        node = getattr(node, "app", None)
        if node is None:
            break
    raise AssertionError("SecurityMiddleware 를 찾지 못함")


def _project(client, st, data):
    pid = client.post(API + "/projects", json={"name": "p"}).json()["id"]
    info, _ = store_raw_snapshot(st, uuid.UUID(pid), dataprep.Dataset(data))
    ws = workspace_body(st, uuid.UUID(pid))
    ws["current_snapshot_id"] = str(info.id)
    save_workspace(st, uuid.UUID(pid), ws)
    return pid, str(info.id)


# ---------------------------------------------------------------------------
# profile: 상위 50 개 + truncated, 쪽 최대 50 열
# ---------------------------------------------------------------------------


@pytest.fixture
def env(store):  # noqa: F811
    e = build_env(store)
    yield e
    e.close()


def test_profile_top_k_and_page_limit(env, migrated_schema):  # noqa: F811
    u = env.register("prof@example.org")
    n = 3000
    data = {"id": [float(i) for i in range(n)], "few": [float(i % 3 + 1) for i in range(n)]}
    data.update({f"v{j}": [float(j)] * n for j in range(60)})
    pid, sid = _project(u, env.store, data)
    r = u.get(f"{API}/projects/{pid}/snapshots/{sid}/profile", params={"column": "id"})
    assert r.status_code == 200, r.text
    p = r.json()["profiles"][0]
    assert p["truncated"] is True and p["distinct"] == n and len(p["frequencies"]) == 50
    assert p["out_of_range"] == [] and p["out_of_range_count"] == 0
    assert len(r.content) < 64 * 1024  # 예전: 값마다 한 행 (자료 크기에 비례)
    few = u.get(f"{API}/projects/{pid}/snapshots/{sid}/profile", params={"column": "few"}).json()["profiles"][0]
    assert few["truncated"] is False and few["distinct"] == 3 and [f["count"] for f in few["frequencies"]] == [1000] * 3
    # 많은 순 상위 50 개 — 빈도가 큰 값이 먼저 남는다
    skew = {"s": [float(i) for i in range(200)] + [7.0] * 100}
    pid2, sid2 = _project(u, env.store, skew)
    ps = u.get(f"{API}/projects/{pid2}/snapshots/{sid2}/profile", params={"column": "s"}).json()["profiles"][0]
    assert ps["truncated"] and any(f["value"] == 7 and f["count"] == 101 for f in ps["frequencies"])
    # 쪽: 한 번에 50 열까지
    assert u.get(f"{API}/projects/{pid}/snapshots/{sid}/profile", params={"limit": 51}).status_code == 422
    page = u.get(f"{API}/projects/{pid}/snapshots/{sid}/profile", params={"offset": 0, "limit": 50}).json()
    assert page["total_columns"] == 62 and len(page["profiles"]) == 50


# ---------------------------------------------------------------------------
# JSON 응답 8 MiB 한도
# ---------------------------------------------------------------------------


def test_json_response_cap_unit():
    import asyncio

    async def big_app(scope, receive, send):
        body = b'{"x": "' + b"y" * (MAX_JSON_RESPONSE_BYTES + 1) + b'"}'
        await send({"type": "http.response.start", "status": 200,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})

    async def small_app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", b"2")]})
        await send({"type": "http.response.body", "body": b"{}"})

    async def run(app):
        out = []

        async def send(m):
            out.append(m)

        await ResponseCap(app)({"type": "http"}, None, send)
        return out

    big = asyncio.run(run(big_app))
    assert big[0]["status"] == 413 and len(big) == 2
    err = json.loads(big[1]["body"])["error"]
    assert err["code"] == "response_too_large" and err["detail"]["max_bytes"] == 8 * MIB
    small = asyncio.run(run(small_app))
    assert small[0]["status"] == 200 and small[1]["body"] == b"{}"


def _response_cap(app) -> ResponseCap:
    node = getattr(app, "app", app)
    node = getattr(node, "middleware_stack", None) or node
    for _ in range(30):
        if isinstance(node, ResponseCap):
            return node
        node = getattr(node, "app", None)
        if node is None:
            break
    raise AssertionError("ResponseCap 을 찾지 못함")


def test_json_response_cap_on_real_route(env, migrated_schema):  # noqa: F811
    env2 = build_env(env.store)
    try:
        u = env2.register("cap@example.org")
        pid, sid = _project(u, env2.store, {f"c{j}": [float(i) for i in range(300)] for j in range(10)})
        _response_cap(env2.app).max_bytes = 4096  # 시험: 한도를 작게 (기본 8 MiB)
        r = u.get(f"{API}/projects/{pid}/snapshots/{sid}/rows", params={"limit": 300})
        assert r.status_code == 413 and r.json()["error"]["code"] == "response_too_large"
        assert u.get(f"{API}/projects/{pid}/snapshots/{sid}/rows", params={"limit": 2}).status_code == 200
    finally:
        env2.close()


# ---------------------------------------------------------------------------
# 암호화한 임시 파일 (하위 프로세스 → 부모)
# ---------------------------------------------------------------------------


def test_spool_roundtrip_is_encrypted_and_tamper_evident(tmp_path):
    body = os.urandom(10) + b"PLAINTEXT-MARKER" * 20_000 + os.urandom(7)
    path, key, size = write_spool(str(tmp_path), body)
    assert size == len(body) and os.path.dirname(path) == str(tmp_path)
    raw = open(path, "rb").read()
    assert b"PLAINTEXT-MARKER" not in raw
    parts = list(read_spool(path, key))
    assert b"".join(parts) == body and all(len(p) <= 64 * 1024 for p in parts)
    from cryptography.exceptions import InvalidTag

    with open(path, "r+b") as fh:  # 조각 하나를 바꿈
        fh.seek(100)
        fh.write(b"\x00\x01")
    with pytest.raises(InvalidTag):
        list(read_spool(path, key))
    path2, key2, _ = write_spool(str(tmp_path), body)
    with open(path2, "r+b") as fh:  # 마지막 조각을 잘라냄
        fh.truncate(len(raw) - 70_000)
    with pytest.raises((ValueError, InvalidTag)):
        list(read_spool(path2, key2))
    with pytest.raises(InvalidTag):
        list(read_spool(path, os.urandom(32)))


# ---------------------------------------------------------------------------
# 읽지 않는 연결 7 개 (실제 uvicorn + 실제 하위 프로세스 묶음)
# ---------------------------------------------------------------------------


@pytest.fixture(params=["spool"] + (["before"] if os.environ.get("T55_MEASURE_BEFORE") == "1" else []))
def big_env(request, pg_dsn, migrated_schema, tmp_path):  # noqa: F811
    from server.heavy import HeavyPool
    from t53_helpers import open_store
    from t55_helpers import big_rows_app_factory

    keydir = str(tmp_path / "keys")
    st = open_store(pg_dsn, migrated_schema, keydir, max_size=8)
    settings = make_settings(account_kw={"heavy_global": 1, "heavy_memory_mb": 1024, "heavy_timeout_s": 20.0,
                                         "json_send_s": 12.0})
    pool = HeavyPool(settings, functools.partial(open_store, pg_dsn, migrated_schema, keydir, 2), size=1,
                     memory_mb=1024, app_factory=big_rows_app_factory, spool=request.param == "spool")
    env = build_env(st, accounts=settings.accounts, heavy_pool=pool)
    pool.start()
    t0 = time.time()
    while pool.idle_count() < pool.size and time.time() - t0 < 120:
        time.sleep(0.1)
    try:
        yield env, pool, st, request.param
    finally:
        env.close()
        pool.close()
        st.close()


def _raw_get(port, path, ip, cookie, small_buffer=True) -> socket.socket:
    s = socket.create_connection(("127.0.0.1", port))
    if small_buffer:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    s.sendall((f"GET {path} HTTP/1.1\r\nHost: {HOST}\r\ncf-connecting-ip: {ip}\r\n"
               f"Cookie: __Host-a03_session={cookie}\r\n\r\n").encode())
    return s


def _read_all(s, timeout=30.0) -> bytes:
    s.settimeout(timeout)
    out = bytearray()
    while True:
        try:
            b = s.recv(1 << 20)
        except (ConnectionResetError, TimeoutError, socket.timeout):
            break
        if not b:
            break
        out += b
    return bytes(out)


def test_seven_non_reading_connections_bounded_parent_memory(big_env):
    env, pool, st, mode = big_env
    owner = env.register("hold@example.org")
    other = env.register("other@example.org")
    pid, sid = _project(owner, st, {"a": [1.0, 2.0]})
    pid2, sid2 = _project(other, st, {"a": [1.0, 2.0]})
    path = f"{API}/projects/{pid}/snapshots/{sid}/rows"
    cookie = owner.cookies.get("__Host-a03_session")
    with live_server(env.app) as port:
        sec = _security(env.app)
        warm = _raw_get(port, path, "198.51.100.7", cookie, small_buffer=False)
        data = _read_all(warm)
        warm.close()
        assert b" 200 " in data[:20] and len(data) > 7 * MIB - 100_000
        gc.collect()
        time.sleep(0.5)
        rss0 = _rss_mb()
        socks = []
        for _ in range(7):  # 계산은 사용자마다 하나씩 (기다림 4) — 앞 계산이 끝난 뒤 다음 연결
            socks.append(_raw_get(port, path, "198.51.100.7", cookie))
            time.sleep(0.6)
        deadline = time.time() + 30
        while time.time() < deadline and pool.kills == 0:
            spooled = len(os.listdir(pool.spool_dir)) if pool.spool_dir else None
            if sec.user_active.get(str(owner.get(API + "/auth/me").json()["id"]), 0) >= 7 and \
                    (spooled is None or spooled >= 7):
                break
            time.sleep(0.2)
        time.sleep(1.0)
        rss1 = _rss_mb()
        uid = owner.get(API + "/auth/me").json()["id"]
        held = sec.user_active.get(uid, 0)
        # 다른 사용자의 무거운 요청: 계산 자리는 비어 있음 (보내는 동안 잡지 않음)
        t = time.perf_counter()
        r = other.get(f"{API}/projects/{pid2}/snapshots/{sid2}/rows")
        other_s = time.perf_counter() - t
        growth = rss1 - rss0
        print(f"\n[F2 measured {mode}] 7 non-reading connections × {7 * MIB / MIB:.0f} MiB JSON: parent RSS "
              f"{rss0:.0f} → {rss1:.0f} MiB (+{growth:.1f}); held in-flight {held}; other user heavy GET "
              f"{r.status_code} in {other_s:.2f}s")
        if mode == "before":
            for s in socks:
                s.close()
            return
        assert held == 7  # 처리 중 수는 다 보낼 때까지 그대로
        assert r.status_code == 200 and other_s < 10
        assert growth < 50, growth
        # 보내기 시간 한도 (시험 12초) 뒤 서버가 닫고 자리를 돌려줌
        t0 = time.time()
        while time.time() - t0 < 20 and sec.user_active.get(uid, 0) > 0:
            time.sleep(0.2)
        closed_after = time.time() - t0
        assert sec.user_active.get(uid, 0) == 0 and sec.send_timeouts >= 7, (sec.user_active, sec.send_timeouts)
        for s in socks:
            got = _read_all(s, timeout=5)
            assert len(got) < 7 * MIB  # 다 받지 못하고 닫힘
            s.close()
        assert os.listdir(pool.spool_dir) == []  # 임시 파일을 지움
        print(f"[F2 measured] slots released {closed_after:.1f}s after the 12 s send deadline window; "
              f"send_timeouts={sec.send_timeouts}")
        # 클라이언트가 닫으면 곧바로 돌려줌
        socks = []
        for _ in range(3):
            socks.append(_raw_get(port, path, "198.51.100.7", cookie))
            time.sleep(0.6)
        t0 = time.time()
        while time.time() - t0 < 15 and sec.user_active.get(uid, 0) < 3:
            time.sleep(0.1)
        assert sec.user_active.get(uid, 0) == 3
        for s in socks:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
            s.close()
        t0 = time.time()
        while time.time() - t0 < 5 and sec.user_active.get(uid, 0) > 0:
            time.sleep(0.05)
        assert sec.user_active.get(uid, 0) == 0
        print(f"[F2 measured] client close → slots released in {time.time() - t0:.2f}s")


def test_downloads_capped_per_user(env, migrated_schema, monkeypatch):  # noqa: F811
    """사용자마다 동시 내려받기 2: 세 번째는 바로 429 busy (본문을 다 보낼 때까지 셈)."""
    import asyncio

    sec_holder = {}
    u = env.register("dl@example.org")
    pid, sid = _project(u, env.store, {"a": [1.0, 2.0, 3.0]})
    url = f"{API}/projects/{pid}/snapshots/{sid}/export.xlsx"
    assert u.get(url).status_code == 200
    sec = _security(env.app)
    sec_holder["s"] = sec
    uid = u.get(API + "/auth/me").json()["id"]
    sec.user_downloads[uid] = 2  # 다른 내려받기 둘을 보내는 중
    r = u.get(url)
    assert r.status_code == 429 and r.json()["error"]["code"] == "busy" and "내려받기" in r.json()["error"]["message"]
    sec.user_downloads[uid] = 1
    assert u.get(url).status_code == 200
    assert sec.user_downloads.get(uid) == 1  # 끝난 내려받기는 돌려줌
    del asyncio
