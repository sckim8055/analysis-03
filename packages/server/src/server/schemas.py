"""요청 본문 형식 (pydantic, 모르는 필드는 거부: ``extra="forbid"``)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr, field_validator

DOC_KINDS = ("mapping", "model", "hypotheses", "settings")
DocKind = Literal["mapping", "model", "hypotheses", "settings"]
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
