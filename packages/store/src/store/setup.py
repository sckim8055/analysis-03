"""DSN 으로 스키마를 최신으로 만드는 도우미 (T-16b 실행기·워커가 시작할 때 부름; 덧붙인 도우미).

``migrate_dsn(dsn, schema=None)``: 연결 하나를 열어 ``migrate`` 를 부르고 닫는다. 연결 오류 메시지에는
DSN 을 넣지 않는다 (StoreConnectionError).
"""

from __future__ import annotations

import os

import psycopg

from store.errors import StoreConfigError, StoreConnectionError
from store.migrate import migrate
from store.repository import DSN_ENV


def migrate_dsn(dsn: str, schema: str | None = None):
    if not isinstance(dsn, str) or not dsn.strip():
        raise StoreConfigError("DSN 이 비어 있음")
    try:
        conn = psycopg.connect(dsn)
    except psycopg.Error:
        raise StoreConnectionError("데이터베이스에 연결할 수 없음 (DSN 과 서버 상태를 확인)") from None
    with conn:
        return migrate(conn, schema)


def migrate_from_env(env_var: str = DSN_ENV):
    dsn = os.environ.get(env_var)
    if not dsn:
        raise StoreConfigError(f"환경 변수 {env_var} 가 설정되지 않음")
    return migrate_dsn(dsn)
