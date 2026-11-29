"""T-38 planner: 가설 → 분석 계획 → 판정 근거 (S1 합성 세트의 실제 결과로 검사).

모형 4 (병렬 매개 2개), 6, 7, 14, 59, 순수 회귀, 하위요인이 있는 다중 X (동시·단독 투입), 비교 집단.
연결마다 locator 의 셀이 실제 결과에 있고, 판정 근거 주소가 locator 에 맞으며, 판정이 보류가 아님을
확인한다 (tests/planner_fixtures.check_links). 부트스트랩은 엔진 최소값 1000 (시간).
"""

from __future__ import annotations

import copy
import json

import pytest
from planner_fixtures import BOOT, SAMPLE_COLUMNS, check_links, graph, hypotheses_for, mapping_doc, run_plan

import planner
from planner import Plan, PlanSettingsError, build_plan, standard_analyses
from planner.common import ISSUE_CODES
from statcore.process import derive_seed

SEED = 20261129
BASE = {"project_seed": SEED, "boot": BOOT}


def _plan(model, mapping=None, settings=None, hypotheses=None, **gkw):
    mapping = mapping or mapping_doc()
    g = graph(model, **gkw)
    hl = hypotheses if hypotheses is not None else hypotheses_for(g, mapping)
    return g, hl, build_plan(g, hl, mapping, {**BASE, **(settings or {})})


def _codes(plan: Plan) -> list[str]:
    return [i["code"] for i in plan.issues]


def _link(plan: Plan, hid: str) -> dict:
    link = plan.link(hid)
    assert link is not None, hid
    return link


def _req(plan: Plan, hid: str) -> dict:
    return plan.analysis(_link(plan, hid)["analysis"])["request"]


# ---------------------------------------------------------------------------
# 모형별 배정 + 실제 결과
# ---------------------------------------------------------------------------


def test_model4_two_parallel_mediators():
    g, hl, plan = _plan(4)
    kinds = [i["kind"] for i in hl["items"]]
    assert kinds == ["direct"] * 5 + ["mediation"] * 2
    # 모든 가설이 그린 모형 4 하나 (같은 요청은 한 번만)
    assert [a["id"] for a in plan.analyses] == ["A001"]
    req = plan.analyses[0]["request"]
    assert (req["model"], req["m"], req["cov"], req["total"], req["normal"], req["boot"]) == \
        (4, ["med", "wv"], ["xb", "xc"], True, True, BOOT)
    assert plan.analyses[0]["used_by"] == [i["id"] for i in hl["items"]]
    assert [_link(plan, h)["locator"]["args"]["row"] for h in ("H6", "H7")] == [["ind1"], ["ind2"]]
    assert not any(x["separately_estimated"] for x in plan.links)
    verdicts = check_links(plan, run_plan(plan, mapping_doc()))
    assert set(verdicts) == {f"H{i}" for i in range(1, 8)}
    assert _codes(plan) == []


def test_model6_serial_and_sobel_unavailable():
    mapping = mapping_doc()
    g = graph(6)
    hl = hypotheses_for(g, mapping)
    assert [i["kind"] for i in hl["items"]].count("mediation") == 3
    plan = build_plan(g, hl, mapping, BASE)
    assert len(plan.analyses) == 1 and plan.analyses[0]["request"]["model"] == 6
    assert "normal" not in [k for k, v in plan.analyses[0]["request"].items() if v is True]
    rows = [_link(plan, i["id"])["locator"]["args"]["row"] for i in hl["items"] if i["kind"] == "mediation"]
    assert rows == [["ind1"], ["ind2"], ["ind3"]]
    check_links(plan, run_plan(plan, mapping))
    # Sobel 기준은 직렬 모형에서 쓸 수 없음 → 문제로 알리고 판정은 기준 없음으로 보류
    sobel = build_plan(g, hl, mapping, {**BASE, "mediation_criterion": "sobel"})
    assert "sobel_unavailable" in _codes(sobel)
    med = next(i for i in hl["items"] if i["kind"] == "mediation")
    v = planner.judge_link(med, _link(sobel, med["id"]), run_plan(sobel, mapping)["A001"])
    assert (v.status, v.reason) == ("undetermined", "criterion_unavailable")
    # Baron–Kenny 기준: 직렬 경로(매개변수 둘)는 불가 → 문제 코드, 연결은 분석 없음
    bk = build_plan(g, hl, mapping, {**BASE, "mediation_criterion": "baron_kenny"})
    serial = [i["id"] for i in hl["items"] if i["kind"] == "mediation" and len(i["nodes"]) == 4]
    assert _link(bk, serial[0])["analysis"] is None and "baron_kenny_single_mediator_only" in _codes(bk)
    simple = [i["id"] for i in hl["items"] if i["kind"] == "mediation" and len(i["nodes"]) == 3]
    assert {_req(bk, h)["type"] for h in simple} == {"baron_kenny"}
    check_links(bk, run_plan(bk, mapping))


