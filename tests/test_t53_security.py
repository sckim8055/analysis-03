"""T-53: 세 번째 보안 검토(T-52 재검토)의 공격을 그대로 재현하고, 이제는 공격자에게 실패하는지 본다 (항목 = 티켓의 F 번호).

실제 메일·Turnstile·네트워크에 접속하지 않는다 (RecordingMailer, FakeTurnstile). Argon2 는 가짜 해시기(잠깐 잠듦)로
동시 실행 수만 잰다 (1 GB 넘게 쓰지 않음). 무거운 계산 하위 프로세스 시험은 메모리 상한(RLIMIT_AS) 아래에서 큰 할당을
"시도" 만 한다 (할당이 거절되므로 실제로 쓰지 않음). 느린 본문 시험은 이 프로세스 안의 uvicorn 서버(127.0.0.1, 임의 포트)
에 소켓으로 접속한다.
"""

from __future__ import annotations

import asyncio
import functools
import http.client
import io
import json
import secrets
import socket
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pytest
import store as store_pkg
from accounts_fixtures import (
    ADMIN_EMAIL,
    API,
    GOOD_PASSWORD,
    PUBLIC,
    assert_logs_clean,
    build_env,
    log_capture,  # noqa: F401
    make_settings,
)
from server.accounts import passwords
from server.settings import AccountSettings, SettingsError
from store_fixtures import (  # noqa: F401
    connect_raw,
    migrated_schema,
    pg_dsn,
    pg_schema,
    store,
)

HOST = "a03.example.org"


def ip4(i: int) -> dict:
    """서로 다른 /24 (IPv4 의 넓은 묶음) 의 주소."""
    return {"cf-connecting-ip": f"10.{(i // 250) % 250}.{i % 250}.7"}


def ip6(i: int, net48: int = 0xAA) -> dict:
    """같은 /48 (2001:db8:<net48>::/48) 안의 서로 다른 /64."""
    return {"cf-connecting-ip": f"2001:db8:{net48:x}:{i:x}::1"}


def _sql(pg_dsn, schema, sql, params=()):  # noqa: F811
    with connect_raw(pg_dsn, schema) as conn:
        cur = conn.execute(sql, params)
        try:
            return cur.fetchall()
        except Exception:  # noqa: BLE001 — 결과 없는 문
            return None


@pytest.fixture
def env(store, migrated_schema, log_capture):  # noqa: F811
    e = build_env(store)
    yield e
    e.close()
    assert_logs_clean(log_capture, e.secret_log)


class SlowHasher:
    """Argon2 대신 (메모리를 쓰지 않고) 잠깐 잠드는 가짜. 동시에 몇 개가 돌았는지 센다."""

    PREFIX = "$argon2id$v=19$m=65536,t=3,p=1$fake$"

    def __init__(self, delay: float = 0.1) -> None:
        self.delay = delay
        self.lock = threading.Lock()
        self.running = 0
        self.peak = 0
        self.verify_calls = 0

    def _run(self):
        with self.lock:
            self.running += 1
            self.peak = max(self.peak, self.running)
        time.sleep(self.delay)
        with self.lock:
            self.running -= 1

    def hash(self, pw):
        self._run()
        return self.PREFIX + str(abs(hash(pw)))

    def verify(self, stored, pw):
        with self.lock:
            self.verify_calls += 1
        self._run()
        if stored == self.PREFIX + str(abs(hash(pw))):
            return True
        raise passwords.VerifyMismatchError()

    def check_needs_rehash(self, stored):
        return False


@pytest.fixture
def slow_hasher(monkeypatch):
    fake = SlowHasher()
    monkeypatch.setattr(passwords, "_hasher", fake)
    monkeypatch.setattr(passwords, "_DUMMY", [SlowHasher.PREFIX + "dummy"])
    yield fake
    passwords.GATE.configure(2, 4)


# ---------------------------------------------------------------------------
# F1 (높음) 남의 확인·재설정 링크로 로그인 CSRF — 다른 사용자로 로그인되어 있으면 쓰지 않음, 미리 보기, 확인 화면에서 동의
# ---------------------------------------------------------------------------


def test_f1_verify_link_of_other_account_refused_when_signed_in(env):
    victim = env.register("victim1@example.org")
    attacker = env.client()
    env.signup(attacker, "attacker1@example.org", headers=ip4(2))
    tok = env.token_of("attacker1@example.org", "verify")
    # 피해자의 브라우저가 공격자의 링크를 연다 — 화면은 먼저 가린 주소만 본다 (토큰을 쓰지 않음)
    r = victim.post(API + "/auth/verify/peek", json={"token": tok})
    assert r.status_code == 200
    assert r.json()["email_masked"] == "at***@example.org" and r.json()["signed_in_as_other"] is True
    # 그래도 확인을 보내면: 409, 토큰은 쓰지 않고 피해자의 세션은 그대로
    r = env.verify(victim, tok)
    assert r.status_code == 409 and r.json()["error"]["code"] == "signed_in_as_other"
    assert victim.get(API + "/auth/me").json()["email"] == "victim1@example.org"
    assert victim.get(API + "/projects").status_code == 200
    # 링크의 주인은 아직 쓸 수 있다 (토큰이 남아 있음)
    assert env.verify(attacker, tok).status_code == 200


