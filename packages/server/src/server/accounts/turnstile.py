"""Cloudflare Turnstile 서버 검증 (T-50). TURNSTILE_SECRET 이 없으면 검증하지 않는다 (호출하는 쪽이 건너뜀).

``POST https://challenges.cloudflare.com/turnstile/v0/siteverify`` (form: secret, response, remoteip), 시간 제한 10초,
리디렉션을 따르지 않음. 네트워크 오류·형식 오류는 실패로 본다 (닫힌 쪽으로). 토큰·비밀 값은 기록하지 않는다.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request

from server.accounts.mailer import https_opener

log = logging.getLogger("server.accounts.turnstile")

VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TIMEOUT_S = 10.0
MAX_TOKEN_LEN = 2048


class TurnstileVerifier:
    def __init__(self, secret: str, *, opener=None, url: str = VERIFY_URL, timeout_s: float = TIMEOUT_S) -> None:
        self._secret = secret
        self._opener = opener or https_opener()
        self._url = url
        self._timeout = timeout_s

    def __repr__(self) -> str:
        return "<TurnstileVerifier>"

    def verify(self, token: object, remote_ip: str | None) -> bool:
        if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_LEN:
            return False
        form = {"secret": self._secret, "response": token}
        if remote_ip:
            form["remoteip"] = remote_ip
        req = urllib.request.Request(self._url, data=urllib.parse.urlencode(form).encode("ascii"), method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with self._opener.open(req, timeout=self._timeout) as resp:
                data = json.loads(resp.read(65536).decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 — 실패는 거부로
            log.warning("Turnstile 검증 실패: %s", type(exc).__name__)
            return False
        return isinstance(data, dict) and data.get("success") is True
