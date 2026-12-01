"""analysis-03 데이터베이스 복원 (T-32):
``uv run python tools/restore.py --backup <백업 폴더> [--keys <키 묶음 파일>]``

순서
1. manifest 를 읽고 덤프의 sha256·크기를 대조한다 (다르면 아무것도 하지 않고 끝남).
2. ``--keys`` 를 주면 키 묶음을 암호(``ANALYSIS03_BACKUP_PASSPHRASE`` 또는 입력 프롬프트)로 푼다. 암호가 틀리거나
   키 묶음이 이 덤프의 것이 아니면 아무것도 하지 않고 끝난다.
3. 대상 데이터베이스(``ANALYSIS03_DSN``; DSN 에 dbname 이 있어야 함)가 비어 있는지 확인한다 (사용자 표·시퀀스·뷰가
   하나라도 있으면 거부).
4. ``pg_restore --single-transaction --exit-on-error --no-owner --no-privileges`` 로 복원한다 (연결 정보는 libpq 환경
   변수로; 암호는 PGPASSWORD/pgpass).
5. 키 묶음의 키를 키 저장소(``ANALYSIS03_KEYSTORE``)에 넣는다 (같은 키가 이미 있으면 그대로, 다른 키가 있으면 거부).
   F10: 키 묶음에 계정 모드의 서버 키(``__server__``)가 있으면 데이터베이스의 기록(``site_setting.server_key_id``)과
   맞는지 확인하고 함께 넣는다.
6. 마이그레이션과 평문 행 암호화 단계를 돌린다 (옛 버전 덤프 대비; 최신이면 아무 일도 없음).
7. 무결성 검사: 모든 업로드·스냅숏·분석 실행·문서·변경 기록·작업과 계정(``app_user``; 서버 키로)을 복호화하고
   해시를 검증하며, 표별 행 수를 manifest 와 대조한다.

종료 코드: 0 성공, 2 설정·사용 오류, 3 복원 전 검사 실패 (해시·암호·대상이 비어 있지 않음), 4 복원 후 무결성
검사 실패 (예: 키 묶음 없이 키 저장소에도 키가 없음 — 키 없이는 자료를 되살릴 수 없음).
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from backup import (  # noqa: E402
    DSN_ENV,
    EXIT_CONFIG,
    EXIT_OK,
    MANIFEST_FORMAT,
    MANIFEST_NAME,
    ToolError,
    recorded_server_key_id,
    dsn_dbname,
    find_pg_tool,
    libpq_env,
    read_dsn,
    read_passphrase,
    require_same_major,
    run_pg,
    say,
    sha256_file,
)

EXIT_PRECHECK = 3
EXIT_INTEGRITY = 4

_NON_EMPTY_SQL = """
SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
  AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg_toast%'
  AND n.nspname NOT LIKE 'pg_temp%'
