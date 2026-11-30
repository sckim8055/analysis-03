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
"""

from __future__ import annotations

import hmac
import json

from server.errors import BodyTooLarge, error_body
from server.settings import MULTIPART_OVERHEAD_BYTES, Settings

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
    def __init__(self, app, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self._token = settings.token.encode("ascii")

    def limit_for(self, path: str) -> int:
        if is_upload_path(path):
            return self.settings.max_upload_bytes + MULTIPART_OVERHEAD_BYTES
        return self.settings.max_json_bytes

    async def _reject(self, send, status: int, code: str, message: str) -> None:
        body = json.dumps(error_body(code, message), ensure_ascii=False).encode("utf-8")
        headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
        await send({"type": "http.response.start", "status": status, "headers": headers + list(SECURITY_HEADERS)})
        await send({"type": "http.response.body", "body": body})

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
        preflight = method == "OPTIONS" and _header(scope, b"access-control-request-method") is not None
        if path.startswith("/api/") and path not in PUBLIC_PATHS and not preflight and not self._token_ok(scope):
            await self._reject(send, 401, "unauthorized", "로컬 토큰이 없거나 맞지 않음")
            return
        if method in STATE_CHANGING:
            ctype = (_header(scope, b"content-type") or "").split(";", 1)[0].strip().lower()
            if ctype not in ALLOWED_CONTENT_TYPES:
                await self._reject(send, 415, "unsupported_media_type",
                                   "Content-Type 은 application/json 또는 multipart/form-data 여야 함")
                return
        limit = self.limit_for(path)
        length = _header(scope, b"content-length")
        if length is not None:
            try:
                declared = int(length)
            except ValueError:
                await self._reject(send, 400, "bad_request", "Content-Length 가 올바르지 않음")
                return
            if declared > limit:
                await self._reject(send, 413, "payload_too_large", "요청 본문이 크기 한도를 넘음")
                return

        received = 0
        started = False

        async def limited_receive():
            nonlocal received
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
            await send_secure(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except BodyTooLarge:
            if not started:
                await self._reject(send, 413, "payload_too_large", "요청 본문이 크기 한도를 넘음")
