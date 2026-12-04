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

T-53 (세 번째 보안 검토)
- 로그인 실패 키를 비밀번호(``pw``)와 코드(``code``)로 나눈다 — 틀린 비밀번호가 코드 로그인을 막지 않고 그 반대도 같다.
  429 에는 다른 방법 안내 (``detail.alternatives``).
- ``LoginSlots``: 같은 계정·같은 클라이언트(/64)의 비밀번호 로그인은 동시에 하나 (다음 요청은 LOGIN_WAIT_S 만 기다림).
  실패 예약은 이 자리 안에서 하므로 같은 계정의 동시 로그인이 서로의 예약 때문에 막히지 않는다 (예약 수 = 실제 실패 수 +
  지금 하나).
- 메일: 받는 주소마다 움직이는 24시간 한도 (가입·확인 MAIL_SIGNUP_PER_ADDRESS_DAY 3, 인증 MAIL_AUTH_PER_ADDRESS_DAY 5;
  요청한 클라이언트와 관계없이). 인증 메일의 사이트 예산 가운데 MAIL_AUTH_ADMIN_RESERVE 는 관리자 몫 — 관리자 계정의
  메일은 사이트 예산으로 거절하지 않는다. 모든 하루 한도는 움직이는 24시간 (rate_add_moving).
- 클라이언트 주소: 믿는 머리글이 여러 번 오거나 목록(쉼표)이거나 주소가 아니면 ``ClientHeaderError`` (미들웨어가 400).
  /48 묶음(``client_bucket48``; IPv4 는 /24) 도 센다.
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
from contextlib import contextmanager
from dataclasses import dataclass

import store as store_pkg
from store.accounts import JobLimits

from server.accounts import passwords
from server.accounts.context import Principal
from server.accounts.legal import LegalTexts
from server.accounts.mailer import Message, lock_notice_message
from server.errors import ApiError
from server.settings import NEW_ACCOUNT_QUOTA_NAMES, Quotas, Settings

log = logging.getLogger("server.accounts")

COOKIE_NAME = "__Host-a03_session"
CODE_COOKIE = "__Host-a03_code"  # T-54 (N4): 로그인 코드를 요청한 브라우저 (10분)
DEVICE_COOKIE = "__Host-a03_device"  # T-54 (N4): 그 주소로 로그인한 적이 있는 브라우저 (서명; 90일)
DEVICE_TTL_S = 90 * 86400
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
AUTH_MAIL_SHARES = ("known", "anonymous", "admin")  # T-55 (F3b)
# T-56 (N2): 받는 주소마다 하루 이 수보다 많은 인증 메일(코드)에는 어느 브라우저에서나 쓸 수 있는 재설정 링크를 넣는다
RECOVERY_LINK_AFTER = 3
RECOVERY_TTL_S = 24 * 3600  # 메일 속 재설정 링크(코드 메일·잠금 알림)의 유효 시간 — 주소 전체 입력은 그대로 필요
# T-56 (N2): 받는 주소 상한 뒤의 "한 시간에 한 통" 은 그 주소로 오늘 이미 이만큼 받게 한 곳(/48·IPv4 /24)에는 주지 않음
HOUR_SLOT_NET_MAX = 3
MAIL_LIMITED_MESSAGE = ("이 주소로는 오늘 보낼 수 있는 메일을 거의 다 썼습니다 — 최근에 받은 메일의 '비밀번호 재설정' 링크를 "
                        "쓰거나 한 시간 뒤 다시 하세요")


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


def client_bucket48(ip: str | None) -> str:
    """T-53: 더 넓은 묶음 — IPv6 은 /48, IPv4 (사상된 IPv6 포함) 는 /24."""
    if not ip:
        return "unknown"
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip[:64]
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None:
            addr = addr.ipv4_mapped
        else:
            return "w:" + str(ipaddress.IPv6Network((addr, 48), strict=False))
    return "w:" + str(ipaddress.IPv4Network((addr, 24), strict=False))


def pepper_mac(pepper: bytes, label: str, value: str) -> str:
    return hmac.new(pepper, label.encode("utf-8") + b"\x00" + value.encode("utf-8"), hashlib.sha256).hexdigest()