def test_model7_assignment_table():
    g, hl, plan = _plan(7)
    by_kind = {i["kind"]: i["id"] for i in hl["items"]}
    assert [i["kind"] for i in hl["items"]] == ["direct", "direct", "direct", "mediation", "moderation",
                                               "moderated_mediation"]
    a7 = _req(plan, "H1")
    assert (a7["model"], a7["w"], a7["center"], a7["moments"]) == (7, "wv", 2, True)
    # 직접효과·조절된 매개 → 그린 모형 7, 매개 → 모형 4 (따로 추정), 조절 → 모형 1 (따로 추정)
    assert {_link(plan, h)["analysis"] for h in ("H1", "H2", "H3", by_kind["moderated_mediation"])} == {"A001"}
    med = _link(plan, by_kind["mediation"])
    assert med["separately_estimated"] and _req(plan, med["hypothesis"])["model"] == 4
    assert _req(plan, med["hypothesis"])["m"] == ["med"] and _req(plan, med["hypothesis"])["w"] is None
    assert med["decision"] == {"drawn_model": 7, "estimated_model": 4, "drawn_path": "ind1",
                               "reason": "unconditional_indirect_effect"}
    mod = _link(plan, by_kind["moderation"])
    r1 = _req(plan, mod["hypothesis"])
    assert mod["separately_estimated"] and (r1["model"], r1["x"], r1["y"], r1["w"], r1["cov"], r1["jn"]) == \
        (1, "xa", "med", "wv", ["xb", "xc"], True)
    assert mod["locator"]["cells"][2:] == [{"table": "eq_y_coefficients", "row": ["Int_1"], "col": "coeff"},
                                           {"table": "eq_y_coefficients", "row": ["Int_1"], "col": "p"}]
    assert _link(plan, by_kind["moderated_mediation"])["locator"]["cells"][0] == \
        {"table": "index_modmed", "row": ["ind1"], "col": "index"}
    assert sorted(_codes(plan)) == ["conditional_main_effect", "separately_estimated", "separately_estimated"]
    verdicts = check_links(plan, run_plan(plan, mapping_doc()))
    assert len(verdicts) == 6


def test_model14_moderation_of_second_stage():
    g, hl, plan = _plan(14)
    mod = next(i for i in hl["items"] if i["kind"] == "moderation")
    r1 = _req(plan, mod["id"])
    # W 가 M → Y 를 조절: 모형 1, X = M, Y = Y, Y 식의 나머지 예측변수(X) 와 공변량은 공변량
    assert (r1["model"], r1["x"], r1["y"], r1["w"], r1["cov"]) == (1, "med", "yv", "wv", ["xa", "xb", "xc"])
    mm = next(i for i in hl["items"] if i["kind"] == "moderated_mediation")
    assert _req(plan, mm["id"])["model"] == 14
    direct_my = next(i for i in hl["items"] if i["kind"] == "direct" and i["roles"] == ["M1", "Y"])
    assert _link(plan, direct_my["id"])["locator"]["args"] == {"eq": "y", "term": "med"}
    check_links(plan, run_plan(plan, mapping_doc()))


def test_model14_interaction_label_in_drawn_model_is_engine_label():
    """모형 1·2·3 이 아닌 모형의 조절은 따로 추정하지만, 엔진 상호작용 행 이름 규칙(M1 → M)도 확인한다."""
    assert planner.locate.interaction_label("M1*W", 1) == "M*W"
    assert planner.locate.interaction_label("M1*W", 2) == "M1*W"
    assert planner.locate.interaction_label("X*W*Z", 0) == "X*W*Z"


