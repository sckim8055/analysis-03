"""저장소 API (동기). ``Store`` 가 psycopg_pool.ConnectionPool 을 갖는다.

규칙
- 공개 메서드 하나 = 트랜잭션 하나.
- 모든 SQL 은 이 파일 안의 고정 문자열이며 값은 전부 ``%s`` 자리표시자로 넘긴다.
  식별자(표·열 이름)도 고정 문자열이다. f-string, %, .format, + 로 SQL 을 만들지 않는다.
- JSON 열은 canonical_json(키 정렬)으로 넣는다. 해시가 안정적이다.
- 바이트·JSON 크기 한도(기본 200 MB)를 넘으면 PayloadTooLarge.
- 오류 메시지에는 DSN 이나 자료 값을 넣지 않는다. 드라이버 오류는 SQLSTATE 만 남긴다.
"""

from __future__ import annotations

import os
import re
import secrets
import uuid
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.rows import class_row, tuple_row
from psycopg_pool import ConnectionPool, PoolTimeout

from store.canonical import canonical_json, sha256_hex
from store.errors import (
    IllegalTransition,
    ImmutableError,
    IntegrityError,
    NotFound,
    PayloadTooLarge,
    StoreConfigError,
    StoreConnectionError,
    StoreDatabaseError,
    StoreError,
)
from store.models import (
    UPLOAD_KINDS,
    AnalysisRun,
    AuditEntry,
    ChangeLog,
    Doc,
    Job,
    Project,
    Snapshot,
    SnapshotInfo,
    Upload,
    UploadInfo,
)

DEFAULT_MAX_PAYLOAD_BYTES = 200 * 1024 * 1024
DSN_ENV = "ANALYSIS03_DSN"

_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_KIND_RE = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
_JOB_KIND_RE = re.compile(r"^[a-z][a-z0-9_.]{0,62}$")
_ACTION_RE = _JOB_KIND_RE
_MAX_NAME_LEN = 1024

# ---------------------------------------------------------------------------
# SQL (고정 문자열)
# ---------------------------------------------------------------------------

_SET_SEARCH_PATH = "SELECT set_config('search_path', %s, false)"

_PROJECT_INSERT = """
INSERT INTO project (id, name, settings, project_seed)
VALUES (%s, %s, %s::jsonb, %s)
RETURNING id, name, settings, project_seed, created_at, updated_at
"""
_PROJECT_GET = """
SELECT id, name, settings, project_seed, created_at, updated_at FROM project WHERE id = %s
"""
_PROJECT_LIST = """
SELECT id, name, settings, project_seed, created_at, updated_at FROM project
ORDER BY created_at, id
"""
_PROJECT_UPDATE = """
UPDATE project
SET name = COALESCE(%s, name), settings = COALESCE(%s::jsonb, settings), updated_at = now()
WHERE id = %s
RETURNING id, name, settings, project_seed, created_at, updated_at
"""
_PROJECT_LOCK = "SELECT id FROM project WHERE id = %s FOR UPDATE"
_PROJECT_LOCK_SHARED = "SELECT id FROM project WHERE id = %s FOR NO KEY UPDATE"
_PROJECT_EXISTS = "SELECT id FROM project WHERE id = %s"
_PROJECT_DELETE = "DELETE FROM project WHERE id = %s"

# delete_project 가 세는 표. project_id 열을 가진 표가 여기 없으면 삭제를 거부한다
# (새 표를 추가하면 여기에도 추가해야 한다).
_PROJECT_TABLE_COUNTS: dict[str, str] = {
    "upload": "SELECT count(*) FROM upload WHERE project_id = %s",
    "snapshot": "SELECT count(*) FROM snapshot WHERE project_id = %s",
    "change_log": "SELECT count(*) FROM change_log WHERE project_id = %s",
    "doc": "SELECT count(*) FROM doc WHERE project_id = %s",
    "analysis_run": "SELECT count(*) FROM analysis_run WHERE project_id = %s",
    "job": "SELECT count(*) FROM job WHERE project_id = %s",
    "audit": "SELECT count(*) FROM audit WHERE project_id = %s",
}
_TABLES_WITH_PROJECT_ID = """
SELECT table_name FROM information_schema.columns
WHERE table_schema = current_schema() AND column_name = 'project_id'
"""

_UPLOAD_INSERT = """
INSERT INTO upload (id, project_id, kind, original_name, sha256, size_bytes, content)
VALUES (%s, %s, %s, %s, %s, %s, %s)
RETURNING id, project_id, kind, original_name, sha256, size_bytes, created_at
"""
_UPLOAD_GET = """
SELECT id, project_id, kind, original_name, sha256, size_bytes, content, created_at
FROM upload WHERE id = %s
"""
_UPLOAD_LIST = """
SELECT id, project_id, kind, original_name, sha256, size_bytes, created_at
FROM upload WHERE project_id = %s ORDER BY created_at, id
"""

_SNAPSHOT_INSERT = """
INSERT INTO snapshot (id, project_id, step, parent_id, sha256, payload, n_rows, n_cols)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (project_id, sha256) DO NOTHING
RETURNING id, project_id, step, parent_id, sha256, n_rows, n_cols, created_at
"""
_SNAPSHOT_INFO_BY_SHA = """
SELECT id, project_id, step, parent_id, sha256, n_rows, n_cols, created_at
FROM snapshot WHERE project_id = %s AND sha256 = %s
"""
_SNAPSHOT_GET = """
SELECT id, project_id, step, parent_id, sha256, payload, n_rows, n_cols, created_at
FROM snapshot WHERE id = %s
"""
_SNAPSHOT_GET_BY_SHA = """
SELECT id, project_id, step, parent_id, sha256, payload, n_rows, n_cols, created_at
FROM snapshot WHERE project_id = %s AND sha256 = %s
"""
_SNAPSHOT_LIST = """
SELECT id, project_id, step, parent_id, sha256, n_rows, n_cols, created_at
FROM snapshot WHERE project_id = %s ORDER BY created_at, step, id
"""
_SNAPSHOT_IN_PROJECT = "SELECT id FROM snapshot WHERE id = %s AND project_id = %s"

