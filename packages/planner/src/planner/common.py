"""계획 공통 도우미: 계획 문제(issue), 정규 JSON·해시, mapping 문서 읽기, 요청 정규화·해시·시드.

계획 문제 코드 (``Plan.issues`` 의 ``code``; level 은 error / warning / info)
- ``model_not_matched`` (error): 그래프를 PROCESS 모형·회귀로 대응할 수 없음 (detail: status, errors) —
  가설 분석을 계획하지 않는다.
- ``hypotheses_invalid`` (error): 가설 목록을 읽을 수 없거나 status 가 error.
- ``no_hypotheses`` (info): 가설 목록이 없거나 비어 있음.
- ``unknown_hypothesis_node`` (error): 가설 항목이 그래프에 없는 노드를 가리킴 (그 항목은 계획하지 않음).
- ``hypothesis_structure_mismatch`` (error): 가설 항목의 구조(경로·간접 경로·조절)가 지금 대응한 모형에 없음.
- ``unsupported_kind`` (error): 모르는 가설 종류.
- ``baron_kenny_single_mediator_only`` (error): Baron–Kenny 기준은 매개변수 하나인 경로만 (직렬 경로는 불가).
- ``sobel_unavailable`` (warning): Sobel 기준인데 엔진이 정규이론 검정을 내지 않는 모형 (직렬 모형 6) —
  판정은 criterion_unavailable 로 보류된다.
- ``bootstrap_off`` (warning): boot = 0 인데 매개 판정 기준이 부트스트랩 ("판정 기준을 다시 고르세요").
- ``bootstrap_required`` (error): boot = 0 인데 조절된 매개 가설이 있음 (지수의 판정 수단이 부트스트랩뿐).
- ``no_index_for_model`` (info): 모형 58·59·92 에서 조절변수가 연속형 — 지수가 없어 사용자 판정.
- ``conditional_main_effect`` (info): 조절되는 경로의 직접효과 계수, 모형 3 의 2원 곱항 계수는 다른 조절변수
  = 0 (중심화하면 평균) 에서의 조건부 효과이다.
- ``separately_estimated`` (info): 그린 모형과 다른 모형으로 따로 추정한 가설 (표 주석이 그렇게 밝힌다).
- ``moderator_kind_assumed`` (warning): 조절변수가 척도 점수가 아니고 다범주 설정도 없음 — PROCESS 가
  값의 개수로 이분형/연속형을 정한다 (다범주이면 settings.multicategorical 에 mcw 를 지정해야 함).
- ``sub_factors_not_expanded`` (warning): 분석 단위가 하위요인인데 하위요인이 있는 변수의 가설에 하위가설이
  없음 (가설 목록을 하위요인으로 다시 만들어야 함) — 그 항목은 변수 수준으로 분석한다.
- ``comparison_codes_missing`` (error): 비교 집단 변수를 정했는데 집단 코드가 없음 (집단별 분석을 계획하지 않음).
- ``comparison_group_unknown`` (error): 비교 집단 변수가 표본의 인구통계 열이 아님.
- ``comparison_group_excluded`` (info): 비교 집단 모드에서 그 분석을 집단별로 계획하지 않음
  (detail.reason: own_variable / moderator / measurement_model).
- ``comparison_group_blocked`` (warning): 비교 집단 변수를 그 분석의 조절변수(W·Z, 조절 회귀의 W)로 씀 —
  같은 변수로 나누고 또 조절할 수 없어 집단별 분석을 만들지 않는다 (실행 전 차단; 전체 표본 분석은 남음.
  detail: analysis, role). ``comparison_group_excluded`` (reason moderator) 와 함께 나온다.
- ``comparison_group_not_replicated`` (info): 비교 집단 변수가 그 분석의 t 검정 집단·분산분석 요인·교차표
  변수·EXAMINE BY 자신이라 집단별로 복제하지 않음 (의미 없음; detail: analysis, role).
- ``comparison_sizes_missing`` (warning): 집단 크기를 받지 못해 집단 n 검사를 하지 못함.
- ``group_small`` (warning): 비교 집단의 사례 수가 30 미만 (detail: variable, value, n, threshold).
- ``group_too_small`` (warning): 집단 사례 수 ≤ 회귀 예측변수 수 + 1 이라 그 집단의 그 분석을 계획하지 않음
  (detail: analysis, value, n, predictors; 연결의 groups 에 ``not_planned`` 로 남는다). 다범주 조절변수가
  있는 PROCESS 모형의 예측변수 수는 더미 하나로 센 하한 (detail.lower_bound = true).
- ``no_demographics`` (info): 표본에 인구통계 열이 없어 빈도분석을 계획하지 않음.
- ``too_few_items`` (warning): 신뢰도·요인분석에 쓸 문항이 너무 적음 (그 분석을 계획하지 않음).
- ``too_few_scores`` (info): 척도 점수가 하나뿐이라 상관분석을 계획하지 않음.
- ``expansion_not_matched`` (error, T-41): X 여럿·Y 여럿 그래프를 나눈 그래프 하나가 대응하지 않음
  (detail: x, y, status) — 그 그래프의 가설은 계획하지 않는다 (나머지는 계획).
- ``multicategorical_reference`` (info, T-41): 다범주 조절변수(열 변수, 서로 다른 코드 3~9개)의 기준 집단은
  가장 작은 코드 (detail: variable, reference_code, codes, mcw).
- ``column_role_mismatch`` (warning, T-41): mapping 의 열 변수(kind column)를 그 type 과 다른 역할의 노드로 씀
  (detail: node, variable, role, type) — 계획은 그대로 한다.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping

import repro
from runner import request_hash
from runner.seed import needs_seed, request_seed

LEVELS = ("error", "warning", "info")
ISSUE_CODES = (
    "model_not_matched",
    "hypotheses_invalid",
    "no_hypotheses",
    "unknown_hypothesis_node",
    "hypothesis_structure_mismatch",
    "unsupported_kind",
    "baron_kenny_single_mediator_only",
    "sobel_unavailable",
    "bootstrap_off",
    "bootstrap_required",
    "no_index_for_model",
    "conditional_main_effect",
    "separately_estimated",
    "moderator_kind_assumed",
    "sub_factors_not_expanded",
    "comparison_codes_missing",
    "comparison_group_unknown",
    "comparison_group_excluded",
    "comparison_group_blocked",
    "comparison_group_not_replicated",
    "comparison_sizes_missing",
    "group_small",
    "group_too_small",
    "no_demographics",
    "too_few_items",
    "too_few_scores",
    "expansion_not_matched",
    "multicategorical_reference",
    "column_role_mismatch",
)


def issue(code: str, level: str, **detail) -> dict:
    if code not in ISSUE_CODES:
        raise ValueError(f"모르는 계획 문제 코드: {code!r}")
    if level not in LEVELS:
        raise ValueError(f"level: {LEVELS} ({level!r})")
    return {"code": code, "level": level, "detail": detail}


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha256(obj) -> str:
    return "sha256:" + hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 요청
# ---------------------------------------------------------------------------


def normalize(request: Mapping) -> dict:
    """repro 의 요청 정규화 (형식·기본값의 단일 정의)."""
    return repro.normalize_request(dict(request))


def group_dict(variable: str, value) -> dict:
    return {"variable": variable, "value": float(value)}


def with_seed(request: dict, project_seed: int | None, group: dict | None) -> dict:
    """시드가 필요한 PROCESS 요청에 시드를 채운다 (프로젝트 시드 + 시드 없는 요청의 해시 + 집단).

    시드는 분석 id 가 아니라 요청 내용에서 파생하므로, 계획을 다시 만들어 id 순서가 바뀌어도 같다.
    project_seed 가 None 이면 시드를 채우지 않는다 (정규화는 시드 없는 boot > 0 을 거부하므로
    해시용으로 boot 를 그대로 둔 요청을 돌려준다).
    """
    req = dict(request)
    if not needs_seed(req) or project_seed is None:
        return req
    key = "plan-" + sha256({k: v for k, v in req.items() if k != "seed"})[7:31]
    req["seed"] = request_seed(project_seed, key, group)
    return req


def finish_request(request: dict, project_seed: int | None, group: dict | None) -> tuple[dict, str]:
    """(정규화한 요청, runner.request_hash). 시드를 채울 수 없는 요청은 시드 자리 없이 해시한다."""
    req = with_seed(request, project_seed, group)
    if needs_seed(req):
        # 프로젝트 시드 없이 만든 계획 (단위 테스트 등): 시드만 빼고 정규화를 검사한다
        probe = normalize({**req, "seed": 1})
        probe.pop("seed")
        norm = {**probe, "seed": None}
        return norm, sha256({"format": "planner.unseeded.v1", "request": norm, "group": group})
    norm = normalize(req)
    return norm, request_hash(norm, group)


# ---------------------------------------------------------------------------
# mapping 문서 (server.schemas.MappingDoc 과 같은 모양)
# ---------------------------------------------------------------------------


COLUMN_TYPES = ("X", "W", "Z", "COV", "G")


def moderator_kind_from_codes(n_codes: int) -> str:
    """T-41: 표본의 서로 다른 코드 수로 조절변수 종류 (2 → dichotomous, 3~9 → multicategorical, 그 밖 continuous)."""
    if n_codes == 2:
        return "dichotomous"
    if 3 <= n_codes <= 9:
        return "multicategorical"
    return "continuous"


class MappingInfo:
    """변수 종류 → 변수 → 하위요인 → 문항. T-41: ``columns`` = 열 변수 (kind column; 문항 없는 자료 열 하나)
    이름 → {"type", "label", "derived": {"codes", "n_codes", "moderator_kind", "reference_code"}}."""

    def __init__(self, body: Mapping | None):
        self.columns: dict[str, dict] = {}
        for col in (body or {}).get("columns", []) or []:
            self.columns[col["name"]] = {"type": col.get("type"), "label": col.get("label"),
                                         "derived": dict(col.get("derived") or {})}
        self.variables: list[dict] = []
        for var in (body or {}).get("variables", []):
            subs = [{"name": sf["name"], "items": [it["name"] for it in sf["items"]],
                     "reverse": [it["name"] for it in sf["items"] if it.get("reverse")]}
                    for sf in var["sub_factors"]]
            self.variables.append({"name": var["name"], "type": var.get("type", "other"), "sub_factors": subs,
                                   "items": [i for sf in subs for i in sf["items"]],
                                   "reverse": [i for sf in subs for i in sf["reverse"]]})

    @property
    def sub_factors(self) -> dict[str, list[str]]:
        """하위요인이 둘 이상인 변수 → 하위요인 이름 (modelspec.hypotheses 의 sub_factors 와 같음)."""
        return {v["name"]: [sf["name"] for sf in v["sub_factors"]] for v in self.variables
                if len(v["sub_factors"]) > 1}

    @property
    def score_names(self) -> list[str]:
        """척도 점수 이름 (server.data.mapping_scores 와 같은 순서: 변수, 그 하위요인들)."""
        out = []
        for v in self.variables:
            out.append(v["name"])
            if len(v["sub_factors"]) > 1:
                out.extend(sf["name"] for sf in v["sub_factors"])
        return out

    def is_scale(self, name: str | None) -> bool:
        return name is not None and name in self.score_names

    def column_kind(self, name: str | None) -> str | None:
        """열 변수의 조절변수 종류 (서버가 표본에서 정한 값) 또는 None (열 변수가 아니거나 모름)."""
        if name is None or name not in self.columns:
            return None
        return self.columns[name]["derived"].get("moderator_kind")