def test_model59_dichotomous_and_continuous_w():
    g, hl, plan = _plan(59, w="gender")
    assert "moderator_kind_assumed" in _codes(plan)
    mm = next(i for i in hl["items"] if i["kind"] == "moderated_mediation")
    req = _req(plan, mm["id"])
    assert req["model"] == 59 and req["w"] == "gender" and req["moments"] is False
    assert _link(plan, mm["id"])["locator"]["cells"][0]["table"] == "index_modmed"
    mods = [i for i in hl["items"] if i["kind"] == "moderation"]
    assert len(mods) == 3 and all(_req(plan, i["id"])["model"] == 1 for i in mods)
    check_links(plan, run_plan(plan, mapping_doc()))
    # 연속형 W: 지수 없음 → 사용자 판정 (no_index_for_model), locator 는 조건부 간접효과 행
    g2, hl2, plan2 = _plan(59)
    mm2 = next(i for i in hl2["items"] if i["kind"] == "moderated_mediation")
    assert "no_index_for_model" in _codes(plan2)
    link = _link(plan2, mm2["id"])
    assert link["locator"]["cells"][0] == {"table": "indirect", "row": ["ind1", "w=*"], "col": "effect"}
    verdicts = check_links(plan2, run_plan(plan2, mapping_doc()), allow_undetermined={mm2["id"]})
    assert (verdicts[mm2["id"]].status, verdicts[mm2["id"]].reason) == ("undetermined", "no_index_for_model")


def test_pure_regression_hierarchical():
    g, hl, plan = _plan("regression")
    assert [i["kind"] for i in hl["items"]] == ["direct", "direct"]
    assert len(plan.analyses) == 1
    req = plan.analyses[0]["request"]
    assert (req["type"], req["dv"], req["blocks"]) == ("regression", "yv", [["xb", "xc"], ["xa", "med"]])
    assert _link(plan, "H1")["locator"]["args"] == {"step": "2", "term": "xa"}
    check_links(plan, run_plan(plan, mapping_doc()))


def test_multi_x_sub_factors_simultaneous_and_single():
    mapping = mapping_doc(split_xa=True)
    g = graph("regression")
    hl = hypotheses_for(g, mapping)
    assert [c["id"] for c in hl["items"][0]["children"]] == ["H1-1", "H1-2"]
    sim = build_plan(g, hl, mapping, {**BASE, "unit": "sub_factor"})
    # 동시 투입: X 의 하위요인 전부를 한 회귀식에 — 두 하위가설이 같은 분석
    assert len(sim.analyses) == 2  # H1-1·H1-2 (한 회귀), H2 (med; xa 는 변수 수준)
    assert _link(sim, "H1-1")["analysis"] == _link(sim, "H1-2")["analysis"]
    assert _req(sim, "H1-1")["blocks"] == [["xb", "xc"], ["xa_p", "xa_q", "med"]]
    assert _req(sim, "H2")["blocks"] == [["xb", "xc"], ["xa", "med"]]
    assert sim.link("H1") is None  # 부모는 자식 판정을 모은다
    single = build_plan(g, hl, mapping, {**BASE, "unit": "sub_factor", "sub_factor_entry": "single"})
    assert _req(single, "H1-1")["blocks"] == [["xb", "xc"], ["xa_p", "med"]]
    assert _req(single, "H1-2")["blocks"] == [["xb", "xc"], ["xa_q", "med"]]
    for plan in (sim, single):
        check_links(plan, run_plan(plan, mapping))
    # 변수 수준 단위: 자식을 쓰지 않음
    var = build_plan(g, hl, mapping, BASE)
    assert var.link("H1-1") is None and _req(var, "H1")["blocks"] == [["xb", "xc"], ["xa", "med"]]


def test_process_sub_factor_siblings_as_covariates():
    mapping = mapping_doc(split_xa=True)
    g = graph(7)
    hl = hypotheses_for(g, mapping)
    sim = build_plan(g, hl, mapping, {**BASE, "unit": "sub_factor"})
    child = _link(sim, "H1-1")  # direct X→Y, X = xa_p
    req = _req(sim, "H1-1")
    assert (req["x"], req["cov"]) == ("xa_p", ["xb", "xc", "xa_q"])
    single = build_plan(g, hl, mapping, {**BASE, "unit": "sub_factor", "sub_factor_entry": "single"})
    assert _req(single, "H1-1")["cov"] == ["xb", "xc"]
    med = next(i for i in hl["items"] if i["kind"] == "mediation")
    r4 = _req(sim, med["children"][1]["id"])
    assert (r4["model"], r4["x"], r4["cov"]) == (4, "xa_q", ["xb", "xc", "xa_p"])
    assert child["parent"] == "H1"
    check_links(sim, run_plan(sim, mapping))


