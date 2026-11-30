"""탐색적 요인분석 문항 제거 제안 (계획서 4.5; 순수 함수, 통계 계산 없음 — 결과 셀만 읽는다).

``efa_suggestion(result, mapping, thresholds=None) -> dict``

읽는 셀 (statcore.factor.efa 결과; 저장된 정확한 값 그대로 비교한다 — 표시용 반올림 없음)
- 공통성: ``communalities/<문항>/extraction``
- 적재값: 요인이 둘 이상이면 ``rotated_component_matrix/<문항>/<요인 번호>``, 하나이면
  ``component_matrix/<문항>/1`` (회전 없음)
- 누적 분산설명력: ``total_variance/<추출 요인 수>/extraction_cumulative_percent`` (%)

설계 구조는 mapping 문서(변수 → 하위요인 → 문항)에서 읽는다. 문항의 "설계 하위요인" 은 그 문항이 속한
하위요인이고, 하위요인 이름은 mapping 의 하위요인 이름이다 (변수에 하위요인이 하나뿐이면 변수 이름과 같다).

요인 ↔ 하위요인 대응: 요인마다, 최대 |적재값| 이 그 요인에 있는 문항들의 설계 하위요인을 세어 가장 많은
하위요인을 그 요인에 붙인다. 가장 많은 하위요인이 둘 이상이면 (동수) 그 요인은 ``ambiguous`` 이고,
최대 적재 요인이 ambiguous 인 문항에는 ④ 제안을 하지 않는다. 최대 적재 문항이 없는 요인은 ``empty``.

제안 (한 번에 한 문항, 우선순위 순; 같은 규칙 안에서 동점이면 결과의 문항 순서가 앞선 것)
① ``low_communality``: 공통성 < communality 인 문항 중 공통성이 가장 작은 것
② ``low_loading``: 최대 |적재값| < loading 인 문항 중 최대 |적재값| 이 가장 작은 것
③ ``cross_loading``: 두 번째로 큰 |적재값| ≥ cross_loading 인 문항 중 그 값이 가장 큰 것 (요인이 둘 이상일 때)
④ ``wrong_factor``: 최대 적재 요인에 붙은 하위요인이 설계 하위요인과 다른 문항 중, 설계 하위요인이 붙은
   요인(들)에서의 |적재값| 최댓값이 가장 작은 것 (설계 하위요인이 어느 요인에도 붙지 않았으면 0 으로 본다)
제안은 적용하지 않는다 (사용자가 문항을 빼고 다시 실행한다).

경고 (``warnings``)
- ``factor_count_differs``: 추출된 요인 수 ≠ 설계한 하위요인 수 (이 분석의 문항이 속한 하위요인 수)
- ``items_grouped_with_other_construct``: 최대 적재 요인에 붙은 하위요인이 설계와 다른 문항 목록
  (ambiguous 요인에 놓인 문항은 ``ambiguous_items`` 로 따로 적는다)
- ``ambiguous_factor``: 하위요인을 정할 수 없는 요인 (동수)
- ``cumulative_variance_low``: 누적 분산설명력 < cumulative_variance (%)

오류 (``status: "error"``, ``code``): ``not_factor_result``, ``result_error``, ``missing_cell``,
``item_not_in_mapping``, ``invalid_thresholds``. 0 이나 빈 제안으로 덮지 않는다.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from statcore.result import get_cell

from planner.common import MappingInfo

SUGGESTION_FORMAT = "planner.efa_suggestion.v1"

# 기준값: (기본값, 최소, 최대). F7: 범위를 0 부터 전체로 넓힘 (계수 0~1, 누적 분산 0~100 %; 기본값은 그대로)
THRESHOLDS: dict[str, tuple[float, float, float]] = {
    "communality": (0.40, 0.0, 1.0),
    "loading": (0.50, 0.0, 1.0),
    "cross_loading": (0.40, 0.0, 1.0),
    "cumulative_variance": (60.0, 0.0, 100.0),  # %
    "hide_below": (0.40, 0.0, 1.0),  # 작은 계수 숨김 (표 강조만; 제안에는 쓰지 않음)
}
RULES = ("low_communality", "low_loading", "cross_loading", "wrong_factor")


class EfaSuggestionError(ValueError):
    def __init__(self, code: str, detail: dict | None = None):
        super().__init__(code)
        self.code = code
        self.detail = detail or {}


def normalize_thresholds(thresholds: Mapping | None) -> dict[str, float]:
    """기본값을 채우고 범위를 검사한다 (모르는 키·범위 밖이면 EfaSuggestionError invalid_thresholds)."""
    given = dict(thresholds or {})
    unknown = sorted(set(given) - set(THRESHOLDS))
    if unknown:
        raise EfaSuggestionError("invalid_thresholds", {"unknown": unknown})
    out = {}
    for key, (default, lo, hi) in THRESHOLDS.items():
        v = given.get(key, default)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
            raise EfaSuggestionError("invalid_thresholds", {"key": key, "value": v, "min": lo, "max": hi})
        out[key] = float(v)
    return out


def _addr(table: str, row: str, col: str) -> str:
    return f"{table}/{row}/{col}"


def _cell(result: dict, table: str, row: str, col: str) -> float:
    try:
        v = get_cell(result, table, [row], col)
    except KeyError:
        raise EfaSuggestionError("missing_cell", {"address": _addr(table, row, col)}) from None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise EfaSuggestionError("missing_cell", {"address": _addr(table, row, col), "value": v})
    return float(v)


def _rows(result: dict, table: str) -> list[str]:
    for t in result.get("tables", []):
        if t.get("id") == table:
            seen: dict[str, None] = {}
            for c in t["cells"]:
                seen.setdefault(c["row"][0], None)
            return list(seen)
    return []


def _cols(result: dict, table: str) -> list[str]:
    for t in result.get("tables", []):
        if t.get("id") == table:
            seen: dict[str, None] = {}
            for c in t["cells"]:
                seen.setdefault(c["col"], None)
            return sorted(seen, key=lambda c: int(c))
    return []


def _designed(mapping: Mapping) -> dict[str, dict]:
    """문항 → {variable, sub_factor}."""
    out = {}
    for v in MappingInfo(mapping).variables:
        for sf in v["sub_factors"]:
            for item in sf["items"]:
                out[item] = {"variable": v["name"], "sub_factor": sf["name"]}
    return out


def _error(code: str, detail: dict) -> dict:
    return {"format": SUGGESTION_FORMAT, "status": "error", "code": code, "detail": detail}


def efa_suggestion(result: dict, mapping: Mapping, thresholds: Mapping | None = None) -> dict:
    """문항 제거 제안 (모듈 문서). 입력 오류는 status "error" dict 로 돌려준다."""
    try:
        th = normalize_thresholds(thresholds)
        return _suggest(result, mapping, th)
    except EfaSuggestionError as exc:
        return _error(exc.code, exc.detail)


def _suggest(result: dict, mapping: Mapping, th: dict[str, float]) -> dict:
    if result.get("analysis") != "factor.pca":
        raise EfaSuggestionError("not_factor_result", {"analysis": result.get("analysis")})
    if result.get("status") != "ok":
        codes = [m.get("code") for m in result.get("messages", []) if m.get("level") == "error"]
        raise EfaSuggestionError("result_error", {"codes": codes})
    items = _rows(result, "communalities")
    rotated = any(t.get("id") == "rotated_component_matrix" for t in result.get("tables", []))
    ltable = "rotated_component_matrix" if rotated else "component_matrix"
    factors = _cols(result, ltable)
    if not items or not factors:
        raise EfaSuggestionError("missing_cell", {"table": "communalities" if not items else ltable})
    design = _designed(mapping)
    missing = [i for i in items if i not in design]
    if missing:
        raise EfaSuggestionError("item_not_in_mapping", {"items": missing})

    # ---- 문항별 진단 (정확한 값) ----
    diag = []
    for item in items:
        comm = _cell(result, "communalities", item, "extraction")
        loads = {f: _cell(result, ltable, item, f) for f in factors}
        order = sorted(factors, key=lambda f: (-abs(loads[f]), int(f)))
        top, second = order[0], (order[1] if len(order) > 1 else None)
        diag.append({
            "item": item,
            "variable": design[item]["variable"],
            "designed": design[item]["sub_factor"],
            "communality": comm,
            "communality_cell": _addr("communalities", item, "extraction"),
            "loadings": {f: loads[f] for f in factors},
            "loading_cells": {f: _addr(ltable, item, f) for f in factors},
            "max_factor": top,
            "max_abs_loading": abs(loads[top]),
            "second_factor": second,
            "second_abs_loading": None if second is None else abs(loads[second]),
        })

    # ---- 요인 ↔ 하위요인 (다수결, 동수는 ambiguous) ----
    assignment = {}
    for f in factors:
        counts: dict[str, int] = {}
        for d in diag:
            if d["max_factor"] == f:
                counts[d["designed"]] = counts.get(d["designed"], 0) + 1
        if not counts:
            assignment[f] = {"status": "empty", "sub_factor": None, "counts": {}}
            continue
        best = max(counts.values())
        winners = sorted(k for k, v in counts.items() if v == best)
        assignment[f] = {"status": "assigned" if len(winners) == 1 else "ambiguous",
                         "sub_factor": winners[0] if len(winners) == 1 else None,
                         "candidates": winners, "counts": dict(sorted(counts.items()))}
    for d in diag:
        a = assignment[d["max_factor"]]
        d["max_factor_sub_factor"] = a["sub_factor"]
        d["max_factor_ambiguous"] = a["status"] == "ambiguous"
        own = [f for f in factors if assignment[f]["sub_factor"] == d["designed"]]
        d["designed_factors"] = own
        d["designed_abs_loading"] = max((abs(d["loadings"][f]) for f in own), default=0.0)
        d["flags"] = {
            "low_communality": d["communality"] < th["communality"],
            "low_loading": d["max_abs_loading"] < th["loading"],
            "cross_loading": d["second_abs_loading"] is not None and d["second_abs_loading"] >= th["cross_loading"],
            "wrong_factor": (not d["max_factor_ambiguous"]) and a["sub_factor"] is not None
            and a["sub_factor"] != d["designed"],
        }
        d["hidden_loadings"] = sorted((f for f in factors if abs(d["loadings"][f]) < th["hide_below"]), key=int)

    # ---- 제안 (한 문항) ----
    position = {d["item"]: i for i, d in enumerate(diag)}

    def pick(rule: str, key):
        cands = [d for d in diag if d["flags"][rule]]
        if not cands:
            return None
        return min(cands, key=lambda d: (key(d), position[d["item"]]))

    suggestion = None
    for rule, flag, key, evidence in (
        ("low_communality", "low_communality", lambda d: d["communality"],
         lambda d: [{"address": d["communality_cell"], "value": d["communality"], "threshold": th["communality"],
                     "comparison": "<"}]),
        ("low_loading", "low_loading", lambda d: d["max_abs_loading"],
         lambda d: [{"address": d["loading_cells"][d["max_factor"]], "value": d["loadings"][d["max_factor"]],
                     "threshold": th["loading"], "comparison": "|value| <"}]),
        ("cross_loading", "cross_loading", lambda d: -d["second_abs_loading"],
         lambda d: [{"address": d["loading_cells"][d["max_factor"]], "value": d["loadings"][d["max_factor"]]},
                    {"address": d["loading_cells"][d["second_factor"]], "value": d["loadings"][d["second_factor"]],
                     "threshold": th["cross_loading"], "comparison": "|value| >="}]),
        ("wrong_factor", "wrong_factor", lambda d: d["designed_abs_loading"],
         lambda d: [{"address": d["loading_cells"][d["max_factor"]], "value": d["loadings"][d["max_factor"]],
                     "factor": d["max_factor"], "factor_sub_factor": d["max_factor_sub_factor"],
                     "designed": d["designed"]}]
         + [{"address": d["loading_cells"][f], "value": d["loadings"][f], "factor": f, "factor_sub_factor": d["designed"]}
            for f in d["designed_factors"]]),
    ):
        d = pick(flag, key)
        if d is not None:
            suggestion = {"item": d["item"], "rule": rule, "priority": RULES.index(rule) + 1,
                          "designed": d["designed"], "variable": d["variable"], "evidence": evidence(d)}
            break

    # ---- 경고 ----
    k = len(factors)
    designed_subs = list(dict.fromkeys(design[i]["sub_factor"] for i in items))
    cum = _cell(result, "total_variance", str(k), "extraction_cumulative_percent")
    warnings = []
    if k != len(designed_subs):
        warnings.append({"code": "factor_count_differs", "extracted": k, "designed": len(designed_subs),
                         "designed_sub_factors": designed_subs})
    grouped = [{"item": d["item"], "designed": d["designed"], "factor": d["max_factor"],
                "grouped_with": d["max_factor_sub_factor"]} for d in diag if d["flags"]["wrong_factor"]]
    ambiguous_items = [d["item"] for d in diag if d["max_factor_ambiguous"]]
    if grouped:
        warnings.append({"code": "items_grouped_with_other_construct", "items": grouped})
    amb = [f for f in factors if assignment[f]["status"] == "ambiguous"]
    if amb:
        warnings.append({"code": "ambiguous_factor", "factors": amb, "items": ambiguous_items,
                         "candidates": {f: assignment[f]["candidates"] for f in amb}})
    cumulative = {"value": cum, "threshold": th["cumulative_variance"], "ok": cum >= th["cumulative_variance"],
                  "address": _addr("total_variance", str(k), "extraction_cumulative_percent")}
    if not cumulative["ok"]:
        warnings.append({"code": "cumulative_variance_low", "value": cum, "threshold": th["cumulative_variance"]})
    return {
        "format": SUGGESTION_FORMAT,
        "status": "ok",
        "thresholds": th,
        "n_factors": k,
        "loading_table": ltable,
        "suggestion": suggestion,
        "items": diag,
        "factor_assignment": assignment,
        "designed_structure_differs": bool(warnings and any(
            w["code"] in ("factor_count_differs", "items_grouped_with_other_construct", "ambiguous_factor")
            for w in warnings)),
        "warnings": warnings,
        "cumulative_variance": cumulative,
        "applied": False,
    }


__all__ = ["RULES", "SUGGESTION_FORMAT", "THRESHOLDS", "EfaSuggestionError", "efa_suggestion",
           "normalize_thresholds"]
