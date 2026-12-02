"""T-54 네 번째 보안 검토: N3~N10 의 공격 재현 시험 (공격이 이제 실패함을 본다).

DSN 은 ``ANALYSIS03_TEST_DSN`` 에서만. 메모리 1 GB 를 넘게 잡지 않는다 (Argon2 는 가짜 해시).
"""

from __future__ import annotations

import asyncio
import collections
import socket
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from accounts_fixtures import API, GOOD_PASSWORD, build_env
from store_fixtures import connect_raw, migrated_schema, pg_dsn, pg_schema, store  # noqa: F401
from test_t52_security import SlowHasher
from test_t53_security import HOST, _req, ip4, live_server

from server.accounts import passwords
from server.accounts.service import CODE_COOKIE, DEVICE_COOKIE
from server.middleware import HeavyGate
from server.settings import SettingsError


@pytest.fixture
def env(store):  # noqa: F811
    e = build_env(store)
    yield e
    e.close()


@pytest.fixture
def fake_hash(monkeypatch):
    fake = SlowHasher(0.05)
    monkeypatch.setattr(passwords, "_hasher", fake)
    monkeypatch.setattr(passwords, "_DUMMY", ["$argon2id$v=19$m=65536,t=3,p=1$fake$dummy"])
    yield fake
    passwords.GATE.configure(2, 4)


# ---------------------------------------------------------------------------
# N3 기다리는 요청이 limit_concurrency 를 채움 → 한 클라이언트가 사이트 전체 503
# ---------------------------------------------------------------------------


def test_n3_one_client_with_300_slow_connections_cannot_block_others(env, migrated_schema):  # noqa: F811
    """실제 uvicorn 한도(UVICORN_LIMITS: limit_concurrency 400)로. 한 계정·한 주소가 본문을 천천히 보내는 연결 300 개를
    연다 → 클라이언트 몫 16 + 기다림 4 를 넘는 요청은 곧바로 429 (기다리며 자리를 잡지 않음). 그동안 다른 클라이언트의
    /health·로그인은 503 없이 1초 안."""
    attacker = env.register("slow300@example.org")
    env.register("other300@example.org")
    cookie = attacker.cookies.get("__Host-a03_session")
    with live_server(env.app) as port:
        socks = []
        hdr = ("POST /api/v1/projects HTTP/1.1\r\nHost: a03.example.org\r\ncf-connecting-ip: 203.0.113.77\r\n"
               f"Cookie: __Host-a03_session={cookie}\r\nX-Requested-With: a03\r\nContent-Type: application/json\r\n"
               "Content-Length: 2000\r\n\r\n{")
        for _ in range(300):
            s = socket.create_connection(("127.0.0.1", port))
            s.settimeout(0.3)
            s.sendall(hdr.encode())
            socks.append(s)
        time.sleep(1.5)
        seen = collections.Counter()
        for s in socks:
            try:
                data = s.recv(4000)
                seen["429" if b" 429 " in data[:20] else ("503" if b" 503 " in data[:20] else "other")] += 1
            except (TimeoutError, socket.timeout):
                seen["holding"] += 1
            except OSError:
                seen["closed"] += 1
        lat = []
        for i in range(5):
            st_, _, dt, _ = _req(port, "GET", "/api/v1/health", ip="192.0.2.160")
            lat.append(("health", st_, round(dt, 3)))
            st_, _, dt, _ = _req(port, "POST", "/api/v1/auth/login",
                                 {"email": "other300@example.org", "password": GOOD_PASSWORD}, ip=f"192.0.2.{170 + i}")
            lat.append(("login", st_, round(dt, 3)))
            st_, _, dt, _ = _req(port, "GET", "/api/v1/auth/config", ip="192.0.2.161")
            lat.append(("config", st_, round(dt, 3)))
        for s in socks:
            s.close()
    print("N3 공격 연결:", dict(seen), "다른 클라이언트:", lat)
    assert seen["503"] == 0
    assert seen["holding"] <= 16 + 4  # 본문을 기다리는 자리 16 + 기다리는 요청 4 만
    assert seen["429"] >= 300 - 20 - 5
    assert all(code == 200 and dt < 1.0 for _, code, dt in lat), lat