_CHANGE_LOG_INSERT = """
INSERT INTO change_log (id, project_id, from_snapshot, to_snapshot, entries)
VALUES (%s, %s, %s, %s, %s::jsonb)
RETURNING id, project_id, from_snapshot, to_snapshot, entries, created_at
"""
_CHANGE_LOG_LIST = """
SELECT id, project_id, from_snapshot, to_snapshot, entries, created_at
FROM change_log WHERE project_id = %s ORDER BY created_at, id
"""

_DOC_LATEST = """
SELECT project_id, kind, version, body, sha256, created_at
FROM doc WHERE project_id = %s AND kind = %s ORDER BY version DESC LIMIT 1
"""
_DOC_GET = """
SELECT project_id, kind, version, body, sha256, created_at
FROM doc WHERE project_id = %s AND kind = %s AND version = %s
"""
_DOC_LIST = """
SELECT project_id, kind, version, body, sha256, created_at
FROM doc WHERE project_id = %s AND kind = %s ORDER BY version
"""
_DOC_INSERT = """
INSERT INTO doc (project_id, kind, version, body, sha256)
VALUES (%s, %s, %s, %s::jsonb, %s)
RETURNING project_id, kind, version, body, sha256, created_at
"""

_RUN_INSERT = """
INSERT INTO analysis_run
    (id, project_id, sample_sha256, request, request_sha256, seed, engine_version)
VALUES (%s, %s, %s, %s::jsonb, %s, %s, %s)
ON CONFLICT (project_id, sample_sha256, request_sha256, engine_version, seed_key) DO NOTHING
RETURNING id
"""
_RUN_FIND = """
SELECT id FROM analysis_run
WHERE project_id = %s AND sample_sha256 = %s AND request_sha256 = %s AND engine_version = %s
  AND seed_key = COALESCE('s' || (%s::bigint)::text, 'none')
"""
_RUN_GET = """
SELECT id, project_id, sample_sha256, request, request_sha256, seed, engine_version, status,
       result, result_sha256, error, created_at, finished_at
FROM analysis_run WHERE id = %s
"""
_RUN_STATUS = "SELECT status FROM analysis_run WHERE id = %s"
_RUN_FINISH = """
UPDATE analysis_run SET status = 'done', result = %s, result_sha256 = %s, finished_at = now()
WHERE id = %s AND status = 'pending'
RETURNING id
"""
_RUN_FAIL = """
UPDATE analysis_run SET status = 'failed', error = %s::jsonb, finished_at = now()
WHERE id = %s AND status = 'pending'
RETURNING id
"""

