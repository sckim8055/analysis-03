"""무결성 검사와 표별 행 수 (백업·복원 도구가 씀; T-32).

- ``table_counts(cur)``: 알려진 표의 행 수 (고정 SQL) 와 모르는 표 이름 목록.
- ``verify_store(store)``: 모든 업로드·스냅숏·분석 실행·변경 기록·문서·작업을 실제로 읽는다 (복호화 + 해시 검증).
  문제는 (표, 행 id, 프로젝트 id, 오류 형식) 으로만 보고한다 (값·키 없음).
  F10: 계정(``app_user``)이 있으면 계정마다 이메일·표시 이름을 서버 키(``__server__``)로 복호화해 본다 (프로젝트 id
  자리는 ``"-"``). 계정이 없으면 서버 키를 건드리지 않는다 (검사가 새 서버 키를 만들지 않게).
"""

from __future__ import annotations

import uuid
from typing import Any

import psycopg

from store.errors import StoreError

TABLE_COUNT_SQL: dict[str, str] = {
    "schema_migrations": "SELECT count(*) FROM schema_migrations",
    "project": "SELECT count(*) FROM project",
    "upload": "SELECT count(*) FROM upload",
    "snapshot": "SELECT count(*) FROM snapshot",
    "change_log": "SELECT count(*) FROM change_log",
    "doc": "SELECT count(*) FROM doc",
    "analysis_run": "SELECT count(*) FROM analysis_run",
    "job": "SELECT count(*) FROM job",
    "audit": "SELECT count(*) FROM audit",
    "worker_heartbeat": "SELECT count(*) FROM worker_heartbeat",  # F9: 워커 생존 기록 (행 0~1)
    # T-50: 계정 모드 (store.accounts)
    "app_user": "SELECT count(*) FROM app_user",
    "auth_token": "SELECT count(*) FROM auth_token",
    "session": "SELECT count(*) FROM session",
    "rate_counter": "SELECT count(*) FROM rate_counter",
    "site_setting": "SELECT count(*) FROM site_setting",
    "mail_outbox": "SELECT count(*) FROM mail_outbox",  # T-52: 보내기 전 메일 (서버 키로 암호화; 보통 비어 있음)
    "invite": "SELECT count(*) FROM invite",  # T-54: 초대 링크 (토큰은 HMAC 만)
}
_TABLES = """
SELECT table_name FROM information_schema.tables
WHERE table_schema = current_schema() AND table_type = 'BASE TABLE'
"""
_SCHEMA_VERSION = "SELECT max(version) FROM schema_migrations"
_PROJECT_IDS = "SELECT id FROM project ORDER BY id"
_UPLOAD_IDS = "SELECT id FROM upload WHERE project_id = %s ORDER BY id"
_SNAPSHOT_IDS = "SELECT id FROM snapshot WHERE project_id = %s ORDER BY id"
_RUN_IDS = "SELECT id FROM analysis_run WHERE project_id = %s ORDER BY id"
_DOC_KEYS = "SELECT kind, version FROM doc WHERE project_id = %s ORDER BY kind, version"
_USER_TABLE = "SELECT to_regclass('app_user') IS NOT NULL"
_USER_IDS = "SELECT id FROM app_user ORDER BY id"


def table_counts(cur: psycopg.Cursor) -> tuple[dict[str, int], list[str]]:
    """(표별 행 수, 이 목록에 없는 표 이름). 현재 search_path 의 스키마를 센다."""
    cur.execute(_TABLES)
    present = {r[0] for r in cur.fetchall()}
    counts: dict[str, int] = {}
    for table, sql in TABLE_COUNT_SQL.items():
        if table in present:
            cur.execute(sql)
            counts[table] = int(cur.fetchone()[0])
    return counts, sorted(present - set(TABLE_COUNT_SQL))


def schema_version(cur: psycopg.Cursor) -> int | None:
    cur.execute(_SCHEMA_VERSION)
    row = cur.fetchone()
    return None if row is None or row[0] is None else int(row[0])


def verify_store(store: Any) -> dict[str, Any]:
    """모든 암호화 값을 읽어 검증한다. 반환 {"checked": {표: 개수}, "problems": [...], "counts": {...}}."""
    checked = {"project": 0, "upload": 0, "snapshot": 0, "analysis_run": 0, "change_log": 0, "doc": 0, "job": 0,
               "app_user": 0}
    problems: list[dict[str, str]] = []

    def attempt(table: str, row_id: object, project_id: uuid.UUID, fn) -> None:
        try:
            fn()
            checked[table] += 1
        except StoreError as exc:
            problems.append({"table": table, "id": str(row_id), "project_id": str(project_id),
                             "error": type(exc).__name__})

    with store._tx() as cur:
        cur.execute(_PROJECT_IDS)
        projects = [r[0] for r in cur.fetchall()]
        counts, unknown = table_counts(cur)
        cur.execute(_USER_TABLE)
        users: list[uuid.UUID] = []
        if cur.fetchone()[0]:
            cur.execute(_USER_IDS)
            users = [r[0] for r in cur.fetchall()]
    for uid in users:
        try:
            store.get_user(uid)  # 이메일·표시 이름 복호화 (서버 키)
            checked["app_user"] += 1
        except StoreError as exc:
            problems.append({"table": "app_user", "id": str(uid), "project_id": "-", "error": type(exc).__name__})
    for pid in projects:
        with store._tx() as cur:
            cur.execute(_UPLOAD_IDS, (pid,))
            uploads = [r[0] for r in cur.fetchall()]
            cur.execute(_SNAPSHOT_IDS, (pid,))
            snapshots = [r[0] for r in cur.fetchall()]
            cur.execute(_RUN_IDS, (pid,))
            runs = [r[0] for r in cur.fetchall()]
            cur.execute(_DOC_KEYS, (pid,))
            docs = cur.fetchall()
        checked["project"] += 1
        for uid in uploads:
            attempt("upload", uid, pid, lambda uid=uid: store.get_upload(uid))
        for sid in snapshots:
            attempt("snapshot", sid, pid, lambda sid=sid: store.get_snapshot(sid))
        for rid in runs:
            attempt("analysis_run", rid, pid, lambda rid=rid: store.get_run(rid))
        for kind, version in docs:
            attempt("doc", f"{kind}/{version}", pid, lambda k=kind, v=version, p=pid: store.get_doc(p, k, v))
        try:
            n = len(store.list_change_logs(pid))
            checked["change_log"] += n
        except StoreError as exc:
            problems.append({"table": "change_log", "id": "*", "project_id": str(pid), "error": type(exc).__name__})
        try:
            checked["job"] += len(store.list_jobs(pid))
        except StoreError as exc:
            problems.append({"table": "job", "id": "*", "project_id": str(pid), "error": type(exc).__name__})
    return {"checked": checked, "problems": problems, "counts": counts, "unknown_tables": unknown}