def test_n3_waiters_are_capped_per_client_and_per_user():
    """미들웨어 기다림 한도 단위 시험: 사용자 몫 1 인 heavy 문에서 5번째 기다림은 바로 거절."""

    async def scenario():
        gate = HeavyGate(1, 3, wait_s=2.0)
        gate.max_user_waiters = 4
        assert await gate.acquire("u")  # 지금 하나 실행 중
        tasks = [asyncio.ensure_future(gate.acquire("u")) for _ in range(5)]
        await asyncio.sleep(0.05)
        done_fast = [t for t in tasks if t.done()]
        assert len(done_fast) == 1 and done_fast[0].result() is False  # 5번째: 기다리지 않고 거절
        assert gate.waiting_total == 4
        for _ in range(4):
            gate.release("u")
            await asyncio.sleep(0.02)
        gate.release("u")
        results = [t.result() for t in tasks if t not in done_fast]
        assert results == [True] * 4 and gate.waiting_total == 0 and gate.running == 0

    asyncio.run(scenario())


# ---------------------------------------------------------------------------
# N7 무거운 계산 자리: 사용자 사이 돌아가며 (FIFO, 폴링 경쟁 없음)
# ---------------------------------------------------------------------------


def test_n7_heavy_gate_round_robin_across_users():
    async def scenario():
        gate = HeavyGate(1, 1, wait_s=5.0)
        gate.max_user_waiters = 4
        assert await gate.acquire("a")
        order = []

        async def want(user):
            ok = await gate.acquire(user)
            order.append(user)
            await asyncio.sleep(0.01)
            gate.release(user)
            return ok

        tasks = [asyncio.ensure_future(want("a")) for _ in range(3)]
        await asyncio.sleep(0.01)
        tasks += [asyncio.ensure_future(want("b")), asyncio.ensure_future(want("c"))]
        await asyncio.sleep(0.01)
        gate.release("a")
        assert all(await asyncio.gather(*tasks))
        return order

    order = asyncio.run(scenario())
    # a 가 먼저 줄을 섰어도 a 를 세 번 연달아 주지 않는다: a, b, c, a, a
    assert order == ["a", "b", "c", "a", "a"], order


def test_n7_heavy_global_default():
    from server.settings import default_heavy_global

    assert default_heavy_global() == max(1, min(3, (__import__("os").cpu_count() or 2) - 1))


# ---------------------------------------------------------------------------
# N4 피해자 잠그기 — 세 길 모두 (비밀번호 물러서기, 코드 태우기, 메일 한도)
# ---------------------------------------------------------------------------


