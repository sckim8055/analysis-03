"""store.migrate: 순서대로 적용, 재실행 무변화, 체크섬 불일치 오류, 동시 실행 잠금, 실패 시 롤백."""

from __future__ import annotations

import threading
from importlib import resources
from pathlib import Path

import psycopg
import pytest
from store_fixtures import connect_raw, pg_dsn, pg_schema  # noqa: F401  (픽스처)

from store import MigrationError, load_migrations, migrate

EXPECTED_TABLES = {
    "schema_migrations",
    "project",
    "upload",
    "snapshot",
    "change_log",
    "doc",
    "analysis_run",
    "job",
    "audit",
    "worker_heartbeat",  # F9: 0004 워커 생존 기록
    "app_user", "auth_token", "session", "rate_counter", "site_setting",  # T-50: 0005 계정
    "mail_outbox",  # T-52: 0006 메일 대기열
    "invite",  # T-54: 0007 초대 링크
}


def _tables(dsn: str, schema: str) -> set[str]:
    with psycopg.connect(dsn) as conn:
        rows = conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = %s", (schema,)
        ).fetchall()
    return {r[0] for r in rows}


def _copy_migrations(tmp_path: Path) -> Path:
    target = tmp_path / "migrations"
    target.mkdir()
    root = resources.files("store").joinpath("migrations")
    for entry in root.iterdir():
        if entry.name.endswith(".sql"):
            (target / entry.name).write_bytes(entry.read_bytes())
    return target


def test_files_are_ordered_and_named():
    migrations = load_migrations()
    versions = [m.version for m in migrations]
    assert versions == sorted(versions)
    assert versions[0] == 1
    assert migrations[0].name == "0001_init.sql"


def test_crlf_checksum_equals_lf(tmp_path):
    src = _copy_migrations(tmp_path)
    crlf = tmp_path / "crlf"
    crlf.mkdir()
    for p in src.iterdir():
        (crlf / p.name).write_bytes(p.read_bytes().replace(b"\n", b"\r\n"))
    assert [m.checksum for m in load_migrations(crlf)] == [m.checksum for m in load_migrations(src)]


def test_migrate_then_rerun_is_noop(pg_dsn, pg_schema):
    with psycopg.connect(pg_dsn) as conn:
        assert migrate(conn, pg_schema) == [1, 2, 3, 4, 5, 6, 7, 8]  # 0008 = 보안 검토 5 (T-55), 0007 = 보안 검토 4 (T-54), 0006 = 보안 검토 2 (T-52), 0002 = 저장 암호화 (T-32), 0003 = 메타데이터 (T-43), 0004 = 워커 생존 기록 (F9), 0005 = 계정 (T-50)
    assert _tables(pg_dsn, pg_schema) == EXPECTED_TABLES
    with psycopg.connect(pg_dsn) as conn:
        assert migrate(conn, pg_schema) == []
        conn.execute("SELECT set_config('search_path', %s, false)", (pg_schema,))
        rows = conn.execute("SELECT version, name, checksum FROM schema_migrations").fetchall()
    assert sorted(rows) == [(m.version, m.name, m.checksum) for m in load_migrations()]
    assert [m.name for m in load_migrations()] == ["0001_init.sql", "0002_encryption.sql", "0003_metadata.sql",
                                                   "0004_worker_heartbeat.sql", "0005_accounts.sql",
                                                   "0006_security2.sql", "0007_security4.sql", "0008_storage.sql"]  # 0008: T-55, 0004: F9, 0005: T-50, 0006: T-52


def test_checksum_mismatch_in_db_raises(pg_dsn, pg_schema):
    with psycopg.connect(pg_dsn) as conn:
        migrate(conn, pg_schema)
    with connect_raw(pg_dsn, pg_schema) as conn:
        conn.execute("UPDATE schema_migrations SET checksum = %s WHERE version = 1", ("0" * 64,))
    with psycopg.connect(pg_dsn) as conn:
        with pytest.raises(MigrationError, match="체크섬"):
            migrate(conn, pg_schema)


def test_changed_applied_file_raises_and_is_not_reapplied(pg_dsn, pg_schema, tmp_path):
    with psycopg.connect(pg_dsn) as conn:
        migrate(conn, pg_schema)
    changed = _copy_migrations(tmp_path)
    f = changed / "0001_init.sql"
    f.write_text(f.read_text(encoding="utf-8") + "\n-- 바뀐 내용\n", encoding="utf-8")
    with psycopg.connect(pg_dsn) as conn:
        with pytest.raises(MigrationError, match="체크섬"):
            migrate(conn, pg_schema, migrations_dir=changed)


def test_new_file_is_applied_in_order(pg_dsn, pg_schema, tmp_path):
    with psycopg.connect(pg_dsn) as conn:
        migrate(conn, pg_schema)
    d = _copy_migrations(tmp_path)
    (d / "0098_extra.sql").write_text("CREATE TABLE extra_a (x integer);", encoding="utf-8")
    (d / "0099_more.sql").write_text("ALTER TABLE extra_a ADD COLUMN y integer;", encoding="utf-8")
    with psycopg.connect(pg_dsn) as conn:
        assert migrate(conn, pg_schema, migrations_dir=d) == [98, 99]
        assert migrate(conn, pg_schema, migrations_dir=d) == []
    assert "extra_a" in _tables(pg_dsn, pg_schema)


def test_failed_migration_rolls_back_everything(pg_dsn, pg_schema, tmp_path):
    d = _copy_migrations(tmp_path)
    (d / "0098_bad.sql").write_text("CREATE TABLE ok_t (x integer); SELECT * FROM no_such_table;", encoding="utf-8")
    with psycopg.connect(pg_dsn) as conn:
        with pytest.raises(psycopg.Error):
            migrate(conn, pg_schema, migrations_dir=d)
    # 0001 도 같은 트랜잭션이었으므로 남지 않는다.
    assert _tables(pg_dsn, pg_schema) == set()


def test_unknown_applied_version_raises(pg_dsn, pg_schema):
    with psycopg.connect(pg_dsn) as conn:
        migrate(conn, pg_schema)
    with connect_raw(pg_dsn, pg_schema) as conn:
        conn.execute(
            "INSERT INTO schema_migrations (version, name, checksum) VALUES (%s, %s, %s)",
            (99, "0099_x.sql", "0" * 64),
        )
    with psycopg.connect(pg_dsn) as conn:
        with pytest.raises(MigrationError, match="파일이 없는"):
            migrate(conn, pg_schema)


def test_missing_schema_raises(pg_dsn):
    with psycopg.connect(pg_dsn) as conn:
        with pytest.raises(MigrationError, match="스키마"):
            migrate(conn, "a03_test_does_not_exist_x")


def test_concurrent_migrate_is_serialized(pg_dsn, pg_schema):
    """두 스레드(각자 연결)가 동시에 migrate → 한쪽만 적용, 다른 쪽은 무변화, 오류 없음."""
    barrier = threading.Barrier(4)
    results: list[list[int]] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    def run():
        try:
            with psycopg.connect(pg_dsn) as conn:
                barrier.wait()
                r = migrate(conn, pg_schema)
            with lock:
                results.append(r)
        except BaseException as exc:  # pragma: no cover - 실패 시 보고용
            with lock:
                errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert errors == []
    assert sorted(results) == [[], [], [], [1, 2, 3, 4, 5, 6, 7, 8]]


def test_package_ships_migrations_dir():
    root = resources.files("store").joinpath("migrations")
    names = sorted(p.name for p in root.iterdir() if p.name.endswith(".sql"))
    assert names[0] == "0001_init.sql"
