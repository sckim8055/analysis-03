"""기존 평문 행을 제자리 암호화하는 데이터 단계 (마이그레이션 0002 다음에 실행; T-32).

``encrypt_existing(conn, keystore, schema=None)``
- 프로젝트마다 트랜잭션 하나 (프로젝트 행을 FOR UPDATE 로 잠금). 중간에 멈춰도 끝난 프로젝트는 그대로이고
  다시 실행하면 남은 것만 한다 (재개 가능, 멱등).
- ``project.key_id`` 가 NULL 인 (0001 시절) 프로젝트는 키를 만든다. 앞선 실행이 키를 만든 뒤 커밋 전에 멈췄으면
  키 저장소의 그 키를 다시 쓴다 (key_id 가 NULL 이면 그 키로 커밋된 암호문이 없다).
- 이미 봉투 형식(버전 바이트 + 이 프로젝트의 키 id)인 값은 건너뛴다.
- JSON 열의 평문은 0002 가 jsonb 텍스트 표현으로 바꾼 바이트이므로 다시 읽어 정규 JSON 으로 만든 뒤 암호화한다.
- 이 단계 뒤에는 암호화 열에 평문 값이 남지 않는다.
- T-43 (마이그레이션 0003 다음): 프로젝트 이름을 암호화하고, ``*_sealed IS NULL`` 인 업로드·스냅숏·분석 실행 행의
  평문 해시를 봉인 열로 옮기고 원래 열은 HMAC (DataKey.mac) 으로 바꾼다. audit.detail 의 평문 해시(``sha256``,
  ``sample_hash``)는 ``sha256_hmac``·``sample_hash_hmac`` 으로 바꾸고, upload.ingest 기록의 시트 이름은 그 업로드의
  암호화한 meta 로 옮긴 뒤 detail 에서 지운다. 바꾼 행은 다시 바꾸지 않는다 (봉인 열이 있음 / 평문 키가 없음).

키 바이트는 로그·오류·반환값에 넣지 않는다. 반환값은 개수만.
"""

from __future__ import annotations

import hmac
import json
import uuid
from typing import Any

import psycopg

from store.canonical import canonical_json
from store.crypto import MAC_CONTENT, MAC_SAMPLE, DataKey, aad, doc_row_id, is_envelope, new_key_bytes
from store.errors import IntegrityError, KeyUnavailable, StoreError
from store.keystore import KeyStore

_SET_LOCAL_SEARCH_PATH = "SELECT set_config('search_path', %s, true)"
_PROJECT_IDS = "SELECT id FROM project ORDER BY id"
_PROJECT_LOCK_KEY = "SELECT key_id FROM project WHERE id = %s FOR UPDATE"
_PROJECT_SET_KEY = "UPDATE project SET key_id = %s WHERE id = %s AND key_id IS NULL"