def test_sub_factors_not_expanded_issue():
    mapping = mapping_doc(split_xa=True)
    g = graph(4)
    hl = hypotheses_for(g, mapping_doc())  # 하위요인 없이 만든 가설
    plan = build_plan(g, hl, mapping, {**BASE, "unit": "sub_factor"})
    assert "sub_factors_not_expanded" in _codes(plan)


def test_comparison_group():
    mapping = mapping_doc()
    std = standard_analyses(mapping, SAMPLE_COLUMNS, {"comparison_group": "gender", "comparison_codes": [1, 2]})
    g7 = graph(7)
    hl = hypotheses_for(g7, mapping)
    settings = {**BASE, "comparison_group": "gender", "comparison_codes": [2, 1]}
    plan = build_plan(g7, hl, mapping, settings, standard=std)
    assert plan.settings["comparison_codes"] == [1, 2]
    ids = [a["id"] for a in plan.analyses]
    assert ids[:3] == ["A001", "A001-g1", "A001-g2"]
    g1 = plan.analysis("A001-g1")
    assert g1["group"] == {"variable": "gender", "value": 1.0} and g1["base"] == "A001"
    seeds = {plan.analysis(i)["request"]["seed"] for i in ("A001", "A001-g1", "A001-g2")}
    assert len(seeds) == 3  # 집단마다 시드 파생
    # 빈도: 비교 집단 변수 자신은 집단별 표에서 뺀다, 요인분석·Harman 은 전체 표본만
    freq = next(a for a in plan.analyses if a["purpose"] == "frequencies" and a["group"] is None)
    freq_g = plan.analysis(freq["id"] + "-g1")
    assert freq["request"]["variables"] == ["gender", "agegrp", "region"]
    assert freq_g["request"]["variables"] == ["agegrp", "region"]
    assert not any(a["group"] for a in plan.analyses if a["purpose"] in ("factor", "harman"))
    excluded = {(i["detail"].get("reason")) for i in plan.issues if i["code"] == "comparison_group_excluded"}
    assert excluded == {"own_variable", "measurement_model"}
    assert _link(plan, "H1")["groups"] == [{"value": 1.0, "analysis": "A001-g1"},
                                           {"value": 2.0, "analysis": "A001-g2"}]
    results = run_plan(plan, mapping, ids={"A001", "A001-g1", "A002", "A002-g1", "A002-g2", "A003", "A003-g2"})
    assert results["A001-g1"]["inputs"]["group"] == {"var": "gender", "value": 1.0}
    out = planner.evaluate(plan, hl, results)
    h1 = out[0]
    assert [g["value"] for g in h1["groups"]] == [1, 2]
    assert h1["groups"][0]["verdict"]["status"] != "undetermined"
    assert h1["groups"][1]["verdict"]["reason"] == "no_matching_run"  # A001-g2 는 실행하지 않음
    # W 가 비교 집단 변수이면 그 분석은 집단별로 계획하지 않음 (같은 변수로 나누고 조절할 수 없음)
    g59 = graph(59, w="gender")
    p59 = build_plan(g59, hypotheses_for(g59, mapping), mapping, settings)
    assert {i["detail"]["reason"] for i in p59.issues if i["code"] == "comparison_group_excluded"} == {"moderator"}
    assert not any(a["group"] for a in p59.analyses if a["request"].get("w") == "gender")
    assert any(a["group"] for a in p59.analyses)  # 모형 4 (매개, W 없음) 는 집단별로
    missing = build_plan(g7, hl, mapping, {**BASE, "comparison_group": "gender"})
    assert "comparison_codes_missing" in _codes(missing)


# ---------------------------------------------------------------------------
# 계획 형식, 결정성, 문제 코드
# ---------------------------------------------------------------------------


