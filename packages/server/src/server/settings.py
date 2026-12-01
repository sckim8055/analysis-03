"""서버 설정 (환경 변수에서 읽음; 저장소에 비밀 값을 적지 않는다).

- ``ANALYSIS03_TOKEN``: 고정 로컬 토큰 — T-43: **개발 모드(``ANALYSIS03_DEV=1``)에서만** 쓴다 (경고 출력). 개발 모드가
  아닌데 설정되어 있으면 시작하지 않는다. 평소에는 시작할 때마다 ``secrets.token_urlsafe(32)`` 로 새로 만든다.
- ``ANALYSIS03_DEV``: ``1`` 이면 개발 모드 (고정 토큰 허용, 접속 주소에 예전 UI 용 ``#token=`` 도 붙임).
- ``ANALYSIS03_PORT``: 포트 (기본 8765). 주소는 언제나 127.0.0.1 이다 (바꾸는 설정 없음).
- ``ANALYSIS03_DEV_ORIGINS``: 개발용 교차 출처 목록 (쉼표로 구분, 예: Vite 개발 서버). 기본 없음.
  루프백 주소의 http 출처만 받는다 (``*``, ``null``, 다른 호스트는 거부).
- ``ANALYSIS03_WEB_DIST``: 정적 UI 폴더 (Vite 빌드 결과). 기본은 저장소 루트의 ``web/dist``.
  폴더가 없으면 API 만 낸다 (server.static).
- ``ANALYSIS03_KEYSTORE``: 데이터 키 저장소 (T-32). ``windows`` (Windows 자격 증명 관리자; Windows 의 기본값) 또는
  ``file:<저장소 밖의 폴더>`` (Windows 가 아닌 개발 환경). 설정한 저장소를 쓸 수 없으면 서버·워커가 시작하지 않는다
  (다른 저장소로 넘어가지 않음).
- ``ANALYSIS03_ACCESS`` (``.env`` 에서는 ``ACCESS``): 접속 방식 (F9). ``launch`` (기본) = 시작할 때 출력하는 일회용 실행
  코드 주소로만 세션을 받는다. ``local`` = 서비스 관리 프로그램이 띄운 서버를 평범한 주소 ``http://127.0.0.1:<포트>/`` 로
  열 수 있게, 같은 출처의 화면이 ``POST /api/v1/session {"mode": "local"}`` 로 실행 코드 없이 세션을 받는다
  (server.session 의 ``local_session_allowed`` 가 조건을 검사한다).
  절충 (분명히): ``local`` 에서는 같은 PC 에서 127.0.0.1:<포트> 에 닿을 수 있는 **모든 프로그램과 다른 Windows 사용자
  계정**도 세션을 얻을 수 있다 (웹사이트는 못 한다: 동일 출처 정책 + Host·Origin 검사). 혼자 쓰는 PC 에서만 쓴다.
- 로그 수준 (F9): ``--log-level {debug,info,warning,error}`` (``python -m server`` 의 인자; 기본 info).
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from store.errors import KeyStoreUnavailable
from store.keystore import KEYSTORE_ENV, KeyStore, default_keystore_setting, keystore_from_setting, parse_keystore_setting

LOCAL_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
TOKEN_ENV = "ANALYSIS03_TOKEN"
DEV_ENV = "ANALYSIS03_DEV"
PORT_ENV = "ANALYSIS03_PORT"
ORIGINS_ENV = "ANALYSIS03_DEV_ORIGINS"
WEB_DIST_ENV = "ANALYSIS03_WEB_DIST"
ACCESS_ENV = "ANALYSIS03_ACCESS"
ACCESS_FILE_NAME = "ACCESS"  # .env 안의 이름 (server.settings.load_env 가 ANALYSIS03_ACCESS 로 옮김)
ACCESS_MODES = ("launch", "local")
LOG_LEVELS = ("debug", "info", "warning", "error")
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
    keystore: str | None = field(default=None, repr=False)  # "windows" | "file:<폴더>" (None → 시작 거부)
    dev: bool = False  # T-43: 개발 모드 (ANALYSIS03_DEV=1)
    fixed_token: bool = False  # T-43: 환경 변수에서 받은 고정 토큰인지 (개발 모드에서만 True 가 될 수 있음)
    access: str = "launch"  # F9: "launch" (일회용 실행 코드) | "local" (같은 출처 화면이 코드 없이 세션; 절충은 모듈 설명)

    def __post_init__(self) -> None:
        if not isinstance(self.token, str) or len(self.token) < MIN_TOKEN_LEN or not self.token.isascii() \
                or any(c.isspace() for c in self.token):
            raise SettingsError(f"토큰은 공백 없는 ASCII {MIN_TOKEN_LEN}자 이상이어야 함")
        if self.fixed_token and not self.dev:
            raise SettingsError(f"고정 토큰({TOKEN_ENV})은 개발 모드({DEV_ENV}=1)에서만 쓸 수 있음")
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
        if self.access not in ACCESS_MODES:
            raise SettingsError(f"{ACCESS_ENV} 는 launch 또는 local 이어야 함")
        if self.keystore is not None:
            try:
                parse_keystore_setting(self.keystore)
            except KeyStoreUnavailable as exc:
                raise SettingsError(str(exc)) from None

    @property
    def local_access(self) -> bool:
        return self.access == "local"

    @property
    def plain_url(self) -> str:
        """F9: 실행 코드 없는 주소 (local 접속 방식에서 출력)."""
        return f"http://{LOCAL_HOST}:{self.port}/"

    @property
    def allowed_hosts(self) -> frozenset[str]:
        return frozenset({f"127.0.0.1:{self.port}", f"localhost:{self.port}"})

    def launch_url(self, code: str) -> str:
        """접속 주소 (T-43): 일회용 실행 코드 ``#launch=<코드>``. 개발 모드에서만 예전 UI 용 ``token=`` 도 붙인다."""
        if self.dev:
            return f"http://{LOCAL_HOST}:{self.port}/#token={self.token}&launch={code}"
        return f"http://{LOCAL_HOST}:{self.port}/#launch={code}"

    @classmethod
    def from_env(cls, **overrides) -> Settings:
        dev = (os.environ.get(DEV_ENV) or "").strip() == "1"
        env_token = os.environ.get(TOKEN_ENV)
        if env_token and not dev:
            raise SettingsError(f"{TOKEN_ENV} 는 개발 모드({DEV_ENV}=1)에서만 쓸 수 있음 — 평소에는 설정하지 마세요 "
                                "(시작할 때마다 새 토큰을 만들고 일회용 실행 코드로 넘김)")
        token = env_token or secrets.token_urlsafe(32)
        port_text = os.environ.get(PORT_ENV)
        try:
            port = int(port_text) if port_text else DEFAULT_PORT
        except ValueError:
            raise SettingsError(f"{PORT_ENV} 는 정수여야 함") from None
        origins = tuple(o for o in (os.environ.get(ORIGINS_ENV) or "").split(",") if o.strip())
        kwargs = {"token": token, "port": port, "cors_origins": origins, "dev": dev, "fixed_token": bool(env_token)}
        web_dist = os.environ.get(WEB_DIST_ENV)
        if web_dist:
            kwargs["web_dist"] = Path(web_dist)
        kwargs["keystore"] = (os.environ.get(KEYSTORE_ENV) or "").strip() or default_keystore_setting()
        kwargs["access"] = (os.environ.get(ACCESS_ENV) or "").strip().lower() or "launch"
        kwargs.update(overrides)
        return cls(**kwargs)