_JOB_INSERT = """
INSERT INTO job (id, project_id, kind, payload, max_attempts, run_id)
VALUES (%s, %s, %s, %s::jsonb, %s, %s)
RETURNING id, project_id, kind, payload, status, progress, total, attempts, max_attempts,
          locked_by, locked_at, heartbeat_at, cancel_requested, error, result, run_id,
          created_at, started_at, finished_at
"""
_JOB_GET = """
SELECT id, project_id, kind, payload, status, progress, total, attempts, max_attempts,
       locked_by, locked_at, heartbeat_at, cancel_requested, error, result, run_id,
       created_at, started_at, finished_at
FROM job WHERE id = %s
"""
_JOB_LIST = """
SELECT id, project_id, kind, payload, status, progress, total, attempts, max_attempts,
       locked_by, locked_at, heartbeat_at, cancel_requested, error, result, run_id,
       created_at, started_at, finished_at
FROM job WHERE project_id = %s ORDER BY created_at, id
"""
_JOB_STATUS = "SELECT status, locked_by, cancel_requested FROM job WHERE id = %s"
# 가장 오래된 queued 작업 하나를 잠그고 running 으로 바꾼다 (다른 워커가 잠근 행은 건너뜀).
_JOB_CLAIM = """
UPDATE job
SET status = 'running', locked_by = %s, locked_at = now(), heartbeat_at = now(),
    started_at = COALESCE(started_at, now())
WHERE id = (
    SELECT id FROM job WHERE status = 'queued'
    ORDER BY created_at, id
    FOR UPDATE SKIP LOCKED
    LIMIT 1
)
RETURNING id, project_id, kind, payload, status, progress, total, attempts, max_attempts,
          locked_by, locked_at, heartbeat_at, cancel_requested, error, result, run_id,
          created_at, started_at, finished_at
"""
_JOB_HEARTBEAT = """
UPDATE job SET heartbeat_at = now(), progress = %s, total = %s
WHERE id = %s AND status = 'running' AND locked_by = %s
RETURNING cancel_requested
"""
_JOB_FINISH = """
UPDATE job SET status = 'done', result = %s::jsonb, run_id = COALESCE(%s, run_id),
    finished_at = now()
WHERE id = %s AND status = 'running' AND locked_by = %s
RETURNING id, project_id, kind, payload, status, progress, total, attempts, max_attempts,
          locked_by, locked_at, heartbeat_at, cancel_requested, error, result, run_id,
          created_at, started_at, finished_at
"""
_JOB_FAIL = """
UPDATE job SET status = 'failed', error = %s::jsonb, finished_at = now()
WHERE id = %s AND status = 'running' AND locked_by = %s
RETURNING id, project_id, kind, payload, status, progress, total, attempts, max_attempts,
          locked_by, locked_at, heartbeat_at, cancel_requested, error, result, run_id,
          created_at, started_at, finished_at
"""
_JOB_ACK_CANCEL = """
UPDATE job SET status = 'cancelled', finished_at = now()
WHERE id = %s AND status = 'running' AND locked_by = %s AND cancel_requested
RETURNING id, project_id, kind, payload, status, progress, total, attempts, max_attempts,
          locked_by, locked_at, heartbeat_at, cancel_requested, error, result, run_id,
          created_at, started_at, finished_at
"""
# queued → 바로 cancelled. running → cancel_requested 만 켠다 (워커가 다음 heartbeat 에서 멈춤).
_JOB_REQUEST_CANCEL = """
UPDATE job
SET cancel_requested = true,
    status = CASE WHEN status = 'queued' THEN 'cancelled' ELSE status END,
    finished_at = CASE WHEN status = 'queued' THEN now() ELSE finished_at END
WHERE id = %s AND status IN ('queued', 'running')
RETURNING id, project_id, kind, payload, status, progress, total, attempts, max_attempts,
          locked_by, locked_at, heartbeat_at, cancel_requested, error, result, run_id,
          created_at, started_at, finished_at
"""
# heartbeat 가 오래된 running 작업: 시도 횟수가 남으면 queued, 다 쓰면 failed,
# 취소 요청이 있었으면 cancelled. SET 의 오른쪽은 모두 바꾸기 전 값을 본다.
_JOB_REQUEUE_STALE = """
UPDATE job
SET status = CASE
        WHEN cancel_requested THEN 'cancelled'
        WHEN attempts + 1 >= max_attempts THEN 'failed'
        ELSE 'queued' END,
    attempts = attempts + 1,
    locked_by = CASE
        WHEN NOT cancel_requested AND attempts + 1 < max_attempts THEN NULL
        ELSE locked_by END,
    error = CASE
        WHEN NOT cancel_requested AND attempts + 1 >= max_attempts THEN %s::jsonb
        ELSE error END,
    finished_at = CASE
        WHEN cancel_requested OR attempts + 1 >= max_attempts THEN now()
        ELSE NULL END
WHERE id IN (
    SELECT id FROM job
    WHERE status = 'running' AND heartbeat_at < now() - make_interval(secs => %s)
    FOR UPDATE SKIP LOCKED
)
RETURNING id, project_id, kind, payload, status, progress, total, attempts, max_attempts,
          locked_by, locked_at, heartbeat_at, cancel_requested, error, result, run_id,
          created_at, started_at, finished_at
"""

_AUDIT_INSERT = """
INSERT INTO audit (id, project_id, action, detail) VALUES (%s, %s, %s, %s::jsonb)
"""
_AUDIT_LIST_PROJECT = """
SELECT id, project_id, at, action, detail FROM audit WHERE project_id = %s ORDER BY at, id
"""
_AUDIT_LIST_ALL = "SELECT id, project_id, at, action, detail FROM audit ORDER BY at, id"


# ---------------------------------------------------------------------------
# 보조 함수
# ---------------------------------------------------------------------------


class InvalidArgument(StoreError, ValueError):
    """인자 형식이 잘못됨."""


def _as_uuid(value: Any, what: str) -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    if isinstance(value, str):
        try:
            return uuid.UUID(value)
        except ValueError:
            pass
    raise InvalidArgument(f"{what} 는 uuid 여야 함")


def _opt_uuid(value: Any, what: str) -> uuid.UUID | None:
    return None if value is None else _as_uuid(value, what)


def _check_sha(value: Any, what: str) -> str:
    if not isinstance(value, str) or _SHA_RE.match(value) is None:
        raise InvalidArgument(f"{what} 는 소문자 16진수 SHA-256(64자)이어야 함")
    return value


def _check_int(value: Any, what: str, *, minimum: int = 0, allow_none: bool = False) -> int | None:
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise InvalidArgument(f"{what} 는 {minimum} 이상의 정수여야 함")
    return value


def _check_text(value: Any, what: str, *, max_len: int = _MAX_NAME_LEN) -> str:
    if not isinstance(value, str) or not value or len(value) > max_len or "\x00" in value:
        raise InvalidArgument(f"{what} 는 비어 있지 않은 문자열이어야 함 (최대 {max_len}자, NUL 금지)")
    return value


def _error_dict(error: Any) -> dict[str, Any]:
    if not isinstance(error, dict):
        raise InvalidArgument("error 는 dict 여야 함")
    return error


