"""SQL 마이그레이션 적용.

- 파일: ``store/migrations/NNNN_이름.sql`` (번호 순으로 적용).
- 한 번의 ``migrate`` 호출은 트랜잭션 하나다. 중간에 실패하면 아무것도 남지 않는다.
- 적용한 파일은 ``schema_migrations(version, name, checksum, applied_at)`` 에 기록한다.
  다시 실행하면 아무 일도 하지 않는다. 이미 적용된 파일의 체크섬이 바뀌었으면
  MigrationError (다시 적용하지 않는다).
- 체크섬은 줄바꿈을 LF 로 통일한 파일 바이트의 SHA-256 이다 (Windows checkout 의 CRLF 대비).
- 트랜잭션 수준 권고 잠금(advisory lock)으로 같은 스키마를 두 프로세스가 동시에
  마이그레이션하지 못하게 한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

import psycopg

from store.canonical import sha256_hex
from store.errors import MigrationError

# 권고 잠금의 첫 번째 키 (이 패키지 고유 상수). 두 번째 키는 현재 스키마 이름의 해시.
_LOCK_CLASS = 0x0A03_0001

_FILE_RE = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version    integer     PRIMARY KEY,
    name       text        NOT NULL,
    checksum   text        NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now()
)
"""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str
    checksum: str


def _normalize(text: str) -> str:
    return text.replace("\r\n", "\n")


def load_migrations(directory: Path | None = None) -> list[Migration]:
    """마이그레이션 파일 목록 (번호 순). 번호가 겹치거나 비어 있으면 MigrationError."""
    if directory is None:
        root = resources.files("store").joinpath("migrations")
        entries = [(p.name, p.read_bytes()) for p in root.iterdir() if p.name.endswith(".sql")]
    else:
        entries = [(p.name, p.read_bytes()) for p in Path(directory).iterdir() if p.name.endswith(".sql")]
    out: list[Migration] = []
    seen: set[int] = set()
    for name, raw in sorted(entries):
        m = _FILE_RE.match(name)
        if m is None:
            raise MigrationError(f"마이그레이션 파일 이름 형식이 잘못됨: {name}")
        version = int(m.group(1))
        if version in seen:
            raise MigrationError(f"마이그레이션 번호가 겹침: {version}")
        seen.add(version)
        text = _normalize(raw.decode("utf-8"))
        out.append(Migration(version, name, text, sha256_hex(text.encode("utf-8"))))
    if not out:
        raise MigrationError("마이그레이션 파일이 없음")
    return out


def migrate(
    conn: psycopg.Connection,
    schema: str | None = None,
    *,
    migrations_dir: Path | None = None,
) -> list[int]:
    """아직 적용하지 않은 마이그레이션을 적용하고 새로 적용한 버전 목록을 반환한다.

    ``schema`` 를 주면 이 트랜잭션 동안만 search_path 를 그 스키마로 둔다 (스키마는 미리
    만들어 두어야 한다). 주지 않으면 연결의 현재 search_path 를 쓴다.
    """
    migrations = load_migrations(migrations_dir)
    applied_now: list[int] = []
    with conn.transaction():
        with conn.cursor() as cur:
            if schema is not None:
                cur.execute("SELECT set_config('search_path', %s, true)", (schema,))
            cur.execute("SELECT current_schema()")
            row = cur.fetchone()
            if row is None or row[0] is None:
                raise MigrationError("현재 스키마가 없음 (search_path 의 스키마가 존재하지 않음)")
            cur.execute(
                "SELECT pg_advisory_xact_lock(%s, hashtext(current_schema()))",
                (_LOCK_CLASS,),
            )
            cur.execute(_CREATE_TABLE)
            cur.execute("SELECT version, checksum FROM schema_migrations ORDER BY version")
            applied = {int(v): c for v, c in cur.fetchall()}

            known = {m.version for m in migrations}
            unknown = sorted(set(applied) - known)
            if unknown:
                raise MigrationError(f"파일이 없는 마이그레이션이 적용되어 있음: {unknown}")
            for m in migrations:
                if m.version in applied:
                    if applied[m.version] != m.checksum:
                        raise MigrationError(
                            f"적용된 마이그레이션 {m.name} 의 체크섬이 바뀜 (다시 적용하지 않음)"
                        )
                    continue
                if applied and m.version < max(applied):
                    raise MigrationError(
                        f"마이그레이션 {m.name} 이 이미 적용된 더 높은 번호보다 앞에 있음"
                    )
                cur.execute(m.sql)
                cur.execute(
                    "INSERT INTO schema_migrations (version, name, checksum) VALUES (%s, %s, %s)",
                    (m.version, m.name, m.checksum),
                )
                applied[m.version] = m.checksum
                applied_now.append(m.version)
    return applied_now