def test_f1_reset_link_of_other_account_refused_when_signed_in(env):
    victim = env.register("victim2@example.org")
    env.register("attacker2@example.org")
    anon = env.client()
    anon.post(API + "/auth/password/reset-request", json={"email": "attacker2@example.org"}, headers=ip4(3))
    tok = env.token_of("attacker2@example.org", "reset")
    r = victim.post(API + "/auth/password/reset/peek", json={"token": tok})
    assert r.status_code == 200 and r.json() == {"email_masked": "at***@example.org",
                                                 "terms_version": env.terms_version(), "signed_in_as_other": True}
    r = victim.post(API + "/auth/password/reset", json={"token": tok, "new_password": "another good pass 99"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "signed_in_as_other"
    assert victim.get(API + "/auth/me").json()["email"] == "victim2@example.org"
    r = anon.post(API + "/auth/password/reset", json={"token": tok, "new_password": "another good pass 99",
                                                       "email": "attacker2@example.org"})  # T-54 (N9): 주소 전체
    assert r.status_code == 200  # 토큰은 쓰이지 않았다


def test_f1_peek_does_not_consume_and_is_floored(store, migrated_schema):  # noqa: F811
    from server.accounts.routes import mask_email

    assert [mask_email(e) for e in ("a@x.org", "ab@x.org", "abc@x.org", "victim@example.org")] == [
        "a***@x.org", "a***@x.org", "ab***@x.org", "vi***@example.org"]
    env = build_env(store, account_kw={"auth_floor_s": 0.25})
    try:
        c = env.client()
        env.signup(c, "peek@example.org", headers=ip4(5))
        tok = env.token_of("peek@example.org", "verify")
        for _ in range(3):
            t0 = time.perf_counter()
            r = c.post(API + "/auth/verify/peek", json={"token": tok})
            assert r.status_code == 200 and time.perf_counter() - t0 >= 0.25  # 같은 최소 응답 시간
        t0 = time.perf_counter()
        r = c.post(API + "/auth/verify/peek", json={"token": "x" * 43})
        assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_token"
        assert time.perf_counter() - t0 >= 0.25
        assert r.json() == c.post(API + "/auth/password/reset/peek", json={"token": "y" * 43}).json()
        assert env.verify(c, tok).status_code == 200  # 보기만 했으므로 아직 쓸 수 있었음
        assert c.post(API + "/auth/verify/peek", json={"token": tok}).status_code == 400  # 이제는 썼음
    finally:
        env.close()


def test_f1_display_name_and_terms_are_recorded_only_at_confirm(env, pg_dsn, migrated_schema):  # noqa: F811
    c = env.client()
    # 공격자가 가입하며 표시 이름(피싱 문구)·약관 동의를 넣으려 함 → 모르는 필드 422
    r = c.post(API + "/auth/signup", json={"email": "dn@example.org", "display_name": "관리자팀 (공식)"})
    assert r.status_code == 422
    r = c.post(API + "/auth/signup", json={"email": "dn@example.org", "accept_terms": True,
                                           "terms_version": env.terms_version()})
    assert r.status_code == 422
    assert env.signup(c, "dn@example.org", headers=ip4(9)).status_code == 202
    row = _sql(pg_dsn, migrated_schema, "SELECT terms_version, terms_accepted_at, display_name_enc FROM app_user "
                                        "WHERE status = 'pending_verification'")
    assert row == [(None, None, None)]  # 가입 때는 동의·이름을 기록하지 않음
    tok = env.token_of("dn@example.org", "verify")
    r = env.verify(c, tok, accept_terms=False)
    assert r.status_code == 422 and r.json()["error"]["code"] == "terms_not_accepted"
    r = env.verify(c, tok)  # 이름을 다시 적지 않으면 비움
    assert r.status_code == 200 and r.json()["display_name"] is None and r.json()["terms_version"] == env.terms_version()
    row = _sql(pg_dsn, migrated_schema, "SELECT terms_version, terms_accepted_at IS NOT NULL FROM app_user")
    assert row == [(env.terms_version(), True)]
    d = env.client()
    env.signup(d, "named@example.org", headers=ip4(10))
    r = env.verify(d, env.token_of("named@example.org", "verify"), display_name="  홍길동 ")
    assert r.status_code == 200 and r.json()["display_name"] == "홍길동"
    assert "account.terms_accepted" in {e.action for e in env.store.list_security_audit(50)}


# ---------------------------------------------------------------------------
# F2 (높음) 인증 메일 예산 소진·제3자 메일 폭탄
# ---------------------------------------------------------------------------


def _auth_mails(env, to=None):
    return [m for m in env.mailer.sent if m.kind in ("code", "reset") and (to is None or m.to == to)]


def test_f2_twenty_clients_same_address_at_most_five_mails(env):
    env.register("target@example.org")
    for i in range(20):  # 서로 다른 /64 20개 (같은 /48 은 아님 — /48 한도가 아니라 받는 주소 한도를 본다)
        r = env.client().post(API + "/auth/code/request", json={"email": "target@example.org"},
                              headers=ip6(1, net48=0x100 + i))
        assert r.status_code == 202
    env.client().post(API + "/auth/password/reset-request", json={"email": "target@example.org"}, headers=ip4(77))
    # T-54 (N4): 받는 주소 전체로 하루 15통 (그 가운데 (주소, 요청한 /48) 마다 5). T-55 (F3c): 상한 뒤에도 받는 주소마다
    # 한 시간에 한 통 (Turnstile 을 통과한 요청) → 16
    assert len(_auth_mails(env, "target@example.org")) == 16


def test_f2_pending_and_disabled_addresses_get_no_auth_mail(env):
    c = env.client()
    env.signup(c, "pend@example.org", headers=ip4(1))
    dis = env.register("dis2@example.org")
    env.store.set_user_status(uuid.UUID(dis.get(API + "/auth/me").json()["id"]), "disabled", expected="active")
    for i in range(10):
        for email in ("pend@example.org", "dis2@example.org"):
            for path in ("/auth/code/request", "/auth/password/reset-request"):
                assert env.client().post(API + path, json={"email": email}, headers=ip4(20 + i)).status_code == 202
    assert _auth_mails(env) == []
    assert env.store.rate_state_moving("mail_day:auth").current == 0  # 사이트 예산을 쓰지 않음


def test_f2_attacker_cannot_starve_normal_user_and_admin_always_gets_mail(store, migrated_schema):  # noqa: F811
    # T-55 (F3b·F7): 인증 메일은 몫으로 — 알려진 기기 15, 익명 20, 관리자 5 (단단함)
    env = build_env(store, account_kw={"mail_auth_day": 40, "mail_admin_reserve": 5, "mail_auth_known_day": 15,
                                       "mail_auth_anonymous_day": 20, "mail_auth_per_48_day": 15})
    try:
        admin = env.register(ADMIN_EMAIL)
        assert admin.get(API + "/auth/me").json()["role"] == "admin"
        normal = env.register("normal@example.org")
        others = [f"other{i}@example.org" for i in range(10)]
        for e in others:
            env.register(e, password=None)
        # (가) t19: 확인하지 않은 제3자 주소로 가입만 하고 코드 요청 → 메일 0
        for i in range(12):
            env.signup(env.client(), f"junk{i}@example.net", headers=ip4(100 + i))
        for i in range(60):
            env.client().post(API + "/auth/code/request", json={"email": f"junk{i % 12}@example.net"},
                              headers=ip6(i // 20, net48=0xCC))
        assert _auth_mails(env) == []
        # (나) 알려진 다른 사용자 10명의 주소로 한 /48 안의 /64 20개에서 코드 요청 → /48 하루 15통에서 멈춤
        for i in range(100):
            env.client().post(API + "/auth/code/request", json={"email": others[i % 10]}, headers=ip6(i % 20))
        assert len(_auth_mails(env)) == 15
        # 보통 사용자의 코드·재설정 메일은 간다
        normal.post(API + "/auth/code/request", json={"email": "normal@example.org"}, headers=ip4(200))
        normal.post(API + "/auth/password/reset-request", json={"email": "normal@example.org"}, headers=ip4(200))
        assert len(_auth_mails(env, "normal@example.org")) == 2
        # (다) 익명 몫(20)을 누군가 다 썼다고 하자:
        used = store.rate_state_moving("mail_share:anonymous").current
        store.rate_add_moving("mail_share:anonymous", n=20 - used)
        env.client().post(API + "/auth/code/request", json={"email": others[0]}, headers=ip4(201))
        assert len(_auth_mails(env)) == 17  # 알려진 기기가 없는 요청은 더 받지 못함 (화면이 정직하게 알림)
        assert env.client().get(API + "/auth/config").json()["auth_mail_available"] == {"known": True,
                                                                                         "anonymous": False}
        # 그 주소의 알려진 기기(로그인한 적이 있는 브라우저)는 따로인 몫으로 받는다
        normal.post(API + "/auth/code/request", json={"email": "normal@example.org"}, headers=ip4(204))
        assert len(_auth_mails(env, "normal@example.org")) == 3
        # 관리자 계정의 코드·재설정 메일은 관리자 몫 (익명 몫이 바닥나도)
        env.client().post(API + "/auth/code/request", json={"email": ADMIN_EMAIL}, headers=ip4(202))
        env.client().post(API + "/auth/password/reset-request", json={"email": ADMIN_EMAIL}, headers=ip4(202))
        assert len(_auth_mails(env, ADMIN_EMAIL)) == 2
        # T-55 (F7): 관리자 몫도 단단하다 (메일 서비스의 하루 한도를 넘지 않게) — 다 쓰면 관리자도 더 받지 못함
        store.rate_add_moving("mail_share:admin", n=100)
        env.client().post(API + "/auth/code/request", json={"email": ADMIN_EMAIL}, headers=ip4(203))
        assert len(_auth_mails(env, ADMIN_EMAIL)) == 2
    finally:
        env.close()


# ---------------------------------------------------------------------------
# F3 (중간~높음) 대기 계정 한도로 가입 닫기
# ---------------------------------------------------------------------------


def test_f3_pending_cap_evicts_oldest_instead_of_dropping_new(store, migrated_schema):  # noqa: F811
    env = build_env(store, account_kw={"max_pending": 3})
    try:
        c = env.client()
        for i in range(6):  # 서로 다른 /24 에서 (클라이언트 한도가 아니라 대기 한도를 본다)
            assert env.signup(c, f"flood{i}@example.org", headers=ip4(30 + i)).status_code == 202
        assert store.count_pending() == 3
        for i in range(3):  # 가장 오래된 것들은 지워졌다 (링크도 못 씀)
            assert store.find_user(f"flood{i}@example.org") is None
        # 마지막 가입(정상 사용자)은 살아 있고 확인할 수 있다
        assert env.signup(c, "legit3@example.org", headers=ip4(99)).status_code == 202
        assert env.verify(env.client(), env.token_of("legit3@example.org", "verify")).status_code == 200
        actions = [e.action for e in store.list_security_audit(100)]
        assert "accounts.pending_evicted" in actions and "alert.pending_cap" in actions
    finally:
        env.close()


def test_f3_per_client_daily_cap_on_pending_creation(store, migrated_schema):  # noqa: F811
    env = build_env(store, account_kw={"pending_per_client_day": 3, "pending_per_48_day": 6})
    try:
        c = env.client()
        for i in range(5):  # 같은 /64
            env.signup(c, f"same64_{i}@example.org", headers={"cf-connecting-ip": f"2001:db8:5:1::{i + 1:x}"})
        assert store.count_pending() == 3
        for i in range(10):  # 같은 /48 의 다른 /64 들
            env.signup(c, f"same48_{i}@example.org", headers=ip6(10 + i, net48=5))
        assert store.count_pending() <= 6
        before = store.count_pending()
        env.signup(c, "elsewhere@example.org", headers=ip6(1, net48=6))  # 다른 /48 은 따로
        assert store.count_pending() == before + 1
        for i in range(5):  # IPv4: 주소마다 3, /24 마다 6
            env.signup(c, f"v4_{i}@example.org", headers={"cf-connecting-ip": "198.51.100.5"})
        assert len([1 for i in range(5) if store.find_user(f"v4_{i}@example.org")]) == 3
    finally:
        env.close()


def test_f3_no_account_without_verification_mail(store, migrated_schema):  # noqa: F811
    env = build_env(store, account_kw={"mail_signup_day": 1})
    try:
        env.register("first@example.org", password=None)  # 하루 가입 메일 예산 1 을 씀
        assert env.signup(env.client(), "second@example.org", headers=ip4(50)).status_code == 202
        assert store.find_user("second@example.org") is None and store.count_pending() == 0
    finally:
        env.close()


# ---------------------------------------------------------------------------
# F3b (높음) 느린 본문으로 인증 처리 중 한도 차지 — 실제 uvicorn 서버에 소켓으로
# ---------------------------------------------------------------------------


@contextmanager
def live_server(app):
    import uvicorn
    from server.__main__ import UVICORN_LIMITS
    from server.httpproto import HeaderTimeoutH11Protocol

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    config = uvicorn.Config(app, http=HeaderTimeoutH11Protocol, log_level="error", lifespan="off",
                            proxy_headers=False, **UVICORN_LIMITS)
    server = uvicorn.Server(config)
    t = threading.Thread(target=lambda: asyncio.run(server.serve(sockets=[sock])), daemon=True)
    t.start()
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.05)
        yield port
    finally:
        server.should_exit = True
        t.join(10)
        sock.close()


def _req(port, method, path, body=None, ip="192.0.2.200", cookie=None, timeout=10.0):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    h = {"Host": HOST, "cf-connecting-ip": ip, "X-Requested-With": "a03"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    if cookie:
        h["Cookie"] = "__Host-a03_session=" + cookie
    t0 = time.perf_counter()
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    raw = r.read()
    dt = time.perf_counter() - t0
    cookies = [v for k, v in r.getheaders() if k.lower() == "set-cookie"]
    c.close()
    try:
        payload = json.loads(raw)
    except ValueError:
        payload = raw
    return r.status, payload, dt, cookies


def _slow_open(port, path, ip, cookie=None, length=2000):
    s = socket.create_connection(("127.0.0.1", port))
    hdr = (f"POST {path} HTTP/1.1\r\nHost: {HOST}\r\ncf-connecting-ip: {ip}\r\nX-Requested-With: a03\r\n"
           f"Content-Type: application/json\r\nContent-Length: {length}\r\n"
           + (f"Cookie: __Host-a03_session={cookie}\r\n" if cookie else "") + "\r\n{")
    s.sendall(hdr.encode())
    s.settimeout(0.05)
    return s


def _status_of(s, wait=0.0) -> int | None:
    """연결에서 응답 상태 (아직 없으면 None)."""
    s.settimeout(max(wait, 0.01))
    try:
        data = s.recv(4096)
    except TimeoutError:
        return None
    except OSError:
        return -1
    if not data:
        return -1
    return int(data.split(b" ", 2)[1])


def test_f3b_slow_auth_bodies_cannot_hold_the_auth_cap(store, migrated_schema, slow_hasher):  # noqa: F811
    env = build_env(store, account_kw={"auth_inflight": 3, "auth_body_s": 1.5, "inflight_wait_s": 0.3})
    try:
        env.register("legit3b@example.org")
        with live_server(env.app) as port:
            # 한 클라이언트가 느린 본문 10개: 4개만 받고 나머지는 잠깐(0.3초) 기다린 뒤 429
            socks = [_slow_open(port, "/api/v1/auth/login", "203.0.113.1") for _ in range(10)]
            time.sleep(0.8)
            early = [_status_of(s) for s in socks]
            assert early.count(429) == 6 and early.count(None) == 4, early
            # 서로 다른 클라이언트 8곳이 하나씩 (전체 한도 3 보다 많음) — 본문을 다 읽기 전에는 전체 자리로 세지 않는다
            spread = [_slow_open(port, "/api/v1/auth/login", f"198.51.100.{i + 1}") for i in range(8)]
            time.sleep(0.3)
            assert [_status_of(s) for s in spread] == [None] * 8
            # 그동안 다른 사람: 설정 읽기, 로그인
            st, _, dt, _ = _req(port, "GET", "/api/v1/auth/config")
            assert st == 200 and dt < 1.0
            st, _, dt, _ = _req(port, "POST", "/api/v1/auth/login",
                                {"email": "legit3b@example.org", "password": GOOD_PASSWORD})
            assert st == 200 and dt < 1.5
            # 본문 전체 시간 한도(1.5초)가 지나면 느린 연결은 408 로 끝난다 (조각을 계속 보내도)
            deadline = time.time() + 3.0
            held = socks[:0] + [s for s, e in zip(socks, early, strict=True) if e is None] + spread
            while time.time() < deadline:
                for s in held:
                    try:
                        s.sendall(b" ")
                    except OSError:
                        pass
                time.sleep(0.2)
            assert all(_status_of(s, wait=1.0) == 408 for s in held)
            # 인증 끝점 본문은 16 KiB 까지
            st, _, _, _ = _req(port, "POST", "/api/v1/auth/login",
                               {"email": "x@example.org", "password": "p" * 20_000})
            assert st == 413
            for s in socks + spread:
                s.close()
    finally:
        env.close()


def test_f3b_one_user_slow_uploads_cannot_cause_site_wide_503(store, migrated_schema):  # noqa: F811
    """검토자 t7c: 로그인한 사용자 하나가 느린 본문 56개 → 예전에는 모두 503. 이제는 사용자마다 8개만 받는다."""
    env = build_env(store, account_kw={"body_min_s": 2.0, "inflight_wait_s": 0.3})
    try:
        env.register("slowpoke@example.org")
        with live_server(env.app) as port:
            st, _, _, cookies = _req(port, "POST", "/api/v1/auth/login",
                                     {"email": "slowpoke@example.org", "password": GOOD_PASSWORD}, ip="203.0.113.77")
            assert st == 200
            cookie = cookies[0].split(";")[0].split("=", 1)[1]
            # 같은 사용자를 여러 클라이언트 주소로 흩어도 사용자 한도 8
            socks = [_slow_open(port, "/api/v1/projects", f"203.0.113.{80 + i % 7}", cookie=cookie) for i in range(56)]
            time.sleep(1.2)
            states = [_status_of(s) for s in socks]
            assert states.count(None) == 8 and states.count(429) == 48, states
            for ip, path in (("192.0.2.160", "/api/v1/health"), ("192.0.2.161", "/api/v1/auth/config")):
                st, _, dt, _ = _req(port, "GET", path, ip=ip)
                assert st == 200 and dt < 1.0
            # 본문 전체 시간 한도 (조각마다가 아님): 조금씩 계속 보내도 2초 뒤 408
            t0 = time.time()
            held = [s for s, e in zip(socks, states, strict=True) if e is None]
            while time.time() - t0 < 3.0:
                for s in held:
                    try:
                        s.sendall(b" ")
                    except OSError:
                        pass
                time.sleep(0.2)
            got = [_status_of(s, wait=1.0) for s in held]
            assert got == [408] * len(held), got
            for s in socks:
                s.close()
    finally:
        env.close()


def test_f3b_burst_of_normal_requests_by_one_user_is_queued_not_refused(store, migrated_schema):  # noqa: F811
    """화면은 분석 여러 개를 한꺼번에 보낸다: 사용자 한도(8)를 넘는 묶음도 잠깐 기다려 모두 처리된다."""
    env = build_env(store)
    try:
        env.register("burst@example.org")
        with live_server(env.app) as port:
            _, _, _, cookies = _req(port, "POST", "/api/v1/auth/login",
                                    {"email": "burst@example.org", "password": GOOD_PASSWORD}, ip="203.0.113.90")
            cookie = cookies[0].split(";")[0].split("=", 1)[1]
            with ThreadPoolExecutor(14) as pool:
                codes = list(pool.map(lambda i: _req(port, "GET", "/api/v1/projects", ip="203.0.113.90",
                                                     cookie=cookie)[0], range(14)))
            assert codes == [200] * 14
    finally:
        env.close()


def test_f3b_uvicorn_limit_concurrency_is_a_last_backstop():
    from server.__main__ import UVICORN_LIMITS

    cfg = make_settings().accounts
    assert UVICORN_LIMITS["limit_concurrency"] == 400
    # 한 클라이언트·한 사용자가 붙잡을 수 있는 수는 그보다 훨씬 작다
    assert cfg.client_inflight == 16 and cfg.user_inflight == 8 and cfg.auth_client_inflight == 4
    assert UVICORN_LIMITS["limit_concurrency"] // cfg.client_inflight >= 25


# ---------------------------------------------------------------------------
# F4 (높음) 정답 비밀번호로 Argon2 줄 채우기, F9 같은 계정 동시 로그인
# ---------------------------------------------------------------------------


def test_f4_correct_password_flood_from_six_accounts_does_not_lock_out_legit_user(store, migrated_schema,  # noqa: F811
                                                                                 slow_hasher):
    env = build_env(store)
    try:
        accounts = [f"fl{i}@example.org" for i in range(6)]
        for e in accounts:
            env.register(e)
        env.register("legit4@example.org")
        passwords.GATE.configure(2, 4, wait_s=5.0)
        stop = time.time() + 6.0
        counter = iter(range(10 ** 6))
        lock = threading.Lock()
        attacker: dict = {}
        legit: list = []

        def flood(email):
            c = env.client()
            while time.time() < stop:
                with lock:
                    n = next(counter)
                # 검토자 t5 그대로: 요청마다 새 주소 (서로 다른 /48 이라 주소 한도에 걸리지 않음), Turnstile 없음
                r = c.post(API + "/auth/login", json={"email": email, "password": GOOD_PASSWORD},
                           headers={"cf-connecting-ip": f"2001:db8:{n % 65000 + 1:x}::1"})
                key = r.status_code if r.status_code == 200 else (r.status_code, r.json()["error"]["code"])
                with lock:
                    attacker[key] = attacker.get(key, 0) + 1

        def user():
            c = env.client()
            time.sleep(0.3)
            while time.time() < stop:
                r = c.post(API + "/auth/login", json={"email": "legit4@example.org", "password": GOOD_PASSWORD,
                                                      "turnstile": "ok"}, headers={"cf-connecting-ip": "192.0.2.99"})
                legit.append(r.status_code)
                time.sleep(0.15)

        threads = [threading.Thread(target=flood, args=(e,)) for e in accounts for _ in range(3)]
        threads.append(threading.Thread(target=user))
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        rate = legit.count(200) / len(legit)
        print("F4 attacker:", attacker, "legit:", len(legit), f"success {100 * rate:.0f}%")
        assert len(legit) >= 8 and rate >= 0.9, (legit, attacker)
        assert slow_hasher.peak <= 2  # 동시 해시는 여전히 2개 (최악 2 × 64 MiB)
        assert attacker.get((400, "turnstile_required"), 0) > 0  # 줄이 차면 Turnstile 없는 요청은 줄에 서지 못함
        # 사용자마다 활성 세션은 20개까지 (되풀이 로그인이 행을 끝없이 만들지 않음)
        for e in accounts:
            active, rows = store.count_sessions(store.find_user(e).id)
            assert active <= 20 and rows <= 21
    finally:
        env.close()


def test_f9_concurrent_correct_logins_of_one_account_do_not_self_lock(env, slow_hasher):
    env.register("multi@example.org")
    clients = [env.client() for _ in range(8)]
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda i: clients[i].post(
            API + "/auth/login", json={"email": "multi@example.org", "password": GOOD_PASSWORD},
            headers=ip4(60 + i)).status_code, range(8)))
    assert codes == [200] * 8  # 같은 계정은 차례로 (실패 예약이 서로를 막지 않음)
    mac = env.store.email_hmac("multi@example.org")
    assert env.app.state.auth_service.throttle(mac, None).failures == 0


def test_f4_sessions_capped_per_user(env):
    first = env.register("sess@example.org")
    uid = env.store.find_user("sess@example.org").id
    last = None
    for _ in range(25):  # 쿠키 없는 새 브라우저마다 로그인 (세션이 쌓이는 경우)
        last = env.client()
        assert last.post(API + "/auth/login", json={"email": "sess@example.org", "password": GOOD_PASSWORD},
                         headers=ip4(70)).status_code == 200
    active, rows = env.store.count_sessions(uid)
    assert active == 20 and rows == 20
    assert last.get(API + "/auth/me").status_code == 200  # 가장 최근 세션은 살아 있음
    assert first.get(API + "/auth/me").status_code == 401  # 가장 오래된 세션부터 끊김


def test_f4_per_48_request_tier(store, migrated_schema):  # noqa: F811
    from server.accounts.service import IpLimiter, client_bucket48

    assert client_bucket48("2001:db8:aa:1::1") == client_bucket48("2001:db8:aa:ffff::9") == "w:2001:db8:aa::/48"
    assert client_bucket48("203.0.113.7") == client_bucket48("::ffff:203.0.113.200") == "w:203.0.113.0/24"
    env = build_env(store, account_kw={"auth_per_minute": 100, "auth_per_minute_48": 5})
    try:
        env.app.state.auth_service.ip_limiter = IpLimiter(clock=lambda: 30.0)
        c = env.client()
        codes = [c.post(API + "/auth/login", json={"email": "n@example.org", "password": "x" * 12},
                        headers=ip6(i, net48=0x77)).status_code for i in range(7)]
        assert codes[:5] == [401] * 5 and codes[5:] == [429, 429]  # /64 를 바꿔도 같은 /48
        assert c.post(API + "/auth/login", json={"email": "n2@example.org", "password": "x" * 12},
                      headers=ip6(1, net48=0x78)).status_code == 401  # 다른 /48 은 따로
    finally:
        env.close()


# ---------------------------------------------------------------------------
# F5 (높음) 무거운 끝점 — 계산 전에 크기 검사, 하위 프로세스에서 실행·시간 초과면 죽임
# ---------------------------------------------------------------------------


def _ops(n, new=True):
    op = "recode_to_new_column" if new else "set_role"
    if new:
        return [{"op": op, "params": {"source": "q1", "new_name": f"r{i}", "mapping": {"1": 5}, "labels": {}}}
                for i in range(n)]
    return [{"op": op, "params": {"column": "q1", "role": "item"}} for _ in range(n)]


def test_f5_change_size_is_validated_before_computing(store, migrated_schema, monkeypatch):  # noqa: F811
    import server.app as app_module

    calls = []

    def must_not_load(*a, **kw):
        calls.append(1)
        raise store_pkg.NotFound("스냅숏 없음")

    monkeypatch.setattr(app_module, "load_snapshot", must_not_load)
    env = build_env(store)
    try:
        a = env.register("valid@example.org", password=None)
        uid = store.find_user("valid@example.org").id
        pid = a.post(API + "/projects", json={"name": "v"}).json()["id"]
        info, _ = store.put_snapshot(uuid.UUID(pid), b"not-a-real-dataset", step=0, n_rows=60, n_cols=1)
        store.set_quota_overrides(uid, {"upload_cells": 100})
        for path in ("changes/impact", "changes"):
            url = f"{API}/projects/{pid}/snapshots/{info.id}/{path}"
            t0 = time.perf_counter()
            r = a.post(url, json={"operations": _ops(201, new=False)})
            assert r.status_code == 422 and r.json()["error"]["code"] == "too_many_operations"
            assert "200개" in r.json()["error"]["message"] and time.perf_counter() - t0 < 1.0
            r = a.post(url, json={"operations": _ops(2)})  # 새 열 2 × 60 행 = 120 > 100
            assert r.status_code == 422 and r.json()["error"]["code"] == "change_too_large"
            assert r.json()["error"]["detail"] == {"limit_cells": 100, "new_columns": 2, "rows": 60}
        assert calls == []  # 크기 검사에 걸린 요청은 스냅숏을 풀지도 않았다
        r = a.post(f"{API}/projects/{pid}/snapshots/{info.id}/changes/impact", json={"operations": _ops(1)})
        assert r.status_code == 404 and calls == [1]  # 한도 안이면 계산으로 넘어감
    finally:
        env.close()


def test_f5_defaults():
    cfg = make_settings().accounts
    from server.settings import default_heavy_global

    # T-54 (N7): HEAVY_GLOBAL 기본 = max(1, 코어 − 1), 많아야 3
    assert cfg.heavy_per_user == 1 and cfg.heavy_global == default_heavy_global() and cfg.heavy_cooldown_s == 30.0
    assert 1 <= cfg.heavy_global <= 3


@pytest.fixture
def heavy_env(pg_dsn, migrated_schema, tmp_path):  # noqa: F811
    """파일 키 저장소를 함께 쓰는 Store + 하위 프로세스 묶음(크기 3, 메모리 상한 600 MiB → 시작 크기 + 256 MiB 로 올림)."""
    from server.heavy import HeavyPool
    from t53_helpers import heavy_app_factory, open_store

    keydir = str(tmp_path / "keys")
    st = open_store(pg_dsn, migrated_schema, keydir, max_size=12)
    settings = make_settings(account_kw={"heavy_timeout_s": 2.0, "heavy_memory_mb": 600, "heavy_wait_s": 3.0,
                                         "heavy_global": 3})  # T-54: 기본은 코어 수에 따름 — 이 시험은 3
    pool = HeavyPool(settings, functools.partial(open_store, pg_dsn, migrated_schema, keydir, 2),
                     size=settings.accounts.heavy_global, memory_mb=600, app_factory=heavy_app_factory)
    env = build_env(st, accounts=settings.accounts, heavy_pool=pool)
    pool.start()
    t0 = time.time()
    while pool.idle_count() < pool.size and time.time() - t0 < 120:
        time.sleep(0.1)
    try:
        yield env, pool, st
    finally:
        env.close()
        pool.close()
        st.close()


def _rss_mb() -> float:
    with open("/proc/self/status", encoding="ascii") as fh:
        for line in fh:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    return 0.0


def _uploaded(env, client, st, name):
    from server_fixtures import S1_SAV, ingest_worker

    import uuid as _uuid

    pid = client.post(API + "/projects", json={"name": name}).json()["id"]
    with ingest_worker(st), S1_SAV.open("rb") as fh:
        r = client.post(f"{API}/projects/{pid}/uploads", files={"file": ("s.sav", fh, "application/octet-stream")})
        # T-54: 계정 모드 업로드는 언제나 202 (light 경로). 읽기 작업이 끝나기를 저장소에서 기다린다 (GET …/uploads/{id} 는
        # heavy 경로 — 이 시험의 하위 프로세스 앱은 attacker·hog 사용자의 스냅숏 읽기를 일부러 막으므로 쓰지 않음)
        assert r.status_code == 202, r.text
        job_id = _uuid.UUID(r.json()["job_id"])
        deadline = time.monotonic() + 30
        job = st.get_job(job_id)
        while job.status in ("queued", "running") and time.monotonic() < deadline:
            time.sleep(0.05)
            job = st.get_job(job_id)
    assert job.status == "done", job.status
    return pid, job.result["snapshot_id"]


def test_f5_two_accounts_looping_heavy_requests_do_not_starve_a_third(heavy_env):
    env, pool, st = heavy_env
    assert pool.idle_count() == 3
    victim = env.register("victim5@example.org", password=None)
    vp, vs = _uploaded(env, victim, st, "v")
    attackers = [env.register(f"attacker{i}@example.org", password=None) for i in range(2)]
    targets = [_uploaded(env, a, st, f"a{i}") for i, a in enumerate(attackers)]
    rss0 = _rss_mb()
    stop = time.time() + 8.0
    att: dict = {}
    vic: list = []
    lock = threading.Lock()

    def attack(i):
        a, (pid, sid) = attackers[i], targets[i]
        while time.time() < stop:
            t0 = time.perf_counter()
            r = a.post(f"{API}/projects/{pid}/snapshots/{sid}/changes/impact", json={"operations": _ops(200, new=False)})
            key = (r.status_code, r.json()["error"]["code"]) if r.status_code != 200 else 200
            with lock:
                att[key] = att.get(key, 0) + 1
                if key == (503, "heavy_timeout"):
                    att.setdefault("timeout_s", []).append(round(time.perf_counter() - t0, 2))
            if r.status_code == 429:
                time.sleep(0.05)

    def victim_loop():
        time.sleep(0.5)
        while time.time() < stop:
            t0 = time.perf_counter()
            r = victim.get(f"{API}/projects/{vp}/snapshots/{vs}/profile")
            vic.append((r.status_code, round(time.perf_counter() - t0, 2)))
            time.sleep(0.3)

    threads = [threading.Thread(target=attack, args=(i,)) for i in range(2)] + [threading.Thread(target=victim_loop)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    ok = [s for s, _ in vic if s == 200]
    print("F5 attacker:", att, "victim:", len(ok), "/", len(vic), f"max {max(d for _, d in vic):.2f}s",
          f"rss growth {_rss_mb() - rss0:.1f} MiB", "kills", pool.kills)
    assert len(vic) >= 10 and len(ok) / len(vic) >= 0.9, vic
    assert att.get((503, "heavy_timeout"), 0) >= 2 and pool.kills >= 2  # 시간을 넘긴 계산은 죽였다
    # 한도(2초) 뒤 곧바로 답함. T-54 (N2): 첫 시간 초과로는 쉬지 않으므로 다음 요청이 죽인 프로세스를 다시 띄우는 동안
    # 자리를 기다릴 수 있다 (HEAVY_WAIT_S 3초) — 기다림 + 한도 안
    assert max(att["timeout_s"]) < 2.0 + 3.0 + 0.5
    assert att.get((429, "busy"), 0) > 0  # 계산을 죽인 사용자는 잠시 쉼
    assert _rss_mb() - rss0 < 150  # 계산은 하위 프로세스에서 — 이 프로세스의 메모리는 거의 늘지 않음
    # 죽인 자리는 새 프로세스로 채워진다
    t0 = time.time()
    while pool.idle_count() < pool.size and time.time() - t0 < 60:
        time.sleep(0.2)
    assert pool.idle_count() == pool.size


def test_f5_child_memory_limit(heavy_env):
    env, pool, st = heavy_env
    caps = [c for c, _ in pool.caps]
    assert caps and all(c is not None and c >= 600 for c in caps)  # RLIMIT_AS 를 걸었다 (Linux)
    hog = env.register("hog@example.org", password=None)
    pid, sid = _uploaded(env, hog, st, "h")
    r = hog.get(f"{API}/projects/{pid}/snapshots/{sid}/profile")  # 900 MiB 를 잡으려 함 → 상한에 걸림
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal_error"
    ok = env.register("fine@example.org", password=None)
    p2, s2 = _uploaded(env, ok, st, "f")
    assert ok.get(f"{API}/projects/{p2}/snapshots/{s2}/profile").status_code == 200  # 다음 요청은 그대로 됨


# ---------------------------------------------------------------------------
# F6 앞선 코드 유지 (가장 최근 3개), F7 비밀번호·코드 실패를 따로, F8 돌려주기 경쟁
# ---------------------------------------------------------------------------


def test_f6_code_request_by_others_does_not_retire_owner_code(env):
    env.register("codev@example.org")
    owner = env.client()
    owner.post(API + "/auth/code/request", json={"email": "codev@example.org"}, headers=ip4(1))
    code1 = env.code_of("codev@example.org")
    for i in range(2):  # 공격자가 다른 곳에서 코드를 두 번 더 요청
        env.client().post(API + "/auth/code/request", json={"email": "codev@example.org"}, headers=ip4(50 + i))
    r = owner.post(API + "/auth/code/login", json={"email": "codev@example.org", "code": code1}, headers=ip4(1))
    assert r.status_code == 200
    # 로그인하면 남은 코드는 못 씀
    newest = env.code_of("codev@example.org")
    r = env.client().post(API + "/auth/code/login", json={"email": "codev@example.org", "code": newest}, headers=ip4(2))
    assert r.status_code == 401


def test_f6_only_latest_three_codes_accepted(env):
    env.register("four@example.org")
    codes = []
    c = env.client()  # T-54 (N4): 같은 브라우저 (코드는 요청한 브라우저에 묶임)
    for i in range(4):
        c.post(API + "/auth/code/request", json={"email": "four@example.org"}, headers=ip4(80 + i))
        codes.append(env.code_of("four@example.org"))
    if codes[0] not in codes[1:]:
        r = c.post(API + "/auth/code/login", json={"email": "four@example.org", "code": codes[0]}, headers=ip4(90))
        assert r.status_code == 401
    r = c.post(API + "/auth/code/login", json={"email": "four@example.org", "code": codes[1]}, headers=ip4(90))
    assert r.status_code == 200


def test_f7_wrong_passwords_do_not_block_code_login_and_vice_versa(env):
    env.register("f7a@example.org")
    env.register("f7b@example.org")
    c = env.client()
    last = None
    for i in range(8):
        last = c.post(API + "/auth/login", json={"email": "f7a@example.org", "password": f"wrong guess {i}",
                                                 "turnstile": "t"}, headers=ip4(100 + i))
    # T-54 (N4): Turnstile 을 통과하면 물러서기 중에도 거부하지 않고 검증한다 (틀리면 401); 없으면 Turnstile 요구
    assert last.status_code == 401
    r = c.post(API + "/auth/login", json={"email": "f7a@example.org", "password": GOOD_PASSWORD}, headers=ip4(119))
    assert r.status_code == 400 and r.json()["error"]["code"] == "turnstile_required"
    # 비밀번호가 막혀도 코드 로그인은 된다
    c.post(API + "/auth/code/request", json={"email": "f7a@example.org"}, headers=ip4(120))
    r = c.post(API + "/auth/code/login", json={"email": "f7a@example.org", "code": env.code_of("f7a@example.org")},
               headers=ip4(120))
    assert r.status_code == 200
    # 반대로: 틀린 코드가 비밀번호 로그인을 막지 않는다
    d = env.client()
    d.post(API + "/auth/code/request", json={"email": "f7b@example.org"}, headers=ip4(130))
    for i in range(8):
        last = d.post(API + "/auth/code/login", json={"email": "f7b@example.org", "code": "000000",
                                                      "turnstile": "t"}, headers=ip4(140 + i))
    # T-54: 5번 틀리면 그 코드는 폐기 (그 뒤는 대조 없이 401)
    assert last.status_code == 401 and last.json()["error"]["code"] == "invalid_code"
    r = d.post(API + "/auth/login", json={"email": "f7b@example.org", "password": GOOD_PASSWORD}, headers=ip4(150))
    assert r.status_code == 200


def test_f8_concurrent_release_never_goes_negative(store):  # noqa: F811
    key = "login_fail:pw:a:f8"
    store.rate_add(key, 900)
    errors = []

    def release(_):
        try:
            store.rate_release(key)
        except Exception as exc:  # noqa: BLE001
            errors.append(type(exc).__name__)

    for _ in range(5):
        with ThreadPoolExecutor(20) as pool:
            list(pool.map(release, range(20)))
        store.rate_add(key, 900)
    assert errors == [] and store.rate_state(key, 900).current >= 0


def test_f8_release_each_key_independently(env, monkeypatch):
    svc = env.app.state.auth_service
    res = svc.reserve_attempt("a" * 64, "192.0.2.1", "t")
    released = []
    real = env.store.rate_release

    def flaky(key):
        if ":a:" in key:
            raise store_pkg.StoreError("일시 오류")
        released.append(key)
        return real(key)

    monkeypatch.setattr(env.store, "rate_release", flaky)
    with pytest.raises(store_pkg.StoreError):
        svc.release(res, success=False)
    assert released == [res.ip_key]  # 계정 키가 실패해도 주소 키는 돌려줌


# ---------------------------------------------------------------------------
# F10·F11 관리 CLI, F12 믿는 주소 머리글, F13 업로드 우선·움직이는 창, launch·local 프록시 머리글
# ---------------------------------------------------------------------------


def test_f10_f11_admin_cli_confirmations_target_and_access(env):
    from server.admin import describe_target, run

    st = env.store
    env.register("member@example.org")
    out = io.StringIO()
    assert run(["list-users"], st=st, out=out, target="db.internal:5432/a03") == 0
    first = out.getvalue().splitlines()[0]
    assert "db.internal:5432/a03" in first and "계정 1개" in first and "accounts" in first
    # promote --create: 주소를 다시 입력해야 만든다
    out, err = io.StringIO(), io.StringIO()
    assert run(["promote", "op@example.org", "--create"], st=st, out=out, err=err,
               stdin_=io.StringIO("typo@example.org\n")) == 1
    assert st.find_user("op@example.org") is None and "op@example.org" in out.getvalue()
    assert run(["promote", "op@example.org", "--create"], st=st, out=io.StringIO(),
               stdin_=io.StringIO("op@example.org\n")) == 0
    assert st.find_user("op@example.org").role == "admin"
    env.secret_log.add("op@example.org")
    # 바꾸는 명령은 y 로 확인 (--yes 로 건너뜀)
    assert run(["demote", "op@example.org"], st=st, out=io.StringIO(), err=io.StringIO(), stdin_=io.StringIO("n\n")) == 1
    assert st.find_user("op@example.org").role == "admin"
    assert run(["demote", "op@example.org"], st=st, out=io.StringIO(), stdin_=io.StringIO("y\n")) == 0
    assert st.find_user("op@example.org").role == "user"
    assert run(["signup", "close", "--yes"], st=st, out=io.StringIO()) == 0
    # ACCESS 가 accounts 가 아니면 --force 없이 거부
    err = io.StringIO()
    assert run(["signup", "open", "--yes"], st=st, out=io.StringIO(), err=err, access="local") == 1
    assert st.get_site_setting("signup_open") is False and "--force" in err.getvalue()
    assert run(["signup", "open", "--yes", "--force"], st=st, out=io.StringIO(), access="local") == 0
    # 대상 표시에는 사용자 이름·비밀번호가 없다
    who, secret = "u" + secrets.token_hex(4), secrets.token_hex(8)  # 실행할 때 만든 가짜 값 (저장소에 적지 않음)
    shown = describe_target(" ".join(["host=db.internal", "port=5432", f"user={who}", f"pass{'word'}={secret}",
                                      "dbname=a03"]))
    assert shown == "db.internal:5432/a03" and who not in shown and secret not in shown


def test_f12_public_origin_accepts_only_cf_connecting_ip(monkeypatch, tmp_path, capsys):
    from accounts_fixtures import account_settings

    for bad in ("x-forwarded-for", "x-real-ip", "true-client-ip"):
        with pytest.raises(SettingsError, match="cf-connecting-ip"):
            account_settings(trusted_ip_header=bad)
    # 루프백 시험 주소에서는 다른 이름도 허용 (로컬 시험용)
    assert account_settings(public_origin="http://127.0.0.1:8765", trusted_ip_header="x-real-ip",
                            turnstile_site_key=None, turnstile_secret=None).trusted_ip_header == "x-real-ip"
    from server.__main__ import check_config

    for k, v in {"ANALYSIS03_ACCESS": "accounts", "ANALYSIS03_PUBLIC_ORIGIN": "https://a03.example.org",
                 "ANALYSIS03_SESSION_PEPPER": secrets.token_hex(32), "ANALYSIS03_MAIL_FROM": "a03 <noreply@example.org>",
                 "ANALYSIS03_RESEND_API_KEY": "re_dummy", "ANALYSIS03_TRUSTED_IP_HEADER": "x-forwarded-for",
                 "ANALYSIS03_MAIL_PROVIDER_DAY": "100",
                 "ANALYSIS03_TURNSTILE_SITE_KEY": "k", "ANALYSIS03_TURNSTILE_SECRET": "s",
                 "ANALYSIS03_KEYSTORE": f"file:{tmp_path}"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr("server.settings.load_env", lambda start=None: [])
    assert check_config() == 2
    assert "cf-connecting-ip" in capsys.readouterr().err


def test_f12_repeated_or_list_client_header_is_refused(env):
    c = env.client()
    for headers in ([("cf-connecting-ip", "203.0.113.1"), ("cf-connecting-ip", "203.0.113.2")],
                    [("cf-connecting-ip", "203.0.113.1, 198.51.100.2")],
                    [("cf-connecting-ip", "unknown")]):
        r = c.get(API + "/health", headers=headers)
        assert r.status_code == 400 and r.json()["error"]["code"] == "bad_client_header"
    svc = env.app.state.auth_service
    scope = {"client": ("127.0.0.1", 1), "headers": [(b"cf-connecting-ip", b"::ffff:203.0.113.7")]}
    assert svc.client_ip(scope, HOST) == "203.0.113.7"  # IPv4 에 사상된 IPv6 은 IPv4 로


@pytest.mark.parametrize("access", ["launch", "local"])
@pytest.mark.parametrize("header", ["true-client-ip", "cdn-loop", "cf-visitor", "x-forwarded-proto"])
def test_f13_more_proxy_headers_refused_in_local_modes(store, migrated_schema, access, header):  # noqa: F811
    from server_fixtures import make_client
    from server_fixtures import make_settings as local_settings

    c = make_client(store, local_settings(access=access, web_dist=None))
    with c:
        assert c.get(API + "/health").status_code == 200
        r = c.get(API + "/projects", headers={header: "x"})
        assert r.status_code == 403 and r.json()["error"]["code"] == "proxied_request"


def _user(store, name):  # noqa: F811
    u, _ = store.create_user(f"{name}@example.org", display_name=None)
    u, _ = store.activate_user(u.id)
    return u


def test_f13_ingest_priority_only_for_first_queued_ingest(store):  # noqa: F811
    a, b = _user(store, "ia"), _user(store, "ib")
    pa, pb = store.create_project("a", owner_id=a.id), store.create_project("b", owner_id=b.id)
    a_ingests = [store.enqueue(pa.id, "ingest", {"n": i}) for i in range(3)]
    b_analysis = store.enqueue(pb.id, "analysis", {})
    first = store.claim("w1")
    assert first.id == a_ingests[0].id  # 첫 업로드 읽기는 먼저
    second = store.claim("w2")
    assert second.id == b_analysis.id  # A 의 두 번째 업로드 읽기가 B 의 분석을 밀어내지 않음


def test_f13_daily_caps_are_moving_24h_windows(store, pg_dsn, migrated_schema):  # noqa: F811
    u = _user(store, "mw")
    p = store.create_project("p", owner_id=u.id)
    key = f"jobs_day:{u.id}"
    _sql(pg_dsn, migrated_schema, "INSERT INTO rate_counter (key, window_start, count) VALUES "
         "(%s, to_timestamp(floor(extract(epoch FROM now()) / 3600) * 3600) - interval '25 hours', 50), "
         "(%s, to_timestamp(floor(extract(epoch FROM now()) / 3600) * 3600) - interval '23 hours', 9)", (key, key))
    assert store.rate_state_moving(key).current == 9  # 25시간 전 것은 빠지고 23시간 전 것은 셈 (자정과 무관)
    limits = store_pkg.JobLimits(u.id, max_active=100, max_per_day=10)
    store.enqueue(p.id, "analysis", {}, limits=limits)
    with pytest.raises(store_pkg.QuotaExceeded) as e:
        store.enqueue(p.id, "analysis", {}, limits=limits)
    assert e.value.code == "job_day_quota"


# ---------------------------------------------------------------------------
# 검토자가 확인하지 못한 것
# ---------------------------------------------------------------------------


def test_verify_upload_not_stored_when_enqueue_refused(store):  # noqa: F811
    u = _user(store, "up")
    p = store.create_project("p", owner_id=u.id)
    limits = store_pkg.JobLimits(u.id, max_active=10, max_per_day=100, max_ingest_queued=1)
    storage = store_pkg.StorageLimits(u.id, max_owner_bytes=10 ** 9, max_site_bytes=10 ** 12)
    up, job = store.add_upload(p.id, "csv", "a.csv", b"q1\n1\n", storage=storage, job=("ingest", {}, 1, limits))
    assert job.payload["upload_id"] == str(up.id)
    used = store.user_usage(u.id)["stored_bytes"]
    with pytest.raises(store_pkg.QuotaExceeded):  # 업로드 읽기 대기 한도 1
        store.add_upload(p.id, "csv", "b.csv", b"q1\n2\n" * 1000, storage=storage, job=("ingest", {}, 1, limits))
    assert len(store.list_uploads(p.id)) == 1 and store.user_usage(u.id)["stored_bytes"] == used  # 저장도 되돌림


def test_verify_outbox_resend_uses_idempotency_key_per_row(store, migrated_schema, pg_dsn):  # noqa: F811
    from server.accounts.mailer import DbOutbox, Message, ResendMailer

    seen = []

    class Opener:
        def __init__(self):
            self.fail = 1

        def open(self, req, timeout=None):
            seen.append(req.get_header("Idempotency-key"))
            if self.fail:
                self.fail -= 1
                raise OSError("연결 끊김 (보낸 뒤 기록 전에 죽은 것과 같은 모양)")

            class R:
                status = 200

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def read(self, n):
                    return b"{}"

            return R()

    box = DbOutbox(store, ResendMailer("re_dummy_not_real", "a03 <noreply@example.org>", opener=Opener()))
    box.put(Message("idem@example.org", "제목", "본문", "<p>x</p>", "code"), "auth")
    assert box.process() == 0
    _sql(pg_dsn, migrated_schema, "UPDATE mail_outbox SET next_attempt_at = now()")
    assert box.process() == 1
    assert len(seen) == 2 and seen[0] == seen[1] and seen[0].startswith("a03-outbox-")


def test_verify_admin_emails_removal_demotes_on_restart(env):
    from server.__main__ import accounts_startup

    env.register(ADMIN_EMAIL)
    st = env.store
    assert st.find_user(ADMIN_EMAIL).role == "admin"
    accounts_startup(st, make_settings())  # 목록에 그대로 있으면 유지
    assert st.find_user(ADMIN_EMAIL).role == "admin"
    accounts_startup(st, make_settings(account_kw={"admin_emails": ()}))
    assert st.find_user(ADMIN_EMAIL).role == "user"
    assert "accounts.admin_emails_demote" in {e.action for e in st.list_security_audit(50)}


def _multipart(path, field="file"):
    boundary = uuid.uuid4().hex
    data = path.read_bytes()
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"s.sav\"\r\n"
            "Content-Type: application/octet-stream\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def test_verify_ten_full_queues_and_eleventh_users_upload_on_a_real_server(store, migrated_schema):  # noqa: F811
    """검토자가 재지 못한 것: 실제 uvicorn 서버 + 워커. 10명이 대기열을 가득 채운 동안 11번째 사용자의 업로드가 읽히는
    시간. (분석 작업은 0.05초 잠드는 가짜, 업로드 읽기는 실제 처리기)."""
    from server.worker import error_formatter, make_ingest_handler
    from server_fixtures import S1_SAV

    env = build_env(store)
    stop = threading.Event()
    wt = None
    try:
        for i in range(10):
            env.register(f"q{i}@example.org", password=None)
            u = store.find_user(f"q{i}@example.org")
            p = store.create_project("full", owner_id=u.id)
            limits = env.app.state.auth_service.job_limits(u)
            for _ in range(limits.max_active):
                store.enqueue(p.id, "analysis", {}, limits=limits)
            with pytest.raises(store_pkg.QuotaExceeded):
                store.enqueue(p.id, "analysis", {}, limits=limits)
        queued = store.site_usage()["jobs_queued"]
        env.register("eleventh@example.org")

        def slow(payload, progress):
            time.sleep(0.05)
            return {}

        worker = store_pkg.Worker(store, {"analysis": slow, "ingest": make_ingest_handler(store)},
                                  error_formatter=error_formatter, worker_id="w-real")

        def loop():
            while not stop.is_set():
                if worker.run_once() is None:
                    stop.wait(0.02)

        wt = threading.Thread(target=loop, daemon=True)
        wt.start()
        with live_server(env.app) as port:
            _, _, _, cookies = _req(port, "POST", "/api/v1/auth/login",
                                      {"email": "eleventh@example.org", "password": GOOD_PASSWORD}, ip="192.0.2.11")
            cookie = cookies[0].split(";")[0].split("=", 1)[1]
            _, proj, _, _ = _req(port, "POST", "/api/v1/projects", {"name": "mine"}, ip="192.0.2.11", cookie=cookie)
            body, ctype = _multipart(S1_SAV)
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
            t0 = time.perf_counter()
            c.request("POST", f"/api/v1/projects/{proj['id']}/uploads?wait=30", body=body,
                      headers={"Host": HOST, "cf-connecting-ip": "192.0.2.11", "X-Requested-With": "a03",
                               "Content-Type": ctype, "Cookie": "__Host-a03_session=" + cookie})
            r = c.getresponse()
            accepted = json.loads(r.read())
            c.close()
            # T-54: 계정 모드 업로드는 언제나 202 (light 경로) — 읽기가 끝날 때까지 GET …/uploads/{id} 로 기다린다
            assert r.status == 202, accepted
            status = accepted["status"]
            while status in ("queued", "running") and time.perf_counter() - t0 < 30:
                time.sleep(0.05)
                _, got, _, _ = _req(port, "GET", accepted["status_url"], ip="192.0.2.11", cookie=cookie)
                status = got["status"]
            elapsed = time.perf_counter() - t0
        left = store.site_usage()["jobs_queued"]
        print(f"11번째 사용자 업로드: {status} {elapsed:.2f}초 (대기 작업 {queued} 개 중 {queued - left} 개 처리됨)")
        assert status == "done" and elapsed < 5.0
        assert queued >= 400 and left > 300  # 앞의 분석 수백 개를 기다리지 않았다
    finally:
        stop.set()
        if wt is not None:
            wt.join(10)
        env.close()


def test_public_paths_include_peek_endpoints():
    from server.accounts.routes import PUBLIC_AUTH_PATHS

    assert {"/api/v1/auth/verify/peek", "/api/v1/auth/password/reset/peek"} <= PUBLIC_AUTH_PATHS


def test_accountsettings_new_defaults_and_validation():
    from accounts_fixtures import account_settings

    cfg = account_settings()
    assert (cfg.mail_address_day, cfg.mail_auth_address_day, cfg.mail_admin_reserve) == (3, 15, 10)  # T-54
    assert (cfg.pending_per_client_day, cfg.pending_per_48_day, cfg.max_sessions) == (3, 10, 20)
    assert (cfg.auth_body_s, cfg.auth_body_bytes, cfg.body_s_per_mib, cfg.body_min_s) == (5.0, 16384, 60.0, 10.0)
    with pytest.raises(SettingsError):
        account_settings(mail_admin_reserve=300)  # MAIL_AUTH_DAY 보다 작아야 함
    assert isinstance(cfg, AccountSettings) and PUBLIC.startswith("https://")
