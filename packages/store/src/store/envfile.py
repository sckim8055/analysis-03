"""`.env` 파일 읽기 (다른 프로젝트와 같은 형식: 한 줄에 ``이름=값``, ``#`` 줄은 설명, 값은 큰따옴표로 감쌀 수 있음).

- 파일은 **저장소 루트**(루트 ``pyproject.toml`` — ``[tool.uv.workspace]`` 가 있는 것 — 이 든 폴더)의 ``.env`` 만 쓴다
  (T-52). 현재 폴더에서 위로 올라가며 저장소 루트를 찾고, 루트를 찾으면 그 위로는 올라가지 않는다. 루트를 찾지 못하면
  ``.env`` 를 읽지 않는다 (사용자 폴더·드라이브 루트의 낯선 ``.env`` 를 주워 쓰지 않게).
- 이미 환경 변수로 설정된 이름은 덮어쓰지 않는다 (셸에서 준 값이 우선).
- 공통 이름을 이 프로그램의 이름으로 옮긴다. 옮기는 것은 **파일에 적힌 값만**이다
  (컴퓨터 전체에 ``PORT`` 같은 흔한 이름이 설정되어 있어도 그것을 주워 쓰지 않는다).
- 값은 어디에도 출력·기록하지 않는다. 돌려주는 것은 읽은 **이름 목록**뿐이다.
"""

from __future__ import annotations

import os
from pathlib import Path

ENV_FILE_NAME = ".env"

# 공통 이름 → 이 프로그램의 환경 변수 (ANALYSIS03_* 를 직접 써도 된다; 둘 다 있으면 ANALYSIS03_* 가 우선)
ALIASES = {
    "DATABASE_URL": "ANALYSIS03_DSN",
    "PORT": "ANALYSIS03_PORT",
    "PG_BIN": "ANALYSIS03_PG_BIN",
    "KEYSTORE": "ANALYSIS03_KEYSTORE",
    "BACKUP_PASSPHRASE": "ANALYSIS03_BACKUP_PASSPHRASE",
    "WEB_DIST": "ANALYSIS03_WEB_DIST",
    "ACCESS": "ANALYSIS03_ACCESS",
}
# T-50: 계정 모드 설정 (server.settings.AccountSettings). 파일의 ``이름`` → ``ANALYSIS03_이름``.
ACCOUNT_NAMES = (
    "PUBLIC_ORIGIN", "TRUSTED_IP_HEADER", "SESSION_PEPPER", "RESEND_API_KEY", "MAIL_FROM", "ADMIN_EMAILS",
    "MAIL_SIGNUP_DAY", "MAIL_AUTH_DAY", "MAIL_SIGNUP_PER_CLIENT_DAY", "MAIL_BACKEND", "TURNSTILE_SITE_KEY", "TURNSTILE_SECRET", "JOB_TIMEOUT_ANALYSIS_S",
    "JOB_TIMEOUT_INGEST_S", "SITE_MAX_USERS", "SITE_MAX_PENDING", "SITE_STORAGE_BYTES", "SITE_MAX_QUEUE",
    "HEAVY_PER_USER", "HEAVY_GLOBAL", "HEAVY_TIMEOUT_S", "AUTH_INFLIGHT", "HASH_CONCURRENCY",
    "QUOTA_INGEST_QUEUED", "QUOTA_NEW_PROJECTS", "QUOTA_NEW_JOBS_ACTIVE", "QUOTA_NEW_JOBS_PER_DAY", "NEW_ACCOUNT_HOURS",
    "QUOTA_PROJECTS", "QUOTA_UPLOAD_BYTES", "QUOTA_UPLOAD_CELLS", "QUOTA_UPLOAD_ROWS", "QUOTA_STORED_BYTES",
    "QUOTA_JOBS_ACTIVE", "QUOTA_JOBS_RUNNING", "QUOTA_JOBS_PER_DAY", "QUOTA_BOOTSTRAP", "QUOTA_EXPORTS_PER_HOUR",
)
ALIASES.update({name: "ANALYSIS03_" + name for name in ACCOUNT_NAMES})


class EnvFileError(ValueError):
    """`.env` 형식 오류. 메시지에는 줄 번호만 있고 값은 없다."""


def parse_env_text(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for lineno, raw in enumerate(text.lstrip("﻿").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, value = line.partition("=")
        name = name.strip()
        if not sep or not name or not all((c.isascii() and c.isalnum()) or c == "_" for c in name) or name[0].isdigit():
            raise EnvFileError(f".env {lineno}번째 줄: '이름=값' 형식이 아님")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[name] = value
    return out


ROOT_MARKER = "[tool.uv.workspace]"


def is_repo_root(folder: Path) -> bool:
    """루트 ``pyproject.toml`` (``[tool.uv.workspace]`` 가 있는 것) 이 든 폴더인지."""
    project = folder / "pyproject.toml"
    try:
        return project.is_file() and ROOT_MARKER in project.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False


def find_repo_root(start: str | os.PathLike | None = None) -> Path | None:
    here = (Path(start) if start is not None else Path.cwd()).resolve()
    for folder in (here, *here.parents):
        if is_repo_root(folder):
            return folder
    return None


def find_env_file(start: str | os.PathLike | None = None) -> Path | None:
    """저장소 루트의 ``.env`` (없으면 None). 루트 위 폴더는 보지 않는다 (T-52)."""
    root = find_repo_root(start)
    if root is None:
        return None
    candidate = root / ENV_FILE_NAME
    return candidate if candidate.is_file() else None


def load_env_file(path: str | os.PathLike | None = None, *, environ: dict | None = None) -> list[str]:
    """`.env` 를 읽어 환경에 넣고, 새로 넣은 이름 목록을 돌려준다 (값은 돌려주지 않는다)."""
    env = os.environ if environ is None else environ
    file = Path(path) if path is not None else find_env_file()
    if file is None or not file.is_file():
        return []
    values = parse_env_text(file.read_text(encoding="utf-8"))
    applied: list[str] = []
    for name, value in values.items():
        if value == "":
            continue
        # 목록에 없는 이름도 ``ANALYSIS03_이름`` 으로 옮긴다 — 설정이 늘 때 ACCOUNT_NAMES 에 빠뜨리면 .env 의 값이 소리 없이
        # 무시되던 문제 (SIGNUP_MODE·MAIL_PROVIDER_DAY·SITE_DB_VOLUME 등). 이미 ANALYSIS03_ 로 시작하면 그대로.
        target = ALIASES.get(name) or (name if name.startswith("ANALYSIS03_") else "ANALYSIS03_" + name)
        if target in values and target != name and values[target] != "":
            continue  # 파일에 ANALYSIS03_* 가 직접 있으면 그쪽이 우선
        if name not in ALIASES and not name.startswith("ANALYSIS03_"):
            if name not in env:
                env[name] = value  # 예전 동작 그대로: 목록에 없는 이름은 그 이름으로 두고 (돌려주는 목록에도 이 이름)
                applied.append(name)
            env.setdefault(target, value)  # … ANALYSIS03_ 를 붙인 이름으로도 둔다
            continue
        if target not in env:
            env[target] = value
            applied.append(target)
    return applied
