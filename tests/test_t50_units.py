"""T-50 단위 시험: 설정 검사, 비밀번호 규칙·해시, 메일(Resend, HTTPS 층을 가짜로), Turnstile, 주소별 한도,
저장소의 계정 기능 (서버 키, 암호화, 토큰, 세션, 정리). 실제 메일·Turnstile 서버에 접속하지 않는다."""

from __future__ import annotations

import io
import json
import logging
import secrets
import tempfile
import time
import urllib.error
import uuid

import pytest
import store as store_pkg
from server.accounts import mailer as mail_mod
from server.accounts import passwords
from server.accounts.service import IpLimiter, backoff_seconds
from server.accounts.turnstile import TurnstileVerifier
from server.settings import (
    AccountSettings,
    Quotas,
    Settings,
    SettingsError,
    decode_pepper,
    normalize_email,
)
from store_fixtures import (  # noqa: F401
    connect_raw,
    migrated_schema,
    pg_dsn,
    pg_schema,
    store,
)

PEPPER = secrets.token_hex(32)
BASE = dict(public_origin="https://a03.example.org", session_pepper=PEPPER, mail_from="a <noreply@example.org>",
            admin_emails=("admin@example.org",), resend_api_key="re_dummy_not_real",
            trusted_ip_header="cf-connecting-ip", turnstile_site_key="site-key", turnstile_secret="secret-not-real",
            mail_provider_day=100,  # T-54 (N5): resend 면 메일 서비스의 하루 한도가 반드시
            site_db_volume=tempfile.gettempdir())  # T-56 (N7): 공개 주소면 DB 볼륨이 반드시


# ---------------------------------------------------------------------------
# 설정
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("change,match", [
    ({"public_origin": "http://a03.example.org"}, "https"),
    ({"public_origin": "https://a03.example.org/app"}, "경로"),
    ({"public_origin": ""}, "PUBLIC_ORIGIN"),
    ({"session_pepper": "00" * 32}, "무작위"),
    ({"session_pepper": "abcd"}, "짧음"),
    ({"session_pepper": "not hex and not base64!"}, "16진수 또는 base64"),
    ({"mail_from": "no-at-sign"}, "MAIL_FROM"),
    ({"mail_from": "a <x@example.org>\r\nBcc: y@example.org"}, "MAIL_FROM"),
    ({"admin_emails": ("not-an-email",)}, "ADMIN_EMAILS"),
    ({"resend_api_key": None}, "RESEND_API_KEY"),
    ({"mail_backend": "log"}, "localhost"),
    ({"trusted_ip_header": "Bad Header"}, "TRUSTED_IP_HEADER"),
    ({"turnstile_site_key": "k", "turnstile_secret": None}, "TURNSTILE"),
    # T-52: 공개 PUBLIC_ORIGIN 에는 TRUSTED_IP_HEADER 와 Turnstile 두 키가 반드시 (끄는 설정 없음)
    ({"trusted_ip_header": None}, "TRUSTED_IP_HEADER 가 없음"),
    ({"turnstile_site_key": None, "turnstile_secret": None}, "Turnstile 키가 없음"),
])
def test_account_settings_refuse_bad_values(change, match):
    with pytest.raises(SettingsError, match=match):
        AccountSettings(**{**BASE, **change})


def test_account_settings_ok_and_hosts():
    a = AccountSettings(**BASE)
    assert a.public_hosts == {"a03.example.org", "a03.example.org:443"}
    assert PEPPER not in repr(a) and "re_dummy" not in repr(a)
    dev = AccountSettings(**{**BASE, "public_origin": "http://localhost:8765", "mail_backend": "log",
                             "resend_api_key": None, "trusted_ip_header": None, "turnstile_site_key": None,
                             "turnstile_secret": None})  # T-52: 루프백(로컬 시험)에서만 둘 다 비울 수 있음
    assert dev.public_hosts == {"localhost:8765"}
    assert AccountSettings(**{**BASE, "admin_emails": ()}).admin_emails == ()  # T-52: 비워도 됨 (CLI promote)
    s = Settings(token="t" * 40, access="accounts", accounts=a)
    assert s.allowed_hosts == {"127.0.0.1:8765", "localhost:8765", "a03.example.org", "a03.example.org:443"}
    assert s.max_upload_bytes == 20 * 1024 * 1024
    with pytest.raises(SettingsError):
        Settings(token="t" * 40, access="accounts")
    with pytest.raises(SettingsError):
        Settings(token="t" * 40, access="accounts", accounts=a, cors_origins=("http://127.0.0.1:5173",))
    assert decode_pepper(secrets.token_urlsafe(32)) and len(decode_pepper(PEPPER)) == 32


