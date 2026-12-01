"""계정 모드 API (T-50): ``/api/v1/auth/...`` (가입·확인·로그인·코드·비밀번호·내 계정) 와 ``/api/v1/admin/...``.

모든 끝점은 JSON 만 받고 같은 오류 형식(server.errors)을 쓴다. 응답에는 ``Cache-Control: no-store`` (SecurityMiddleware).
계정을 알아낼 수 없게: 가입, 재설정 요청, 코드 요청, 확인 메일 다시 보내기는 주소가 있든 없든·확인했든 안 했든 같은
상태(202)와 같은 본문으로 답하고, 처리 시간도 비슷하게 한다 (비밀번호 해시는 계정 확인 전에, 메일은 대기열로).
로그인 실패는 계정과 클라이언트 주소마다 센다 (server.accounts.service). 계정 모드가 아니면 이 끝점들은 403
``accounts_off`` 다 (launch·local 모드의 동작은 바뀌지 않음).
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr

import store as store_pkg

from server.accounts import passwords
from server.accounts.context import principal
from server.accounts.mailer import code_message, reset_message, verify_message
from server.accounts.service import COOKIE_NAME, CODE_MAX_ATTEMPTS, CODE_REQ_PER_DAY, CODE_REQ_PER_WINDOW, \
    CODE_REQ_WINDOW_S, CODE_TTL_S, DAY_S, RESET_TTL_S, SIGNUP_OPEN_SETTING, VERIFY_TTL_S, ALERT_USERS, AuthService
from server.errors import ApiError
from server.settings import QUOTA_NAMES, Settings, normalize_email

log = logging.getLogger("server.accounts")

ACCEPTED = {"status": "accepted",
            "message": "요청을 받았습니다. 메일이 곧 오지 않으면 주소를 확인하고 잠시 뒤 다시 하세요."}
PUBLIC_AUTH_PATHS = frozenset({
    "/api/v1/auth/config", "/api/v1/auth/signup", "/api/v1/auth/verify", "/api/v1/auth/resend-verification",
    "/api/v1/auth/login", "/api/v1/auth/code/request", "/api/v1/auth/code/login",
    "/api/v1/auth/password/reset-request", "/api/v1/auth/password/reset",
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
    email: Email
    password: Password | None = None
    display_name: Annotated[StrictStr, Field(max_length=100)] | None = None
    accept_terms: StrictBool
    terms_version: Annotated[StrictStr, Field(min_length=16, max_length=16)]
    turnstile: Turnstile | None = None


class TokenRequest(_Body):
    token: Annotated[StrictStr, Field(min_length=10, max_length=100)]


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


class ChangePasswordRequest(_Body):
    """비밀번호가 있으면 current_password, 없으면 (코드 전용 계정) 방금 받은 이메일 코드 ``code`` 가 필요하다."""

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


# ---------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(UTC)


def _ua(request: Request) -> str | None:
    return request.headers.get("user-agent")


def _accepted() -> JSONResponse:
    return JSONResponse(ACCEPTED, status_code=202)


def _too_many(retry_after: int, turnstile: bool) -> ApiError:
    return ApiError(429, "too_many_attempts", "시도가 너무 많습니다. 잠시 뒤 다시 하세요",
                    {"retry_after": retry_after, "turnstile_required": turnstile},
                    headers={"Retry-After": str(max(1, retry_after))})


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

    def session_response(s: AuthService, body: dict, user, request: Request, *, status: int = 200,
                         revoke_current: bool = True) -> JSONResponse:
        """새 세션 (회전: 요청에 딸려 온 세션은 폐기) + 쿠키."""
        old = principal()
        if revoke_current and old is not None:
            s.st.revoke_session(old.session.id)
        token, _session = s.new_session(user.id, _ua(request))
        resp = JSONResponse(body, status_code=status)
        resp.headers.append("set-cookie", s.cookie_header(token))
        return resp

    def me_body(s: AuthService, user) -> dict:
        q = s.quotas_of(user)
        return {"id": str(user.id), "email": user.email, "display_name": user.display_name, "role": user.role,
                "status": user.status, "has_password": user.has_password, "access_mode": "accounts",
                "terms_version": user.terms_version, "quotas": q.as_dict(), "usage": s.st.user_usage(user.id),
                "created_at": user.created_at.isoformat(),
                "last_login_at": None if user.last_login_at is None else user.last_login_at.isoformat()}

    def need_turnstile(s: AuthService, token, ip) -> None:
        if not s.turnstile_ok(token, ip):
            raise ApiError(400, "turnstile_failed", "사람 확인(Turnstile)에 실패했습니다. 다시 하세요")

    def email_mac(s: AuthService, norm: str | None, raw: str) -> str:
        """정규화한 주소의 HMAC. 형식이 틀린 주소도 (계정이 없는 주소처럼) 같은 길로 가도록 HMAC 을 만든다."""
        return s.st.email_hmac(norm) if norm else s.mac("bad-email", raw[:320])

    def proof_ok(s: AuthService, user, body: ProofRequest, ip) -> bool:
        throttle = s.throttle(s.st.email_hmac(user.email), ip)
        if throttle.retry_after:
            raise _too_many(throttle.retry_after, throttle.turnstile_required and s.turnstile is not None)
        ok = False
        if body.password is not None and user.password_hash is not None:
            ok = passwords.verify(user.password_hash, body.password)
        elif body.code is not None:
            code = body.code.strip()
            ok = code.isdigit() and len(code) == 6 and s.st.check_login_code(
                user.id, lambda tid: s.code_mac(tid, user.id, code), CODE_MAX_ATTEMPTS)
        if not ok:
            s.record_failure(s.st.email_hmac(user.email), ip)
            s.st.audit_user("auth.reauth_failure", {}, user.id)
        return ok

    # ---- 공개 ---------------------------------------------------------------
    @auth.get("/config")
    def auth_config() -> dict:
        """화면이 가입·로그인 양식을 그리는 데 쓰는 공개 설정 (비밀 없음)."""
        s = svc()
        return {"signup_open": s.signup_open(), "terms_version": s.legal.version,
                "turnstile_site_key": s.cfg.turnstile_site_key, "public_origin": s.cfg.public_origin,
                "password_min_length": passwords.MIN_LEN, "password_max_length": passwords.MAX_LEN}

    @auth.post("/signup", status_code=202)
    def signup(body: SignupRequest, request: Request):
        s = svc()
        ip = principal_ip(request)
        if not s.signup_open():
            raise ApiError(403, "signup_closed", "지금은 가입을 받지 않습니다")
        if body.accept_terms is not True:
            raise ApiError(422, "terms_not_accepted", "약관과 개인정보 처리방침에 동의해야 가입할 수 있습니다")
        if body.terms_version != s.legal.version:
            raise ApiError(409, "terms_outdated", "약관이 바뀌었습니다. 새 약관을 읽고 다시 동의하세요",
                           {"terms_version": s.legal.version})
        need_turnstile(s, body.turnstile, ip)
        norm = normalize_email(body.email)
        if norm is None:
            raise ApiError(422, "invalid_email", "이메일 주소 형식이 올바르지 않습니다")
        pw_hash = None
        if body.password is not None:
            try:
                pw_hash = passwords.hash_password(passwords.check(body.password, norm))
            except passwords.PasswordRejected as exc:
                raise ApiError(422, exc.code, exc.message) from None
        s.maybe_purge()
        try:
            # 비밀번호 해시는 계정이 아니라 확인 토큰에 둔다: 이 가입의 확인 링크를 누를 때에만 계정에 들어간다
            # (남이 먼저 같은 주소로 가입해 정한 비밀번호가 주소 주인의 확인으로 살아나지 않게).
            user, created = s.st.create_user(norm, password_hash=None, display_name=body.display_name or None,
                                             terms_version=s.legal.version, max_users=s.cfg.max_users)
        except store_pkg.QuotaExceeded:
            s.st.set_site_setting(SIGNUP_OPEN_SETTING, False)
            s.st.audit_user(ALERT_USERS, {"limit": s.cfg.max_users})
            log.warning("가입자 수 한도(%d)에 닿아 가입을 닫음", s.cfg.max_users)
            raise ApiError(403, "signup_closed", "지금은 가입을 받지 않습니다") from None
        mac = s.st.email_hmac(norm)
        if user.status == "pending_verification":  # 새 가입 또는 확인 전 다시 가입 → 확인 메일
            token = _new_token()
            s.st.create_token(user.id, "verify_email", s.mac("verify_email", token), VERIFY_TTL_S,
                              password_hash=pw_hash)
            s.send_mail(mac, verify_message(norm, s.link("verify", token)))
        else:
            s.count_address_mail(mac)
        return _accepted()

    @auth.post("/resend-verification", status_code=202)
    def resend_verification(body: EmailRequest, request: Request):
        s = svc()
        ip = principal_ip(request)
        need_turnstile(s, body.turnstile, ip)
        norm = normalize_email(body.email)
        mac = email_mac(s, norm, body.email)
        user = s.st.find_user(norm) if norm else None
        if user is not None and user.status == "pending_verification":
            token = _new_token()
            s.st.create_token(user.id, "verify_email", s.mac("verify_email", token), VERIFY_TTL_S)
            s.send_mail(mac, verify_message(norm, s.link("verify", token)))
        else:
            s.count_address_mail(mac)
        return _accepted()

    @auth.post("/verify")
    def verify(body: TokenRequest, request: Request):
        s = svc()
        uid = s.st.consume_verify_token(s.mac("verify_email", body.token))
        if uid is None:
            raise ApiError(400, "invalid_token", "링크가 맞지 않거나 이미 썼거나 만료되었습니다")
        user = s.st.get_user(uid)
        if user.status == "disabled":
            raise ApiError(403, "account_disabled", "사용이 중지된 계정입니다")
        user, moved = s.st.activate_user(uid, make_admin=s.is_admin_email(user.email))
        if moved:
            log.info("소유자 없는 기존 프로젝트 %d 개를 첫 관리자에게 넘김", moved)
        s.st.touch_login(uid)
        s.st.audit_user("auth.login", {"method": "verify_email"}, uid)
        return session_response(s, me_body(s, user), user, request)

    @auth.post("/login")
    def login(body: LoginRequest, request: Request):
        s = svc()
        ip = principal_ip(request)
        s.maybe_purge()
        norm = normalize_email(body.email)
        mac = email_mac(s, norm, body.email)
        throttle = s.throttle(mac, ip)
        if throttle.retry_after:
            raise _too_many(throttle.retry_after, throttle.turnstile_required and s.turnstile is not None)
        if throttle.turnstile_required and s.turnstile is not None:
            if body.turnstile is None:
                raise ApiError(400, "turnstile_required", "사람 확인(Turnstile)이 필요합니다", {"turnstile_required": True})
            need_turnstile(s, body.turnstile, ip)
        user = s.st.find_user(norm) if norm else None
        ok = False
        if user is not None and user.password_hash is not None:
            ok = passwords.verify(user.password_hash, body.password)
        else:
            passwords.verify_dummy()
        if not ok:
            s.record_failure(mac, ip)
            s.st.audit_user("auth.login_failure", {"email_hmac": mac, "method": "password"},
                            None if user is None else user.id)
            raise ApiError(401, "invalid_credentials", "이메일 또는 비밀번호가 맞지 않습니다")
        if user.status == "pending_verification":
            raise ApiError(403, "email_not_verified", "이메일 확인을 먼저 마치세요 (확인 메일 다시 받기 가능)")
        if user.status != "active":
            raise ApiError(403, "account_disabled", "사용이 중지된 계정입니다")
        s.clear_account_failures(mac)
        if passwords.needs_rehash(user.password_hash):
            s.st.set_password_hash(user.id, passwords.hash_password(passwords.normalize(body.password)))
        s.st.touch_login(user.id)
        s.st.audit_user("auth.login", {"method": "password"}, user.id)
        return session_response(s, me_body(s, s.st.get_user(user.id)), user, request)

    @auth.post("/code/request", status_code=202)
    def code_request(body: EmailRequest, request: Request):
        s = svc()
        ip = principal_ip(request)
        need_turnstile(s, body.turnstile, ip)
        norm = normalize_email(body.email)
        mac = email_mac(s, norm, body.email)
        window = s.st.rate_add(f"code_req:{mac[:40]}", CODE_REQ_WINDOW_S)
        day = s.st.rate_add(f"code_day:{mac[:40]}", DAY_S)
        if window.current > CODE_REQ_PER_WINDOW or day.current > CODE_REQ_PER_DAY:
            wait = CODE_REQ_WINDOW_S if day.current <= CODE_REQ_PER_DAY else DAY_S
            raise ApiError(429, "too_many_requests", "코드 요청이 너무 많습니다. 잠시 뒤 다시 하세요",
                           {"retry_after": wait}, headers={"Retry-After": str(wait)})
        user = s.st.find_user(norm) if norm else None
        if user is not None and user.status in ("active", "pending_verification"):
            code = s.new_code()
            tid = uuid.uuid4()
            s.st.create_token(user.id, "login_code", s.code_mac(tid, user.id, code), CODE_TTL_S, token_id=tid)
            s.send_mail(mac, code_message(norm, code))
        else:
            s.count_address_mail(mac)
        return _accepted()

    @auth.post("/code/login")
    def code_login(body: CodeLoginRequest, request: Request):
        s = svc()
        ip = principal_ip(request)
        norm = normalize_email(body.email)
        mac = email_mac(s, norm, body.email)
        throttle = s.throttle(mac, ip)
        if throttle.retry_after:
            raise _too_many(throttle.retry_after, throttle.turnstile_required and s.turnstile is not None)
        code = body.code.strip()
        user = s.st.find_user(norm) if norm else None
        uid = user.id if user is not None else uuid.uuid4()
        ok = code.isdigit() and len(code) == 6 and s.st.check_login_code(
            uid, lambda tid: s.code_mac(tid, uid, code), CODE_MAX_ATTEMPTS)
        if not ok or user is None:
            s.record_failure(mac, ip)
            s.st.audit_user("auth.login_failure", {"email_hmac": mac, "method": "code"},
                            None if user is None else user.id)
            raise ApiError(401, "invalid_code", "코드가 맞지 않거나 만료되었습니다 (새 코드를 받으세요)")
        if user.status == "disabled":
            raise ApiError(403, "account_disabled", "사용이 중지된 계정입니다")
        if user.status == "pending_verification":  # 코드를 받았다 = 이메일을 가졌다
            user, _moved = s.st.activate_user(user.id, make_admin=s.is_admin_email(user.email))
        s.clear_account_failures(mac)
        s.st.touch_login(user.id)
        s.st.audit_user("auth.login", {"method": "code"}, user.id)
        return session_response(s, me_body(s, s.st.get_user(user.id)), user, request)

    @auth.post("/password/reset-request", status_code=202)
    def reset_request(body: EmailRequest, request: Request):
        s = svc()
        ip = principal_ip(request)
        need_turnstile(s, body.turnstile, ip)
        norm = normalize_email(body.email)
        mac = email_mac(s, norm, body.email)
        user = s.st.find_user(norm) if norm else None
        if user is not None and user.status in ("active", "pending_verification"):
            token = _new_token()
            s.st.create_token(user.id, "reset_password", s.mac("reset_password", token), RESET_TTL_S)
            s.send_mail(mac, reset_message(norm, s.link("reset", token)))
        else:
            s.count_address_mail(mac)
        return _accepted()

    @auth.post("/password/reset")
    def reset(body: ResetRequest, request: Request):
        s = svc()
        token_mac = s.mac("reset_password", body.token)
        uid = s.st.peek_token("reset_password", token_mac)
        if uid is None:
            raise ApiError(400, "invalid_token", "링크가 맞지 않거나 이미 썼거나 만료되었습니다")
        user = s.st.get_user(uid)
        try:
            normalized = passwords.check(body.new_password, user.email)
        except passwords.PasswordRejected as exc:
            raise ApiError(422, exc.code, exc.message) from None
        if s.st.consume_token("reset_password", token_mac) != uid:
            raise ApiError(400, "invalid_token", "링크가 맞지 않거나 이미 썼거나 만료되었습니다")
        if user.status == "disabled":
            raise ApiError(403, "account_disabled", "사용이 중지된 계정입니다")
        s.st.set_password_hash(uid, passwords.hash_password(normalized))
        s.st.revoke_user_sessions(uid)
        if user.status == "pending_verification":
            user, _ = s.st.activate_user(uid, make_admin=s.is_admin_email(user.email))
        s.clear_account_failures(s.st.email_hmac(user.email))
        s.st.touch_login(uid)
        s.st.audit_user("auth.password_reset", {}, uid)
        return session_response(s, me_body(s, s.st.get_user(uid)), user, request, revoke_current=False)

    # ---- 로그인한 사용자 ------------------------------------------------------
    @auth.get("/me")
    def get_me():
        s = svc()
        p = me_principal()
        return me_body(s, s.st.get_user(p.user.id))

    @auth.patch("/me")
    def patch_me(body: ProfilePatch):
        s = svc()
        p = me_principal()
        user = s.st.set_display_name(p.user.id, (body.display_name or "").strip() or None)
        s.st.audit_user("account.profile", {"display_name": True}, p.user.id)
        return me_body(s, user)

    @auth.post("/password/change")
    def change_password(body: ChangePasswordRequest, request: Request):
        s = svc()
        p = me_principal()
        user = s.st.get_user(p.user.id)
        if user.password_hash is not None:
            proof = ProofRequest(password=body.current_password) if body.current_password is not None else None
        else:
            # 코드 전용 계정: 세션만으로 비밀번호를 만들 수 없게 (훔친 세션이 오래가는 로그인 수단을 만들지 못하게)
            proof = ProofRequest(code=body.code) if body.code is not None else None
        if proof is None or not proof_ok(s, user, proof, principal_ip(request)):
            raise ApiError(403, "invalid_credentials", "지금 비밀번호(또는 이메일 코드)가 맞지 않습니다")
        try:
            normalized = passwords.check(body.new_password, user.email)
        except passwords.PasswordRejected as exc:
            raise ApiError(422, exc.code, exc.message) from None
        s.st.set_password_hash(user.id, passwords.hash_password(normalized))
        s.st.revoke_user_sessions(user.id, except_session=p.session.id)
        s.st.audit_user("auth.password_change", {}, user.id)
        return session_response(s, me_body(s, s.st.get_user(user.id)), user, request)  # 회전

    @auth.post("/reauth")
    def reauth(body: ProofRequest, request: Request):
        """관리자 기능 전에 본인 확인 (비밀번호 또는 이메일 코드) — 세션을 새로 만들고(회전) 재인증 시각을 지금으로."""
        s = svc()
        p = me_principal()
        user = s.st.get_user(p.user.id)
        if not proof_ok(s, user, body, principal_ip(request)):
            raise ApiError(403, "invalid_credentials", "비밀번호 또는 코드가 맞지 않습니다")
        s.st.audit_user("auth.reauth", {}, user.id)
        return session_response(s, me_body(s, user), user, request)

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
        if not proof_ok(s, user, body, principal_ip(request)):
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
        return {"site": s.st.site_usage(), "limits": {"max_users": s.cfg.max_users,
                                                      "site_storage_bytes": s.cfg.site_storage_bytes,
                                                      "max_queue": s.cfg.max_queue,
                                                      "mail_site_day": s.cfg.mail_site_day},
                "default_quotas": s.cfg.quotas.as_dict()}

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
