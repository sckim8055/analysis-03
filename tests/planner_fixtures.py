"""T-38 planner 테스트 공용 도구.

- S1 합성 세트의 mapping 문서 (server.schemas.MappingDoc 모양). ``mapping_doc(split_xa=True)`` 는 xa 를
  하위요인 둘(xa_p: xa1·xa2, xa_q: xa3·xa4)로, ``split_xb=True`` 는 xb 를 (xb_p: xb1·xb2, xb_q: xb3·xb4) 로 나눈다.
- ``graph(model, …)``: 모형별 S1 그래프 dict (노드 id: x, m, m2, w, z, y, c1, c2).
- ``run_plan(plan, mapping)``: 계획의 분석을 runner.execute 로 실제 실행 (S1 표본, mapping 의 점수 정의).
  결과는 {분석 id: 결과}. 같은 요청은 캐시한다 (테스트끼리 같은 분석을 다시 계산하지 않음).
- ``check_links(plan, results)``: 연결마다 locator 의 셀이 결과에 실제로 있고, 판정 근거 주소가 모두
  locator 셀에 맞고 결과에 있는지 확인한다.
"""

from __future__ import annotations

import json
from functools import cache

from runner_fixtures import golden_sample

import modelspec
import planner
import runner
from interpret.cells import read, rows
from server.data import mapping_scores

REVERSED = ("xa3", "m4")
BASE_VARS = [
    ("xa", "independent", ["xa1", "xa2", "xa3", "xa4"]),
    ("xb", "control", ["xb1", "xb2", "xb3", "xb4"]),
    ("xc", "control", ["xc1", "xc2", "xc3"]),
    ("med", "mediator", ["m1", "m2", "m3", "m4", "m5"]),
    ("wv", "moderator", ["w1", "w2", "w3", "w4"]),
    ("yv", "dependent", ["y1", "y2", "y3", "y4", "y5"]),
]
SPLITS = {"xa": [("xa_p", ["xa1", "xa2"]), ("xa_q", ["xa3", "xa4"])],
          "xb": [("xb_p", ["xb1", "xb2"]), ("xb_q", ["xb3", "xb4"])]}
SAMPLE_COLUMNS = [{"name": "gender", "role": "demographic"}, {"name": "agegrp", "role": "demographic"},
                  {"name": "region", "role": "demographic"}]
BOOT = 1000  # 테스트 시간 (엔진의 최소값)


def _items(names):
    return [{"name": i, "reverse": i in REVERSED} for i in names]


def mapping_doc(split_xa: bool = False, split_xb: bool = False, types: dict | None = None) -> dict:
    types = types or {}
    variables = []
    for name, vtype, items in BASE_VARS:
        split = (name == "xa" and split_xa) or (name == "xb" and split_xb)
        subs = [{"name": n, "items": _items(its)} for n, its in SPLITS[name]] if split else \
            [{"name": name, "items": _items(items)}]
        variables.append({"name": name, "type": types.get(name, vtype), "sub_factors": subs})
    return {"sample_snapshot_id": "00000000-0000-0000-0000-000000000000", "variables": variables}


def _node(i, role, var):
    return {"id": i, "role": role, "variable": var}


def _p(s, t):
    return {"source": s, "target": t}


