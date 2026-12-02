"""저장소 API (동기). ``Store`` 가 psycopg_pool.ConnectionPool 을 갖는다.

규칙
- 공개 메서드 하나 = 트랜잭션 하나.
- 모든 SQL 은 이 파일 안의 고정 문자열이며 값은 전부 ``%s`` 자리표시자로 넘긴다.
  식별자(표·열 이름)도 고정 문자열이다. f-string, %, .format, + 로 SQL 을 만들지 않는다.
- JSON 열은 canonical_json(키 정렬)으로 넣는다. 해시가 안정적이다.
- 바이트·JSON 크기 한도(기본 200 MB)를 넘으면 PayloadTooLarge.
- 오류 메시지에는 DSN 이나 자료 값을 넣지 않는다. 드라이버 오류는 SQLSTATE 만 남긴다.
- 저장 암호화 (T-32): 응답 자료가 들어갈 수 있는 열은 프로젝트 데이터 키로 AES-256-GCM 암호화한다
  (``ENCRYPTED_COLUMNS``; store.crypto 의 봉투 형식, AAD = project_id|표|행 id|열). 키는 데이터베이스 밖의
  키 저장소(store.keystore)에만 있다. 해시 열은 평문 정규 바이트의 해시이며 복호화 뒤에 검증한다.
  키가 없거나 맞지 않으면 KeyUnavailable (프로젝트 id 만).
- T-43: 프로젝트 이름도 암호화한다. 업로드·스냅숏의 sha256 과 분석 실행의 sample_sha256 열에는 평문 SHA-256 대신
  프로젝트 키의 HMAC (``DataKey.mac``) 을 두고, 평문 해시는 ``*_sealed`` 열에 봉인한다. 반환하는 데이터 클래스의
  sha256·sample_sha256 은 언제나 복호화한 평문 해시이며, 읽을 때 HMAC·내용과 대조한다. audit.detail 에는 평문 해시를
  두지 않는다 (``sha256_hmac`` 등).
"""

from __future__ import annotations

import dataclasses
import hmac
import json
import logging
import os
import re
import secrets
import threading
import uuid
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.rows import class_row
from psycopg_pool import ConnectionPool, PoolTimeout

from store.canonical import canonical_json, sha256_hex
from store.crypto import MAC_CONTENT, MAC_SAMPLE, DataKey, aad, doc_row_id, new_key_bytes
from store.errors import (
    IllegalTransition,
    ImmutableError,
    IntegrityError,
    InvalidArgument,
    KeyUnavailable,
    NotFound,
    PayloadTooLarge,
    QuotaExceeded,
    StoreConfigError,
    StoreConnectionError,
    StoreDatabaseError,
    StoreError,
)
from store.accounts import _PROJECT_COUNT_OWNER, AccountsMixin, JobLimits
from store.storage import ROW_OVERHEAD_BYTES, StorageMixin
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
from store.keystore import KeyStore

log = logging.getLogger("store")

DEFAULT_MAX_PAYLOAD_BYTES = 200 * 1024 * 1024
DSN_ENV = "ANALYSIS03_DSN"

_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_KIND_RE = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
_JOB_KIND_RE = re.compile(r"^[a-z][a-z0-9_.]{0,62}$")
_ACTION_RE = _JOB_KIND_RE
_MAX_NAME_LEN = 1024

# 암호화하는 열: 표 → [(열, 평문 형식)]. "bytes" = 바이트 그대로, "text" = UTF-8 문자열, "json" = 정규 JSON.
# 스냅숏 payload 의 평문은 zlib 압축본이다 (압축 → 암호화). doc 의 행 id 는 "kind/version".
ENCRYPTED_COLUMNS: dict[str, tuple[tuple[str, str], ...]] = {
    "project": (("name", "text"),),
    "upload": (("content", "bytes"), ("original_name", "text"), ("sha256_sealed", "text"), ("meta", "json")),
    "snapshot": (("payload", "bytes"), ("sha256_sealed", "text")),
    "change_log": (("entries", "json"),),
    "doc": (("body", "json"),),
    "analysis_run": (("result", "bytes"), ("request", "json"), ("error", "json"), ("sample_sha256_sealed", "text")),
    "job": (("result", "json"), ("error", "json")),
}
# audit.detail 의 평문 해시 키 → (HMAC 키, 용도) (T-43; store.encryption 의 데이터 단계와 같은 규칙)
_AUDIT_HASH_KEYS = {"sha256": ("sha256_hmac", MAC_CONTENT), "sample_hash": ("sample_hash_hmac", MAC_SAMPLE)}
KEY_UNAVAILABLE_NAME = "(암호 키를 찾을 수 없음)"  # 목록에서 이름을 복호화할 수 없는 프로젝트

# ---------------------------------------------------------------------------
# SQL (고정 문자열)
# ---------------------------------------------------------------------------

_SET_SEARCH_PATH = "SELECT set_config('search_path', %s, false)"

_PROJECT_INSERT = """
INSERT INTO project (id, name, settings, project_seed, key_id, owner_id)
VALUES (%s, %s, %s::jsonb, %s, %s, %s)
RETURNING id, name, settings, project_seed, created_at, updated_at, owner_id
"""
_PROJECT_GET = """
SELECT id, name, settings, project_seed, created_at, updated_at, owner_id FROM project WHERE id = %s
"""
_PROJECT_LIST = """
SELECT id, name, settings, project_seed, created_at, updated_at, owner_id FROM project
ORDER BY created_at, id
"""
# T-50: 한 사용자의 프로젝트만
_PROJECT_LIST_OWNER = """
SELECT id, name, settings, project_seed, created_at, updated_at, owner_id FROM project
WHERE owner_id = %s ORDER BY created_at, id
"""
_PROJECT_OWNER = "SELECT owner_id FROM project WHERE id = %s"
_PROJECT_UPDATE = """
UPDATE project
SET name = COALESCE(%s, name), settings = COALESCE(%s::jsonb, settings), updated_at = now()
WHERE id = %s
RETURNING id, name, settings, project_seed, created_at, updated_at, owner_id
"""
_PROJECT_LOCK = "SELECT id FROM project WHERE id = %s FOR UPDATE"
_PROJECT_LOCK_SHARED = "SELECT id FROM project WHERE id = %s FOR NO KEY UPDATE"
_PROJECT_EXISTS = "SELECT id FROM project WHERE id = %s"
_PROJECT_DELETE = "DELETE FROM project WHERE id = %s"
_PROJECT_KEY_ID = "SELECT key_id FROM project WHERE id = %s"
_PROJECT_IDS = "SELECT id FROM project"
_AUDIT_DELETED_PROJECT_IDS = """
SELECT DISTINCT detail->>'project_id' FROM audit
WHERE project_id IS NULL AND action IN ('project.delete', 'key.delete_failed') AND detail ? 'project_id'
"""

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
INSERT INTO upload (id, project_id, kind, original_name, sha256, size_bytes, content, sha256_sealed, meta)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
RETURNING created_at
"""
_UPLOAD_GET = """
SELECT id, project_id, kind, original_name, sha256, size_bytes, content, created_at, sha256_sealed, meta
FROM upload WHERE id = %s
"""
_UPLOAD_LIST = """
SELECT id, project_id, kind, original_name, sha256, size_bytes, created_at, sha256_sealed, meta
FROM upload WHERE project_id = %s ORDER BY created_at, id
"""

_SNAPSHOT_INSERT = """
INSERT INTO snapshot (id, project_id, step, parent_id, sha256, payload, n_rows, n_cols, sha256_sealed)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (project_id, sha256) DO NOTHING
RETURNING id, project_id, step, parent_id, sha256, n_rows, n_cols, created_at, sha256_sealed
"""
_SNAPSHOT_INFO_BY_SHA = """
SELECT id, project_id, step, parent_id, sha256, n_rows, n_cols, created_at, sha256_sealed
FROM snapshot WHERE project_id = %s AND sha256 = %s
"""
_SNAPSHOT_INFO = """
SELECT id, project_id, step, parent_id, sha256, n_rows, n_cols, created_at, sha256_sealed
FROM snapshot WHERE id = %s
"""
_SNAPSHOT_GET = """
SELECT id, project_id, step, parent_id, sha256, payload, n_rows, n_cols, created_at, sha256_sealed
FROM snapshot WHERE id = %s
"""
_SNAPSHOT_GET_BY_SHA = """
SELECT id, project_id, step, parent_id, sha256, payload, n_rows, n_cols, created_at, sha256_sealed
FROM snapshot WHERE project_id = %s AND sha256 = %s
"""
_SNAPSHOT_LIST = """
SELECT id, project_id, step, parent_id, sha256, n_rows, n_cols, created_at, sha256_sealed
FROM snapshot WHERE project_id = %s ORDER BY created_at, step, id
"""
_SNAPSHOT_IN_PROJECT = "SELECT id FROM snapshot WHERE id = %s AND project_id = %s"

_CHANGE_LOG_INSERT = """
INSERT INTO change_log (id, project_id, from_snapshot, to_snapshot, entries, prev_id)
VALUES (%s, %s, %s, %s, %s, %s)
RETURNING created_at
"""
_CHANGE_LOG_LIST = """
SELECT id, project_id, from_snapshot, to_snapshot, entries, created_at, prev_id
FROM change_log WHERE project_id = %s ORDER BY created_at, id
"""
# T-55: 스냅숏으로 가는 가장 나중 변경 기록 행
_CHANGE_LOG_LATEST_TO = """
SELECT id, project_id, from_snapshot, to_snapshot, created_at, prev_id
FROM change_log WHERE project_id = %s AND to_snapshot = %s ORDER BY created_at DESC, id DESC LIMIT 1
"""
_CHANGE_LOG_IN_PROJECT = "SELECT id FROM change_log WHERE id = %s AND project_id = %s"
# T-55: 덧붙여 저장한 변경 기록 사슬 (가장 오래된 행부터). 같은 프로젝트의 행만 따라간다.
_CHANGE_LOG_CHAIN = """
WITH RECURSIVE chain(id, prev_id, entries, depth) AS (
    SELECT id, prev_id, entries, 0 FROM change_log WHERE id = %s AND project_id = %s
    UNION ALL
    SELECT c.id, c.prev_id, c.entries, chain.depth + 1
    FROM change_log c JOIN chain ON c.id = chain.prev_id
    WHERE c.project_id = %s AND chain.depth < 100000
)
SELECT id, prev_id, entries FROM chain ORDER BY depth DESC
"""
_SNAPSHOT_EXISTS_SHA = "SELECT id FROM snapshot WHERE project_id = %s AND sha256 = %s"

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
VALUES (%s, %s, %s, %s, %s)
RETURNING created_at
"""
# T-55: 종류마다 최근 DOC_KEEP_VERSIONS 개만 (같은 트랜잭션에서 오래된 것을 지움)
_DOC_PRUNE = "DELETE FROM doc WHERE project_id = %s AND kind = %s AND version <= %s"
DOC_KEEP_VERSIONS = 20

