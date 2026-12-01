"""DSN 으로 스키마를 최신으로 만드는 도우미 (T-16b 실행기·워커가 시작할 때 부름; 덧붙인 도우미).

``migrate_dsn(dsn, schema=None, keystore=None)``: 연결 하나를 열어 ``migrate`` 를 부르고, ``keystore`` 를 주면
이어서 평문 행을 암호화하는 데이터 단계(store.encryption.encrypt_existing; T-32)를 돌린 뒤 닫는다.
서버·워커는 언제나 keystore 를 준다. 연결 오류 메시지에는 DSN 을 넣지 않는다 (StoreConnectionError).
"""

from __future__ import annotations

import logging
import os

import psycopg
from psycopg import conninfo

from store.encryption import encrypt_existing
from store.errors import StoreConfigError, StoreConnectionError
from store.migrate import migrate
from store.repository import DSN_ENV

log = logging.getLogger("store.setup")

CONNECT_TIMEOUT_S = 10


def migrate_dsn(dsn: str, schema: str | None = None, keystore=None):
    if not isinstance(dsn, str) or not dsn.strip():
        raise StoreConfigError("DSN 이 비어 있음")
    try:
        # 포트나 주소가 틀리면 응답 없이 오래 멈춰 있을 수 있어, DSN 에 따로 없으면 10초로 끊는다.
        extra = {} if "connect_timeout" in conninfo.conninfo_to_dict(dsn) else {"connect_timeout": CONNECT_TIMEOUT_S}
        conn = psycopg.connect(dsn, **extra)
    except psycopg.Error:
        raise StoreConnectionError(
            "데이터베이스에 연결할 수 없음 — .env 의 DATABASE_URL (주소·포트·계정·비밀번호·DB 이름)과 "
            "PostgreSQL 이 켜져 있는지 확인") from None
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


def describe_dsn(dsn: str | None) -> str:
    """T-53: DSN → ``host[:port]/dbname`` (관리 명령이 대상을 보여 줄 때). 사용자 이름·비밀번호·그 밖의 값은 넣지 않는다.
    읽을 수 없으면 '(알 수 없음)'."""
    if not dsn:
        return "(알 수 없음)"
    try:
        info = conninfo.conninfo_to_dict(dsn)
    except Exception:  # noqa: BLE001 — 형식 오류: 값은 출력하지 않음
        return "(알 수 없음)"
    host = str(info.get("host") or "localhost").split(",")[0]
    port = info.get("port")
    db = info.get("dbname") or "(기본)"
    return f"{host}{':' + str(port) if port else ''}/{db}"
