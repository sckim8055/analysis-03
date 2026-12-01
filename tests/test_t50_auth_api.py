"""T-50: 계정 모드 API 전체 흐름 (가입·확인·로그인·코드·재설정·세션·CSRF·쿠키·관리자·계정 삭제·한도·로그).

메일은 RecordingMailer (실제 발송 없음), Turnstile 은 가짜 검증기 (실제 접속 없음). 모든 시험이 끝날 때 그 시험의 로그
전체에 이메일·비밀번호·토큰·코드·쿠키가 없는지 본다 (autouse ``_no_secrets_in_logs``).
"""

from __future__ import annotations

import statistics
import time
import uuid

import pytest
from t54_helpers import upload_and_wait
from accounts_fixtures import (
    ADMIN_EMAIL,
    API,
    COOKIE,
    GOOD_PASSWORD,
    PUBLIC,
    assert_logs_clean,
    build_env,
    log_capture,  # noqa: F401
)
from server_fixtures import S1_SAV, ingest_worker
from store_fixtures import connect_raw, migrated_schema, pg_dsn, pg_schema, store  # noqa: F401

from server.settings import Quotas

OTHER_PASSWORD = "another fine passphrase 9"


@pytest.fixture
def env(store, migrated_schema, log_capture):  # noqa: F811
    """계정 모드 앱. 끝날 때 이 시험의 로그 전체에 비밀 값이 없는지 본다."""
    e = build_env(store)
    yield e
    e.close()
    assert_logs_clean(log_capture, e.secret_log)


def _cookie_value(resp) -> str | None:
    for c in resp.headers.get_list("set-cookie"):
        if c.startswith(COOKIE + "="):
            return c.split(";", 1)[0].split("=", 1)[1]
    return None


def _set_cookie_session(client, value: str) -> None:
    client.cookies.clear()
    client.cookies.set(COOKIE, value, domain="a03.example.org", path="/")


# ---------------------------------------------------------------------------
# 가입·확인·내 계정
# ---------------------------------------------------------------------------


def test_signup_verify_me_and_cookie_attributes(env):
    c = env.client()
    r = env.signup(c, "Alice@Example.org")  # T-53: 표시 이름·약관 동의는 확인 화면에서
    assert r.status_code == 202 and r.json()["status"] == "accepted"
    assert r.headers["cache-control"] == "no-store"
    mail = env.last_mail("alice@example.org", "verify")
    assert mail is not None and f"{PUBLIC}/#/verify?token=" in mail.text
    assert "<img" not in mail.html and "http://" not in mail.html and "<script" not in mail.html
    # 확인 전에는 아무것도 못 함 (T-52: 가입은 비밀번호를 받지 않으므로 로그인은 없는 계정과 같은 401)
    r = c.post(API + "/auth/login", json={"email": "alice@example.org", "password": GOOD_PASSWORD})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_credentials"
    assert c.get(API + "/projects").status_code == 401
    token = env.token_of("alice@example.org", "verify")
    r = env.verify(c, token, display_name="앨리스")
    assert r.status_code == 200
    me = r.json()
    assert me["email"] == "alice@example.org" and me["display_name"] == "앨리스" and me["role"] == "user"
    # T-52: 확인한 지 24시간이 안 된 새 계정은 낮은 한도 (projects 2)
    assert me["access_mode"] == "accounts" and me["quotas"]["projects"] == 2 and me["usage"]["projects"] == 0
    # T-55 (F3a): 비밀번호는 확인 화면에서 함께 정한다 (코드만 쓰는 계정 없음)
    assert me["new_account"] is True and me["first_password_allowed"] is False and me["has_password"] is True
    cookie = [h for h in r.headers.get_list("set-cookie") if h.startswith(COOKIE)][0]
    attrs = {a.strip().split("=")[0].lower() for a in cookie.split(";")[1:]}
    assert {"httponly", "secure", "samesite", "path", "max-age"} <= attrs and "domain" not in attrs
    assert "SameSite=Strict" in cookie and "Path=/" in cookie
    assert len(_cookie_value(r)) >= 43  # 256비트
    # 토큰은 한 번만
    r2 = env.verify(env.client(), token)
    assert r2.status_code == 400 and r2.json()["error"]["code"] == "invalid_token"
    assert c.get(API + "/auth/me").json()["id"] == me["id"]
    # PATCH me
    assert c.patch(API + "/auth/me", json={"display_name": "A"}).json()["display_name"] == "A"


def test_signup_rejects_password_field(env):
    """T-52: 가입은 비밀번호를 받지 않는다 (모르는 필드 → 422). 자세한 공격 재현은 tests/test_t52_security.py."""
    c = env.client()
    r = env.signup(c, "pw@example.org", password=GOOD_PASSWORD)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"
    assert env.last_mail("pw@example.org", "verify") is None


def test_tokens_and_codes_are_stored_only_as_hmac(env, pg_dsn, migrated_schema):  # noqa: F811
    c = env.register("hmac@example.org")
    c.post(API + "/auth/code/request", json={"email": "hmac@example.org"})
    code = env.code_of("hmac@example.org")
    with connect_raw(pg_dsn, migrated_schema) as conn:
        rows = conn.execute("SELECT token_hmac FROM auth_token").fetchall()
        srows = conn.execute("SELECT token_hmac FROM session").fetchall()
        users = conn.execute("SELECT email_enc, email_hmac, password_hash FROM app_user").fetchall()
        audit = conn.execute("SELECT detail::text FROM audit").fetchall()
    stored = " ".join(r[0] for r in rows + srows)
    for v in env.secret_log.values | {code}:
        assert v not in stored
    raw = b"".join(bytes(u[0]) for u in users)
    assert b"hmac@example.org" not in raw and all(u[2].startswith("$argon2id$v=19$m=65536,t=3,p=1$") for u in users)
    assert all("hmac@example.org" not in a[0] for a in audit)


