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

T-52 (두 번째 보안 검토)
- launch·local 모드: 프록시·터널 머리글 (``PROXY_HEADERS``: cf-connecting-ip, cf-ray, x-forwarded-for, x-forwarded-host,
  forwarded, x-real-ip) 이 하나라도 있으면 모든 요청을 403 ``proxied_request`` — Host 를 바꿔 주는 터널을 붙여도 로컬
  세션·실행 코드를 얻을 수 없다.
- 계정 모드: 주소마다 세는 단위는 /64 (IPv6). ``/api/v1/auth/*`` 의 처리 중 요청 수 한도 (AUTH_INFLIGHT, 기본 32; 넘으면
  429 ``busy``). 공개 인증 끝점(POST)은 요청 시작부터 ``auth_floor_s`` (기본 0.25초) 가 지난 뒤에 답한다 — 이벤트 루프에서
  비동기로 기다리므로 작업 스레드를 붙잡지 않는다 (있는·없는 계정의 처리 시간 차이를 가림).
- 무거운 동기 끝점 (``HEAVY_ROUTES``: 스냅숏 프로필·범주·행·변경·영향·내보내기, 표 그리기, 요인분석 제안, 보고서 …):
  사용자마다 동시에 ``heavy_per_user`` (2) 개 — 넘으면 바로 429 ``busy``. 전체 동시 ``heavy_global`` (3) 개 — 자리가 날
  때까지 ``heavy_wait_s`` (3초) 기다리고 못 얻으면 429 ``busy``. 가벼운 요청(인증, health, 목록 등)은 이 자리를 쓰지
  않으므로 스레드 풀(40)이 무거운 요청으로 차지 않는다. 응답 시간 한도 ``heavy_timeout_s`` (20초): 넘으면 503
  ``heavy_timeout`` 으로 먼저 답한다. 이미 돌고 있는 계산(스레드)은 강제로 끝낼 수 없으므로 끝날 때까지 그 사용자·전체
  자리를 계속 차지한다 (그래서 한 사용자가 시간 초과를 되풀이해 일을 쌓을 수 없다). docs/accounts.md 의 남은 위험 참고.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import re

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
# T-52: launch·local 모드에서 거부하는 프록시·터널 머리글
PROXY_HEADERS = frozenset({b"cf-connecting-ip", b"cf-ray", b"x-forwarded-for", b"x-forwarded-host", b"forwarded",
                           b"x-real-ip"})
# T-52: 무거운 동기 끝점 (계정 모드에서 사용자별·전체 동시 수와 응답 시간 한도)
HEAVY_ROUTES = re.compile(
    r"^/api/v1/projects/[^/]+/(?:"
    r"snapshots/[^/]+(?:/(?:categories|changes|changes/impact|code-suggestion|confirm-sample|export\.xlsx|profile|rows))?"
    r"|efa/suggest|exports/[^/]+|hypotheses/evaluate|mapping/suggest|model/(?:match|hypotheses)|plan|plan/run"
    r"|plan/analyses/[^/]+/tables|runs/[^/]+/(?:tables|spss-layout|spss-layout\.xlsx)|docs/mapping/export\.xlsx"
    r")$")


def is_heavy_path(path: str) -> bool:
    return HEAVY_ROUTES.match(path) is not None


class HeavyGate:
    """무거운 요청 자리 (이벤트 루프 하나에서만 씀 → 잠금 없음). 사용자 몫이 차면 바로 거절, 전체 몫은 잠깐 기다림."""

    def __init__(self, per_user: int, total: int, wait_s: float) -> None:
        self.per_user = per_user
        self.total = total
        self.wait_s = wait_s
        self.users: dict[str, int] = {}
        self.running = 0
        self.peak = 0

    async def acquire(self, user: str) -> bool:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.wait_s
        while True:
            mine = self.users.get(user, 0)
            if mine >= self.per_user:
                return False
            if self.running < self.total:
                self.users[user] = mine + 1
                self.running += 1
                self.peak = max(self.peak, self.running)
                return True
            if loop.time() >= deadline:
                return False
            await asyncio.sleep(0.02)

    def release(self, user: str) -> None:
        n = self.users.get(user, 0) - 1
        if n <= 0:
            self.users.pop(user, None)
        else:
            self.users[user] = n
        self.running = max(0, self.running - 1)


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
        cfg = settings.accounts
        self.heavy = None if cfg is None else HeavyGate(cfg.heavy_per_user, cfg.heavy_global, cfg.heavy_wait_s)
        self.auth_inflight = 0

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
        bucket = auth.client_bucket(ip)  # T-52: IPv6 은 /64 로 묶어 셈
        ok, wait = auth.ip_limiter.hit("all", bucket, cfg.requests_per_minute)
        credential_path = path in PUBLIC_AUTH_PATHS or path in CREDENTIAL_PATHS or (
            path == AUTH_PREFIX + "me" and method == "DELETE")
        if ok and credential_path:
            ok, wait = auth.ip_limiter.hit("auth", bucket, cfg.auth_per_minute)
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
            if any(k.lower() in PROXY_HEADERS for k, _ in scope.get("headers") or []):  # T-52
                await self._reject(send, 403, "proxied_request",
                                   "이 서버(launch·local 모드)는 프록시·터널을 거친 요청을 받지 않습니다 — 인터넷에 내놓으려면 "
                                   "ACCESS=accounts (docs/accounts.md)")
                return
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

        from server.accounts.routes import PUBLIC_AUTH_PATHS

        auth_path = accounts and path.startswith(AUTH_PREFIX)
        floor = self.settings.accounts.auth_floor_s if accounts and method == "POST" and path in PUBLIC_AUTH_PATHS \
            else 0.0
        heavy_user = str(found.user.id) if accounts and found is not None and self.heavy is not None \
            and is_heavy_path(path) else None
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        timed_out = False

        async def floored_send(message):
            if timed_out:
                return  # 시간 초과로 이미 답함: 늦게 나온 응답은 버린다
            if floor and message["type"] == "http.response.start":
                remaining = floor - (loop.time() - t0)
                if remaining > 0:
                    await asyncio.sleep(remaining)  # 비동기 대기 (작업 스레드를 붙잡지 않음)
            await tracking_send(message)

        async def run_app():
            try:
                await self.app(scope, limited_receive, floored_send)
            except BodyTooLarge:
                if not started and not timed_out:
                    await self._reject(send, 413, "payload_too_large", "요청 본문이 크기 한도를 넘음", extra=extra)
            except BodyTimeout:
                if not started and not timed_out:
                    await self._reject(send, 408, "request_timeout", "요청 본문을 너무 오래 기다림", extra=extra)

        if auth_path and self.auth_inflight >= self.settings.accounts.auth_inflight:
            await self._busy(send, extra, "로그인·가입")
            return
        if heavy_user is not None and not await self.heavy.acquire(heavy_user):
            await self._busy(send, extra, "계산")
            return
        if auth_path:
            self.auth_inflight += 1
        p_token = account_context.set_principal(found) if accounts else None
        ip_token = account_context.set_client_ip(ip) if accounts else None
        try:
            if heavy_user is None:
                await run_app()
            else:
                task = asyncio.ensure_future(run_app())
                task.add_done_callback(lambda t, u=heavy_user: (self.heavy.release(u),
                                                                 None if t.cancelled() else t.exception()))
                done, _ = await asyncio.wait({task}, timeout=self.settings.accounts.heavy_timeout_s)
                if task in done:
                    task.result()
                elif started:  # 이미 답하기 시작함: 끝까지 보낸다
                    await task
                else:
                    timed_out = True
                    await self._reject(send, 503, "heavy_timeout",
                                       "계산이 시간 한도를 넘었습니다. 자료나 요청을 줄여 다시 하세요",
                                       {"timeout_s": self.settings.accounts.heavy_timeout_s},
                                       [*extra, (b"retry-after", b"30")])
        finally:
            if auth_path:
                self.auth_inflight -= 1
            if p_token is not None:
                account_context.reset_principal(p_token)
            if ip_token is not None:
                account_context.reset_client_ip(ip_token)

    async def _busy(self, send, extra, what: str) -> None:
        await self._reject(send, 429, "busy", f"서버가 바쁩니다 ({what} 동시 처리 한도). 잠시 뒤 다시 하세요",
                           {"retry_after": 5}, [*extra, (b"retry-after", b"5")])
