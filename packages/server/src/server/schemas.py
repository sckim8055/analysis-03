"""요청 본문 형식 (pydantic, 모르는 필드는 거부: ``extra="forbid"``)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr, field_validator

DOC_KINDS = ("mapping", "model", "hypotheses", "settings", "measurement")
DocKind = Literal["mapping", "model", "hypotheses", "settings", "measurement"]
VARIABLE_TYPES = ("independent", "mediator", "moderator", "dependent", "control", "other")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---- 프로젝트 ----
class ProjectCreate(Strict):
    name: StrictStr = Field(min_length=1, max_length=200)


class ProjectRename(Strict):
    name: StrictStr = Field(min_length=1, max_length=200)


# ---- 자료 ----
class GoogleSheetUpload(Strict):
    google_sheet_url: StrictStr = Field(min_length=1, max_length=2000)


class ChangeOperation(Strict):
    op: StrictStr
    params: dict[str, Any] = Field(default_factory=dict)
    reason: StrictStr = ""


class ChangeRequest(Strict):
    operations: list[ChangeOperation] = Field(min_length=1, max_length=5000)
    operator: StrictStr = Field(default="", max_length=200)


# ---- 문서 ----
class DocPut(Strict):
    body: Any


class MappingItem(Strict):
    name: StrictStr = Field(min_length=1)
    reverse: StrictBool = False


class MappingSubFactor(Strict):
    name: StrictStr = Field(min_length=1)
    label: StrictStr | None = None
    items: list[MappingItem] = Field(min_length=1)


class MappingVariable(Strict):
    name: StrictStr = Field(min_length=1)
    label: StrictStr | None = None
    type: Literal["independent", "mediator", "moderator", "dependent", "control", "other"]
    sub_factors: list[MappingSubFactor] = Field(min_length=1)


class MappingDoc(Strict):
    """변수 종류 → 변수 → 하위요인 → 문항(역문항 표시)."""

    sample_snapshot_id: uuid.UUID
    variables: list[MappingVariable] = Field(min_length=1)


class DisplayDoc(Strict):
    p_mode: Literal["A", "B", "C"] = "C"
    decimals: dict[str, StrictInt] = Field(default_factory=dict)
    star_target: Literal["statistic", "beta"] = "statistic"


class SettingsDoc(Strict):
    display: DisplayDoc = Field(default_factory=DisplayDoc)
    alpha: StrictFloat = Field(default=0.05, gt=0, lt=1)


class Override(Strict):
    status: StrictStr
    reason: StrictStr = Field(min_length=1, max_length=2000)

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


class HypothesesDoc(Strict):
    hypotheses: dict[str, Any]
    criteria: dict[str, Criterion] = Field(default_factory=dict)
    overrides: dict[str, Override] = Field(default_factory=dict)


# ---- 모형 도우미 ----
class MatchRequest(Strict):
    graph: dict[str, Any]
    others_as_cov: StrictBool = True


class HypothesesRequest(Strict):
    graph: dict[str, Any]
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
    reason: StrictStr = Field(min_length=1, max_length=2000)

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
    sample_snapshot_id: uuid.UUID
    which: Literal["standard", "hypotheses", "all"] = "all"


class EvaluateRequest(Strict):
    """run_ids 를 주지 않으면 저장된 계획의 실행 기록에서 찾는다."""

    run_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=200)


# ---- T-40: 측정 모형, 요인분석 제안, 보고서, 작업 상태 ----
class MeasurementScope(Strict):
    mode: Literal["pooled", "variable"]
    variables: list[StrictStr] | None = Field(default=None, min_length=1)


class MeasurementExtraction(Strict):
    rule: Literal["eigen", "fixed"]
    min_eigenvalue: StrictInt | StrictFloat | None = None
    n_factors: StrictInt | None = None


class ExcludedItem(Strict):
    item: StrictStr = Field(min_length=1)
    reason: StrictStr = Field(min_length=1, max_length=2000)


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