def test_password_rules(env):
    # T-55 (F3a): 비밀번호는 확인 화면에서 정한다 — 규칙에 걸리면 422 이고 링크(토큰)는 쓰지 않은 채 남는다
    c = env.client()
    assert env.signup(c, "rules@example.org").status_code == 202
    token = env.token_of("rules@example.org", "verify")
    cases = {"short": "password_too_short", "x" * 201: "password_too_long", "1234567890": "password_too_common",
             "rules@example.org": "password_like_email", "RULES": "password_too_short",
             "ｐａｓｓｗｏｒｄ１２３": "password_too_common"}  # NFKC: 전각 → password123
    for pw, code in cases.items():
        r = env.verify(c, token, password=pw)
        assert r.status_code == 422 and r.json()["error"]["code"] == code, (pw, r.text)
    assert env.verify(c, token).status_code == 200
    env.secret_log.add("rules2" + "-local")
    assert env.register("rules2@example.org", password="rules2" + "-local")
    # 로컬 부분과 같음
    d = env.client()
    assert env.signup(d, "longlocalpart@example.org").status_code == 202
    r = env.verify(d, env.token_of("longlocalpart@example.org", "verify"), password="LongLocalPart")
    assert r.json()["error"]["code"] == "password_like_email"
    # 비밀번호 없이 확인할 수 없음 (모르는 필드가 아니라 빠진 필드 → 422)
    r = env.verify(d, env.token_of("longlocalpart@example.org", "verify"), password=None)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"


