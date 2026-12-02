"""응답 본문 모양 (T-40: OpenAPI 문서용 pydantic 모형).

라우트는 ``responses={상태: {"model": …}}`` 로 이 모형을 문서에만 건다 (응답을 걸러 내거나 바꾸지 않음 —
기존 응답 모양은 그대로이고 필드는 덧붙이기만 한다). 모형은 ``extra="allow"`` 이다 (요청 모형의
``extra="forbid"`` 와 다름): 선언한 필드는 언제나 있고, 덧붙인 필드가 더 있을 수 있다.
tests/test_t40_server.py 가 실제 응답을 이 모형으로 검증한다.

T-41: 그래프, 대응 결과, 가설 목록, 계획(분석·연결·문제), 템플릿 카드, verdicts, 표·칸·문단·판정 근거를 실제 모형으로
선언한다 (생성되는 TypeScript 형이 정확하도록; 응답은 거르지 않는다).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Out(BaseModel):
    model_config = ConfigDict(extra="allow")


# ---- 공통 ----
class ErrorBody(Out):
    code: str
    message: str
    detail: Any = None


class ErrorResponse(Out):
    error: ErrorBody


# ---- T-41: 그래프·대응·가설 ----
class GraphNode(Out):
    id: str
    role: str
    variable: str | None
    label: str | None = None


class GraphPath(Out):
    source: str
    target: str


class GraphModeration(Out):
    moderator: str
    source: str
    target: str
    co_moderator: str | None = None


class GraphOptions(Out):
    cov_scope: str = "all"
    others_as_cov: bool | None = None


class Graph(Out):
    nodes: list[GraphNode]
    paths: list[GraphPath]
    moderations: list[GraphModeration]
    options: GraphOptions
    decisions: list[dict[str, Any]]


class GraphError(Out):
    code: str
    detail: dict[str, Any] | None = None


class ProcessArguments(Out):
    model: int
    y: str | None
    x: str | None
    m: list[str | None]
    w: str | None
    z: str | None
    cov: list[str]


class EdgeDescription(Out):
    kind: str
    source: str
    target: str
    text: str
    moderators: list[str] | None = None


class MatchCandidate(Out):
    model: int
    n_mediators: int
    distance: int
    assignment: dict[str, str | None]
    missing_nodes: list[str]
    extra_nodes: list[str]
    missing: list[EdgeDescription]
    extra: list[EdgeDescription]


class MatchAlternative(Out):
    model: int
    n_mediators: int
    assignment: dict[str, str]
    arguments: ProcessArguments


class MatchResult(Out):
    status: str  # matched | ambiguous | no_match | regression | error
    model: int | None
    n_mediators: int | None
    assignment: dict[str, str] | None
    arguments: ProcessArguments | None
    predictors: list[str]
    candidates: list[MatchCandidate]
    matches: list[MatchAlternative]
    errors: list[GraphError]
    decisions: list[dict[str, Any]]
    options: dict[str, Any]


class ExpansionRef(Out):
    x: str | None
    y: str | None


class ExpansionSummary(ExpansionRef):
    status: str
    model: int | None
    n_mediators: int | None
    supported: bool


class ExpandedGraph(ExpansionRef):
    graph: Graph
    match: MatchResult
    supported: bool


class HypothesisAnalysis(Out):
    method: str  # process | regression
    model: int | None
    arguments: dict[str, Any]
    read: list[dict[str, Any]]


class HypothesisItem(Out):
    id: str
    key: str
    kind: str
    nodes: list[str]
    roles: list[str]
    variables: list[str]
    labels: list[str]
    expected: str | None
    text: str
    text_edited: bool
    analysis: HypothesisAnalysis
    children: list["HypothesisItem"]
    expansion: ExpansionRef | None = None
    display_number: str | None = None


class HypothesisList(Out):
    status: str
    model: int | None
    items: list[HypothesisItem]
    errors: list[GraphError]
    decisions: list[dict[str, Any]]
    expansions: list[ExpansionSummary] = []


class NumberSpec(Out):
    number: str
    locked: bool


# ---- T-41: 계획 ----
class PlanGroup(Out):
    variable: str
    value: float


class PlanAnalysis(Out):
    id: str
    section: str
    purpose: str
    request: dict[str, Any]
    group: PlanGroup | None
    request_hash: str
    used_by: list[str]
    separately_estimated: bool
    base: str | None


class Locator(Out):
    reader: str
    args: dict[str, Any]
    cells: list[dict[str, Any]]


class PlanLinkGroup(Out):
    value: float
    analysis: str | None
    not_planned: str | None = None


class PlanLink(Out):
    hypothesis: str
    parent: str | None
    kind: str
    analysis: str | None
    locator: Locator | None
    criterion: str | None
    multi_index_rule: str
    separately_estimated: bool
    method: str | None
    model: int | None
    decision: dict[str, Any] | None
    groups: list[PlanLinkGroup]


class PlanIssue(Out):
    code: str
    level: str
    detail: dict[str, Any]


class PlanBody(Out):
    format: str
    settings: dict[str, Any]
    sources: dict[str, Any]
    match: dict[str, Any]
    analyses: list[PlanAnalysis]
    links: list[PlanLink]
    issues: list[PlanIssue]
    hash: str


# ---- T-41: 표·문단·판정 ----
class Paragraph(Out):
    text: str
    italic: list[list[int]]
    evidence: list[Any]
    statements: list[dict[str, Any]]


class Verdict(Out):
    status: str
    decision: str
    type: str  # leaf | hypothesis


class VerdictInput(Out):
    id: str
    kind: str
    expected: str | None
    method: str | None
    multi_index_rule: str
    analysis_id: str
    locator: Locator
    evidence: list[str]
    display_number: str | None = None


class HypothesisChildVerdict(Out):
    id: str
    text: str | None
    method: str | None
    multi_index_rule: str
    verdict: Verdict
    run_id: str | None
    analysis_id: str | None
    separately_estimated: bool
    criterion: str | None
    locator: Locator | None
    decision: dict[str, Any] | None
    display_number: str | None = None


class HypothesisGroupVerdict(Out):
    value: float
    verdict: Verdict
    run_id: str | None
    children: list[HypothesisChildVerdict]
    analysis_id: str | None
    paragraph: Paragraph


class HypothesisVerdict(Out):
    id: str
    kind: str
    text: str | None
    method: str | None
    multi_index_rule: str
    verdict: Verdict
    run_id: str | None
    analysis_id: str | None
    separately_estimated: bool
    criterion: str | None
    locator: Locator | None
    decision: dict[str, Any] | None
    children: list[HypothesisChildVerdict]
    paragraph: Paragraph
    groups: list[HypothesisGroupVerdict]
    display_number: str | None = None


class RenderedCell(Out):
    text: str
    source: str | None
    verification: dict[str, Any] | None = None
    changed: bool | None = None


class Health(Out):
    status: str
    version: str
    worker: Literal["up", "down", "external"]  # F9: 감독하는 워커의 상태 (external = 이 프로세스가 관리하지 않음)
    worker_seen_s: float | None  # F9: 어느 워커든 마지막 생존 기록 뒤 지난 초 (null = 기록 없음)


class SessionToken(Out):
    """T-43: POST /session 의 응답 (이 토큰을 Authorization: Bearer 로 쓴다)."""

    token: str
    token_type: str


class Encryption(Out):
    """저장 암호화 상태 (T-32). keystore: "windows" | "file" (테스트는 "memory"). 경로·키 없음."""

    enabled: bool
    keystore: str


class Meta(Out):
    app_version: str
    access: Literal["launch", "local"]  # F9: 접속 방식 (local = 실행 코드 없이 같은 출처 화면이 세션을 받음)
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
    settings_defaults: dict[str, Any]
    max_cells: int  # T-43: 업로드 셀 예산 (행 × 열)
    limits: dict[str, int]  # T-43: 범주 수·표 칸 한도 (statcore.limits + reporting.table.MAX_RENDER_CELLS)
    efa_eigenvalue: dict[str, float]  # F7: 고유값 기준 {default, min, max} (planner.measurement.EIGEN_RANGE)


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
    encoding: str | None = None
    sheet: str | None = None
    status: str = "done"  # T-43: queued | running | done | failed | cancelled | missing (읽기 작업 상태)
    job_id: uuid.UUID | None = None  # T-43: 읽기 작업 (작업 종류 ingest)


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
    """POST uploads 의 201 (읽기가 기다림 시간 안에 끝남) 과 같은 필드."""

    upload: UploadListItem
    snapshot: SnapshotInfo
    snapshot_created: bool | None
    encoding: str | None
    structure: Structure
    status: str = "done"
    job_id: uuid.UUID | None = None


class UploadAccepted(Out):
    """T-43: POST uploads 의 202 — 읽기 작업이 아직 끝나지 않음 (GET status_url 로 상태 확인)."""

    upload: UploadListItem
    job_id: uuid.UUID
    status: str
    status_url: str


class UploadDetail(Out):
    """T-43: 읽기 상태. done 이면 snapshot·structure 가 있고, failed 이면 error."""

    upload: UploadListItem
    status: str
    job_id: uuid.UUID | None
    error: ErrorBody | None
    snapshot: SnapshotInfo | None
    snapshot_created: bool | None
    encoding: str | None
    structure: Structure | None


class SnapshotList(Out):
    snapshots: list[SnapshotInfo]


class DerivedColumn(Out):
    """F7: 변경 기록의 recode_to_new_column 으로 만든 열 (취소되지 않은 것, 지금 스냅숏에 있는 열만)."""

    column: str
    source: str
    seq: int


class DerivedDefinition(Out):
    """F8: 파생 열의 지금 정의 (dataprep 재생기 기준: 다시 정의·병합 풀기·undo 반영). seq = 지금 정의를 만든 작업
    순번 (recode_to_new_column 또는 redefine_derived_column), mapping = [원래 값, 새 값] 목록 (목록에 없는 값은
    그대로 옮김), definition = 몇 번째 정의 (만들 때 1, 다시 정의할 때마다 1 씩)."""

    column: str
    source: str
    seq: int
    mapping: list[list[Any]]
    definition: int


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
    derived_columns: list[DerivedColumn]  # F7: 범주 병합 등으로 만든 열과 원래 열 (변경 기록에서)
    derived_definitions: list[DerivedDefinition] = []  # F8: 파생 열의 지금 정의 (병합 다시 정의 화면)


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


class ImpactColumn(Out):
    """F8: 작업으로 값·속성이 달라지는 열. change: added | removed | changed. 코드는 제외되지 않은 행의 값."""

    column: str
    change: str
    removed_codes: list[Any]
    added_codes: list[Any]


class ImpactUsage(Out):
    """F8: 바뀌는 열을 쓰는 저장된 문서·실행. kind: mapping_column | model_node | comparison_group |
    multicategorical | run. ref: mapping 열 변수의 type, 모형 노드 id, 다범주 코딩, 실행의 분석 id."""

    kind: str
    column: str
    doc_kind: str | None
    doc_version: int | None
    ref: str | None
    role: str | None
    run_id: uuid.UUID | None
    run_status: str | None
    removed_codes: list[Any]
    reference_code_removed: bool


class ImpactStep(Out):
    step: int
    name: str
    already: bool  # 이미 재실행 필요인 단계


class ChangeImpact(Out):
    """F8: 변경 작업의 영향 (dry-run; 저장하지 않음). sample_changes 이면 stale_steps 가 "재실행 필요"가 된다."""

    snapshot_id: uuid.UUID
    changes_data: bool
    hash_after: str
    columns: list[ImpactColumn]
    sample_confirmed: bool
    sample_changes: bool
    stale_steps: list[ImpactStep]
    usages: list[ImpactUsage]
    finished_runs_on_sample: int  # 확정한 표본으로 끝난 실행 수 (표본이 바뀌면 모두 재실행 필요)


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


class ReversePair(Out):
    """F7: 역문항 계산 미리보기 한 줄 — 원값 from 이 분석 때 to 로 계산됨 ((min + max) − v; 정규 코드 문자열)."""

    from_: str = Field(alias="from")
    to: str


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
    frequencies: list[FrequencyRow]  # T-55: 많은 순 상위 50 개 (truncated 이면 일부)
    out_of_range: list[dict[str, Any]]  # T-55: 앞 50 개 (전체 수는 out_of_range_count)
    reverse_preview: list[ReversePair] | None  # F7: 역문항 계산 미리보기 (정수 척도 문항만)
    distinct: int  # T-55 (F2): 서로 다른 값 수
    truncated: bool  # T-55 (F2): frequencies 가 상위 50 개만인지
    out_of_range_count: int  # T-55 (F2)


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
    next_code: int  # F7: 범주 병합에 쓸 다음 빈 숫자 코드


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
    match: MatchResult
    expanded: list[ExpandedGraph]
    supported: bool
    # F11: 모형 노드의 변수 중 지금 mapping(변수·열 변수)에 없는 것 (노드 순서; mapping 이 없으면 빈 목록)
    missing_variables: list[str]


class HypothesesResponse(Out):
    hypotheses: HypothesisList
    merged_with_version: int | None
    match: MatchResult
    order: list[str] | None
    numbers: dict[str, NumberSpec]
    display_numbers: dict[str, str]
    expansions: list[ExpansionSummary]
    # F11: 모형 노드의 변수 중 지금 mapping(변수·열 변수)에 없는 것
    missing_variables: list[str]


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
    graph: Graph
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
    rows: list[list[RenderedCell]]
    notes: list[str]
    verification: dict[str, Any]
    blocks: list[str]


class RunTables(Out):
    run_id: uuid.UUID
    analysis_type: str
    result_status: str
    tables: list[RenderedTable]
    paragraphs: list[Paragraph]
    verdict_inputs: list[VerdictInput]
    verification: dict[str, Any] | None
    result_tables: list[dict[str, Any]]
    spss_layout: bool
    output_blocks: list[dict[str, Any]]
    compare_to: uuid.UUID | None = None


class SpssLayoutCell(Out):
    address: str
    value: float | int | None
    text: str
    decimals: int


class SpssLayoutRow(Out):
    labels: list[str]
    cells: list[SpssLayoutCell | None]


class SpssLayout(Out):
    title: str
    sheet_name: str
    label_headers: list[str]
    column_headers: list[list[str]]
    header_depth: int
    rows: list[SpssLayoutRow]
    correspondence: list[dict[str, Any]]
    column_decimals: list[int]


class SpssLayoutResponse(Out):
    run_id: uuid.UUID
    analysis_type: str
    layouts: list[SpssLayout]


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
    verdicts_version: int | None = None
    plan_version: int | None
    plan_hash: str
    results: list[HypothesisVerdict]


class PlanRunResult(Out):
    plan_version: int
    plan_hash: str
    which: str
    analysis_ids: list[str] | None = None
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
    docs_changed: list[str] = []
    analyses: list[PlanStatusItem]


class PlanDoc(Out):
    kind: str
    version: int
    sha256: str
    created_at: datetime
    body: PlanBody


class PlanDocPutResult(PlanDoc):
    created: bool


class VerdictsBody(Out):
    overrides: dict[str, dict[str, Any]]
    criteria: dict[str, dict[str, Any]]


class VerdictsDocPutResult(Out):
    kind: str
    version: int
    sha256: str
    created_at: datetime
    body: VerdictsBody
    created: bool


class PlanRunHistoryItem(Out):
    run_id: uuid.UUID
    finished_at: datetime | None
    plan_version: int | None
    request: dict[str, Any]
    group: dict[str, Any] | None
    is_current: bool
    diff: list[dict[str, Any]]


class PlanRunHistory(Out):
    analysis_id: str
    current_request: dict[str, Any] | None
    runs: list[PlanRunHistoryItem]


class GroupCell(Out):
    text: str
    source: str | None
    run_id: str | None
    block: int | None


class GroupBlockInfo(Out):
    label: str
    run_id: str | None
    columns: list[str]


class GroupStackedTable(Out):
    block: str
    run_id: str | None
    title: str
    columns: list[str]
    rows: list[list[GroupCell]]
    notes: list[str]


class GroupArrangement(Out):
    layout: str  # side_by_side | stacked
    reason: str | None
    title: str
    max_columns: int
    label_headers: list[str] | None = None
    blocks: list[GroupBlockInfo] | None = None
    rows: list[list[GroupCell]] | None = None
    notes: list[str] | None = None
    tables: list[GroupStackedTable] | None = None


class GroupTables(Out):
    analysis_id: str
    requested_layout: str
    blocks: list[dict[str, Any]]
    missing: list[dict[str, Any]]
    tables: list[GroupArrangement]


class MappingSuggestionSubFactor(Out):
    name: str
    items: list[str]
    basis: str


class MappingSuggestionVariable(Out):
    name: str
    items: list[str]
    sub_factors: list[MappingSuggestionSubFactor]


class MappingSuggestion(Out):
    format: str
    variables: list[MappingSuggestionVariable]
    unmatched: list[str]
    duplicates: list[str]
    applied: bool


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


HypothesisItem.model_rebuild()