def test_plan_is_deterministic_canonical_and_round_trips():
    mapping = mapping_doc(split_xa=True)
    std = standard_analyses(mapping, SAMPLE_COLUMNS, {})
    g = graph(7)
    hl = hypotheses_for(g, mapping)
    a = build_plan(g, hl, mapping, {**BASE, "unit": "sub_factor"}, standard=std)
    b = build_plan(copy.deepcopy(g), copy.deepcopy(hl), copy.deepcopy(mapping), {**BASE, "unit": "sub_factor"},
                   standard=copy.deepcopy(std))
    assert a.canonical_json() == b.canonical_json() and a.hash == b.hash
    d = json.loads(a.canonical_json())
    assert Plan.from_dict(d) == a
    d["links"][0]["analysis"] = "A999"
    with pytest.raises(ValueError):
        Plan.from_dict(d)  # 해시가 내용과 다름
    hashes = [x["request_hash"] for x in a.analyses]
    assert len(set(hashes)) == len(hashes)  # 같은 요청은 한 번
    # 간선 순서가 달라도 같은 계획
    g2 = copy.deepcopy(g)
    g2["paths"].reverse()
    assert build_plan(g2, hl, mapping, {**BASE, "unit": "sub_factor"}, standard=std).hash == a.hash
    # 시드는 요청 내용에서 파생 (분석 id 와 무관)
    s1 = a.analysis("A001")["request"]["seed"]
    assert 1 <= s1 < 2**31 and s1 != 1 + derive_seed(SEED, "A001") % (2**31 - 1)


def test_standard_analyses():
    mapping = mapping_doc(split_xa=True)
    std = standard_analyses(mapping, SAMPLE_COLUMNS + [{"name": "xa1", "role": "item"}], {})
    purposes = [a["purpose"] for a in std["analyses"]]
    assert purposes[0] == "frequencies" and std["analyses"][0]["request"]["variables"] == ["gender", "agegrp",
                                                                                            "region"]
    rel = [a["request"]["scale_name"] for a in std["analyses"] if a["purpose"] == "reliability"]
    assert rel == ["xa", "xa_p", "xa_q", "xb", "xc", "med", "wv", "yv"]
    efa = [a for a in std["analyses"] if a["purpose"] == "factor"]
    assert [a["label"] for a in efa] == ["independent", "mediator", "moderator", "dependent", "control"]
    assert efa[0]["request"] == {"type": "factor", "items": ["xa1", "xa2", "xa3", "xa4"], "reverse": ["xa3"],
                                 "mineigen": 1.0}
    designed = standard_analyses(mapping, SAMPLE_COLUMNS, {"efa_extraction": "designed", "efa_scope": "variable"})
    efa2 = [a for a in designed["analyses"] if a["purpose"] == "factor"]
    assert [(a["label"], a["request"].get("factors")) for a in efa2][:2] == [("xa", 2), ("xb", 1)]
    harman = next(a for a in std["analyses"] if a["purpose"] == "harman")["request"]
    assert len(harman["items"]) == 25 and harman["reverse"] == ["xa3", "m4"]
    desc = next(a for a in std["analyses"] if a["purpose"] == "descriptives")["request"]
    assert desc["variables"] == ["xa", "xa_p", "xa_q", "xb", "xc", "med", "wv", "yv"]
    assert [a["purpose"] for a in std["analyses"]][-3:] == ["descriptives", "examine", "correlations"]
    none = standard_analyses(mapping, [], {})
    assert [i["code"] for i in none["issues"]] == ["no_demographics"]
    # 기본 분석은 모두 실제로 실행된다
    plan = build_plan(graph(4), hypotheses_for(graph(4), mapping), mapping, BASE, standard=std)
    sids = [a["id"] for a in plan.analyses if a["section"] == "standard"]
    assert sids[0] == "S001" and len(sids) == len(std["analyses"])
    results = run_plan(plan, mapping, ids=set(sids))
    assert all(r["status"] == "ok" for r in results.values()), {k: r["messages"] for k, r in results.items()
                                                                  if r["status"] != "ok"}