def test_n4_attacker_from_twenty_networks_cannot_lock_out_victim(env, fake_hash):
    victim = env.register("lockme@example.org")
    device = victim.cookies.get(DEVICE_COOKIE)
    assert device  # 로그인한 브라우저에 알려진 기기 쿠키
    victim.post(API + "/auth/logout", json={})
    attacker_clients = [env.client() for _ in range(20)]

    def nets(i):
        return {"cf-connecting-ip": f"10.{40 + i}.0.9"}  # 서로 다른 /24 20 곳

    # (a) 비밀번호 추측 (Turnstile 을 통과한다고 가정한 가장 나쁜 경우도) → 계정 물러서기
    for i, a in enumerate(attacker_clients):
        for j in range(3):
            a.post(API + "/auth/login", json={"email": "lockme@example.org", "password": f"guess {i} {j}",
                                              "turnstile": "t"}, headers=nets(i))
    # (b) 코드 요청 폭주 + 틀린 코드 (공격자 브라우저의 코드만 대조됨 — 주인의 코드는 건드리지 않음)
    for i, a in enumerate(attacker_clients):
        for _ in range(3):
            a.post(API + "/auth/code/request", json={"email": "lockme@example.org"}, headers=nets(i))
        for _ in range(6):
            a.post(API + "/auth/code/login", json={"email": "lockme@example.org", "code": "000000"}, headers=nets(i))
    # (c) 재설정 메일 요청 폭주 (받는 주소 한도 소진)
    for i, a in enumerate(attacker_clients):
        for _ in range(3):
            a.post(API + "/auth/password/reset-request", json={"email": "lockme@example.org"}, headers=nets(i))
    sent_to_victim = [m for m in env.mailer.sent if m.to == "lockme@example.org" and m.kind in ("code", "reset")]
    # 받는 주소 전체 15 (공격자 쪽 (주소, /24) 마다 5) + T-55 (F3c) 상한 뒤 받는 주소마다 한 시간에 한 통
    assert len(sent_to_victim) <= 16

    me = env.client()
    me.cookies.set(DEVICE_COOKIE, device, domain="a03.example.org")
    home = {"cf-connecting-ip": "192.0.2.77"}
    # 비밀번호 로그인: 거부가 아니라 Turnstile 요구 → 통과하면 됨
    r = me.post(API + "/auth/login", json={"email": "lockme@example.org", "password": GOOD_PASSWORD}, headers=home)
    assert r.status_code == 400 and r.json()["error"]["code"] == "turnstile_required"
    r = me.post(API + "/auth/login", json={"email": "lockme@example.org", "password": GOOD_PASSWORD, "turnstile": "t"},
                headers=home)
    assert r.status_code == 200, r.text
    me.post(API + "/auth/logout", json={})
    # 코드 로그인: 알려진 기기라 받는 주소 한도와 관계없이 메일이 오고, 자기 브라우저의 코드는 시도 횟수가 그대로
    n = len(env.mailer.sent)
    assert me.post(API + "/auth/code/request", json={"email": "lockme@example.org"}, headers=home).status_code == 202
    assert len(env.mailer.sent) == n + 1
    code = env.code_of("lockme@example.org")
    r = me.post(API + "/auth/code/login", json={"email": "lockme@example.org", "code": code, "turnstile": "t"},
                headers=home)
    assert r.status_code == 200, r.text
    me.post(API + "/auth/logout", json={})
    # 재설정 메일도 온다
    n = len(env.mailer.sent)
    me.post(API + "/auth/password/reset-request", json={"email": "lockme@example.org"}, headers=home)
    assert len(env.mailer.sent) == n + 1 and env.mailer.sent[-1].kind == "reset"


def test_n4_code_bound_to_requesting_browser_and_outsiders_do_not_burn_it(env):
    env.register("bound@example.org", password=None)
    owner = env.client()
    assert owner.post(API + "/auth/code/request", json={"email": "bound@example.org"}).status_code == 202
    assert owner.cookies.get(CODE_COOKIE)
    code = env.code_of("bound@example.org")
    outsider = env.client()
    for _ in range(20):  # 쿠키 없는 추측: 대조 전에 거절 (코드 시도 횟수·계정 실패 수를 건드리지 않음)
        r = outsider.post(API + "/auth/code/login", json={"email": "bound@example.org", "code": "123456"})
        assert r.status_code == 401
    r = outsider.post(API + "/auth/code/login", json={"email": "bound@example.org", "code": code})
    assert r.status_code == 401  # 맞는 코드라도 다른 브라우저에서는 안 됨
    r = owner.post(API + "/auth/code/login", json={"email": "bound@example.org", "code": code})
    assert r.status_code == 200
    # 없는 주소에도 같은 쿠키 (계정이 있는지 알리지 않음)
    r = env.client().post(API + "/auth/code/request", json={"email": "nobody-here@example.org"})
    assert r.status_code == 202 and CODE_COOKIE in r.headers.get("set-cookie", "")