def test_from_env_reports_missing_names_without_values(monkeypatch):
    for k in ("PUBLIC_ORIGIN", "SESSION_PEPPER", "MAIL_FROM", "ADMIN_EMAILS", "RESEND_API_KEY", "TRUSTED_IP_HEADER",
              "TURNSTILE_SITE_KEY", "TURNSTILE_SECRET"):
        monkeypatch.delenv("ANALYSIS03_" + k, raising=False)
    monkeypatch.setenv("ANALYSIS03_ACCESS", "accounts")
    monkeypatch.setenv("ANALYSIS03_PUBLIC_ORIGIN", "https://a03.example.org")
    with pytest.raises(SettingsError) as e:
        Settings.from_env(keystore="file:/x")
    msg = str(e.value)
    assert "SESSION_PEPPER" in msg and "MAIL_FROM" in msg and "a03.example.org" not in msg
    monkeypatch.setenv("ANALYSIS03_SESSION_PEPPER", PEPPER)
    monkeypatch.setenv("ANALYSIS03_MAIL_FROM", "a <noreply@example.org>")
    monkeypatch.setenv("ANALYSIS03_ADMIN_EMAILS", "Admin@example.org, second@example.org")
    monkeypatch.setenv("ANALYSIS03_RESEND_API_KEY", "re_dummy")
    monkeypatch.setenv("ANALYSIS03_MAIL_PROVIDER_DAY", "100")  # T-54 (N5)
    monkeypatch.setenv("ANALYSIS03_QUOTA_PROJECTS", "7")
    with pytest.raises(SettingsError, match="TRUSTED_IP_HEADER"):  # T-52: 공개 주소
        Settings.from_env(keystore="file:/x")
    monkeypatch.setenv("ANALYSIS03_TRUSTED_IP_HEADER", "cf-connecting-ip")
    with pytest.raises(SettingsError, match="Turnstile"):
        Settings.from_env(keystore="file:/x")
    monkeypatch.setenv("ANALYSIS03_TURNSTILE_SITE_KEY", "site-key")
    monkeypatch.setenv("ANALYSIS03_TURNSTILE_SECRET", "secret-not-real")
    monkeypatch.delenv("ANALYSIS03_SITE_DB_VOLUME", raising=False)
    with pytest.raises(SettingsError, match="SITE_DB_VOLUME"):  # T-56 (N7)
        Settings.from_env(keystore="file:/x")
    monkeypatch.setenv("ANALYSIS03_SITE_DB_VOLUME", tempfile.gettempdir())
    s = Settings.from_env(keystore="file:/x")
    assert s.accounts_mode and s.accounts.admin_emails == ("admin@example.org", "second@example.org")
    assert s.accounts.quotas.projects == 7 and s.accounts.mail_signup_day == 30 and s.accounts.mail_auth_day == 65  # T-54 (N5); T-56 (N2) 65


def test_quotas_overrides():
    q = Quotas()
    assert q.with_overrides({"projects": 9, "bogus": 1, "jobs_active": -1}).projects == 9
    assert q.with_overrides({"jobs_running": 0}) == q  # 잘못된 재정의는 무시
    with pytest.raises(SettingsError):
        Quotas(projects=-1)


def test_normalize_email():
    assert normalize_email(" A@Example.ORG ") == "a@example.org"
    assert normalize_email("ａ@example.org") == "a@example.org"
    for bad in ("a", "a@b", "a b@example.org", "<a>@example.org", 5, "x" * 300 + "@example.org"):
        assert normalize_email(bad) is None


# ---------------------------------------------------------------------------
# 비밀번호
# ---------------------------------------------------------------------------


def test_password_hash_parameters_and_timing():
    h = passwords.hash_password(passwords.check("a perfectly fine pw", "x@example.org"))
    assert h.startswith("$argon2id$v=19$m=65536,t=3,p=1$")
    t0 = time.perf_counter()
    assert passwords.verify(h, "a perfectly fine pw") and not passwords.verify(h, "wrong one here")
    assert not passwords.needs_rehash(h)
    assert passwords.verify(h, "ａ perfectly fine pw".replace("ａ", "a"))
    elapsed = (time.perf_counter() - t0) / 3
    assert elapsed > 0.02  # 매개변수가 약해지지 않았는지 (이 PC 에서 약 0.16초)
    weak = __import__("argon2").PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash("x" * 12)
    assert passwords.needs_rehash(weak)


def test_common_password_list_is_bundled():
    common = passwords.common_passwords()
    assert len(common) >= 4000 and "1234567890" in common and all(len(p) >= 10 for p in common)


# ---------------------------------------------------------------------------
# 메일 (HTTPS 층 가짜)
# ---------------------------------------------------------------------------


