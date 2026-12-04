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
- T-50: ``ACCESS=accounts`` = 인터넷에 (Cloudflare Tunnel 로) 내놓는 다중 사용자 계정 모드. 설정은 ``AccountSettings``
  (``.env`` 의 PUBLIC_ORIGIN, TRUSTED_IP_HEADER, SESSION_PEPPER, RESEND_API_KEY, MAIL_FROM, ADMIN_EMAILS,
  MAIL_SIGNUP_DAY, MAIL_AUTH_DAY, MAIL_SIGNUP_PER_CLIENT_DAY, MAIL_BACKEND, TURNSTILE_SITE_KEY, TURNSTILE_SECRET,
  JOB_TIMEOUT_*_S, QUOTA_*, SITE_*, HEAVY_*; ``.env`` 에서 읽으면 ``ANALYSIS03_`` 를 붙인 이름으로 옮긴다 — store.envfile).
  필요한 값이 없거나 약하면 시작하지 않는다 (한국어 이유; 값은 출력하지 않음).
  서버는 계정 모드에서도 127.0.0.1 에만 묶는다 (터널이 로컬로 접속). docs/accounts.md 참고.
- T-53: 공개 주소에서는 TRUSTED_IP_HEADER 로 ``cf-connecting-ip`` 만 받는다. 새 한도 설정은 docs/accounts.md 의 표.
- T-52: PUBLIC_ORIGIN 이 공개 주소(루프백이 아닌 호스트)면 TRUSTED_IP_HEADER 와 Turnstile 두 키(TURNSTILE_SITE_KEY,
  TURNSTILE_SECRET)가 **반드시** 있어야 한다 (없으면 시작하지 않음; 끄는 설정 없음). 루프백 PUBLIC_ORIGIN (로컬 시험)
  에서만 둘을 비울 수 있다. 예전 MAIL_SITE_DAY 는 읽지 않는다 (용도별 MAIL_SIGNUP_DAY·MAIL_AUTH_DAY 로 나뉨).
