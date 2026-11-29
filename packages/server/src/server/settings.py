"""서버 설정 (환경 변수에서 읽음; 저장소에 비밀 값을 적지 않는다).

- ``ANALYSIS03_TOKEN``: 로컬 토큰 (없으면 시작할 때 ``secrets.token_urlsafe(32)`` 로 만든다).
- ``ANALYSIS03_PORT``: 포트 (기본 8765). 주소는 언제나 127.0.0.1 이다 (바꾸는 설정 없음).
- ``ANALYSIS03_DEV_ORIGINS``: 개발용 교차 출처 목록 (쉼표로 구분, 예: Vite 개발 서버). 기본 없음.
  루프백 주소의 http 출처만 받는다 (``*``, ``null``, 다른 호스트는 거부).
- ``ANALYSIS03_WEB_DIST``: 정적 UI 폴더 (Vite 빌드 결과). 기본은 저장소 루트의 ``web/dist``.
  폴더가 없으면 API 만 낸다 (server.static).
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

LOCAL_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
TOKEN_ENV = "ANALYSIS03_TOKEN"
PORT_ENV = "ANALYSIS03_PORT"
ORIGINS_ENV = "ANALYSIS03_DEV_ORIGINS"
WEB_DIST_ENV = "ANALYSIS03_WEB_DIST"
# 저장소 루트 (packages/server/src/server/settings.py 에서 네 단계 위) 의 web/dist
DEFAULT_WEB_DIST = Path(__file__).resolve().parents[4] / "web" / "dist"
MIN_TOKEN_LEN = 32
DEFAULT_MAX_UPLOAD_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_JSON_BYTES = 2 * 1024 * 1024
MULTIPART_OVERHEAD_BYTES = 64 * 1024  # 파일 한도 위에 허용하는 multipart 머리글 여유


class SettingsError(ValueError):
    """잘못된 서버 설정 (값은 메시지에 넣지 않는다)."""


def _check_origin(origin: str) -> str:
    if not isinstance(origin, str) or origin.strip() in ("", "*", "null"):
        raise SettingsError("교차 출처는 명시한 루프백 주소여야 함 ('*', 'null' 불가)")
    parts = urlsplit(origin.strip())
    if parts.scheme != "http" or parts.hostname not in ("127.0.0.1", "localhost") or parts.path not in ("", "/") \
            or parts.query or parts.fragment or parts.username or parts.password:
        raise SettingsError("교차 출처는 http://127.0.0.1:<포트> 또는 http://localhost:<포트> 꼴이어야 함")
    try:
        port = parts.port
    except ValueError:
        raise SettingsError("교차 출처의 포트가 올바르지 않음") from None
    return f"http://{parts.hostname}" + (f":{port}" if port is not None else "")


@dataclass(frozen=True)
class Settings:
    token: str = field(repr=False)
    host: str = LOCAL_HOST
    port: int = DEFAULT_PORT
    cors_origins: tuple[str, ...] = ()
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES
    max_json_bytes: int = DEFAULT_MAX_JSON_BYTES
    web_dist: Path | None = DEFAULT_WEB_DIST  # 정적 UI 폴더 (None 또는 없는 폴더 → API 만)

    def __post_init__(self) -> None:
        if not isinstance(self.token, str) or len(self.token) < MIN_TOKEN_LEN or not self.token.isascii() \
                or any(c.isspace() for c in self.token):
            raise SettingsError(f"토큰은 공백 없는 ASCII {MIN_TOKEN_LEN}자 이상이어야 함")
        if isinstance(self.port, bool) or not isinstance(self.port, int) or not 1 <= self.port <= 65535:
            raise SettingsError("port 는 1~65535 의 정수여야 함")
        for name in ("max_upload_bytes", "max_json_bytes"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, int) or v < 1:
                raise SettingsError(f"{name} 는 1 이상의 정수여야 함")
        object.__setattr__(self, "cors_origins", tuple(_check_origin(o) for o in self.cors_origins))
        if self.web_dist is not None:
            if not isinstance(self.web_dist, (str, Path)) or str(self.web_dist).strip() == "":
                raise SettingsError("web_dist 는 폴더 경로 또는 None 이어야 함")
            object.__setattr__(self, "web_dist", Path(self.web_dist))

    @property
    def allowed_hosts(self) -> frozenset[str]:
        return frozenset({f"127.0.0.1:{self.port}", f"localhost:{self.port}"})

    @property
    def launch_url(self) -> str:
        return f"http://{LOCAL_HOST}:{self.port}/#token={self.token}"

    @classmethod
    def from_env(cls, **overrides) -> Settings:
        token = os.environ.get(TOKEN_ENV) or secrets.token_urlsafe(32)
        port_text = os.environ.get(PORT_ENV)
        try:
            port = int(port_text) if port_text else DEFAULT_PORT
        except ValueError:
            raise SettingsError(f"{PORT_ENV} 는 정수여야 함") from None
        origins = tuple(o for o in (os.environ.get(ORIGINS_ENV) or "").split(",") if o.strip())
        kwargs = {"token": token, "port": port, "cors_origins": origins}
        web_dist = os.environ.get(WEB_DIST_ENV)
        if web_dist:
            kwargs["web_dist"] = Path(web_dist)
        kwargs.update(overrides)
        return cls(**kwargs)