"""
_PROJECT_KEYS_SQL = "SELECT id, key_id FROM project ORDER BY id"


def _load_manifest(backup_dir: Path) -> dict:
    path = backup_dir / MANIFEST_NAME
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ToolError("manifest.json 을 읽을 수 없음", EXIT_PRECHECK) from None
    if not isinstance(manifest, dict) or manifest.get("format") != MANIFEST_FORMAT:
        raise ToolError("manifest 형식이 아님", EXIT_PRECHECK)
    return manifest


def _check_dump(backup_dir: Path, manifest: dict) -> Path:
    dump = manifest.get("dump") or {}
    name = dump.get("file")
    if not isinstance(name, str) or Path(name).name != name or name in ("", ".", ".."):
        raise ToolError("manifest 의 덤프 파일 이름이 잘못됨", EXIT_PRECHECK)
    path = backup_dir / name
    if not path.is_file():
        raise ToolError("덤프 파일이 없음", EXIT_PRECHECK)
    if path.stat().st_size != dump.get("size_bytes") or sha256_file(path) != dump.get("sha256"):
        raise ToolError("덤프의 sha256·크기가 manifest 와 다름 (바뀌었거나 손상된 백업) — 복원하지 않음", EXIT_PRECHECK)
    return path


def _load_keys(keys_file: Path | None, manifest: dict) -> tuple[dict[uuid.UUID, bytes], bytes | None] | None:
    """(프로젝트 키들, 서버 키 또는 None). 키 묶음을 주지 않으면 None."""
    from store.keybundle import KeyBundleError, read_header, unwrap_bundle

    if keys_file is None:
        return None
    try:
        data = Path(keys_file).read_bytes()
    except OSError:
        raise ToolError("키 묶음 파일을 읽을 수 없음", EXIT_PRECHECK) from None
    try:
        header = read_header(data)
        if header.get("dump_sha256") != manifest["dump"]["sha256"]:
            raise ToolError("이 키 묶음은 이 백업의 것이 아님 (덤프 sha256 이 다름)", EXIT_PRECHECK)
        return unwrap_bundle(data, read_passphrase(confirm=False))
    except KeyBundleError as exc:
        raise ToolError(str(exc), EXIT_PRECHECK) from None


def _require_empty(dsn: str) -> None:
    import psycopg

    try:
        with psycopg.connect(dsn) as conn:
            n = conn.execute(_NON_EMPTY_SQL).fetchone()[0]
    except psycopg.Error:
        raise ToolError("대상 데이터베이스에 연결할 수 없음 (DSN 과 서버 상태를 확인)", EXIT_PRECHECK) from None
    if n:
        raise ToolError("대상 데이터베이스가 비어 있지 않음 — 빈 데이터베이스에만 복원함", EXIT_PRECHECK)


def _import_server_key(keystore, server_key: bytes, recorded: str | None) -> str:
    """F10: 서버 키(__server__)를 키 저장소에 넣는다. 반환 "imported" / "already_present" / "not_recorded"."""
    import store
    from store.crypto import key_id_of
    from store.keystore import SERVER_KEY_NAME

    if recorded is None:
        return "not_recorded"  # 계정 모드를 쓴 적이 없는 덤프: 넣지 않는다
    if key_id_of(server_key).hex() != recorded:
        raise ToolError("키 묶음의 서버 키(__server__)가 데이터베이스의 기록과 맞지 않음", EXIT_INTEGRITY)
    try:
        existing = keystore.get(SERVER_KEY_NAME)
    except store.KeyUnavailable:
        existing = None
    if existing is not None:
        if existing != server_key:
            raise ToolError("키 저장소에 다른 서버 키(__server__)가 이미 있음 (덮어쓰지 않음)", EXIT_INTEGRITY)
        return "already_present"
    keystore.create(SERVER_KEY_NAME, server_key)
    return "imported"


def _import_keys(dsn: str, keystore, keys: dict[uuid.UUID, bytes], server_key: bytes | None = None) -> dict:
    import psycopg

    import store
    from store.crypto import key_id_of

    with psycopg.connect(dsn) as conn:
        projects = conn.execute(_PROJECT_KEYS_SQL).fetchall()
        with conn.cursor() as cur:
            recorded = recorded_server_key_id(cur)
    out: dict = {"imported": 0, "already_present": 0, "server_key": None}
    if server_key is not None:
        out["server_key"] = _import_server_key(keystore, server_key, recorded)
    for pid, kid in projects:
        key = keys.get(pid)
        if key is None:
            continue
        if kid is not None and key_id_of(key) != bytes(kid):
            raise ToolError(f"키 묶음의 키가 프로젝트 {pid} 의 key_id 와 맞지 않음", EXIT_INTEGRITY)
        try:
            existing = keystore.get(pid)
        except store.KeyUnavailable:
            existing = None
        if existing is not None:
            if existing != key:
                raise ToolError(f"키 저장소에 프로젝트 {pid} 의 다른 키가 이미 있음 (덮어쓰지 않음)", EXIT_INTEGRITY)
            out["already_present"] += 1
            continue
        keystore.create(pid, key)
        out["imported"] += 1
    return out


def restore(backup_dir: Path, keys_file: Path | None, pg_bin: str | None, dsn_env: str = DSN_ENV) -> dict:
    import psycopg

    import store
    from store.setup import migrate_dsn

    dsn = read_dsn(dsn_env)
    dbname = dsn_dbname(dsn)
    if not dbname:
        raise ToolError("DSN 에 dbname 이 없음 (복원할 데이터베이스를 정해야 함)", EXIT_CONFIG)
    pg_restore = find_pg_tool("pg_restore", pg_bin)
    require_same_major(pg_restore, dsn, "pg_restore")
    try:
        keystore = store.keystore_from_env()
    except store.KeyStoreUnavailable as exc:
        raise ToolError(f"키 저장소를 쓸 수 없음: {exc}", EXIT_CONFIG) from None
    backup_dir = Path(backup_dir).expanduser().resolve()
    manifest = _load_manifest(backup_dir)
    dump = _check_dump(backup_dir, manifest)
    keys = _load_keys(keys_file, manifest)
    _require_empty(dsn)

    run_pg([pg_restore, "--single-transaction", "--exit-on-error", "--no-owner", "--no-privileges",
            "--no-password", f"--dbname={dbname}", str(dump)], libpq_env(dsn), "pg_restore")
    imported = ({"imported": 0, "already_present": 0, "server_key": None} if keys is None
                else _import_keys(dsn, keystore, keys[0], keys[1]))

    try:
        migrate_dsn(dsn)  # SQL 마이그레이션만 (옛 버전 덤프 대비)
        with psycopg.connect(dsn) as conn:
            store.encrypt_existing(conn, keystore)
    except store.KeyUnavailable:
        pass  # 키 없는 프로젝트: 아래 무결성 검사가 모두 보고한다
    except (store.StoreError, psycopg.Error) as exc:
        raise ToolError(f"복원 뒤 마이그레이션 실패: {type(exc).__name__}", EXIT_INTEGRITY) from None

    with store.Store(dsn, keystore=keystore, min_size=1, max_size=2) as st:
        report = store.verify_store(st)
    expected = {k: v for k, v in (manifest.get("row_counts") or {}).items() if k != "schema_migrations"}
    actual = {k: v for k, v in report["counts"].items() if k != "schema_migrations"}
    mismatched = sorted(k for k in set(expected) | set(actual) if expected.get(k) != actual.get(k))
    result = {"manifest": manifest, "keys": imported, "integrity": report, "count_mismatch": mismatched}
    if report["problems"] or mismatched:
        parts = []
        if mismatched:
            parts.append("행 수가 manifest 와 다른 표: " + ", ".join(mismatched))
        if report["problems"]:
            kinds = sorted({p["error"] for p in report["problems"]})
            projects = sorted({p["project_id"] for p in report["problems"] if p["table"] != "app_user"})
            n_users = sum(1 for p in report["problems"] if p["table"] == "app_user")
            parts.append(f"읽을 수 없는 값 {len(report['problems'])}개 ({', '.join(kinds)}; 프로젝트 "
                         f"{', '.join(projects) or '없음'}; 계정 {n_users}개)")
            if n_users:
                parts.append("계정을 읽을 수 없음 — 계정 모드의 서버 키(__server__)가 든 키 묶음을 주거나 원래 키 저장소를 "
                             "써야 함")
            if "KeyUnavailable" in kinds:
                parts.append("키가 없는 프로젝트가 있음 — 키 묶음(--keys)을 주거나 원래 키 저장소를 써야 함; "
                             "키가 없으면 그 프로젝트의 자료는 되살릴 수 없음")
        err = ToolError("복원 후 무결성 검사 실패: " + " / ".join(parts), EXIT_INTEGRITY)
        err.result = result
        raise err
    return result


def _server_key_note(state: str | None) -> str:
    return {"imported": ", 서버 키 가져옴", "already_present": ", 서버 키 이미 있음"}.get(state or "", "")


def main(argv: list[str] | None = None) -> int:
    from store.envfile import load_env_file

    load_env_file()  # 저장소 폴더의 .env (있을 때만; 셸에서 준 값이 우선)
    parser = argparse.ArgumentParser(description="analysis-03 데이터베이스 복원 (빈 데이터베이스에만) + 무결성 검사")
    parser.add_argument("--backup", required=True, help="backup.py 가 만든 백업 폴더 (manifest.json, db.dump)")
    parser.add_argument("--keys", help="backup.py --keys-out 이 만든 키 묶음 파일")
    parser.add_argument("--pg-bin", help="pg_restore 가 있는 폴더 (기본: ANALYSIS03_PG_BIN, 그다음 PATH)")
    args = parser.parse_args(argv)
    try:
        res = restore(Path(args.backup), None if args.keys is None else Path(args.keys), args.pg_bin)
    except ToolError as exc:
        print(f"복원 실패: {exc}", file=sys.stderr, flush=True)
        return exc.exit_code
    checked = res["integrity"]["checked"]
    say("복원 완료, 무결성 검사 통과: " + ", ".join(f"{k} {v}" for k, v in sorted(checked.items()))
        + f" (키 가져옴 {res['keys']['imported']}, 이미 있음 {res['keys']['already_present']}"
        + _server_key_note(res["keys"].get("server_key")) + ")")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