"""

from __future__ import annotations

import base64
import binascii
import os
import re
import secrets
import unicodedata
from dataclasses import dataclass, field, fields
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
ACCESS_MODES = ("launch", "local", "accounts")
ACCOUNTS = "accounts"
ENV_PREFIX = "ANALYSIS03_"
LOOPBACK_NAMES = ("127.0.0.1", "localhost")
PUBLIC_IP_HEADER = "cf-connecting-ip"  # T-53: 공개 주소에서 받는 유일한 TRUSTED_IP_HEADER
MIN_PEPPER_BYTES = 32
MAIL_BACKENDS = ("resend", "log", "none")  # none: 메일을 보내지 않음 (계정은 운영자가 CLI 로 만듦)
_HEADER_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$")
LOG_LEVELS = ("debug", "info", "warning", "error")
# 저장소 루트 (packages/server/src/server/settings.py 에서 네 단계 위) 의 web/dist
DEFAULT_WEB_DIST = Path(__file__).resolve().parents[4] / "web" / "dist"
MIN_TOKEN_LEN = 32
DEFAULT_MAX_UPLOAD_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_JSON_BYTES = 2 * 1024 * 1024
MULTIPART_OVERHEAD_BYTES = 64 * 1024  # 파일 한도 위에 허용하는 multipart 머리글 여유


class SettingsError(ValueError):
    """잘못된 서버 설정 (값은 메시지에 넣지 않는다)."""


def normalize_email(value: object) -> str | None:
    """이메일 정규화 (T-50): NFKC → 앞뒤 공백 제거 → 소문자. 형식이 맞지 않으면 None (이유는 알리지 않음)."""
    if not isinstance(value, str) or len(value) > 320:
        return None
    email = unicodedata.normalize("NFKC", value).strip().lower()
    if len(email) > 254 or _EMAIL.match(email) is None or any(ord(c) < 32 or c in "<>()[]\\,;:\"" for c in email):
        return None
    return email


def decode_pepper(text: object) -> bytes:
    """SESSION_PEPPER (16진수 또는 base64) → 바이트. 32 바이트 미만, 같은 바이트가 많은 값(무작위가 아님)은 거부."""
    if not isinstance(text, str) or not text.strip():
        raise SettingsError("SESSION_PEPPER 가 없음 (python -c \"import secrets; print(secrets.token_hex(32))\" 로 만듦)")
    t = text.strip()
    raw: bytes | None = None
    if re.fullmatch(r"[0-9a-fA-F]+", t) and len(t) % 2 == 0:
        raw = bytes.fromhex(t)
    else:
        try:
            padded = t + "=" * (-len(t) % 4)
            raw = base64.b64decode(padded.replace("-", "+").replace("_", "/"), validate=True)
        except (binascii.Error, ValueError):
            raw = None
    if raw is None:
        raise SettingsError("SESSION_PEPPER 는 16진수 또는 base64 여야 함")
    if len(raw) < MIN_PEPPER_BYTES:
        raise SettingsError(f"SESSION_PEPPER 가 너무 짧음 ({MIN_PEPPER_BYTES} 바이트 이상의 무작위 값)")
    if len(set(raw)) < len(raw) // 2:
        raise SettingsError("SESSION_PEPPER 가 무작위 값이 아님 (같은 바이트가 너무 많음) — secrets.token_hex(32) 로 다시 만듦")
    return raw


def _parse_origin(origin: object) -> tuple[str, str, frozenset[str]]:
    """PUBLIC_ORIGIN → (정규 출처, 호스트 이름, Host 머리글로 허용할 값들). https 필수 (루프백 이름만 http 허용)."""
    if not isinstance(origin, str) or not origin.strip():
        raise SettingsError("PUBLIC_ORIGIN 이 없음 (예: https://a03.example.org)")
    parts = urlsplit(origin.strip())
    if parts.path not in ("", "/") or parts.query or parts.fragment or parts.username or parts.password \
            or not parts.hostname:
        raise SettingsError("PUBLIC_ORIGIN 은 https://<호스트>[:포트] 꼴이어야 함 (경로·쿼리 없이)")
    host = parts.hostname.lower()
    if parts.scheme != "https" and not (parts.scheme == "http" and host in LOOPBACK_NAMES):
        raise SettingsError("PUBLIC_ORIGIN 은 https 여야 함 (http 는 127.0.0.1·localhost 개발에서만)")
    try:
        port = parts.port
    except ValueError:
        raise SettingsError("PUBLIC_ORIGIN 의 포트가 올바르지 않음") from None
    if not re.fullmatch(r"[a-z0-9.-]{1,253}", host):
        raise SettingsError("PUBLIC_ORIGIN 의 호스트 이름이 올바르지 않음")
    default_port = 443 if parts.scheme == "https" else 80
    canonical = f"{parts.scheme}://{host}" + ("" if port in (None, default_port) else f":{port}")
    hosts = {host if port in (None, default_port) else f"{host}:{port}"}
    if port in (None, default_port):
        hosts.add(f"{host}:{default_port}")
    return canonical, host, frozenset(hosts)


@dataclass(frozen=True)
class Quotas:
    """사용자별 한도 기본값 (T-50; 관리자가 사용자마다 바꿀 수 있음 — app_user.quota_overrides). 모두 정수."""

    projects: int = 5
    upload_bytes: int = 20 * 1024 * 1024
    # T-54 (N2): 1,000,000 / 50,000 → 500,000 / 25,000 — 한도의 자료에서 모든 무거운 끝점이 HEAVY_TIMEOUT_S(20초)의 절반
    # 안에 끝나도록 (2 코어 측정: 셀 1,000,000 이면 단계 자료 엑셀 내보내기가 12~13초; docs/accounts.md 의 측정표)
    upload_cells: int = 500_000
    upload_rows: int = 25_000
    stored_bytes: int = 300 * 1024 * 1024
    # F10: 사용자마다 대기(queued) 작업 수 한도 (계획 실행은 분석 수십 개를 한꺼번에 넣는다). 이름은 예전 그대로
    # (QUOTA_JOBS_ACTIVE, 관리자 재정의 키). 동시에 실행하는 작업 수는 jobs_running (워커의 claim 이 막음; 사용자 사이 공정).
    # T-52: 300 → 120 (사이트 전체 대기열 한도를 없앴으므로 한 사용자의 대기 작업 수를 줄임)
    jobs_active: int = 120
    jobs_running: int = 1
    jobs_per_day: int = 500
    # T-52: 업로드 읽기(ingest) 작업은 분석 작업과 따로 센다 (사용자마다 대기 3개; 분석 대기열이 가득 차도 업로드 가능)
    ingest_queued: int = 3
    bootstrap: int = 10_000
    exports_per_hour: int = 60
    # T-55 (F7): 사용자마다 움직이는 24시간 작업 실행 시간 (초; 기본 30분) — 넘으면 새 분석·업로드 작업을 거부
    job_runtime_s_day: int = 1800

    def __post_init__(self) -> None:
        for f in fields(self):
            v = getattr(self, f.name)
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise SettingsError(f"QUOTA_{f.name.upper()} 는 0 이상의 정수여야 함")
        if self.jobs_running < 1 or self.jobs_active < 1 or self.ingest_queued < 1:
            raise SettingsError("QUOTA_JOBS_RUNNING·QUOTA_JOBS_ACTIVE·QUOTA_INGEST_QUEUED 는 1 이상")

    def with_overrides(self, overrides: dict | None) -> "Quotas":
        known = {f.name for f in fields(self)}
        values = {k: v for k, v in (overrides or {}).items() if k in known and isinstance(v, int)
                  and not isinstance(v, bool) and v >= 0}
        try:
            return Quotas(**{**{f.name: getattr(self, f.name) for f in fields(self)}, **values})
        except SettingsError:
            return self

    def as_dict(self) -> dict[str, int]:
        return {f.name: getattr(self, f.name) for f in fields(self)}


QUOTA_NAMES = tuple(f.name for f in fields(Quotas))
# T-52: 확인한 지 NEW_ACCOUNT_HOURS(기본 24) 시간이 안 된 새 계정의 낮은 한도 (기본값과 견줘 작은 쪽; 관리자 재정의가 우선)
NEW_ACCOUNT_QUOTA_NAMES = ("projects", "jobs_active", "jobs_per_day")
DEFAULT_NEW_QUOTAS = {"projects": 2, "jobs_active": 40, "jobs_per_day": 150}


def default_spool_dir(keystore: str | None) -> str | None:
    """T-56 (N7): ``file:<폴더>`` 키 저장소면 그 폴더 옆의 ``a03-spool``, 아니면 None (시스템 임시 폴더)."""
    v = (keystore or "").strip()
    if v.startswith("file:") and v[5:].strip():
        folder = os.path.abspath(v[5:].strip())
        return os.path.join(os.path.dirname(folder.rstrip("/\\")) or folder, "a03-spool")
    return None


def db_volume_problem(volume: str | None) -> str | None:
    """T-56 (N7): DB 볼륨 여유 공간을 잴 수 없으면 이유 (공개 주소의 계정 모드는 시작하지 않음)."""
    import shutil

    if not volume:
        return ("SITE_DB_VOLUME 이 없음 — 공개 주소의 계정 모드에서는 PostgreSQL 데이터 폴더(또는 그 볼륨의 폴더)를 적어야 "
                "함 (DB 볼륨 여유 공간을 재어 디스크가 차기 전에 쓰기를 멈춤)")
    try:
        shutil.disk_usage(volume)
    except OSError:
        return "SITE_DB_VOLUME 의 여유 공간을 잴 수 없음 (폴더가 없거나 읽을 수 없음)"
    return None


def is_loopback_host(host: str) -> bool:
    return host in LOOPBACK_NAMES


def default_heavy_global() -> int:
    """T-54 (N7): 무거운 계산 하위 프로세스 수 기본값 = max(1, 코어 수 − 1), 많아야 3."""
    return max(1, min(3, (os.cpu_count() or 2) - 1))


def check_mail_budget(cfg) -> None:
    """T-54 (N5): 가입 + 인증 하루 예산이 메일 서비스의 하루(·달) 한도 안인지. resend 인데 하루 한도가 없으면 오류."""
    total = cfg.mail_signup_day + cfg.mail_auth_day
    if cfg.mail_backend == "resend" and cfg.mail_provider_day is None:
        raise SettingsError("MAIL_PROVIDER_DAY 가 없음 — 메일 서비스의 실제 하루 한도 (Resend 무료 = 100)")
    if cfg.mail_provider_day is not None:
        if isinstance(cfg.mail_provider_day, bool) or not isinstance(cfg.mail_provider_day, int) \
                or cfg.mail_provider_day < 1:
            raise SettingsError("MAIL_PROVIDER_DAY 는 1 이상의 정수")
        if total > cfg.mail_provider_day:
            raise SettingsError(f"MAIL_SIGNUP_DAY + MAIL_AUTH_DAY ({total}) 가 MAIL_PROVIDER_DAY "
                                f"({cfg.mail_provider_day}) 보다 큼 — 메일 서비스가 거절하기 전에 서버가 멈추도록 줄이세요")
    if cfg.mail_provider_month is not None:
        if isinstance(cfg.mail_provider_month, bool) or not isinstance(cfg.mail_provider_month, int) \
                or cfg.mail_provider_month < 1:
            raise SettingsError("MAIL_PROVIDER_MONTH 는 1 이상의 정수")
        if 30 * total > cfg.mail_provider_month:
            raise SettingsError(f"30일 × (MAIL_SIGNUP_DAY + MAIL_AUTH_DAY) = {30 * total} 가 MAIL_PROVIDER_MONTH "
                                f"({cfg.mail_provider_month}) 보다 큼")


@dataclass(frozen=True)
class AccountSettings:
    """계정 모드 설정 (T-50). 비밀 값(pepper, API 키, Turnstile 비밀)은 repr 에 넣지 않는다."""

    public_origin: str
    session_pepper: bytes = field(repr=False)
    mail_from: str
    admin_emails: tuple[str, ...]
    resend_api_key: str | None = field(default=None, repr=False)
    mail_backend: str = "resend"
    trusted_ip_header: str | None = None
    # T-52: 메일 한도를 용도별로 (가입 메일이 로그인 코드·재설정 메일을 굶기지 못하게) + 요청한 클라이언트 주소(/64)별
    # T-54 (N5): 기본 가입 30 / 인증 60 (합 90) — 메일 서비스의 하루 한도(MAIL_PROVIDER_DAY; Resend 무료 = 100) 안에서.
    mail_signup_day: int = 30
    mail_auth_day: int = 65  # T-56 (N2): 60 → 65 (잠금 알림 몫 5 를 더함; 가입 30 + 65 = 95 ≤ Resend 무료 100)
    # T-54 (N5): 메일 서비스(공급자)의 실제 하루 한도 — resend 면 반드시 (가입 + 인증 예산 ≤ 이 값이어야 시작).
    # 달 한도(MAIL_PROVIDER_MONTH; Resend 무료 3,000)는 주면 30 × (가입 + 인증) ≤ 달 한도 를 검사.
    mail_provider_day: int | None = None
    mail_provider_month: int | None = None
    mail_signup_per_client_day: int = 5
    mail_auth_per_client_day: int = 6  # T-55: 20 → 6 (/48 한도와 같게)
    # T-55 (F3b): 인증 메일(코드·재설정) 사이트 예산을 몫으로 나눈다 — 그 주소의 알려진 기기 쿠키를 가진 요청 몫
    # (MAIL_AUTH_KNOWN_DAY 25), 그 밖의 (익명) 요청 몫 (MAIL_AUTH_ANONYMOUS_DAY 25), 관리자 몫 (MAIL_AUTH_ADMIN_RESERVE 10;
    # 관리자 계정의 메일과 잠금 알림). 익명 요청은 다른 몫을 쓸 수 없다. 합 ≤ MAIL_AUTH_DAY (60).
    mail_auth_known_day: int = 25
    mail_auth_anonymous_day: int = 25
    # T-56 (N2): 비밀번호 잠금 알림의 몫 (MAIL_NOTICE_DAY; 관리자 몫이 아님). 합 (알려진 + 익명 + 관리자 + 알림) ≤ MAIL_AUTH_DAY.
    mail_notice_day: int = 5
    # T-55 (F3d): 알려진 기기가 아닌 요청의 비밀번호 실패는 계정마다 움직이는 24시간 50 번까지 (넘으면 그 계정의 비밀번호
    # 로그인은 알려지지 않은 기기에서만 닫힘 — 알려진 기기·코드 로그인·재설정은 열림; 주인에게 하루 한 번 알림 메일)
    password_unknown_day: int = 50
    # T-53: 받는 주소마다 하루(움직이는 24시간) 메일 수 — 요청한 클라이언트와 관계없이 센다 (남의 주소로 메일 폭탄을
    # 보내지 못하게). 가입·확인 메일 MAIL_SIGNUP_PER_ADDRESS_DAY (3), 로그인 코드·재설정 MAIL_AUTH_PER_ADDRESS_DAY (5).
    mail_address_day: int = 3
    # T-54 (N4): 인증 메일(코드·재설정)은 (받는 주소, 요청한 클라이언트 /48 — IPv4 는 주소) 마다 5, 받는 주소 전체로 15.
    # 그 주소로 로그인한 적이 있는 브라우저(알려진 기기 쿠키)의 요청은 받는 주소 한도를 쓰지 않고 그 기기 몫 5 를 쓴다.
    mail_auth_address_day: int = 15
    mail_auth_rcpt_net_day: int = 5
    known_device_mail_day: int = 5
    # T-53: MAIL_AUTH_DAY 가운데 관리자 몫 — 관리자가 아닌 계정의 인증 메일은 (MAIL_AUTH_DAY - 이 수) 에서 멈춘다.
    # 관리자 계정의 코드·재설정 메일은 사이트 예산으로 거절하지 않는다.
    mail_admin_reserve: int = 10  # T-54: 인증 예산 60 가운데 10
    # T-53: 요청한 클라이언트의 /48 (IPv4 /24) 마다 하루 메일 수 (/64 를 바꿔 가며 남의 주소로 예산을 다 쓰지 못하게)
    mail_signup_per_48_day: int = 15
    mail_auth_per_48_day: int = 6  # T-55 (F3b): 60 → 6 — 익명 몫(25) 보다 한참 아래 (한 /48 이 몫을 다 쓰지 못함)
    turnstile_site_key: str | None = None
    turnstile_secret: str | None = field(default=None, repr=False)
    quotas: Quotas = field(default_factory=Quotas)
    requests_per_minute: int = 600  # 클라이언트 주소마다 (/64)
    auth_per_minute: int = 30  # 클라이언트 주소마다 (/64; 인증 끝점)
    # T-53: /48 묶음의 분당 요청 수 (IPv6 /64 를 바꿔 가며 한도를 피하지 못하게; IPv4 는 /24)
    requests_per_minute_48: int = 1200
    auth_per_minute_48: int = 60
    # T-53: 확인하지 않은 가입 만들기 — 클라이언트(/64·IPv4)마다 하루 3, /48 (IPv4 /24) 마다 하루 10
    pending_per_client_day: int = 3
    pending_per_48_day: int = 10
    # T-53: 처리 중 요청 수 — 클라이언트(/64)마다 16, 로그인한 사용자마다 8, 인증 끝점은 클라이언트마다 4 (본문을 읽는 동안
    # 포함). 인증 끝점 전체 한도(AUTH_INFLIGHT)는 본문을 다 읽은 뒤에만 센다.
    client_inflight: int = 16
    user_inflight: int = 8
    auth_client_inflight: int = 4
    inflight_wait_s: float = 5.0  # 위 한도가 차 있으면 이만큼 (비동기로) 기다린 뒤 429 busy
    # T-54 (N3): 기다리는 요청 수 — 클라이언트(/64)·사용자마다 4 (5번째는 바로 429), 사이트 전체 32. 처리 중(기다림 포함)
    # 요청 전체 한도 GLOBAL_INFLIGHT 150 — uvicorn limit_concurrency (400) 보다 한참 아래 (나머지는 /health·GET /auth/*·
    # 거절 응답 몫).
    client_waiters: int = 4
    user_waiters: int = 4
    global_waiters: int = 32
    global_inflight: int = 150
    # T-55 (F2): 응답 보내기 — 사용자마다 동시 내려받기 수, 응답 전체 보내기 시간 한도 (JSON·내려받기; 지나면 연결을 닫음)
    user_downloads: int = 2
    json_send_s: float = 60.0
    download_send_s: float = 300.0
    # T-53: 본문 전체 시간 한도 (조각마다가 아니라 전체): 인증 끝점 5초 (본문 최대 16 KiB), 그 밖은 선언한 길이(없으면
    # 한도)의 MiB 마다 60초, 적어도 10초.
    auth_body_s: float = 5.0
    auth_body_bytes: int = 16 * 1024
    body_s_per_mib: float = 60.0
    body_min_s: float = 10.0
    # T-53: 사용자마다 활성 세션 수 (넘으면 가장 오래된 세션부터 끊음)
    max_sessions: int = 20
    # T-53: 같은 계정·같은 클라이언트의 로그인은 동시에 하나 — 다음 요청은 이 시간만 기다리고 못 얻으면 429 busy
    login_wait_s: float = 3.0
    max_users: int = 500  # T-52: 확인한(verified) 계정만 센다
    max_pending: int = 200  # T-52: 확인하지 않은 가입 수 한도 (넘으면 202 로 답하되 아무것도 만들지·보내지 않음 + 관리자 알림)
    site_storage_bytes: int = 20 * 1024 * 1024 * 1024  # T-55: SITE_MAX_STORED_GB (기본 20) 로 정함
    # T-55 (F1): DB 볼륨의 여유 공간이 이보다 작으면 모든 쓰기를 507 site_storage_low (SITE_MIN_FREE_GB, 기본 5).
    # 볼륨 = SITE_DB_VOLUME (DB 데이터 폴더가 있는 경로) 또는 데이터베이스가 알려 주는 data_directory (권한이 있으면).
    site_min_free_bytes: int = 5 * 1024 * 1024 * 1024
    site_db_volume: str | None = None
    # T-56 (N7): 무거운 계산의 큰 응답 임시 폴더 (SPOOL_DIR; 없으면 file: 키 저장소 폴더 옆 a03-spool, 아니면 시스템 임시 폴더)
    spool_dir: str | None = None
    max_queue: int = 3000  # T-52: 사이트 전체 대기열 — 받아들이는 규칙이 아니라 관리자 알림 기준일 뿐
    new_quotas: dict = field(default_factory=lambda: dict(DEFAULT_NEW_QUOTAS))
    new_account_s: int = 24 * 3600
    # T-56 (N5): 확인한 지 NEW_STORAGE_DAYS (7) 일이 안 된 계정의 저장 한도 (QUOTA_NEW_STORED_BYTES, 기본 50 MiB)
    new_stored_bytes: int = 50 * 1024 * 1024
    new_storage_s: int = 7 * 86400
    # T-52: 무거운 동기 끝점 (server.middleware.HEAVY_ROUTES) — 전체 동시 3, 응답 시간 한도 20초
    # T-53: 사용자마다 동시 1. 계산은 하위 프로세스 묶음(server.heavy; 크기 = heavy_global)에서 — 시간 한도를 넘으면
    # 그 프로세스를 죽여 자리를 바로 돌려준다. 하위 프로세스 메모리 상한 HEAVY_MEMORY_MB (POSIX RLIMIT_AS).
    heavy_per_user: int = 1
    # T-54 (N7): 기본 = max(1, 코어 수 − 1), 많아야 3 (워커·API 몫을 남김). N10: 하위 프로세스 메모리 상한 기본 1 GiB.
    heavy_global: int = field(default_factory=lambda: default_heavy_global())
    heavy_timeout_s: float = 20.0
    # T-55 (F4): 예산 안의 사용자는 자리를 15초까지 기다린다 (줄은 사용자 사이를 돌아가며; 예산 절반을 넘은 사용자는 양보)
    heavy_wait_s: float = 15.0
    # T-55 (F4): 사용자마다 무거운 계산 시간 예산 — 움직이는 10분에 90초 (넘으면 429 heavy_budget + retry_after)
    heavy_budget_s: float = 90.0
    heavy_budget_window_s: float = 600.0
    heavy_memory_mb: int = 1024
    heavy_cooldown_s: float = 30.0  # T-53: 계산을 죽인(시간 초과·프로세스 죽음) 사용자가 쉬는 시간
    # T-52: 인증 끝점 — 처리 중 요청 수 한도, 비밀번호 해시 동시 수·대기 수, 공개 인증 끝점의 최소 응답 시간(초)
    auth_inflight: int = 32
    hash_concurrency: int = 2
    hash_queue: int = 4
    auth_floor_s: float = 0.25
    job_timeout_analysis_s: float = 120.0
    job_timeout_ingest_s: float = 120.0
    session_idle_s: int = 12 * 3600
    session_absolute_s: int = 14 * 86400
    reauth_s: int = 15 * 60
    unverified_purge_s: int = 24 * 3600  # T-52: 7일 → 24시간
    # T-54 (N8): open (기본; 누구나 가입) | invite (초대 링크가 있어야 가입). 초대 링크로 한 가입은 클라이언트별 대기 계정·
    # 메일 한도를 쓰지 않고 그 초대의 몫을 쓴다 (Turnstile 과 주소마다 10분에 한 통은 그대로).
    signup_mode: str = "open"
    allow_no_turnstile: bool = False  # 시험 기간 전용 (초대 방식에서만 효력; 위 검사)

    def __post_init__(self) -> None:
        canonical, host, hosts = _parse_origin(self.public_origin)
        object.__setattr__(self, "public_origin", canonical)
        object.__setattr__(self, "_public_host", host)
        object.__setattr__(self, "_public_hosts", hosts)
        if not isinstance(self.session_pepper, (bytes, bytearray)):
            object.__setattr__(self, "session_pepper", decode_pepper(self.session_pepper))
        elif len(self.session_pepper) < MIN_PEPPER_BYTES or len(set(self.session_pepper)) < len(self.session_pepper) // 2:
            raise SettingsError("SESSION_PEPPER 가 약함 (32 바이트 이상의 무작위 값)")
        if not isinstance(self.mail_from, str) or not self.mail_from.strip() or any(c in self.mail_from for c in "\r\n") \
                or "@" not in self.mail_from:
            raise SettingsError("MAIL_FROM 이 없거나 올바르지 않음 (예: analysis-03 <noreply@example.org>)")
        admins = tuple(normalize_email(a) for a in self.admin_emails)
        if any(a is None for a in admins):  # T-52: 비워도 됨 (관리자는 python -m server.admin promote 로도)
            raise SettingsError("ADMIN_EMAILS 가 올바르지 않음 (쉼표로 구분한 이메일 주소)")
        object.__setattr__(self, "admin_emails", tuple(dict.fromkeys(admins)))
        if self.mail_backend not in MAIL_BACKENDS:
            raise SettingsError("MAIL_BACKEND 는 resend, log, none 가운데 하나")
        if self.mail_backend == "resend" and not (self.resend_api_key or "").strip():
            raise SettingsError("RESEND_API_KEY 가 없음 (메일 발송에 필요)")
        if self.mail_backend == "log" and host not in LOOPBACK_NAMES:
            raise SettingsError("MAIL_BACKEND=log 는 PUBLIC_ORIGIN 이 localhost·127.0.0.1 일 때만 (링크·코드가 로그에 남음)")
        if self.trusted_ip_header is not None:
            h = self.trusted_ip_header.strip().lower()
            if not _HEADER_NAME.match(h) or h in ("host", "cookie", "authorization"):
                raise SettingsError("TRUSTED_IP_HEADER 는 머리글 이름이어야 함 (예: cf-connecting-ip)")
            if not is_loopback_host(host) and h != PUBLIC_IP_HEADER:  # T-53
                raise SettingsError(f"PUBLIC_ORIGIN 이 공개 주소이면 TRUSTED_IP_HEADER 는 {PUBLIC_IP_HEADER} 만 쓸 수 있음 "
                                    "(Cloudflare Tunnel 이 언제나 덮어쓰는 머리글; x-forwarded-for 등은 클라이언트가 "
                                    "보낸 값이 섞일 수 있음)")
            object.__setattr__(self, "trusted_ip_header", h)
        if bool(self.turnstile_site_key) != bool(self.turnstile_secret):
            raise SettingsError("TURNSTILE_SITE_KEY 와 TURNSTILE_SECRET 은 함께 설정 (또는 둘 다 비움)")
        if not is_loopback_host(host):  # T-52: 공개 주소면 둘 다 반드시
            if self.trusted_ip_header is None:
                raise SettingsError("PUBLIC_ORIGIN 이 공개 주소인데 TRUSTED_IP_HEADER 가 없음 — 터널을 거친 모든 요청이 "
                                    "127.0.0.1 로 보여 한 사람이 모두의 로그인을 막을 수 있음 (Cloudflare Tunnel 이면 "
                                    "TRUSTED_IP_HEADER=cf-connecting-ip)")
            if not self.turnstile_secret:
                # 운영자 결정 (시험 기간): ALLOW_NO_TURNSTILE=1 이고 초대 방식일 때만 Turnstile 없이 시작한다. 그러면 사람
                # 확인이 없으므로 (1) 코드·재설정 메일의 익명 몫을 누구나 비울 수 있고 (2) 비밀번호 실패 물러서기가
                # "Turnstile 요구" 대신 "거부" 가 되어 남의 주소로 틀린 비밀번호를 보내 그 계정 로그인을 막을 수 있다.
                if not (self.allow_no_turnstile and self.signup_mode == "invite"):
                    raise SettingsError(
                        "PUBLIC_ORIGIN 이 공개 주소인데 Turnstile 키가 없음 — TURNSTILE_SITE_KEY 와 TURNSTILE_SECRET 을 넣거나 "
                        "(Cloudflare 대시보드 → Turnstile), 시험 기간에 한해 SIGNUP_MODE=invite 와 ALLOW_NO_TURNSTILE=1 을 "
                        "함께 설정 (사람 확인 없이 여는 위험은 docs/accounts.md)")
            problem = db_volume_problem(self.site_db_volume)  # T-56 (N7)
            if problem is not None:
                raise SettingsError(problem)
        for name in ("mail_signup_day", "mail_auth_day", "mail_signup_per_client_day", "mail_auth_per_client_day",
                     "mail_address_day", "mail_auth_address_day", "mail_signup_per_48_day", "mail_auth_per_48_day",
                     "requests_per_minute", "auth_per_minute",
                     "requests_per_minute_48", "auth_per_minute_48", "pending_per_client_day", "pending_per_48_day",
                     "client_inflight", "user_inflight", "auth_client_inflight", "auth_body_bytes", "max_sessions",
                     "client_waiters", "user_waiters", "global_waiters", "global_inflight", "mail_auth_rcpt_net_day",
                     "user_downloads",
                     "known_device_mail_day", "mail_auth_known_day", "mail_auth_anonymous_day",
                     "password_unknown_day", "mail_notice_day",
                     "max_users", "max_pending", "heavy_memory_mb",
                     "site_storage_bytes", "site_min_free_bytes", "max_queue", "session_idle_s", "session_absolute_s", "reauth_s",
                     "unverified_purge_s", "new_account_s", "new_stored_bytes", "new_storage_s", "heavy_per_user", "heavy_global", "auth_inflight",
                     "hash_concurrency", "hash_queue"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, int) or v < 1:
                raise SettingsError(f"{name} 는 1 이상의 정수여야 함")
        if self.signup_mode not in ("open", "invite"):
            raise SettingsError("SIGNUP_MODE 는 open 또는 invite")
        check_mail_budget(self)
        v = self.mail_admin_reserve
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v < self.mail_auth_day:
            raise SettingsError("MAIL_AUTH_ADMIN_RESERVE 는 0 이상, MAIL_AUTH_DAY 보다 작은 정수")
        shares = self.mail_auth_known_day + self.mail_auth_anonymous_day + self.mail_admin_reserve + self.mail_notice_day
        if shares > self.mail_auth_day:  # T-55 (F3b·F7): 몫은 단단함 — 합이 인증 예산을 넘지 않아야 함 (T-56: + 알림 몫)
            raise SettingsError(f"MAIL_AUTH_KNOWN_DAY + MAIL_AUTH_ANONYMOUS_DAY + MAIL_AUTH_ADMIN_RESERVE + MAIL_NOTICE_DAY "
                                f"({shares}) 가 "
                                f"MAIL_AUTH_DAY ({self.mail_auth_day}) 보다 큼")
        if self.mail_auth_per_48_day >= self.mail_auth_anonymous_day:
            raise SettingsError("MAIL_AUTH_PER_48_DAY 는 MAIL_AUTH_ANONYMOUS_DAY 보다 한참 작아야 함 (한 곳에서 익명 몫을 "
                                "다 쓰지 못하게)")
        for name in ("auth_body_s", "body_s_per_mib", "body_min_s", "login_wait_s", "heavy_cooldown_s",
                     "inflight_wait_s", "json_send_s", "download_send_s"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0.1 <= v <= 600:
                raise SettingsError(f"{name} 는 0.1~600 초")
        for name in ("job_timeout_analysis_s", "job_timeout_ingest_s", "heavy_timeout_s"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 1 <= v <= 3600:
                raise SettingsError(f"{name.upper()} 는 1~3600 초")
        for name in ("auth_floor_s",):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 10:
                raise SettingsError(f"{name} 는 0~10 초")
        for name in ("heavy_wait_s",):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 60:
                raise SettingsError(f"{name} 는 0~60 초")
        for name in ("heavy_budget_s", "heavy_budget_window_s"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 1 <= v <= 86400:
                raise SettingsError(f"{name.upper()} 는 1~86400 초")
        if not isinstance(self.new_quotas, dict) or any(
                k not in NEW_ACCOUNT_QUOTA_NAMES or isinstance(v, bool) or not isinstance(v, int) or v < 1
                for k, v in self.new_quotas.items()):
            raise SettingsError("새 계정 한도(QUOTA_NEW_*)는 1 이상의 정수")
        if not isinstance(self.quotas, Quotas):
            raise SettingsError("quotas 는 Quotas 여야 함")

    @property
    def public_host(self) -> str:
        return self._public_host  # type: ignore[attr-defined]

    @property
    def public_hosts(self) -> frozenset[str]:
        """Host 머리글로 받는 공개 호스트 값 (포트 없음·기본 포트)."""
        return self._public_hosts  # type: ignore[attr-defined]

    @property
    def turnstile_enabled(self) -> bool:
        return bool(self.turnstile_secret)

    @classmethod
    def from_env(cls, environ=None) -> "AccountSettings":
        env = os.environ if environ is None else environ

        def get(name: str) -> str | None:
            v = env.get(ENV_PREFIX + name)
            return v.strip() if isinstance(v, str) and v.strip() else None

        def get_int(name: str, default: int) -> int:
            v = get(name)
            if v is None:
                return default
            try:
                return int(v)
            except ValueError:
                raise SettingsError(f"{name} 는 정수여야 함") from None

        missing = [n for n in ("PUBLIC_ORIGIN", "SESSION_PEPPER", "MAIL_FROM") if get(n) is None]
        backend = (get("MAIL_BACKEND") or "resend").lower()
        if backend == "resend" and get("RESEND_API_KEY") is None:
            missing.append("RESEND_API_KEY")
        if backend == "resend" and get("MAIL_PROVIDER_DAY") is None:  # T-54 (N5)
            missing.append("MAIL_PROVIDER_DAY")
        if missing:
            raise SettingsError("계정 모드(ACCESS=accounts)에 필요한 설정이 없음: " + ", ".join(missing)
                                + " (.env.example, docs/accounts.md)")
        quotas = Quotas(**{n: get_int("QUOTA_" + n.upper(), getattr(Quotas, n)) for n in QUOTA_NAMES})
        new_quotas = {n: get_int("QUOTA_NEW_" + n.upper(), DEFAULT_NEW_QUOTAS[n]) for n in NEW_ACCOUNT_QUOTA_NAMES}
        timeouts = {}
        for n in ("JOB_TIMEOUT_ANALYSIS_S", "JOB_TIMEOUT_INGEST_S", "HEAVY_TIMEOUT_S", "HEAVY_COOLDOWN_S",
                  "HEAVY_WAIT_S", "HEAVY_BUDGET_S", "HEAVY_BUDGET_WINDOW_S"):
            v = get(n)
            if v is not None:
                try:
                    timeouts[n.lower()] = float(v)
                except ValueError:
                    raise SettingsError(f"{n} 는 수여야 함") from None
        return cls(public_origin=get("PUBLIC_ORIGIN"), session_pepper=decode_pepper(get("SESSION_PEPPER")),
                   mail_from=get("MAIL_FROM"),
                   admin_emails=tuple(a for a in (get("ADMIN_EMAILS") or "").split(",") if a.strip()),
                   resend_api_key=get("RESEND_API_KEY"), mail_backend=backend,
                   trusted_ip_header=get("TRUSTED_IP_HEADER"),
                   mail_signup_day=get_int("MAIL_SIGNUP_DAY", 30), mail_auth_day=get_int("MAIL_AUTH_DAY", 65),
                   mail_provider_day=get_int("MAIL_PROVIDER_DAY", 0) or None,
                   mail_provider_month=get_int("MAIL_PROVIDER_MONTH", 0) or None,
                   mail_auth_rcpt_net_day=get_int("MAIL_AUTH_PER_ADDRESS_NETWORK_DAY", 5),
                   known_device_mail_day=get_int("MAIL_KNOWN_DEVICE_DAY", 5),
                   client_waiters=get_int("CLIENT_WAITERS", 4), user_waiters=get_int("USER_WAITERS", 4),
                   global_waiters=get_int("GLOBAL_WAITERS", 32), global_inflight=get_int("GLOBAL_INFLIGHT", 150),
                   user_downloads=get_int("USER_DOWNLOADS", 2),
                   signup_mode=(get("SIGNUP_MODE") or "open").lower(),
                   allow_no_turnstile=(get("ALLOW_NO_TURNSTILE") or "").lower() in ("1", "true", "yes"),
                   mail_signup_per_client_day=get_int("MAIL_SIGNUP_PER_CLIENT_DAY", 5),
                   turnstile_site_key=get("TURNSTILE_SITE_KEY"), turnstile_secret=get("TURNSTILE_SECRET"),
                   quotas=quotas, new_quotas=new_quotas, new_account_s=get_int("NEW_ACCOUNT_HOURS", 24) * 3600,
                   new_stored_bytes=get_int("QUOTA_NEW_STORED_BYTES", 50 * 1024 * 1024),
                   new_storage_s=get_int("NEW_STORAGE_DAYS", 7) * 86400,
                   max_users=get_int("SITE_MAX_USERS", 500), max_pending=get_int("SITE_MAX_PENDING", 200),
                   site_storage_bytes=get_int("SITE_STORAGE_BYTES", 0) or get_int("SITE_MAX_STORED_GB", 20) * 1024 ** 3,
                   site_min_free_bytes=get_int("SITE_MIN_FREE_GB", 5) * 1024 ** 3,
                   site_db_volume=get("SITE_DB_VOLUME"),
                   spool_dir=get("SPOOL_DIR") or default_spool_dir(env.get(KEYSTORE_ENV)),
                   max_queue=get_int("SITE_MAX_QUEUE", 3000),
                   heavy_per_user=get_int("HEAVY_PER_USER", 1),
                   heavy_global=get_int("HEAVY_GLOBAL", default_heavy_global()),
                   heavy_memory_mb=get_int("HEAVY_MEMORY_MB", 1024),
                   auth_inflight=get_int("AUTH_INFLIGHT", 32), hash_concurrency=get_int("HASH_CONCURRENCY", 2),
                   mail_address_day=get_int("MAIL_SIGNUP_PER_ADDRESS_DAY", 3),
                   mail_auth_address_day=get_int("MAIL_AUTH_PER_ADDRESS_DAY", 15),
                   mail_auth_per_client_day=get_int("MAIL_AUTH_PER_CLIENT_DAY", 6),
                   mail_auth_known_day=get_int("MAIL_AUTH_KNOWN_DAY", 25),
                   mail_auth_anonymous_day=get_int("MAIL_AUTH_ANONYMOUS_DAY", 25),
                   mail_notice_day=get_int("MAIL_NOTICE_DAY", 5),
                   password_unknown_day=get_int("PASSWORD_UNKNOWN_DEVICE_DAY", 50),
                   mail_admin_reserve=get_int("MAIL_AUTH_ADMIN_RESERVE", 10),
                   mail_signup_per_48_day=get_int("MAIL_SIGNUP_PER_48_DAY", 15),
                   mail_auth_per_48_day=get_int("MAIL_AUTH_PER_48_DAY", 6),
                   pending_per_client_day=get_int("SIGNUP_PENDING_PER_CLIENT_DAY", 3),
                   pending_per_48_day=get_int("SIGNUP_PENDING_PER_48_DAY", 10),
                   client_inflight=get_int("CLIENT_INFLIGHT", 16), user_inflight=get_int("USER_INFLIGHT", 8),
                   auth_client_inflight=get_int("AUTH_CLIENT_INFLIGHT", 4),
                   max_sessions=get_int("SESSION_MAX_PER_USER", 20),
                   **timeouts)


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
    accounts: AccountSettings | None = None  # T-50: access == "accounts" 일 때만 (그때는 꼭 필요)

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
            raise SettingsError(f"{ACCESS_ENV} 는 launch, local, accounts 중 하나여야 함")
        if self.access == ACCOUNTS:
            if not isinstance(self.accounts, AccountSettings):
                raise SettingsError("계정 모드(ACCESS=accounts)에는 계정 설정이 필요함")
            if self.dev or self.fixed_token:
                raise SettingsError("계정 모드에서는 개발 모드(ANALYSIS03_DEV)·고정 토큰을 쓸 수 없음")
            if self.cors_origins:
                raise SettingsError("계정 모드에서는 교차 출처(ANALYSIS03_DEV_ORIGINS)를 쓸 수 없음")
            object.__setattr__(self, "max_upload_bytes", min(self.max_upload_bytes, self.accounts.quotas.upload_bytes))
        elif self.accounts is not None:
            raise SettingsError("계정 설정은 ACCESS=accounts 에서만")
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
    def accounts_mode(self) -> bool:
        return self.access == ACCOUNTS

    @property
    def local_hosts(self) -> frozenset[str]:
        return frozenset({f"127.0.0.1:{self.port}", f"localhost:{self.port}"})

    @property
    def allowed_hosts(self) -> frozenset[str]:
        """Host 머리글 허용 목록: 로컬 호스트 (+ 계정 모드에서는 PUBLIC_ORIGIN 의 호스트)."""
        if self.accounts is not None:
            return self.local_hosts | self.accounts.public_hosts
        return self.local_hosts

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
        if kwargs["access"] == ACCOUNTS and "accounts" not in overrides:
            kwargs["accounts"] = AccountSettings.from_env()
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
