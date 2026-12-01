"""보안 미들웨어 (순수 ASGI; 요청 본문을 흘려 읽는 도중에 크기 한도를 건다).

요청마다 순서대로
1. Host 머리글 허용 목록 (``127.0.0.1:<포트>``, ``localhost:<포트>``) — 아니면 400 (DNS 재바인딩 방어)
2. ``/api/`` 요청의 로컬 토큰 (``Authorization: Bearer <토큰>``, ``hmac.compare_digest``) — 아니면 401.
   ``/api/v1/health`` 와 ``/api/v1/session`` (일회용 실행 코드를 토큰으로 바꿈; T-43) 만 토큰 없이 받는다. 교차 출처 사전 요청(OPTIONS)은 CORS 미들웨어가 답하도록
   토큰 검사 없이 넘긴다 (실제 요청은 다시 토큰이 필요하다).
3. 상태를 바꾸는 요청(POST, PUT, PATCH, DELETE)은 ``Content-Type`` 이 ``application/json`` 또는
   ``multipart/form-data`` 여야 함 — 아니면 415 (단순 양식 CSRF 차단)
4. 본문 크기: 업로드 경로는 ``max_upload_bytes`` + multipart 여유, 그 밖은 ``max_json_bytes``.
   Content-Length 가 한도를 넘으면 본문을 읽지 않고 413. 길이를 알리지 않은 본문은 받으면서 세고
   한도를 넘는 순간 더 읽지 않고 413.
모든 응답에 ``X-Content-Type-Options: nosniff``, ``Cache-Control: no-store``, 제한적인
``Content-Security-Policy``, ``Referrer-Policy: no-referrer`` 를 붙인다. 토큰은 로그에 쓰지 않는다.

계정 모드 (T-50; ``ACCESS=accounts``) 에서는 2 대신
- 클라이언트 주소 = TRUSTED_IP_HEADER (설정했고 Host 가 공개 호스트일 때만) 또는 소켓 상대 주소. 주소마다 분당 요청 수
  (기본 600) 와 인증 정보를 받는 끝점(가입·로그인·코드·재설정·확인·재인증·비밀번호 변경·계정 삭제) 분당 요청 수 (기본 30)
  를 넘으면 429 + Retry-After (인증 없는 모든 경로 포함).
- ``Authorization`` 머리글이 있으면 401 ``bearer_not_accepted`` (Bearer 토큰을 받지 않음). ``/api/v1/session`` (실행 코드·
  로컬 세션) 은 403 ``launch_disabled``.
- 상태를 바꾸는 요청: ``X-Requested-With: a03`` 필수, ``Origin`` 이 있으면 PUBLIC_ORIGIN (로컬 Host 면 ``http://<Host>``)
  과 같아야 함, ``Sec-Fetch-Site: cross-site`` 는 거부 — 아니면 403 ``csrf_failed``.
- ``/api/`` 의 공개 경로 (``/health``, ``/legal``, 가입·로그인 등 server.accounts.routes.PUBLIC_AUTH_PATHS) 말고는 세션
  쿠키 ``__Host-a03_session`` 이 가리키는 쓸 수 있는 세션이 있어야 함 — 아니면 401 ``login_required``. 찾은 세션은
  server.accounts.context 로 처리기에 넘긴다.
- 공개 호스트의 응답에 HSTS (``max-age=31536000``; includeSubDomains 없음 — 운영자의 다른 하위 도메인에 영향을 주지
  않게). 본문을 받는 동안 조각 하나를 ``BODY_CHUNK_TIMEOUT_S`` 초 넘게 기다리면 408 (느린 본문 공격).
"""

from __future__ import annotations

import asyncio
import hmac
import json

import anyio

from server.accounts import context as account_context
from server.errors import BodyTimeout, BodyTooLarge, error_body
from server.settings import MULTIPART_OVERHEAD_BYTES, Settings

ACCOUNT_PUBLIC_PATHS = frozenset({"/api/v1/health", "/api/v1/legal"})
AUTH_PREFIX = "/api/v1/auth/"
# 인증 정보(비밀번호·코드·토큰)를 받는 경로: 공개 인증 경로 + 아래 + DELETE /auth/me — 주소마다 분당 auth_per_minute
CREDENTIAL_PATHS = frozenset({"/api/v1/auth/reauth", "/api/v1/auth/password/change"})
HSTS = (b"strict-transport-security", b"max-age=31536000")
BODY_CHUNK_TIMEOUT_S = 30.0