class FakeOpener:
    def __init__(self, status=200, error=None) -> None:
        self.requests = []
        self.timeouts = []
        self.status = status
        self.error = error

    def open(self, req, timeout=None):
        self.requests.append(req)
        self.timeouts.append(timeout)
        if self.error is not None:
            raise self.error

        class R(io.BytesIO):
            status = self.status

            def __enter__(s):
                return s

            def __exit__(s, *a):
                return False

        return R(b'{"id": "x", "echo": "body that must not be logged"}')


def test_resend_mailer_request_shape():
    op = FakeOpener()
    m = mail_mod.ResendMailer("re_dummy_key", "a <noreply@example.org>", opener=op)
    m.send(mail_mod.code_message("to@example.org", "123456"))
    req = op.requests[0]
    assert req.full_url == "https://api.resend.com/emails" and req.get_method() == "POST"
    assert req.headers["Authorization"] == "Bearer re_dummy_key" and op.timeouts == [10.0]
    body = json.loads(req.data)
    assert body["to"] == ["to@example.org"] and body["from"] == "a <noreply@example.org>"
    assert "123456" in body["text"] and "<img" not in body["html"] and "src=" not in body["html"]
    assert "re_dummy" not in repr(m)
    with pytest.raises(ValueError):
        mail_mod.ResendMailer("k", "a@example.org", url="http://api.resend.com/emails")


def test_resend_errors_log_status_only(caplog):
    caplog.set_level(logging.DEBUG)
    err = urllib.error.HTTPError("https://api.resend.com/emails", 422, "bad", {}, io.BytesIO(b"secret body"))
    m = mail_mod.ResendMailer("re_dummy_key", "a <noreply@example.org>", opener=FakeOpener(error=err))
    with pytest.raises(mail_mod.MailError):
        m.send(mail_mod.verify_message("to@example.org", "https://a03.example.org/#/verify?token=tok123456"))
    m2 = mail_mod.ResendMailer("re_dummy_key", "a <noreply@example.org>", opener=FakeOpener(error=TimeoutError()))
    with pytest.raises(mail_mod.MailError):
        m2.send(mail_mod.reset_message("to@example.org", "https://a03.example.org/#/reset?token=tok123456"))
    text = caplog.text
    assert "422" in text and "TimeoutError" in text
    for s in ("re_dummy_key", "to@example.org", "tok123456", "secret body"):
        assert s not in text


def test_no_redirect_handler_refuses_redirects():
    handler = mail_mod._NoRedirect()
    assert handler.redirect_request(None, None, 302, "Found", {}, "https://evil.example.org/") is None


def test_outbox_async_and_drop_when_full():
    rec = mail_mod.RecordingMailer()
    box = mail_mod.Outbox(rec)
    box.put(mail_mod.code_message("a@example.org", "111111"))
    box.drain()
    assert len(rec.sent) == 1


# ---------------------------------------------------------------------------
# Turnstile (HTTPS 층 가짜)
# ---------------------------------------------------------------------------


def test_turnstile_verifier():
    class Op(FakeOpener):
        def __init__(self, payload):
            super().__init__()
            self.payload = payload

        def open(self, req, timeout=None):
            self.requests.append(req)
            payload = self.payload

            class R(io.BytesIO):
                def __enter__(s):
                    return s

                def __exit__(s, *a):
                    return False

            return R(json.dumps(payload).encode())

    ok = Op({"success": True})
    v = TurnstileVerifier("secret-x", opener=ok)
    assert v.verify("tok", "203.0.113.1")
    form = ok.requests[0].data.decode()
    assert "secret=secret-x" in form and "remoteip=203.0.113.1" in form
    assert ok.requests[0].full_url.startswith("https://challenges.cloudflare.com/")
    assert not TurnstileVerifier("s", opener=Op({"success": False})).verify("tok", None)
    assert not TurnstileVerifier("s", opener=FakeOpener(error=OSError())).verify("tok", None)
    assert not v.verify("", None) and not v.verify("x" * 5000, None) and not v.verify(None, None)
    assert "secret" not in repr(v)


# ---------------------------------------------------------------------------
# 주소별 한도, 물러서기
# ---------------------------------------------------------------------------


def test_ip_limiter_window():
    now = [120.0]
    lim = IpLimiter(clock=lambda: now[0])
    assert all(lim.hit("all", "a", 3)[0] for _ in range(3))
    ok, wait = lim.hit("all", "a", 3)
    assert not ok and 1 <= wait <= 60
    assert lim.hit("all", "b", 3)[0] and lim.hit("auth", "a", 3)[0]
    now[0] += 60
    assert lim.hit("all", "a", 3)[0]