# (표, 열, 평문 형식, 행 id 목록 SQL, 값 SQL, 바꾸기 SQL). 모두 고정 문자열.
_COLUMNS: tuple[tuple[str, str, str, str, str, str], ...] = (
    ("project", "name", "text",
     "SELECT id FROM project WHERE id = %s",
     "SELECT name FROM project WHERE id = %s",
     "UPDATE project SET name = %s WHERE id = %s"),
    ("upload", "original_name", "text",
     "SELECT id FROM upload WHERE project_id = %s ORDER BY id",
     "SELECT original_name FROM upload WHERE id = %s",
     "UPDATE upload SET original_name = %s WHERE id = %s"),
    ("upload", "content", "bytes",
     "SELECT id FROM upload WHERE project_id = %s ORDER BY id",
     "SELECT content FROM upload WHERE id = %s",
     "UPDATE upload SET content = %s WHERE id = %s"),
    ("snapshot", "payload", "bytes",
     "SELECT id FROM snapshot WHERE project_id = %s ORDER BY id",
     "SELECT payload FROM snapshot WHERE id = %s",
     "UPDATE snapshot SET payload = %s WHERE id = %s"),
    ("change_log", "entries", "json",
     "SELECT id FROM change_log WHERE project_id = %s ORDER BY id",
     "SELECT entries FROM change_log WHERE id = %s",
     "UPDATE change_log SET entries = %s WHERE id = %s"),
    ("analysis_run", "request", "json",
     "SELECT id FROM analysis_run WHERE project_id = %s ORDER BY id",
     "SELECT request FROM analysis_run WHERE id = %s",
     "UPDATE analysis_run SET request = %s WHERE id = %s"),
    ("analysis_run", "result", "bytes",
     "SELECT id FROM analysis_run WHERE project_id = %s ORDER BY id",
     "SELECT result FROM analysis_run WHERE id = %s",
     "UPDATE analysis_run SET result = %s WHERE id = %s"),
    ("analysis_run", "error", "json",
     "SELECT id FROM analysis_run WHERE project_id = %s ORDER BY id",
     "SELECT error FROM analysis_run WHERE id = %s",
     "UPDATE analysis_run SET error = %s WHERE id = %s"),
    ("job", "result", "json",
     "SELECT id FROM job WHERE project_id = %s ORDER BY id",
     "SELECT result FROM job WHERE id = %s",
     "UPDATE job SET result = %s WHERE id = %s"),
    ("job", "error", "json",
     "SELECT id FROM job WHERE project_id = %s ORDER BY id",
     "SELECT error FROM job WHERE id = %s",
     "UPDATE job SET error = %s WHERE id = %s"),
)
_DOC_KEYS = "SELECT kind, version FROM doc WHERE project_id = %s ORDER BY kind, version"
# T-43: (표, 평문 해시 행 SQL, 바꾸기 SQL, 봉인 열, HMAC 용도)
_HASH_COLUMNS: tuple[tuple[str, str, str, str, str], ...] = (
    ("upload",
     "SELECT id, sha256 FROM upload WHERE project_id = %s AND sha256_sealed IS NULL ORDER BY id",
     "UPDATE upload SET sha256 = %s, sha256_sealed = %s WHERE id = %s", "sha256_sealed", MAC_CONTENT),
    ("snapshot",
     "SELECT id, sha256 FROM snapshot WHERE project_id = %s AND sha256_sealed IS NULL ORDER BY id",
     "UPDATE snapshot SET sha256 = %s, sha256_sealed = %s WHERE id = %s", "sha256_sealed", MAC_CONTENT),
    ("analysis_run",
     "SELECT id, sample_sha256 FROM analysis_run WHERE project_id = %s AND sample_sha256_sealed IS NULL ORDER BY id",
     "UPDATE analysis_run SET sample_sha256 = %s, sample_sha256_sealed = %s WHERE id = %s",
     "sample_sha256_sealed", MAC_SAMPLE),
)
_AUDIT_OF_PROJECT = "SELECT id, action, detail FROM audit WHERE project_id = %s ORDER BY at, id"
_AUDIT_SET_DETAIL = "UPDATE audit SET detail = %s::jsonb WHERE id = %s"
_UPLOAD_SET_META = "UPDATE upload SET meta = %s WHERE id = %s AND project_id = %s AND meta IS NULL"
# audit.detail 의 평문 해시 키 → (새 키, HMAC 용도)
_AUDIT_HASH_KEYS = {"sha256": ("sha256_hmac", MAC_CONTENT), "sample_hash": ("sample_hash_hmac", MAC_SAMPLE)}
_DOC_VALUE = "SELECT body FROM doc WHERE project_id = %s AND kind = %s AND version = %s"
_DOC_UPDATE = "UPDATE doc SET body = %s WHERE project_id = %s AND kind = %s AND version = %s"


def _plaintext(value: Any, form: str, what: str) -> bytes:
    data = bytes(value)
    if form != "json":
        return data
    try:
        return canonical_json(json.loads(data.decode("utf-8"))).encode("utf-8")
    except (UnicodeDecodeError, ValueError):
        raise IntegrityError(f"{what}: 평문 JSON 을 읽을 수 없음 (암호화하지 않음)") from None


def _project_key(cur: psycopg.Cursor, keystore: KeyStore, pid: uuid.UUID, report: dict) -> DataKey | None:
    cur.execute(_PROJECT_LOCK_KEY, (pid,))
    row = cur.fetchone()
    if row is None:
        return None  # 그 사이 지워짐
    if row[0] is None:
        try:
            raw = keystore.get(pid)  # 앞선 실행이 키를 만들고 커밋 전에 멈춤
        except KeyUnavailable:
            raw = new_key_bytes()
            keystore.create(pid, raw)
            report["keys_created"] += 1
        key = DataKey(pid, raw)
        cur.execute(_PROJECT_SET_KEY, (key.key_id, pid))
        return key
    key = DataKey(pid, keystore.get(pid))
    if not hmac.compare_digest(key.key_id, bytes(row[0])):
        raise KeyUnavailable(pid)
    return key