def test_n4_device_cookie_is_bound_to_the_account(env):
    svc = env.app.fastapi.state.auth_service
    mac_a = env.store.email_hmac("a@example.org")
    mac_b = env.store.email_hmac("b@example.org")
    v = svc.device_cookie(mac_a)
    assert svc.device_ok(v, mac_a) and not svc.device_ok(v, mac_b)
    rid, exp, sig = v.split(".")
    assert not svc.device_ok(f"{rid}.{int(exp) + 1}.{sig}", mac_a)  # 만료를 늘리면 서명이 맞지 않음
    assert not svc.device_ok(v, mac_a, now=int(exp) + 1)


# ---------------------------------------------------------------------------
# N5 메일 예산과 메일 서비스의 한도
# ---------------------------------------------------------------------------


def test_n5_budget_must_fit_provider_and_defaults():
    from accounts_fixtures import account_settings

    cfg = account_settings(mail_provider_day=100)
    assert (cfg.mail_signup_day, cfg.mail_auth_day) == (30, 65)  # T-56 (N2): + 잠금 알림 몫 5
    with pytest.raises(SettingsError, match="MAIL_PROVIDER_DAY"):
        account_settings(mail_provider_day=None)
    with pytest.raises(SettingsError, match="보다 큼"):
        account_settings(mail_provider_day=80)
    with pytest.raises(SettingsError, match="MAIL_PROVIDER_MONTH"):
        account_settings(mail_provider_day=100, mail_provider_month=2000)
    assert account_settings(mail_provider_day=100, mail_provider_month=3000).mail_provider_month == 3000


def test_n5_check_config_refuses_budget_over_provider(monkeypatch, tmp_path, capsys):
    import secrets

    from server.__main__ import check_config

    monkeypatch.chdir(tmp_path)
    for k, v in {"ACCESS": "accounts", "PUBLIC_ORIGIN": "https://a03.example.org",
                 "SESSION_PEPPER": secrets.token_hex(32), "MAIL_FROM": "a <noreply@example.org>",
                 "RESEND_API_KEY": "re_dummy", "TRUSTED_IP_HEADER": "cf-connecting-ip",
                 "TURNSTILE_SITE_KEY": "site", "TURNSTILE_SECRET": "secret-not-real",
                 "KEYSTORE": f"file:{tmp_path / 'keys'}", "MAIL_PROVIDER_DAY": "100", "MAIL_AUTH_DAY": "80",
                 "SITE_DB_VOLUME": str(tmp_path)}.items():  # T-56 (N7)
        monkeypatch.setenv("ANALYSIS03_" + k, v)
    for k in ("DEV", "TOKEN", "MAIL_SIGNUP_DAY", "MAIL_PROVIDER_MONTH"):
        monkeypatch.delenv("ANALYSIS03_" + k, raising=False)
    assert check_config() == 2
    assert "MAIL_PROVIDER_DAY" in capsys.readouterr().err
    monkeypatch.setenv("ANALYSIS03_MAIL_AUTH_DAY", "65")  # T-56 (N2): 몫 합 25+25+10+5
    assert check_config() == 0


def test_n5_signup_page_told_when_signup_mail_budget_is_used_up(store):  # noqa: F811
    env = build_env(store, account_kw={"mail_signup_day": 2})
    try:
        c = env.client()
        assert c.get(API + "/auth/config").json()["signup_mail_available"] is True
        for i in range(2):
            env.signup(c, f"s{i}@example.org", headers={"cf-connecting-ip": f"203.0.113.{i + 1}"})
        cfg = c.get(API + "/auth/config").json()
        assert cfg["signup_mail_available"] is False and cfg["signup_mode"] == "open"
    finally:
        env.close()


# ---------------------------------------------------------------------------
# N6 Turnstile 없는 경로가 해시 줄을 채움
# ---------------------------------------------------------------------------