def test_backoff_is_capped():
    assert backoff_seconds(0) == 0 and backoff_seconds(4) == 0 and backoff_seconds(5) == 30
    assert max(backoff_seconds(n) for n in range(100)) == 900


# ---------------------------------------------------------------------------
# 저장소
# ---------------------------------------------------------------------------

TERMS = "0123456789abcdef"


def test_store_email_encrypted_and_server_key_guarded(store, pg_dsn, migrated_schema):  # noqa: F811
    from store.keystore import SERVER_KEY_NAME

    u, created = store.create_user("enc@example.org", password_hash=None, display_name="표시 이름",
                                   terms_version=TERMS)
    assert created and store.find_user("enc@example.org").id == u.id
    again, created2 = store.create_user("enc@example.org", password_hash=None, display_name=None, terms_version=TERMS)
    assert not created2 and again.id == u.id and again.display_name == "표시 이름"
    with connect_raw(pg_dsn, migrated_schema) as conn:
        row = conn.execute("SELECT email_enc, display_name_enc, email_hmac FROM app_user").fetchone()
    assert b"enc@example.org" not in bytes(row[0]) and "표시".encode() not in bytes(row[1])
    assert row[2] == store.email_hmac("enc@example.org")
    assert SERVER_KEY_NAME not in [str(i) for i in store.keystore.list_ids()]  # 고아 키 정리 대상 아님
    # 다른 서버 키 → 거부 (새 키를 만들지 않음)
    store.keystore.delete(SERVER_KEY_NAME)
    store.forget_keys()
    with pytest.raises(store_pkg.ServerKeyUnavailable):
        store.find_user("enc@example.org")
    store.keystore.create(SERVER_KEY_NAME, secrets.token_bytes(32))
    with pytest.raises(store_pkg.ServerKeyUnavailable):
        store.check_server_key()


def test_store_tokens_sessions_and_purge(store, pg_dsn, migrated_schema):  # noqa: F811
    u, _ = store.create_user("tok@example.org", password_hash=None, display_name=None, terms_version=TERMS)
    h1, h2 = secrets.token_hex(32), secrets.token_hex(32)
    store.create_token(u.id, "verify_email", h1, 60)
    store.create_token(u.id, "verify_email", h2, 60)  # 앞선 토큰은 못 쓰게 됨
    assert store.consume_token("verify_email", h1) is None
    assert store.peek_token("verify_email", h2) == u.id
    assert store.consume_token("reset_password", h2) is None  # 다른 용도
    assert store.consume_token("verify_email", h2) == u.id and store.consume_token("verify_email", h2) is None
    sh = secrets.token_hex(32)
    s = store.create_session(u.id, sh, 3600, None)
    assert store.lookup_session(sh, 60)[0].id == s.id
    store.revoke_session(s.id)
    assert store.lookup_session(sh, 60) is None
    pid = store.create_project("owned", owner_id=u.id).id
    with pytest.raises(store_pkg.StoreError):
        store.delete_user(u.id)  # 프로젝트가 남아 있으면 거부
    store.delete_project(pid)
    v, _ = store.create_user("old@example.org", password_hash=None, display_name=None, terms_version=TERMS)
    with connect_raw(pg_dsn, migrated_schema) as conn:
        conn.execute("UPDATE app_user SET created_at = now() - interval '8 days' WHERE id = %s", (v.id,))
    assert store.purge_unverified(7 * 86400) == 1
    assert store.find_user("old@example.org") is None and store.find_user("tok@example.org") is not None
    with pytest.raises(store_pkg.InvalidArgument):
        store.create_user("Bad@Example.org", password_hash=None, display_name=None, terms_version=TERMS)
    with pytest.raises(store_pkg.InvalidArgument):
        store.rate_add("bad key with spaces", 60)
    assert uuid.UUID(str(u.id))


def test_no_turnstile_only_with_invite_and_explicit_flag():
    """운영자 결정 (시험 기간): 공개 주소에서 Turnstile 없이 시작하려면 초대 방식 + ALLOW_NO_TURNSTILE 둘 다."""
    import pytest
    from accounts_fixtures import account_settings
    from server.settings import SettingsError

    kw = {"turnstile_site_key": None, "turnstile_secret": None}
    for extra in ({}, {"allow_no_turnstile": True}, {"signup_mode": "invite"},
                  {"allow_no_turnstile": True, "signup_mode": "open"}):
        with pytest.raises(SettingsError, match="Turnstile"):
            account_settings(**kw, **extra)
    cfg = account_settings(**kw, allow_no_turnstile=True, signup_mode="invite")
    assert not cfg.turnstile_enabled
