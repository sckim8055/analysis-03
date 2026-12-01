"""analysis-03 저장소: PostgreSQL 16 스키마, 저장소 API, 작업 큐, 워커 루프.

- DSN 은 환경 변수 ANALYSIS03_DSN 에서 읽는다 (``Store.from_env()``). 저장소에 적지 않는다.
- 웹 API 와 ``python -m store.worker`` 진입점은 이 패키지 범위가 아니다.
- 저장 암호화 (T-32): 프로젝트 데이터 키는 키 저장소(store.keystore)에만 있다. ``Store(dsn, keystore=...)``.
"""

from store.canonical import canonical_json, canonical_json_bytes, sha256_hex
from store.encryption import encrypt_existing
from store.errors import (
    IllegalTransition,
    ImmutableError,
    IntegrityError,
    JobCancelled,
    KeyStoreUnavailable,
    KeyUnavailable,
    MigrationError,
    NotFound,
    PayloadTooLarge,
    QuotaExceeded,
    ServerKeyUnavailable,
    StoreConfigError,
    StoreConnectionError,
    StoreDatabaseError,
    StoreError,
)
from store.integrity import verify_store
from store.keystore import (
    KEYSTORE_ENV,
    FileKeyStore,
    KeyExists,
    KeyStore,
    MemoryKeyStore,
    WindowsCredentialKeyStore,
    keystore_from_env,
    keystore_from_setting,
)
from store.migrate import load_migrations, migrate
from store.accounts import JobLimits, RateState, StorageLimits
from store.storage import StoragePolicy
from store.models import (
    AnalysisRun,
    AuditEntry,
    ChangeLog,
    Doc,
    Job,
    Project,
    Snapshot,
    SnapshotInfo,
    Session,
    Upload,
    UploadInfo,
    User,
)
from store.repository import DEFAULT_MAX_PAYLOAD_BYTES, DSN_ENV, ENCRYPTED_COLUMNS, InvalidArgument, Store
from store.worker import Worker

__all__ = [
    "DEFAULT_MAX_PAYLOAD_BYTES",
    "DSN_ENV",
    "ENCRYPTED_COLUMNS",
    "KEYSTORE_ENV",
    "AnalysisRun",
    "AuditEntry",
    "ChangeLog",
    "Doc",
    "FileKeyStore",
    "IllegalTransition",
    "ImmutableError",
    "IntegrityError",
    "InvalidArgument",
    "Job",
    "JobCancelled",
    "KeyExists",
    "KeyStore",
    "KeyStoreUnavailable",
    "KeyUnavailable",
    "MemoryKeyStore",
    "MigrationError",
    "NotFound",
    "JobLimits",
    "StorageLimits",
    "StoragePolicy",
    "PayloadTooLarge",
    "QuotaExceeded",
    "RateState",
    "ServerKeyUnavailable",
    "Session",
    "User",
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
    "WindowsCredentialKeyStore",
    "Worker",
    "canonical_json",
    "canonical_json_bytes",
    "encrypt_existing",
    "keystore_from_env",
    "keystore_from_setting",
    "load_migrations",
    "migrate",
    "sha256_hex",
    "verify_store",
]