def new_invite(st, cfg, count: int, days: int, created_by=None, note: str | None = None) -> tuple[uuid.UUID, str]:
    """T-54 (N8): 초대 링크를 만든다 (가입 count 번, days 일). 반환 (초대 id, 링크 — 이때 한 번만 보임; 저장은 HMAC 만)."""
    token = secrets.token_urlsafe(24)
    iid = st.create_invite(pepper_mac(cfg.session_pepper, "invite", token), int(count), int(days) * 86400,
                           created_by, note)
    return iid, f"{cfg.public_origin}/#/signup?invite={token}"


class ClientHeaderError(ValueError):
    """T-53: 믿는 클라이언트 주소 머리글이 여러 번 왔거나 목록이거나 주소가 아님 (400)."""


def parse_client_header(values: list[str]) -> str:
    """믿는 머리글 값들 → 정규화한 주소 (IPv4 에 사상된 IPv6 은 IPv4). 하나가 아니거나 목록·주소 아님 → 오류."""
    if len(values) != 1:
        raise ClientHeaderError("머리글이 여러 번 옴")
    raw = values[0].strip()
    if not raw or "," in raw or " " in raw:
        raise ClientHeaderError("머리글이 주소 하나가 아님")
    try:
        addr = ipaddress.ip_address(raw)
    except ValueError:
        raise ClientHeaderError("머리글이 주소가 아님") from None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return str(addr)


