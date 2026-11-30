"""DSN 으로 스키마를 최신으로 만드는 도우미 (T-16b 실행기·워커가 시작할 때 부름; 덧붙인 도우미).

``migrate_dsn(dsn, schema=None, keystore=None)``: 연결 하나를 열어 ``migrate`` 를 부르고, ``keystore`` 를 주면
이어서 평문 행을 암호화하는 데이터 단계(store.encryption.encrypt_existing; T-32)를 돌린 뒤 닫는다.
서버·워커는 언제나 keystore 를 준다. 연결 오류 메시지에는 DSN 을 넣지 않는다 (StoreConnectionError).
"""

from __future__ import annotations

import logging
import os

import psycopg

from store.encryption import encrypt_existing
from store.errors import StoreConfigError, StoreConnectionError
from store.migrate import migrate
from store.repository import DSN_ENV

log = logging.getLogger("store.setup")


def migrate_dsn(dsn: str, schema: str | None = None, keystore=None):
    if not isinstance(dsn, str) or not dsn.strip():
        raise StoreConfigError("DSN 이 비어 있음")
    try:
        conn = psycopg.connect(dsn)
    except psycopg.Error:
        raise StoreConnectionError("데이터베이스에 연결할 수 없음 (DSN 과 서버 상태를 확인)") from None
    with conn:
        applied = migrate(conn, schema)
        if keystore is not None:
            report = encrypt_existing(conn, keystore, schema)
            if report["values_encrypted"] or report["keys_created"]:
                log.info("평문 행 암호화: 프로젝트 %d, 새 키 %d, 값 %d", report["projects"],
                         report["keys_created"], report["values_encrypted"])
        return applied


def migrate_from_env(env_var: str = DSN_ENV, keystore=None):
    dsn = os.environ.get(env_var)
    if not dsn:
        raise StoreConfigError(f"환경 변수 {env_var} 가 설정되지 않음")
    return migrate_dsn(dsn, keystore=keystore)