_RUN_INSERT = """
INSERT INTO analysis_run
    (id, project_id, sample_sha256, request, request_sha256, seed, engine_version, sample_sha256_sealed)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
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
       result, result_sha256, error, created_at, finished_at, sample_sha256_sealed
FROM analysis_run WHERE id = %s
"""
_RUN_STATUS = "SELECT status FROM analysis_run WHERE id = %s"
_RUN_PROJECT = "SELECT project_id FROM analysis_run WHERE id = %s"
_RUN_FINISH = """
UPDATE analysis_run SET status = 'done', result = %s, result_sha256 = %s, finished_at = now()
WHERE id = %s AND status = 'pending'
RETURNING id
"""
_RUN_FAIL = """
UPDATE analysis_run SET status = 'failed', error = %s, finished_at = now()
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
_JOB_ACTIVE_WITH_RUN = """
SELECT id, project_id, kind, payload, status, progress, total, attempts, max_attempts,
       locked_by, locked_at, heartbeat_at, cancel_requested, error, result, run_id,
       created_at, started_at, finished_at
FROM job WHERE project_id = %s AND run_id IS NOT NULL AND status IN ('queued', 'running') ORDER BY created_at, id
"""
_JOB_STATUS = "SELECT status, locked_by, cancel_requested FROM job WHERE id = %s"
_JOB_PROJECT = "SELECT project_id FROM job WHERE id = %s"
_JOB_SET_ERROR = "UPDATE job SET error = %s WHERE id = %s AND status = 'failed'"
# queued 작업 하나를 잠그고 running 으로 바꾼다 (다른 워커가 잠근 행은 건너뜀).
# T-50 공정한 순서 (사용자 사이 돌아가며): 실행 중인 작업이 가장 적은 소유자 → 그중 가장 오래전에 작업을 시작한
# 소유자 (최근 하루 기준; 기록 없음이 먼저) → 그 소유자의 가장 오래된 작업. 소유자가 없는 프로젝트(launch·local
# 모드)는 소유자 하나로 본다 (그때는 예전과 같은 가장 오래된 것 먼저). 소유자마다 동시 실행 한도
# (quota_overrides.jobs_running 또는 인자의 기본값)를 넘는 작업은 건너뛴다. 동시에 부르는 claim 이 같은 소유자의
# 실행 수를 함께 보고 한도를 넘기지 않도록 트랜잭션 권고 잠금(_CLAIM_LOCK)으로 claim 을 한 줄로 세운다.
# T-52: 맨 앞 기준으로 우선 종류(기본 업로드 읽기 "ingest")를 먼저 — 다른 사용자들의 분석 작업 수백 개 뒤에서 업로드가
# 굶지 않게 (ingest 는 사용자마다 대기 3개까지라 이 우선으로 대기열을 독차지할 수 없다).
_CLAIM_LOCK = "SELECT pg_advisory_xact_lock(%s)"
_CLAIM_LOCK_KEY = 0x0A03_0050
_JOB_CLAIM = """
UPDATE job
SET status = 'running', locked_by = %s, locked_at = now(), heartbeat_at = now(),
    started_at = COALESCE(started_at, now())
