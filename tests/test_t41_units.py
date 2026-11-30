"""T-41 단위 테스트 (DB 없음): 다중 X·Y 나누기와 가설 번호, 표시 순서·번호, 열 변수 조절변수 종류, 매핑 자동 제안,
측정 모형 블록별 추출 규칙, 비교 집단 표 배치, SPSS 배치 표시 문자열, Harman 판정 기준, 요인분석 표 명세,
매핑표 엑셀, 단계 상태의 변경 기록 분류.
"""

from __future__ import annotations

import io

import openpyxl
import pytest
from interpret_fixtures import efa_result, harman_result

import exporting
import modelspec
import planner
from interpret.sentences import InterpretSettings
from interpret.sentences_extra import harman_paragraph
from modelspec import Graph
from planner.efa import efa_suggestion
from reporting.catalog import table_specs
from reporting.groups import Block, arrange, combined_table, decide
from reporting.table import Cell, Column, Row, Table, address, render
from server import steps

TWO_X = {"nodes": [{"id": "xa", "role": "X", "variable": "xa"}, {"id": "xb", "role": "X", "variable": "xb"},
                   {"id": "m", "role": "M", "variable": "med"}, {"id": "y", "role": "Y", "variable": "yv"}],
         "paths": [{"source": "xa", "target": "m"}, {"source": "xb", "target": "m"}, {"source": "m", "target": "y"},
                   {"source": "xa", "target": "y"}, {"source": "xb", "target": "y"}]}
TWO_Y = {"nodes": [{"id": "x", "role": "X", "variable": "xa"}, {"id": "m", "role": "M", "variable": "med"},
                   {"id": "y1", "role": "Y", "variable": "yv"}, {"id": "y2", "role": "Y", "variable": "wv"}],
         "paths": [{"source": "x", "target": "m"}, {"source": "m", "target": "y1"}, {"source": "m", "target": "y2"},
                   {"source": "x", "target": "y1"}, {"source": "x", "target": "y2"}]}


def _g(d) -> Graph:
    return Graph.from_dict(d)


# ---- 1. 다중 X·Y ---------------------------------------------------------------

def test_expand_two_x_and_hypothesis_order():
    g = _g(TWO_X)
    exps = modelspec.expand(g)
    assert [(e.x, e.y, e.match.status, e.match.model) for e in exps] == [("xa", "y", "matched", 4),
                                                                        ("xb", "y", "matched", 4)]
    assert exps[0].match.arguments["cov"] == ["xb"] and exps[1].match.arguments["cov"] == ["xa"]
    h = modelspec.hypotheses(g)
    assert h.status == "ok" and h.model == 4
    assert [(i.id, i.key, i.expansion) for i in h.items] == [
        ("H1", "direct:xa>y", {"x": "xa", "y": "y"}), ("H2", "direct:xb>y", {"x": "xb", "y": "y"}),
        ("H3", "direct:xa>m", {"x": "xa", "y": "y"}), ("H4", "direct:xb>m", {"x": "xb", "y": "y"}),
        ("H5", "direct:m>y", {"x": "xa", "y": "y"}),
        ("H6", "mediation:xa>m>y", {"x": "xa", "y": "y"}), ("H7", "mediation:xb>m>y", {"x": "xb", "y": "y"})]
    assert h.find("H7").analysis["arguments"]["x"] == "xb" and h.find("H7").analysis["arguments"]["cov"] == ["xa"]
    assert [e["x"] for e in h.expansions] == ["xa", "xb"] and h.decisions[-1]["others_as_cov"] is True
    dropped = modelspec.hypotheses(g, others_as_cov=False)
    assert dropped.find("H7").analysis["arguments"]["cov"] == []
    # 그래프 옵션으로도 (모형 옵션)
    opt = _g({**TWO_X, "options": {"cov_scope": "all", "others_as_cov": False}})
    assert modelspec.validate(opt) == [] and modelspec.hypotheses(opt).find("H6").analysis["arguments"]["cov"] == []
    bad = _g({**TWO_X, "options": {"cov_scope": "all", "others_as_cov": "yes"}})
    assert [e["code"] for e in modelspec.validate(bad)] == ["invalid_option"]


