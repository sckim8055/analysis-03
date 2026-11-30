"""응답 본문 모양 (T-40: OpenAPI 문서용 pydantic 모형).

라우트는 ``responses={상태: {"model": …}}`` 로 이 모형을 문서에만 건다 (응답을 걸러 내거나 바꾸지 않음 —
기존 응답 모양은 그대로이고 필드는 덧붙이기만 한다). 모형은 ``extra="allow"`` 이다 (요청 모형의
``extra="forbid"`` 와 다름): 선언한 필드는 언제나 있고, 덧붙인 필드가 더 있을 수 있다.
tests/test_t40_server.py 가 실제 응답을 이 모형으로 검증한다.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class Out(BaseModel):
    model_config = ConfigDict(extra="allow")


# ---- 공통 ----
class ErrorBody(Out):
    code: str
    message: str
    detail: Any = None


class ErrorResponse(Out):
    error: ErrorBody


class Health(Out):
    status: str
    version: str


class Encryption(Out):
    """저장 암호화 상태 (T-32). keystore: "windows" | "file" (테스트는 "memory"). 경로·키 없음."""

    enabled: bool
    keystore: str


class Meta(Out):
    app_version: str
    engine_version: str
    max_upload_bytes: int
    max_json_bytes: int
    max_file_bytes: int
    max_rows: int
    max_columns: int
    upload_kinds: list[str]
    google_sheet: bool
    doc_kinds: list[str]
    small_group_threshold: dict[str, int]
    efa_thresholds: dict[str, dict[str, float]]
    encryption: Encryption
    report_sections: list[str]


# ---- 프로젝트 ----
class Project(Out):
    id: uuid.UUID
    name: str
    project_seed: str
    created_at: datetime
    updated_at: datetime


class ProjectList(Out):
    projects: list[Project]


class ProjectDeleted(Out):
    deleted: dict[str, int]


# ---- 자료 ----
class SnapshotInfo(Out):
    id: uuid.UUID
    step: int
    parent_id: uuid.UUID | None
    sha256: str
    n_rows: int
    n_cols: int
    created_at: datetime


class UploadInfo(Out):
    id: uuid.UUID
    kind: str
    original_name: str
    sha256: str
    size_bytes: int
    created_at: datetime


class UploadListItem(UploadInfo):
    snapshot_id: uuid.UUID | None


class UploadList(Out):
    uploads: list[UploadListItem]


class Structure(Out):
    columns: list[str]
    n_rows: int
    suggested_roles: dict[str, Any]
    issues: dict[str, Any]
    small_groups: dict[str, Any]
    codebook: dict[str, Any]


class UploadIngest(Out):
    upload: UploadInfo
    snapshot: SnapshotInfo
    snapshot_created: bool
    encoding: str | None
    structure: Structure


class UploadDetail(Out):
    upload: UploadInfo
    snapshot: SnapshotInfo
    structure: Structure


class SnapshotList(Out):
    snapshots: list[SnapshotInfo]


class SnapshotDetail(Out):
    snapshot: SnapshotInfo
    base_snapshot_id: uuid.UUID
    hash: str
    base_hash: str
    columns: list[str]
    codebook: dict[str, Any]
    excluded: list[dict[str, Any]]
    changes: list[dict[str, Any]]
    issues: dict[str, Any]
    small_groups: dict[str, Any]
    small_group_threshold: int


class RowsPage(Out):
    model_config = ConfigDict(extra="allow")


class ChangesResult(Out):
    snapshot_id: uuid.UUID
    snapshot: SnapshotInfo
    snapshot_created: bool
    change_log_id: uuid.UUID
    n_operations: int
    issues: dict[str, Any]
    small_groups: dict[str, Any]


class ConfirmSample(Out):
    confirmed: bool
    snapshot_id: uuid.UUID
    sample_hash: str | None = None
    n: int | None = None
    snapshot_hash: str | None = None
    columns: list[str] | None = None
    confirmed_at: str | None = None
    workspace_version: int | None = None
    refusals: list[dict[str, Any]] | None = None


class FrequencyRow(Out):
    value: Any
    count: int
    numeric: bool
    label: str | None


class ColumnProfile(Out):
    column: str
    role: str
    n: int
    missing: int
    numeric_count: int
    text_count: int
    has_text: bool
    min: float | None
    max: float | None
    frequencies: list[FrequencyRow]
    out_of_range: list[dict[str, Any]]


class ProfilePage(Out):
    snapshot_id: uuid.UUID
    total_columns: int
    offset: int
    profiles: list[ColumnProfile]


class CategoryVariable(Out):
    column: str
    threshold: int
    n: int
    missing: int
    categories: list[dict[str, Any]]


class CategoryList(Out):
    snapshot_id: uuid.UUID
    threshold: int
    variables: list[CategoryVariable]


class CodeSuggestion(Out):
    snapshot_id: uuid.UUID
    column: str
    basis: str
    suggestion: list[dict[str, Any]]
    numeric_values: int
    applied: bool


# ---- 문서 ----
class Doc(Out):
    kind: str
    version: int
    sha256: str
    created_at: datetime
    body: Any


class DocPutResult(Doc):
    created: bool


class DocVersions(Out):
    kind: str
    versions: list[dict[str, Any]]


# ---- 모형 ----
class MatchResponse(Out):
    match: dict[str, Any]
    expanded: list[dict[str, Any]]


class HypothesesResponse(Out):
    hypotheses: dict[str, Any]
    merged_with_version: int | None
    match: dict[str, Any]


class TemplateCard(Out):
    id: str
    number: int
    group: str
    title: str
    method: dict[str, Any]
    default_options_text: str
    default_options: dict[str, Any]
    choices: dict[str, Any]
    shape: dict[str, Any]
    graph: dict[str, Any]
    hypothesis_kinds: dict[str, int]
    verified: bool
    verification: dict[str, Any]
    verified_alternatives: list[dict[str, Any]]


class TemplateCatalog(Out):
    format: str
    groups: list[dict[str, str]]
    templates: list[TemplateCard]
    blank: dict[str, Any]


# ---- 분석 ----
class SubmitResult(Out):
    run_id: uuid.UUID
    job_id: uuid.UUID | None
    status: str
    created: bool
    seed: int | None
    seed_derived: bool
    measurement_version: int | None


class RunMeta(Out):
    id: uuid.UUID
    status: str
    sample_sha256: str
    request_sha256: str
    seed: int | None
    engine_version: str
    request: dict[str, Any]
    error: Any
    result_sha256: str | None
    created_at: datetime
    finished_at: datetime | None


class RunDetail(Out):
    run: RunMeta
    result: dict[str, Any] | None
    display_order: dict[str, Any] | None


class RenderedTable(Out):
    title: str
    columns: list[str]
    rows: list[list[dict[str, Any]]]
    notes: list[str]
    verification: dict[str, Any]
    blocks: list[str]


class RunTables(Out):
    run_id: uuid.UUID
    analysis_type: str
    result_status: str
    tables: list[RenderedTable]
    paragraphs: list[dict[str, Any]]
    verdict_inputs: list[dict[str, Any]]
    verification: dict[str, Any] | None
    result_tables: list[dict[str, Any]]
    spss_layout: bool
    output_blocks: list[dict[str, Any]]


class SpssLayoutResponse(Out):
    run_id: uuid.UUID
    analysis_type: str
    layouts: list[dict[str, Any]]


class Job(Out):
    id: uuid.UUID
    kind: str
    status: str
    progress: int
    total: int | None
    attempts: int
    max_attempts: int
    cancel_requested: bool
    run_id: uuid.UUID | None
    error: Any
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class EfaSuggestion(Out):
    run_id: uuid.UUID
    mapping_version: int
    format: str
    status: str
    thresholds: dict[str, float]
    n_factors: int
    loading_table: str
    suggestion: dict[str, Any] | None
    items: list[dict[str, Any]]
    factor_assignment: dict[str, Any]
    designed_structure_differs: bool
    warnings: list[dict[str, Any]]
    cumulative_variance: dict[str, Any]
    applied: bool


# ---- 가설·계획 ----
class Evaluation(Out):
    hypotheses_version: int
    plan_version: int | None
    plan_hash: str
    results: list[dict[str, Any]]


class PlanRunResult(Out):
    plan_version: int
    plan_hash: str
    which: str
    analyses: dict[str, dict[str, Any]]


class PlanStatusItem(Out):
    id: str
    section: str
    purpose: str
    group: dict[str, Any] | None
    status: str
    run_id: uuid.UUID | None
    job: dict[str, Any] | None
    stale: bool
    stale_reasons: list[str]


class PlanStatus(Out):
    plan_version: int
    plan_hash: str
    plan_outdated: list[str]
    analyses: list[PlanStatusItem]


# ---- 작업 상태 ----
class StepState(Out):
    step: int
    name: str
    state: str  # not_started | done | stale
    reasons: list[str]
    marked_done: bool
    label: str | None


class Workspace(Out):
    version: int | None
    current_snapshot_id: str | None
    upload_id: str | None
    confirmed_sample: dict[str, Any] | None
    steps: list[StepState]
    marks: dict[str, Any]
    docs: dict[str, Any]
    measurement_effective: bool
    plan_version: int | None
