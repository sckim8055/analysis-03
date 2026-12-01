"""계정 모드 (T-50) 시험 공용 도구.

- DSN 은 ``ANALYSIS03_TEST_DSN`` 에서만 (store_fixtures; 없으면 건너뜀). 이메일은 모두 ``example.org``.
- ``accounts_app``: 계정 모드 설정(무작위 pepper, 관리자 admin@example.org)과 store 로 만든 앱. 메일은 ``RecordingMailer``
  (대기열 없이 바로 기록 — 실제 메일·Turnstile 서버에 접속하지 않음).
- ``AccountClient``: 사용자마다 따로 쿠키를 가진 TestClient (``https://a03.example.org``; Secure 쿠키가 오가도록).
  기본 머리글 ``X-Requested-With: a03``.
- ``SecretLog``: 시험 동안 나온 비밀 값(이메일·비밀번호·토큰·코드·쿠키)을 모으고, 로그 기록 전체에 그 값이 없는지 본다.
- T-52: 공개 PUBLIC_ORIGIN 이면 TRUSTED_IP_HEADER 와 Turnstile 키가 반드시 있어야 하므로 시험 설정에도 넣는다. Turnstile
  검증은 ``FakeTurnstile`` (실제 접속 없음; 기본은 모두 통과 — 토큰이 없어도). 공개 인증 끝점의 최소 응답 시간은 시험
  속도를 위해 0 (그 시험만 기본값). 가입은 비밀번호를 받지 않으므로 ``register`` 는 확인 링크로 로그인한 뒤 첫 비밀번호를
  만든다.
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient

from server.accounts.mailer import Outbox, RecordingMailer
from server.app import create_app
from server.settings import AccountSettings, Quotas, Settings

PUBLIC = "https://a03.example.org"
API = "/api/v1"
CSRF = {"X-Requested-With": "a03"}
ADMIN_EMAIL = "admin@example.org"
GOOD_PASSWORD = "correct horse battery staple 7"
COOKIE = "__Host-a03_session"


class FakeTurnstile:
    """실제 Cloudflare 에 접속하지 않는 Turnstile 검증기. ok=True 면 모두 통과, 아니면 accept 에 든 토큰만."""

    def __init__(self, ok: bool = True, accept=()) -> None:
        self.ok = ok
        self.accept = set(accept)
        self.calls: list = []

    def verify(self, token, ip) -> bool:
        self.calls.append(token)
        return self.ok or token in self.accept


def account_settings(**kw) -> AccountSettings:
    base = dict(public_origin=PUBLIC, session_pepper=secrets.token_hex(32), mail_from="analysis-03 <noreply@example.org>",
                admin_emails=(ADMIN_EMAIL,), resend_api_key="re_dummy_not_a_real_key", trusted_ip_header="cf-connecting-ip",
                turnstile_site_key="test-site-key", turnstile_secret="test-secret-not-real",
                auth_per_minute=10_000, requests_per_minute=100_000, auth_floor_s=0.0)
    base.update(kw)
    return AccountSettings(**base)


def make_settings(**kw) -> Settings:
    acct = kw.pop("accounts", None) or account_settings(**kw.pop("account_kw", {}))
    return Settings(token=secrets.token_urlsafe(32), port=8765, access="accounts", accounts=acct, web_dist=None, **kw)


class CapturedLogs(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.records: list[str] = []
        self._lock = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = record.getMessage()
        except Exception:  # noqa: BLE001
            text = str(record.msg)
        with self._lock:
            self.records.append(f"{record.name} {text} {record.exc_text or ''}")


@dataclass
class SecretLog:
    values: set[str] = field(default_factory=set)

    def add(self, *vals) -> None:
        for v in vals:
            if isinstance(v, str) and len(v) >= 6:
                self.values.add(v)


class AccountClient(TestClient):
    def __init__(self, app, secrets_: SecretLog, **kw) -> None:
        super().__init__(app, base_url=PUBLIC, raise_server_exceptions=False, **kw)
        self.headers.update(CSRF)
        self.secret_log = secrets_
        self.responses: list = []

    def request(self, *args, **kwargs):  # type: ignore[override]
        resp = super().request(*args, **kwargs)
        self.responses.append(resp)
        for c in resp.headers.get_list("set-cookie"):
            m = re.match(r"__Host-a03_session=([^;]*)", c)
            if m:
                self.secret_log.add(m.group(1))
        return resp


@dataclass
class AccountsEnv:
    app: object
    store: object
    mailer: RecordingMailer
    settings: Settings
    secret_log: SecretLog
    clients: list = field(default_factory=list)

    def client(self) -> AccountClient:
        c = AccountClient(self.app, self.secret_log)
        c.__enter__()
        self.clients.append(c)
        return c

    def last_mail(self, to: str, kind: str):
        for m in reversed(self.mailer.sent):
            if m.to == to and m.kind == kind:
                return m
        return None

    def token_of(self, to: str, kind: str) -> str:
        m = self.last_mail(to, kind)
        assert m is not None, (to, kind)
        tok = re.search(r"token=([A-Za-z0-9_\-]+)", m.text).group(1)
        self.secret_log.add(tok)
        return tok

    def code_of(self, to: str) -> str:
        m = self.last_mail(to, "code")
        assert m is not None
        code = re.search(r"\b(\d{6})\b", m.text).group(1)
        self.secret_log.add(code)
        return code

    def signup(self, client, email: str, *, headers=None, **extra):
        """T-52: 가입은 비밀번호 없이 (이메일·약관 [+ display_name, turnstile]). headers = 요청 머리글 (예: 주소)."""
        self.secret_log.add(email)
        legal = client.get(API + "/legal").json()
        body = {"email": email, "accept_terms": True, "terms_version": legal["version"], **extra}
        return client.post(API + "/auth/signup", json=body, headers=headers)

    def register(self, email: str, password: str | None = GOOD_PASSWORD) -> AccountClient:
        """가입 + 확인 (→ 로그인) [+ 첫 비밀번호 만들기] → 로그인된 클라이언트."""
        c = self.client()
        r = self.signup(c, email)
        assert r.status_code == 202, r.text
        r = c.post(API + "/auth/verify", json={"token": self.token_of(email, "verify")})
        assert r.status_code == 200, r.text
        if password is not None:
            self.secret_log.add(password)
            r = c.post(API + "/auth/password/change", json={"new_password": password})
            assert r.status_code == 200, r.text
        c.email = email
        return c

    def close(self) -> None:
        for c in self.clients:
            c.__exit__(None, None, None)


def build_env(store, *, turnstile=None, **settings_kw) -> AccountsEnv:
    mailer = RecordingMailer()
    settings = make_settings(**settings_kw)
    ts = turnstile if turnstile is not None else FakeTurnstile()
    app = create_app(settings, store, outbox=Outbox(mailer, sync=True), turnstile=ts)
    env = AccountsEnv(app, store, mailer, settings, SecretLog())
    env.turnstile = ts
    return env


@pytest.fixture
def log_capture():
    handler = CapturedLogs()
    root = logging.getLogger()
    old = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    try:
        yield handler
    finally:
        root.removeHandler(handler)
        root.setLevel(old)


def assert_logs_clean(handler: CapturedLogs, secret_log: SecretLog) -> int:
    """로그 전체에 비밀 값이 없는지. 검사한 레코드 수를 돌려준다."""
    text = "\n".join(handler.records)
    for v in secret_log.values:
        assert v not in text, "로그에 비밀 값(이메일·비밀번호·토큰·코드·쿠키)이 남음"
        assert v.lower() not in text.lower() or "@" not in v, "로그에 이메일이 남음"
    return len(handler.records)


__all__ = ["ADMIN_EMAIL", "API", "COOKIE", "CSRF", "GOOD_PASSWORD", "PUBLIC", "AccountsEnv", "FakeTurnstile", "Quotas",
           "account_settings", "assert_logs_clean", "build_env", "log_capture", "make_settings"]
