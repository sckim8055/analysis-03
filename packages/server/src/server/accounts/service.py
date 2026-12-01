"""계정 모드의 공통 동작 (T-50): HMAC(pepper), 세션 쿠키, 클라이언트 주소, 주소별 요청 한도(메모리), 메일 한도,
로그인 실패 뒤 물러서기, 사용자 한도 계산.

비밀 값 규칙
- 세션 토큰(256비트 무작위), 이메일 확인·재설정 토큰(256비트), 로그인 코드(6자리)는 평문으로 저장하지 않는다:
  ``mac(용도, 값)`` = HMAC-SHA-256(SESSION_PEPPER, 용도 ‖ 0x00 ‖ 값) 의 16진수만 데이터베이스에 둔다.
- 클라이언트 주소는 횟수 세기 키에 ``mac("ip", 주소)`` 앞 32자로만 쓴다.
- 로그에는 이메일·토큰·코드·비밀번호·쿠키를 쓰지 않는다.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import math
import secrets
import threading
import time
import uuid
from dataclasses import dataclass

import store as store_pkg
from store.accounts import JobLimits

from server.accounts import passwords
from server.accounts.context import Principal
from server.accounts.legal import LegalTexts
from server.accounts.mailer import Message, Outbox
from server.settings import Quotas, Settings

log = logging.getLogger("server.accounts")

COOKIE_NAME = "__Host-a03_session"
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "a03"
VERIFY_TTL_S = 24 * 3600
RESET_TTL_S = 30 * 60
CODE_TTL_S = 10 * 60
CODE_MAX_ATTEMPTS = 5
CODE_REQ_WINDOW_S = 15 * 60
CODE_REQ_PER_WINDOW = 3
CODE_REQ_PER_DAY = 10
LOGIN_WINDOW_S = 15 * 60
LOGIN_FREE_FAILURES = 5  # 15분 안에 이만큼 실패하면 물러서기 시작 (+ Turnstile)
BACKOFF_BASE_S = 30
BACKOFF_MAX_S = 15 * 60
DAY_S = 86400
SIGNUP_OPEN_SETTING = "signup_open"
ALERT_SITE_MAIL = "alert.mail_site_cap"
ALERT_USERS = "alert.user_cap"


def backoff_seconds(failures: int) -> int:
    """실패 수 → 기다릴 초. LOGIN_FREE_FAILURES 미만이면 0, 그 뒤로 30초부터 두 배씩, 최대 15분 (영구 잠금 없음)."""
    if failures < LOGIN_FREE_FAILURES:
        return 0
    return int(min(BACKOFF_BASE_S * 2 ** min(failures - LOGIN_FREE_FAILURES, 20), BACKOFF_MAX_S))


class IpLimiter:
    """클라이언트 주소마다 1분 고정 창 요청 수 (메모리; 프로세스 하나). 넘으면 (False, 창이 끝날 때까지 초)."""

    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._window = -1
        self._counts: dict[tuple[str, str], int] = {}

    def hit(self, bucket: str, ip: str, limit: int) -> tuple[bool, int]:
        now = self._clock()
        window = int(now // 60)
        with self._lock:
            if window != self._window:
                self._window = window
                self._counts = {}
            key = (bucket, ip)
            n = self._counts.get(key, 0) + 1
            self._counts[key] = n
        if n > limit:
            return False, max(1, int(math.ceil((window + 1) * 60 - now)))
        return True, 0


@dataclass(frozen=True)
class Throttle:
    failures: int
    retry_after: int  # 0 = 지금 시도해도 됨
    turnstile_required: bool


class AuthService:
    def __init__(self, settings: Settings, st, outbox: Outbox, *, turnstile=None, legal: LegalTexts) -> None:
        if settings.accounts is None:
            raise ValueError("계정 모드 설정이 없음")
        self.settings = settings
        self.cfg = settings.accounts
        self.st = st
        self.outbox = outbox
        self.turnstile = turnstile
        self.legal = legal
        self._pepper = self.cfg.session_pepper
        self.ip_limiter = IpLimiter()
        self._last_purge = 0.0

    def __repr__(self) -> str:
        return "<AuthService>"

    # -- HMAC ---------------------------------------------------------------------
    def mac(self, label: str, value: str) -> str:
        return hmac.new(self._pepper, label.encode("utf-8") + b"\x00" + value.encode("utf-8"), hashlib.sha256).hexdigest()

    def ip_key(self, ip: str | None) -> str:
        return self.mac("ip", ip or "unknown")[:32]

    def ua_hash(self, ua: str | None) -> str | None:
        return None if not ua else self.mac("ua", ua[:512])

    # -- 클라이언트 주소 ------------------------------------------------------------
    def client_ip(self, scope, host: str) -> str:
        """TRUSTED_IP_HEADER 가 설정되어 있고 Host 가 공개 호스트일 때만 그 머리글을, 아니면 소켓 상대 주소."""
        peer = (scope.get("client") or ("unknown", 0))[0] or "unknown"
        name = self.cfg.trusted_ip_header
        if name and host in self.cfg.public_hosts:
            raw = None
            for k, v in scope.get("headers") or []:
                if k.decode("latin-1").lower() == name:
                    raw = v.decode("latin-1").strip()
                    break
            if raw:
                try:
                    return str(ipaddress.ip_address(raw))
                except ValueError:
                    return peer
        return peer

    # -- 세션 ------------------------------------------------------------------------
    def new_session(self, user_id: uuid.UUID, user_agent: str | None) -> tuple[str, store_pkg.models.Session]:
        token = secrets.token_urlsafe(32)
        session = self.st.create_session(user_id, self.mac("session", token), self.cfg.session_absolute_s,
                                         self.ua_hash(user_agent))
        return token, session

    def lookup(self, token: str | None, ip: str | None) -> Principal | None:
        if not token or len(token) > 100:
            return None
        found = self.st.lookup_session(self.mac("session", token), self.cfg.session_idle_s)
        if found is None:
            return None
        session, user = found
        if user.status != "active":
            self.st.revoke_session(session.id)
            return None
        return Principal(session, user, ip)

    def cookie_header(self, token: str) -> str:
        return (f"{COOKIE_NAME}={token}; Path=/; Max-Age={self.cfg.session_absolute_s}; HttpOnly; Secure; "
                "SameSite=Strict")

    @staticmethod
    def clear_cookie_header() -> str:
        return f"{COOKIE_NAME}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Strict"

    # -- 로그인 실패 세기 ----------------------------------------------------------------
    def _fail_keys(self, email_hmac: str, ip: str | None) -> tuple[str, str]:
        return f"login_fail:a:{email_hmac[:40]}", f"login_fail:i:{self.ip_key(ip)}"

    def throttle(self, email_hmac: str, ip: str | None) -> Throttle:
        worst = Throttle(0, 0, False)
        for key in self._fail_keys(email_hmac, ip):
            state = self.st.rate_state(key, LOGIN_WINDOW_S)
            wait = backoff_seconds(state.recent)
            retry = 0
            if wait and state.last_age_s is not None and state.last_age_s < wait:
                retry = int(math.ceil(wait - state.last_age_s))
            if state.recent > worst.failures or retry > worst.retry_after:
                worst = Throttle(max(state.recent, worst.failures), max(retry, worst.retry_after),
                                 state.recent >= LOGIN_FREE_FAILURES or worst.turnstile_required)
        return worst

    def record_failure(self, email_hmac: str, ip: str | None) -> None:
        for key in self._fail_keys(email_hmac, ip):
            self.st.rate_add(key, LOGIN_WINDOW_S)

    def clear_account_failures(self, email_hmac: str) -> None:
        self.st.rate_reset(self._fail_keys(email_hmac, None)[0])

    # -- Turnstile -------------------------------------------------------------------------
    def turnstile_ok(self, token: object, ip: str | None) -> bool:
        if self.turnstile is None:
            return True
        return self.turnstile.verify(token, ip)

    # -- 메일 ----------------------------------------------------------------------------------
    def send_mail(self, email_hmac: str, message: Message) -> bool:
        """사이트 하루 한도와 주소별 하루 한도를 보내기 전에 센다. 넘으면 보내지 않는다 (사이트 한도는 관리자 알림)."""
        site = self.st.rate_add("mail_site_day", DAY_S)
        if site.current > self.cfg.mail_site_day:
            if site.current == self.cfg.mail_site_day + 1:
                self.st.audit_user(ALERT_SITE_MAIL, {"limit": self.cfg.mail_site_day})
                log.warning("사이트 하루 메일 한도(%d)에 닿아 메일을 보내지 않음", self.cfg.mail_site_day)
            return False
        addr = self.st.rate_add(f"mail_addr:{email_hmac[:40]}", DAY_S)
        if addr.current > self.cfg.mail_address_day:
            return False
        self.outbox.put(message)
        return True

    def count_address_mail(self, email_hmac: str) -> None:
        """메일을 보내지 않는 경우에도 같은 일을 한다 (있는·없는 주소의 처리 시간을 비슷하게)."""
        self.st.rate_state(f"mail_addr:{email_hmac[:40]}", DAY_S)

    def link(self, path: str, token: str) -> str:
        return f"{self.cfg.public_origin}/#/{path}?token={token}"

    # -- 가입 열림 ----------------------------------------------------------------------------------
    def signup_open(self) -> bool:
        return self.st.get_site_setting(SIGNUP_OPEN_SETTING, True) is not False

    def is_admin_email(self, email: str) -> bool:
        return email in self.cfg.admin_emails

    def maybe_purge(self, every_s: float = 3600.0) -> None:
        now = time.monotonic()
        if now - self._last_purge < every_s:
            return
        self._last_purge = now
        try:
            n = self.st.purge_unverified(self.cfg.unverified_purge_s)
            if n:
                log.info("확인하지 않은 가입 %d 개를 지움", n)
        except store_pkg.StoreError as exc:
            log.warning("확인하지 않은 가입 정리 실패: %s", type(exc).__name__)

    # -- 한도 -------------------------------------------------------------------------------------------
    def quotas_of(self, user) -> Quotas:
        return self.cfg.quotas.with_overrides(user.quota_overrides)

    def job_limits(self, user) -> JobLimits:
        q = self.quotas_of(user)
        return JobLimits(user.id, q.jobs_active, q.jobs_per_day, self.cfg.max_queue)

    def new_code(self) -> str:
        return f"{secrets.randbelow(10 ** 6):06d}"

    def code_mac(self, token_id: uuid.UUID, user_id: uuid.UUID, code: str) -> str:
        return self.mac("login_code", f"{token_id}|{user_id}|{code}")

    def check_password_rules(self, password, email):
        return passwords.check(password, email)