def test_expand_two_y_and_merge_stable():
    g = _g(TWO_Y)
    assert [e["code"] for e in modelspec.validate(g)] == ["multiple_y"] and modelspec.validate(g, multi=True) == []
    h = modelspec.hypotheses(g)
    assert [i.key for i in h.items] == ["direct:x>y1", "direct:x>y2", "direct:x>m", "direct:m>y1", "direct:m>y2",
                                        "mediation:x>m>y1", "mediation:x>m>y2"]
    assert h.find("H7").analysis["arguments"]["y"] == "wv"
    # Y 하나 → Y 둘: 이전 항목의 id·문장·기대 방향 유지, 새 항목은 자기 종류 묶음 끝에 (기본 순서)
    one = _g({"nodes": TWO_Y["nodes"][:3], "paths": TWO_Y["paths"][:1] + TWO_Y["paths"][1:2] + TWO_Y["paths"][3:4]})
    old = modelspec.edit(modelspec.hypotheses(one), "H1", expected="+")
    old = modelspec.edit(old, "H4", text="사용자 문장.")
    merged = modelspec.merge(old, h)
    by_key = {i.key: i for i in merged.items}
    assert by_key["direct:x>y1"].id == "H1" and by_key["direct:x>y1"].expected == "+"
    assert by_key["mediation:x>m>y1"].text == "사용자 문장."
    assert [i.id for i in merged.items] == ["H1", "H2", "H3", "H4", "H5", "H6", "H7"]
    order = modelspec.default_order(merged)
    assert order == ["H1", "H2", "H3", "H5", "H6", "H4", "H7"]  # 새 직접효과(H5, H6)는 직접효과 묶음 끝
    assert modelspec.merge_order(old, None, merged) is None
    # 사용자가 순서를 바꿨으면 새 항목은 맨 끝
    assert modelspec.merge_order(old, ["H2", "H1", "H3", "H4"], merged) == ["H2", "H1", "H3", "H4", "H5", "H6", "H7"]
    # Y 를 다시 지우면 남은 항목의 id 그대로
    back = modelspec.merge(merged, modelspec.hypotheses(one))
    assert [(i.id, i.expected) for i in back.items][:1] == [("H1", "+")]


def test_expansion_not_matched_is_error():
    g = _g({"nodes": TWO_X["nodes"], "paths": TWO_X["paths"][:3]})  # xa→m, xb→m, m→y (직접효과 없음: 대응 없음)
    h = modelspec.hypotheses(g)
    assert h.status == "error" and h.errors[0]["code"] == "not_matched"
    assert {e["status"] for e in h.errors[0]["detail"]["expansions"]} == {"no_match"}


def test_regression_multi_x_not_split():
    g = _g({"nodes": [{"id": "a", "role": "X", "variable": "xa"}, {"id": "b", "role": "X", "variable": "xb"},
                      {"id": "y1", "role": "Y", "variable": "yv"}, {"id": "y2", "role": "Y", "variable": "med"}],
            "paths": [{"source": s, "target": t} for s in ("a", "b") for t in ("y1", "y2")]})
    exps = modelspec.expand(g)
    assert [(e.x, e.y, e.match.status) for e in exps] == [(None, "y1", "regression"), (None, "y2", "regression")]
    h = modelspec.hypotheses(g)
    assert [i.key for i in h.items] == ["direct:a>y1", "direct:a>y2", "direct:b>y1", "direct:b>y2"]


# ---- 4. 순서와 번호 ---------------------------------------------------------------

