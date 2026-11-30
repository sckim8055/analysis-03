"""측정 모형 문서 (doc 종류 ``measurement``, 계획서 4.5 "분석 확정 및 승인") — 순수 함수.

문서 본문 (서버가 검사하고 ``item_counts`` 를 붙여 저장한다)
- ``sample_snapshot_id``: 분석 표본 스냅숏 (mapping 문서의 것과 같아야 함)
- ``mapping_version``: 이 측정 모형이 바탕으로 한 mapping 문서 버전
- ``scope``: ``{"mode": "pooled" | "variable", "variables": [변수…] | null}`` — 요인분석 범위
  (pooled = 변수 종류별 문항 전체 또는 고른 변수들을 묶어서, variable = 변수별). 표 주석에 적는다.
- ``extraction``: ``{"rule": "eigen", "min_eigenvalue": x}`` 또는 ``{"rule": "fixed", "n_factors": k}`` (기본 규칙)
  + T-41 ``"blocks": {블록 id: {"rule": "eigen", "min_eigenvalue": x} | {"rule": "fixed", "n_factors": k}}`` —
  요인분석 블록마다 자기 규칙 (``efa_blocks``: 묶어서(pooled) 범위는 변수 종류, 고른 변수가 있으면 ``selected``
  하나, 변수별 범위는 변수 이름). 저장 본문의 ``blocks`` 에는 모든 블록의 규칙이 들어간다 (주지 않은 블록은
  기본 규칙). 요인 수 고정은 블록마다 1 ~ 그 블록 문항 수로 검사한다 (``invalid_extraction``, detail.block).
  모르는 블록 id 는 ``unknown_block``.
- ``thresholds``: 문항 제거 제안 기준값 (planner.efa.THRESHOLDS 의 키; 빠진 키는 기본값)
- ``excluded``: ``[{"item": 문항, "reason": 사유}]`` — 계산에서 완전히 빠지는 문항
- ``efa_run_ids``, ``reliability_run_ids``: 근거가 된 실행 id
- ``item_counts`` (파생, 서버가 계산): 변수·하위요인마다 최초 문항 수 → 최종 문항 수 (논문 표 4-7)

유효 mapping (``effective_mapping``): mapping 에서 제외 문항을 지운 것. 점수 정의(server.data.mapping_scores)
와 기본 분석(신뢰도·요인분석·Harman, planner.standard_analyses), 가설 계획이 모두 이것을 쓴다 — 제외 문항은
표에서 숨기는 것이 아니라 계산에서 빠진다. 하위요인의 문항이 모두 제외되면 오류 (``empty_scale``).
"""

from __future__ import annotations

import copy
from collections.abc import Mapping

from planner.efa import normalize_thresholds

MEASUREMENT_DOC = "measurement"
SCOPE_MODES = ("pooled", "variable")
EXTRACTION_RULES = ("eigen", "fixed")
# 고유값 기준의 범위 (F7: 0~5 로 넓힘; 예전 0.5~2.0)
EIGEN_RANGE = (0.0, 5.0)


class MeasurementError(ValueError):
    def __init__(self, code: str, detail: dict | None = None):
        super().__init__(code)
        self.code = code
        self.detail = detail or {}


def mapping_items(mapping: Mapping) -> list[str]:
    return [it["name"] for v in mapping["variables"] for sf in v["sub_factors"] for it in sf["items"]]


def check_measurement(body: Mapping, mapping: Mapping) -> dict:
    """본문의 구조와 mapping 과의 관계를 검사하고 정규화한 본문 (item_counts 포함) 을 돌려준다.

    실행 id 가 끝났는지·같은 표본·mapping 버전인지는 저장소를 읽어야 하므로 서버가 검사한다.
    """
    scope = dict(body["scope"])
    if scope.get("mode") not in SCOPE_MODES:
        raise MeasurementError("invalid_scope", {"mode": scope.get("mode")})
    names = [v["name"] for v in mapping["variables"]]
    chosen = scope.get("variables")
    if chosen is not None:
        unknown = [v for v in chosen if v not in names]
        if unknown or not chosen:
            raise MeasurementError("unknown_variable", {"variables": unknown})
    ext = _check_extraction(body["extraction"], efa_blocks(mapping, scope))
    thresholds = normalize_thresholds(body.get("thresholds"))
    known = set(mapping_items(mapping))
    excluded = [dict(e) for e in body.get("excluded") or []]
    seen = set()
    for e in excluded:
        if e["item"] not in known:
            raise MeasurementError("excluded_item_unknown", {"item": e["item"]})
        if e["item"] in seen:
            raise MeasurementError("excluded_item_duplicate", {"item": e["item"]})
        if not str(e.get("reason") or "").strip():
            raise MeasurementError("excluded_reason_missing", {"item": e["item"]})
        seen.add(e["item"])
    clean = {
        "sample_snapshot_id": str(body["sample_snapshot_id"]),
        "mapping_version": int(body["mapping_version"]),
        "scope": {"mode": scope["mode"], "variables": None if chosen is None else list(chosen)},
        "extraction": ext,
        "thresholds": thresholds,
        "excluded": [{"item": e["item"], "reason": e["reason"]} for e in excluded],
        "efa_run_ids": [str(r) for r in body.get("efa_run_ids") or []],
        "reliability_run_ids": [str(r) for r in body.get("reliability_run_ids") or []],
    }
    effective_mapping(mapping, clean)  # empty_scale 검사
    clean["item_counts"] = item_counts(mapping, clean)
    return clean


