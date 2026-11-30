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
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections.abc import Callable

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
