"""``standard_analyses``: 가설과 상관없이 늘 하는 기본 분석 (계획서 4.5·4.8·7.1 의 논문 표 순서).

1. 빈도분석: 표본의 인구통계 열 전부 (조사대상자의 일반적 특성)
2. 신뢰도: 척도마다 (변수, 하위요인이 둘 이상이면 하위요인마다; 문항이 2개 미만이면 too_few_items)
3. 탐색적 요인분석: 기본은 변수 종류(독립·매개·조절·종속·통제)별 문항 전체 (efa_scope="variable" 이면
   변수별). 요인 수는 고유값 기준 efa_mineigen (기본) 또는 설계한 하위요인 수 (efa_extraction="designed").
   종류가 "other" 인 변수는 넣지 않는다. 문항이 3개 미만이면 too_few_items.
4. Harman 단일요인 검정: 쓴 문항 전부 (회전 없음, 1요인)
5. 기술통계 + 정규성 (examine): 모든 척도 점수
6. 상관: 모든 척도 점수 (2개 이상일 때)

반환: ``{"analyses": [{"purpose", "label", "request"}, …], "issues": [...]}`` — build_plan(standard=…) 에 넘긴다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from planner.common import MappingInfo, issue
from planner.settings import normalize_settings

EFA_TYPES = ("independent", "mediator", "moderator", "dependent", "control")
MIN_EFA_ITEMS = 3


def _columns(sample_columns) -> list[tuple[str, str]]:
    """[(이름, 역할)] — [{"name", "role"}] 또는 {이름: 역할}."""
    if isinstance(sample_columns, Mapping):
        return [(str(k), str(v)) for k, v in sample_columns.items()]
    out = []
    for c in sample_columns or []:
        out.append((c["name"], c["role"]) if isinstance(c, Mapping) else (str(c[0]), str(c[1])))
    return out


def standard_analyses(mapping: Mapping, sample_columns: Iterable, settings: Mapping | None = None) -> dict:
    s = normalize_settings(settings)
    info = MappingInfo(mapping)
    cols = _columns(sample_columns)
    analyses: list[dict] = []
    issues: list[dict] = []

    def add(purpose: str, label: str, request: dict) -> None:
        analyses.append({"purpose": purpose, "label": label, "request": request})

    demographics = [n for n, r in cols if r == "demographic"]
    if demographics:
        add("frequencies", "조사대상자의 일반적 특성", {"type": "frequencies", "variables": demographics})
    else:
        issues.append(issue("no_demographics", "info"))
    g = s["comparison_group"]
    if g is not None and g not in demographics:
        issues.append(issue("comparison_group_unknown", "error", variable=g))

    for v in info.variables:
        scales = [(v["name"], v["items"], v["reverse"])]
        if len(v["sub_factors"]) > 1:
            scales += [(sf["name"], sf["items"], sf["reverse"]) for sf in v["sub_factors"]]
        for name, items, reverse in scales:
            if len(items) < 2:
                issues.append(issue("too_few_items", "warning", analysis="reliability", scale=name,
                                    n_items=len(items)))
                continue
            add("reliability", name, {"type": "reliability", "items": list(items), "reverse": list(reverse),
                                      "scale_name": name})

    if s["efa_scope"] == "pooled":
        pools = []
        for t in EFA_TYPES:
            vs = [v for v in info.variables if v["type"] == t]
            if vs:
                pools.append((t, vs))
    else:
        pools = [(v["name"], [v]) for v in info.variables if v["type"] in EFA_TYPES]
    for name, vs in pools:
        items = [i for v in vs for i in v["items"]]
        reverse = [i for v in vs for i in v["reverse"]]
        if len(items) < MIN_EFA_ITEMS:
            issues.append(issue("too_few_items", "warning", analysis="factor", scope=name, n_items=len(items)))
            continue
        req = {"type": "factor", "items": items, "reverse": reverse}
        if s["efa_extraction"] == "designed":
            req["factors"] = min(len(items), sum(len(v["sub_factors"]) for v in vs))
        else:
            req["mineigen"] = s["efa_mineigen"]
        add("factor", name, req)

    used = [i for v in info.variables for i in v["items"]]
    if len(used) >= MIN_EFA_ITEMS:
        add("harman", "Harman", {"type": "harman", "items": used,
                                 "reverse": [i for v in info.variables for i in v["reverse"]]})
    else:
        issues.append(issue("too_few_items", "warning", analysis="harman", n_items=len(used)))

    scores = info.score_names
    if scores:
        add("descriptives", "척도 점수", {"type": "descriptives", "variables": list(scores)})
        add("examine", "척도 점수", {"type": "examine", "variables": list(scores)})
    if len(scores) >= 2:
        add("correlations", "척도 점수", {"type": "correlations", "variables": list(scores)})
    else:
        issues.append(issue("too_few_scores", "info", n_scores=len(scores)))
    return {"analyses": analyses, "issues": issues}