def open_keystore(setting: str | None) -> KeyStore:
    """설정한 키 저장소를 열고 쓸 수 있는지 확인한다. 못 쓰면 SettingsError (한국어 이유, 경로·키 없음)."""
    try:
        return keystore_from_setting(setting)
    except KeyStoreUnavailable as exc:
        raise SettingsError(f"데이터 키 저장소를 쓸 수 없음: {exc}") from None


def load_env(start=None) -> list[str]:
    """F9: 저장소 폴더의 ``.env`` 를 읽는다 (store.envfile.load_env_file 과 같음) + 파일에 적힌 ``ACCESS`` 를
    ``ANALYSIS03_ACCESS`` 로 옮긴다 (파일에 적힌 값만; 셸·관리 프로그램이 준 ANALYSIS03_ACCESS 가 우선).
    값은 출력하지 않고 새로 넣은 이름 목록만 돌려준다. 형식 오류는 store.envfile.EnvFileError."""
    from store.envfile import find_env_file, load_env_file, parse_env_text

    file = find_env_file(start)
    if file is None:
        return []
    applied = load_env_file(file)
    values = parse_env_text(file.read_text(encoding="utf-8"))
    value = (values.get(ACCESS_FILE_NAME) or "").strip()
    if value and not (values.get(ACCESS_ENV) or "").strip() and ACCESS_ENV not in os.environ:
        os.environ[ACCESS_ENV] = value
        applied.append(ACCESS_ENV)
    return applied
