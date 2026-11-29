"""가설 항목의 판정 설정 검사 (T-16b 서버가 쓰는 덧붙인 도우미, 통계 계산 없음).

가설 항목 ↔ 분석 결과의 연결(어느 실행·어느 셀로 판정하는지)은 planner 가 맡는다
(``planner.build_plan`` 의 links, ``planner.evaluate``) — 연결 방식은 그것 하나뿐이다. 예전에 여기 있던
요청 비교(matches)·기호 참조 읽기(claim)·evaluate·verdict_inputs 는 planner 로 옮겼다.

``criteria_for(item, criteria, parent)``: 항목의 판정 설정 {"method", "multi_index_rule"} (자식 → 부모 →
기본값 순). method 는 매개(mediation) 항목에만 있고 (기본 bootstrap), 그 밖의 항목은 None.
"""

from __future__ import annotations

from collections.abc import Mapping

from interpret.verdict import MEDIATION_METHODS, MULTI_INDEX_RULES

DEFAULT_METHOD = "bootstrap"
DEFAULT_RULE = "any"


def criteria_for(item: Mapping, criteria: Mapping | None, parent: Mapping | None = None) -> dict:
    """항목의 판정 설정 {"method", "multi_index_rule"} (자식 → 부모 → 기본값 순)."""
    criteria = criteria or {}
    own = dict(criteria.get(item["id"]) or {})
    up = dict(criteria.get(parent["id"]) or {}) if parent is not None else {}
    method = own.get("method") or up.get("method")
    rule = own.get("multi_index_rule") or up.get("multi_index_rule") or DEFAULT_RULE
    if item["kind"] == "mediation":
        method = method or DEFAULT_METHOD
        if method not in MEDIATION_METHODS:
            raise ValueError(f"가설 {item['id']}: method 는 {MEDIATION_METHODS} 중 하나 ({method!r})")
    elif method is not None:
        raise ValueError(f"가설 {item['id']}: method 는 매개 가설에만 씀")
    if rule not in MULTI_INDEX_RULES:
        raise ValueError(f"가설 {item['id']}: multi_index_rule 은 {MULTI_INDEX_RULES} 중 하나 ({rule!r})")
    return {"method": method, "multi_index_rule": rule}
