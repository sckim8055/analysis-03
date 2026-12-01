"""analysis-03 데이터베이스 백업 (T-32): ``uv run python tools/backup.py --out <폴더> [--keys-out <다른 폴더>]``

- 연결 정보는 환경 변수 ``ANALYSIS03_DSN`` 에서만 읽는다. ``pg_dump`` 에는 연결 정보를 명령줄이 아니라 libpq 환경
  변수(PGHOST, PGPORT, PGUSER, PGDATABASE …)로 넘긴다. 암호는 DSN 에 없으면 libpq 가 PGPASSWORD 또는 pgpass 파일에서
  찾는다 (이 도구는 암호를 명령줄에 넣거나 출력하지 않는다). ``--no-password`` 로 pg_dump 가 암호를 묻지 않게 한다.
- ``pg_dump`` 위치: ``--pg-bin <폴더>`` 또는 환경 변수 ``ANALYSIS03_PG_BIN``, 없으면 PATH. 못 찾으면 안내하고 끝난다.
- 결과: ``<out>/analysis-03-backup-<시각>/db.dump`` (pg_dump custom 형식) 와 ``manifest.json``
  (앱·엔진·스키마 버전, 시각, 표별 행 수, 덤프의 sha256). 행 수와 덤프는 같은 스냅숏(pg_export_snapshot)에서 나온다.
- ``--keys-out <폴더>`` 를 주면 그 폴더에 키 묶음 ``analysis-03-keys-<시각>.json`` 을 따로 쓴다: 키 저장소
  (``ANALYSIS03_KEYSTORE``) 의 프로젝트 키들을 암호(환경 변수 ``ANALYSIS03_BACKUP_PASSPHRASE`` 또는 입력 프롬프트)로
  scrypt + AES-256-GCM 으로 싼 것. 덤프와 같은 폴더(또는 그 안·바깥으로 겹치는 폴더)에는 쓰지 않는다.
  F10: 데이터베이스에 계정 모드의 서버 키 기록(``site_setting.server_key_id``)이 있으면 키 저장소의 서버 키
  (``__server__``; 계정의 이메일·표시 이름을 암호화)도 키 묶음에 넣는다. 서버 키가 없거나 기록과 다르면 키 묶음을
  만들지 않는다 (그 백업으로는 계정을 되살릴 수 없으므로).
- 키 없이는 백업을 되살릴 수 없다: 키 묶음(과 그 암호) 또는 원래 키 저장소가 꼭 있어야 한다 (docs/backup.md).

종료 코드: 0 성공, 2 설정·사용 오류, 3 백업 실패.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

DSN_ENV = "ANALYSIS03_DSN"
PG_BIN_ENV = "ANALYSIS03_PG_BIN"
PASSPHRASE_ENV = "ANALYSIS03_BACKUP_PASSPHRASE"
MANIFEST_FORMAT = "analysis-03.backup.v1"
DUMP_NAME = "db.dump"
MANIFEST_NAME = "manifest.json"

EXIT_OK = 0
EXIT_CONFIG = 2
EXIT_FAILED = 3

# libpq 연결 항목 → 환경 변수 (https://www.postgresql.org/docs/16/libpq-envars.html)
_LIBPQ_ENV = {
    "host": "PGHOST", "hostaddr": "PGHOSTADDR", "port": "PGPORT", "dbname": "PGDATABASE", "user": "PGUSER",
    "password": "PGPASSWORD", "passfile": "PGPASSFILE", "service": "PGSERVICE", "options": "PGOPTIONS",
    "application_name": "PGAPPNAME", "sslmode": "PGSSLMODE", "sslrootcert": "PGSSLROOTCERT", "sslcert": "PGSSLCERT",
    "sslkey": "PGSSLKEY", "sslcrl": "PGSSLCRL", "sslcompression": "PGSSLCOMPRESSION", "requiressl": "PGREQUIRESSL",
    "connect_timeout": "PGCONNECT_TIMEOUT", "channel_binding": "PGCHANNELBINDING", "gssencmode": "PGGSSENCMODE",
    "krbsrvname": "PGKRBSRVNAME", "target_session_attrs": "PGTARGETSESSIONATTRS",
    "client_encoding": "PGCLIENTENCODING", "load_balance_hosts": "PGLOADBALANCEHOSTS",
    "sslcertmode": "PGSSLCERTMODE", "sslnegotiation": "PGSSLNEGOTIATION", "require_auth": "PGREQUIREAUTH",
}


class ToolError(Exception):
    """사용자에게 보여 줄 오류 (한국어, DSN·암호·경로 값 없음). exit_code 로 끝난다."""

    def __init__(self, message: str, exit_code: int = EXIT_FAILED) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def say(message: str) -> None:
    print(message, flush=True)


# ---------------------------------------------------------------------------
# 공용 (restore.py 도 씀)
# ---------------------------------------------------------------------------


def read_dsn(env_var: str = DSN_ENV) -> str:
    dsn = os.environ.get(env_var)
    if not dsn or not dsn.strip():
        raise ToolError(f"환경 변수 {env_var} 가 설정되지 않음 (연결 정보는 환경 변수로만 받음)", EXIT_CONFIG)
    return dsn


def libpq_env(dsn: str) -> dict[str, str]:
    """pg_dump/pg_restore 에 줄 환경 (현재 환경 + DSN 항목을 libpq 환경 변수로)."""
    from psycopg import conninfo

    try:
        parts = conninfo.conninfo_to_dict(dsn)
    except Exception:
        raise ToolError("DSN 형식이 잘못됨", EXIT_CONFIG) from None
    env = dict(os.environ)
    for key, value in parts.items():
        name = _LIBPQ_ENV.get(key)
        if name is None:
            raise ToolError(f"DSN 의 연결 항목 '{key}' 를 pg_dump/pg_restore 에 넘길 수 없음", EXIT_CONFIG)
        if value is not None:
            env[name] = str(value)
    return env


def dsn_dbname(dsn: str) -> str | None:
    from psycopg import conninfo

    return conninfo.conninfo_to_dict(dsn).get("dbname")


def find_pg_tool(name: str, pg_bin: str | None) -> str:
    """pg_dump / pg_restore 실행 파일. --pg-bin, ANALYSIS03_PG_BIN, PATH 순. 없으면 ToolError."""
    folder = pg_bin or os.environ.get(PG_BIN_ENV)
    exe = name + (".exe" if os.name == "nt" else "")
    if folder:
        candidate = Path(folder) / exe
        if candidate.is_file():
            return str(candidate)
        raise ToolError(
            f"{name} 를 찾을 수 없음: --pg-bin (또는 {PG_BIN_ENV}) 로 지정한 폴더에 {exe} 가 없음 — "
            "PostgreSQL 16 의 bin 폴더를 지정", EXIT_CONFIG)
    found = shutil.which(name)
    if found is None:
        raise ToolError(
            f"{name} 를 찾을 수 없음: PATH 에 없음 — --pg-bin <PostgreSQL 16 의 bin 폴더> 또는 {PG_BIN_ENV} 로 지정",
            EXIT_CONFIG)
    return found


def tool_version(exe: str) -> str:
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30, check=False)
    except OSError:
        raise ToolError("PostgreSQL 도구를 실행할 수 없음", EXIT_CONFIG) from None
    return out.stdout.strip()


def tool_major(exe: str) -> int | None:
    """도구의 주 버전 (예: 'pg_dump (PostgreSQL) 16.4' → 16). 읽을 수 없으면 None."""
    m = re.search(r"(\d+)(?:\.\d+)?\s*(?:\(|$)", tool_version(exe).replace("(PostgreSQL)", ""))
    return int(m.group(1)) if m else None


def server_major(dsn: str) -> int:
    import psycopg

    try:
        with psycopg.connect(dsn) as conn:
            return int(conn.info.server_version) // 10000
    except psycopg.Error:
        raise ToolError("데이터베이스에 연결할 수 없음", EXIT_CONFIG) from None


def require_same_major(exe: str, dsn: str, name: str) -> None:
    """도구와 서버의 주 버전이 다르면 덤프·복원이 조용히 어긋날 수 있어 시작 전에 거부한다."""
    tool, server = tool_major(exe), server_major(dsn)
    if tool != server:
        raise ToolError(
            f"{name} 의 주 버전({tool})이 데이터베이스 서버({server})와 다름 — "
            f"--pg-bin 으로 PostgreSQL {server} 의 bin 폴더를 지정", EXIT_CONFIG)


def run_pg(args: list[str], env: dict[str, str], what: str) -> None:
    """도구를 실행한다. 실패하면 stderr 대신 고정 문구 (stderr 에 연결 정보가 들어갈 수 있어서)."""
    try:
        proc = subprocess.run(args, env=env, capture_output=True, text=True, timeout=24 * 3600, check=False)
    except OSError:
        raise ToolError(f"{what} 를 실행할 수 없음") from None
    if proc.returncode != 0:
        hint = ""
        err = proc.stderr or ""
        if "password" in err.lower() or "authentication" in err.lower():
            hint = " (인증 실패: 암호는 PGPASSWORD 또는 pgpass 파일로 설정)"
        elif "could not connect" in err.lower() or "connection" in err.lower():
            hint = " (데이터베이스에 연결할 수 없음)"
        raise ToolError(f"{what} 실패 (종료 코드 {proc.returncode}){hint}")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_passphrase(*, confirm: bool) -> str:
    value = os.environ.get(PASSPHRASE_ENV)
    if value:
        return value
    if not sys.stdin.isatty():
        raise ToolError(f"키 묶음 암호가 없음: 환경 변수 {PASSPHRASE_ENV} 를 설정하거나 터미널에서 실행", EXIT_CONFIG)
    first = getpass.getpass("키 묶음 암호: ")
    if confirm and getpass.getpass("키 묶음 암호 (다시): ") != first:
        raise ToolError("두 번 입력한 암호가 다름", EXIT_CONFIG)
    return first


def _overlaps(a: Path, b: Path) -> bool:
    return a == b or a in b.parents or b in a.parents


def app_versions() -> dict[str, str]:
    import server
    import statcore

    return {"app_version": server.__version__, "engine_version": statcore.__version__}


# ---------------------------------------------------------------------------
# 백업
# ---------------------------------------------------------------------------

_SNAPSHOT_SQL = "SELECT pg_export_snapshot()"
_PROJECT_KEYS_SQL = "SELECT id, key_id FROM project ORDER BY id"
_SERVER_KEY_ID_SQL = "SELECT value FROM site_setting WHERE key = 'server_key_id'"
_SITE_SETTING_TABLE_SQL = "SELECT to_regclass('site_setting') IS NOT NULL"


def recorded_server_key_id(cur) -> str | None:
    """데이터베이스에 기록된 서버 키 id (16진수; 계정 모드를 쓴 적이 없으면 None). restore.py 도 쓴다."""
    cur.execute(_SITE_SETTING_TABLE_SQL)
    if not cur.fetchone()[0]:
        return None
    cur.execute(_SERVER_KEY_ID_SQL)
    row = cur.fetchone()
    return row[0] if row is not None and isinstance(row[0], str) else None


def backup(out: Path, keys_out: Path | None, pg_bin: str | None, dsn_env: str = DSN_ENV) -> dict:
    import store
    from store.keybundle import MIN_PASSPHRASE_LEN

    dsn = read_dsn(dsn_env)
    pg_dump = find_pg_tool("pg_dump", pg_bin)
    require_same_major(pg_dump, dsn, "pg_dump")
    out = Path(out).expanduser().resolve()
    keys_dir = None if keys_out is None else Path(keys_out).expanduser().resolve()
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    target = out / f"analysis-03-backup-{stamp}"
    if keys_dir is not None and (_overlaps(keys_dir, out) or _overlaps(keys_dir, target)):
        raise ToolError("키 묶음을 덤프와 같은 폴더(또는 그 안·바깥 폴더)에 쓰지 않음: --keys-out 에 다른 폴더를 지정",
                        EXIT_CONFIG)
    keystore = None
    passphrase = None
    if keys_dir is not None:
        try:
            keystore = store.keystore_from_env()
        except store.KeyStoreUnavailable as exc:
            raise ToolError(f"키 저장소를 쓸 수 없음: {exc}", EXIT_CONFIG) from None
        passphrase = read_passphrase(confirm=True)
        if len(passphrase) < MIN_PASSPHRASE_LEN:
            raise ToolError(f"키 묶음 암호는 {MIN_PASSPHRASE_LEN}자 이상이어야 함", EXIT_CONFIG)

    out.mkdir(parents=True, exist_ok=True)
    target.mkdir(mode=0o700)
    try:
        return _backup_into(target, keys_dir, stamp, dsn, pg_dump, keystore, passphrase)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)  # 반쯤 만든 백업 폴더를 남기지 않는다
        raise


def _backup_into(target: Path, keys_dir: Path | None, stamp: str, dsn: str, pg_dump: str, keystore,
                 passphrase: str | None) -> dict:
    import psycopg

    import store
    from store.crypto import key_id_of
    from store.integrity import schema_version, table_counts
    from store.keybundle import wrap_keys
    from store.keystore import SERVER_KEY_NAME

    dump_path = target / DUMP_NAME
    try:
        conn = psycopg.connect(dsn)
    except psycopg.Error:
        raise ToolError("데이터베이스에 연결할 수 없음 (DSN 과 서버 상태를 확인)") from None
    try:
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute(_SNAPSHOT_SQL)
            snapshot_id = cur.fetchone()[0]
            counts, unknown = table_counts(cur)
            if "project" not in counts:
                raise ToolError("analysis-03 스키마가 아님 (project 표 없음)")
            version = schema_version(cur)
            cur.execute(_PROJECT_KEYS_SQL)
            projects = cur.fetchall()
            server_key_id = recorded_server_key_id(cur)
        keys: dict[uuid.UUID, bytes] = {}
        server_key: bytes | None = None
        if keystore is not None:
            missing = []
            for pid, kid in projects:
                if kid is None:
                    missing.append(str(pid))
                    continue
                try:
                    raw = keystore.get(pid)
                except store.KeyUnavailable:
                    missing.append(str(pid))
                    continue
                if key_id_of(raw) != bytes(kid):
                    missing.append(str(pid))
                    continue
                keys[pid] = raw
            if missing:
                raise ToolError("키 저장소에 키가 없거나 맞지 않는 프로젝트가 있어 키 묶음을 만들지 않음: "
                                + ", ".join(missing))
            if server_key_id is not None:  # F10: 계정 모드의 서버 키 (__server__)
                try:
                    server_key = keystore.get(SERVER_KEY_NAME)
                except store.KeyUnavailable:
                    server_key = None
                if server_key is None or key_id_of(server_key).hex() != server_key_id:
                    raise ToolError("키 저장소에 계정 모드의 서버 키(__server__)가 없거나 데이터베이스의 기록과 맞지 않아 "
                                    "키 묶음을 만들지 않음 (이 키 없이는 계정을 되살릴 수 없음)")
        env = libpq_env(dsn)
        run_pg([pg_dump, "--format=custom", "--no-password", f"--snapshot={snapshot_id}",
                f"--file={dump_path}"], env, "pg_dump")
    finally:
        conn.rollback()
        conn.close()

    dump_sha = sha256_file(dump_path)
    manifest = {
        "format": MANIFEST_FORMAT,
        "created_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        **app_versions(),
        "schema_version": version,
        "pg_dump_version": tool_version(pg_dump),
        "dump": {"file": DUMP_NAME, "format": "custom", "sha256": dump_sha, "size_bytes": dump_path.stat().st_size},
        "row_counts": counts,
        "unknown_tables": unknown,
        "projects": len(projects),
        "key_bundle": None,
        "server_key_recorded": server_key_id is not None,
    }
    bundle_path = None
    if keystore is not None:
        keys_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        bundle_path = keys_dir / f"analysis-03-keys-{stamp}.json"
        data = wrap_keys(keys, passphrase, dump_sha256=dump_sha, server_key=server_key)
        fd = os.open(bundle_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        manifest["key_bundle"] = {"file": bundle_path.name, "sha256": hashlib.sha256(data).hexdigest(),
                                  "project_count": len(keys), "server_key": server_key is not None}
    (target / MANIFEST_NAME).write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                                        encoding="utf-8")
    return {"backup_dir": target, "manifest": manifest, "key_bundle": bundle_path}


def main(argv: list[str] | None = None) -> int:
    from store.envfile import load_env_file

    load_env_file()  # 저장소 폴더의 .env (있을 때만; 셸에서 준 값이 우선)
    parser = argparse.ArgumentParser(description="analysis-03 데이터베이스 백업 (pg_dump + manifest + 키 묶음)")
    parser.add_argument("--out", required=True, help="백업 폴더를 만들 상위 폴더")
    parser.add_argument("--keys-out", help="키 묶음을 쓸 폴더 (덤프와 다른 폴더; 주지 않으면 키를 내보내지 않음)")
    parser.add_argument("--pg-bin", help=f"pg_dump 가 있는 폴더 (기본: {PG_BIN_ENV}, 그다음 PATH)")
    args = parser.parse_args(argv)
    try:
        res = backup(Path(args.out), None if args.keys_out is None else Path(args.keys_out), args.pg_bin)
    except ToolError as exc:
        print(f"백업 실패: {exc}", file=sys.stderr, flush=True)
        return exc.exit_code
    m = res["manifest"]
    say(f"백업 완료: {res['backup_dir'].name} (프로젝트 {m['projects']}개, 덤프 sha256 {m['dump']['sha256']})")
    if res["key_bundle"] is None:
        say("주의: 키 묶음을 만들지 않았음 (--keys-out). 이 백업은 지금 키 저장소의 키가 있어야만 되살릴 수 있음.")
        if m["server_key_recorded"]:
            say("주의: 계정 모드의 서버 키(__server__)도 키 묶음에 없음 — 다른 PC 로 복원하면 계정을 쓸 수 없음.")
    else:
        say(f"키 묶음: {res['key_bundle'].name} (덤프와 다른 곳에 보관하고 암호를 잊지 말 것 — 키를 잃으면 자료도 잃음)")
        if m["key_bundle"]["server_key"]:
            say("키 묶음에 계정 모드의 서버 키(__server__)도 들어 있음.")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
