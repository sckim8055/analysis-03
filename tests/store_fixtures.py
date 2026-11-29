"""store 테스트 공용 픽스처.

- DSN 은 환경 변수 ANALYSIS03_TEST_DSN 에서만 읽는다 (저장소에 적지 않는다).
  설정되어 있지 않으면 DB 가 필요한 테스트는 이유와 함께 건너뛴다.
- 테스트마다 ``a03_test_<무작위>`` 스키마를 새로 만들고 끝나면 지운다
  (search_path 를 연결마다 설정하므로 테스트를 병렬로 돌려도 서로 섞이지 않는다).

테스트 모듈에서 ``from store_fixtures import pg_dsn, pg_schema, store, raw_conn`` 처럼 가져다 쓴다.
"""

from __future__ import annotations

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


@pytest.fixture
def store(pg_dsn: str, migrated_schema: str):
    from store import Store

    s = Store(pg_dsn, schema=migrated_schema, min_size=1, max_size=12)
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def raw_conn(pg_dsn: str, migrated_schema: str):
    conn = connect_raw(pg_dsn, migrated_schema)
    try:
        yield conn
    finally:
        conn.close()
