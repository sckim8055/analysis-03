"""uvicorn HTTP 프로토콜 + 요청 머리글 읽기 시간 한도 (T-52; 느린 머리글 공격).

uvicorn 의 h11 구현은 연결 유지(keep-alive) 시간 한도만 있고, 머리글 바이트가 조금씩 계속 오면 (slowloris) 연결을
끝없이 붙잡을 수 있다. ``HeaderTimeoutH11Protocol`` 은 연결이 열리거나 앞 응답이 끝난 때부터 ``HEADER_TIMEOUT_S`` (10초)
안에 요청 머리글이 다 오지 않으면 연결을 닫는다. 머리글이 다 오면 시계를 멈춘다 (본문은 SecurityMiddleware 의 조각당
시간 한도가 맡음). 계정 모드의 ``python -m server`` 가 uvicorn ``http=`` 로 쓴다.

남는 것: 동시 연결 수는 uvicorn ``limit_concurrency`` 가, 클라이언트 쪽 연결은 Cloudflare 가 끝낸다 (터널 뒤의 이
서버에는 cloudflared 의 연결만 온다).
"""

from __future__ import annotations

import h11
from uvicorn.protocols.http.h11_impl import H11Protocol

HEADER_TIMEOUT_S = 10.0


class HeaderTimeoutH11Protocol(H11Protocol):
    header_timeout_s = HEADER_TIMEOUT_S

    def _arm_header_timer(self) -> None:
        self._cancel_header_timer()
        self._header_timer = self.loop.call_later(self.header_timeout_s, self._header_timeout)

    def _cancel_header_timer(self) -> None:
        timer = getattr(self, "_header_timer", None)
        if timer is not None:
            timer.cancel()
            self._header_timer = None

    def _header_timeout(self) -> None:
        self._header_timer = None
        if self.conn.their_state is h11.IDLE and not self.transport.is_closing():
            self.transport.close()

    def connection_made(self, transport) -> None:  # type: ignore[override]
        super().connection_made(transport)
        self._arm_header_timer()

    def connection_lost(self, exc) -> None:
        self._cancel_header_timer()
        super().connection_lost(exc)

    def data_received(self, data: bytes) -> None:
        super().data_received(data)
        if self.conn.their_state is not h11.IDLE:  # 머리글을 다 받음 (본문 또는 끝)
            self._cancel_header_timer()

    def on_response_complete(self) -> None:
        super().on_response_complete()
        if not self.transport.is_closing():
            self._arm_header_timer()


__all__ = ["HEADER_TIMEOUT_S", "HeaderTimeoutH11Protocol"]
