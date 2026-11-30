"""store 테스트 공용 픽스처.

- DSN 은 환경 변수 ANALYSIS03_TEST_DSN 에서만 읽는다 (저장소에 적지 않는다).
  설정되어 있지 않으면 DB 가 필요한 테스트는 이유와 함께 건너뛴다.
- 테스트마다 ``a03_test_<무작위>`` 스키마를 새로 만들고 끝나면 지운다
  (search_path 를 연결마다 설정하므로 테스트를 병렬로 돌려도 서로 섞이지 않는다).

테스트 모듈에서 ``from store_fixtures import pg_dsn, pg_schema, store, raw_conn`` 처럼 가져다 쓴다.

저장 암호화 (T-32)
- ``store`` 는 테스트마다 새 MemoryKeyStore (``store.keystore``) 로 연다.
- ``store`` 픽스처는 테스트 동안 모든 로그 기록을 모으고, 끝날 때 키 저장소의 모든 키(바이트, 16진수,
  base64, URL-safe base64)가 로그, 감사 기록, 작업 payload, ``repr(store)`` 에 없는지 검사한다
  (``assert_no_key_material``).
"""

from __future__ import annotations

import base64
import logging
import os
import secrets
from collections.abc import Iterator

import pytest

TEST_DSN_ENV = "ANALYSIS03_TEST_DSN"
SKIP_REASON = (
    f"환경 변수 {TEST_DSN_ENV} 가 설정되지 않아 PostgreSQL 저장소 테스트를 건너뜀 "
    "(PostgreSQL 16 테스트 서버의 DSN 을 설정하면 실행됨)"
)


def _psycopg():
    import psycopg

    return psycopg


def connect_raw(dsn: str, schema: str):
    """search_path 를 schema 로 둔 자동 커밋 연결 (테스트에서 원시 SQL 용)."""
    psycopg = _psycopg()
    conn = psycopg.connect(dsn, autocommit=True)
    conn.execute("SELECT set_config('search_path', %s, false)", (schema,))
    return conn


@pytest.fixture
def pg_dsn() -> str:
    dsn = os.environ.get(TEST_DSN_ENV)
    if not dsn:
        pytest.skip(SKIP_REASON)
    return dsn


@pytest.fixture
def pg_schema(pg_dsn: str) -> Iterator[str]:
    """빈 스키마 하나를 만들고 끝나면 CASCADE 로 지운다."""
    psycopg = _psycopg()
    from psycopg import sql

    name = "a03_test_" + secrets.token_hex(8)
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))
    try:
        yield name
    finally:
        with psycopg.connect(pg_dsn, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name)))


@pytest.fixture
def migrated_schema(pg_dsn: str, pg_schema: str) -> str:
    from store import migrate

    psycopg = _psycopg()
    with psycopg.connect(pg_dsn) as conn:
        migrate(conn, pg_schema)
    return pg_schema


def key_forms(key: bytes) -> list:
    """키 하나가 텍스트·바이트로 나타날 수 있는 모양 (바이트, 16진수 대·소문자, base64 두 가지 ± 채움)."""
    b64 = base64.b64encode(key).decode("ascii")
    url = base64.urlsafe_b64encode(key).decode("ascii")
    return [key, key.hex(), key.hex().upper(), b64, b64.rstrip("="), url, url.rstrip("="), repr(key)]


def assert_no_key_material(keys, texts=(), blobs=()) -> None:
    """keys 의 어떤 모양도 texts(문자열) / blobs(바이트) 에 없어야 한다."""
    for key in keys:
        for form in key_forms(key):
            if isinstance(form, bytes):
                for b in blobs:
                    assert form not in b, "키 바이트가 노출됨"
            else:
                for t in texts:
                    assert form not in t, "키 텍스트가 노출됨"


class RecordAll(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)

    def texts(self) -> list[str]:
        out = []
        for r in self.records:
            try:
                out.append(r.getMessage())
            except Exception:  # 형식이 깨진 기록도 원문을 본다
                out.append(str(r.msg))
            out.append(repr(r.args))
            if r.exc_info and r.exc_info[1] is not None:
                out.append(repr(r.exc_info[1]))
        return out


class capture_logs:
    """with 블록 동안 루트 로거의 모든 기록 (DEBUG 이상)을 모은다."""

    def __enter__(self) -> RecordAll:
        self.handler = RecordAll()
        self.root = logging.getLogger()
        self.old = self.root.level
        self.root.addHandler(self.handler)
        self.root.setLevel(logging.DEBUG)
        return self.handler

    def __exit__(self, *exc) -> None:
        self.root.removeHandler(self.handler)
        self.root.setLevel(self.old)


def recording_keystore():
    from store import MemoryKeyStore

    class RecordingKeyStore(MemoryKeyStore):
        """MemoryKeyStore + 만든 키를 모두 기억 (지운 키도 노출 검사에 쓰려고)."""

        def __init__(self) -> None:
            super().__init__()
            self.ever: list[bytes] = []

        def create(self, project_id, key):
            super().create(project_id, key)
            self.ever.append(bytes(key))

    return RecordingKeyStore()


def all_keys(ks) -> list[bytes]:
    return list(dict.fromkeys([*getattr(ks, "ever", []), *ks._keys.values()]))


def scan_db_for_keys(dsn: str, schema: str, keys, extra_texts=()) -> None:
    """감사 기록·작업 payload (평문 JSON 열) 와 extra_texts 에 키가 없는지."""
    with connect_raw(dsn, schema) as conn:
        audit = [r[0] for r in conn.execute("SELECT detail::text FROM audit").fetchall()]
        payloads = [r[0] for r in conn.execute("SELECT payload::text FROM job").fetchall()]
    assert_no_key_material(keys, audit + payloads + list(extra_texts))


@pytest.fixture
def store(pg_dsn: str, migrated_schema: str):
    """MemoryKeyStore (``store.keystore``) 로 연 Store. 끝날 때 로그·감사·payload·repr 의 키 노출을 검사한다."""
    from store import Store

    ks = recording_keystore()
    with capture_logs() as logs:
        s = Store(pg_dsn, schema=migrated_schema, min_size=1, max_size=12, keystore=ks)
        try:
            yield s
        finally:
            s.close()
    scan_db_for_keys(pg_dsn, migrated_schema, all_keys(ks), logs.texts() + [repr(s), repr(ks)])


@pytest.fixture
def raw_conn(pg_dsn: str, migrated_schema: str):
    conn = connect_raw(pg_dsn, migrated_schema)
    try:
        yield conn
    finally:
        conn.close()
