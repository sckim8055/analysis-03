"""요청 본문 형식 (pydantic, 모르는 필드는 거부: ``extra="forbid"``)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr, field_validator, model_validator

DOC_KINDS = ("mapping", "model", "hypotheses", "settings", "measurement", "verdicts", "measurement_draft")
DocKind = Literal["mapping", "model", "hypotheses", "settings", "measurement", "verdicts", "measurement_draft"]
VARIABLE_TYPES = ("independent", "mediator", "moderator", "dependent", "control", "other")
# T-55 (F1): 저장되는 사용자 글의 길이 한도 (모든 모드)
MAX_REASON = 500  # 사유 (변경 작업·수동 판정·제외 문항)
MAX_LABEL = 500  # 레이블 (변수·하위요인·열·그래프 노드·변경 작업의 label·값 레이블)
MAX_OPERATOR = 100  # 변경 작업자 이름
MAX_DOC_BYTES = 1024 * 1024  # 문서 본문 (정규 JSON, 바이트)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---- 프로젝트 ----
class ProjectCreate(Strict):
    name: StrictStr = Field(min_length=1, max_length=200)


class ProjectRename(Strict):
    name: StrictStr = Field(min_length=1, max_length=200)


# ---- 자료 ----
class SessionRequest(Strict):
    """T-43: 일회용 실행 코드 (접속 주소의 ``#launch=``). F9: 또는 ``{"mode": "local"}`` (로컬 접속 방식; server.session).
    둘 중 하나만 준다."""

    code: StrictStr | None = Field(default=None, min_length=1, max_length=200)
    mode: Literal["local"] | None = None

    @model_validator(mode="after")
    def _one_of(self):
        if (self.code is None) == (self.mode is None):
            raise ValueError("code 와 mode 중 하나만 줘야 함")
        return self


class GoogleSheetUpload(Strict):
    google_sheet_url: StrictStr = Field(min_length=1, max_length=2000)


class ChangeOperation(Strict):
    op: StrictStr = Field(max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)
    reason: StrictStr = Field(default="", max_length=MAX_REASON)

    @field_validator("params")
    @classmethod
    def _label_lengths(cls, v: dict) -> dict:
        """T-55 (F1): 레이블(``label``)·값 레이블(``labels`` 의 값)은 MAX_LABEL 자까지."""
        label = v.get("label")
        if isinstance(label, str) and len(label) > MAX_LABEL:
            raise ValueError(f"label 은 {MAX_LABEL}자까지")
        labels = v.get("labels")
        if isinstance(labels, dict) and any(isinstance(x, str) and len(x) > MAX_LABEL for x in labels.values()):
            raise ValueError(f"값 레이블은 {MAX_LABEL}자까지")
        return v


class ChangeRequest(Strict):
    operations: list[ChangeOperation] = Field(min_length=1, max_length=5000)
    operator: StrictStr = Field(default="", max_length=MAX_OPERATOR)


# ---- 문서 ----
class DocPut(Strict):
    body: Any


class MappingItem(Strict):
    name: StrictStr = Field(min_length=1)
    reverse: StrictBool = False


class MappingSubFactor(Strict):
    name: StrictStr = Field(min_length=1)
    label: StrictStr | None = Field(default=None, max_length=MAX_LABEL)
    items: list[MappingItem] = Field(min_length=1)


class MappingVariable(Strict):
    name: StrictStr = Field(min_length=1)
    label: StrictStr | None = Field(default=None, max_length=MAX_LABEL)
    type: Literal["independent", "mediator", "moderator", "dependent", "control", "other"]
    sub_factors: list[MappingSubFactor] = Field(min_length=1)


class ColumnDerived(Strict):
    """열 변수의 표본 정보 (서버가 표본에서 계산해 덮어쓴다; 보낸 값은 무시)."""

    codes: list[StrictInt | StrictFloat] = Field(default_factory=list)
    n_codes: StrictInt = 0
    moderator_kind: Literal["dichotomous", "multicategorical", "continuous"] = "continuous"
    reference_code: StrictInt | StrictFloat | None = None


class MappingColumn(Strict):
    """T-41: 인구통계 열 변수 (자료 열 하나, 문항 없음). name 은 표본의 열 이름.
    type: X (이분형 예측변수만), W, Z, COV, G (집단 변수)."""

    kind: Literal["column"] = "column"
    name: StrictStr = Field(min_length=1)
    label: StrictStr | None = Field(default=None, max_length=MAX_LABEL)
    type: Literal["X", "W", "Z", "COV", "G"]
    derived: ColumnDerived | None = None


class MappingDoc(Strict):
    """변수 종류 → 변수 → 하위요인 → 문항(역문항 표시). T-41: columns = 열 변수."""

    sample_snapshot_id: uuid.UUID
    variables: list[MappingVariable] = Field(min_length=1)
    columns: list[MappingColumn] = Field(default_factory=list, max_length=200)


class DisplayDoc(Strict):
    p_mode: Literal["A", "B", "C"] = "C"
    decimals: dict[str, StrictInt] = Field(default_factory=dict)
    star_target: Literal["statistic", "beta"] = "statistic"


class ReportSettings(Strict):
    font_name: StrictStr = Field(default="맑은 고딕", min_length=1, max_length=100)
    font_size: StrictInt | StrictFloat = Field(default=10, ge=6, le=30)


class SettingsDoc(Strict):
    """프로젝트 설정 (T-41: 백엔드가 실제로 쓰는 값만; 모르는 키는 거부). 기본값은 GET /meta 의 settings_defaults.

    - display: p 표기 A/B/C, 수 종류별 소수 자리, 별표 대상 (reporting.numfmt.DisplaySettings)
    - alpha: 유의수준 / small_group_threshold: 소수 집단 기준 (스냅숏·범주 빈도 화면)
    - efa_thresholds: 문항 제거 제안 기준값 (efa/suggest) / harman_threshold: Harman 첫 요인 분산% 기준
    - report: 보고서 글꼴·크기 (report.docx) / boot, conf: 계획의 부트스트랩 기본값·신뢰수준
    요청이 값을 주면 요청 값이 앞선다.
    """

    display: DisplayDoc = Field(default_factory=DisplayDoc)
    alpha: StrictFloat = Field(default=0.05, gt=0, lt=1)
    small_group_threshold: StrictInt = Field(default=30, ge=1, le=10_000)
    efa_thresholds: "Thresholds" = Field(default_factory=lambda: Thresholds())
    harman_threshold: StrictInt | StrictFloat = Field(default=50, gt=0, lt=100)
    report: ReportSettings = Field(default_factory=ReportSettings)
    boot: StrictInt = Field(default=5000, ge=0, le=100_000)
    conf: StrictInt | StrictFloat = Field(default=95, gt=0, lt=100)

    @field_validator("boot")
    @classmethod
    def _boot(cls, v: int) -> int:
        if 0 < v < 1000:
            raise ValueError("boot 는 0 또는 1000 이상")
        return v


class Override(Strict):
    status: StrictStr
    reason: StrictStr = Field(min_length=1, max_length=MAX_REASON)

    @field_validator("reason")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("사유가 비어 있음")
        return v


class Criterion(Strict):
    """가설 하나의 판정 설정 (interpret.Claim). method 는 매개 가설에만 (기본 bootstrap)."""

    method: Literal["bootstrap", "sobel", "baron_kenny"] | None = None
    multi_index_rule: Literal["any", "all", "manual"] = "any"


class NumberSpec(Strict):
    number: StrictStr = Field(min_length=1, max_length=20)
    locked: StrictBool = True


class HypothesesDoc(Strict):
    """가설 목록 + (예전 방식) 판정 기준·수동 판정. T-41: order (부모 id 목록, 표시 순서), numbers (잠근 번호).
    수동 판정·판정 기준은 이제 verdicts 문서에 둔다 (여기 있는 것도 계속 읽는다)."""

    hypotheses: dict[str, Any]
    criteria: dict[str, Criterion] = Field(default_factory=dict)
    overrides: dict[str, Override] = Field(default_factory=dict)
    order: list[StrictStr] | None = Field(default=None, max_length=2000)
    numbers: dict[str, NumberSpec] = Field(default_factory=dict)


class VerdictsDoc(Strict):
    """T-41: 수동 판정과 가설별 판정 기준 (가설 문서와 따로; 실행을 낡게 하지 않는다)."""

    overrides: dict[str, Override] = Field(default_factory=dict)
    criteria: dict[str, Criterion] = Field(default_factory=dict)


# ---- 모형 도우미 ----
class GraphNodeIn(Strict):
    id: StrictStr
    role: StrictStr
    variable: StrictStr | None
    label: StrictStr | None = Field(default=None, max_length=MAX_LABEL)


class GraphPathIn(Strict):
    source: StrictStr
    target: StrictStr


class GraphModerationIn(Strict):
    moderator: StrictStr
    source: StrictStr
    target: StrictStr
    co_moderator: StrictStr | None = None


class GraphOptionsIn(Strict):
    cov_scope: StrictStr = "all"
    others_as_cov: StrictBool | None = None


class GraphIn(Strict):
    """연구모형 그래프 (modelspec.Graph.to_dict 모양). 구조 검사는 modelspec.validate 가 한다."""

    nodes: list[GraphNodeIn]
    paths: list[GraphPathIn] = Field(default_factory=list)
    moderations: list[GraphModerationIn] = Field(default_factory=list)
    options: GraphOptionsIn | None = None
    decisions: list[dict[str, Any]] = Field(default_factory=list)

    def plain(self) -> dict:
        return self.model_dump(exclude_unset=True, exclude_none=False)


class MatchRequest(Strict):
    graph: GraphIn
    others_as_cov: StrictBool | None = None


class HypothesesRequest(Strict):
    graph: GraphIn
    sub_factors: dict[str, list[StrictStr]] | None = None


# ---- 분석 ----
class Group(Strict):
    variable: StrictStr = Field(min_length=1)
    value: StrictInt | StrictFloat


class Analysis(Strict):
    id: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    request: dict[str, Any]
    group: Group | None = None


class AnalysisSubmit(Strict):
    sample_snapshot_id: uuid.UUID
    analysis: Analysis


class RunIds(Strict):
    run_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class OverrideRequest(Strict):
    status: StrictStr
    reason: StrictStr = Field(min_length=1, max_length=MAX_REASON)

    @field_validator("reason")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("사유가 비어 있음")
        return v


# ---- 분석 계획 (planner) ----
class PlanSettingsBody(Strict):
    """planner.settings 의 사용자 설정 (project_seed 와 비교 집단 코드는 서버가 채운다)."""

    unit: Literal["variable", "sub_factor"] = "variable"
    sub_factor_entry: Literal["simultaneous", "single"] = "simultaneous"
    mediation_criterion: Literal["bootstrap", "sobel", "baron_kenny"] = "bootstrap"
    boot: StrictInt = Field(default=5000, ge=0, le=100_000)
    conf: StrictInt | StrictFloat = Field(default=95, gt=0, lt=100)
    moments: StrictBool = True
    center: Literal[0, 1, 2] = 2
    comparison_group: StrictStr | None = Field(default=None, min_length=1)
    comparison_codes: list[StrictInt | StrictFloat] | None = Field(default=None, min_length=1, max_length=100)
    efa_scope: Literal["pooled", "variable"] = "pooled"
    efa_extraction: Literal["eigen", "designed"] = "eigen"
    efa_mineigen: StrictInt | StrictFloat = Field(default=1.0, ge=0)
    group_efa: StrictBool = False
    multicategorical: dict[str, Literal[1, 2, 3, 4]] = Field(default_factory=dict)


class PlanRequest(Strict):
    settings: PlanSettingsBody | None = None


class PlanRunRequest(Strict):
    """T-41: analysis_ids 를 주면 그 분석만 (which 와 함께 거른다)."""

    sample_snapshot_id: uuid.UUID
    which: Literal["standard", "hypotheses", "all"] = "all"
    analysis_ids: list[StrictStr] | None = Field(default=None, min_length=1, max_length=2000)


class CriterionRequest(Criterion):
    """T-41: POST hypotheses/{id}/criterion 의 본문 (verdicts 문서에 저장)."""


class EvaluateRequest(Strict):
    """run_ids 를 주지 않으면 저장된 계획의 실행 기록에서 찾는다."""

    run_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=200)


# ---- T-40: 측정 모형, 요인분석 제안, 보고서, 작업 상태 ----
class MeasurementScope(Strict):
    mode: Literal["pooled", "variable"]
    variables: list[StrictStr] | None = Field(default=None, min_length=1)


class ExtractionRule(Strict):
    rule: Literal["eigen", "fixed"]
    min_eigenvalue: StrictInt | StrictFloat | None = None
    n_factors: StrictInt | None = None


class MeasurementExtraction(Strict):
    """기본 규칙 + T-41 블록별 규칙 (planner.measurement 문서)."""

    rule: Literal["eigen", "fixed"] | None = None
    min_eigenvalue: StrictInt | StrictFloat | None = None
    n_factors: StrictInt | None = None
    blocks: dict[str, ExtractionRule] | None = None


class ExcludedItem(Strict):
    item: StrictStr = Field(min_length=1)
    reason: StrictStr = Field(min_length=1, max_length=MAX_REASON)


class Thresholds(Strict):
    """문항 제거 제안 기준값 (planner.efa.THRESHOLDS; 범위는 계획서 4.5 슬라이더)."""

    communality: StrictInt | StrictFloat | None = None
    loading: StrictInt | StrictFloat | None = None
    cross_loading: StrictInt | StrictFloat | None = None
    cumulative_variance: StrictInt | StrictFloat | None = None
    hide_below: StrictInt | StrictFloat | None = None

    def given(self) -> dict:
        return {k: v for k, v in self.model_dump().items() if v is not None}


class MeasurementDoc(Strict):
    """측정 모형 (planner.measurement). item_counts 는 서버가 계산해 붙인다 (보내면 거부)."""

    sample_snapshot_id: uuid.UUID
    mapping_version: StrictInt = Field(ge=1)
    scope: MeasurementScope
    extraction: MeasurementExtraction
    thresholds: Thresholds = Field(default_factory=Thresholds)
    excluded: list[ExcludedItem] = Field(default_factory=list, max_length=5000)
    efa_run_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    reliability_run_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)


class MeasurementDraftDoc(Strict):
    """T-41: 측정 모형 확정 전 작업 상태 (다시 불러와도 잃지 않게). 분석·계획에는 쓰지 않는다."""

    sample_snapshot_id: uuid.UUID | None = None
    mapping_version: StrictInt | None = Field(default=None, ge=1)
    scope: MeasurementScope | None = None
    extraction: MeasurementExtraction | None = None
    thresholds: Thresholds = Field(default_factory=Thresholds)
    excluded: list[ExcludedItem] = Field(default_factory=list, max_length=5000)
    efa_run_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    reliability_run_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    note: StrictStr | None = Field(default=None, max_length=5000)


class MappingSuggestRequest(Strict):
    """T-41: 문항 이름만으로 변수·하위요인 후보 제안 (planner.suggest_mapping)."""

    items: list[StrictStr] = Field(min_length=1, max_length=5000)


class EfaSuggestRequest(Strict):
    run_id: uuid.UUID
    thresholds: Thresholds | None = None


REPORT_SECTIONS = ("sample", "measurement", "descriptives", "hypotheses", "summary")


class ReportRequest(Strict):
    sections: list[Literal["sample", "measurement", "descriptives", "hypotheses", "summary"]] | None = Field(
        default=None, min_length=1, max_length=5)
    chapter: StrictInt | None = Field(default=None, ge=1, le=99)


class StepMark(Strict):
    done: StrictBool


class WorkspacePut(Strict):
    """사용자가 정하는 부분: 지금 스냅숏, 단계 표시 ("1"~"9")."""

    current_snapshot_id: uuid.UUID | None = None
    steps: dict[Literal["1", "2", "3", "4", "5", "6", "7", "8", "9"], StepMark] = Field(default_factory=dict)
SettingsDoc.model_rebuild()
