"""계정 모드 API (T-50): ``/api/v1/auth/...`` (가입·확인·로그인·코드·비밀번호·내 계정) 와 ``/api/v1/admin/...``.

모든 끝점은 JSON 만 받고 같은 오류 형식(server.errors)을 쓴다. 응답에는 ``Cache-Control: no-store`` (SecurityMiddleware).
계정을 알아낼 수 없게: 가입, 재설정 요청, 코드 요청, 확인 메일 다시 보내기는 주소가 있든 없든·확인했든 안 했든 같은
상태(202)와 같은 본문으로 답하고, 처리 시간도 비슷하게 한다 (비밀번호 해시는 계정 확인 전에, 메일은 대기열로).
로그인 실패는 계정과 클라이언트 주소마다 센다 (server.accounts.service). 계정 모드가 아니면 이 끝점들은 403
``accounts_off`` 다 (launch·local 모드의 동작은 바뀌지 않음).

T-52 (두 번째 보안 검토)
- 가입은 비밀번호를 받지 않는다 (이메일·표시 이름·약관·Turnstile 만; ``password`` 필드는 422). 확인 링크를 열면 로그인되고,
  그 세션(created_via = verify_email)으로 15분 안에는 메일 코드 없이 첫 비밀번호를 만들 수 있다 (``POST
  /auth/password/change`` 에 new_password 만). 그 뒤에는 예전처럼 "방금 받은 메일 코드" 가 필요하다.
- 확인 전 다시 가입·다시 보내기: 쓸 수 있는 앞선 토큰을 없애거나 바꾸지 않는다. 같은 주소로 확인 메일은 10분에 한 번.
- 사용자 수 한도는 확인한 계정만 센다. 정원이 차면 가입은 403 ``signup_full`` ("가입 정원이 찼습니다") — 저장된 가입 열림
  설정은 바꾸지 않는다 (정원이 나면 저절로 다시 받음). 확인하지 않은 가입 수가 한도(SITE_MAX_PENDING)면 202 로 답하되
  아무것도 만들지·보내지 않고 관리자 알림.
- 로그인·코드 로그인·본인 확인은 검증 전에 실패 한 번을 원자적으로 예약한다 (service.reserve_attempt).
- 사용 중지된 계정의 비밀번호 로그인은 틀린 비밀번호와 같은 401 (비밀번호가 맞았는지 알리지 않음). 메일 코드가 맞은 뒤에만
  "사용이 중지된 계정" (403 account_disabled) 을 알린다 — 메일함을 가진 사람만 상태를 안다.
- 코드 요청: (주소, 요청한 클라이언트 /64) 마다 15분 3번·하루 10번. 넘으면 보내지 않고 202 (앞서 보낸 코드는 그대로 쓸 수
  있음 — 남이 요청해 주인을 막지 못하게).
- 공개 인증 끝점은 SecurityMiddleware 가 요청 시작부터 AUTH_FLOOR_S (기본 0.25초) 가 지난 뒤에 답한다 (비동기 대기).
- 소유자 없는 기존 프로젝트는 확인할 때 넘기지 않는다 (``python -m server.admin assign-orphans``).

T-53 (세 번째 보안 검토)
- 남의 확인·재설정 링크로 로그인 CSRF: 다른 사용자로 로그인된 요청이면 토큰을 쓰지 않고 409 ``signed_in_as_other``.
  ``POST /auth/verify/peek``·``/auth/password/reset/peek`` (쓰지 않고 가린 주소 ``ab***@도메인`` 만) — 화면은 그 주소를
  보여 주고 [확인] 을 눌러야 보낸다 (자동 POST 없음). 약관 동의와 표시 이름은 확인 화면에서 받아 확인할 때 기록한다
  (가입 때 받지 않음: 가입 요청에 display_name·accept_terms·terms_version 이 있으면 422).
- 로그인 코드·재설정 메일은 활성 계정에만 (확인 전·중지 계정 → 아무것도 보내지 않고 같은 202). 받는 주소마다 하루 한도.
  확인 전 계정은 코드·재설정으로 활성이 되지 않는다 (확인 링크 + 약관 동의로만).
- 가입: 클라이언트(/64·/48)마다 하루 확인 대기 계정 수 한도, 확인 메일을 넣을 수 없으면 계정을 만들지 않음, 대기 계정 한도에서는
  가장 오래된 대기 계정을 지우고 받는다.
- 비밀번호 로그인: 계정·클라이언트마다 동시 1 (service.LoginSlots), 해시 줄은 Turnstile 을 통과한 요청만
  (passwords.TurnstileNeeded → 400 ``turnstile_required``). 실패 세기는 비밀번호·코드 따로.
- 로그인 코드는 가장 최근 3개가 모두 쓸 수 있다 (새 코드를 요청해도 앞선 코드를 없애지 않음).
"""

from __future__ import annotations

import hmac
import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

import store as store_pkg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr
from store.storage import WRITE_BUDGET_FACTOR

from server.accounts import passwords
from server.accounts.context import principal
from server.accounts.mailer import code_message, reset_message, verify_message
from server.accounts.service import (
    ALERT_PENDING,
    CODE_COOKIE,
    CODE_MAX_ATTEMPTS,
    CODE_REQ_PER_DAY,
    CODE_REQ_PER_WINDOW,
    CODE_REQ_WINDOW_S,
    CODE_TTL_S,
    COOKIE_NAME,
    DEVICE_COOKIE,
    FIRST_PASSWORD_WINDOW_S,
    MAIL_LIMITED_MESSAGE,
    RESET_TTL_S,
    SIGNUP_OPEN_SETTING,
    VERIFY_RESEND_GAP_S,
    VERIFY_TTL_S,
    AuthService,
    Reservation,
)
from server.errors import ApiError
from server.settings import QUOTA_NAMES, Settings, normalize_email

log = logging.getLogger("server.accounts")

ACCEPTED = {"status": "accepted",
            "message": "요청을 받았습니다. 메일이 곧 오지 않으면 주소를 확인하고 잠시 뒤 다시 하세요."}
PUBLIC_AUTH_PATHS = frozenset({
    "/api/v1/auth/config", "/api/v1/auth/signup", "/api/v1/auth/verify", "/api/v1/auth/resend-verification",
    "/api/v1/auth/login", "/api/v1/auth/code/request", "/api/v1/auth/code/login",
    "/api/v1/auth/password/reset-request", "/api/v1/auth/password/reset",
    "/api/v1/auth/verify/peek", "/api/v1/auth/password/reset/peek",  # T-53
})


# ---------------------------------------------------------------------------
# 요청 모양
# ---------------------------------------------------------------------------


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