def graph(model: int | str, *, w: str = "wv", m2: str = "wv", cov=("xb", "xc"), x: str = "xa") -> dict:
    """S1 그래프. model: 4 (병렬 M 2개: med, m2), 6 (직렬 med → m2), 7, 14, 59, "regression"."""
    covs = [_node(f"c{i}", "COV", v) for i, v in enumerate(cov, start=1)]
    if model == "regression":
        nodes = [_node("x", "X", x), _node("x2", "X", "med"), _node("y", "Y", "yv"), *covs]
        return {"nodes": nodes, "paths": [_p("x", "y"), _p("x2", "y")]}
    if model in (4, 6):
        nodes = [_node("x", "X", x), _node("m", "M", "med"), _node("m2", "M", m2), _node("y", "Y", "yv"), *covs]
        paths = [_p("x", "m"), _p("x", "m2"), _p("x", "y"), _p("m", "y"), _p("m2", "y")]
        if model == 6:
            paths.append(_p("m", "m2"))
        return {"nodes": nodes, "paths": paths}
    nodes = [_node("x", "X", x), _node("m", "M", "med"), _node("w", "W", w), _node("y", "Y", "yv"), *covs]
    paths = [_p("x", "m"), _p("m", "y"), _p("x", "y")]
    mods = {7: [("x", "m")], 14: [("m", "y")], 59: [("x", "m"), ("x", "y"), ("m", "y")]}[model]
    return {"nodes": nodes, "paths": paths,
            "moderations": [{"moderator": "w", "source": s, "target": t} for s, t in mods]}


def hypotheses_for(g: dict, mapping: dict) -> dict:
    """그래프 → 가설 목록 dict (mapping 의 하위요인으로 하위가설)."""
    graph_obj = modelspec.load_graph(g)[0]
    subs = planner.common.MappingInfo(mapping).sub_factors
    used = {n["variable"] for n in g["nodes"]}
    hl = modelspec.hypotheses(graph_obj, modelspec.match(graph_obj),
                              sub_factors={k: v for k, v in subs.items() if k in used})
    assert hl.status == "ok", hl.errors
    return hl.to_dict()


@cache
def _execute(scores_json: str, analysis_json: str) -> dict:
    analysis = json.loads(analysis_json)
    return runner.execute(golden_sample("s1"), json.loads(scores_json), analysis)


def run_plan(plan, mapping: dict, ids=None) -> dict[str, dict]:
    p = plan if isinstance(plan, planner.Plan) else planner.Plan.from_dict(plan)
    scores = json.dumps(mapping_scores(mapping), sort_keys=True)
    out = {}
    for a in p.analyses:
        if ids is not None and a["id"] not in ids:
            continue
        analysis = {"id": a["id"], "request": a["request"], "group": a.get("group")}
        out[a["id"]] = _execute(scores, json.dumps(analysis, sort_keys=True))
    return out


def _table_rows(result: dict, table: str) -> list[tuple[str, ...]]:
    return rows(result, table)


def locator_cells_present(locator: dict, result: dict) -> int:
    """locator 의 셀마다 결과에 맞는 셀이 하나 이상 있는지 (값이 유한한 수). 확인한 셀 수."""
    n = 0
    for c in locator["cells"]:
        matched = [r for r in _table_rows(result, c["table"]) if planner.row_matches(c["row"], r)]
        assert matched, (c, result["analysis"], [t["id"] for t in result["tables"]])
        for r in matched:
            cell = read(result, c["table"], list(r), c["col"])
            assert cell.ok, (c, r, cell)
            n += 1
    return n


def check_links(plan, results: dict, allow_undetermined=()) -> dict[str, object]:
    """연결마다 실제 결과로 판정. 반환 {가설 id: Verdict}."""
    p = plan if isinstance(plan, planner.Plan) else planner.Plan.from_dict(plan)
    out = {}
    for link in p.links:
        if link["analysis"] is None:
            continue
        res = results[link["analysis"]]
        assert res["status"] == "ok", (link["analysis"], res["messages"])
        locator_cells_present(link["locator"], res)
        item = {"id": link["hypothesis"], "kind": link["kind"], "expected": None}
        v = planner.judge_link(item, link, res)
        if link["hypothesis"] not in allow_undetermined:
            assert v.status != "undetermined", (link["hypothesis"], v)
        for a in v.evidence:
            assert planner.address_matches(link["locator"], a), (link["hypothesis"], a, link["locator"])
            table, _, rest = a.partition("/")
            row_text, _, col = rest.rpartition("/")
            assert read(res, table, row_text.split("."), col).ok, a
        out[link["hypothesis"]] = v
    return out