def _encrypt_project(cur: psycopg.Cursor, key: DataKey, report: dict) -> None:
    pid = key.project_id
    for table, column, form, ids_sql, value_sql, update_sql in _COLUMNS:
        cur.execute(ids_sql, (pid,))
        for (row_id,) in cur.fetchall():
            cur.execute(value_sql, (row_id,))
            (value,) = cur.fetchone()
            if value is None:
                continue
            if is_envelope(value, key.key_id):
                report["values_skipped"] += 1
                continue
            plain = _plaintext(value, form, f"{table}.{column} {row_id}")
            cur.execute(update_sql, (key.seal(plain, aad(pid, table, row_id, column)), row_id))
            report["values_encrypted"] += 1
    cur.execute(_DOC_KEYS, (pid,))
    for kind, version in cur.fetchall():
        cur.execute(_DOC_VALUE, (pid, kind, version))
        (value,) = cur.fetchone()
        if is_envelope(value, key.key_id):
            report["values_skipped"] += 1
            continue
        rid = doc_row_id(kind, version)
        plain = _plaintext(value, "json", f"doc.body {rid}")
        cur.execute(_DOC_UPDATE, (key.seal(plain, aad(pid, "doc", rid, "body")), pid, kind, version))
        report["values_encrypted"] += 1
    _protect_hashes(cur, key, report)


def _protect_hashes(cur: psycopg.Cursor, key: DataKey, report: dict) -> None:
    """T-43: 평문 해시 → HMAC + 봉인, audit.detail 의 평문 해시·시트 이름 정리."""
    pid = key.project_id
    for table, select_sql, update_sql, sealed_col, label in _HASH_COLUMNS:
        cur.execute(select_sql, (pid,))
        for row_id, plain in cur.fetchall():
            if not isinstance(plain, str) or len(plain) != 64:
                raise IntegrityError(f"{table} {row_id}: 해시 형식이 아님 (HMAC 으로 바꾸지 않음)")
            sealed = key.seal(plain.encode("ascii"), aad(pid, table, row_id, sealed_col))
            cur.execute(update_sql, (key.mac(label, plain), sealed, row_id))
            report["hashes_protected"] += 1
    cur.execute(_AUDIT_OF_PROJECT, (pid,))
    for audit_id, action, detail in cur.fetchall():
        if not isinstance(detail, dict):
            continue
        new = dict(detail)
        for old_key, (new_key, label) in _AUDIT_HASH_KEYS.items():
            if isinstance(new.get(old_key), str):
                new[new_key] = key.mac(label, new.pop(old_key))
        if action == "upload.ingest" and "sheet" in new:
            sheet = new.pop("sheet")
            upload_id = new.get("upload_id")
            if sheet is not None and isinstance(upload_id, str):
                try:
                    uid = uuid.UUID(upload_id)
                except ValueError:
                    uid = None
                if uid is not None:
                    meta = canonical_json({"sheet": sheet, "encoding": new.get("encoding")}).encode("utf-8")
                    cur.execute(_UPLOAD_SET_META, (key.seal(meta, aad(pid, "upload", uid, "meta")), uid, pid))
        if new != detail:
            cur.execute(_AUDIT_SET_DETAIL, (canonical_json(new), audit_id))
            report["audit_rewritten"] += 1


def encrypt_existing(conn: psycopg.Connection, keystore: KeyStore, schema: str | None = None) -> dict[str, int]:
    """모든 프로젝트의 평문 값을 암호화한다. 반환: 개수 {"projects", "keys_created", "values_encrypted",
    "values_skipped", "hashes_protected", "audit_rewritten"}. 실패하면 그 프로젝트의 트랜잭션만 되돌리고 예외를 올린다 (앞 프로젝트는 커밋됨)."""
    if not isinstance(keystore, KeyStore):
        raise StoreError("keystore (store.keystore.KeyStore) 가 필요함")
    report = {"projects": 0, "keys_created": 0, "values_encrypted": 0, "values_skipped": 0,
              "hashes_protected": 0, "audit_rewritten": 0}
    with conn.transaction():
        with conn.cursor() as cur:
            if schema is not None:
                cur.execute(_SET_LOCAL_SEARCH_PATH, (schema,))
            cur.execute(_PROJECT_IDS)
            ids = [r[0] for r in cur.fetchall()]
    for pid in ids:
        with conn.transaction():
            with conn.cursor() as cur:
                if schema is not None:
                    cur.execute(_SET_LOCAL_SEARCH_PATH, (schema,))
                key = _project_key(cur, keystore, pid, report)
                if key is None:
                    continue
                _encrypt_project(cur, key, report)
                report["projects"] += 1
    return report