def test_terms_must_be_current_and_accepted(env):
    """T-53: 약관 동의는 확인할 때 (가입 요청의 약관 필드는 모르는 필드 422)."""
    c = env.client()
    r = c.post(API + "/auth/signup", json={"email": "t@example.org", "accept_terms": True, "terms_version": "0" * 16})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"
    assert env.signup(c, "t@example.org").status_code == 202
    token = env.token_of("t@example.org", "verify")
    body = {"token": token, "accept_terms": False, "terms_version": "0" * 16, "password": GOOD_PASSWORD}
    r = c.post(API + "/auth/verify", json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "terms_not_accepted"
    r = c.post(API + "/auth/verify", json={**body, "accept_terms": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "terms_outdated"
    assert env.verify(c, token).status_code == 200  # 토큰은 쓰지 않은 채 남아 있었음
    legal = c.get(API + "/legal").json()
    assert "초안 — 운영자가 확정해야 함" in legal["terms"] and "초안 — 운영자가 확정해야 함" in legal["privacy"]
    assert len(legal["version"]) == 16


# ---------------------------------------------------------------------------
# 계정 알아내기 막기
# ---------------------------------------------------------------------------


def _timed(fn, n=7):
    out = []
    for _ in range(n):
        t0 = time.perf_counter()
        r = fn()
        out.append(time.perf_counter() - t0)
        assert r.status_code == 202
    return statistics.median(out), r


def test_enumeration_resistance_same_status_body_and_comparable_time(env):
    env.register("known@example.org")
    env.signup(env.client(), "pending@example.org")  # 확인 안 한 계정
    c = env.client()
    bodies = {}
    for path in ("/auth/signup", "/auth/resend-verification", "/auth/code/request", "/auth/password/reset-request"):
        for email in ("known@example.org", "pending@example.org", "nobody@example.org", "not-an-email"):
            if path == "/auth/signup":
                if email == "not-an-email":
                    continue
                r = env.signup(c, email)
            else:
                r = c.post(API + path, json={"email": email})
            bodies.setdefault(path, set()).add((r.status_code, r.text))
    for path, seen in bodies.items():
        assert len(seen) == 1, (path, seen)
        assert next(iter(seen))[0] == 202
    # 시간: 있는 주소와 없는 주소의 중앙값 차이가 30ms 미만 (메일은 가짜, 비밀번호 없는 요청)
    def signup(email):
        return lambda: c.post(API + "/auth/signup", json={"email": email})

    for make in (signup, lambda e: (lambda: c.post(API + "/auth/password/reset-request", json={"email": e}))):
        t_known, _ = _timed(make("known@example.org"))
        t_none, _ = _timed(make(f"n{uuid.uuid4().hex[:8]}@example.org"))
        assert abs(t_known - t_none) < 0.030, (t_known, t_none)


def test_login_failure_same_for_unknown_and_wrong_password(env):
    env.register("lf@example.org")
    c = env.client()
    a = c.post(API + "/auth/login", json={"email": "lf@example.org", "password": "wrong password 123"})
    b = c.post(API + "/auth/login", json={"email": "nobody2@example.org", "password": "wrong password 123"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


# ---------------------------------------------------------------------------
# 로그인 실패 물러서기, Turnstile
# ---------------------------------------------------------------------------


def test_login_backoff_after_five_failures_and_never_permanent(env, pg_dsn, migrated_schema):  # noqa: F811
    env.register("bo@example.org")
    c = env.client()
    for _ in range(5):
        r = c.post(API + "/auth/login", json={"email": "bo@example.org", "password": "wrong password 123"})
        assert r.status_code == 401
    # T-54 (N4): 계정 물러서기 중에도 거부하지 않는다 — Turnstile 을 요구하고 (남이 틀린 비밀번호로 주인을 잠그지 못하게)
    # 통과하면 검증한다
    r = c.post(API + "/auth/login", json={"email": "bo@example.org", "password": GOOD_PASSWORD})
    assert r.status_code == 400 and r.json()["error"]["code"] == "turnstile_required"
    r = c.post(API + "/auth/login", json={"email": "bo@example.org", "password": "wrong password 123", "turnstile": "t"})
    assert r.status_code == 401  # 틀린 비밀번호는 여전히 틀림 (검증함)
    r = c.post(API + "/auth/login", json={"email": "bo@example.org", "password": GOOD_PASSWORD, "turnstile": "t"})
    assert r.status_code == 200
    # 실패가 아주 많아도 기다림은 15분을 넘지 않는다
    from server.accounts.service import backoff_seconds

    assert [backoff_seconds(n) for n in (4, 5, 6, 7)] == [0, 30, 60, 120] and backoff_seconds(10 ** 6) == 900


class FakeTurnstile:
    def __init__(self) -> None:
        self.calls = 0

    def verify(self, token, ip) -> bool:
        self.calls += 1
        return token == "good-turnstile"


def test_turnstile_on_signup_code_reset_and_login_after_failures(store, migrated_schema, log_capture):  # noqa: F811
    env = build_env(store, account_kw={"turnstile_site_key": "site-key", "turnstile_secret": "secret-x"})
    fake = FakeTurnstile()
    env.app.state.auth_service.turnstile = fake
    try:
        c = env.client()
        assert c.get(API + "/auth/config").json()["turnstile_site_key"] == "site-key"
        r = env.signup(c, "ts@example.org")
        assert r.status_code == 400 and r.json()["error"]["code"] == "turnstile_failed"
        assert env.signup(c, "ts@example.org", turnstile="good-turnstile").status_code == 202
        assert env.verify(c, env.token_of("ts@example.org", "verify")).status_code == 200  # T-55: 비밀번호와 함께
        for path in ("/auth/code/request", "/auth/password/reset-request", "/auth/resend-verification"):
            assert c.post(API + path, json={"email": "ts@example.org"}).status_code == 400
            assert c.post(API + path, json={"email": "ts@example.org", "turnstile": "good-turnstile"}).status_code == 202
        d = env.client()
        r = d.post(API + "/auth/login", json={"email": "ts@example.org", "password": GOOD_PASSWORD})
        assert r.status_code == 200  # 실패 전에는 Turnstile 없이
        with connect_raw(store_dsn(store), migrated_schema) as conn:
            conn.execute("INSERT INTO rate_counter (key, window_start, count, last_at) "
                         "SELECT key, window_start, 5, now() - interval '1 hour' FROM rate_counter LIMIT 0")
        svc = env.app.state.auth_service
        mac = store.email_hmac("ts@example.org")
        for _ in range(5):
            svc.record_failure(mac, "testclient")
        with connect_raw(store_dsn(store), migrated_schema) as conn:  # 물러서기는 지난 것으로
            conn.execute("UPDATE rate_counter SET last_at = last_at - interval '1 hour'")
        r = d.post(API + "/auth/login", json={"email": "ts@example.org", "password": GOOD_PASSWORD})
        assert r.status_code == 400 and r.json()["error"]["code"] == "turnstile_required"
        r = d.post(API + "/auth/login", json={"email": "ts@example.org", "password": GOOD_PASSWORD,
                                              "turnstile": "good-turnstile"})
        assert r.status_code == 200
    finally:
        env.close()
        assert_logs_clean(log_capture, env.secret_log)


def store_dsn(st) -> str:
    import os

    return os.environ["ANALYSIS03_TEST_DSN"]


# ---------------------------------------------------------------------------
# 이메일 코드 로그인
# ---------------------------------------------------------------------------


def test_code_login_single_use_attempts_expiry_and_request_limits(env, pg_dsn, migrated_schema):  # noqa: F811
    env.register("code@example.org")  # T-55: 코드만 쓰는 계정 없음 — 코드는 두 번째 방법
    c = env.client()
    assert c.post(API + "/auth/code/request", json={"email": "code@example.org"}).status_code == 202
    code = env.code_of("code@example.org")
    r = c.post(API + "/auth/code/login", json={"email": "code@example.org", "code": code})
    assert r.status_code == 200 and r.json()["has_password"] is True
    r = env.client().post(API + "/auth/code/login", json={"email": "code@example.org", "code": code})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_code"  # 한 번만
    # 틀린 코드 5번이면 코드가 폐기된다 (맞는 코드도 안 됨)
    c.post(API + "/auth/code/request", json={"email": "code@example.org"})
    code = env.code_of("code@example.org")
    wrong = "000000" if code != "000000" else "111111"
    d = c  # T-54 (N4): 코드는 그것을 요청한 브라우저(쿠키)에서만 대조한다
    for _ in range(5):
        with connect_raw(pg_dsn, migrated_schema) as conn:  # 실패 물러서기는 따로 시험 — 여기서는 코드의 시도 횟수만
            conn.execute("DELETE FROM rate_counter WHERE key LIKE 'login_fail:%%'")
        assert d.post(API + "/auth/code/login", json={"email": "code@example.org", "code": wrong}).status_code == 401
    with connect_raw(pg_dsn, migrated_schema) as conn:
        conn.execute("DELETE FROM rate_counter WHERE key LIKE 'login_fail:%%'")
    assert d.post(API + "/auth/code/login", json={"email": "code@example.org", "code": code}).status_code == 401
    # 요청 한도: (주소, 클라이언트) 마다 15분에 3번 (위에서 2번) → 3번째는 보냄, 4번째는 T-52: 보내지 않고 같은 202
    # (앞서 보낸 코드는 그대로 쓸 수 있음 — 막거나 없애지 않음)
    assert c.post(API + "/auth/code/request", json={"email": "code@example.org"}).status_code == 202
    third = env.code_of("code@example.org")
    n_sent = len(env.mailer.sent)
    r = c.post(API + "/auth/code/request", json={"email": "code@example.org"})
    assert r.status_code == 202 and len(env.mailer.sent) == n_sent
    # 없는 주소도 같은 답 (계정 여부를 알 수 없음)
    for _ in range(4):
        assert c.post(API + "/auth/code/request", json={"email": "ghost@example.org"}).status_code == 202
    assert d.post(API + "/auth/code/login", json={"email": "code@example.org", "code": third}).status_code == 200
    # 만료 (10분)
    with connect_raw(pg_dsn, migrated_schema) as conn:
        conn.execute("DELETE FROM rate_counter")
    c.post(API + "/auth/code/request", json={"email": "code@example.org"})
    code = env.code_of("code@example.org")
    with connect_raw(pg_dsn, migrated_schema) as conn:
        conn.execute("UPDATE auth_token SET expires_at = now() - interval '1 second' WHERE purpose = 'login_code'")
    assert c.post(API + "/auth/code/login", json={"email": "code@example.org", "code": code}).status_code == 401


def test_code_request_for_pending_account_sends_nothing(env):
    """T-53: 확인 전 계정에는 로그인 코드를 보내지 않는다 (같은 202; 확인 링크 + 약관 동의로만 활성이 됨)."""
    c = env.client()
    env.signup(c, "pc@example.org")
    r = c.post(API + "/auth/code/request", json={"email": "pc@example.org"})
    assert r.status_code == 202 and env.last_mail("pc@example.org", "code") is None
    r = c.post(API + "/auth/code/login", json={"email": "pc@example.org", "code": "123456"})
    assert r.status_code == 401


# ---------------------------------------------------------------------------
# 비밀번호 재설정·변경, 세션
# ---------------------------------------------------------------------------


def test_reset_revokes_all_sessions_and_is_single_use(env, pg_dsn, migrated_schema):  # noqa: F811
    a = env.register("reset@example.org")
    b = env.client()
    assert b.post(API + "/auth/login", json={"email": "reset@example.org", "password": GOOD_PASSWORD}).status_code == 200
    anon = env.client()
    anon.post(API + "/auth/password/reset-request", json={"email": "reset@example.org"})
    token = env.token_of("reset@example.org", "reset")
    mail = env.last_mail("reset@example.org", "reset")
    assert f"{PUBLIC}/#/reset?token=" in mail.text
    r = anon.post(API + "/auth/password/reset", json={"token": token, "new_password": "short", "email": "reset@example.org"})
    assert r.status_code == 422  # 규칙 위반은 토큰을 쓰지 않는다
    env.secret_log.add(OTHER_PASSWORD)
    r = anon.post(API + "/auth/password/reset", json={"token": token, "new_password": OTHER_PASSWORD, "email": "reset@example.org"})
    assert r.status_code == 200
    assert a.get(API + "/auth/me").status_code == 401 and b.get(API + "/auth/me").status_code == 401
    assert anon.get(API + "/auth/me").status_code == 200
    assert anon.post(API + "/auth/password/reset", json={"token": token, "new_password": OTHER_PASSWORD, "email": "reset@example.org"}).status_code == 400
    # 만료 (30분)
    anon.post(API + "/auth/password/reset-request", json={"email": "reset@example.org"})
    token2 = env.token_of("reset@example.org", "reset")
    with connect_raw(pg_dsn, migrated_schema) as conn:
        conn.execute("UPDATE auth_token SET expires_at = now() - interval '1 second' WHERE purpose = 'reset_password'")
    assert anon.post(API + "/auth/password/reset", json={"token": token2, "new_password": OTHER_PASSWORD, "email": "reset@example.org"}).status_code == 400


def test_password_change_rotates_and_revokes_others(env):
    a = env.register("chg@example.org")
    b = env.client()
    b.post(API + "/auth/login", json={"email": "chg@example.org", "password": GOOD_PASSWORD})
    old = a.cookies.get(COOKIE)
    r = a.post(API + "/auth/password/change", json={"current_password": "wrong password 1", "new_password": OTHER_PASSWORD})
    assert r.status_code == 403
    env.secret_log.add(OTHER_PASSWORD)
    r = a.post(API + "/auth/password/change", json={"current_password": GOOD_PASSWORD, "new_password": OTHER_PASSWORD})
    assert r.status_code == 200 and _cookie_value(r) != old
    assert a.get(API + "/auth/me").status_code == 200
    assert b.get(API + "/auth/me").status_code == 401
    stale = env.client()
    _set_cookie_session(stale, old)
    assert stale.get(API + "/auth/me").status_code == 401  # 회전 전 쿠키는 폐기됨


def test_passwordless_account_must_set_password_through_reset_link(env):
    """T-55 (F3a): 코드만 쓰는 계정은 없다 — 예전에 만든 비밀번호 없는 계정 (또는 ``promote --create``) 은 코드가 맞아도
    로그인하지 못하고 (403 password_setup_required) 재설정 링크에서 비밀번호를 만든 뒤에 코드 로그인도 쓸 수 있다."""
    env.register("codeonly@example.org")
    user = env.store.find_user("codeonly@example.org")
    env.store.set_password_hash(user.id, None)  # 예전 코드 전용 계정
    a = env.client()
    a.post(API + "/auth/code/request", json={"email": "codeonly@example.org"})
    r = a.post(API + "/auth/code/login", json={"email": "codeonly@example.org",
                                               "code": env.code_of("codeonly@example.org")})
    assert r.status_code == 403 and r.json()["error"]["code"] == "password_setup_required"
    assert a.get(API + "/auth/me").status_code == 401  # 세션을 주지 않음
    assert a.post(API + "/auth/password/reset-request", json={"email": "codeonly@example.org"}).status_code == 202
    env.secret_log.add(OTHER_PASSWORD)
    r = a.post(API + "/auth/password/reset", json={"token": env.token_of("codeonly@example.org", "reset"),
                                                   "new_password": OTHER_PASSWORD, "email": "codeonly@example.org"})
    assert r.status_code == 200 and r.json()["has_password"] is True
    b = env.client()
    b.post(API + "/auth/code/request", json={"email": "codeonly@example.org"})
    r = b.post(API + "/auth/code/login", json={"email": "codeonly@example.org",
                                               "code": env.code_of("codeonly@example.org")})
    assert r.status_code == 200


def test_session_rotation_on_login_and_logout(env):
    a = env.register("rot@example.org")
    first = a.cookies.get(COOKIE)
    r = a.post(API + "/auth/login", json={"email": "rot@example.org", "password": GOOD_PASSWORD})
    assert r.status_code == 200 and _cookie_value(r) != first
    stale = env.client()
    _set_cookie_session(stale, first)
    assert stale.get(API + "/auth/me").status_code == 401
    r = a.post(API + "/auth/logout", json={})
    assert r.status_code == 200 and "Max-Age=0" in r.headers["set-cookie"]
    assert a.get(API + "/auth/me").status_code == 401


def test_logout_all(env):
    a = env.register("all@example.org")
    b = env.client()
    b.post(API + "/auth/login", json={"email": "all@example.org", "password": GOOD_PASSWORD})
    assert a.post(API + "/auth/logout-all", json={}).json()["sessions"] == 2
    assert b.get(API + "/auth/me").status_code == 401


def test_session_idle_and_absolute_expiry(env, pg_dsn, migrated_schema):  # noqa: F811
    a = env.register("exp@example.org")
    assert a.get(API + "/auth/me").status_code == 200
    with connect_raw(pg_dsn, migrated_schema) as conn:
        conn.execute("UPDATE session SET last_seen_at = now() - interval '12 hours 1 minute'")
    assert a.get(API + "/auth/me").status_code == 401  # 유휴 12시간
    b = env.client()
    b.post(API + "/auth/login", json={"email": "exp@example.org", "password": GOOD_PASSWORD})
    with connect_raw(pg_dsn, migrated_schema) as conn:
        conn.execute("UPDATE session SET expires_at = now() - interval '1 second' WHERE revoked_at IS NULL")
    assert b.get(API + "/auth/me").status_code == 401  # 절대 14일
    with connect_raw(pg_dsn, migrated_schema) as conn:
        row = conn.execute("SELECT max(expires_at - created_at) FROM session").fetchone()
    assert row[0].days == 14 or row[0].total_seconds() < 0


# ---------------------------------------------------------------------------
# CSRF, Bearer, Host, 공개 경로
# ---------------------------------------------------------------------------


def test_csrf_matrix(env):
    a = env.register("csrf@example.org")
    url = API + "/projects"
    cases = [
        ({}, 403),  # X-Requested-With 없음
        ({"X-Requested-With": "XMLHttpRequest"}, 403),
        ({"X-Requested-With": "a03", "Origin": "https://evil.example.org"}, 403),
        ({"X-Requested-With": "a03", "Origin": "null"}, 403),
        ({"X-Requested-With": "a03", "Sec-Fetch-Site": "cross-site"}, 403),
        ({"X-Requested-With": "a03", "Origin": PUBLIC}, 201),
        ({"X-Requested-With": "a03", "Origin": PUBLIC, "Sec-Fetch-Site": "same-origin"}, 201),
        ({"X-Requested-With": "a03"}, 201),  # Origin 없음 (같은 출처 GET 이 아닌 fetch 도 보통 붙지만 없어도 됨)
    ]
    del a.headers["X-Requested-With"]
    for i, (headers, status) in enumerate(cases):
        r = a.post(url, json={"name": f"p{i}"}, headers=headers)
        assert r.status_code == status, (headers, r.text)
        if status == 403:
            assert r.json()["error"]["code"] == "csrf_failed"
        else:  # T-52: 새 계정 프로젝트 한도 2 — 만든 것은 지운다
            assert a.request("DELETE", f"{url}/{r.json()['id']}", json={},
                             headers={"X-Requested-With": "a03"}).status_code == 200
    # 로그인도 (로그인 CSRF)
    anon = env.client()
    del anon.headers["X-Requested-With"]
    r = anon.post(API + "/auth/login", json={"email": "csrf@example.org", "password": GOOD_PASSWORD})
    assert r.status_code == 403
    # 로컬 Host 에서는 http://<Host> 출처
    local = env.client()
    r = local.post("http://127.0.0.1:8765" + API + "/auth/login",
                   json={"email": "csrf@example.org", "password": GOOD_PASSWORD},
                   headers={"Origin": "http://127.0.0.1:8765"})
    assert r.status_code == 200
    r = local.post("http://127.0.0.1:8765" + API + "/auth/login",
                   json={"email": "csrf@example.org", "password": GOOD_PASSWORD}, headers={"Origin": PUBLIC})
    assert r.status_code == 403


def test_bearer_launch_and_local_session_refused(env):
    anon = env.client()
    tok = env.settings.token
    r = anon.get(API + "/projects", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "bearer_not_accepted"
    a = env.register("bearer@example.org")
    r = a.get(API + "/projects", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401  # 쿠키가 있어도 Bearer 머리글은 거부
    for body in ({"code": "x" * 20}, {"mode": "local"}):
        r = anon.post(API + "/session", json=body)
        assert r.status_code == 403 and r.json()["error"]["code"] == "launch_disabled"


def test_public_host_hardening(env):
    anon = env.client()
    r = anon.get(API + "/health")
    assert r.json() == {"status": "ok"} and r.headers["strict-transport-security"] == "max-age=31536000"
    local = anon.get("http://127.0.0.1:8765" + API + "/health")
    assert "version" in local.json() and "strict-transport-security" not in local.headers
    r = anon.get("/robots.txt")
    assert r.status_code == 200 and "Disallow: /" in r.text
    r = anon.get(API + "/health", headers={"Host": "evil.example.org"})
    assert r.status_code == 400
    for path in ("/auth/login", "/auth/signup"):
        r = anon.post(API + path, json={"email": 1})
        assert r.headers["cache-control"] == "no-store"


def test_trusted_ip_header_only_for_public_host(store, migrated_schema):  # noqa: F811
    env = build_env(store, account_kw={"trusted_ip_header": "cf-connecting-ip", "auth_per_minute": 3})
    try:
        svc = env.app.state.auth_service
        pub = {"client": ("127.0.0.1", 1), "headers": [(b"cf-connecting-ip", b"203.0.113.9")]}
        assert svc.client_ip(pub, "a03.example.org") == "203.0.113.9"
        assert svc.client_ip(pub, "127.0.0.1:8765") == "127.0.0.1"  # 로컬 Host: 머리글 무시
        from server.accounts.service import ClientHeaderError

        bad = {"client": ("127.0.0.1", 1), "headers": [(b"cf-connecting-ip", b"not-an-ip")]}
        with pytest.raises(ClientHeaderError):  # T-53: 주소가 아니면 400 (예전: 소켓 주소로 — 모두가 한 묶음)
            svc.client_ip(bad, "a03.example.org")
        c = env.client()
        codes = [c.post(API + "/auth/login", json={"email": "x@example.org", "password": "p" * 12},
                        headers={"cf-connecting-ip": "203.0.113.9"}).status_code for _ in range(4)]
        assert codes[:3] == [401, 401, 401] and codes[3] == 429
        r = c.post(API + "/auth/login", json={"email": "x@example.org", "password": "p" * 12},
                   headers={"cf-connecting-ip": "203.0.113.10"})
        assert r.status_code == 401  # 다른 주소는 따로 센다
    finally:
        env.close()


def test_credential_limit_does_not_count_normal_auth_reads(store, migrated_schema):  # noqa: F811
    env = build_env(store, account_kw={"auth_per_minute": 4})
    try:
        # signup + verify (T-55: 비밀번호도 함께) = 2 (legal 은 세지 않음)
        a = env.register("reads@example.org", headers={"cf-connecting-ip": "203.0.113.44"})
        assert all(a.get(API + "/auth/me", headers={"cf-connecting-ip": "203.0.113.44"}).status_code == 200
                   for _ in range(10))
        codes = [a.post(API + "/auth/reauth", json={"password": "wrong password 1"},
                        headers={"cf-connecting-ip": "203.0.113.44"}).status_code for _ in range(3)]
        assert codes == [403, 403, 429]
    finally:
        env.close()


def test_request_rate_limit_per_address(store, migrated_schema):  # noqa: F811
    env = build_env(store, account_kw={"requests_per_minute": 5})
    try:
        c = env.client()
        codes = [c.get(API + "/health").status_code for _ in range(7)]
        assert codes[:5] == [200] * 5 and codes[5:] == [429, 429]
        r = c.get(API + "/legal")
        assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
    finally:
        env.close()


# ---------------------------------------------------------------------------
# 메일 한도
# ---------------------------------------------------------------------------


def test_mail_caps_site_and_address(store, migrated_schema, log_capture):  # noqa: F811
    env = build_env(store, account_kw={"mail_signup_day": 3, "mail_address_day": 2})
    try:
        c = env.client()
        for i in range(3):  # T-53: 클라이언트마다 하루 대기 계정 3개 — 주소를 달리해 사이트 한도만 본다
            assert env.signup(c, f"m{i}@example.org", headers={"cf-connecting-ip": f"203.0.113.{i + 1}"}).status_code == 202
        assert len(env.mailer.sent) == 3
        r = env.signup(c, "m9@example.org", headers={"cf-connecting-ip": "198.51.100.9"})
        assert r.status_code == 202 and len(env.mailer.sent) == 3  # 사이트 한도: 보내지 않지만 같은 답
        alerts = [e for e in store.list_security_audit(50) if e.action == "alert.mail_site_cap"]
        assert len(alerts) == 1
    finally:
        env.close()
    env2 = build_env(store, account_kw={"mail_signup_day": 1000, "mail_address_day": 2})
    try:
        with connect_raw(store_dsn(store), store.schema) as conn:
            conn.execute("DELETE FROM rate_counter")
        c = env2.client()
        for _ in range(4):
            assert env2.signup(c, "same@example.org").status_code == 202
            with connect_raw(store_dsn(store), store.schema) as conn:  # 10분에 한 번 규칙은 따로 시험 (T-52)
                conn.execute("UPDATE auth_token SET created_at = created_at - interval '11 minutes'")
        assert len([m for m in env2.mailer.sent if m.to == "same@example.org"]) == 2
    finally:
        env2.close()


# ---------------------------------------------------------------------------
# 관리자
# ---------------------------------------------------------------------------


def test_admin_flow_reauth_and_no_project_data(env, pg_dsn, migrated_schema):  # noqa: F811
    # 계정 모드 전의 프로젝트 (소유자 없음) — T-52: 확인할 때 넘기지 않는다 (CLI assign-orphans 로만)
    legacy = env.store.create_project("legacy")
    user = env.register("u1@example.org")
    pid = user.post(API + "/projects", json={"name": "secret-project"}).json()["id"]
    admin = env.register(ADMIN_EMAIL)
    me = admin.get(API + "/auth/me").json()
    assert me["role"] == "admin"
    assert env.store.project_owner(legacy.id) is None
    assert env.store.assign_orphan_projects(uuid.UUID(me["id"])) == 1
    assert env.store.assign_orphan_projects(uuid.UUID(me["id"])) == 0  # 멱등
    users = admin.get(API + "/admin/users").json()["users"]
    assert {u["email"] for u in users} == {"u1@example.org", ADMIN_EMAIL}
    assert all("password_hash" not in u and "$argon2" not in str(u) for u in users)
    # 관리자도 다른 사람의 프로젝트는 못 읽는다 (프로젝트 경로는 소유자만)
    assert admin.get(f"{API}/projects/{pid}").status_code == 404
    assert "secret-project" not in admin.get(API + "/admin/usage").text
    uid = next(u["id"] for u in users if u["email"] == "u1@example.org")
    # 사용 중지 → 그 사용자의 세션이 끊김, 로그인 불가
    r = admin.post(f"{API}/admin/users/{uid}/disable", json={})
    assert r.status_code == 200 and r.json()["changed"] is True
    assert user.get(API + "/auth/me").status_code == 401
    r = env.client().post(API + "/auth/login", json={"email": "u1@example.org", "password": GOOD_PASSWORD})
    # T-52: 사용 중지 계정도 틀린 비밀번호와 같은 401 (비밀번호가 맞았는지 알리지 않음)
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_credentials"
    assert admin.post(f"{API}/admin/users/{me['id']}/disable", json={}).status_code == 409
    assert admin.post(f"{API}/admin/users/{uid}/enable", json={}).json()["changed"] is True
    # 한도 재정의
    r = admin.put(f"{API}/admin/users/{uid}/quotas", json={"overrides": {"projects": 1}})
    assert r.status_code == 200 and r.json()["quotas"]["projects"] == 1
    assert admin.put(f"{API}/admin/users/{uid}/quotas", json={"overrides": {"nope": 1}}).status_code == 422
    # 사이트 설정: 가입 닫기
    assert admin.put(API + "/admin/settings", json={"signup_open": False}).json() == {"signup_open": False}
    r = env.signup(env.client(), "late@example.org")
    assert r.status_code == 403 and r.json()["error"]["code"] == "signup_closed"
    usage = admin.get(API + "/admin/usage").json()
    assert usage["site"]["users_active"] == 2 and usage["site"]["projects"] == 2
    audit = admin.get(API + "/admin/audit").json()["entries"]
    actions = {e["action"] for e in audit}
    assert {"account.signup", "account.verify", "auth.login", "admin.user_status", "admin.user_quotas",
            "admin.site_setting", "accounts.assign_orphans"} <= actions
    assert all("@" not in str(e["detail"]) for e in audit), [e for e in audit if "@" in str(e["detail"])]
    # 재인증: 15분이 지나면 관리자 경로 403 reauth_required → /auth/reauth 뒤 다시 됨
    with connect_raw(pg_dsn, migrated_schema) as conn:
        conn.execute("UPDATE session SET auth_at = now() - interval '16 minutes'")
    r = admin.get(API + "/admin/users")
    assert r.status_code == 403 and r.json()["error"]["code"] == "reauth_required"
    assert admin.post(API + "/auth/reauth", json={"password": "wrong password 0"}).status_code == 403
    r = admin.post(API + "/auth/reauth", json={"password": GOOD_PASSWORD})
    assert r.status_code == 200
    assert admin.get(API + "/admin/users").status_code == 200


def test_user_cap_counts_verified_only_and_alerts(store, migrated_schema):  # noqa: F811
    # T-52: 확인한 계정만 세고, 저장된 가입 열림 설정을 바꾸지 않는다 (정원이 나면 저절로 다시 받음)
    env = build_env(store, account_kw={"max_users": 2})
    try:
        c = env.client()
        env.register("c1@example.org", password=None)
        assert env.signup(c, "p1@example.org").status_code == 202  # 확인 전 — 세지 않음
        assert env.signup(c, "p2@example.org").status_code == 202
        env.register("c2@example.org", password=None)
        r = env.signup(c, "c3@example.org")
        assert r.status_code == 403 and r.json()["error"]["code"] == "signup_full"
        assert "가입 정원이 찼습니다" in r.json()["error"]["message"]
        assert store.get_site_setting("signup_open", True) is True
        assert any(e.action == "alert.user_cap" for e in store.list_security_audit(20))
        # 정원이 차면 대기 계정의 확인도 정원을 넘기지 않는다 (링크는 남음)
        r = env.verify(c, env.token_of("p1@example.org", "verify"))
        assert r.status_code == 403 and r.json()["error"]["code"] == "signup_full"
    finally:
        env.close()


# ---------------------------------------------------------------------------
# 계정 삭제
# ---------------------------------------------------------------------------


def test_delete_me_shreds_project_keys_and_personal_data(env, pg_dsn, migrated_schema):  # noqa: F811
    a = env.register("gone@example.org")
    pids = [a.post(API + "/projects", json={"name": f"p{i}"}).json()["id"] for i in range(2)]
    ks = env.store.keystore
    assert all(ks.has(uuid.UUID(p)) for p in pids)
    assert a.request("DELETE", API + "/auth/me", json={"password": "wrong password 0"}).status_code == 403
    r = a.request("DELETE", API + "/auth/me", json={"password": GOOD_PASSWORD})
    assert r.status_code == 200 and r.json() == {"status": "deleted", "projects": 2, "keys_shredded": 2}
    assert not any(ks.has(uuid.UUID(p)) for p in pids)
    with connect_raw(pg_dsn, migrated_schema) as conn:
        assert conn.execute("SELECT count(*) FROM app_user").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM session").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM project").fetchone()[0] == 0
        details = [r[0] for r in conn.execute("SELECT detail::text FROM audit WHERE action = 'account.delete'")]
    # T-52: 삭제 기록에도 식별자를 남기지 않는다 (감사 기록 익명화)
    assert len(details) == 1 and "email_hmac" not in details[0] and "gone@" not in details[0]
    assert a.get(API + "/auth/me").status_code == 401
    # 코드로도 지울 수 있다 (비밀번호 없는 계정)
    b = env.register("gone2@example.org", password=None)
    b.post(API + "/auth/code/request", json={"email": "gone2@example.org"})
    r = b.request("DELETE", API + "/auth/me", json={"code": env.code_of("gone2@example.org")})
    assert r.status_code == 200


# ---------------------------------------------------------------------------
# 한도
# ---------------------------------------------------------------------------


def test_project_upload_storage_and_export_quotas(store, migrated_schema, log_capture):  # noqa: F811
    env = build_env(store, account_kw={"quotas": Quotas(projects=2, upload_bytes=200_000, stored_bytes=400_000,
                                                        upload_rows=50_000,  # T-54: 기본 25,000 행보다 큰 시험 파일
                                                        exports_per_hour=2)})
    try:
        a = env.register("q@example.org")
        p1 = a.post(API + "/projects", json={"name": "a"}).json()["id"]
        a.post(API + "/projects", json={"name": "b"})
        r = a.post(API + "/projects", json={"name": "c"})
        assert r.status_code == 403 and r.json()["error"]["code"] == "project_quota"
        big = b"a,b\n" + b"1,2\n" * 60_000
        r = a.post(f"{API}/projects/{p1}/uploads", files={"file": ("x.csv", big, "text/csv")})
        assert r.status_code == 413
        with ingest_worker(store):
            ok = b"a,b\n" + b"1,2\n" * 40_000
            for _ in range(2):
                # T-54: 계정 모드 업로드는 202 — 읽기(스냅숏 저장)가 끝난 뒤 다음 업로드를 보낸다
                r = upload_and_wait(a, p1, "x.csv", ok, "text/csv")
                assert r.status_code in (200, 413), r.text
            assert r.status_code == 413 and r.json()["error"]["code"] == "storage_quota"
        usage = a.get(API + "/auth/me").json()["usage"]
        assert 0 < usage["stored_bytes"] <= 400_000
        codes = [a.get(f"{API}/projects/{p1}/docs/mapping/export.xlsx").status_code for _ in range(3)]
        assert codes[2] == 429
    finally:
        env.close()
        assert_logs_clean(log_capture, env.secret_log)


def test_upload_cell_and_row_budget(store, migrated_schema):  # noqa: F811
    env = build_env(store, account_kw={"quotas": Quotas(upload_rows=100, upload_cells=1_000_000)})
    try:
        a = env.register("rows@example.org")
        pid = a.post(API + "/projects", json={"name": "a"}).json()["id"]
        with ingest_worker(store):
            # T-54: 계정 모드 업로드는 202 — 읽기 결과(실패 코드)는 GET …/uploads/{id}
            r = upload_and_wait(a, pid, "x.csv", b"a,b\n" + b"1,2\n" * 101, "text/csv")
            assert r.json()["status"] == "failed" and r.json()["error"]["code"] == "too_many_rows", r.text
            r = upload_and_wait(a, pid, "x.csv", b"a,b\n" + b"1,2\n" * 100, "text/csv")
            assert r.status_code == 200 and r.json()["status"] == "done"
    finally:
        env.close()


def test_job_quota_and_bootstrap_limit(store, migrated_schema):  # noqa: F811
    env = build_env(store, account_kw={"quotas": Quotas(jobs_active=1, bootstrap=2000)})
    try:
        a = env.register("jobs@example.org")
        pid = a.post(API + "/projects", json={"name": "a"}).json()["id"]
        with ingest_worker(store):
            up = upload_and_wait(a, pid, "s1.sav", S1_SAV.read_bytes())  # T-54: 202 → GET 로 기다림
        assert up.status_code == 200 and up.json()["status"] == "done"
        snap = up.json()["snapshot"]["id"]
        conf = a.post(f"{API}/projects/{pid}/snapshots/{snap}/confirm-sample", json={})
        assert conf.status_code == 200, conf.text
        sample = conf.json()["snapshot"]["id"] if "snapshot" in conf.json() else snap
        var = up.json()["structure"]["columns"][1]
        body = {"sample_snapshot_id": sample, "analysis": {"id": "a1", "request": {"type": "descriptives",
                                                                                     "variables": [var]}}}
        r = a.post(f"{API}/projects/{pid}/analyses", json=body)
        assert r.status_code == 202, r.text
        body2 = {"sample_snapshot_id": sample, "analysis": {"id": "a2", "request": {"type": "frequencies",
                                                                                      "variables": [var]}}}
        r = a.post(f"{API}/projects/{pid}/analyses", json=body2)
        assert r.status_code == 429 and r.json()["error"]["code"] == "job_quota"
        cols = up.json()["structure"]["columns"]
        proc = {"type": "process", "model": 4, "y": cols[1], "x": cols[2], "m": [cols[3]], "boot": 5000}
        r = a.post(f"{API}/projects/{pid}/analyses",
                   json={"sample_snapshot_id": sample, "analysis": {"id": "a3", "request": proc}})
        assert r.status_code == 422 and r.json()["error"]["code"] == "bootstrap_quota", r.text
    finally:
        env.close()


# ---------------------------------------------------------------------------
# 예전 방식은 그대로
# ---------------------------------------------------------------------------


def test_legacy_modes_unchanged(store, migrated_schema):  # noqa: F811
    from server_fixtures import make_client

    client = make_client(store)
    with client:
        r = client.post(API + "/projects", json={"name": "legacy"})
        assert r.status_code == 201  # Bearer 토큰, CSRF 머리글 없이
        assert "strict-transport-security" not in r.headers
        r = client.post(API + "/auth/login", json={"email": "a@example.org", "password": "x" * 12})
        assert r.status_code == 403 and r.json()["error"]["code"] == "accounts_off"
        assert client.get(API + "/health").json()["version"]
        pid = client.get(API + "/projects").json()["projects"][0]["id"]
        assert store.project_owner(pid) is None  # launch·local 모드의 프로젝트에는 소유자가 없다
        no_token = make_client(store)
        del no_token.headers["Authorization"]
        assert no_token.get(API + "/projects").status_code == 401