def test_issue_codes():
    mapping = mapping_doc()
    # 대응하지 않는 그래프 (X → M 만, M → Y 없음)
    bad = graph(4)
    bad["paths"] = [p for p in bad["paths"] if p != {"source": "m2", "target": "y"}]
    plan = build_plan(bad, {"status": "ok", "items": []}, mapping, BASE)
    assert _codes(plan) == ["model_not_matched"] and plan.analyses == ()
    # 가설 목록 없음
    assert _codes(build_plan(graph(4), None, mapping, BASE)) == ["no_hypotheses"]
    assert _codes(build_plan(graph(4), {"status": "error", "items": [], "errors": [{"code": "x"}]}, mapping,
                             BASE)) == ["hypotheses_invalid"]
    # 그래프에 없는 노드, 모르는 종류, 대응한 모형에 없는 구조
    hl = hypotheses_for(graph(4), mapping)
    broken = copy.deepcopy(hl)
    broken["items"][0]["nodes"] = ["x", "nope"]
    broken["items"][1]["kind"] = "difference"
    broken["items"][2]["nodes"] = ["y", "x"]
    p = build_plan(graph(4), broken, mapping, BASE)
    assert {"unknown_hypothesis_node", "unsupported_kind", "hypothesis_structure_mismatch"} <= set(_codes(p))
    for hid in ("H1", "H2", "H3"):
        assert _link(p, hid)["analysis"] is None
    out = planner.evaluate(p, broken, {})
    assert [o["verdict"]["reason"] for o in out[:3]] == ["not_planned"] * 3
    # 부트스트랩 끔: 매개 판정 기준을 다시 고르라는 경고, 조절된 매개는 오류
    off = build_plan(graph(7), hypotheses_for(graph(7), mapping), mapping, {**BASE, "boot": 0})
    assert {"bootstrap_off", "bootstrap_required"} <= set(_codes(off))
    assert set(_codes(off)) <= set(ISSUE_CODES)
    with pytest.raises(PlanSettingsError):
        build_plan(graph(4), hl, mapping, {"boot": 200})
    with pytest.raises(PlanSettingsError):
        build_plan(graph(4), hl, mapping, {"unit": "item"})
    with pytest.raises(PlanSettingsError):
        build_plan(graph(4), hl, mapping, {"surprise": 1})


def test_baron_kenny_criterion_from_hypotheses_doc():
    mapping = mapping_doc()
    g = graph(7)
    hl = hypotheses_for(g, mapping)
    med = next(i for i in hl["items"] if i["kind"] == "mediation")
    doc = {"hypotheses": hl, "criteria": {med["id"]: {"method": "baron_kenny", "multi_index_rule": "any"}},
           "overrides": {}}
    plan = build_plan(g, doc, mapping, BASE)
    req = _req(plan, med["id"])
    assert req["type"] == "baron_kenny" and (req["x"], req["m"], req["y"], req["cov"]) == ("xa", "med", "yv",
                                                                                         ["xb", "xc"])
    link = _link(plan, med["id"])
    assert link["criterion"] == "baron_kenny" and link["separately_estimated"]
    verdicts = check_links(plan, run_plan(plan, mapping))
    assert verdicts[med["id"]].criterion == "baron_kenny"
    out = planner.evaluate(plan, doc, run_plan(plan, mapping))
    assert next(o for o in out if o["id"] == med["id"])["method"] == "baron_kenny"


def test_match_runs_exact_then_identity():
    mapping = mapping_doc()
    g, hl, plan = _plan(7)
    a = plan.analysis("A001")
    other = {**a["request"], "boot": 2000, "seed": 7, "stand": True}
    runs = [{"run_id": "r1", "request": other, "group": None}, {"run_id": "r2", "request": a["request"],
                                                                 "group": None}]
    assert planner.match_runs(plan, runs)["A001"]["run_id"] == "r2"  # 같은 요청 해시가 먼저
    assert planner.match_runs(plan, runs[:1])["A001"]["run_id"] == "r1"  # 같은 정체 (boot·seed 만 다름)
    moved = {**a["request"], "cov": ["xc", "xb"]}
    assert planner.match_runs(plan, [{"run_id": "r3", "request": moved, "group": None}])["A001"]["run_id"] == "r3"
    differ = {**a["request"], "cov": ["xb"]}
    assert "A001" not in planner.match_runs(plan, [{"run_id": "r4", "request": differ, "group": None}])
    grouped = [{"run_id": "r5", "request": a["request"], "group": {"variable": "gender", "value": 1.0}}]
    assert "A001" not in planner.match_runs(plan, grouped)
    assert mapping