class LoginSlots:
    """T-53: 키(계정·클라이언트)마다 동시에 하나 (프로세스 하나; 스레드 사이). 이미 쓰는 키가 있으면 wait_s 동안
    기다리고 못 얻으면 429 ``busy``."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._held: set[str] = set()

    @contextmanager
    def hold(self, keys: tuple[str, ...], wait_s: float):
        deadline = time.monotonic() + wait_s
        with self._cond:
            while any(k in self._held for k in keys):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ApiError(429, "busy", "같은 계정 또는 같은 곳의 로그인이 처리 중입니다. 잠시 뒤 다시 하세요",
                                   {"retry_after": 3}, headers={"Retry-After": "3"})
                self._cond.wait(remaining)
            self._held.update(keys)
        try:
            yield
        finally:
            with self._cond:
                self._held.difference_update(keys)
                self._cond.notify_all()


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
    """reserve_attempt 가 예약한 실패 한 번 (성공하면 release 로 돌려줌). turnstile_verified (T-53): 예약하면서 Turnstile
    토큰을 이미 검증했는지 (같은 토큰을 두 번 검증하지 않게)."""

    account_key: str
    ip_key: str
    turnstile_verified: bool = False


# T-53: 막힌 방법 대신 쓸 수 있는 방법 (화면이 "이메일 코드로 로그인 / 비밀번호 재설정" 을 보여 줌)
ALTERNATIVES = {"pw": ["code_login", "password_reset"], "code": ["password_login", "password_reset"]}


def _too_many(retry_after: int, turnstile: bool, method: str = "pw") -> ApiError:
    return ApiError(429, "too_many_attempts", "시도가 너무 많습니다. 잠시 뒤 다시 하세요",
                    {"retry_after": retry_after, "turnstile_required": turnstile,
                     "method": method, "alternatives": ALTERNATIVES.get(method, [])},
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
        self.login_slots = LoginSlots()
        self._last_purge = 0.0
        passwords.GATE.configure(self.cfg.hash_concurrency, self.cfg.hash_queue)

    def __repr__(self) -> str:
        return "<AuthService>"

    # -- HMAC ---------------------------------------------------------------------
    def mac(self, label: str, value: str) -> str:
        return pepper_mac(self._pepper, label, value)

    def create_invite(self, count: int, days: int, created_by=None, note: str | None = None) -> tuple[uuid.UUID, str]:
        return new_invite(self.st, self.cfg, count, days, created_by, note)

    def ip_key(self, ip: str | None) -> str:
        """클라이언트 단위(/64)의 HMAC 앞 32자 (T-52: IPv6 은 /64 로 묶어 셈)."""
        return self.mac("ip", client_bucket(ip))[:32]

    def ip_key48(self, ip: str | None) -> str:
        return self.mac("ip48", client_bucket48(ip))[:32]

    @staticmethod
    def client_bucket(ip: str | None) -> str:
        return client_bucket(ip)

    @staticmethod
    def client_bucket48(ip: str | None) -> str:
        return client_bucket48(ip)

    def ua_hash(self, ua: str | None) -> str | None:
        return None if not ua else self.mac("ua", ua[:512])

    # -- 클라이언트 주소 ------------------------------------------------------------
    def client_ip(self, scope, host: str) -> str:
        """TRUSTED_IP_HEADER 가 설정되어 있고 Host 가 공개 호스트일 때만 그 머리글을, 아니면 소켓 상대 주소."""
        peer = (scope.get("client") or ("unknown", 0))[0] or "unknown"
        name = self.cfg.trusted_ip_header
        if name and host in self.cfg.public_hosts:
            values = [v.decode("latin-1") for k, v in scope.get("headers") or [] if k.decode("latin-1").lower() == name]
            if values:  # T-53: 여러 번·목록·주소 아님 → ClientHeaderError (미들웨어가 400)
                return parse_client_header(values)
        return peer

    # -- 세션 ------------------------------------------------------------------------
    def new_session(self, user_id: uuid.UUID, user_agent: str | None,
                    via: str | None = None) -> tuple[str, store_pkg.models.Session]:
        token = secrets.token_urlsafe(32)
        session = self.st.create_session(user_id, self.mac("session", token), self.cfg.session_absolute_s,
                                         self.ua_hash(user_agent), via, max_active=self.cfg.max_sessions)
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
    def _fail_keys(self, email_hmac: str, ip: str | None, method: str = "pw") -> tuple[str, str]:
        """T-53: 방법(pw | code)마다 따로 센다."""
        if method not in ALTERNATIVES:
            raise ValueError("method")
        return f"login_fail:{method}:a:{email_hmac[:40]}", f"login_fail:{method}:i:{self.ip_key(ip)}"

    @staticmethod
    def _state_throttle(state) -> Throttle:
        wait = backoff_seconds(state.recent)
        retry = 0
        if wait and state.last_age_s is not None and state.last_age_s < wait:
            retry = int(math.ceil(wait - state.last_age_s))
        return Throttle(state.recent, retry, state.recent >= LOGIN_FREE_FAILURES)

    def throttle(self, email_hmac: str, ip: str | None, method: str = "pw") -> Throttle:
        """지금 상태만 본다 (예약하지 않음; 화면 안내·시험용). 검증 전에는 reserve_attempt 를 쓴다."""
        worst = Throttle(0, 0, False)
        for key in self._fail_keys(email_hmac, ip, method):
            t = self._state_throttle(self.st.rate_state(key, LOGIN_WINDOW_S))
            worst = Throttle(max(t.failures, worst.failures), max(t.retry_after, worst.retry_after),
                             t.turnstile_required or worst.turnstile_required)
        return worst

    def reserve_attempt(self, email_hmac: str, ip: str | None, turnstile_token: object = None, *,
                        turnstile: bool = True, method: str = "pw") -> Reservation:
        """T-52: 비밀번호·코드를 검증하기 전에 실패 한 번을 원자적으로 예약한다. 막히면 ApiError (429
        too_many_attempts, 400 turnstile_required·turnstile_failed). 계정 키가 물러서기 중이면 거부. 주소 키만 물러서기
        중이면 Turnstile 이 설정되어 있을 때 Turnstile 을 요구하고 통과시킨다 (다른 계정의 로그인을 막지 않게);
        Turnstile 이 없으면 (루프백 로컬 시험에서만 가능) 거부. 성공하면 ``release`` 로 돌려준다."""
        acct, ipk = self._fail_keys(email_hmac, ip, method)
        ts = self.turnstile is not None and turnstile  # 로그인한 사용자의 본인 확인은 Turnstile 없이 (물러서기만)
        verified = False
        if ts:
            # Turnstile 이 필요한 상태인지 먼저 보고 (예약 없이) 필요하면 예약 전에 검증한다 (네트워크 호출을 트랜잭션
            # 밖에서). 동시에 들어온 요청이 이 확인을 함께 통과해도 아래 예약이 물러서기를 원자적으로 지킨다.
            now = self.throttle(email_hmac, ip, method)
            # T-54 (N4): 계정 키가 물러서기 중이어도 거부하지 않고 Turnstile 을 요구한다 (남이 틀린 비밀번호로 주인을 잠그지
            # 못하게; 검증은 그대로 함)
            if now.turnstile_required or now.retry_after:
                if turnstile_token is None:
                    raise ApiError(400, "turnstile_required", "사람 확인(Turnstile)이 필요합니다",
                                   {"turnstile_required": True})
                if not self.turnstile_ok(turnstile_token, ip):
                    raise ApiError(400, "turnstile_failed", "사람 확인(Turnstile)에 실패했습니다. 다시 하세요")
                verified = True

        def decide(states):
            a, i = (self._state_throttle(x) for x in states)
            if a.retry_after and not verified:  # T-54: Turnstile 을 통과했으면 계정 물러서기 중에도 검증
                return [], ("deny", a.retry_after)
            if i.retry_after and not verified:
                return [], ("deny", i.retry_after)
            return [acct, ipk], ("ok", 0)

        verdict, retry = self.st.rate_reserve([acct, ipk], LOGIN_WINDOW_S, decide)
        if verdict == "deny":
            if ts:  # 그새 물러서기가 시작됨 (동시 요청): Turnstile 을 요구 (거부가 아님)
                raise ApiError(400, "turnstile_required", "사람 확인(Turnstile)이 필요합니다", {"turnstile_required": True})
            raise _too_many(retry, ts, method)
        return Reservation(acct, ipk, verified)

    def _account_blocked(self, acct_key: str) -> bool:
        return bool(self._state_throttle(self.st.rate_state(acct_key, LOGIN_WINDOW_S)).retry_after)

    def release(self, res: Reservation, *, success: bool) -> None:
        """예약 돌려주기. success 면 계정 키의 실패 기록을 모두 지우고 주소 키는 하나 돌려준다. 검증하지 않고 끝난
        요청(Turnstile 없음·서버 바쁨)은 success=False 로 두 키 모두 하나씩 돌려준다."""
        # T-53: 키마다 따로 (하나가 실패해도 다른 하나는 돌려줌)
        try:
            if success:
                self.st.rate_reset(res.account_key)
            else:
                self.st.rate_release(res.account_key)
        finally:
            self.st.rate_release(res.ip_key)

    def may_wait_for_hash(self, token: object, ip: str | None, res: Reservation | None = None) -> bool:
        """T-53: 해시 자리를 기다릴 수 있는지 — Turnstile 이 없으면(루프백 시험) 언제나, 있으면 이 요청이 Turnstile 을
        통과했을 때만 (예약 때 이미 검증했으면 다시 검증하지 않음). 토큰이 없으면 False (자리가 바로 있을 때만 들어감).
        토큰이 있으면 언제나 검증한다 — 줄이 비어 보였다가 그새 차는 경쟁에서 Turnstile 을 가진 사용자가 400 을 받지 않게."""
        if self.turnstile is None or (res is not None and res.turnstile_verified):
            return True
        if token is None:
            return False
        return self.turnstile_ok(token, ip)

    def login_slot(self, email_hmac: str, ip: str | None):
        """T-53: 같은 계정·같은 클라이언트(/64)의 비밀번호 로그인은 동시에 하나."""
        return self.login_slots.hold((f"a:{email_hmac[:40]}", f"c:{self.ip_key(ip)}"), self.cfg.login_wait_s)

    def record_failure(self, email_hmac: str, ip: str | None, method: str = "pw") -> None:
        for key in self._fail_keys(email_hmac, ip, method):
            self.st.rate_add(key, LOGIN_WINDOW_S)

    def clear_account_failures(self, email_hmac: str) -> None:
        for method in ALTERNATIVES:
            self.st.rate_reset(self._fail_keys(email_hmac, None, method)[0])

    # -- Turnstile -------------------------------------------------------------------------
    def turnstile_ok(self, token: object, ip: str | None) -> bool:
        if self.turnstile is None:
            return True
        return self.turnstile.verify(token, ip)

    # -- 메일 ----------------------------------------------------------------------------------
    @property
    def mail_off(self) -> bool:
        """MAIL_BACKEND=none — 어떤 메일도 보내지 않는다 (가입·코드·재설정·알림 모두; 화면에는 "보낼 수 없음" 으로 알림)."""
        return self.cfg.mail_backend == "none"

    def admit_mail(self, purpose: str, email_hmac: str, ip: str | None, *, real: bool = True,
                   admin: bool = False, device: str | None = None, invite: bool = False) -> bool:
        """T-52·T-53: 메일 한 통을 보내도 되는지 세고 판단한다 (넣지는 않음). real=False 이면 (없는 주소 등) 같은 횟수
        세기만 하고 False — 있는 주소와 없는 주소가 같은 일을 하게.

        가입 메일: 클라이언트(/64)·/48 하루 한도 → 받는 주소 하루 (MAIL_SIGNUP_PER_ADDRESS_DAY) → 사이트 MAIL_SIGNUP_DAY.
        인증 메일 (T-55 F3b): 몫 (``auth_share``) — 그 주소의 알려진 기기 쿠키를 가진 요청 = ``known`` (MAIL_AUTH_KNOWN_DAY),
        관리자 계정 = ``admin`` (MAIL_AUTH_ADMIN_RESERVE), 그 밖 = ``anonymous`` (MAIL_AUTH_ANONYMOUS_DAY). 몫은 단단하다
        (관리자도 넘지 못함 — 메일 서비스의 하루 한도를 넘지 않게; F7). 익명 요청은 다른 몫을 쓸 수 없다. 클라이언트(/64)
        ·/48 하루 한도 (MAIL_AUTH_PER_CLIENT_DAY·MAIL_AUTH_PER_48_DAY, 기본 6 — 익명 몫 25 보다 한참 아래) 는 모든 몫에.
        받는 주소: 알려진 기기는 기기마다 MAIL_KNOWN_DEVICE_DAY (5); 그 밖은 (받는 주소, /48) 5 와 받는 주소 전체 15 —
        (F3c) 이 상한에 닿은 뒤에도 받는 주소마다 한 시간에 한 통은 보낸다 (이 끝점들은 언제나 Turnstile 을 통과한 요청만
        받음 — 공격자가 주인을 계속 막으려면 매시간 Turnstile 값을 치러야 하고, 그러지 않으면 주인은 한 시간 안에 받음;
        메일 폭탄은 받는 주소마다 하루 15 + 시간마다 1, 모두 익명 몫 25 안)."""
        if purpose not in MAIL_PURPOSES:
            raise ValueError("purpose")
        if self.mail_off:
            return False
        if purpose == "signup":
            return self._admit_signup_mail(email_hmac, ip, real=real, invite=invite)
        return self.admit_auth_mail(email_hmac, ip, real=real, admin=admin, device=device) == "ok"

    def admit_auth_mail(self, email_hmac: str, ip: str | None, *, real: bool = True, admin: bool = False,
                        device: str | None = None, phantom: bool = False) -> str:
        """인증 메일 한 통을 세고 판단한다 → ``"ok"`` (보냄), ``"ceiling"`` (받는 주소 상한 때문에 못 보냄 — 화면이 정직하게
        알려도 됨), ``"refused"`` (그 밖: 클라이언트 한도·몫 바닥·보낼 것 없음).

        T-56 (N2): ``phantom=True`` = 보낼 메일은 없지만 (없는 주소·확인 전·중지 계정) 받는 주소 횟수는 있는 계정과 **똑같이**
        센다 — 그래서 "ceiling" 답이 계정이 있는지 알려 주지 않는다 (있는·없는 주소가 같은 수에서 같은 답). 몫은 더하지
        않고 상태만 본다 (몫이 바닥이면 있는 계정처럼 받는 주소 수를 돌려줌). 이 행들은 rate_counter 의 보존 기간(3일
        purge)과 클라이언트 한도(/64·/48 하루 6, Turnstile)로 묶인다.
        상한 뒤의 한 시간 한 통 (T-55 F3c) 은 그 받는 주소로 오늘 이미 HOUR_SLOT_NET_MAX (3) 통 이상을 보내게 한 곳(/48,
        IPv4 는 /24)에서 온 요청에는 주지 않는다 — 공격자가 그 자리를 먼저 차지하지 못하게."""
        cfg = self.cfg
        if self.mail_off:
            return "refused"
        counting = real or phantom
        known = device is not None and self.device_ok(device, email_hmac)
        share = "known" if known else ("admin" if admin else "anonymous")
        client = self.st.rate_add_moving(f"mail_client:auth:{self.ip_key(ip)}")
        wide = self.st.rate_add_moving(f"mail_client48:auth:{self.ip_key48(ip)}")
        share_key = f"mail_share:{share}"
        if client.current > cfg.mail_auth_per_client_day or wide.current > cfg.mail_auth_per_48_day or not counting:
            self.st.rate_state_moving(f"mail_rcpt:auth:{email_hmac[:40]}")
            self.st.rate_state_moving(share_key)
            return "refused"
        released: list[str] = []
        if share == "known":
            # T-54 (N4): 그 주소로 로그인한 적이 있는 브라우저 — 받는 주소 한도 대신 그 기기 몫 (하루 5)
            dev_key = f"mail_dev:{self.mac('dev', device)[:40]}"
            if self.st.rate_add_moving(dev_key).current > cfg.known_device_mail_day:
                self.st.rate_state_moving(share_key)
                return "refused"
            released.append(dev_key)
        else:
            net_key = f"mail_rcpt_net:{email_hmac[:40]}:{self.ip_key48(ip)}"
            rcpt_key = f"mail_rcpt:auth:{email_hmac[:40]}"
            net = self.st.rate_add_moving(net_key)
            rcpt = self.st.rate_add_moving(rcpt_key)
            if net.current > cfg.mail_auth_rcpt_net_day or rcpt.current > cfg.mail_auth_address_day:
                self.st.rate_release(rcpt_key)
                # T-55 (F3c): 상한 뒤에도 받는 주소마다 한 시간에 한 통 (Turnstile 을 통과한 요청만 여기 옴).
                # T-56 (N2): 이 곳이 이미 HOUR_SLOT_NET_MAX 통 이상을 받게 했으면 그 자리를 주지 않음
                if net.current - 1 >= HOUR_SLOT_NET_MAX:
                    self.st.rate_release(net_key)
                    self.st.rate_state_moving(share_key)
                    return "ceiling"
                hour = self.st.rate_add(f"mail_rcpt_hour:{email_hmac[:40]}", 3600)
                if hour.current > 1:
                    self.st.rate_release(net_key)
                    self.st.rate_state_moving(share_key)
                    return "ceiling"
                released.append(net_key)  # 한 시간 자리로 보내면 이 곳의 수에 남는다
            else:
                released += [net_key, rcpt_key]
        limit = {"known": cfg.mail_auth_known_day, "admin": cfg.mail_admin_reserve,
                 "anonymous": cfg.mail_auth_anonymous_day}[share]
        if not real:  # phantom: 몫은 보기만 (더하지 않음) — 바닥이면 있는 계정처럼 돌려줌
            if self.st.rate_state_moving(share_key).current >= limit:
                for key in released:
                    self.st.rate_release(key)
            return "refused"
        site = self.st.rate_add_moving(share_key)
        if site.current > limit:
            self.st.rate_release(share_key)
            for key in released:
                self.st.rate_release(key)
            self.alert_once(ALERT_SITE_MAIL, {"limit": limit, "purpose": "auth", "share": share})
            log.warning("인증 메일 몫(%s, %d)에 닿아 메일을 보내지 않음", share, limit)
            return "refused"
        self.st.rate_add_moving("mail_day:auth")  # 사이트 합계 (관리 화면의 오늘 보낸 인증 메일)
        return "ok"

    def recovery_link_due(self, email_hmac: str) -> bool:
        """T-56 (N2): 보낸 인증 메일을 받는 주소마다 세고, 오늘 RECOVERY_LINK_AFTER (3) 통을 넘으면 True — 그 메일에는
        어느 브라우저에서나 쓸 수 있는 재설정 링크를 넣는다 (공격자가 부른 메일로도 주인이 바로 되찾게)."""
        return self.st.rate_add_moving(f"mail_sent:{email_hmac[:40]}").current > RECOVERY_LINK_AFTER

    def new_recovery_link(self, user) -> str:
        """T-56 (N2): 재설정 링크 하나 (RECOVERY_TTL_S; 앞선 재설정 링크를 없애지 않음 — 공격자가 부른 새 메일이 주인이
        열고 있는 링크를 끊지 못하게)."""
        token = secrets.token_urlsafe(32)
        self.st.create_token(user.id, "reset_password", self.mac("reset_password", token), RECOVERY_TTL_S,
                             retire=False)
        return self.link("reset", token)

    def _admit_signup_mail(self, email_hmac: str, ip: str | None, *, real: bool, invite: bool) -> bool:
        cfg = self.cfg
        if invite:  # T-54 (N8): 초대로 한 가입은 클라이언트별 한도 대신 초대의 몫 (그 몫은 호출자가 이미 셈)
            client = wide = None
        else:
            client = self.st.rate_add_moving(f"mail_client:signup:{self.ip_key(ip)}")
            wide = self.st.rate_add_moving(f"mail_client48:signup:{self.ip_key48(ip)}")
        rcpt_key = f"mail_rcpt:signup:{email_hmac[:40]}"
        site_key = "mail_day:signup"
        if (client is not None and (client.current > cfg.mail_signup_per_client_day
                                    or wide.current > cfg.mail_signup_per_48_day)) or not real:
            self.st.rate_state_moving(rcpt_key)
            self.st.rate_state_moving(site_key)
            return False
        if self.st.rate_add_moving(rcpt_key).current > cfg.mail_address_day:
            self.st.rate_state_moving(site_key)
            return False
        site = self.st.rate_add_moving(site_key)
        if site.current > cfg.mail_signup_day:
            self.st.rate_release(site_key)
            self.st.rate_release(rcpt_key)
            self.alert_once(ALERT_SITE_MAIL, {"limit": cfg.mail_signup_day, "purpose": "signup"})
            log.warning("하루 메일 예산(%s, %d)에 닿아 메일을 보내지 않음", "signup", cfg.mail_signup_day)
            return False
        return True

    def queue_mail(self, purpose: str, email_hmac: str, ip: str | None, message: Message | None, *,
                   admin: bool = False, device: str | None = None) -> bool:
        """admit_mail 로 세고 (보내도 되면) 데이터베이스 대기열에 넣는다. message 가 None 이면 세기만 (False)."""
        if not self.admit_mail(purpose, email_hmac, ip, real=message is not None, admin=admin, device=device):
            return False
        self.outbox.put(message, purpose)
        return True

    def signup_mail_available(self) -> bool:
        """T-54 (N5): 오늘(움직이는 24시간) 가입 메일 예산이 남았는지 — 공개 상태 (주소마다의 정보는 없음)."""
        if self.mail_off:
            return False
        return self.st.rate_state_moving("mail_day:signup").current < self.cfg.mail_signup_day

    def auth_mail_available(self) -> dict[str, bool]:
        """T-55 (F3b): 인증 메일 몫이 남았는지 — 공개 상태 {known, anonymous} (주소마다의 정보는 없음)."""
        cfg = self.cfg
        if self.mail_off:
            return {"known": False, "anonymous": False}
        return {"known": self.st.rate_state_moving("mail_share:known").current < cfg.mail_auth_known_day,
                "anonymous": self.st.rate_state_moving("mail_share:anonymous").current < cfg.mail_auth_anonymous_day}

    def notify_password_lock(self, user) -> bool:
        """T-55 (F3d): 알려지지 않은 기기의 비밀번호 실패가 하루 한도에 닿았음을 주인에게 알린다 — 계정마다 하루 한 통.
        T-56 (N2): 몫은 알림 몫 (MAIL_NOTICE_DAY 5; 관리자 몫이 아님), 알림에는 어느 브라우저에서나 쓸 수 있는 재설정 링크.
        보냈으면 True."""
        if self.st.rate_add_moving(f"pw_lock_notice:{user.id}").current > 1:
            return False
        share_key = "mail_share:notice"
        if self.st.rate_add_moving(share_key).current > self.cfg.mail_notice_day:
            self.st.rate_release(share_key)
            self.alert_once(ALERT_SITE_MAIL, {"limit": self.cfg.mail_notice_day, "purpose": "notice"})
            return False
        self.st.rate_add_moving("mail_day:auth")
        self.outbox.put(lock_notice_message(user.email, self.new_recovery_link(user)), "notice")
        return True

    # -- 비밀번호 실패: 알려지지 않은 기기 (T-55 F3d) ------------------------------------------------
    def password_unknown_key(self, email_hmac: str) -> str:
        return f"pw_unknown:{email_hmac[:40]}"

    def password_closed_for_unknown(self, email_hmac: str) -> bool:
        return self.st.rate_state_moving(self.password_unknown_key(email_hmac)).current >= self.cfg.password_unknown_day

    def password_locked_retry(self, email_hmac: str) -> int:
        """T-56 (N2): 닫힌 비밀번호 방법이 다시 열리기까지의 실제 초 (움직이는 24시간 창에서 실패 수가 한도 아래로)."""
        return max(1, self.st.rate_moving_retry(self.password_unknown_key(email_hmac), self.cfg.password_unknown_day))

    def clear_password_lock(self, email_hmac: str) -> None:
        """T-56 (N2): 재설정을 마치면 알려지지 않은 기기의 비밀번호 잠금을 푼다."""
        self.st.rate_reset(self.password_unknown_key(email_hmac))

    # -- 알려진 기기·코드 브라우저 (T-54 N4) -----------------------------------------------------------
    def device_cookie(self, email_hmac: str, now: float | None = None) -> str:
        """서명한 알려진 기기 쿠키 값 = 무작위 id . 만료(초) . HMAC(주소 HMAC|계정 시대|id|만료) 앞 32자.
        T-56 (N7): 계정 시대 (store.device_epoch — 비밀번호 해시에서 유도) 가 서명에 들어가 비밀번호를 바꾸거나 재설정하면
        앞서 준 쿠키가 모두 무효가 된다 (재설정한 기기는 그 응답에서 새 쿠키를 받음)."""
        rid = secrets.token_urlsafe(12)
        exp = int((time.time() if now is None else now) + DEVICE_TTL_S)
        epoch = self.st.device_epoch(email_hmac)
        sig = self.mac("device", f"{email_hmac}|{epoch}|{rid}|{exp}")[:32]
        return f"{rid}.{exp}.{sig}"

    def device_ok(self, value: str | None, email_hmac: str, now: float | None = None) -> bool:
        if not value or len(value) > 120 or value.count(".") != 2:
            return False
        rid, exp, sig = value.split(".")
        if not exp.isdigit() or int(exp) < (time.time() if now is None else now):
            return False
        epoch = self.st.device_epoch(email_hmac)
        return hmac.compare_digest(sig, self.mac("device", f"{email_hmac}|{epoch}|{rid}|{exp}")[:32])

    def device_cookie_header(self, value: str) -> str:
        return f"{DEVICE_COOKIE}={value}; Path=/; Max-Age={DEVICE_TTL_S}; HttpOnly; Secure; SameSite=Strict"

    def code_challenge(self) -> tuple[str, str]:
        """(쿠키 값, 저장할 HMAC)."""
        value = secrets.token_urlsafe(24)
        return value, self.mac("code_challenge", value)

    def code_challenge_mac(self, value: str | None) -> str | None:
        if not value or len(value) > 100:
            return None
        return self.mac("code_challenge", value)

    @staticmethod
    def code_cookie_header(value: str) -> str:
        return f"{CODE_COOKIE}={value}; Path=/; Max-Age={CODE_TTL_S}; HttpOnly; Secure; SameSite=Strict"

    def admit_pending(self, ip: str | None) -> bool:
        """T-53: 확인하지 않은 가입을 이 클라이언트가 더 만들 수 있는지 (세면서). /64 (IPv4 주소) 마다 하루
        SIGNUP_PENDING_PER_CLIENT_DAY, /48 (IPv4 /24) 마다 SIGNUP_PENDING_PER_48_DAY."""
        a = self.st.rate_add_moving(f"pending_new:c:{self.ip_key(ip)}")
        b = self.st.rate_add_moving(f"pending_new:w:{self.ip_key48(ip)}")
        return a.current <= self.cfg.pending_per_client_day and b.current <= self.cfg.pending_per_48_day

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
        if self.is_new_storage_account(user):  # T-56 (N5): 확인한 지 7일 안 — 저장 50 MiB (store 의 정책과 같은 규칙)
            base = base.with_overrides({"stored_bytes": min(base.stored_bytes, self.cfg.new_stored_bytes)})
        return base.with_overrides(user.quota_overrides)

    def is_new_storage_account(self, user, now: float | None = None) -> bool:
        if user.verified_at is None:
            return True
        now_ts = time.time() if now is None else now
        return now_ts - user.verified_at.timestamp() < self.cfg.new_storage_s

    def job_limits(self, user) -> JobLimits:
        q = self.quotas_of(user)
        return JobLimits(user.id, q.jobs_active, q.jobs_per_day, self.cfg.max_queue, q.ingest_queued,
                         q.job_runtime_s_day or None)

    def new_code(self) -> str:
        return f"{secrets.randbelow(10 ** 6):06d}"

    def code_mac(self, token_id: uuid.UUID, user_id: uuid.UUID, code: str) -> str:
        return self.mac("login_code", f"{token_id}|{user_id}|{code}")

    def check_password_rules(self, password, email):
        return passwords.check(password, email)
