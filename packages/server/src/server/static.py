"""정적 UI (Vite 빌드 결과) 내보내기: ``settings.web_dist`` 폴더가 있으면 ``/`` 에서 낸다.

- ``/api`` 로 시작하지 않는 GET·HEAD 경로만. 파일이 있으면 그 파일, 없으면 ``index.html`` (SPA 대체).
- 정적 파일은 자료를 담지 않으므로 토큰 없이 받는다. Host 머리글 검사와 보안 머리글은 SecurityMiddleware
  가 그대로 붙이고, CSP 만 Vite 빌드에 맞는 것으로 바꾼다 (``STATIC_CSP``).
- F10: 계정 모드에서 Turnstile 이 설정되어 있을 때만 (``TURNSTILE_SITE_KEY``·``TURNSTILE_SECRET``) CSP 의 script-src 와
  frame-src 에 Turnstile 출처 ``https://challenges.cloudflare.com`` 하나만 더한다 (``static_csp``). 설정하지 않으면 지금과
  같다 (외부 출처 없음). 빌드한 index.html 의 meta CSP 는 그 출처를 늘 허용하는 상한이고, 실제 허용은 이 머리글이 정한다
  (브라우저는 두 정책을 모두 만족해야 실행한다).
- 경로 조작 불가: 요청 경로를 조각으로 나눠 ``..``·``.``·빈 조각·역슬래시·NUL·드라이브 문자(``C:``)가 있으면
  404 (``..%2f`` 처럼 인코딩한 것도 ASGI 가 풀어 준 경로에서 같은 검사를 받는다). 조각을 이은 경로를
  폴더 안에서만 찾고, 경로 위의 심볼릭 링크는 따라가지 않는다 (링크인 파일·폴더는 없는 것으로 본다).
  마지막으로 실제 경로가 폴더 안인지 다시 확인한다.
"""

from __future__ import annotations

import mimetypes
import os
import stat
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI, Request
from fastapi.responses import Response

from server.errors import not_found

# T-52: base-uri 'none'; form-action 'self' 추가 (<base> 주입·양식 가로채기 차단)
STATIC_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
              "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
TURNSTILE_ORIGIN = "https://challenges.cloudflare.com"


def static_csp(turnstile: bool = False) -> str:
    """정적 UI 의 CSP. turnstile=True 이면 Turnstile 출처만 script-src·frame-src 에 더한다."""
    if not turnstile:
        return STATIC_CSP
    return (f"default-src 'self'; script-src 'self' {TURNSTILE_ORIGIN}; style-src 'self' 'unsafe-inline'; "
            f"img-src 'self' data:; connect-src 'self'; frame-src {TURNSTILE_ORIGIN}; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'self'")
INDEX = "index.html"


def _safe_parts(path: str) -> list[str] | None:
    """요청 경로 → 폴더 안의 상대 조각 (조작 시도이면 None)."""
    if "\\" in path or "\x00" in path:
        return None
    parts = path.split("/")
    if parts and parts[0] == "":
        parts = parts[1:]
    if parts and parts[-1] == "":
        parts = parts[:-1]  # 끝의 '/' (폴더 요청) → index.html 대체
    for p in parts:
        if p in ("", ".", "..") or ":" in p:
            return None
    return parts


def _regular_file(root: Path, parts: list[str]) -> Path | None:
    """심볼릭 링크를 따라가지 않고 root/parts 의 일반 파일을 찾는다 (없거나 링크이면 None)."""
    current = root
    for i, p in enumerate(parts):
        current = current / p
        try:
            st = os.lstat(current)
        except OSError:
            return None
        if stat.S_ISLNK(st.st_mode):
            return None
        last = i == len(parts) - 1
        if last and not stat.S_ISREG(st.st_mode):
            return None
        if not last and not stat.S_ISDIR(st.st_mode):
            return None
    if not parts:
        return None
    resolved = current.resolve()
    if not resolved.is_relative_to(root):
        return None
    return resolved


def _response(path: Path, method: str, csp: str = STATIC_CSP) -> Response:
    media = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    if media.startswith("text/") or media in ("application/javascript", "application/json"):
        media += "; charset=utf-8"
    body = path.read_bytes()
    headers = {"content-security-policy": csp}
    if method == "HEAD":
        return Response(content=b"", media_type=media, headers={**headers, "content-length": str(len(body))})
    return Response(content=body, media_type=media, headers=headers)


def install(app: FastAPI, web_dist: Path | None, *, turnstile: bool = False) -> bool:
    """폴더가 있으면 정적 경로를 더한다 (API 경로 뒤에; OpenAPI 스키마에는 넣지 않는다). 더했으면 True.
    turnstile: 계정 모드에서 Turnstile 이 설정되어 있음 (CSP 에 그 출처를 더함; F10)."""
    csp = static_csp(turnstile)
    if web_dist is None:
        return False
    try:
        st = os.lstat(web_dist)
    except OSError:
        return False
    if not stat.S_ISDIR(st.st_mode):
        return False
    root = Path(web_dist).resolve()

    async def serve(request: Request, path: str = "") -> Response:
        full = request.scope.get("path", "")
        if full == "/api" or full.startswith("/api/"):
            raise not_found("경로")
        # 서버마다 경로를 푸는 방식이 다를 수 있으므로 원래 바이트를 직접 푼 것도 같은 검사를 받는다
        raw = unquote((request.scope.get("raw_path") or full.encode("utf-8")).decode("latin-1"))
        parts = _safe_parts(full)
        if parts is None or _safe_parts(raw) is None:
            raise not_found("경로")
        found = _regular_file(root, parts)
        if found is None:
            found = _regular_file(root, [INDEX])
            if found is None:
                raise not_found("경로")
        return _response(found, request.method, csp)

    for route in ("/", "/{path:path}"):
        app.add_api_route(route, serve, methods=["GET", "HEAD"], include_in_schema=False)
    return True
