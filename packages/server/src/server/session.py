"""일회용 실행 코드 → 세션 토큰 (T-43).

보안 검토: 시작할 때 출력하던 ``http://127.0.0.1:<포트>/#token=<토큰>`` 은 서버가 끝날 때까지 쓰이는 토큰이 브라우저
방문 기록·북마크·화면 공유에 남았다. 이제

1. 서버(``python -m server``)는 소켓을 묶은 **뒤에만** 접속 주소 ``http://127.0.0.1:<포트>/#launch=<실행 코드>`` 를
   한 번 출력한다 (포트를 쓸 수 없으면 주소를 출력하지 않고 끝남).
2. 실행 코드는 한 번만 쓸 수 있고 ``LAUNCH_CODE_TTL_S`` (5분) 뒤에는 쓸 수 없다. 서버는 코드의 SHA-256 만 메모리에
   둔다.
3. UI 는 주소 조각에서 코드를 읽고 곧바로 주소에서 지운 뒤 ``POST /api/v1/session`` ``{"code": "<실행 코드>"}`` 로
   세션 토큰을 받는다 (응답 ``{"token": …, "token_type": "Bearer"}``). 토큰은 시작할 때마다 새로 만든다.
4. 그 뒤 모든 API 호출은 지금처럼 ``Authorization: Bearer <토큰>`` 이다.
5. 개발 모드(``ANALYSIS03_DEV=1``)에서만 환경 변수의 고정 토큰(``ANALYSIS03_TOKEN``)을 쓸 수 있고, 출력하는 주소에
   예전 UI 가 읽는 ``#token=<토큰>`` 도 붙인다 (경고와 함께).

로컬 접속 방식 (F9; ``ANALYSIS03_ACCESS=local``, 기본은 ``launch``)
서비스 관리 프로그램은 서버를 숨긴 채 띄우고 평범한 주소 ``http://127.0.0.1:<포트>`` 만 연다 (콘솔에 출력한 실행 코드를
보여 줄 수도, 주소에 실을 수도 없다). 그래서 ``local`` 에서는 그 주소로 연 화면이 ``POST /api/v1/session`` 본문
``{"mode": "local"}`` 로 실행 코드 없이 이번 시작의 세션 토큰을 받는다. ``local_session_check`` 가 다음을 모두 요구한다.

- 설정이 ``local`` (아니면 403 ``local_access_off``; 화면은 "서버가 출력한 주소로 여세요" 안내를 보인다).
- Host 검사 통과 (지금처럼 SecurityMiddleware; 재바인딩 주소는 거기서 400 ``invalid_host``).
- ``Origin`` 이 서버 자신의 출처 ``http://<Host 머리글>`` 와 같다. 또는 ``Origin`` 이 없고 ``Sec-Fetch-Site`` 가
  ``same-origin`` 이나 ``none`` 이다. ``Origin`` 이 있을 때 ``Sec-Fetch-Site`` 가 함께 오면 ``same-origin`` 이어야 한다.
  둘 다 없는 요청(브라우저가 아닌 프로그램)은 거부한다.
- Content-Type 이 ``application/json``.
그 밖에는 403 ``local_access_denied`` (교차 사이트 요청, 위조한 Origin). 토큰은 지금처럼 시작마다 새로 만들고 화면은
메모리와 sessionStorage 에만 둔다.

절충 (분명히): ``local`` 에서는 같은 PC 에서 127.0.0.1:<포트> 에 닿을 수 있는 **모든 프로그램과 다른 Windows 사용자
계정**이 (머리글을 꾸며) 세션을 얻을 수 있다. 웹사이트는 못 한다 — 브라우저는 다른 사이트의 요청에 진짜 Origin·
Sec-Fetch-Site 를 붙이고(동일 출처 정책), 재바인딩한 이름은 Host 검사에서 막힌다. 혼자 쓰는 PC 에서만 쓴다.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections.abc import Callable

LOCAL_MODE = "local"
LOCAL_ACCESS_OFF = "local_access_off"
LOCAL_ACCESS_DENIED = "local_access_denied"
LAUNCH_CODE_TTL_S = 300.0
MAX_PENDING_CODES = 16


def _digest(code: str) -> bytes:
    return hashlib.sha256(code.encode("utf-8")).digest()


class LaunchCodes:
    """일회용 실행 코드 (메모리 안에 코드의 해시와 만료 시각만)."""

    def __init__(self, ttl_s: float = LAUNCH_CODE_TTL_S, clock: Callable[[], float] = time.monotonic) -> None:
        self.ttl_s = float(ttl_s)
        self._clock = clock
        self._codes: dict[bytes, float] = {}
        self._lock = threading.Lock()

    def issue(self) -> str:
        code = secrets.token_urlsafe(32)
        now = self._clock()
        with self._lock:
            self._codes = {d: t for d, t in self._codes.items() if t > now}
            while len(self._codes) >= MAX_PENDING_CODES:
                self._codes.pop(next(iter(self._codes)))
            self._codes[_digest(code)] = now + self.ttl_s
        return code

    def redeem(self, code: object) -> bool:
        """맞는 코드이고 만료되지 않았으면 True (그 코드는 바로 못 쓰게 됨). 그 밖에는 False."""
        if not isinstance(code, str) or not code or len(code) > 200:
            return False
        digest = _digest(code)
        now = self._clock()
        with self._lock:
            match = None
            for d in self._codes:  # 해시끼리 상수 시간 비교
                if hmac.compare_digest(d, digest):
                    match = d
            if match is None:
                return False
            expires = self._codes.pop(match)
            return expires > now

    def pending(self) -> int:
        now = self._clock()
        with self._lock:
            return sum(1 for t in self._codes.values() if t > now)


def local_session_check(access: str, headers) -> str | None:
    """F9: ``{"mode": "local"}`` 세션 요청을 받을지. 받으면 None, 아니면 오류 코드 (local_access_off | local_access_denied).

    ``headers`` 는 소문자 이름 → 값 (starlette Headers 등). Host 는 SecurityMiddleware 가 이미 허용 목록으로 검사했다.
    """
    if access != LOCAL_MODE:
        return LOCAL_ACCESS_OFF
    host = (headers.get("host") or "").strip().lower()
    ctype = (headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    if not host or ctype != "application/json":
        return LOCAL_ACCESS_DENIED
    origin = headers.get("origin")
    site = headers.get("sec-fetch-site")
    site = None if site is None else site.strip().lower()
    if origin is not None:
        if origin.strip().lower() != f"http://{host}":
            return LOCAL_ACCESS_DENIED
        if site is not None and site != "same-origin":
            return LOCAL_ACCESS_DENIED
        return None
    if site in ("same-origin", "none"):
        return None
    return LOCAL_ACCESS_DENIED