def test_display_numbers_locked_and_children():
    g = _g(TWO_X)
    h = modelspec.hypotheses(g, sub_factors={"yv": ["y_a", "y_b"]}, labels={"y_a": "만족", "y_b": None})
    c = h.find("H1").children
    assert [x.labels for x in c] == [("xa", "만족"), ("xa", "y_b")]  # 레이블, 없으면 이름
    assert c[0].text == "xa는 만족에 영향을 미칠 것이다."
    order = ["H2", "H1", "H3", "H4", "H5", "H6", "H7"]
    nums = modelspec.display_numbers(h, order, {"H3": {"number": "H1", "locked": True}})
    assert nums["H2"] == "H2" and nums["H1"] == "H3" and nums["H3"] == "H1" and nums["H4"] == "H4"
    assert nums["H1-1"] == "H3-1" and nums["H1-2"] == "H3-2"
    with pytest.raises(modelspec.OrderError) as e:
        modelspec.display_numbers(h, None, {"H3": {"number": "H2", "locked": True}, "H4": {"number": "H2",
                                                                                           "locked": True}})
    assert e.value.code == "duplicate_number"
    with pytest.raises(modelspec.OrderError):
        modelspec.check_order(h, ["H1", "H1"])
    assert modelspec.display_numbers(h)["H7"] == "H7"


# ---- 2. 열 변수 ------------------------------------------------------------------

MAPPING = {"variables": [{"name": n, "type": t, "sub_factors": [{"name": n, "items": [{"name": f"{n}{i}"}
                                                                                     for i in (1, 2, 3)]}]}
                         for n, t in (("xa", "independent"), ("med", "mediator"), ("yv", "dependent"))],
           "columns": [{"kind": "column", "name": "gender", "type": "W",
                        "derived": {"codes": [1, 2], "n_codes": 2, "moderator_kind": "dichotomous",
                                    "reference_code": None}},
                       {"kind": "column", "name": "agegrp", "type": "W",
                        "derived": {"codes": [1, 2, 3], "n_codes": 3, "moderator_kind": "multicategorical",
                                    "reference_code": 1}}]}


def _plan(graph: dict, mapping=MAPPING):
    g = _g(graph)
    h = modelspec.hypotheses(g)
    return planner.build_plan(graph, h, mapping, {"project_seed": 7})


def _mod_graph(w: str, model: int = 1) -> dict:
    nodes = [{"id": "x", "role": "X", "variable": "xa"}, {"id": "w", "role": "W", "variable": w},
             {"id": "y", "role": "Y", "variable": "yv"}]
    paths = [{"source": "x", "target": "y"}]
    mods = [{"moderator": "w", "source": "x", "target": "y"}]
    if model == 7:
        nodes.insert(1, {"id": "m", "role": "M", "variable": "med"})
        paths = [{"source": "x", "target": "m"}, {"source": "m", "target": "y"}, {"source": "x", "target": "y"}]
        mods = [{"moderator": "w", "source": "x", "target": "m"}]
    return {"nodes": nodes, "paths": paths, "moderations": mods}


def test_column_moderator_kinds_in_plan():
    assert [planner.common.moderator_kind_from_codes(n) for n in (1, 2, 3, 9, 10)] == [
        "continuous", "dichotomous", "multicategorical", "multicategorical", "continuous"]
    p1 = _plan(_mod_graph("gender"))
    req = p1.analyses[0]["request"]
    assert req["w"] == "gender" and req["jn"] is False and req["moments"] is False and req["mcw"] == 0
    assert "moderator_kind_assumed" not in {i["code"] for i in p1.issues}
    p2 = _plan(_mod_graph("agegrp"))
    assert p2.analyses[0]["request"]["mcw"] == 1
    ref = next(i for i in p2.issues if i["code"] == "multicategorical_reference")
    assert ref["detail"] == {"variable": "agegrp", "reference_code": 1, "codes": [1, 2, 3], "mcw": 1}
    link = next(x for x in p2.links if x["kind"] == "moderation")
    assert link["locator"]["cells"]  # 곱항 묶음 (R² 변화)
    p7 = _plan(_mod_graph("agegrp", 7))
    mm = next(x for x in p7.links if x["kind"] == "moderated_mediation")
    assert any("g=*" in c["row"] for c in mm["locator"]["cells"])
    # 열 변수를 type 과 다른 역할로: 경고
    wrong = {**MAPPING, "columns": [{**MAPPING["columns"][0], "type": "COV"}]}
    p3 = _plan(_mod_graph("gender"), wrong)
    assert "column_role_mismatch" in {i["code"] for i in p3.issues}
    # 열 정보가 없으면 예전처럼 가정
    p4 = _plan(_mod_graph("gender"), {**MAPPING, "columns": []})
    assert "moderator_kind_assumed" in {i["code"] for i in p4.issues}