class Store:
    """PostgreSQL 저장소. 스레드 안전 (연결 풀을 공유한다)."""

    def __init__(
        self,
        dsn: str,
        *,
        schema: str | None = None,
        min_size: int = 1,
        max_size: int = 10,
        max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES,
        connect_timeout_s: float = 30.0,
    ) -> None:
        if not isinstance(dsn, str) or not dsn.strip():
            raise StoreConfigError("DSN 이 비어 있음")
        if isinstance(max_payload_bytes, bool) or not isinstance(max_payload_bytes, int) or max_payload_bytes < 1:
            raise StoreConfigError("max_payload_bytes 는 1 이상의 정수여야 함")
        if schema is not None and not isinstance(schema, str):
            raise StoreConfigError("schema 는 문자열이어야 함")
        self.max_payload_bytes = max_payload_bytes
        self.schema = schema

        def _configure(conn: psycopg.Connection) -> None:
            if schema is not None:
                conn.execute(_SET_SEARCH_PATH, (schema,))
                conn.commit()

        self._pool = ConnectionPool(
            dsn,
            min_size=min_size,
            max_size=max_size,
            configure=_configure,
            open=False,
            timeout=connect_timeout_s,
        )
        try:
            self._pool.open(wait=True, timeout=connect_timeout_s)
        except (PoolTimeout, psycopg.Error):
            self._pool.close()
            raise StoreConnectionError("데이터베이스에 연결할 수 없음 (DSN 과 서버 상태를 확인)") from None

    @classmethod
    def from_env(cls, env_var: str = DSN_ENV, **kwargs: Any) -> Store:
        """환경 변수(기본 ANALYSIS03_DSN)에서 DSN 을 읽어 만든다."""
        dsn = os.environ.get(env_var)
        if not dsn:
            raise StoreConfigError(f"환경 변수 {env_var} 가 설정되지 않음")
        return cls(dsn, **kwargs)

    def __repr__(self) -> str:  # DSN 을 드러내지 않는다
        return f"<Store schema={self.schema!r}>"

    def close(self) -> None:
        self._pool.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- 트랜잭션 --------------------------------------------------------------

    @contextmanager
    def _tx(self) -> Iterator[psycopg.Cursor]:
        """연결 하나를 빌려 트랜잭션 하나를 연다. 드라이버 오류는 StoreDatabaseError 로 바꾼다."""
        try:
            with self._pool.connection() as conn:
                with conn.transaction():
                    with conn.cursor() as cur:
                        yield cur
        except StoreError:
            raise
        except PoolTimeout:
            raise StoreConnectionError("연결 풀에서 연결을 얻지 못함 (시간 초과)") from None
        except psycopg.Error as exc:
            sqlstate = getattr(exc, "sqlstate", None)
            raise StoreDatabaseError(
                f"데이터베이스 오류: {type(exc).__name__} (SQLSTATE {sqlstate})", sqlstate
            ) from None

    def _json(self, value: Any, what: str) -> str:
        try:
            text = canonical_json(value)
        except (TypeError, ValueError):
            raise InvalidArgument(f"{what} 를 정규 JSON 으로 직렬화할 수 없음 (NaN·무한대·비표준 형식)") from None
        self._check_size(len(text.encode("utf-8")), what)
        return text

    def _check_size(self, n: int, what: str) -> None:
        if n > self.max_payload_bytes:
            raise PayloadTooLarge(f"{what} 크기 {n} 바이트가 한도 {self.max_payload_bytes} 바이트를 넘음")

    def _check_bytes(self, value: Any, what: str) -> bytes:
        if not isinstance(value, (bytes, bytearray, memoryview)):
            raise InvalidArgument(f"{what} 는 bytes 여야 함")
        data = bytes(value)
        self._check_size(len(data), what)
        return data

    @staticmethod
    def _audit(cur: psycopg.Cursor, project_id: uuid.UUID | None, action: str, detail: dict) -> None:
        cur.execute(_AUDIT_INSERT, (uuid.uuid4(), project_id, action, canonical_json(detail)))

    @staticmethod
    def _require_project(cur: psycopg.Cursor, project_id: uuid.UUID, lock_sql: str = _PROJECT_EXISTS) -> None:
        cur.execute(lock_sql, (project_id,))
        if cur.fetchone() is None:
            raise NotFound(f"프로젝트 없음: {project_id}")

    @staticmethod
    def _require_snapshot(cur: psycopg.Cursor, snapshot_id: uuid.UUID, project_id: uuid.UUID) -> None:
        cur.execute(_SNAPSHOT_IN_PROJECT, (snapshot_id, project_id))
        if cur.fetchone() is None:
            raise NotFound(f"이 프로젝트에 스냅숏 없음: {snapshot_id}")

    # -- 프로젝트 --------------------------------------------------------------

    def create_project(
        self, name: str, settings: dict[str, Any] | None = None, project_seed: int | None = None
    ) -> Project:
        name = _check_text(name, "name")
        settings = {} if settings is None else settings
        if not isinstance(settings, dict):
            raise InvalidArgument("settings 는 dict 여야 함")
        if project_seed is None:
            project_seed = secrets.randbits(63)
        _check_int(project_seed, "project_seed")
        if project_seed >= 2**63:
            raise InvalidArgument("project_seed 는 2**63 미만이어야 함")
        settings_json = self._json(settings, "settings")
        pid = uuid.uuid4()
        with self._tx() as cur:
            cur.row_factory = class_row(Project)
            cur.execute(_PROJECT_INSERT, (pid, name, settings_json, project_seed))
            project = cur.fetchone()
            self._audit(cur, pid, "project.create", {})
        return project

    def get_project(self, project_id: Any) -> Project:
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.row_factory = class_row(Project)
            cur.execute(_PROJECT_GET, (pid,))
            row = cur.fetchone()
        if row is None:
            raise NotFound(f"프로젝트 없음: {pid}")
        return row

    def list_projects(self) -> list[Project]:
        with self._tx() as cur:
            cur.row_factory = class_row(Project)
            cur.execute(_PROJECT_LIST)
            return cur.fetchall()

    def update_project(
        self, project_id: Any, *, name: str | None = None, settings: dict[str, Any] | None = None
    ) -> Project:
        pid = _as_uuid(project_id, "project_id")
        if name is not None:
            _check_text(name, "name")
        settings_json = None
        if settings is not None:
            if not isinstance(settings, dict):
                raise InvalidArgument("settings 는 dict 여야 함")
            settings_json = self._json(settings, "settings")
        with self._tx() as cur:
            cur.row_factory = class_row(Project)
            cur.execute(_PROJECT_UPDATE, (name, settings_json, pid))
            row = cur.fetchone()
            if row is None:
                raise NotFound(f"프로젝트 없음: {pid}")
            self._audit(cur, pid, "project.update", {"name": name is not None, "settings": settings is not None})
        return row

    def delete_project(self, project_id: Any) -> dict[str, int]:
        """프로젝트와 딸린 행을 모두 지우고 표별 지운 행 수를 반환한다 (트랜잭션 하나)."""
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            self._require_project(cur, pid, _PROJECT_LOCK)
            cur.execute(_TABLES_WITH_PROJECT_ID)
            tables = {r[0] for r in cur.fetchall()}
            unknown = sorted(tables - set(_PROJECT_TABLE_COUNTS))
            if unknown:
                # 셀 수 없는 표가 있으면 지운 행 수를 정확히 보고할 수 없으므로 거부한다.
                raise StoreError(f"delete_project 가 모르는 project_id 표가 있음: {unknown}")
            counts: dict[str, int] = {}
            for table, sql in _PROJECT_TABLE_COUNTS.items():
                cur.execute(sql, (pid,))
                counts[table] = int(cur.fetchone()[0])
            cur.execute(_PROJECT_DELETE, (pid,))
            counts["project"] = cur.rowcount
            self._audit(cur, None, "project.delete", {"project_id": str(pid), "counts": counts})
        return counts

    # -- 업로드 ----------------------------------------------------------------

    def add_upload(self, project_id: Any, kind: str, original_name: str, content: bytes) -> UploadInfo:
        """원본 파일 바이트를 저장한다. original_name 은 저장만 하고 경로에 쓰지 않는다."""
        pid = _as_uuid(project_id, "project_id")
        if kind not in UPLOAD_KINDS:
            raise InvalidArgument(f"kind 는 {UPLOAD_KINDS} 중 하나여야 함")
        _check_text(original_name, "original_name")
        data = self._check_bytes(content, "content")
        digest = sha256_hex(data)
        uid = uuid.uuid4()
        with self._tx() as cur:
            self._require_project(cur, pid)
            cur.row_factory = class_row(UploadInfo)
            cur.execute(_UPLOAD_INSERT, (uid, pid, kind, original_name, digest, len(data), data))
            info = cur.fetchone()
            self._audit(
                cur, pid, "upload.add",
                {"upload_id": str(uid), "kind": kind, "size_bytes": len(data), "sha256": digest},
            )
        return info

    def get_upload(self, upload_id: Any) -> Upload:
        uid = _as_uuid(upload_id, "upload_id")
        with self._tx() as cur:
            cur.execute(_UPLOAD_GET, (uid,))
            row = cur.fetchone()
        if row is None:
            raise NotFound(f"업로드 없음: {uid}")
        content = bytes(row[6])
        if sha256_hex(content) != row[4] or len(content) != row[5]:
            raise IntegrityError(f"업로드 {uid} 의 내용이 기록된 해시와 다름 (손상)")
        return Upload(row[0], row[1], row[2], row[3], row[4], row[5], content, row[7])

    def list_uploads(self, project_id: Any) -> list[UploadInfo]:
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.row_factory = class_row(UploadInfo)
            cur.execute(_UPLOAD_LIST, (pid,))
            return cur.fetchall()

    # -- 스냅숏 ----------------------------------------------------------------

    def put_snapshot(
        self,
        project_id: Any,
        payload: bytes,
        *,
        step: int,
        n_rows: int,
        n_cols: int,
        parent_id: Any = None,
    ) -> tuple[SnapshotInfo, bool]:
        """정규 자료 바이트를 저장한다. 같은 프로젝트에 같은 해시가 있으면 기존 행을 반환한다.

        반환: (스냅숏 정보, 새로 만들었는지).
        """
        pid = _as_uuid(project_id, "project_id")
        parent = _opt_uuid(parent_id, "parent_id")
        _check_int(step, "step")
        _check_int(n_rows, "n_rows")
        _check_int(n_cols, "n_cols")
        data = self._check_bytes(payload, "payload")
        digest = sha256_hex(data)
        compressed = zlib.compress(data, 6)
        sid = uuid.uuid4()
        with self._tx() as cur:
            self._require_project(cur, pid)
            if parent is not None:
                self._require_snapshot(cur, parent, pid)
            cur.row_factory = class_row(SnapshotInfo)
            cur.execute(_SNAPSHOT_INSERT, (sid, pid, step, parent, digest, compressed, n_rows, n_cols))
            info = cur.fetchone()
            created = info is not None
            if info is None:
                cur.execute(_SNAPSHOT_INFO_BY_SHA, (pid, digest))
                info = cur.fetchone()
            else:
                self._audit(
                    cur, pid, "snapshot.put",
                    {"snapshot_id": str(sid), "sha256": digest, "step": step, "n_rows": n_rows, "n_cols": n_cols},
                )
        return info, created

    def _decode_snapshot(self, row: tuple) -> Snapshot:
        sid, sha = row[0], row[4]
        try:
            d = zlib.decompressobj()
            data = d.decompress(bytes(row[5]), self.max_payload_bytes + 1)
            if d.unconsumed_tail or len(data) > self.max_payload_bytes:
                raise IntegrityError(f"스냅숏 {sid} 의 압축 해제 크기가 한도를 넘음 (손상 의심)")
            data += d.flush()
            if not d.eof:
                raise IntegrityError(f"스냅숏 {sid} 의 압축 데이터가 끝나지 않음 (손상)")
        except zlib.error:
            raise IntegrityError(f"스냅숏 {sid} 의 압축 데이터를 풀 수 없음 (손상)") from None
        if sha256_hex(data) != sha:
            raise IntegrityError(f"스냅숏 {sid} 의 내용이 기록된 해시와 다름 (손상)")
        return Snapshot(row[0], row[1], row[2], row[3], sha, data, row[6], row[7], row[8])

    def get_snapshot(self, snapshot_id: Any) -> Snapshot:
        """스냅숏을 읽고 압축을 풀어 sha256 을 검증한다. 손상되었으면 IntegrityError."""
        sid = _as_uuid(snapshot_id, "snapshot_id")
        with self._tx() as cur:
            cur.execute(_SNAPSHOT_GET, (sid,))
            row = cur.fetchone()
        if row is None:
            raise NotFound(f"스냅숏 없음: {sid}")
        return self._decode_snapshot(row)

    def get_snapshot_by_sha(self, project_id: Any, sha256: str) -> Snapshot:
        pid = _as_uuid(project_id, "project_id")
        _check_sha(sha256, "sha256")
        with self._tx() as cur:
            cur.execute(_SNAPSHOT_GET_BY_SHA, (pid, sha256))
            row = cur.fetchone()
        if row is None:
            raise NotFound("이 프로젝트에 해당 해시의 스냅숏 없음")
        return self._decode_snapshot(row)

    def list_snapshots(self, project_id: Any) -> list[SnapshotInfo]:
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.row_factory = class_row(SnapshotInfo)
            cur.execute(_SNAPSHOT_LIST, (pid,))
            return cur.fetchall()

    # -- 변경 기록 -------------------------------------------------------------

    def add_change_log(
        self, project_id: Any, to_snapshot: Any, entries: list[Any], from_snapshot: Any = None
    ) -> ChangeLog:
        pid = _as_uuid(project_id, "project_id")
        to_id = _as_uuid(to_snapshot, "to_snapshot")
        from_id = _opt_uuid(from_snapshot, "from_snapshot")
        if not isinstance(entries, list):
            raise InvalidArgument("entries 는 list 여야 함")
        entries_json = self._json(entries, "entries")
        cid = uuid.uuid4()
        with self._tx() as cur:
            self._require_project(cur, pid)
            self._require_snapshot(cur, to_id, pid)
            if from_id is not None:
                self._require_snapshot(cur, from_id, pid)
            cur.row_factory = class_row(ChangeLog)
            cur.execute(_CHANGE_LOG_INSERT, (cid, pid, from_id, to_id, entries_json))
            return cur.fetchone()

    def list_change_logs(self, project_id: Any) -> list[ChangeLog]:
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.row_factory = class_row(ChangeLog)
            cur.execute(_CHANGE_LOG_LIST, (pid,))
            return cur.fetchall()

    # -- 문서 ------------------------------------------------------------------

    def put_doc(self, project_id: Any, kind: str, body: Any) -> tuple[Doc, bool]:
        """새 버전(최대+1)을 추가한다. 최신 버전과 body 가 같으면 새 버전을 만들지 않는다.

        동시 작성자 사이의 순서는 프로젝트 행 잠금(FOR NO KEY UPDATE)으로 정한다.
        반환: (문서, 새 버전을 만들었는지).
        """
        pid = _as_uuid(project_id, "project_id")
        if not isinstance(kind, str) or _KIND_RE.match(kind) is None:
            raise InvalidArgument("kind 는 소문자·숫자·밑줄 식별자여야 함")
        body_json = self._json(body, "body")
        digest = sha256_hex(body_json.encode("utf-8"))
        with self._tx() as cur:
            self._require_project(cur, pid, _PROJECT_LOCK_SHARED)
            cur.row_factory = class_row(Doc)
            cur.execute(_DOC_LATEST, (pid, kind))
            latest = cur.fetchone()
            if latest is not None and latest.sha256 == digest:
                return latest, False
            version = 1 if latest is None else latest.version + 1
            cur.execute(_DOC_INSERT, (pid, kind, version, body_json, digest))
            return cur.fetchone(), True

    def get_doc(self, project_id: Any, kind: str, version: int | None = None) -> Doc:
        """문서 하나 (version 을 주지 않으면 최신)."""
        pid = _as_uuid(project_id, "project_id")
        if not isinstance(kind, str):
            raise InvalidArgument("kind 는 문자열이어야 함")
        with self._tx() as cur:
            cur.row_factory = class_row(Doc)
            if version is None:
                cur.execute(_DOC_LATEST, (pid, kind))
            else:
                _check_int(version, "version", minimum=1)
                cur.execute(_DOC_GET, (pid, kind, version))
            row = cur.fetchone()
        if row is None:
            raise NotFound(f"문서 없음: {kind} (version {version})")
        return row

    def list_doc_versions(self, project_id: Any, kind: str) -> list[Doc]:
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.row_factory = class_row(Doc)
            cur.execute(_DOC_LIST, (pid, kind))
            return cur.fetchall()

    # -- 분석 실행 -------------------------------------------------------------

    def get_or_create_run(
        self,
        project_id: Any,
        sample_sha256: str,
        request: Any,
        engine_version: str,
        seed: int | None = None,
    ) -> tuple[AnalysisRun, bool]:
        """같은 (프로젝트, 표본 해시, 요청 해시, 엔진 버전, 시드)는 항상 같은 행이다.

        반환: (실행, 새로 만들었는지). 동시에 불러도 행은 하나만 생긴다.
        """
        pid = _as_uuid(project_id, "project_id")
        _check_sha(sample_sha256, "sample_sha256")
        _check_text(engine_version, "engine_version", max_len=200)
        _check_int(seed, "seed", allow_none=True)
        if seed is not None and seed >= 2**63:
            raise InvalidArgument("seed 는 2**63 미만이어야 함")
        request_json = self._json(request, "request")
        request_sha = sha256_hex(request_json.encode("utf-8"))
        rid = uuid.uuid4()
        with self._tx() as cur:
            self._require_project(cur, pid)
            cur.execute(_RUN_INSERT, (rid, pid, sample_sha256, request_json, request_sha, seed, engine_version))
            row = cur.fetchone()
            created = row is not None
            if row is None:
                cur.execute(_RUN_FIND, (pid, sample_sha256, request_sha, engine_version, seed))
                row = cur.fetchone()
                if row is None:  # pragma: no cover - ON CONFLICT 뒤에는 항상 보인다
                    raise StoreError("분석 실행 행을 찾지 못함")
            cur.execute(_RUN_GET, (row[0],))
            run = self._decode_run(cur.fetchone())
        return run, created

    @staticmethod
    def _decode_run(row: tuple) -> AnalysisRun:
        result = None if row[8] is None else bytes(row[8])
        if result is not None and sha256_hex(result) != row[9]:
            raise IntegrityError(f"분석 실행 {row[0]} 의 결과가 기록된 해시와 다름 (손상)")
        return AnalysisRun(*row[:8], result, *row[9:])

    def get_run(self, run_id: Any) -> AnalysisRun:
        """분석 실행을 읽는다. 결과 바이트는 result_sha256 으로 검증한다 (손상 → IntegrityError)."""
        rid = _as_uuid(run_id, "run_id")
        with self._tx() as cur:
            cur.execute(_RUN_GET, (rid,))
            row = cur.fetchone()
        if row is None:
            raise NotFound(f"분석 실행 없음: {rid}")
        return self._decode_run(row)

    def _run_not_updated(self, cur: psycopg.Cursor, rid: uuid.UUID) -> None:
        cur.execute(_RUN_STATUS, (rid,))
        row = cur.fetchone()
        if row is None:
            raise NotFound(f"분석 실행 없음: {rid}")
        raise ImmutableError(f"분석 실행 {rid} 은 이미 끝남 ({row[0]}); 바꿀 수 없음")

    def finish_run(self, run_id: Any, result: bytes, expected_sha256: str | None = None) -> AnalysisRun:
        """결과(정규 직렬화 바이트)를 기록하고 done 으로 바꾼다. 끝난 실행이면 ImmutableError."""
        rid = _as_uuid(run_id, "run_id")
        data = self._check_bytes(result, "result")
        digest = sha256_hex(data)
        if expected_sha256 is not None and expected_sha256 != digest:
            raise IntegrityError("결과 바이트의 해시가 expected_sha256 과 다름")
        with self._tx() as cur:
            cur.execute(_RUN_FINISH, (data, digest, rid))
            if cur.fetchone() is None:
                self._run_not_updated(cur, rid)
            cur.execute(_RUN_GET, (rid,))
            return self._decode_run(cur.fetchone())

    def fail_run(self, run_id: Any, error: dict[str, Any]) -> AnalysisRun:
        rid = _as_uuid(run_id, "run_id")
        error_json = self._json(_error_dict(error), "error")
        with self._tx() as cur:
            cur.execute(_RUN_FAIL, (error_json, rid))
            if cur.fetchone() is None:
                self._run_not_updated(cur, rid)
            cur.execute(_RUN_GET, (rid,))
            return self._decode_run(cur.fetchone())

    # -- 작업 큐 ---------------------------------------------------------------

    def enqueue(
        self, project_id: Any, kind: str, payload: Any, max_attempts: int = 2, run_id: Any = None
    ) -> Job:
        pid = _as_uuid(project_id, "project_id")
        if not isinstance(kind, str) or _JOB_KIND_RE.match(kind) is None:
            raise InvalidArgument("kind 는 소문자·숫자·밑줄·점 식별자여야 함")
        _check_int(max_attempts, "max_attempts", minimum=1)
        rid = _opt_uuid(run_id, "run_id")
        payload_json = self._json(payload, "payload")
        jid = uuid.uuid4()
        with self._tx() as cur:
            self._require_project(cur, pid)
            cur.row_factory = class_row(Job)
            cur.execute(_JOB_INSERT, (jid, pid, kind, payload_json, max_attempts, rid))
            return cur.fetchone()

    def get_job(self, job_id: Any) -> Job:
        jid = _as_uuid(job_id, "job_id")
        with self._tx() as cur:
            cur.row_factory = class_row(Job)
            cur.execute(_JOB_GET, (jid,))
            row = cur.fetchone()
        if row is None:
            raise NotFound(f"작업 없음: {jid}")
        return row

    def list_jobs(self, project_id: Any) -> list[Job]:
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.row_factory = class_row(Job)
            cur.execute(_JOB_LIST, (pid,))
            return cur.fetchall()

    def claim(self, worker_id: str) -> Job | None:
        """가장 오래된 queued 작업 하나를 running 으로 바꿔 반환한다 (없으면 None)."""
        _check_text(worker_id, "worker_id", max_len=200)
        with self._tx() as cur:
            cur.row_factory = class_row(Job)
            cur.execute(_JOB_CLAIM, (worker_id,))
            return cur.fetchone()

    def heartbeat(self, job_id: Any, worker_id: str, progress: int, total: int | None = None) -> bool:
        """진행 상황을 기록한다. 소유권을 잃었거나 취소 요청이 있으면 False."""
        jid = _as_uuid(job_id, "job_id")
        _check_int(progress, "progress")
        _check_int(total, "total", allow_none=True)
        with self._tx() as cur:
            cur.execute(_JOB_HEARTBEAT, (progress, total, jid, worker_id))
            row = cur.fetchone()
        return row is not None and not row[0]

    def _illegal(self, cur: psycopg.Cursor, jid: uuid.UUID, action: str, expected: str) -> None:
        cur.execute(_JOB_STATUS, (jid,))
        row = cur.fetchone()
        if row is None:
            raise NotFound(f"작업 없음: {jid}")
        raise IllegalTransition(
            f"작업 {jid}: {action} 불가 (현재 상태 {row[0]}, 기대: {expected})"
        )

    def finish(self, job_id: Any, worker_id: str, result: Any = None, run_id: Any = None) -> Job:
        jid = _as_uuid(job_id, "job_id")
        rid = _opt_uuid(run_id, "run_id")
        result_json = None if result is None else self._json(result, "result")
        with self._tx() as cur:
            cur.row_factory = class_row(Job)
            cur.execute(_JOB_FINISH, (result_json, rid, jid, worker_id))
            row = cur.fetchone()
            if row is None:
                cur.row_factory = tuple_row
                self._illegal(cur, jid, "finish", "running, 이 워커 소유")
            return row

    def fail(self, job_id: Any, worker_id: str, error: dict[str, Any]) -> Job:
        jid = _as_uuid(job_id, "job_id")
        error_json = self._json(_error_dict(error), "error")
        with self._tx() as cur:
            cur.row_factory = class_row(Job)
            cur.execute(_JOB_FAIL, (error_json, jid, worker_id))
            row = cur.fetchone()
            if row is None:
                cur.row_factory = tuple_row
                self._illegal(cur, jid, "fail", "running, 이 워커 소유")
            return row

    def request_cancel(self, job_id: Any) -> Job:
        """queued 이면 바로 cancelled, running 이면 cancel_requested 를 켠다. 끝난 작업이면 IllegalTransition."""
        jid = _as_uuid(job_id, "job_id")
        with self._tx() as cur:
            cur.row_factory = class_row(Job)
            cur.execute(_JOB_REQUEST_CANCEL, (jid,))
            row = cur.fetchone()
            if row is None:
                cur.row_factory = tuple_row
                self._illegal(cur, jid, "request_cancel", "queued 또는 running")
            return row

    def ack_cancel(self, job_id: Any, worker_id: str) -> Job:
        """워커가 취소 요청을 받아 멈췄음을 기록한다 (running + 소유 + cancel_requested → cancelled)."""
        jid = _as_uuid(job_id, "job_id")
        with self._tx() as cur:
            cur.row_factory = class_row(Job)
            cur.execute(_JOB_ACK_CANCEL, (jid, worker_id))
            row = cur.fetchone()
            if row is None:
                cur.row_factory = tuple_row
                self._illegal(cur, jid, "ack_cancel", "running, 이 워커 소유, 취소 요청됨")
            return row

    def requeue_stale(self, timeout_s: float) -> list[Job]:
        """heartbeat 가 timeout_s 초보다 오래된 running 작업을 되돌린다.

        attempts+1 < max_attempts → queued (attempts+1), 아니면 failed. 취소 요청이 있던
        작업은 cancelled. 바뀐 작업 목록을 반환한다.
        """
        if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or timeout_s < 0:
            raise InvalidArgument("timeout_s 는 0 이상의 수여야 함")
        error_json = canonical_json({"type": "StaleHeartbeat", "message": "heartbeat 시간 초과, 시도 횟수 소진"})
        with self._tx() as cur:
            cur.row_factory = class_row(Job)
            cur.execute(_JOB_REQUEUE_STALE, (error_json, float(timeout_s)))
            return cur.fetchall()

    # -- 감사 기록 -------------------------------------------------------------

    def append_audit(self, action: str, detail: dict[str, Any] | None = None, project_id: Any = None) -> None:
        """감사 기록을 추가한다. detail 에 자료 값을 넣지 말 것 (호출자 책임)."""
        if not isinstance(action, str) or _ACTION_RE.match(action) is None:
            raise InvalidArgument("action 은 소문자·숫자·밑줄·점 식별자여야 함")
        detail = {} if detail is None else detail
        if not isinstance(detail, dict):
            raise InvalidArgument("detail 은 dict 여야 함")
        detail_json = self._json(detail, "detail")
        pid = _opt_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.execute(_AUDIT_INSERT, (uuid.uuid4(), pid, action, detail_json))

    def list_audit(self, project_id: Any = None) -> list[AuditEntry]:
        with self._tx() as cur:
            cur.row_factory = class_row(AuditEntry)
            if project_id is None:
                cur.execute(_AUDIT_LIST_ALL)
            else:
                cur.execute(_AUDIT_LIST_PROJECT, (_as_uuid(project_id, "project_id"),))
            return cur.fetchall()