def test_evaluate_aggregates_children_and_applies_overrides():
    mapping = mapping_doc(split_xa=True)
    g = graph(7)
    hl = hypotheses_for(g, mapping)
    plan = build_plan(g, hl, mapping, {**BASE, "unit": "sub_factor"})
    results = run_plan(plan, mapping)
    out = planner.evaluate(plan, hl, results, run_ids={k: f"run-{k}" for k in results})
    h1 = out[0]
    assert [c["id"] for c in h1["children"]] == ["H1-1", "H1-2"]
    assert h1["verdict"]["type"] == "hypothesis" and h1["verdict"]["status"] in ("채택", "기각", "부분채택")
    assert h1["children"][0]["run_id"] == "run-" + h1["children"][0]["analysis_id"]
    ov = planner.evaluate(plan, hl, results, overrides={"H1-1": {"status": "rejected", "reason": "검토"}})
    assert ov[0]["children"][0]["verdict"]["status"] == "rejected"
    assert ov[0]["children"][0]["verdict"]["decided_by"] == "user"
    with pytest.raises(ValueError):
        planner.evaluate(plan, hl, results, overrides={"H1": {"status": "rejected", "reason": "x"}})
    inputs = planner.verdict_inputs(plan, hl, ["A001"], results["A001"])
    assert inputs and all(i["analysis_id"] == "A001" for i in inputs)
    assert all(planner.address_matches(i["locator"], a) for i in inputs for a in i["evidence"])


def _mod_graph(model: int, w: str, z: str | None = None, x: str = "med") -> dict:
    nodes = [{"id": "x", "role": "X", "variable": x}, {"id": "w", "role": "W", "variable": w},
             {"id": "y", "role": "Y", "variable": "yv"}]
    mods = [{"moderator": "w", "source": "x", "target": "y"}]
    if z is not None:
        nodes.insert(2, {"id": "z", "role": "Z", "variable": z})
        mods.append({"moderator": "z", "source": "x", "target": "y"})
        if model == 3:
            mods.append({"moderator": "w", "co_moderator": "z", "source": "x", "target": "y"})
    return {"nodes": nodes, "paths": [{"source": "x", "target": "y"}], "moderations": mods}


@pytest.mark.parametrize("model, w, z, products", [
    (1, "wv", None, ["Int_1"]),
    (2, "wv", "gender", ["Int_1", "Int_2"]),
    (3, "gender", "wv", ["Int_1", "Int_2", "Int_4"]),
])
def test_drawn_moderation_models_use_engine_product_names(model, w, z, products):
    mapping = mapping_doc()
    g = _mod_graph(model, w, z)
    hl = hypotheses_for(g, mapping)
    plan = build_plan(g, hl, mapping, BASE)
    assert len(plan.analyses) == 1 and plan.analyses[0]["request"]["model"] == model
    mods = [x for x in plan.links if x["kind"] == "moderation"]
    names = [c["row"][0] for x in mods for c in x["locator"]["cells"] if c["table"] == "eq_y_coefficients"][::2]
    assert names == products
    assert not any(x["separately_estimated"] for x in plan.links)
    check_links(plan, run_plan(plan, mapping))


def test_multicategorical_moderator_model14():
    mapping = mapping_doc()
    g = graph(14, w="agegrp")
    hl = hypotheses_for(g, mapping)
    plan = build_plan(g, hl, mapping, {**BASE, "multicategorical": {"agegrp": 1}})
    assert "moderator_kind_assumed" not in _codes(plan)
    mm = next(i for i in hl["items"] if i["kind"] == "moderated_mediation")
    assert _req(plan, mm["id"])["mcw"] == 1
    assert _link(plan, mm["id"])["locator"]["cells"][0] == {"table": "index_modmed", "row": ["ind1", "g=*"],
                                                           "col": "index"}
    mod = next(i for i in hl["items"] if i["kind"] == "moderation")
    r1 = _req(plan, mod["id"])
    assert (r1["model"], r1["mcw"]) == (1, 1)
    assert [c["table"] for c in _link(plan, mod["id"])["locator"]["cells"]] == ["eq_y_interactions"] * 2
    verdicts = check_links(plan, run_plan(plan, mapping))
    assert verdicts[mm["id"]].reason in ("any_index_significant", "no_index_significant")
    assert verdicts[mod["id"]].evidence == ("eq_y_interactions/X*W/p",)