Email = Annotated[StrictStr, Field(min_length=3, max_length=320)]
Password = Annotated[StrictStr, Field(min_length=1, max_length=1000)]
Turnstile = Annotated[StrictStr, Field(max_length=2048)]


class SignupRequest(_Body):
    """T-52: 비밀번호 없음 (모르는 필드 ``password`` 는 422). T-53: 표시 이름·약관 동의도 받지 않는다 (확인 화면에서;
    ``VerifyRequest``). T-54 (N8): 초대 토큰 ``invite`` (SIGNUP_MODE=invite 면 반드시)."""

    email: Email
    turnstile: Turnstile | None = None
    invite: Annotated[StrictStr, Field(min_length=10, max_length=100)] | None = None


class TokenRequest(_Body):
    token: Annotated[StrictStr, Field(min_length=10, max_length=100)]


class VerifyRequest(_Body):
    """T-53: 확인 화면에서 보내는 것 — 링크 토큰, 약관 동의 (이때 기록), 표시 이름 (주지 않으면 비움)."""

    token: Annotated[StrictStr, Field(min_length=10, max_length=100)]
    accept_terms: StrictBool
    terms_version: Annotated[StrictStr, Field(min_length=16, max_length=16)]
    display_name: Annotated[StrictStr, Field(max_length=100)] | None = None
    # T-54 (N9): 로그인하지 않은 사람은 이메일 주소 전체를 입력해야 한다 (서버에서 비교)
    email: Email | None = None
    # T-55 (F3a): 가입을 마치려면 비밀번호를 반드시 정한다 (코드만 쓰는 계정 없음; 코드 로그인은 두 번째 방법)
    password: Password


class EmailRequest(_Body):
    email: Email
    turnstile: Turnstile | None = None


class LoginRequest(_Body):
    email: Email
    password: Password
    turnstile: Turnstile | None = None


class CodeLoginRequest(_Body):
    email: Email
    code: Annotated[StrictStr, Field(min_length=1, max_length=20)]
    turnstile: Turnstile | None = None


class ResetRequest(_Body):
    token: Annotated[StrictStr, Field(min_length=10, max_length=100)]
    new_password: Password
    email: Email | None = None  # T-54 (N9): 로그인하지 않은 사람은 주소 전체


class ChangePasswordRequest(_Body):
    """비밀번호가 있으면 current_password, 없으면 (코드 전용 계정) 방금 받은 이메일 코드 ``code`` 가 필요하다.
    T-52: 이메일 확인 링크로 로그인한 세션은 15분 안에 (비밀번호가 아직 없을 때) 둘 다 없이 첫 비밀번호를 만들 수 있다."""

    current_password: Password | None = None
    code: Annotated[StrictStr, Field(min_length=1, max_length=20)] | None = None
    new_password: Password


class ProofRequest(_Body):
    """본인 확인: 비밀번호 또는 방금 받은 이메일 로그인 코드 (code/request 로 받음)."""

    password: Password | None = None
    code: Annotated[StrictStr, Field(min_length=1, max_length=20)] | None = None


class ProfilePatch(_Body):
    display_name: Annotated[StrictStr, Field(max_length=100)] | None


class QuotaPatch(_Body):
    overrides: dict[Literal[QUOTA_NAMES], Annotated[StrictInt, Field(ge=0, le=10 ** 12)]]  # type: ignore[valid-type]


class SiteSettingsPatch(_Body):
    signup_open: StrictBool


class InviteCreate(_Body):
    """T-54 (N8): 초대 링크 — 가입 수 몫과 기간 (일)."""

    count: Annotated[StrictInt, Field(ge=1, le=1000)]
    days: Annotated[StrictInt, Field(ge=1, le=90)]
    note: Annotated[StrictStr, Field(max_length=100)] | None = None


# ---------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(UTC)


def _ua(request: Request) -> str | None:
    return request.headers.get("user-agent")


def _accepted(verdict: str | None = None) -> JSONResponse:
    """T-56 (N2): 받는 주소 상한 때문에 보내지 않았으면 (verdict == "ceiling") 정직하게 알린다 — 없는 주소도 같은 수에서
    같은 답 (service.admit_auth_mail 의 phantom 세기) 이라 계정이 있는지 알려 주지 않는다."""
    if verdict == "ceiling":
        return JSONResponse({"status": "accepted", "message": MAIL_LIMITED_MESSAGE, "mail_limited": True},
                            status_code=202)
    return JSONResponse(ACCEPTED, status_code=202)


def _signup_full() -> ApiError:
    return ApiError(403, "signup_full", "가입 정원이 찼습니다. 나중에 다시 하세요")


def _verify(s: AuthService, res: Reservation, check) -> bool:
    """예약한 뒤 검증한다. 검증 중 서버가 바쁘거나 (HashBusy) 사람 확인이 필요하면 (TurnstileNeeded) 예약을 돌려주고
    그대로 올린다 (검증하지 않은 요청은 실패로 세지 않음)."""
    try:
        return bool(check())
    except (passwords.HashBusy, passwords.TurnstileNeeded):
        s.release(res, success=False)
        raise


PROFILE_EDITS_DAY = 20  # T-56 (N1): 사용자마다 하루 표시 이름 바꾸기
CONFIRM_EMAIL_TRIES = 5  # T-54 (N9): 링크 하나에 주소 입력 시도 수 (1시간)


def confirm_email(s: AuthService, token_mac: str, user, given: str | None) -> None:
    """T-54 (N9): 로그인하지 않은 방문자는 링크 주인의 주소 전체를 입력해야 한다 (상수 시간 비교; 링크마다 시도 5번)."""
    if given is None:
        raise ApiError(422, "email_required", "이 링크의 이메일 주소 전체를 입력하세요")
    key = f"confirm_email:{token_mac[:40]}"
    if s.st.rate_state(key, 3600).current >= CONFIRM_EMAIL_TRIES:
        raise ApiError(429, "too_many_attempts", "주소 입력을 너무 많이 틀렸습니다. 새 링크를 받으세요",
                       {"retry_after": 3600})
    norm = normalize_email(given) or ""
    if not hmac.compare_digest(norm.encode("utf-8"), user.email.encode("utf-8")):
        # T-55: 틀린 입력만 센다 (맞는 주소로 다른 이유 — 비밀번호 규칙 등 — 로 다시 보내는 것은 세지 않음)
        tries = s.st.rate_add(key, 3600)
        raise ApiError(400, "email_mismatch", "입력한 주소가 이 링크의 주소와 다릅니다",
                       {"tries_left": max(0, CONFIRM_EMAIL_TRIES - tries.current)})