def test_plan_two_x_expansions():
    p = _plan(TWO_X)
    hyp = [a for a in p.analyses if a["section"] == "hypotheses"]
    assert [(a["request"]["x"], a["request"]["cov"]) for a in hyp] == [("xa", ["xb"]), ("xb", ["xa"])]
    links = {x["hypothesis"]: x["analysis"] for x in p.links}
    assert links == {"H1": "A001", "H2": "A002", "H3": "A001", "H4": "A002", "H5": "A001", "H6": "A001",
                     "H7": "A002"}
    assert p.match["status"] == "expanded" and len(p.match["expansions"]) == 2


# ---- 15. 매핑 제안 ----------------------------------------------------------------

def test_suggest_mapping():
    out = planner.suggest_mapping(["xa1", "xa2", "xa3", "m1", "m2", "m5", "m6", "b1_1", "b1_2", "b2_1", "gender",
                                   "xa1"])
    v = {x["name"]: x for x in out["variables"]}
    assert [sf["items"] for sf in v["xa"]["sub_factors"]] == [["xa1", "xa2", "xa3"]]
    assert [sf["name"] for sf in v["m"]["sub_factors"]] == ["m_1", "m_2"]
    assert [sf["items"] for sf in v["b"]["sub_factors"]] == [["b1_1", "b1_2"], ["b2_1"]]
    assert out["unmatched"] == ["gender"] and out["duplicates"] == ["xa1"] and out["applied"] is False
    with pytest.raises(ValueError):
        planner.suggest_mapping([""])


# ---- 12. 측정 모형 블록 -------------------------------------------------------------

def test_measurement_blocks():
    m = {"variables": [{"name": n, "type": t, "sub_factors": [{"name": n, "items": [{"name": f"{n}{i}"}
                                                                                    for i in range(1, k + 1)]}]}
                       for n, t, k in (("xa", "independent", 4), ("xb", "independent", 3), ("yv", "dependent", 5))]}
    base = {"sample_snapshot_id": "s", "mapping_version": 1, "scope": {"mode": "pooled", "variables": None},
            "thresholds": {}, "excluded": []}
    out = planner.check_measurement({**base, "extraction": {"rule": "eigen", "min_eigenvalue": 1.0, "blocks": {
        "dependent": {"rule": "fixed", "n_factors": 1}}}}, m)
    assert out["extraction"]["blocks"] == {"independent": {"rule": "eigen", "min_eigenvalue": 1.0},
                                           "dependent": {"rule": "fixed", "n_factors": 1}}
    with pytest.raises(planner.measurement.MeasurementError) as e:
        planner.check_measurement({**base, "extraction": {"rule": "eigen", "min_eigenvalue": 1.0, "blocks": {
            "dependent": {"rule": "fixed", "n_factors": 6}}}}, m)
    assert e.value.code == "invalid_extraction" and e.value.detail["block"] == "dependent"
    with pytest.raises(planner.measurement.MeasurementError) as e:
        planner.check_measurement({**base, "extraction": {"rule": "eigen", "min_eigenvalue": 1.0,
                                                          "blocks": {"nope": {"rule": "eigen",
                                                                              "min_eigenvalue": 1.0}}}}, m)
    assert e.value.code == "unknown_block"
    var = planner.check_measurement({**base, "scope": {"mode": "variable", "variables": None},
                                     "extraction": {"rule": "fixed", "n_factors": 3}}, m)
    assert var["extraction"]["blocks"] == {"xa": {"rule": "fixed", "n_factors": 3},
                                           "xb": {"rule": "fixed", "n_factors": 3},
                                           "yv": {"rule": "fixed", "n_factors": 3}}
    with pytest.raises(planner.measurement.MeasurementError):  # 단일 n_factors 가 블록 문항 수(xb 3)를 넘음
        planner.check_measurement({**base, "scope": {"mode": "variable", "variables": None},
                                   "extraction": {"rule": "fixed", "n_factors": 4}}, m)