def _session_cookie(scope, name: str) -> str | None:
    raw = _header(scope, b"cookie")
    if not raw:
        return None
    for part in raw.split(";"):
        k, sep, v = part.strip().partition("=")
        if sep and k == name:
            return v.strip() or None
    return None

STATE_CHANGING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
ALLOWED_CONTENT_TYPES = frozenset({"application/json", "multipart/form-data"})
PUBLIC_PATHS = frozenset({"/api/v1/health", "/api/v1/session"})  # session: 일회용 실행 코드 → 토큰 (T-43)
SECURITY_HEADERS = (
    (b"x-content-type-options", b"nosniff"),
    (b"cache-control", b"no-store"),
    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"),
    (b"referrer-policy", b"no-referrer"),
)


def is_upload_path(path: str) -> bool:
    return path.startswith("/api/v1/projects/") and path.endswith("/uploads")


def _header(scope, name: bytes) -> str | None:
    for k, v in scope.get("headers") or []:
        if k.lower() == name:
            return v.decode("latin-1")
    return None


class SecurityMiddleware:
    def __init__(self, app, settings: Settings, auth_service=None) -> None:
        self.app = app
        self.settings = settings
        self._token = settings.token.encode("ascii")
        self.auth = auth_service  # T-50: 계정 모드의 server.accounts.service.AuthService

    def limit_for(self, path: str) -> int:
        if is_upload_path(path):
            return self.settings.max_upload_bytes + MULTIPART_OVERHEAD_BYTES
        return self.settings.max_json_bytes

    async def _reject(self, send, status: int, code: str, message: str, detail=None, extra=()) -> None:
        body = json.dumps(error_body(code, message, detail), ensure_ascii=False).encode("utf-8")
        headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
        await send({"type": "http.response.start", "status": status,
                    "headers": headers + list(extra) + list(SECURITY_HEADERS)})
        await send({"type": "http.response.body", "body": body})

    async def _accounts_gate(self, scope, send, host: str, path: str, method: str, extra) -> tuple[bool, object, str]:
        """계정 모드 검사. (통과했는지, 찾은 Principal 또는 None, 클라이언트 주소)."""
        from server.accounts.routes import PUBLIC_AUTH_PATHS
        from server.accounts.service import COOKIE_NAME, CSRF_HEADER, CSRF_VALUE

        auth = self.auth
        cfg = self.settings.accounts
        ip = auth.client_ip(scope, host)
        ok, wait = auth.ip_limiter.hit("all", ip, cfg.requests_per_minute)
        credential_path = path in PUBLIC_AUTH_PATHS or path in CREDENTIAL_PATHS or (
            path == AUTH_PREFIX + "me" and method == "DELETE")
        if ok and credential_path:
            ok, wait = auth.ip_limiter.hit("auth", ip, cfg.auth_per_minute)
        if not ok:
            await self._reject(send, 429, "too_many_requests", "요청이 너무 많습니다. 잠시 뒤 다시 하세요",
                               {"retry_after": wait}, [*extra, (b"retry-after", str(wait).encode())])
            return False, None, ip
        if _header(scope, b"authorization") is not None:
            await self._reject(send, 401, "bearer_not_accepted", "이 서버는 Bearer 토큰을 받지 않습니다 (로그인 세션 사용)",
                               extra=extra)
            return False, None, ip
        if path == "/api/v1/session":
            await self._reject(send, 403, "launch_disabled", "계정 모드에서는 실행 코드·로컬 세션을 쓰지 않습니다 (로그인)",
                               extra=extra)
            return False, None, ip
        if method in STATE_CHANGING:
            origin = _header(scope, b"origin")
            site = (_header(scope, b"sec-fetch-site") or "").strip().lower()
            expected = cfg.public_origin if host in cfg.public_hosts else f"http://{host}"
            if (_header(scope, b"x-requested-with") or "").strip() != CSRF_VALUE or site == "cross-site" \
                    or (origin is not None and origin.strip().lower() != expected):
                await self._reject(send, 403, "csrf_failed",
                                   f"요청 출처를 확인할 수 없음 ({CSRF_HEADER}: {CSRF_VALUE} 머리글과 같은 출처 필요)",
                                   extra=extra)
                return False, None, ip
        public = not path.startswith("/api/") or path in ACCOUNT_PUBLIC_PATHS or path in PUBLIC_AUTH_PATHS
        token = _session_cookie(scope, COOKIE_NAME)
        found = None
        if token is not None:
            try:
                found = await anyio.to_thread.run_sync(auth.lookup, token, ip)
            except Exception as exc:  # noqa: BLE001 — 저장소 오류: 형식만 (값 없음)
                import logging

                logging.getLogger("server").warning("세션 확인 실패: %s", type(exc).__name__)
                await self._reject(send, 503, "storage_unavailable", "저장소에 연결할 수 없음", extra=extra)
                return False, None, ip
        if found is None and not public:
            await self._reject(send, 401, "login_required", "로그인이 필요합니다", extra=extra)
            return False, None, ip
        return True, found, ip

    def _token_ok(self, scope) -> bool:
        auth = _header(scope, b"authorization") or ""
        scheme, _, value = auth.partition(" ")
        if scheme.lower() != "bearer" or not value:
            return False
        try:
            given = value.strip().encode("ascii")
        except UnicodeEncodeError:
            return False
        return hmac.compare_digest(given, self._token)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_secure(message):
            if message["type"] == "http.response.start":
                names = {k.lower() for k, _ in message.get("headers", [])}
                extra = [(k, v) for k, v in SECURITY_HEADERS if k not in names]
                message = {**message, "headers": list(message.get("headers", [])) + extra}
            await send(message)

        host = (_header(scope, b"host") or "").strip().lower()
        if host not in self.settings.allowed_hosts:
            await self._reject(send, 400, "invalid_host", "허용하지 않는 Host 머리글")
            return
        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()
        accounts = self.settings.accounts_mode and self.auth is not None
        extra: tuple = ()
        found = None
        ip = None
        if accounts:
            if host in self.settings.accounts.public_hosts:
                extra = (HSTS,)
            passed, found, ip = await self._accounts_gate(scope, send, host, path, method, extra)
            if not passed:
                return
        else:
            preflight = method == "OPTIONS" and _header(scope, b"access-control-request-method") is not None
            if path.startswith("/api/") and path not in PUBLIC_PATHS and not preflight and not self._token_ok(scope):
                await self._reject(send, 401, "unauthorized", "로컬 토큰이 없거나 맞지 않음")
                return
        if method in STATE_CHANGING:
            ctype = (_header(scope, b"content-type") or "").split(";", 1)[0].strip().lower()
            if ctype not in ALLOWED_CONTENT_TYPES:
                await self._reject(send, 415, "unsupported_media_type",
                                   "Content-Type 은 application/json 또는 multipart/form-data 여야 함", extra=extra)
                return
        limit = self.limit_for(path)
        length = _header(scope, b"content-length")
        if length is not None:
            try:
                declared = int(length)
            except ValueError:
                await self._reject(send, 400, "bad_request", "Content-Length 가 올바르지 않음", extra=extra)
                return
            if declared > limit:
                await self._reject(send, 413, "payload_too_large", "요청 본문이 크기 한도를 넘음", extra=extra)
                return

        received = 0
        started = False

        async def limited_receive():
            nonlocal received
            if accounts:
                try:
                    message = await asyncio.wait_for(receive(), BODY_CHUNK_TIMEOUT_S)
                except TimeoutError:
                    raise BodyTimeout() from None
            else:
                message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise BodyTooLarge()
            return message

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                if extra:
                    message = {**message, "headers": list(message.get("headers", [])) + list(extra)}
            await send_secure(message)

        p_token = account_context.set_principal(found) if accounts else None
        ip_token = account_context.set_client_ip(ip) if accounts else None
        try:
            await self.app(scope, limited_receive, tracking_send)
        except BodyTooLarge:
            if not started:
                await self._reject(send, 413, "payload_too_large", "요청 본문이 크기 한도를 넘음", extra=extra)
        except BodyTimeout:
            if not started:
                await self._reject(send, 408, "request_timeout", "요청 본문을 너무 오래 기다림", extra=extra)
        finally:
            if p_token is not None:
                account_context.reset_principal(p_token)
            if ip_token is not None:
                account_context.reset_client_ip(ip_token)