def efa_blocks(mapping: Mapping, scope: Mapping) -> list[dict]:
    """요인분석 블록 [{"id", "variables", "items"}] (planner.standard_analyses 의 묶음 규칙과 같음)."""
    from planner.standard import EFA_TYPES

    vs = [v for v in mapping["variables"] if v.get("type") in EFA_TYPES]
    chosen = scope.get("variables")
    if chosen is not None:
        vs = [v for v in mapping["variables"] if v["name"] in chosen]

    def items(group):
        return [it["name"] for v in group for sf in v["sub_factors"] for it in sf["items"]]

    if scope.get("mode") == "variable":
        return [{"id": v["name"], "variables": [v["name"]], "items": items([v])} for v in vs]
    if chosen is not None:
        return [{"id": "selected", "variables": [v["name"] for v in vs], "items": items(vs)}]
    out = []
    for t in EFA_TYPES:
        group = [v for v in vs if v.get("type") == t]
        if group:
            out.append({"id": t, "variables": [v["name"] for v in group], "items": items(group)})
    return out


def _one_rule(ext: Mapping, n_items: int, block: str | None) -> dict:
    if ext.get("rule") == "eigen":
        x = ext.get("min_eigenvalue")
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not EIGEN_RANGE[0] <= x <= EIGEN_RANGE[1]:
            raise MeasurementError("invalid_extraction", {"block": block, "min_eigenvalue": x, "range": list(EIGEN_RANGE)})
        return {"rule": "eigen", "min_eigenvalue": float(x)}
    if ext.get("rule") == "fixed":
        k = ext.get("n_factors")
        if isinstance(k, bool) or not isinstance(k, int) or not 1 <= k <= max(n_items, 1):
            raise MeasurementError("invalid_extraction", {"block": block, "n_factors": k, "max": n_items})
        return {"rule": "fixed", "n_factors": k}
    raise MeasurementError("invalid_extraction", {"block": block, "rule": ext.get("rule")})


def _check_extraction(extraction: Mapping, blocks: list[dict]) -> dict:
    ext = dict(extraction)
    given = dict(ext.pop("blocks", None) or {})
    by_id = {b["id"]: b for b in blocks}
    unknown = sorted(set(given) - set(by_id))
    if unknown:
        raise MeasurementError("unknown_block", {"blocks": unknown, "known": list(by_id)})
    if ext.get("rule") is None and given:
        ext = {"rule": "eigen", "min_eigenvalue": 1.0}
    total = sum(len(b["items"]) for b in blocks)
    top = {k: v for k, v in ext.items() if v is not None}
    default = _one_rule(top, total, None)
    out_blocks = {}
    for b in blocks:
        rule = given.get(b["id"])
        rule = {k: v for k, v in (rule or default).items() if v is not None}
        out_blocks[b["id"]] = _one_rule(rule, len(b["items"]), b["id"])
    return {**default, "blocks": out_blocks}


def excluded_items(measurement: Mapping | None) -> list[str]:
    return [] if measurement is None else [e["item"] for e in measurement.get("excluded") or []]


def effective_mapping(mapping: Mapping, measurement: Mapping | None) -> dict:
    """제외 문항을 지운 mapping 사본 (measurement 가 None 이면 그대로의 사본)."""
    out = copy.deepcopy(dict(mapping))
    drop = set(excluded_items(measurement))
    if not drop:
        return out
    for v in out["variables"]:
        for sf in v["sub_factors"]:
            sf["items"] = [it for it in sf["items"] if it["name"] not in drop]
            if not sf["items"]:
                raise MeasurementError("empty_scale", {"variable": v["name"], "sub_factor": sf["name"]})
    return out


def item_counts(mapping: Mapping, measurement: Mapping | None) -> list[dict]:
    """변수·하위요인마다 최초 → 최종 문항 수와 제외 문항 (mapping 순서)."""
    drop = {e["item"]: e["reason"] for e in (measurement or {}).get("excluded") or []}
    out = []
    for v in mapping["variables"]:
        subs = []
        for sf in v["sub_factors"]:
            names = [it["name"] for it in sf["items"]]
            subs.append({"sub_factor": sf["name"], "initial": len(names),
                         "final": sum(1 for n in names if n not in drop),
                         "excluded": [n for n in names if n in drop]})
        out.append({"variable": v["name"], "type": v.get("type"), "initial": sum(s["initial"] for s in subs),
                    "final": sum(s["final"] for s in subs), "sub_factors": subs})
    return out


__all__ = ["MEASUREMENT_DOC", "MeasurementError", "check_measurement", "effective_mapping", "efa_blocks",
           "excluded_items",
           "item_counts", "mapping_items"]