def test_n6_reauth_and_password_change_do_not_wait_for_hash_slots(env, fake_hash):
    user = env.register("n6@example.org")
    passwords.GATE.configure(1, 4, wait_s=5.0)
    fake_hash.delay = 0.6
    release = threading.Event()

    def hold():
        with passwords.GATE.slot(True):
            release.wait(5)

    t = threading.Thread(target=hold)
    t.start()
    time.sleep(0.05)
    try:
        t0 = time.perf_counter()
        r = user.post(API + "/auth/reauth", json={"password": GOOD_PASSWORD})
        assert r.status_code == 429 and r.json()["error"]["code"] == "busy"
        r = user.post(API + "/auth/password/change", json={"current_password": GOOD_PASSWORD,
                                                           "new_password": "a brand new pass 42"})
        assert r.status_code == 429 and time.perf_counter() - t0 < 1.0  # 기다리지 않음
    finally:
        release.set()
        t.join()
    # 같은 계정의 본인 확인은 동시에 하나
    fake_hash.delay = 0.4
    passwords.GATE.configure(4, 4, wait_s=5.0)
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda _: user.post(API + "/auth/reauth", json={"password": GOOD_PASSWORD}).status_code,
                              range(4)))
    assert codes.count(200) >= 1 and set(codes) <= {200, 429}
    assert fake_hash.peak <= 1


# ---------------------------------------------------------------------------
# N8 초대 링크
# ---------------------------------------------------------------------------


def test_n8_invite_bypasses_client_caps_and_invite_mode(store, migrated_schema):  # noqa: F811
    import io

    from server.admin import run

    env = build_env(store)
    try:
        out = io.StringIO()
        assert run(["invite", "--count", "5", "--days", "7", "--yes"], st=store, out=out, err=io.StringIO(),
                   accounts=env.settings.accounts) == 0
        link = [ln for ln in out.getvalue().splitlines() if "#/signup?invite=" in ln][0]
        invite = link.split("invite=")[1].strip()
        classroom = {"cf-connecting-ip": "198.51.100.50"}  # 한 교실 = 한 IPv4
        c = env.client()
        for i in range(5):  # 클라이언트마다 하루 대기 계정 3 을 넘어도 초대 몫 안이면 모두 메일
            assert env.signup(c, f"st{i}@example.org", headers=classroom, invite=invite).status_code == 202
        assert sum(1 for m in env.mailer.sent if m.kind == "verify") == 5
        r = env.signup(c, "st9@example.org", headers=classroom, invite=invite)
        assert r.status_code == 403 and r.json()["error"]["code"] == "invalid_invite"  # 몫을 다 씀
        r = env.signup(c, "st8@example.org", headers=classroom, invite="x" * 30)
        assert r.status_code == 403 and r.json()["error"]["code"] == "invalid_invite"
        # 초대 없는 가입은 그대로 클라이언트 한도 (3)
        for i in range(4):
            env.signup(c, f"free{i}@example.org", headers=classroom)
        assert sum(1 for m in env.mailer.sent if m.kind == "verify") == 5 + 3
    finally:
        env.close()
    env2 = build_env(store, account_kw={"signup_mode": "invite"})
    try:
        c = env2.client()
        r = env2.signup(c, "noinvite@example.org")
        assert r.status_code == 403 and r.json()["error"]["code"] == "invite_required"
        assert c.get(API + "/auth/config").json()["signup_mode"] == "invite"
    finally:
        env2.close()


# ---------------------------------------------------------------------------
# N9 확인 화면: 로그인하지 않았으면 주소 전체
# ---------------------------------------------------------------------------


