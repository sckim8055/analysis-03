"""analysis-03 저장소: PostgreSQL 16 스키마, 저장소 API, 작업 큐, 워커 루프.

- DSN 은 환경 변수 ANALYSIS03_DSN 에서 읽는다 (``Store.from_env()``). 저장소에 적지 않는다.
- 웹 API 와 ``python -m store.worker`` 진입점은 이 패키지 범위가 아니다.
"""

from store.canonical import canonical_json, canonical_json_bytes, sha256_hex
from store.errors import (
    IllegalTransition,
    ImmutableError,
    IntegrityError,
    JobCancelled,
    MigrationError,
    NotFound,
    PayloadTooLarge,
    StoreConfigError,
    StoreConnectionError,
    StoreDatabaseError,
    StoreError,
)
from store.migrate import load_migrations, migrate
from store.models import (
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
from store.repository import DEFAULT_MAX_PAYLOAD_BYTES, DSN_ENV, InvalidArgument, Store
from store.worker import Worker

__all__ = [
    "DEFAULT_MAX_PAYLOAD_BYTES",
    "DSN_ENV",
    "AnalysisRun",
    "AuditEntry",
    "ChangeLog",
    "Doc",
    "IllegalTransition",
    "ImmutableError",
    "IntegrityError",
    "InvalidArgument",
    "Job",
    "JobCancelled",
    "MigrationError",
    "NotFound",
    "PayloadTooLarge",
    "Project",
    "Snapshot",
    "SnapshotInfo",
    "Store",
    "StoreConfigError",
    "StoreConnectionError",
    "StoreDatabaseError",
    "StoreError",
    "Upload",
    "UploadInfo",
    "Worker",
    "canonical_json",
    "canonical_json_bytes",
    "load_migrations",
    "migrate",
    "sha256_hex",
]