WHERE id = (
    WITH stats AS (
        SELECT p.owner_id,
               count(*) FILTER (WHERE j.status = 'running') AS n_running,
               max(j.started_at) AS last_started
        FROM job j JOIN project p ON p.id = j.project_id
        WHERE j.status = 'running' OR j.started_at > now() - interval '1 day'
        GROUP BY p.owner_id
    )
    SELECT j.id
    FROM job j
    JOIN project p ON p.id = j.project_id
    LEFT JOIN app_user u ON u.id = p.owner_id
    LEFT JOIN stats s ON s.owner_id IS NOT DISTINCT FROM p.owner_id
    WHERE j.status = 'queued' AND (%s::text[] IS NULL OR j.kind = ANY(%s::text[]))
      AND (p.owner_id IS NULL OR %s::int IS NULL
           OR COALESCE(s.n_running, 0) < COALESCE((u.quota_overrides->>'jobs_running')::int, %s::int))
    ORDER BY (j.kind = ANY(%s::text[]) AND NOT EXISTS (
                 SELECT 1 FROM job j2 JOIN project p2 ON p2.id = j2.project_id
                 WHERE j2.kind = j.kind AND p2.owner_id IS NOT DISTINCT FROM p.owner_id
                   AND (j2.status = 'running'
                        OR (j2.status = 'queued' AND (j2.created_at, j2.id) < (j.created_at, j.id))))) DESC,
             COALESCE(s.n_running, 0), s.last_started NULLS FIRST, j.created_at, j.id
    FOR UPDATE OF j SKIP LOCKED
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
UPDATE job SET status = 'done', result = %s, run_id = COALESCE(%s, run_id),
    finished_at = now()
WHERE id = %s AND status = 'running' AND locked_by = %s
RETURNING id, project_id, kind, payload, status, progress, total, attempts, max_attempts,
          locked_by, locked_at, heartbeat_at, cancel_requested, error, result, run_id,
          created_at, started_at, finished_at
"""
_JOB_FAIL = """
UPDATE job SET status = 'failed', error = %s, finished_at = now()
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
# failed 가 된 작업의 error (암호화) 는 같은 트랜잭션에서 행마다 따로 넣는다 (프로젝트마다 키가 다름).
# F9: 워커 생존 기록 (행 하나; migrations/0004_worker_heartbeat.sql)
_WORKER_TOUCH = """
INSERT INTO worker_heartbeat (id, seen_at) VALUES (1, now())
ON CONFLICT (id) DO UPDATE SET seen_at = EXCLUDED.seen_at
"""
_WORKER_SEEN = "SELECT extract(epoch FROM (now() - seen_at))::float8 FROM worker_heartbeat WHERE id = 1"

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

_PROJECT_FINGERPRINT = """
SELECT (SELECT string_agg(kind || ':' || v::text, ',' ORDER BY kind)
        FROM (SELECT kind, max(version) AS v FROM doc WHERE project_id = %s GROUP BY kind) d),
       (SELECT count(*) FROM snapshot WHERE project_id = %s),
       (SELECT count(*) FROM change_log WHERE project_id = %s),
       (SELECT count(*) || ':' || count(*) FILTER (WHERE status IN ('queued', 'running')) || ':'
               || COALESCE(max(finished_at)::text, '-') || ':' || COALESCE(max(started_at)::text, '-')
        FROM job WHERE project_id = %s),
       (SELECT count(*) || ':' || count(*) FILTER (WHERE status = 'done') || ':'
               || COALESCE(max(finished_at)::text, '-') FROM analysis_run WHERE project_id = %s),
       (SELECT updated_at FROM project WHERE id = %s)
"""
_AUDIT_INSERT = """
INSERT INTO audit (id, project_id, action, detail, user_id) VALUES (%s, %s, %s, %s::jsonb, %s)
"""
_AUDIT_LIST_PROJECT = """
SELECT id, project_id, at, action, detail, user_id FROM audit WHERE project_id = %s ORDER BY at, id
"""
_AUDIT_LIST_ALL = "SELECT id, project_id, at, action, detail, user_id FROM audit ORDER BY at, id"


# ---------------------------------------------------------------------------
# 보조 함수
# ---------------------------------------------------------------------------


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


class Store(StorageMixin, AccountsMixin):
    """PostgreSQL 저장소. 스레드 안전 (연결 풀을 공유한다).

    ``keystore`` (store.keystore.KeyStore) 는 꼭 줘야 한다. 프로젝트 데이터 키는 처음 쓸 때 키 저장소에서 읽어
    ``project.key_id`` 와 대조한 뒤 이 객체의 메모리에 둔다 (프로세스가 끝나면 사라짐).
    """

    def __init__(
        self,
        dsn: str,
        *,
        keystore: KeyStore | None = None,
        schema: str | None = None,
        min_size: int = 1,
        max_size: int = 10,
        max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES,
        connect_timeout_s: float = 30.0,
    ) -> None:
        if not isinstance(dsn, str) or not dsn.strip():
            raise StoreConfigError("DSN 이 비어 있음")
        if not isinstance(keystore, KeyStore):
            raise StoreConfigError("keystore (store.keystore.KeyStore) 가 필요함 — 키 저장소 없이는 열지 않음")
        if isinstance(max_payload_bytes, bool) or not isinstance(max_payload_bytes, int) or max_payload_bytes < 1:
            raise StoreConfigError("max_payload_bytes 는 1 이상의 정수여야 함")
        if schema is not None and not isinstance(schema, str):
            raise StoreConfigError("schema 는 문자열이어야 함")
        self.max_payload_bytes = max_payload_bytes
        self.schema = schema
        self.keystore = keystore
        self._keys: dict[uuid.UUID, DataKey] = {}
        self._keys_lock = threading.Lock()
        self._server_key_cache = None  # T-50: 계정 모드의 서버 키 (store.accounts)
        self._storage_init()  # T-55: 저장 용량 회계 (store.storage)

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

    def __repr__(self) -> str:  # DSN·키를 드러내지 않는다
        return f"<Store schema={self.schema!r} keystore={self.keystore.kind}>"

    def close(self) -> None:
        self._pool.close()
        self.forget_keys()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def encryption_info(self) -> dict[str, Any]:
        """암호화 상태 (경로·키 없음): {"enabled": True, "keystore": "windows" | "file" | "memory"}."""
        return {"enabled": True, "keystore": self.keystore.kind}

    def forget_keys(self) -> None:
        """메모리에 둔 데이터 키를 버린다 (다음에 쓸 때 키 저장소에서 다시 읽음)."""
        with self._keys_lock:
            self._keys.clear()
        self._server_key_cache = None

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

    # -- 암호화 ----------------------------------------------------------------

    def _key(self, cur: psycopg.Cursor, project_id: uuid.UUID) -> DataKey:
        """프로젝트 데이터 키 (메모리 → 키 저장소). project.key_id 와 맞지 않으면 KeyUnavailable."""
        with self._keys_lock:
            key = self._keys.get(project_id)
        if key is not None:
            return key
        with cur.connection.cursor() as c2:
            c2.execute(_PROJECT_KEY_ID, (project_id,))
            row = c2.fetchone()
        if row is None:
            raise NotFound(f"프로젝트 없음: {project_id}")
        if row[0] is None:
            # 0001 시절의 프로젝트 (store.encryption.encrypt_existing 를 아직 돌리지 않음)
            raise KeyUnavailable(project_id)
        key = DataKey(project_id, self.keystore.get(project_id))
        if not hmac.compare_digest(key.key_id, bytes(row[0])):
            raise KeyUnavailable(project_id)
        with self._keys_lock:
            self._keys[project_id] = key
        return key

    @staticmethod
    def _seal(key: DataKey, table: str, row_id: Any, column: str, plaintext: bytes) -> bytes:
        return key.seal(plaintext, aad(key.project_id, table, row_id, column))

    @staticmethod
    def _open(key: DataKey, table: str, row_id: Any, column: str, envelope: Any) -> bytes:
        return key.open(bytes(envelope), aad(key.project_id, table, row_id, column), f"{table}.{column} {row_id}")

    def _open_json(self, key: DataKey, table: str, row_id: Any, column: str, envelope: Any) -> Any:
        if envelope is None:
            return None
        data = self._open(key, table, row_id, column, envelope)
        try:
            return json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise IntegrityError(f"{table}.{column} {row_id}: 복호화한 값이 JSON 이 아님 (손상)") from None

    def _open_text(self, key: DataKey, table: str, row_id: Any, column: str, envelope: Any) -> str:
        try:
            return self._open(key, table, row_id, column, envelope).decode("utf-8")
        except UnicodeDecodeError:
            raise IntegrityError(f"{table}.{column} {row_id}: 복호화한 값이 UTF-8 이 아님 (손상)") from None

    def _open_sha(self, key: DataKey, table: str, row_id: Any, column: str, envelope: Any, stored_mac: str,
                  label: str) -> str:
        """봉인한 평문 해시를 풀고 저장된 HMAC 와 대조한다 (T-43). 다르면 IntegrityError."""
        if envelope is None:
            raise IntegrityError(f"{table}.{column} {row_id}: 평문 해시가 봉인되지 않음 (encrypt_existing 을 돌리지 않음)")
        plain = self._open_text(key, table, row_id, column, envelope)
        if _SHA_RE.match(plain) is None or not hmac.compare_digest(key.mac(label, plain), stored_mac):
            raise IntegrityError(f"{table}.{column} {row_id}: 해시 HMAC 이 맞지 않음 (손상)")
        return plain

    def _project_from_row(self, cur: psycopg.Cursor, row: tuple, *, tolerant: bool = False) -> Project:
        """프로젝트 행 → Project (이름 복호화). tolerant=True 이면 키를 쓸 수 없을 때 이름 대신 안내 문구."""
        pid = row[0]
        try:
            name = self._open_text(self._key(cur, pid), "project", pid, "name", row[1])
        except KeyUnavailable:
            if not tolerant:
                raise
            name = KEY_UNAVAILABLE_NAME
        return Project(pid, name, row[2], row[3], row[4], row[5], row[6] if len(row) > 6 else None)

    @staticmethod
    def _audit(cur: psycopg.Cursor, project_id: uuid.UUID | None, action: str, detail: dict,
               user_id: uuid.UUID | None = None) -> None:
        cur.execute(_AUDIT_INSERT, (uuid.uuid4(), project_id, action, canonical_json(detail), user_id))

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
        self, name: str, settings: dict[str, Any] | None = None, project_seed: int | None = None,
        *, owner_id: Any = None, max_projects: int | None = None,
    ) -> Project:
        """프로젝트와 그 데이터 키(32 무작위 바이트)를 만든다.

        T-50: ``owner_id`` = 계정 모드의 소유자. ``max_projects`` 를 주면 그 소유자의 프로젝트가 이미 그만큼 있을 때
        QuotaExceeded("project_quota") (소유자별 권고 잠금 아래에서 세므로 동시에 만들어도 넘지 않는다).

        키는 프로젝트 행을 넣은 트랜잭션 안에서 키 저장소에 쓴다: 키를 쓰지 못하면 행도 남지 않고, 커밋이
        실패하면 쓴 키를 지운다.
        """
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
        owner = _opt_uuid(owner_id, "owner_id")
        pid = uuid.uuid4()
        key = DataKey(pid, new_key_bytes())
        key_written = False
        try:
            with self._tx() as cur:
                if owner is not None and max_projects is not None:
                    self._lock_owner(cur, owner)
                    cur.execute(_PROJECT_COUNT_OWNER, (owner,))
                    n = int(cur.fetchone()[0])
                    if n >= max_projects:
                        raise QuotaExceeded("project_quota", {"limit": max_projects, "used": n})
                sealed = self._seal(key, "project", pid, "name", name.encode("utf-8"))
                if owner is not None:  # T-55: 저장 용량 회계 (store.storage)
                    self._account(cur, None, len(sealed) + len(settings_json) + ROW_OVERHEAD_BYTES, owner=owner)
                cur.execute(_PROJECT_INSERT, (pid, sealed, settings_json, project_seed, key.key_id, owner))
                row = cur.fetchone()
                project = Project(row[0], name, row[2], row[3], row[4], row[5], row[6])
                self._audit(cur, pid, "project.create", {})
                self.keystore.create(pid, key.raw())
                key_written = True
        except BaseException:
            if key_written:
                try:
                    self.keystore.delete(pid)
                except Exception as exc:  # 고아 키: purge_orphan_keys(include_unrecorded=True) 로 지움
                    log.warning("프로젝트 만들기 실패 뒤 키를 지우지 못함: %s", type(exc).__name__)
            raise
        with self._keys_lock:
            self._keys[pid] = key
        return project

    def get_project(self, project_id: Any) -> Project:
        """프로젝트 하나 (이름 복호화; 키를 쓸 수 없으면 KeyUnavailable)."""
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.execute(_PROJECT_GET, (pid,))
            row = cur.fetchone()
            if row is None:
                raise NotFound(f"프로젝트 없음: {pid}")
            return self._project_from_row(cur, row)

    def list_projects(self, owner_id: Any = None) -> list[Project]:
        """모든 프로젝트. 키를 쓸 수 없는 프로젝트는 이름 대신 ``KEY_UNAVAILABLE_NAME`` (목록 전체가 실패하지 않게).
        T-50: ``owner_id`` 를 주면 그 사용자의 프로젝트만."""
        with self._tx() as cur:
            if owner_id is None:
                cur.execute(_PROJECT_LIST)
            else:
                cur.execute(_PROJECT_LIST_OWNER, (_as_uuid(owner_id, "owner_id"),))
            rows = cur.fetchall()
            return [self._project_from_row(cur, r, tolerant=True) for r in rows]

    def project_owner(self, project_id: Any) -> uuid.UUID | None:
        """T-50: 프로젝트의 소유자 id (없으면 None). 프로젝트가 없으면 NotFound. 이름을 복호화하지 않는다 (키 불필요)."""
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.execute(_PROJECT_OWNER, (pid,))
            row = cur.fetchone()
        if row is None:
            raise NotFound(f"프로젝트 없음: {pid}")
        return row[0]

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
            self._require_project(cur, pid)
            sealed = None
            if name is not None:
                sealed = self._seal(self._key(cur, pid), "project", pid, "name", name.encode("utf-8"))
            self._account(cur, pid, (0 if sealed is None else len(sealed))
                          + (0 if settings_json is None else len(settings_json)))  # T-55 (덮어쓰기: 넉넉히 잼)
            cur.execute(_PROJECT_UPDATE, (sealed, settings_json, pid))
            row = cur.fetchone()
            if row is None:
                raise NotFound(f"프로젝트 없음: {pid}")
            self._audit(cur, pid, "project.update", {"name": name is not None, "settings": settings is not None})
            return self._project_from_row(cur, row)

    def delete_project(self, project_id: Any) -> dict[str, int]:
        """프로젝트와 딸린 행을 모두 지우고 (트랜잭션 하나) 이어서 데이터 키를 지운다 (crypto-shredding).

        반환: 표별 지운 행 수 + ``key`` (지운 키 수 0/1) + ``key_delete_failed`` (0/1).
        행을 먼저 지우고 커밋한 뒤 키를 지운다 (키를 먼저 지우면 행 삭제가 실패할 때 자료만 남고 읽을 수 없게
        된다). 키를 지우지 못하면 감사 기록 ``key.delete_failed`` 를 남기고 ``key_delete_failed`` = 1 을 돌려준다
        (``purge_orphan_keys()`` 가 다시 시도한다). 지운 뒤에는 이 프로젝트가 든 옛 데이터베이스 백업을 복원해도
        (키 묶음 없이) 복호화할 수 없다.
        """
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
        with self._keys_lock:
            self._keys.pop(pid, None)
        deleted, failed = self._delete_key(pid, "project.delete")
        counts["key"] = 1 if deleted else 0
        counts["key_delete_failed"] = 1 if failed else 0
        return counts

    def _delete_key(self, pid: uuid.UUID, reason: str) -> tuple[bool, bool]:
        """키 저장소에서 키를 지운다. 반환 (지웠는지, 실패했는지). 실패하면 감사 기록을 남긴다."""
        try:
            return bool(self.keystore.delete(pid)), False
        except Exception as exc:
            log.warning("프로젝트 %s 의 데이터 키를 지우지 못함: %s", pid, type(exc).__name__)
            try:
                with self._tx() as cur:
                    self._audit(cur, None, "key.delete_failed",
                                {"project_id": str(pid), "reason": reason, "error_type": type(exc).__name__})
            except StoreError as exc2:
                log.warning("key.delete_failed 감사 기록을 남기지 못함: %s", type(exc2).__name__)
            return False, True

    def purge_orphan_keys(self, *, include_unrecorded: bool = False) -> dict[str, list[str]]:
        """프로젝트 행이 없는 키를 키 저장소에서 지운다 (유지보수).

        기본은 이 데이터베이스의 감사 기록(``project.delete``, ``key.delete_failed``)에 지운 것으로 남은
        프로젝트의 키만 지운다. ``include_unrecorded=True`` 면 키 저장소의 모든 키 중 이 데이터베이스에 프로젝트가
        없는 키도 지운다 — 같은 키 저장소를 다른 데이터베이스(예: 복원 시험용)가 함께 쓰면 그쪽 키도 지우므로
        주의. 반환: {"deleted": [...], "failed": [...]} (프로젝트 id).
        """
        with self._tx() as cur:
            cur.execute(_PROJECT_IDS)
            existing = {r[0] for r in cur.fetchall()}
            cur.execute(_AUDIT_DELETED_PROJECT_IDS)
            recorded = set()
            for (text,) in cur.fetchall():
                try:
                    recorded.add(uuid.UUID(text))
                except (TypeError, ValueError):
                    continue
        candidates = set(recorded)
        if include_unrecorded:
            candidates |= set(self.keystore.list_ids())
        out: dict[str, list[str]] = {"deleted": [], "failed": []}
        for pid in sorted(candidates - existing, key=str):
            if not self.keystore.has(pid):
                continue
            deleted, failed = self._delete_key(pid, "purge_orphan_keys")
            if failed:
                out["failed"].append(str(pid))
            elif deleted:
                out["deleted"].append(str(pid))
                with self._tx() as cur:
                    self._audit(cur, None, "key.purge", {"project_id": str(pid)})
        return out

    # -- 업로드 ----------------------------------------------------------------

    def add_upload(self, project_id: Any, kind: str, original_name: str, content: bytes,
                   meta: dict[str, Any] | None = None, *, storage=None, job=None) -> UploadInfo:
        """원본 파일 바이트를 저장한다 (내용·파일 이름·meta 암호화). original_name 은 저장만 하고 경로에 쓰지 않는다.

        meta (T-43): 업로드 요청의 부가 정보 (예: {"sheet", "encoding"}; 시트 이름은 감사 기록에 두지 않는다).
        storage (T-52): store.accounts.StorageLimits — 주면 소유자별·사이트 권고 잠금 아래에서 저장 용량을 세고 같은
        트랜잭션에서 넣는다 (동시에 올려도 한도를 넘지 않음). 넘으면 QuotaExceeded("storage_quota" | "site_storage_full").
        job (T-53): ``(작업 종류, payload dict, max_attempts, JobLimits | None)`` 을 주면 같은 트랜잭션에서 그 작업을 넣는다
        (payload 의 ``upload_id`` 는 새 업로드 id 로 채움). 작업 한도에 걸리면 업로드도 저장하지 않는다 — "저장은 되었는데
        작업은 거부" 되어 쓸 수 없는 업로드가 저장 용량을 차지하는 일이 없다. job 을 주면 반환은 ``(UploadInfo, Job)``.
        """
        pid = _as_uuid(project_id, "project_id")
        if kind not in UPLOAD_KINDS:
            raise InvalidArgument(f"kind 는 {UPLOAD_KINDS} 중 하나여야 함")
        _check_text(original_name, "original_name")
        data = self._check_bytes(content, "content")
        if meta is not None and not isinstance(meta, dict):
            raise InvalidArgument("meta 는 dict 여야 함")
        meta_json = None if meta is None else self._json(meta, "meta")
        digest = sha256_hex(data)
        uid = uuid.uuid4()
        with self._tx() as cur:
            self._require_project(cur, pid)
            key = self._key(cur, pid)
            name_env = self._seal(key, "upload", uid, "original_name", original_name.encode("utf-8"))
            content_env = self._seal(key, "upload", uid, "content", data)
            sha_env = self._seal(key, "upload", uid, "sha256_sealed", digest.encode("ascii"))
            meta_env = None if meta_json is None else self._seal(key, "upload", uid, "meta", meta_json.encode("utf-8"))
            mac = key.mac(MAC_CONTENT, digest)
            adding = (len(content_env) + len(name_env) + len(sha_env) + (0 if meta_env is None else len(meta_env))
                      + ROW_OVERHEAD_BYTES + (0 if job is None else 2 * ROW_OVERHEAD_BYTES))
            if storage is not None:  # 예전 호출 (한도를 직접 줌) — 같은 회계 함수
                self._check_storage(cur, pid, storage, adding)
            else:
                self._account(cur, pid, adding, daily=True)  # T-55; T-56 (N4) 하루 쓰기 예산
            cur.execute(_UPLOAD_INSERT, (uid, pid, kind, name_env, mac, len(data), content_env, sha_env, meta_env))
            created_at = cur.fetchone()[0]
            self._audit(
                cur, pid, "upload.add",
                {"upload_id": str(uid), "kind": kind, "size_bytes": len(data), "sha256_hmac": mac},
            )
            new_job = None
            if job is not None:
                job_kind, job_payload, job_attempts, job_limits = job
                if not isinstance(job_kind, str) or _JOB_KIND_RE.match(job_kind) is None \
                        or not isinstance(job_payload, dict):
                    raise InvalidArgument("job 은 (종류, payload dict, max_attempts, limits)")
                _check_int(job_attempts, "max_attempts", minimum=1)
                if job_limits is not None:
                    self._check_job_limits(cur, pid, job_limits, 1, job_kind)
                payload_json = self._json({**job_payload, "upload_id": str(uid)}, "payload")
                cur.execute(_JOB_INSERT, (uuid.uuid4(), pid, job_kind, payload_json, job_attempts, None))
                new_job = self._decode_job(cur, cur.fetchone())
        info = UploadInfo(uid, pid, kind, original_name, digest, len(data), created_at,
                          None if meta_json is None else json.loads(meta_json))
        return info if job is None else (info, new_job)

    def get_upload(self, upload_id: Any) -> Upload:
        uid = _as_uuid(upload_id, "upload_id")
        with self._tx() as cur:
            cur.execute(_UPLOAD_GET, (uid,))
            row = cur.fetchone()
            if row is None:
                raise NotFound(f"업로드 없음: {uid}")
            key = self._key(cur, row[1])
            name = self._open_text(key, "upload", uid, "original_name", row[3])
            content = self._open(key, "upload", uid, "content", row[6])
            sha = self._open_sha(key, "upload", uid, "sha256_sealed", row[8], row[4], MAC_CONTENT)
            meta = self._open_json(key, "upload", uid, "meta", row[9])
        if sha256_hex(content) != sha or len(content) != row[5]:
            raise IntegrityError(f"업로드 {uid} 의 내용이 기록된 해시와 다름 (손상)")
        return Upload(row[0], row[1], row[2], name, sha, row[5], content, row[7], meta)

    def list_uploads(self, project_id: Any) -> list[UploadInfo]:
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.execute(_UPLOAD_LIST, (pid,))
            rows = cur.fetchall()
            if not rows:
                return []
            key = self._key(cur, pid)
            return [
                UploadInfo(r[0], r[1], r[2], self._open_text(key, "upload", r[0], "original_name", r[3]),
                           self._open_sha(key, "upload", r[0], "sha256_sealed", r[7], r[4], MAC_CONTENT),
                           r[5], r[6], self._open_json(key, "upload", r[0], "meta", r[8]))
                for r in rows
            ]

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
        change_log: tuple | None = None,
    ) -> tuple[SnapshotInfo, bool] | tuple[SnapshotInfo, bool, ChangeLog]:
        """정규 자료 바이트를 저장한다 (압축 → 암호화). 같은 프로젝트에 같은 해시가 있으면 기존 행을 반환한다.

        반환: (스냅숏 정보, 새로 만들었는지). T-54 (N10): ``change_log=(entries, from_snapshot)`` 를 주면 그 스냅숏으로
        가는 변경 기록도 **같은 트랜잭션에서** 넣고 (스냅숏 정보, 새로 만들었는지, 변경 기록) 을 돌려준다 (둘 중 하나만
        남는 일이 없음).
        T-55: ``change_log=(entries, from_snapshot, (prev_log_id, n_prefix))`` — 덧붙여 저장: ``entries`` (원자료부터의 전체
        목록) 가운데 앞 ``n_prefix`` 개는 변경 기록 행 ``prev_log_id`` 의 사슬이 이미 가진 것이므로 새 행에는 그 뒤만 둔다
        (저장 바이트가 작업 수에 비례). 반환하는 변경 기록의 entries 는 전체 목록.
        """
        entries_json = None
        full_entries = None
        from_id = None
        prev_id = None
        if change_log is not None:
            if len(change_log) == 3:
                entries, from_snapshot, prev = change_log
            else:
                entries, from_snapshot = change_log
                prev = None
            if not isinstance(entries, list):
                raise InvalidArgument("entries 는 list 여야 함")
            full_entries = entries
            if prev is not None:
                prev_id = _as_uuid(prev[0], "prev_log_id")
                n_prefix = _check_int(prev[1], "n_prefix")
                if n_prefix > len(entries):
                    raise InvalidArgument("n_prefix 가 entries 보다 김")
                entries = entries[n_prefix:]
            entries_json = self._json(entries, "entries")
            from_id = _opt_uuid(from_snapshot, "from_snapshot")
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
            if from_id is not None:
                self._require_snapshot(cur, from_id, pid)
            if prev_id is not None:
                cur.execute(_CHANGE_LOG_IN_PROJECT, (prev_id, pid))
                if cur.fetchone() is None:
                    raise NotFound(f"이 프로젝트에 변경 기록 없음: {prev_id}")
            key = self._key(cur, pid)
            sealed = self._seal(key, "snapshot", sid, "payload", compressed)
            del compressed
            sha_env = self._seal(key, "snapshot", sid, "sha256_sealed", digest.encode("ascii"))
            mac = key.mac(MAC_CONTENT, digest)
            cur.execute(_SNAPSHOT_EXISTS_SHA, (pid, mac))
            exists = cur.fetchone() is not None
            # T-55: 저장 용량 회계 — 새로 넣을 바이트 (같은 내용의 스냅숏이 이미 있으면 변경 기록만)
            adding = 0 if exists else len(sealed) + len(sha_env) + ROW_OVERHEAD_BYTES
            if entries_json is not None:
                adding += len(entries_json.encode("utf-8")) + 28 + ROW_OVERHEAD_BYTES  # 28 = 봉투 (nonce + 태그)
            self._account(cur, pid, adding, daily=True)  # T-56 (N4)
            cur.execute(_SNAPSHOT_INSERT, (sid, pid, step, parent, mac, sealed, n_rows, n_cols, sha_env))
            row = cur.fetchone()
            created = row is not None
            if row is None:
                cur.execute(_SNAPSHOT_INFO_BY_SHA, (pid, mac))
                row = cur.fetchone()
            else:
                self._audit(
                    cur, pid, "snapshot.put",
                    {"snapshot_id": str(sid), "sha256_hmac": mac, "step": step, "n_rows": n_rows, "n_cols": n_cols},
                )
            info = self._snapshot_info(key, row)
            if entries_json is None:
                return info, created
            change = self._insert_change_log(cur, key, pid, info.id, from_id, entries_json, prev_id, full_entries)
        return info, created, change

    def _insert_change_log(self, cur, key: DataKey, pid: uuid.UUID, to_id: uuid.UUID, from_id, entries_json: str,
                           prev_id: uuid.UUID | None = None, full_entries: list | None = None):
        """변경 기록 행 하나 (부르는 쪽이 이미 _account 를 부름). 반환의 entries 는 full_entries (주면) — 덧붙인 행이면
        원자료부터의 전체 목록."""
        cid = uuid.uuid4()
        sealed = self._seal(key, "change_log", cid, "entries", entries_json.encode("utf-8"))
        cur.execute(_CHANGE_LOG_INSERT, (cid, pid, from_id, to_id, sealed, prev_id))
        created_at = cur.fetchone()[0]
        entries = json.loads(canonical_json(full_entries)) if full_entries is not None else json.loads(entries_json)
        return ChangeLog(cid, pid, from_id, to_id, entries, created_at, prev_id)

    def _snapshot_info(self, key: DataKey, row: tuple) -> SnapshotInfo:
        """(id, project_id, step, parent_id, sha256(HMAC), n_rows, n_cols, created_at, sha256_sealed) → 평문 해시."""
        sha = self._open_sha(key, "snapshot", row[0], "sha256_sealed", row[8], row[4], MAC_CONTENT)
        return SnapshotInfo(row[0], row[1], row[2], row[3], sha, row[5], row[6], row[7])

    def get_snapshot_info(self, snapshot_id: Any) -> SnapshotInfo:
        """스냅숏 메타데이터만 (내용을 풀지 않음; 평문 해시는 봉인 열에서). 캐시 조회용 (T-43)."""
        sid = _as_uuid(snapshot_id, "snapshot_id")
        with self._tx() as cur:
            cur.execute(_SNAPSHOT_INFO, (sid,))
            row = cur.fetchone()
            if row is None:
                raise NotFound(f"스냅숏 없음: {sid}")
            return self._snapshot_info(self._key(cur, row[1]), row)

    def _decode_snapshot(self, cur: psycopg.Cursor, row: tuple) -> Snapshot:
        sid = row[0]
        key = self._key(cur, row[1])
        sha = self._open_sha(key, "snapshot", sid, "sha256_sealed", row[9], row[4], MAC_CONTENT)
        compressed = self._open(key, "snapshot", sid, "payload", row[5])
        try:
            d = zlib.decompressobj()
            data = d.decompress(compressed, self.max_payload_bytes + 1)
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
        """스냅숏을 읽고 복호화·압축 해제 뒤 sha256 을 검증한다. 손상되었으면 IntegrityError."""
        sid = _as_uuid(snapshot_id, "snapshot_id")
        with self._tx() as cur:
            cur.execute(_SNAPSHOT_GET, (sid,))
            row = cur.fetchone()
            if row is None:
                raise NotFound(f"스냅숏 없음: {sid}")
            return self._decode_snapshot(cur, row)

    def get_snapshot_by_sha(self, project_id: Any, sha256: str) -> Snapshot:
        pid = _as_uuid(project_id, "project_id")
        _check_sha(sha256, "sha256")
        with self._tx() as cur:
            self._require_project(cur, pid)
            cur.execute(_SNAPSHOT_GET_BY_SHA, (pid, self._key(cur, pid).mac(MAC_CONTENT, sha256)))
            row = cur.fetchone()
            if row is None:
                raise NotFound("이 프로젝트에 해당 해시의 스냅숏 없음")
            return self._decode_snapshot(cur, row)

    def list_snapshots(self, project_id: Any) -> list[SnapshotInfo]:
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.execute(_SNAPSHOT_LIST, (pid,))
            rows = cur.fetchall()
            if not rows:
                return []
            key = self._key(cur, pid)
            return [self._snapshot_info(key, r) for r in rows]

    # -- 변경 기록 -------------------------------------------------------------

    def add_change_log(
        self, project_id: Any, to_snapshot: Any, entries: list[Any], from_snapshot: Any = None
    ) -> ChangeLog:
        """변경 기록 행 하나 (원자료부터의 전체 목록; prev 없음)."""
        pid = _as_uuid(project_id, "project_id")
        to_id = _as_uuid(to_snapshot, "to_snapshot")
        from_id = _opt_uuid(from_snapshot, "from_snapshot")
        if not isinstance(entries, list):
            raise InvalidArgument("entries 는 list 여야 함")
        entries_json = self._json(entries, "entries")
        with self._tx() as cur:
            self._require_project(cur, pid)
            self._require_snapshot(cur, to_id, pid)
            if from_id is not None:
                self._require_snapshot(cur, from_id, pid)
            key = self._key(cur, pid)
            self._account(cur, pid, len(entries_json.encode("utf-8")) + 28 + ROW_OVERHEAD_BYTES, daily=True)  # T-55; T-56 (N4)
            return self._insert_change_log(cur, key, pid, to_id, from_id, entries_json)

    def _chain_entries(self, cur, key: DataKey, pid: uuid.UUID, log_id: uuid.UUID) -> list:
        """T-55: 변경 기록 행의 원자료부터 전체 목록 (prev_id 사슬을 거슬러 이어 붙임)."""
        cur.execute(_CHANGE_LOG_CHAIN, (log_id, pid, pid))
        rows = cur.fetchall()
        if not rows or rows[-1][0] != log_id or rows[0][1] is not None:
            raise IntegrityError(f"변경 기록 {log_id} 의 사슬이 끊김 (손상)")
        out: list = []
        for rid, _prev, env in rows:
            part = self._open_json(key, "change_log", rid, "entries", env)
            if not isinstance(part, list):
                raise IntegrityError(f"변경 기록 {rid} 의 entries 가 목록이 아님 (손상)")
            out.extend(part)
        return out

    def latest_change_log(self, project_id: Any, to_snapshot: Any) -> ChangeLog | None:
        """T-55: 스냅숏으로 가는 가장 나중 변경 기록 (entries = 원자료부터 전체 목록). 없으면 None."""
        pid = _as_uuid(project_id, "project_id")
        sid = _as_uuid(to_snapshot, "to_snapshot")
        with self._tx() as cur:
            cur.execute(_CHANGE_LOG_LATEST_TO, (pid, sid))
            row = cur.fetchone()
            if row is None:
                return None
            key = self._key(cur, pid)
            entries = self._chain_entries(cur, key, pid, row[0])
        return ChangeLog(row[0], row[1], row[2], row[3], entries, row[4], row[5])

    def list_change_logs(self, project_id: Any) -> list[ChangeLog]:
        """모든 변경 기록 (entries = 원자료부터 전체 목록; 덧붙인 행은 사슬을 이어 붙임 — 유지보수·시험용)."""
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.execute(_CHANGE_LOG_LIST, (pid,))
            rows = cur.fetchall()
            if not rows:
                return []
            key = self._key(cur, pid)
            own = {r[0]: self._open_json(key, "change_log", r[0], "entries", r[4]) for r in rows}
            prev = {r[0]: r[6] for r in rows}
            memo: dict[uuid.UUID, list] = {}

            def full(cid: uuid.UUID) -> list:
                chain = []
                cur_id = cid
                while cur_id is not None and cur_id not in memo:
                    if cur_id not in own or len(chain) > len(own):
                        raise IntegrityError(f"변경 기록 {cid} 의 사슬이 끊김 (손상)")
                    chain.append(cur_id)
                    cur_id = prev[cur_id]
                base = [] if cur_id is None else memo[cur_id]
                for c in reversed(chain):
                    base = base + list(own[c])
                    memo[c] = base
                return memo[cid]

            return [ChangeLog(r[0], r[1], r[2], r[3], full(r[0]), r[5], r[6]) for r in rows]

    # -- 문서 ------------------------------------------------------------------

    def _decode_doc(self, cur: psycopg.Cursor, row: tuple | None) -> Doc | None:
        if row is None:
            return None
        key = self._key(cur, row[0])
        body = self._open_json(key, "doc", doc_row_id(row[1], row[2]), "body", row[3])
        return Doc(row[0], row[1], row[2], body, row[4], row[5])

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
            cur.execute(_DOC_LATEST, (pid, kind))
            latest = cur.fetchone()
            if latest is not None and latest[4] == digest:
                return self._decode_doc(cur, latest), False
            version = 1 if latest is None else latest[2] + 1
            key = self._key(cur, pid)
            sealed = self._seal(key, "doc", doc_row_id(kind, version), "body", body_json.encode("utf-8"))
            # T-55: 종류마다 최근 DOC_KEEP_VERSIONS 개만 — 오래된 것을 먼저 지우고 (같은 트랜잭션) 회계
            cur.execute(_DOC_PRUNE, (pid, kind, version - DOC_KEEP_VERSIONS))
            self._account(cur, pid, len(sealed) + ROW_OVERHEAD_BYTES, daily=True)  # T-56 (N4)
            cur.execute(_DOC_INSERT, (pid, kind, version, sealed, digest))
            created_at = cur.fetchone()[0]
        return Doc(pid, kind, version, json.loads(body_json), digest, created_at), True

    def get_doc(self, project_id: Any, kind: str, version: int | None = None) -> Doc:
        """문서 하나 (version 을 주지 않으면 최신)."""
        pid = _as_uuid(project_id, "project_id")
        if not isinstance(kind, str):
            raise InvalidArgument("kind 는 문자열이어야 함")
        with self._tx() as cur:
            if version is None:
                cur.execute(_DOC_LATEST, (pid, kind))
            else:
                _check_int(version, "version", minimum=1)
                cur.execute(_DOC_GET, (pid, kind, version))
            row = self._decode_doc(cur, cur.fetchone())
        if row is None:
            raise NotFound(f"문서 없음: {kind} (version {version})")
        return row

    def list_doc_versions(self, project_id: Any, kind: str) -> list[Doc]:
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.execute(_DOC_LIST, (pid, kind))
            return [self._decode_doc(cur, r) for r in cur.fetchall()]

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

        반환: (실행, 새로 만들었는지). 동시에 불러도 행은 하나만 생긴다. 요청은 암호화해 저장한다
        (request_sha256 은 평문 정규 JSON 의 해시).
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
            key = self._key(cur, pid)
            sealed = self._seal(key, "analysis_run", rid, "request", request_json.encode("utf-8"))
            sample_env = self._seal(key, "analysis_run", rid, "sample_sha256_sealed", sample_sha256.encode("ascii"))
            sample_mac = key.mac(MAC_SAMPLE, sample_sha256)
            cur.execute(_RUN_FIND, (pid, sample_mac, request_sha, engine_version, seed))
            if cur.fetchone() is None:  # T-55: 새 행일 때만 회계
                self._account(cur, pid, len(sealed) + len(sample_env) + ROW_OVERHEAD_BYTES)
            cur.execute(_RUN_INSERT, (rid, pid, sample_mac, sealed, request_sha, seed, engine_version, sample_env))
            row = cur.fetchone()
            created = row is not None
            if row is None:
                cur.execute(_RUN_FIND, (pid, sample_mac, request_sha, engine_version, seed))
                row = cur.fetchone()
                if row is None:  # pragma: no cover - ON CONFLICT 뒤에는 항상 보인다
                    raise StoreError("분석 실행 행을 찾지 못함")
            cur.execute(_RUN_GET, (row[0],))
            run = self._decode_run(cur, cur.fetchone())
        return run, created

    def _decode_run(self, cur: psycopg.Cursor, row: tuple) -> AnalysisRun:
        rid = row[0]
        key = self._key(cur, row[1])
        request = self._open_json(key, "analysis_run", rid, "request", row[3])
        result = None if row[8] is None else self._open(key, "analysis_run", rid, "result", row[8])
        if result is not None and sha256_hex(result) != row[9]:
            raise IntegrityError(f"분석 실행 {rid} 의 결과가 기록된 해시와 다름 (손상)")
        error = self._open_json(key, "analysis_run", rid, "error", row[10])
        sample = self._open_sha(key, "analysis_run", rid, "sample_sha256_sealed", row[13], row[2], MAC_SAMPLE)
        return AnalysisRun(row[0], row[1], sample, request, row[4], row[5], row[6], row[7], result, row[9], error,
                           row[11], row[12])

    def get_run(self, run_id: Any) -> AnalysisRun:
        """분석 실행을 읽는다. 결과 바이트는 result_sha256 으로 검증한다 (손상 → IntegrityError)."""
        rid = _as_uuid(run_id, "run_id")
        with self._tx() as cur:
            cur.execute(_RUN_GET, (rid,))
            row = cur.fetchone()
            if row is None:
                raise NotFound(f"분석 실행 없음: {rid}")
            return self._decode_run(cur, row)

    def _run_not_updated(self, cur: psycopg.Cursor, rid: uuid.UUID) -> None:
        cur.execute(_RUN_STATUS, (rid,))
        row = cur.fetchone()
        if row is None:
            raise NotFound(f"분석 실행 없음: {rid}")
        raise ImmutableError(f"분석 실행 {rid} 은 이미 끝남 ({row[0]}); 바꿀 수 없음")

    def _run_key(self, cur: psycopg.Cursor, rid: uuid.UUID) -> DataKey:
        cur.execute(_RUN_PROJECT, (rid,))
        row = cur.fetchone()
        if row is None:
            raise NotFound(f"분석 실행 없음: {rid}")
        return self._key(cur, row[0])

    def finish_run(self, run_id: Any, result: bytes, expected_sha256: str | None = None) -> AnalysisRun:
        """결과(정규 직렬화 바이트)를 암호화해 기록하고 done 으로 바꾼다. 끝난 실행이면 ImmutableError."""
        rid = _as_uuid(run_id, "run_id")
        data = self._check_bytes(result, "result")
        digest = sha256_hex(data)
        if expected_sha256 is not None and expected_sha256 != digest:
            raise IntegrityError("결과 바이트의 해시가 expected_sha256 과 다름")
        with self._tx() as cur:
            key = self._run_key(cur, rid)
            sealed = self._seal(key, "analysis_run", rid, "result", data)
            self._account(cur, key.project_id, len(sealed))  # T-55
            cur.execute(_RUN_FINISH, (sealed, digest, rid))
            if cur.fetchone() is None:
                self._run_not_updated(cur, rid)
            cur.execute(_RUN_GET, (rid,))
            return self._decode_run(cur, cur.fetchone())

    def fail_run(self, run_id: Any, error: dict[str, Any]) -> AnalysisRun:
        rid = _as_uuid(run_id, "run_id")
        error_json = self._json(_error_dict(error), "error")
        with self._tx() as cur:
            key = self._run_key(cur, rid)
            sealed = self._seal(key, "analysis_run", rid, "error", error_json.encode("utf-8"))
            self._account(cur, key.project_id, len(sealed), soft=True)  # T-55: 묶인 오류 (거절하지 않음)
            cur.execute(_RUN_FAIL, (sealed, rid))
            if cur.fetchone() is None:
                self._run_not_updated(cur, rid)
            cur.execute(_RUN_GET, (rid,))
            return self._decode_run(cur, cur.fetchone())

    # -- 작업 큐 ---------------------------------------------------------------
    # payload 는 평문 jsonb 다 (작업 지시: run_id 같은 id 만 넣는다; 자료 값·키를 넣지 말 것).
    # result·error 는 암호화한다 (표의 행 이름 = 범주 값·값 레이블, 예외 메시지에 값이 들어갈 수 있음).

    def _decode_job(self, cur: psycopg.Cursor, row: tuple | None) -> Job | None:
        if row is None:
            return None
        values = list(row)
        jid, pid = row[0], row[1]
        if row[13] is not None or row[14] is not None:
            key = self._key(cur, pid)
            values[13] = self._open_json(key, "job", jid, "error", row[13])
            values[14] = self._open_json(key, "job", jid, "result", row[14])
        return Job(*values)

    def _job_key(self, cur: psycopg.Cursor, jid: uuid.UUID) -> DataKey:
        cur.execute(_JOB_PROJECT, (jid,))
        row = cur.fetchone()
        if row is None:
            raise NotFound(f"작업 없음: {jid}")
        return self._key(cur, row[0])

    def enqueue(
        self, project_id: Any, kind: str, payload: Any, max_attempts: int = 2, run_id: Any = None, *,
        limits: JobLimits | None = None,
    ) -> Job:
        """작업을 넣는다. T-50: ``limits`` 를 주면 같은 트랜잭션에서 (소유자별 권고 잠금 아래) 소유자의 대기+실행 작업
        수, 오늘 넣은 작업 수, 사이트 전체 대기열 길이를 세어 넘으면 QuotaExceeded 를 던진다 (넣지 않음)."""
        pid = _as_uuid(project_id, "project_id")
        if not isinstance(kind, str) or _JOB_KIND_RE.match(kind) is None:
            raise InvalidArgument("kind 는 소문자·숫자·밑줄·점 식별자여야 함")
        _check_int(max_attempts, "max_attempts", minimum=1)
        rid = _opt_uuid(run_id, "run_id")
        payload_json = self._json(payload, "payload")
        jid = uuid.uuid4()
        with self._tx() as cur:
            self._require_project(cur, pid)
            if limits is not None:
                self._check_job_limits(cur, pid, limits, 1, kind)
            self._account(cur, pid, len(payload_json.encode("utf-8")) + ROW_OVERHEAD_BYTES)  # T-55
            cur.execute(_JOB_INSERT, (jid, pid, kind, payload_json, max_attempts, rid))
            return self._decode_job(cur, cur.fetchone())

    def enqueue_many(
        self, project_id: Any, kind: str, items: list[tuple[Any, Any]], max_attempts: int = 2, *,
        limits: JobLimits | None = None,
    ) -> dict[uuid.UUID, Job]:
        """F10: 실행 행마다 작업을 한 트랜잭션에서 넣는다 (계획 실행; 모두 넣거나 하나도 넣지 않음).

        ``items`` = [(payload, run_id)] (run_id 필수, 서로 달라야 함). 프로젝트 행을 잠그고, 이미 대기·실행 중인 작업이
        있는 실행은 그 작업을 돌려주며 새로 넣지 않는다. ``limits`` 를 주면 새로 넣을 개수로 한도를 한 번에 검사해
        넘으면 QuotaExceeded (아무것도 넣지 않음). 반환 {run_id: 작업}.
        """
        pid = _as_uuid(project_id, "project_id")
        if not isinstance(kind, str) or _JOB_KIND_RE.match(kind) is None:
            raise InvalidArgument("kind 는 소문자·숫자·밑줄·점 식별자여야 함")
        _check_int(max_attempts, "max_attempts", minimum=1)
        prepared: list[tuple[uuid.UUID, str]] = []
        for payload, run_id in items:
            rid = _as_uuid(run_id, "run_id")
            prepared.append((rid, self._json(payload, "payload")))
        if len({rid for rid, _ in prepared}) != len(prepared):
            raise InvalidArgument("run_id 가 겹침")
        out: dict[uuid.UUID, Job] = {}
        with self._tx() as cur:
            self._require_project(cur, pid, _PROJECT_LOCK)
            cur.execute(_JOB_ACTIVE_WITH_RUN, (pid,))
            for row in cur.fetchall():
                job = self._decode_job(cur, row)
                if job.run_id not in out:
                    out[job.run_id] = job
            new = [(rid, payload) for rid, payload in prepared if rid not in out]
            if limits is not None and new:
                self._check_job_limits(cur, pid, limits, len(new), kind)
            if new:  # T-55
                self._account(cur, pid, sum(len(p.encode("utf-8")) + ROW_OVERHEAD_BYTES for _r, p in new))
            for rid, payload in new:
                cur.execute(_JOB_INSERT, (uuid.uuid4(), pid, kind, payload, max_attempts, rid))
                out[rid] = self._decode_job(cur, cur.fetchone())
        return {rid: out[rid] for rid, _ in prepared}

    def get_job(self, job_id: Any) -> Job:
        jid = _as_uuid(job_id, "job_id")
        with self._tx() as cur:
            cur.execute(_JOB_GET, (jid,))
            row = self._decode_job(cur, cur.fetchone())
        if row is None:
            raise NotFound(f"작업 없음: {jid}")
        return row

    def list_jobs(self, project_id: Any) -> list[Job]:
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.execute(_JOB_LIST, (pid,))
            return [self._decode_job(cur, r) for r in cur.fetchall()]

    def claim(self, worker_id: str, kinds: tuple[str, ...] | list[str] | None = None, *,
              max_running_per_owner: int | None = None,
              priority_kinds: tuple[str, ...] = ("ingest",)) -> Job | None:
        """queued 작업 하나를 running 으로 바꿔 반환한다 (없으면 None). 순서는 ``_JOB_CLAIM`` 의 설명 (T-50: 사용자
        사이 공정; 소유자 없는 프로젝트만 있으면 예전과 같이 가장 오래된 것 먼저).

        kinds (T-43): 주면 그 종류의 작업만 가져온다 (예: 업로드 읽기 전용 워커).
        max_running_per_owner (T-50): 주면 소유자마다 동시에 running 인 작업을 그 수(또는 그 사용자의
        quota_overrides.jobs_running) 아래로 둔다.
        priority_kinds (T-52): 이 종류의 작업을 먼저 가져온다 (기본: 업로드 읽기). T-53: 사용자마다 그 종류의 가장 먼저
        넣은 대기 작업 하나만, 그것도 그 종류가 실행 중이지 않을 때만 앞세운다 (업로드를 여러 개 넣어 남의 분석을
        밀어내지 못하게).
        """
        _check_int(max_running_per_owner, "max_running_per_owner", minimum=1, allow_none=True)
        _check_text(worker_id, "worker_id", max_len=200)
        kind_list = None
        if kinds is not None:
            kind_list = list(kinds)
            if not kind_list or any(not isinstance(k, str) or _JOB_KIND_RE.match(k) is None for k in kind_list):
                raise InvalidArgument("kinds 는 작업 종류 식별자 목록이어야 함")
        with self._tx() as cur:
            cur.execute(_CLAIM_LOCK, (_CLAIM_LOCK_KEY,))
            cur.execute(_JOB_CLAIM, (worker_id, kind_list, kind_list, max_running_per_owner, max_running_per_owner,
                                     list(priority_kinds)))
            return self._decode_job(cur, cur.fetchone())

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
            sealed = None
            if result_json is not None:
                key = self._job_key(cur, jid)
                sealed = self._seal(key, "job", jid, "result", result_json.encode("utf-8"))
                self._account(cur, key.project_id, len(sealed))  # T-55
            cur.execute(_JOB_FINISH, (sealed, rid, jid, worker_id))
            row = cur.fetchone()
            if row is None:
                self._illegal(cur, jid, "finish", "running, 이 워커 소유")
            return self._decode_job(cur, row)

    def fail(self, job_id: Any, worker_id: str, error: dict[str, Any]) -> Job:
        jid = _as_uuid(job_id, "job_id")
        error_json = self._json(_error_dict(error), "error")
        with self._tx() as cur:
            key = self._job_key(cur, jid)
            sealed = self._seal(key, "job", jid, "error", error_json.encode("utf-8"))
            self._account(cur, key.project_id, len(sealed), soft=True)  # T-55: 묶인 오류 (거절하지 않음)
            cur.execute(_JOB_FAIL, (sealed, jid, worker_id))
            row = cur.fetchone()
            if row is None:
                self._illegal(cur, jid, "fail", "running, 이 워커 소유")
            return self._decode_job(cur, row)

    def request_cancel(self, job_id: Any) -> Job:
        """queued 이면 바로 cancelled, running 이면 cancel_requested 를 켠다. 끝난 작업이면 IllegalTransition."""
        jid = _as_uuid(job_id, "job_id")
        with self._tx() as cur:
            cur.execute(_JOB_REQUEST_CANCEL, (jid,))
            row = cur.fetchone()
            if row is None:
                self._illegal(cur, jid, "request_cancel", "queued 또는 running")
            return self._decode_job(cur, row)

    def ack_cancel(self, job_id: Any, worker_id: str) -> Job:
        """워커가 취소 요청을 받아 멈췄음을 기록한다 (running + 소유 + cancel_requested → cancelled)."""
        jid = _as_uuid(job_id, "job_id")
        with self._tx() as cur:
            cur.execute(_JOB_ACK_CANCEL, (jid, worker_id))
            row = cur.fetchone()
            if row is None:
                self._illegal(cur, jid, "ack_cancel", "running, 이 워커 소유, 취소 요청됨")
            return self._decode_job(cur, row)

    def touch_worker(self) -> None:
        """F9: 살아 있는 워커가 부른다 — 워커 생존 시각을 지금으로 (행 하나를 덮어씀; 식별자·자료 없음)."""
        with self._tx() as cur:
            cur.execute(_WORKER_TOUCH)

    def worker_seen_s(self) -> float | None:
        """F9: 어느 워커든 마지막으로 생존을 기록한 뒤 지난 초 (DB 시계 기준). 기록이 없으면 None."""
        with self._tx() as cur:
            cur.execute(_WORKER_SEEN)
            row = cur.fetchone()
        return None if row is None or row[0] is None else max(0.0, float(row[0]))

    def requeue_stale(self, timeout_s: float) -> list[Job]:
        """heartbeat 가 timeout_s 초보다 오래된 running 작업을 되돌린다.

        attempts+1 < max_attempts → queued (attempts+1), 아니면 failed. 취소 요청이 있던
        작업은 cancelled. 바뀐 작업 목록을 반환한다. failed 가 된 작업의 error 는 같은 트랜잭션에서
        그 프로젝트의 키로 암호화해 넣는다 (키를 쓸 수 없는 프로젝트의 작업은 error 없이 failed).
        """
        if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or timeout_s < 0:
            raise InvalidArgument("timeout_s 는 0 이상의 수여야 함")
        error = {"type": "StaleHeartbeat", "message": "heartbeat 시간 초과, 시도 횟수 소진"}
        error_bytes = canonical_json(error).encode("utf-8")
        out: list[Job] = []
        with self._tx() as cur:
            cur.execute(_JOB_REQUEUE_STALE, (float(timeout_s),))
            rows = cur.fetchall()
            for row in rows:
                jid, pid, status, cancel_requested = row[0], row[1], row[4], row[12]
                exhausted = status == "failed" and not cancel_requested
                try:
                    if exhausted:
                        key = self._key(cur, pid)
                        sealed = self._seal(key, "job", jid, "error", error_bytes)
                        self._account(cur, pid, len(sealed), soft=True)  # T-55: 고정 크기 오류
                        cur.execute(_JOB_SET_ERROR, (sealed, jid))
                        job = self._decode_job(cur, row[:13] + (None,) + row[14:])
                        out.append(dataclasses.replace(job, error=dict(error)))
                    else:
                        out.append(self._decode_job(cur, row))
                except KeyUnavailable:
                    log.warning("requeue_stale: 프로젝트 %s 의 키를 쓸 수 없어 작업 %s 의 error 를 비워 둠", pid, jid)
                    out.append(Job(*(row[:13] + (None, None) + row[15:])))
        return out

    # -- 상태 지문 (T-55 F4) ----------------------------------------------------

    def project_fingerprint(self, project_id: Any) -> str:
        """프로젝트의 바뀌는 상태 (문서 종류별 최신 버전, 스냅숏·변경 기록 수, 작업·실행 상태 수와 마지막 시각) 의 해시 —
        작은 집계 쿼리 하나 (자료를 풀지 않음). 서버가 GET …/workspace 응답을 부모 프로세스에 기억할 때 쓴다."""
        pid = _as_uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.execute(_PROJECT_FINGERPRINT, (pid, pid, pid, pid, pid, pid))
            row = cur.fetchone()
        return sha256_hex(canonical_json([str(x) for x in row]).encode("utf-8"))

    # -- 감사 기록 -------------------------------------------------------------

    def append_audit(self, action: str, detail: dict[str, Any] | None = None, project_id: Any = None,
                     user_id: Any = None) -> None:
        """감사 기록을 추가한다. detail 에 자료 값을 넣지 말 것 (호출자 책임).

        T-43: detail 의 ``sha256``·``sample_hash`` 는 프로젝트 키의 HMAC (``sha256_hmac``·``sample_hash_hmac``) 으로 바꿔 쓴다.
        """
        if not isinstance(action, str) or _ACTION_RE.match(action) is None:
            raise InvalidArgument("action 은 소문자·숫자·밑줄·점 식별자여야 함")
        detail = {} if detail is None else detail
        if not isinstance(detail, dict):
            raise InvalidArgument("detail 은 dict 여야 함")
        pid = _opt_uuid(project_id, "project_id")
        uid = _opt_uuid(user_id, "user_id")
        hashed = [k for k in _AUDIT_HASH_KEYS if isinstance(detail.get(k), str)]
        if hashed and pid is None:
            raise InvalidArgument("평문 해시가 든 감사 기록에는 project_id 가 필요함 (HMAC 으로 바꿈)")
        with self._tx() as cur:
            if hashed:  # T-43: 감사 기록에 평문 해시를 두지 않는다 (프로젝트 키의 HMAC 으로)
                key = self._key(cur, pid)
                detail = dict(detail)
                for k in hashed:
                    new_key, label = _AUDIT_HASH_KEYS[k]
                    detail[new_key] = key.mac(label, detail.pop(k))
            detail_json = self._json(detail, "detail")
            if pid is None:  # T-56 (N1): 계정 감사 기록은 모두 한 곳 (주체·종류마다 하루 상한, 넘으면 되풀이 행에 모음)
                self._audit_account(cur, action, detail, detail_json, uid)
                return
            # T-55: 프로젝트 감사 기록 — 묶인 크기는 거절하지 않고 (사용량에는 들어감) 큰 것은 한도를 봄
            self._account(cur, pid, len(detail_json.encode("utf-8")) + ROW_OVERHEAD_BYTES, soft=True)
            cur.execute(_AUDIT_INSERT, (uuid.uuid4(), pid, action, detail_json, uid))

    def list_audit(self, project_id: Any = None) -> list[AuditEntry]:
        with self._tx() as cur:
            cur.row_factory = class_row(AuditEntry)
            if project_id is None:
                cur.execute(_AUDIT_LIST_ALL)
            else:
                cur.execute(_AUDIT_LIST_PROJECT, (_as_uuid(project_id, "project_id"),))
            return cur.fetchall()