# ---- 9. 비교 집단 표 배치 ------------------------------------------------------------

def _t(title, labels, values, run="r"):
    rows = [Row((Cell(lab), Cell(v, f"t/{lab}/b"), Cell(v + "s", f"t/{lab}/se"))) for lab, v in zip(labels, values)]
    return Table(title, [Column("변수"), Column("B"), Column("SE")], rows, ["주석"])


def test_group_side_by_side_and_stacked():
    a, b, c = _t("계수", ["x", "y"], ["1", "2"]), _t("계수", ["x", "y"], ["3", "4"]), _t("계수", ["x", "y"], ["5", "6"])
    blocks = [Block("전체", a, "r0"), Block("집단 1", b, "r1"), Block("집단 2", c, "r2")]
    out = arrange(blocks)
    assert out["layout"] == "side_by_side" and out["label_headers"] == ["변수"]
    assert [x["label"] for x in out["blocks"]] == ["전체", "집단 1", "집단 2"]
    assert [c_["text"] for c_ in out["rows"][0]] == ["x", "1", "1s", "3", "3s", "5", "5s"]
    assert out["rows"][0][3] == {"text": "3", "source": "t/x/b", "run_id": "r1", "block": 1}
    tab = combined_table(blocks)
    assert [col.header for col in tab.columns] == ["변수", "전체 B", "전체 SE", "집단 1 B", "집단 1 SE", "집단 2 B",
                                                   "집단 2 SE"] and tab.notes == ["주석"]
    assert decide(blocks, max_columns=6) == ("stacked", "too_wide")
    diff = [Block("전체", a), Block("집단", _t("계수", ["x", "z"], ["1", "2"]))]
    assert decide(diff) == ("stacked", "row_keys_differ") and combined_table(diff) is None
    st = arrange(blocks, "stacked")
    assert st["layout"] == "stacked" and st["reason"] == "requested" and len(st["tables"]) == 3
    assert st["tables"][2]["rows"][1][1]["run_id"] == "r2"


# ---- 8. SPSS 배치 표시 문자열 ---------------------------------------------------------

def test_spss_display_text():
    assert exporting.spss_layout.display_text(0.95349, 3) == ".953"
    assert exporting.spss_layout.display_text(-0.0625, 3) == "-.063"
    assert exporting.spss_layout.display_text(20.5614, 3) == "20.561"
    assert exporting.spss_layout.display_text(320.0, 0) == "320"
    assert exporting.spss_layout.display_text(None, 3) == ""


# ---- 13·14. 요인분석 표, Harman 기준 -------------------------------------------------