def test_n9_confirm_requires_full_address_with_limited_tries(env):
    c = env.client()
    env.signup(c, "full@example.org")
    tok = env.token_of("full@example.org", "verify")
    r = env.verify(c, tok, email=None)
    assert r.status_code == 422 and r.json()["error"]["code"] == "email_required"
    for i in range(5):
        r = env.verify(c, tok, email=f"fu{i}@example.org")
        assert r.status_code == 400 and r.json()["error"]["code"] == "email_mismatch"
    r = env.verify(c, tok, email="full@example.org")
    assert r.status_code == 429  # 링크마다 5번까지
    # 새 링크 (10분 뒤 다시 보내기)
    env.signup(env.client(), "full2@example.org")
    tok2 = env.token_of("full2@example.org", "verify")
    assert env.verify(env.client(), tok2, email=" FULL2@example.org ").status_code == 200  # 정규화해 비교
    # 재설정도 같음
    env.client().post(API + "/auth/password/reset-request", json={"email": "full2@example.org"})
    rt = env.token_of("full2@example.org", "reset")
    anon = env.client()
    r = anon.post(API + "/auth/password/reset", json={"token": rt, "new_password": "fresh good pass 77"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "email_required"
    r = anon.post(API + "/auth/password/reset", json={"token": rt, "new_password": "fresh good pass 77",
                                                      "email": "other@example.org"})
    assert r.status_code == 400
    r = anon.post(API + "/auth/password/reset", json={"token": rt, "new_password": "fresh good pass 77",
                                                      "email": "full2@example.org"})
    assert r.status_code == 200


# ---------------------------------------------------------------------------
# N10 깨끗한 종료, 다시 띄우기, 스냅숏 + 변경 기록 한 트랜잭션
# ---------------------------------------------------------------------------


def test_n10_shutdown_watchdog_kills_children_then_hard_exits():
    from server.__main__ import shutdown_watchdog

    calls = []
    exited = threading.Event()
    trig = shutdown_watchdog([lambda: calls.append("pool"), lambda: time.sleep(5)], grace_s=0.3,
                             exit_fn=exited.set, hard=(lambda: calls.append("kill-worker"),))
    t0 = time.perf_counter()
    trig()
    trig()  # 두 번째는 아무것도 안 함
    assert exited.wait(2.0) and time.perf_counter() - t0 < 1.0
    assert calls == ["pool", "kill-worker"]
    # 정상으로 끝나면 강제 종료하지 않음
    exited2 = threading.Event()
    trig2 = shutdown_watchdog([], grace_s=0.3, exit_fn=exited2.set)
    trig2()
    trig2.done.set()
    assert not exited2.wait(0.6)


def _broken_store():
    raise RuntimeError("일부러 실패")


def test_n10_pool_respawn_backs_off_and_health_degraded(monkeypatch):
    from server.heavy import HeavyPool

    from accounts_fixtures import make_settings

    delays = []

    class FakeTimer:
        def __init__(self, delay, fn):
            delays.append(delay)
            self.daemon = True

        def start(self):
            pass

    monkeypatch.setattr("server.heavy.threading.Timer", FakeTimer)
    pool = HeavyPool(make_settings(), _broken_store, size=1, memory_mb=None)
    try:
        for _ in range(8):
            with pool._lock:
                pool._spawning += 1
            pool._spawn_one()
        assert delays == [2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0, 60.0]
        assert pool.status() == "degraded"
    finally:
        pool.close()


def test_n10_snapshot_and_change_log_in_one_transaction(store, pg_dsn, migrated_schema):  # noqa: F811
    import store as store_pkg

    pid = store.create_project("p").id
    before = len(store.list_snapshots(pid))
    with pytest.raises(store_pkg.StoreError):
        store.put_snapshot(pid, b'{"x":1}', step=1, n_rows=1, n_cols=1,
                           change_log=([{"op": "x"}], uuid.uuid4()))  # 없는 원자료 스냅숏 → 변경 기록 실패
    assert len(store.list_snapshots(pid)) == before  # 스냅숏도 남지 않음
    info, created, change = store.put_snapshot(pid, b'{"x":2}', step=1, n_rows=1, n_cols=1,
                                               change_log=([{"op": "y"}], None))
    assert created and change.to_snapshot == info.id
    assert [c.id for c in store.list_change_logs(pid)] == [change.id]


def test_n10_health_status_field(env):
    r = env.client().get(API + "/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