def _hash_now(normalized: str) -> str:
    """T-54 (N6): 해시 자리를 기다리지 않는다 — 없으면 바로 429 busy."""
    try:
        return passwords.hash_password(normalized, may_wait=False)
    except passwords.TurnstileNeeded:
        raise passwords.HashBusy() from None


def mask_email(email: str) -> str:
    """T-53: 확인 화면에 보여 줄 가린 주소 — 로컬 부분 앞 2글자(2글자 이하면 1글자) + ``***`` + ``@도메인``."""
    local, _, domain = email.partition("@")
    keep = 2 if len(local) > 2 else 1
    return f"{local[:keep]}***@{domain}"


def _signed_in_as_other() -> ApiError:
    return ApiError(409, "signed_in_as_other",
                    "다른 계정으로 로그인되어 있습니다. 이 링크는 다른 계정의 것입니다 — 로그아웃한 뒤 링크를 다시 여세요")


def build_router(settings: Settings, st, service_of) -> tuple[APIRouter, APIRouter]:
    """(auth 라우터, admin 라우터). service_of() 는 계정 모드의 AuthService (아니면 None)."""
    auth = APIRouter(prefix="/api/v1/auth", tags=["auth"])
    admin = APIRouter(prefix="/api/v1/admin", tags=["admin"])

    def svc() -> AuthService:
        s = service_of()
        if s is None:
            raise ApiError(403, "accounts_off", "계정 모드가 아닙니다 (ACCESS=accounts 에서만)")
        return s

    def me_principal():
        p = principal()
        if p is None:
            raise ApiError(401, "login_required", "로그인이 필요합니다")
        return p

    def session_response(s: AuthService, body: dict, user, request: Request, *, via: str, status: int = 200,
                         revoke_current: bool = True) -> JSONResponse:
        """새 세션 (회전: 요청에 딸려 온 세션은 폐기) + 쿠키. via = 세션을 만든 방법 (T-52)."""
        old = principal()
        if revoke_current and old is not None:
            s.st.revoke_session(old.session.id)
        token, _session = s.new_session(user.id, _ua(request), via)
        resp = JSONResponse(body, status_code=status)
        resp.headers.append("set-cookie", s.cookie_header(token))
        # T-54 (N4): 알려진 기기 쿠키 (이 주소로 로그인한 브라우저 — 코드·재설정 메일의 받는 주소 한도를 쓰지 않음)
        resp.headers.append("set-cookie", s.device_cookie_header(s.device_cookie(s.st.email_hmac(user.email))))
        return resp

    def me_body(s: AuthService, user, *, first_password: bool = False) -> dict:
        q = s.quotas_of(user)
        return {"id": str(user.id), "email": user.email, "display_name": user.display_name, "role": user.role,
                "status": user.status, "has_password": user.has_password, "access_mode": "accounts",
                "first_password_allowed": first_password, "new_account": s.is_new_account(user),
                "terms_version": user.terms_version, "quotas": q.as_dict(), "usage": s.st.user_usage(user.id),
                # T-56 (N4): 하루 쓰기 예산 (저장 한도 × 3; 사용량 usage.written_bytes_today)
                "daily_write_bytes": WRITE_BUDGET_FACTOR * q.stored_bytes,
                "created_at": user.created_at.isoformat(),
                "last_login_at": None if user.last_login_at is None else user.last_login_at.isoformat()}

    def need_turnstile(s: AuthService, token, ip) -> None:
        if not s.turnstile_ok(token, ip):
            raise ApiError(400, "turnstile_failed", "사람 확인(Turnstile)에 실패했습니다. 다시 하세요")

    def email_mac(s: AuthService, norm: str | None, raw: str) -> str:
        """정규화한 주소의 HMAC. 형식이 틀린 주소도 (계정이 없는 주소처럼) 같은 길로 가도록 HMAC 을 만든다."""
        return s.st.email_hmac(norm) if norm else s.mac("bad-email", raw[:320])

    def proof_ok(s: AuthService, user, body: ProofRequest, ip, request: Request | None = None) -> bool:
        """본인 확인. T-54 (N6): 해시 줄에서 기다리지 않음 (자리가 없으면 바로 429 busy — Turnstile 없는 경로가 줄을
        채우지 못하게), 계정마다 동시에 하나. 코드는 요청한 브라우저의 쿠키가 맞아야 (N4)."""
        method = "pw" if body.password is not None and user.password_hash is not None else "code"
        chal = None if request is None else s.code_challenge_mac(request.cookies.get(CODE_COOKIE))
        with s.login_slots.hold((f"proof:{user.id}",), 0.0):
            if method == "code" and (chal is None or not s.st.has_code_challenge(user.id, chal, CODE_MAX_ATTEMPTS)):
                s.st.audit_user("auth.reauth_failure", {}, user.id)
                return False  # 그 브라우저로 받은 코드가 없음 — 실패 예약·코드 시도 횟수를 건드리지 않음
            res = s.reserve_attempt(s.st.email_hmac(user.email), ip, turnstile=False, method=method)

            def check() -> bool:
                if body.password is not None and user.password_hash is not None:
                    return passwords.verify(user.password_hash, body.password, may_wait=False)
                if body.code is not None:
                    code = body.code.strip()
                    return code.isdigit() and len(code) == 6 and s.st.check_login_code(
                        user.id, lambda tid: s.code_mac(tid, user.id, code), CODE_MAX_ATTEMPTS, challenge_hmac=chal)
                return False

            try:
                ok = _verify(s, res, check)
            except passwords.TurnstileNeeded:  # 해시 자리가 없음: 기다리지 않고 바로 429 (이 경로에는 Turnstile 이 없음)
                raise passwords.HashBusy() from None
            if ok:
                s.release(res, success=True)
            else:
                s.st.audit_user("auth.reauth_failure", {}, user.id)
            return ok

    # ---- 공개 ---------------------------------------------------------------
    @auth.get("/config")
    def auth_config() -> dict:
        """화면이 가입·로그인 양식을 그리는 데 쓰는 공개 설정 (비밀 없음)."""
        s = svc()
        return {"signup_open": s.signup_open(), "terms_version": s.legal.version,
                # T-54: 가입 메일 예산이 남았는지 (다 쓰면 화면이 정직하게 알림), 가입 방식 (open | invite)
                "signup_mail_available": s.signup_mail_available(), "signup_mode": s.cfg.signup_mode,
                # T-55 (F3b): 인증 메일(코드·재설정) 몫이 남았는지 — 알려진 기기 몫·익명 몫 (주소마다의 정보 없음)
                "auth_mail_available": s.auth_mail_available(),
                "turnstile_site_key": s.cfg.turnstile_site_key, "public_origin": s.cfg.public_origin,
                "password_min_length": passwords.MIN_LEN, "password_max_length": passwords.MAX_LEN}

    @auth.post("/signup", status_code=202)
    def signup(body: SignupRequest, request: Request):
        s = svc()
        ip = principal_ip(request)
        if not s.signup_open():
            raise ApiError(403, "signup_closed", "지금은 가입을 받지 않습니다")
        need_turnstile(s, body.turnstile, ip)
        invite_mac = None if body.invite is None else s.mac("invite", body.invite)
        if s.cfg.signup_mode == "invite" and invite_mac is None:  # T-54 (N8)
            raise ApiError(403, "invite_required", "초대 링크로만 가입할 수 있습니다")
        if invite_mac is not None and not s.st.peek_invite(invite_mac):
            raise ApiError(403, "invalid_invite", "초대 링크가 맞지 않거나 만료되었거나 몫을 다 썼습니다")
        norm = normalize_email(body.email)
        if norm is None:
            raise ApiError(422, "invalid_email", "이메일 주소 형식이 올바르지 않습니다")
        if s.st.count_users() >= s.cfg.max_users:  # T-52: 확인한 계정만; 저장된 열림 설정은 바꾸지 않음
            s.alert_once("alert.user_cap", {"limit": s.cfg.max_users})
            raise _signup_full()
        s.maybe_purge()
        mac = s.st.email_hmac(norm)
        user = s.st.find_user(norm)
        if user is not None:  # 이미 있는 주소: 대기 계정이면 확인 메일 (10분에 한 번), 아니면 세기만
            send_verify_mail(s, user, norm, mac, ip)
            return _accepted()
        # T-53: 새 대기 계정 — 클라이언트(/64·/48)마다 하루 한도, 확인 메일을 넣을 수 있을 때만 만든다.
        # T-54 (N8): 초대로 한 가입은 클라이언트 한도 대신 초대의 몫 (교실처럼 한 주소 뒤의 여러 사람)
        invite_id = None
        if invite_mac is not None:
            invite_id = s.st.use_invite(invite_mac)
            if invite_id is None:
                raise ApiError(403, "invalid_invite", "초대 링크가 맞지 않거나 만료되었거나 몫을 다 썼습니다")
            if not s.admit_mail("signup", mac, ip, invite=True):
                s.st.release_invite(invite_id)
                return _accepted()
        else:
            if not s.admit_pending(ip):
                s.admit_mail("signup", mac, ip, real=False)
                return _accepted()
            if not s.admit_mail("signup", mac, ip):
                return _accepted()
        try:
            user, _created = s.st.create_user(norm, max_users=s.cfg.max_users, max_pending=s.cfg.max_pending)
        except store_pkg.QuotaExceeded as exc:
            if invite_id is not None:
                s.st.release_invite(invite_id)
            if exc.code == "site_user_cap":
                raise _signup_full() from None
            s.alert_once(ALERT_PENDING, {"limit": s.cfg.max_pending})  # 지울 수 있는 대기 계정이 없음
            return _accepted()
        if user.status == "pending_verification":
            if s.st.count_pending() >= s.cfg.max_pending:
                s.alert_once(ALERT_PENDING, {"limit": s.cfg.max_pending})
            token = _new_token()
            s.st.create_token(user.id, "verify_email", s.mac("verify_email", token), VERIFY_TTL_S, retire=False)
            s.outbox.put(verify_message(norm, s.link("verify", token)), "signup")
        return _accepted()

    def send_verify_mail(s: AuthService, user, norm: str | None, mac: str, ip) -> None:
        """대기 계정이면 확인 메일 (10분에 한 번; 앞선 토큰은 그대로 둠). 아니면 같은 세기만."""
        message = None
        token = None
        if user is not None and user.status == "pending_verification":
            _live, age = s.st.token_recent(user.id, "verify_email")
            if age is None or age >= VERIFY_RESEND_GAP_S:
                token = _new_token()
                message = verify_message(norm, s.link("verify", token))
        if s.queue_mail("signup", mac, ip, message) and token is not None:
            s.st.create_token(user.id, "verify_email", s.mac("verify_email", token), VERIFY_TTL_S, retire=False)

    @auth.post("/resend-verification", status_code=202)
    def resend_verification(body: EmailRequest, request: Request):
        s = svc()
        ip = principal_ip(request)
        need_turnstile(s, body.turnstile, ip)
        norm = normalize_email(body.email)
        mac = email_mac(s, norm, body.email)
        user = s.st.find_user(norm) if norm else None
        send_verify_mail(s, user, norm, mac, ip)
        return _accepted()

    def peek(s: AuthService, purpose: str, token: str):
        """토큰을 쓰지 않고 주인 계정을 본다. 없으면 400 invalid_token."""
        uid = s.st.peek_token(purpose, s.mac(purpose, token))
        if uid is None:
            raise ApiError(400, "invalid_token", "링크가 맞지 않거나 이미 썼거나 만료되었습니다")
        return s.st.get_user(uid)

    def peek_body(s: AuthService, user) -> dict:
        p = principal()
        return {"email_masked": mask_email(user.email), "terms_version": s.legal.version,
                "signed_in_as_other": p is not None and p.user.id != user.id}

    @auth.post("/verify/peek")
    def verify_peek(body: TokenRequest):
        """T-53: 확인 링크의 주인 (가린 주소) 만 본다 — 토큰을 쓰지 않음. 화면은 이것을 보여 주고 [확인] 을 눌러야 verify."""
        s = svc()
        return peek_body(s, peek(s, "verify_email", body.token))

    @auth.post("/password/reset/peek")
    def reset_peek(body: TokenRequest):
        """T-53: 재설정 링크의 주인 (가린 주소) 만 본다 — 토큰을 쓰지 않음."""
        s = svc()
        return peek_body(s, peek(s, "reset_password", body.token))

    @auth.post("/verify")
    def verify(body: VerifyRequest, request: Request):
        s = svc()
        token_mac = s.mac("verify_email", body.token)
        uid = s.st.peek_token("verify_email", token_mac)
        if uid is None:
            raise ApiError(400, "invalid_token", "링크가 맞지 않거나 이미 썼거나 만료되었습니다")
        current = principal()
        if current is not None and current.user.id != uid:  # T-53: 로그인 CSRF — 토큰을 쓰지 않음
            raise _signed_in_as_other()
        if body.accept_terms is not True:
            raise ApiError(422, "terms_not_accepted", "약관과 개인정보 처리방침에 동의해야 가입할 수 있습니다")
        if body.terms_version != s.legal.version:
            raise ApiError(409, "terms_outdated", "약관이 바뀌었습니다. 새 약관을 읽고 다시 동의하세요",
                           {"terms_version": s.legal.version})
        owner = s.st.get_user(uid)
        if current is None:  # T-54 (N9): 로그인하지 않은 방문자는 주소 전체를 입력
            confirm_email(s, token_mac, owner, body.email)
        try:  # T-55 (F3a): 비밀번호 규칙 → 해시 (자리가 없으면 토큰을 쓰기 전에 429 busy)
            normalized = passwords.check(body.password, owner.email)
        except passwords.PasswordRejected as exc:
            raise ApiError(422, exc.code, exc.message) from None
        with s.login_slots.hold((f"proof:{uid}",), 0.0):
            new_hash = _hash_now(normalized)
        name = (body.display_name or "").strip() or None
        try:
            found = s.st.verify_email_token(token_mac, is_admin_email=s.is_admin_email, max_users=s.cfg.max_users,
                                            terms_version=s.legal.version, display_name=name, expect_user=uid)
        except store_pkg.QuotaExceeded:
            raise _signup_full() from None
        if found is None:
            raise ApiError(400, "invalid_token", "링크가 맞지 않거나 이미 썼거나 만료되었습니다")
        user, _activated = found
        if user.status != "active":
            raise ApiError(403, "account_disabled", "사용이 중지된 계정입니다")
        if user.password_hash is None:  # T-55 (F3a): 확인과 함께 첫 비밀번호 (이미 있으면 그대로 — 링크는 바꾸지 못함)
            s.st.set_password_hash(user.id, new_hash)
        s.st.touch_login(user.id)
        s.st.audit_user("auth.login", {"method": "verify_email"}, user.id)
        user = s.st.get_user(user.id)
        return session_response(s, me_body(s, user), user, request, via="verify_email")

    @auth.post("/login")
    def login(body: LoginRequest, request: Request):
        s = svc()
        ip = principal_ip(request)
        s.maybe_purge()
        norm = normalize_email(body.email)
        mac = email_mac(s, norm, body.email)
        # T-55 (F3d): 그 주소의 알려진 기기가 아니면 계정마다 하루 PASSWORD_UNKNOWN_DEVICE_DAY (50) 번까지 틀릴 수 있다 —
        # 넘으면 비밀번호 방법만 그런 기기에서 닫힘 (알려진 기기·코드 로그인·재설정은 열림). 있는·없는 주소가 같다.
        known = s.device_ok(request.cookies.get(DEVICE_COOKIE), mac)
        if not known and s.password_closed_for_unknown(mac):
            retry = s.password_locked_retry(mac)  # T-56 (N2): 움직이는 24시간 창의 실제 값
            raise ApiError(429, "password_locked",
                           "이 계정은 처음 보는 기기에서 비밀번호가 너무 많이 틀려 비밀번호 로그인을 잠시 닫았습니다. "
                           "이메일 코드로 로그인하거나 비밀번호를 재설정하세요 (전에 로그인한 기기에서는 그대로 됩니다)",
                           {"alternatives": ["code_login", "password_reset"], "retry_after": retry},
                           headers={"Retry-After": str(retry)})
        with s.login_slot(mac, ip):  # T-53: 같은 계정·같은 클라이언트는 동시에 하나 (예약도 이 안에서)
            res = s.reserve_attempt(mac, ip, body.turnstile, method="pw")  # T-52: 검증 전에 원자적으로 예약
            user = s.st.find_user(norm) if norm else None
            may_wait = s.may_wait_for_hash(body.turnstile, ip, res)  # T-53: 해시 줄은 Turnstile 을 통과한 요청만

            def check() -> bool:
                if user is not None and user.password_hash is not None:
                    return passwords.verify(user.password_hash, body.password, may_wait=may_wait)
                passwords.verify_dummy(may_wait=may_wait)
                return False

            ok = _verify(s, res, check)
            if not ok or user.status != "active":
                # 사용 중지·확인 전 계정도 틀린 비밀번호와 같은 401 (T-52: 비밀번호가 맞았는지 알리지 않음; 실패로 셈)
                s.st.audit_user("auth.login_failure", {"email_hmac": mac, "method": "password"},
                                None if user is None else user.id)
                if not ok and not known:  # T-55 (F3d)
                    n = s.st.rate_add_moving(s.password_unknown_key(mac)).current
                    if n == s.cfg.password_unknown_day and user is not None and user.status == "active":
                        s.notify_password_lock(user)
                        s.st.audit_user("auth.password_locked_unknown", {"email_hmac": mac}, user.id)
                raise ApiError(401, "invalid_credentials", "이메일 또는 비밀번호가 맞지 않습니다")
            s.release(res, success=True)
        if passwords.needs_rehash(user.password_hash):
            s.st.set_password_hash(user.id, passwords.hash_password(passwords.normalize(body.password)))
        s.st.touch_login(user.id)
        s.st.audit_user("auth.login", {"method": "password"}, user.id)
        return session_response(s, me_body(s, s.st.get_user(user.id)), user, request, via="password")

    @auth.post("/code/request", status_code=202)
    def code_request(body: EmailRequest, request: Request):
        s = svc()
        ip = principal_ip(request)
        need_turnstile(s, body.turnstile, ip)
        norm = normalize_email(body.email)
        mac = email_mac(s, norm, body.email)
        # T-52: (주소, 요청한 클라이언트 /64) 마다 센다 — 남이 요청해 주인의 몫을 다 쓰게 할 수 없다. 넘으면 보내지
        # 않고 같은 202 (앞서 보낸 코드는 그대로 쓸 수 있음; 막거나 없애지 않음).
        pair = f"{mac[:40]}:{s.ip_key(ip)}"
        window = s.st.rate_add(f"code_req:{pair}", CODE_REQ_WINDOW_S)
        day = s.st.rate_add_moving(f"code_day:{pair}")
        within = window.current <= CODE_REQ_PER_WINDOW and day.current <= CODE_REQ_PER_DAY
        user = s.st.find_user(norm) if norm else None
        # T-53: 활성 계정에만 (확인 전 → 확인 메일 다시 보내기를 쓰게; 중지 계정 → 보내지 않음). 같은 202.
        active = user is not None and user.status == "active"
        admin = active and user.role == "admin"
        # T-54 (N4): 언제나 쿠키를 준다 (있는·없는 계정이 같은 응답). 이 브라우저가 이미 쿠키를 가졌으면 그 값을 그대로 —
        # 보내지 않은 요청(한도)이 앞서 받은 코드와 브라우저의 묶음을 끊지 않게
        chal_value = request.cookies.get(CODE_COOKIE)
        if not chal_value or len(chal_value) > 64 or not all(ch.isalnum() or ch in "-_" for ch in chal_value):
            chal_value, chal_mac = s.code_challenge()
        else:
            chal_mac = s.code_challenge_mac(chal_value)
        device = request.cookies.get(DEVICE_COOKIE)
        # T-56 (N2): 없는·확인 전·중지 계정도 받는 주소 수는 똑같이 센다 (phantom) — 상한 안내가 계정 유무를 알리지 않게
        verdict = s.admit_auth_mail(mac, ip, real=within and active, phantom=within and not active, admin=admin,
                                    device=device)
        if verdict == "ok":
            code = s.new_code()
            # T-56 (N2): 그 주소로 오늘 4번째 이후 메일이면 어느 브라우저에서나 쓰는 재설정 링크도 넣는다
            link = s.new_recovery_link(user) if s.recovery_link_due(mac) else None
            tid = uuid.uuid4()  # T-53: 앞선 코드를 없애지 않음 (가장 최근 3개를 받음)
            s.st.create_token(user.id, "login_code", s.code_mac(tid, user.id, code), CODE_TTL_S, token_id=tid,
                              retire=False, challenge_hmac=chal_mac)
            s.outbox.put(code_message(norm, code, link), "auth")
        resp = _accepted(verdict)
        resp.headers.append("set-cookie", s.code_cookie_header(chal_value))
        return resp

    @auth.post("/code/login")
    def code_login(body: CodeLoginRequest, request: Request):
        s = svc()
        ip = principal_ip(request)
        norm = normalize_email(body.email)
        mac = email_mac(s, norm, body.email)
        user = s.st.find_user(norm) if norm else None
        uid = user.id if user is not None else uuid.uuid4()
        # T-54 (N4): 코드는 그것을 요청한 브라우저(쿠키)에서만. 쿠키가 맞는 코드가 없으면 실패 예약·코드 시도 횟수를
        # 건드리지 않고 거절한다 (남이 주인의 코드를 태우거나 계정을 물러서게 하지 못함)
        chal = s.code_challenge_mac(request.cookies.get(CODE_COOKIE))
        if chal is None or not s.st.has_code_challenge(uid, chal, CODE_MAX_ATTEMPTS):
            raise ApiError(401, "invalid_code", "코드가 맞지 않거나 만료되었습니다 (코드를 요청한 브라우저에서 입력하세요; "
                           "새 코드를 받으세요)")
        res = s.reserve_attempt(mac, ip, body.turnstile, method="code")  # T-53: 비밀번호 실패와 따로 셈
        code = body.code.strip()
        ok = code.isdigit() and len(code) == 6 and s.st.check_login_code(
            uid, lambda tid: s.code_mac(tid, uid, code), CODE_MAX_ATTEMPTS, challenge_hmac=chal)
        if not ok or user is None or user.status == "pending_verification":  # T-53: 코드로 활성이 되지 않음
            s.st.audit_user("auth.login_failure", {"email_hmac": mac, "method": "code"},
                            None if user is None else user.id)
            raise ApiError(401, "invalid_code", "코드가 맞지 않거나 만료되었습니다 (새 코드를 받으세요)")
        s.release(res, success=True)
        if user.status == "disabled":  # 코드가 맞았다 = 메일함 주인 → 상태를 알려도 됨 (T-52)
            raise ApiError(403, "account_disabled", "사용이 중지된 계정입니다")
        if user.password_hash is None:  # T-55 (F3a): 코드만 쓰는 계정 없음 — 먼저 재설정 링크로 비밀번호를 만든다
            raise ApiError(403, "password_setup_required",
                           "이 계정은 아직 비밀번호가 없습니다. '비밀번호 재설정' 으로 받은 링크에서 비밀번호를 만든 뒤 "
                           "로그인하세요 (그 뒤로 이메일 코드 로그인도 쓸 수 있습니다)")
        s.st.touch_login(user.id)
        s.st.audit_user("auth.login", {"method": "code"}, user.id)
        return session_response(s, me_body(s, s.st.get_user(user.id)), user, request, via="code")

    @auth.post("/password/reset-request", status_code=202)
    def reset_request(body: EmailRequest, request: Request):
        s = svc()
        ip = principal_ip(request)
        need_turnstile(s, body.turnstile, ip)
        norm = normalize_email(body.email)
        mac = email_mac(s, norm, body.email)
        pair = f"{mac[:40]}:{s.ip_key(ip)}"
        day = s.st.rate_add_moving(f"reset_day:{pair}")
        user = s.st.find_user(norm) if norm else None
        active = user is not None and user.status == "active"  # T-53: 활성 계정에만
        within = day.current <= CODE_REQ_PER_DAY
        verdict = s.admit_auth_mail(mac, ip, real=within and active, phantom=within and not active,
                                    admin=active and user.role == "admin", device=request.cookies.get(DEVICE_COOKIE))
        if verdict == "ok":
            s.recovery_link_due(mac)  # 받는 주소마다 보낸 수 (코드 메일의 재설정 링크 판단과 같은 수)
            token = _new_token()
            # T-56 (N2): 앞선 재설정 링크를 없애지 않는다 (남이 부른 새 메일이 주인이 열고 있는 링크를 끊지 못하게)
            s.st.create_token(user.id, "reset_password", s.mac("reset_password", token), RESET_TTL_S, retire=False)
            s.outbox.put(reset_message(norm, s.link("reset", token)), "auth")
        return _accepted(verdict)

    @auth.post("/password/reset")
    def reset(body: ResetRequest, request: Request):
        s = svc()
        token_mac = s.mac("reset_password", body.token)
        uid = s.st.peek_token("reset_password", token_mac)
        if uid is None:
            raise ApiError(400, "invalid_token", "링크가 맞지 않거나 이미 썼거나 만료되었습니다")
        current = principal()
        if current is not None and current.user.id != uid:  # T-53: 로그인 CSRF — 토큰을 쓰지 않음
            raise _signed_in_as_other()
        user = s.st.get_user(uid)
        if user.status == "pending_verification":  # T-53: 재설정으로 활성이 되지 않음 (확인 링크 + 약관 동의로만)
            raise ApiError(400, "invalid_token", "링크가 맞지 않거나 이미 썼거나 만료되었습니다")
        if current is None:  # T-54 (N9): 로그인하지 않은 방문자는 주소 전체를 입력
            confirm_email(s, token_mac, user, body.email)
        try:
            normalized = passwords.check(body.new_password, user.email)
        except passwords.PasswordRejected as exc:
            raise ApiError(422, exc.code, exc.message) from None
        with s.login_slots.hold((f"proof:{uid}",), 0.0):  # T-54 (N6): 계정마다 동시에 하나, 해시 줄에서 기다리지 않음
            new_hash = _hash_now(normalized)  # 바쁘면 토큰을 쓰기 전에 429
        if s.st.consume_token("reset_password", token_mac) != uid:
            raise ApiError(400, "invalid_token", "링크가 맞지 않거나 이미 썼거나 만료되었습니다")
        if user.status == "disabled":
            raise ApiError(403, "account_disabled", "사용이 중지된 계정입니다")
        s.st.set_password_hash(uid, new_hash)  # T-56 (N7): 해시가 바뀌면 앞서 준 알려진 기기 쿠키가 모두 무효
        s.st.revoke_user_sessions(uid)
        s.st.retire_tokens(uid, "reset_password")  # T-56 (N2): 남은 재설정 링크도 끝
        s.clear_account_failures(s.st.email_hmac(user.email))
        s.clear_password_lock(s.st.email_hmac(user.email))  # T-56 (N2): 이 기기는 아래 응답에서 알려진 기기가 됨
        s.st.touch_login(uid)
        s.st.audit_user("auth.password_reset", {}, uid)
        return session_response(s, me_body(s, s.st.get_user(uid)), user, request, via="reset", revoke_current=False)

    # ---- 로그인한 사용자 ------------------------------------------------------
    @auth.get("/me")
    def get_me():
        s = svc()
        p = me_principal()
        return me_body(s, s.st.get_user(p.user.id), first_password=s.first_password_allowed(p))

    @auth.patch("/me")
    def patch_me(body: ProfilePatch):
        s = svc()
        p = me_principal()
        name = (body.display_name or "").strip() or None
        current = s.st.get_user(p.user.id)
        if name == current.display_name:  # T-56 (N1 a): 바뀌는 것이 없으면 쓰지도 기록하지도 않음
            return me_body(s, current, first_password=s.first_password_allowed(p))
        # T-56 (N1 b): 표시 이름 바꾸기는 사용자마다 움직이는 24시간에 PROFILE_EDITS_DAY (20) 번 — 넘으면 429
        if s.st.rate_add_moving(f"profile_edit:{p.user.id}").current > PROFILE_EDITS_DAY:
            retry = max(1, s.st.rate_moving_retry(f"profile_edit:{p.user.id}", PROFILE_EDITS_DAY + 1))
            raise ApiError(429, "too_many_requests", "표시 이름은 하루에 20번까지 바꿀 수 있습니다. 나중에 다시 하세요",
                           {"retry_after": retry}, headers={"Retry-After": str(retry)})
        user = s.st.set_display_name(p.user.id, name)
        s.st.audit_user("account.profile", {"display_name": True}, p.user.id)
        return me_body(s, user, first_password=s.first_password_allowed(p))

    @auth.post("/password/change")
    def change_password(body: ChangePasswordRequest, request: Request):
        s = svc()
        p = me_principal()
        user = s.st.get_user(p.user.id)
        first = (user.password_hash is None and body.current_password is None and body.code is None
                 and s.first_password_allowed(p))  # T-52: 확인 링크로 로그인한 뒤 15분 안의 첫 비밀번호
        if not first:
            if user.password_hash is not None:
                proof = ProofRequest(password=body.current_password) if body.current_password is not None else None
            else:
                # 코드 전용 계정: 세션만으로 비밀번호를 만들 수 없게 (훔친 세션이 오래가는 로그인 수단을 만들지 못하게)
                proof = ProofRequest(code=body.code) if body.code is not None else None
            if proof is None:
                raise ApiError(403, "proof_required", "지금 비밀번호(또는 방금 받은 이메일 코드)가 필요합니다",
                               {"has_password": user.password_hash is not None,
                                "first_password_window_s": FIRST_PASSWORD_WINDOW_S})
            if not proof_ok(s, user, proof, principal_ip(request), request):
                raise ApiError(403, "invalid_credentials", "지금 비밀번호(또는 이메일 코드)가 맞지 않습니다")
        try:
            normalized = passwords.check(body.new_password, user.email)
        except passwords.PasswordRejected as exc:
            raise ApiError(422, exc.code, exc.message) from None
        with s.login_slots.hold((f"proof:{user.id}",), 0.0):  # T-54 (N6)
            new_hash = _hash_now(normalized)
        s.st.set_password_hash(user.id, new_hash)
        s.st.revoke_user_sessions(user.id, except_session=p.session.id)
        s.st.audit_user("auth.password_change", {"first": first}, user.id)
        return session_response(s, me_body(s, s.st.get_user(user.id)), user, request, via="password_change")  # 회전

    @auth.post("/reauth")
    def reauth(body: ProofRequest, request: Request):
        """관리자 기능 전에 본인 확인 (비밀번호 또는 이메일 코드) — 세션을 새로 만들고(회전) 재인증 시각을 지금으로."""
        s = svc()
        p = me_principal()
        user = s.st.get_user(p.user.id)
        if not proof_ok(s, user, body, principal_ip(request), request):
            raise ApiError(403, "invalid_credentials", "비밀번호 또는 코드가 맞지 않습니다")
        s.st.audit_user("auth.reauth", {}, user.id)
        return session_response(s, me_body(s, user), user, request, via="reauth")

    @auth.post("/logout")
    def logout():
        s = svc()
        p = me_principal()
        s.st.revoke_session(p.session.id)
        s.st.audit_user("auth.logout", {}, p.user.id)
        resp = JSONResponse({"status": "logged_out"})
        resp.headers.append("set-cookie", s.clear_cookie_header())
        return resp

    @auth.post("/logout-all")
    def logout_all():
        s = svc()
        p = me_principal()
        n = s.st.revoke_user_sessions(p.user.id)
        s.st.audit_user("auth.logout_all", {"sessions": n}, p.user.id)
        resp = JSONResponse({"status": "logged_out", "sessions": n})
        resp.headers.append("set-cookie", s.clear_cookie_header())
        return resp

    @auth.delete("/me")
    def delete_me(body: ProofRequest, request: Request):
        """계정 지우기: 모든 프로젝트를 지우고 키를 없앤 뒤 (crypto-shredding) 세션을 끊고 계정 행을 지운다."""
        s = svc()
        p = me_principal()
        user = s.st.get_user(p.user.id)
        if not proof_ok(s, user, body, principal_ip(request), request):
            raise ApiError(403, "invalid_credentials", "비밀번호 또는 코드가 맞지 않습니다")
        projects = s.st.list_projects(owner_id=user.id)
        shredded = 0
        for proj in projects:
            counts = s.st.delete_project(proj.id)
            shredded += counts.get("key", 0)
            if counts.get("key_delete_failed"):
                log.warning("계정 삭제: 프로젝트 %s 의 키를 지우지 못함 (purge_orphan_keys 가 다시 시도)", proj.id)
        s.st.revoke_user_sessions(user.id)
        s.st.delete_user(user.id)
        resp = JSONResponse({"status": "deleted", "projects": len(projects), "keys_shredded": shredded})
        resp.headers.append("set-cookie", s.clear_cookie_header())
        return resp

    # ---- 관리자 --------------------------------------------------------------
    def require_admin():
        s = svc()
        p = me_principal()
        if p.user.role != "admin":
            raise ApiError(403, "forbidden", "관리자만 쓸 수 있습니다")
        age = (_now() - p.session.auth_at).total_seconds()
        if age > s.cfg.reauth_s:
            raise ApiError(403, "reauth_required", "관리자 기능은 최근 15분 안에 본인 확인이 필요합니다 (POST /auth/reauth)")
        return s, p

    admin.dependencies.append(Depends(require_admin))

    def user_row(s: AuthService, u, usage: bool = True) -> dict:
        out = {"id": str(u.id), "email": u.email, "display_name": u.display_name, "status": u.status,
               "role": u.role, "has_password": u.has_password, "quota_overrides": u.quota_overrides,
               "created_at": u.created_at.isoformat(),
               "verified_at": None if u.verified_at is None else u.verified_at.isoformat(),
               "last_login_at": None if u.last_login_at is None else u.last_login_at.isoformat()}
        if usage:
            out["usage"] = s.st.user_usage(u.id)
        return out

    @admin.post("/invites", status_code=201)
    def admin_create_invite(body: InviteCreate):
        """T-54 (N8): 초대 링크 (링크는 이 응답에서만 보임)."""
        s, p = require_admin()
        iid, link = s.create_invite(body.count, body.days, p.user.id, body.note)
        return {"id": str(iid), "link": link, "count": body.count, "days": body.days}

    @admin.get("/invites")
    def admin_list_invites():
        s = svc()
        return {"invites": s.st.list_invites(), "signup_mode": s.cfg.signup_mode}

    @admin.post("/invites/{invite_id}/revoke")
    def admin_revoke_invite(invite_id: str):
        s = svc()
        try:
            iid = uuid.UUID(invite_id)
        except ValueError:
            raise ApiError(404, "not_found", "초대가 없습니다") from None
        changed = s.st.revoke_invite(iid)
        s.st.audit_user("invite.revoke", {"invite_id": str(iid)})
        return {"revoked": changed}

    @admin.get("/users")
    def admin_users():
        s = svc()
        return {"users": [user_row(s, u) for u in s.st.list_users()]}

    def _target(s: AuthService, user_id: str):
        try:
            uid = uuid.UUID(user_id)
        except ValueError:
            raise ApiError(404, "not_found", "요청한 대상을 찾을 수 없음") from None
        return s.st.get_user(uid)

    @admin.post("/users/{user_id}/disable")
    def admin_disable(user_id: str):
        s = svc()
        p = principal()
        target = _target(s, user_id)
        if target.id == p.user.id:
            raise ApiError(409, "cannot_disable_self", "자기 계정은 중지할 수 없습니다")
        changed = s.st.set_user_status(target.id, "disabled", expected="active", by=p.user.id)
        return {"changed": changed, "user": user_row(s, s.st.get_user(target.id), usage=False)}

    @admin.post("/users/{user_id}/enable")
    def admin_enable(user_id: str):
        s = svc()
        p = principal()
        target = _target(s, user_id)
        changed = s.st.set_user_status(target.id, "active", expected="disabled", by=p.user.id)
        return {"changed": changed, "user": user_row(s, s.st.get_user(target.id), usage=False)}

    @admin.put("/users/{user_id}/quotas")
    def admin_quotas(user_id: str, body: QuotaPatch):
        s = svc()
        p = principal()
        target = _target(s, user_id)
        s.st.set_quota_overrides(target.id, dict(body.overrides), by=p.user.id)
        user = s.st.get_user(target.id)
        return {"user": user_row(s, user), "quotas": s.quotas_of(user).as_dict()}

    @admin.get("/usage")
    def admin_usage():
        s = svc()
        top = s.st.top_users_by_storage(10)  # T-56 (N5): 저장 바이트 상위 10 사용자 (+ 주소; 관리자만)
        emails = {str(u.id): u.email for u in s.st.list_users()}
        for row in top:
            row["email"] = emails.get(row["user_id"])
        return {"site": s.st.site_usage(), "storage": s.st.storage_state(), "top_users": top,
                "limits": {"max_users": s.cfg.max_users,
                                                      "site_storage_bytes": s.cfg.site_storage_bytes,
                                                      "max_pending": s.cfg.max_pending,
                                                      "max_queue": s.cfg.max_queue,
                                                      "mail_signup_day": s.cfg.mail_signup_day,
                                                      "mail_auth_day": s.cfg.mail_auth_day},
                "default_quotas": s.cfg.quotas.as_dict(), "new_account_quotas": dict(s.cfg.new_quotas)}

    @admin.get("/settings")
    def admin_settings():
        s = svc()
        return {"signup_open": s.signup_open()}

    @admin.put("/settings")
    def admin_put_settings(body: SiteSettingsPatch):
        s = svc()
        p = principal()
        s.st.set_site_setting(SIGNUP_OPEN_SETTING, body.signup_open, user_id=p.user.id)
        return {"signup_open": s.signup_open()}

    @admin.get("/audit")
    def admin_audit(limit: int = 100):
        s = svc()
        limit = max(1, min(int(limit), 1000))
        return {"entries": [{"id": str(e.id), "at": e.at.isoformat(), "action": e.action, "detail": e.detail,
                             "user_id": None if e.user_id is None else str(e.user_id)}
                            for e in s.st.list_security_audit(limit)]}

    return auth, admin


def _new_token() -> str:
    import secrets

    return secrets.token_urlsafe(32)


def principal_ip(request: Request) -> str | None:
    from server.accounts.context import client_ip

    return client_ip()


__all__ = ["COOKIE_NAME", "PUBLIC_AUTH_PATHS", "build_router"]
