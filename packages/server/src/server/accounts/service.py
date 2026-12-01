"""계정 모드의 공통 동작 (T-50): HMAC(pepper), 세션 쿠키, 클라이언트 주소, 주소별 요청 한도(메모리), 메일 한도,
로그인 실패 뒤 물러서기, 사용자 한도 계산.

비밀 값 규칙
- 세션 토큰(256비트 무작위), 이메일 확인·재설정 토큰(256비트), 로그인 코드(6자리)는 평문으로 저장하지 않는다:
  ``mac(용도, 값)`` = HMAC-SHA-256(SESSION_PEPPER, 용도 ‖ 0x00 ‖ 값) 의 16진수만 데이터베이스에 둔다.
- 클라이언트 주소는 횟수 세기 키에 ``mac("ip", 주소)`` 앞 32자로만 쓴다.
- 로그에는 이메일·토큰·코드·비밀번호·쿠키를 쓰지 않는다.

T-52
- 클라이언트 주소로 세는 모든 키는 ``client_bucket`` (IPv6 은 /64, IPv4 에 사상된 IPv6 은 IPv4) 로 센다.
- 로그인 실패 세기는 원자적 확인-예약 (``reserve_attempt``): 비밀번호·코드를 검증하기 **전에** 계정 키와 주소 키에 한 번을
  예약하고 (데이터베이스 권고 잠금 아래에서 상태를 읽고 더함), 성공하면 돌려준다. 동시에 40 번을 넣어도 검증까지 가는
  것은 LOGIN_FREE_FAILURES (5) 번뿐이다. 주소 키만 막힌 경우는 거부하지 않고 Turnstile 을 요구한다 (설정되어 있으면) —
  한 주소에서의 실패가 다른 계정의 올바른 로그인을 막지 않게.
- 메일은 용도별 하루 예산 (가입 MAIL_SIGNUP_DAY, 로그인 코드·재설정 MAIL_AUTH_DAY), 요청한 클라이언트(/64)별 하루 한도,
  주소별 한도를 넣을 때 세고 데이터베이스 대기열(mailer.DbOutbox)에 넣는다. 보내지 않을 때도 같은 횟수 세기를 한다.
- 새 계정(확인한 지 NEW_ACCOUNT_HOURS 안)은 낮은 한도 (``quotas_of``).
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
from server.accounts.mailer import Message
from server.errors import ApiError
from server.settings import NEW_ACCOUNT_QUOTA_NAMES, Quotas, Settings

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
ALERT_PENDING = "alert.pending_cap"
FIRST_PASSWORD_WINDOW_S = 15 * 60  # T-52: 확인 링크로 로그인한 뒤 메일 코드 없이 첫 비밀번호를 만들 수 있는 시간
VERIFY_RESEND_GAP_S = 10 * 60  # T-52: 같은 주소로 확인 메일은 10분에 한 번
MAIL_PURPOSES = ("signup", "auth")


def client_bucket(ip: str | None) -> str:
    """횟수 세기에 쓰는 클라이언트 단위 (T-52): IPv6 은 /64 네트워크, IPv4 에 사상된 IPv6 은 그 IPv4, 그 밖은 그대로."""
    if not ip:
        return "unknown"
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip[:64]
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None:
            return str(addr.ipv4_mapped)
        return str(ipaddress.IPv6Network((addr, 64), strict=False))
    return str(addr)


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


@dataclass(frozen=True)
class Reservation:
    """reserve_attempt 가 예약한 실패 한 번 (성공하면 release 로 돌려줌)."""

    account_key: str
    ip_key: str


def _too_many(retry_after: int, turnstile: bool) -> ApiError:
    return ApiError(429, "too_many_attempts", "시도가 너무 많습니다. 잠시 뒤 다시 하세요",
                    {"retry_after": retry_after, "turnstile_required": turnstile},
                    headers={"Retry-After": str(max(1, retry_after))})


class AuthService:
    def __init__(self, settings: Settings, st, outbox, *, turnstile=None, legal: LegalTexts) -> None:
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
        passwords.GATE.configure(self.cfg.hash_concurrency, self.cfg.hash_queue)

    def __repr__(self) -> str:
        return "<AuthService>"

    # -- HMAC ---------------------------------------------------------------------
    def mac(self, label: str, value: str) -> str:
        return hmac.new(self._pepper, label.encode("utf-8") + b"\x00" + value.encode("utf-8"), hashlib.sha256).hexdigest()

    def ip_key(self, ip: str | None) -> str:
        """클라이언트 단위(/64)의 HMAC 앞 32자 (T-52: IPv6 은 /64 로 묶어 셈)."""
        return self.mac("ip", client_bucket(ip))[:32]

    @staticmethod
    def client_bucket(ip: str | None) -> str:
        return client_bucket(ip)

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
    def new_session(self, user_id: uuid.UUID, user_agent: str | None,
                    via: str | None = None) -> tuple[str, store_pkg.models.Session]:
        token = secrets.token_urlsafe(32)
        session = self.st.create_session(user_id, self.mac("session", token), self.cfg.session_absolute_s,
                                         self.ua_hash(user_agent), via)
        return token, session

    @staticmethod
    def first_password_allowed(p: Principal, now: float | None = None) -> bool:
        """T-52: 이메일 확인 링크로 만든 세션이고, 15분이 지나지 않았고, 아직 비밀번호가 없으면 True (메일 코드 없이 첫
        비밀번호를 만들 수 있음). 세션 회전(비밀번호 만들기 등) 뒤의 세션은 created_via 가 달라 다시 되지 않는다."""
        if p.session.created_via != "verify_email" or p.user.password_hash is not None:
            return False
        now_ts = time.time() if now is None else now
        return now_ts - p.session.created_at.timestamp() <= FIRST_PASSWORD_WINDOW_S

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

    @staticmethod
    def _state_throttle(state) -> Throttle:
        wait = backoff_seconds(state.recent)
        retry = 0
        if wait and state.last_age_s is not None and state.last_age_s < wait:
            retry = int(math.ceil(wait - state.last_age_s))
        return Throttle(state.recent, retry, state.recent >= LOGIN_FREE_FAILURES)

    def throttle(self, email_hmac: str, ip: str | None) -> Throttle:
        """지금 상태만 본다 (예약하지 않음; 화면 안내·시험용). 검증 전에는 reserve_attempt 를 쓴다."""
        worst = Throttle(0, 0, False)
        for key in self._fail_keys(email_hmac, ip):
            t = self._state_throttle(self.st.rate_state(key, LOGIN_WINDOW_S))
            worst = Throttle(max(t.failures, worst.failures), max(t.retry_after, worst.retry_after),
                             t.turnstile_required or worst.turnstile_required)
        return worst

    def reserve_attempt(self, email_hmac: str, ip: str | None, turnstile_token: object = None, *,
                        turnstile: bool = True) -> Reservation:
        """T-52: 비밀번호·코드를 검증하기 전에 실패 한 번을 원자적으로 예약한다. 막히면 ApiError (429
        too_many_attempts, 400 turnstile_required·turnstile_failed). 계정 키가 물러서기 중이면 거부. 주소 키만 물러서기
        중이면 Turnstile 이 설정되어 있을 때 Turnstile 을 요구하고 통과시킨다 (다른 계정의 로그인을 막지 않게);
        Turnstile 이 없으면 (루프백 로컬 시험에서만 가능) 거부. 성공하면 ``release`` 로 돌려준다."""
        acct, ipk = self._fail_keys(email_hmac, ip)
        ts = self.turnstile is not None and turnstile  # 로그인한 사용자의 본인 확인은 Turnstile 없이 (물러서기만)
        if ts:
            # Turnstile 이 필요한 상태인지 먼저 보고 (예약 없이) 필요하면 예약 전에 검증한다 (네트워크 호출을 트랜잭션
            # 밖에서). 동시에 들어온 요청이 이 확인을 함께 통과해도 아래 예약이 물러서기를 원자적으로 지킨다.
            now = self.throttle(email_hmac, ip)
            if now.turnstile_required and not (now.retry_after and self._account_blocked(acct)):
                if turnstile_token is None:
                    raise ApiError(400, "turnstile_required", "사람 확인(Turnstile)이 필요합니다",
                                   {"turnstile_required": True})
                if not self.turnstile_ok(turnstile_token, ip):
                    raise ApiError(400, "turnstile_failed", "사람 확인(Turnstile)에 실패했습니다. 다시 하세요")

        def decide(states):
            a, i = (self._state_throttle(x) for x in states)
            if a.retry_after:
                return [], ("deny", a.retry_after)
            if i.retry_after and not ts:
                return [], ("deny", i.retry_after)
            return [acct, ipk], ("ok", 0)

        verdict, retry = self.st.rate_reserve([acct, ipk], LOGIN_WINDOW_S, decide)
        if verdict == "deny":
            raise _too_many(retry, ts)
        return Reservation(acct, ipk)

    def _account_blocked(self, acct_key: str) -> bool:
        return bool(self._state_throttle(self.st.rate_state(acct_key, LOGIN_WINDOW_S)).retry_after)

    def release(self, res: Reservation, *, success: bool) -> None:
        """예약 돌려주기. success 면 계정 키의 실패 기록을 모두 지우고 주소 키는 하나 돌려준다. 검증하지 않고 끝난
        요청(Turnstile 없음·서버 바쁨)은 success=False 로 두 키 모두 하나씩 돌려준다."""
        if success:
            self.st.rate_reset(res.account_key)
        else:
            self.st.rate_release(res.account_key)
        self.st.rate_release(res.ip_key)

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
    def queue_mail(self, purpose: str, email_hmac: str, ip: str | None, message: Message | None) -> bool:
        """T-52: 메일 한도를 세고 (넘지 않았으면) 데이터베이스 대기열에 넣는다. message 가 None 이면 (없는 주소 등) 같은
        횟수 세기만 하고 넣지 않는다 — 있는 주소와 없는 주소가 같은 일을 하게.

        한도: 요청한 클라이언트(/64)별 하루 (가입 MAIL_SIGNUP_PER_CLIENT_DAY, 인증 mail_auth_per_client_day), 받는 주소별
        하루 (mail_address_day; 가입 메일만 — 인증 메일은 호출하는 쪽이 (주소, 클라이언트)로 셈), 용도별 사이트 하루 예산
        (MAIL_SIGNUP_DAY, MAIL_AUTH_DAY; 넘으면 처음 한 번 관리자 알림). 넘으면 False (보내지 않음)."""
        if purpose not in MAIL_PURPOSES:
            raise ValueError("purpose")
        cfg = self.cfg
        per_client = cfg.mail_signup_per_client_day if purpose == "signup" else cfg.mail_auth_per_client_day
        client = self.st.rate_add(f"mail_client:{purpose}:{self.ip_key(ip)}", DAY_S)
        ok = client.current <= per_client
        if purpose == "signup":
            addr = self.st.rate_add(f"mail_addr:{email_hmac[:40]}", DAY_S)
            ok = ok and addr.current <= cfg.mail_address_day
        else:
            self.st.rate_state(f"mail_addr:{email_hmac[:40]}", DAY_S)
        budget = cfg.mail_signup_day if purpose == "signup" else cfg.mail_auth_day
        if not ok:
            self.st.rate_state(f"mail_day:{purpose}", DAY_S)
            return False
        site = self.st.rate_add(f"mail_day:{purpose}", DAY_S, 1 if message is not None else 0)
        if site.current > budget:
            if site.current == budget + 1:
                self.st.audit_user(ALERT_SITE_MAIL, {"limit": budget, "purpose": purpose})
                log.warning("하루 메일 예산(%s, %d)에 닿아 메일을 보내지 않음", purpose, budget)
            return False
        if message is None:
            return False
        self.outbox.put(message, purpose)
        return True

    def link(self, path: str, token: str) -> str:
        return f"{self.cfg.public_origin}/#/{path}?token={token}"

    # -- 가입 열림 ----------------------------------------------------------------------------------
    def signup_open(self) -> bool:
        return self.st.get_site_setting(SIGNUP_OPEN_SETTING, True) is not False

    def is_admin_email(self, email: str) -> bool:
        return email in self.cfg.admin_emails

    def alert_once(self, action: str, detail: dict, every_s: int = 3600) -> None:
        """관리자 알림 감사 기록 (every_s 초에 한 번만)."""
        key = "alert:" + action.replace("alert.", "")
        if self.st.rate_add(key, every_s).current == 1:
            self.st.audit_user(action, detail)
            log.warning("관리자 알림: %s", action)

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
    def is_new_account(self, user, now: float | None = None) -> bool:
        if user.verified_at is None:
            return True
        now_ts = time.time() if now is None else now
        return now_ts - user.verified_at.timestamp() < self.cfg.new_account_s

    def quotas_of(self, user) -> Quotas:
        """기본 한도 → (T-52) 새 계정이면 projects·jobs_active·jobs_per_day 를 새 계정 한도와 견줘 작은 쪽 → 관리자 재정의."""
        base = self.cfg.quotas
        if self.is_new_account(user):
            lowered = {k: min(getattr(base, k), v) for k, v in self.cfg.new_quotas.items() if k in NEW_ACCOUNT_QUOTA_NAMES}
            base = base.with_overrides(lowered)
        return base.with_overrides(user.quota_overrides)

    def job_limits(self, user) -> JobLimits:
        q = self.quotas_of(user)
        return JobLimits(user.id, q.jobs_active, q.jobs_per_day, self.cfg.max_queue, q.ingest_queued)

    def new_code(self) -> str:
        return f"{secrets.randbelow(10 ** 6):06d}"

    def code_mac(self, token_id: uuid.UUID, user_id: uuid.UUID, code: str) -> str:
        return self.mac("login_code", f"{token_id}|{user_id}|{code}")

    def check_password_rules(self, password, email):
        return passwords.check(password, email)
