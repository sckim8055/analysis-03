"""MAIL_BACKEND=none (운영자 결정: 시험 기간에 메일·Turnstile 없이 초대 방식으로 공개) 와 CLI add-user."""
from __future__ import annotations

import io

import pytest
from accounts_fixtures import API, account_settings, build_env
from store_fixtures import migrated_schema, pg_dsn, pg_schema, raw_conn, store  # noqa: F401
from server import admin

PW = "correct horse battery staple 42"


def test_settings_accept_none_backend_on_public_origin_without_resend_key():
    cfg = account_settings(mail_backend="none", resend_api_key=None, mail_provider_day=None, signup_mode="invite",
                           turnstile_site_key=None, turnstile_secret=None, allow_no_turnstile=True)
    assert cfg.mail_backend == "none" and not cfg.turnstile_enabled


def test_no_mail_at_all_and_cli_account_can_log_in(store):  # noqa: F811
    env = build_env(store, account_kw={"mail_backend": "none", "resend_api_key": None, "mail_provider_day": None,
                                       "signup_mode": "invite"})
    try:
        out, err = io.StringIO(), io.StringIO()
        rc = admin.run(["add-user", "op@example.org", "--admin", "--yes"], st=store, out=out, err=err,
                       stdin_=io.StringIO(PW + "\n"))
        assert rc == 0, err.getvalue()
        assert PW not in out.getvalue() + err.getvalue()
        c = env.client()
        cfgr = c.get(API + "/auth/config").json()
        assert cfgr["signup_mail_available"] is False
        assert cfgr["auth_mail_available"] == {"known": False, "anonymous": False}
        r = c.post(API + "/auth/login", json={"email": "op@example.org", "password": PW})
        assert r.status_code == 200, r.text
        assert c.get(API + "/auth/me").json()["role"] == "admin"
        for path in ("/auth/code/request", "/auth/password/reset-request"):  # 같은 202, 메일 0통
            assert env.client().post(API + path, json={"email": "op@example.org"}).status_code == 202
        assert env.mailer.sent == []
        rc = admin.run(["add-user", "op@example.org", "--yes"], st=store, out=io.StringIO(), err=io.StringIO(),
                       stdin_=io.StringIO("another long passphrase 77\n"))
        assert rc == 0
        assert c.get(API + "/auth/me").status_code == 401  # 비밀번호를 바꾸면 옛 세션은 끊김
    finally:
        env.close()


def test_weak_password_is_refused(tmp_path):
    class St:  # 닿기 전에 거부되어야 함
        def list_users(self):
            return []

    err = io.StringIO()
    rc = admin.run(["add-user", "a@example.org", "--yes"], st=St(), out=io.StringIO(), err=err, stdin_=io.StringIO("short\n"))
    assert rc != 0 and "비밀번호" in err.getvalue()