def test_efa_specs_cover_suggestion_evidence():
    res = efa_result("s1", 2)
    specs = table_specs("factor", res)
    assert [s.title for s in specs][:2] == ["KMO 와 Bartlett 의 검정", "공통성"]
    shown = {c.source for s in specs for row in render(res, s).rows for c in row.cells if c.source}
    var = next(s for s in specs if s.table_id == "total_variance")
    assert {c.col for c in var.columns} >= {"initial_total", "extraction_total", "rotation_total"}
    mapping = {"variables": [{"name": v, "type": "independent", "sub_factors": [
        {"name": v, "items": [{"name": n} for n in items]}]}
        for v, items in (("xa", ("xa1", "xa2", "xa3r", "xa4")), ("xb", ("xb1", "xb2", "xb3", "xb4")),
                         ("xc", ("xc1", "xc2", "xc3")))]}
    out = efa_suggestion(res, mapping, {"communality": 0.7, "loading": 0.8, "cross_loading": 0.3})
    assert out["status"] == "ok", out

    def addrs(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in ("address", "communality_cell") and isinstance(v, str):
                    yield v
                elif k == "loading_cells" and isinstance(v, dict):
                    yield from v.values()
                else:
                    yield from addrs(v)
        elif isinstance(obj, list):
            for v in obj:
                yield from addrs(v)

    cited = set(addrs(out))
    assert cited and cited <= shown, sorted(cited - shown)
    assert any(a.startswith("communalities/") for a in cited)


def test_harman_threshold_setting():
    res = harman_result("s1")
    pct = next(c["value"] for t in res["tables"] if t["id"] == "harman" for c in t["cells"]
               if c["col"] == "percent_of_variance")
    low, high = pct - 1, pct + 1
    t_low = render(res, table_specs("harman", res, harman_threshold=low)[0])
    t_high = render(res, table_specs("harman", res, harman_threshold=high)[0])
    assert "기준(%)" not in [c.header for c in t_low.columns]
    assert "배제할 수 없음" in t_low.notes[0] and "우려가 낮음" in t_high.notes[0]
    p = harman_paragraph(res, settings=InterpretSettings(harman_threshold=high))
    assert "보다 작아" in p.text
    p2 = harman_paragraph(res, settings=InterpretSettings(harman_threshold=low))
    assert "이상이어서" in p2.text


# ---- 15. 매핑표 엑셀 ----------------------------------------------------------------

def test_mapping_export_rows():
    m = {"variables": [{"name": "xa", "type": "independent", "label": "직무요구", "sub_factors": [
        {"name": "xa", "label": None, "items": [{"name": "xa1", "reverse": False}, {"name": "xa3", "reverse": True}]}]}],
         "columns": [{"kind": "column", "name": "gender", "label": "성별", "type": "W"}]}
    rows = exporting.mapping_rows(m, {"excluded": [{"item": "xa3", "reason": "r"}]})
    assert rows == [("independent", "xa", "xa", "xa1", "직무요구", "", ""),
                    ("independent", "xa", "xa", "xa3", "직무요구", "예", "예"),
                    ("column:W", "gender", "", "gender", "성별", "", "")]
    buf = io.BytesIO()
    assert exporting.mapping_to_xlsx(m, buf) == 3
    ws = openpyxl.load_workbook(io.BytesIO(buf.getvalue()))["매핑표"]
    assert [c.value for c in ws[1]] == list(exporting.mapping_export.HEADER)


# ---- 11. 변경 기록 분류 ---------------------------------------------------------------

def test_step_classification():
    entries = [{"seq": 1, "op": "set_value", "params": {}}, {"seq": 2, "op": "set_value_labels", "params": {}},
               {"seq": 3, "op": "recode_to_new_column", "params": {}},
               {"seq": 4, "op": "set_role", "params": {"column": "g", "role": "demographic"}},
               {"seq": 5, "op": "set_role", "params": {"column": "a", "role": "item"}},
               {"seq": 6, "op": "undo", "params": {"target": 2}}, {"seq": 7, "op": "undo", "params": {"target": 1}}]
    by = {e["seq"]: e for e in entries}
    assert [steps.step_of(e, by) for e in entries] == ["cleansing", "demographic", "demographic", "demographic",
                                                      "cleansing", "demographic", "cleansing"]
    assert steps.cleansing_signature(entries[:1]) == steps.cleansing_signature(entries[:4])
    assert steps.cleansing_signature(entries[:1]) != steps.cleansing_signature(entries[:5])


def test_address_helper_consistency():
    assert address("communalities", ["xa1"], "extraction") == "communalities/xa1/extraction"
