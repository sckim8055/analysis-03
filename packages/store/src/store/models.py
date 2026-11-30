"""저장소 API 가 주고받는 데이터 클래스 (열 이름과 같은 필드 이름)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

JOB_STATUSES = ("queued", "running", "done", "failed", "cancelled")
RUN_STATUSES = ("pending", "done", "failed")
UPLOAD_KINDS = ("sav", "xlsx", "csv", "gsheet", "other")


@dataclass(frozen=True)
class Project:
    id: uuid.UUID
    name: str
    settings: dict[str, Any]
    project_seed: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class UploadInfo:
    """업로드 메타데이터 (내용 없음)."""

    id: uuid.UUID
    project_id: uuid.UUID
    kind: str
    original_name: str
    sha256: str
    size_bytes: int
    created_at: datetime
    meta: dict[str, Any] | None = None  # T-43: 업로드 요청의 부가 정보 (암호화 저장)


@dataclass(frozen=True)
class Upload:
    """업로드 전체. ``content`` 는 읽을 때 sha256 으로 검증된 바이트."""

    id: uuid.UUID
    project_id: uuid.UUID
    kind: str
    original_name: str
    sha256: str
    size_bytes: int
    content: bytes
    created_at: datetime
    meta: dict[str, Any] | None = None


@dataclass(frozen=True)
class SnapshotInfo:
    """스냅숏 메타데이터 (내용 없음)."""

    id: uuid.UUID
    project_id: uuid.UUID
    step: int
    parent_id: uuid.UUID | None
    sha256: str
    n_rows: int
    n_cols: int
    created_at: datetime


@dataclass(frozen=True)
class Snapshot:
    """스냅숏 전체. ``payload`` 는 압축을 푼 뒤 sha256 으로 검증된 바이트."""

    id: uuid.UUID
    project_id: uuid.UUID
    step: int
    parent_id: uuid.UUID | None
    sha256: str
    payload: bytes
    n_rows: int
    n_cols: int
    created_at: datetime


@dataclass(frozen=True)
class ChangeLog:
    id: uuid.UUID
    project_id: uuid.UUID
    from_snapshot: uuid.UUID | None
    to_snapshot: uuid.UUID
    entries: list[Any]
    created_at: datetime


@dataclass(frozen=True)
class Doc:
    project_id: uuid.UUID
    kind: str
    version: int
    body: Any
    sha256: str
    created_at: datetime


@dataclass(frozen=True)
class AnalysisRun:
    """분석 실행. ``result`` 는 읽을 때 result_sha256 으로 검증된 정규 직렬화 바이트."""

    id: uuid.UUID
    project_id: uuid.UUID
    sample_sha256: str
    request: Any
    request_sha256: str
    seed: int | None
    engine_version: str
    status: str
    result: bytes | None
    result_sha256: str | None
    error: dict[str, Any] | None
    created_at: datetime
    finished_at: datetime | None


@dataclass(frozen=True)
class Job:
    id: uuid.UUID
    project_id: uuid.UUID
    kind: str
    payload: Any
    status: str
    progress: int
    total: int | None
    attempts: int
    max_attempts: int
    locked_by: str | None
    locked_at: datetime | None
    heartbeat_at: datetime | None
    cancel_requested: bool
    error: dict[str, Any] | None
    result: Any
    run_id: uuid.UUID | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


@dataclass(frozen=True)
class AuditEntry:
    id: uuid.UUID
    project_id: uuid.UUID | None
    at: datetime
    action: str
    detail: dict[str, Any]
