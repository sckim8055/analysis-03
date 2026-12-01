"""T-40 패키지 단위 테스트 (DB 없음): 요인분석 문항 제거 제안, 측정 모형, 비교 집단 n 검사, 템플릿 카드,
가설 분석 참조(M*W) 수정, 결과 화면 도우미(검증 표시·선택 출력 묶음·SPSS 배치), 전체 보고서, dataprep 프로파일.

S1 합성 세트를 runner.execute 로 실제 실행한 결과를 쓴다 (planner_fixtures). 요인분석 제안의 각 규칙은 실제
결과의 셀 값을 바꾼 사본으로 확인한다 (규칙은 셀을 읽기만 하므로 값만 바꾸면 그 규칙 경로를 탄다).
"""

from __future__ import annotations

import copy
import io
import json
import zipfile

import pytest
from planner_fixtures import SAMPLE_COLUMNS, graph, hypotheses_for, mapping_doc, run_plan
from runner_fixtures import golden_sample

import dataprep
import exporting
import modelspec
import planner
import runner
from exporting.report import report_to_docx, report_to_xlsx
from interpret.report import build_report
from planner.efa import efa_suggestion
from planner.measurement import MeasurementError, check_measurement, effective_mapping, item_counts
from planner.templates import process_features, template_catalog
from reporting import screens
from reporting.catalog import table_specs
from reporting.numfmt import DisplaySettings
from reporting.table import render
from server.data import mapping_scores
from statcore.validate import validate

ITEMS_IV = ["xa1", "xa2", "xa3", "xa4", "xb1", "xb2", "xb3", "xb4", "xc1", "xc2", "xc3"]


def _run(request: dict, mapping=None, group=None) -> dict:
    mapping = mapping or mapping_doc()
    return runner.execute(golden_sample("s1"), mapping_scores(mapping), {"id": "T", "request": request,
                                                                          "group": group})


@pytest.fixture(scope="module")
def efa_iv() -> dict:
    res = _run({"type": "factor", "items": ITEMS_IV, "reverse": ["xa3"], "mineigen": 1})
    assert res["status"] == "ok" and not validate(res)
    return res


def _set(result: dict, table: str, row: str, col: str, value: float) -> dict:
    out = copy.deepcopy(result)
    for t in out["tables"]:
        if t["id"] == table:
            for c in t["cells"]:
                if c["row"] == [row] and c["col"] == col:
                    c["value"] = value
                    return out
    raise KeyError((table, row, col))


# ---------------------------------------------------------------------------
# 1. 요인분석 문항 제거 제안
# ---------------------------------------------------------------------------


def test_efa_no_suggestion_on_clean_structure(efa_iv):
    out = efa_suggestion(efa_iv, mapping_doc())
    assert out["status"] == "ok" and out["suggestion"] is None and out["applied"] is False
    assert out["n_factors"] == 3 and out["loading_table"] == "rotated_component_matrix"
    assert {f: a["sub_factor"] for f, a in out["factor_assignment"].items()} == {"1": "xa", "2": "xb", "3": "xc"}
    assert out["warnings"] == [] and out["designed_structure_differs"] is False
    # 정확한 저장값 그대로
    d = next(i for i in out["items"] if i["item"] == "xa1")
    from statcore.result import get_cell
    assert d["communality"] == get_cell(efa_iv, "communalities", ["xa1"], "extraction")
    assert out["cumulative_variance"]["value"] == get_cell(efa_iv, "total_variance", ["3"],
                                                           "extraction_cumulative_percent")
    assert out["thresholds"] == {"communality": 0.4, "loading": 0.5, "cross_loading": 0.4,
                                 "cumulative_variance": 60.0, "hide_below": 0.4}


def test_efa_rule_priority(efa_iv):
    m = mapping_doc()
    # ② 최대 적재값 < .50 과 ① 공통성 < .40 이 함께 있으면 ① 이 먼저
    r = _set(efa_iv, "communalities", "xb2", "extraction", 0.30)
    r = _set(r, "communalities", "xb3", "extraction", 0.35)
    for f in ("1", "2", "3"):
        r = _set(r, "rotated_component_matrix", "xc1", f, {"1": 0.1, "2": 0.2, "3": 0.45}[f])
    out = efa_suggestion(r, m)
    assert out["suggestion"]["item"] == "xb2" and out["suggestion"]["rule"] == "low_communality"
    assert out["suggestion"]["evidence"][0] == {"address": "communalities/xb2/extraction", "value": 0.30,
                                                "threshold": 0.4, "comparison": "<"}
    # ① 이 없으면 ②
    out2 = efa_suggestion(_set(_set(r, "communalities", "xb2", "extraction", 0.6),
                               "communalities", "xb3", "extraction", 0.6), m)
    assert out2["suggestion"]["rule"] == "low_loading" and out2["suggestion"]["item"] == "xc1"
    # ③ 교차적재: 두 번째 |적재값| ≥ .40 중 가장 큰 것
    r3 = _set(efa_iv, "rotated_component_matrix", "xa2", "2", -0.42)
    r3 = _set(r3, "rotated_component_matrix", "xa4", "3", 0.47)
    out3 = efa_suggestion(r3, m)
    assert out3["suggestion"]["rule"] == "cross_loading" and out3["suggestion"]["item"] == "xa4"
    # 기준값을 올리면 ③ 이 사라진다 (적재값은 그대로, 제안만 바뀜)
    assert efa_suggestion(r3, m, {"cross_loading": 0.5})["suggestion"] is None


def test_efa_wrong_factor_and_structure_warnings(efa_iv):
    m = mapping_doc()
    # xa1 을 xb 하위요인으로 설계했다고 하면: xa1 은 xa 요인에 적재 → ④, 다른 구성개념과 묶임 경고
    m2 = copy.deepcopy(m)
    m2["variables"][0]["sub_factors"][0]["items"] = [i for i in m2["variables"][0]["sub_factors"][0]["items"]
                                                     if i["name"] != "xa1"]
    m2["variables"][1]["sub_factors"][0]["items"].append({"name": "xa1", "reverse": False})
    out = efa_suggestion(efa_iv, m2)
    assert out["suggestion"]["rule"] == "wrong_factor" and out["suggestion"]["item"] == "xa1"
    assert out["suggestion"]["designed"] == "xb" and out["designed_structure_differs"]
    codes = [w["code"] for w in out["warnings"]]
    assert codes == ["items_grouped_with_other_construct"]
    assert out["warnings"][0]["items"][0]["grouped_with"] == "xa"
    # 요인 수가 설계와 다름 (하위요인 4개로 설계)
    m3 = mapping_doc(split_xa=True)
    out3 = efa_suggestion(efa_iv, m3)
    assert out3["warnings"][0] == {"code": "factor_count_differs", "extracted": 3, "designed": 4,
                                   "designed_sub_factors": ["xa_p", "xa_q", "xb", "xc"]}
    # xa 요인에 xa_p 2, xa_q 2 → 동수: ambiguous, ④ 없음
    assert out3["factor_assignment"]["1"]["status"] == "ambiguous"
    assert any(w["code"] == "ambiguous_factor" for w in out3["warnings"])
    assert out3["suggestion"] is None or out3["suggestion"]["rule"] != "wrong_factor"
    # 누적 분산설명력 기준
    out4 = efa_suggestion(efa_iv, m, {"cumulative_variance": 80})
    assert out4["cumulative_variance"]["ok"] is False
    assert out4["warnings"][-1]["code"] == "cumulative_variance_low"


def test_efa_errors(efa_iv):
    assert efa_suggestion(efa_iv, mapping_doc(), {"communality": 1.5})["code"] == "invalid_thresholds"
    assert efa_suggestion(efa_iv, mapping_doc(), {"loading": -0.1})["code"] == "invalid_thresholds"
    # F7: 0 부터 전체 범위를 받는다
    assert efa_suggestion(efa_iv, mapping_doc(), {"communality": 0.0, "loading": 1.0, "cumulative_variance": 100})["status"] != "error"
    assert efa_suggestion(efa_iv, mapping_doc(), {"x": 1})["code"] == "invalid_thresholds"
    rel = _run({"type": "reliability", "items": ["xa1", "xa2"], "scale_name": "s"})
    assert efa_suggestion(rel, mapping_doc())["code"] == "not_factor_result"
    m = copy.deepcopy(mapping_doc())
    m["variables"] = m["variables"][1:]
    out = efa_suggestion(efa_iv, m)
    assert out["status"] == "error" and out["code"] == "item_not_in_mapping"


def test_efa_single_factor_uses_component_matrix():
    res = _run({"type": "factor", "items": ["m1", "m2", "m3", "m4", "m5"], "reverse": ["m4"], "mineigen": 1})
    out = efa_suggestion(res, mapping_doc())
    assert out["n_factors"] == 1 and out["loading_table"] == "component_matrix"
    assert all(i["second_factor"] is None and not i["flags"]["cross_loading"] for i in out["items"])


# ---------------------------------------------------------------------------
# 2. 측정 모형
# ---------------------------------------------------------------------------


def _mbody(**kw):
    base = {"sample_snapshot_id": "00000000-0000-0000-0000-000000000000", "mapping_version": 1,
            "scope": {"mode": "pooled", "variables": None}, "extraction": {"rule": "eigen", "min_eigenvalue": 1.0},
            "thresholds": {}, "excluded": [{"item": "xa3", "reason": "공통성 낮음"}], "efa_run_ids": [],
            "reliability_run_ids": []}
    base.update(kw)
    return base


def test_measurement_effective_mapping_and_counts():
    m = mapping_doc(split_xa=True)
    clean = check_measurement(_mbody(), m)
    assert clean["thresholds"]["communality"] == 0.4
    xa = clean["item_counts"][0]
    assert (xa["variable"], xa["initial"], xa["final"]) == ("xa", 4, 3)
    assert xa["sub_factors"][1] == {"sub_factor": "xa_q", "initial": 2, "final": 1, "excluded": ["xa3"]}
    eff = effective_mapping(m, clean)
    scores = {s["name"]: s for s in mapping_scores(eff)}
    assert scores["xa"]["items"] == ["xa1", "xa2", "xa4"] and scores["xa"]["reverse"] == []
    assert scores["xa_q"]["items"] == ["xa4"]
    # 제외 문항은 기본 분석(신뢰도·요인분석·Harman)에서도 빠진다
    std = planner.standard_analyses(eff, SAMPLE_COLUMNS, {})
    for a in std["analyses"]:
        assert "xa3" not in (a["request"].get("items") or [])
    assert item_counts(m, None)[0]["final"] == 4


def test_measurement_errors():
    m = mapping_doc(split_xa=True)
    for body, code in (
        (_mbody(excluded=[{"item": "zz", "reason": "x"}]), "excluded_item_unknown"),
        (_mbody(excluded=[{"item": "xa3", "reason": "x"}, {"item": "xa3", "reason": "y"}]), "excluded_item_duplicate"),
        (_mbody(excluded=[{"item": "xa3", "reason": "x"}, {"item": "xa4", "reason": "y"}]), "empty_scale"),
        (_mbody(extraction={"rule": "eigen", "min_eigenvalue": 5.5}), "invalid_extraction"),
        (_mbody(extraction={"rule": "fixed", "n_factors": 0}), "invalid_extraction"),
        (_mbody(scope={"mode": "variable", "variables": ["nope"]}), "unknown_variable"),
    ):
        with pytest.raises(MeasurementError) as e:
            check_measurement(body, m)
        assert e.value.code == code


# ---------------------------------------------------------------------------
# 4. 비교 집단 n 검사
# ---------------------------------------------------------------------------


def _codes(plan):
    return [i["code"] for i in plan.issues]


def test_comparison_group_sizes():
    mapping = mapping_doc()
    g7 = graph(7)
    hl = hypotheses_for(g7, mapping)
    base = {"boot": 1000, "project_seed": 7, "comparison_group": "gender", "comparison_codes": [1, 2]}
    plan = planner.build_plan(g7, hl, mapping, base)
    assert "comparison_sizes_missing" in _codes(plan)
    ok = planner.build_plan(g7, hl, mapping, {**base, "comparison_sizes": {"1": 250, "2": 258}})
    assert "comparison_sizes_missing" not in _codes(ok) and "group_small" not in _codes(ok)
    # 집단 2 가 작음: n < 30 경고, n ≤ 예측변수 + 1 이면 그 집단의 회귀 계열 분석은 계획하지 않음
    small = planner.build_plan(g7, hl, mapping, {**base, "comparison_sizes": {"1": 250, "2": 6}})
    gs = [i for i in small.issues if i["code"] == "group_small"]
    assert gs == [{"code": "group_small", "level": "warning",
                   "detail": {"variable": "gender", "value": 2, "n": 6, "threshold": 30}}]
    too = [i["detail"] for i in small.issues if i["code"] == "group_too_small"]
    # 모형 7 (식 m1: X, W, X*W + 공변량 2 = 5), 모형 1 (X, W, X*W + 공변량 2 = 5) → n 6 ≤ 6 이라 불가.
    # 모형 4 (식 y: X, M + 공변량 2 = 4) → n 6 > 5 이므로 계획함
    assert [(d["analysis"], d["predictors"]) for d in too] == [("A001", 5), ("A003", 5)]
    assert "A002-g2" in {a["id"] for a in small.analyses}
    ids = {a["id"] for a in small.analyses}
    for d in too:
        assert f"{d['analysis']}-g2" not in ids and d["n"] <= d["predictors"] + 1
    link = next(x for x in small.links if x["analysis"] == too[0]["analysis"])
    assert {"value": 2.0, "analysis": None, "not_planned": "group_too_small"} in link["groups"]
    res = run_plan(small, mapping, ids={a["id"] for a in small.analyses if a["section"] == "hypotheses"})
    out = planner.evaluate(small, hl, res)
    h = next(o for o in out if o["analysis_id"] == too[0]["analysis"])
    assert h["groups"][1]["verdict"]["reason"] == "not_planned"
    # W 가 비교 집단 변수: 차단 경고
    g59 = graph(59, w="gender")
    p = planner.build_plan(g59, hypotheses_for(g59, mapping), mapping,
                           {**base, "comparison_sizes": {"1": 250, "2": 258}})
    blocked = [i["detail"] for i in p.issues if i["code"] == "comparison_group_blocked"]
    assert blocked and all(d["role"] == "w" for d in blocked)


def test_comparison_sizes_validation():
    with pytest.raises(planner.PlanSettingsError):
        planner.normalize_settings({"comparison_group": "g", "comparison_codes": [1, 2], "comparison_sizes": {"1": 3}})
    with pytest.raises(planner.PlanSettingsError):
        planner.normalize_settings({"comparison_sizes": {"1": 3}})


# ---------------------------------------------------------------------------
# 3. 템플릿 카드
# ---------------------------------------------------------------------------

# T-51: 검증 묶음 3·4 (S3·S4) 로 카드 24개의 기본 조합이 모두 골든 갈래가 됨
CARDS = [
    (1, "m4_simple", "Model 4 단순매개", True),
    (2, "m4_covariates", "Model 4 + 공변량", True),
    (3, "m4_parallel", "Model 4 병렬 다중매개", True),
    (4, "m6_serial", "Model 6 직렬 이중매개", True),
    (5, "m1_continuous", "Model 1 연속형 조절", True),
    (6, "m1_two_groups", "Model 1 집단 조절(2집단)", True),
    (7, "m1_multicategorical", "Model 1 다범주 조절(3집단 이상)", True),
    (8, "m2_two_moderators", "Model 2 이중 조절(병렬)", True),
    (9, "m3_three_way", "Model 3 삼중 조절", True),
    (10, "m5_direct_moderated", "Model 5 직접효과 조절", True),
    (11, "m7_group_w", "Model 7 전반부(집단 W)", True),
    (12, "m7_multicategorical_w", "Model 7 전반부(다범주 W)", True),
    (13, "m8", "Model 8 전반부 + 직접효과", True),
    (14, "m14", "Model 14 후반부", True),
    (15, "m15", "Model 15 후반부 + 직접효과", True),
    (16, "m58", "Model 58 전반부 + 후반부", True),
    (17, "m59", "Model 59 전·후반·직접", True),
    (18, "m83", "Model 83 직렬매개 + 전반 조절", True),
    (19, "m85", "Model 85 직렬매개 + 전반·직접 조절", True),
    (20, "m92", "Model 92 직렬매개 + 전 경로 조절(W만)", True),
    (21, "baron_kenny", "Baron & Kenny 3단계 매개", True),
    (22, "hier_moderation_continuous", "조절 3단계 위계적 회귀(연속형 W)", True),
    (23, "hier_moderation_group", "조절 3단계 위계적 회귀(집단 W)", True),
    (24, "group_regression", "집단별 회귀 비교(2집단·3집단 이상)", True),
]


def test_template_catalog_pins_cards():
    c = template_catalog()
    assert [(t["number"], t["id"], t["title"], t["verified"]) for t in c["templates"]] == CARDS
    assert [g["id"] for g in c["groups"]] == ["mediation", "moderation", "moderated_mediation", "regression"]
    assert [t["group"] for t in c["templates"]].count("moderated_mediation") == 11
    assert c["blank"]["id"] == "blank" and c["blank"]["graph"]["nodes"] == []
    for t in c["templates"]:
        g, errors = modelspec.load_graph(t["graph"])
        assert g is not None and not modelspec.validate(g), t["id"]
        assert all(n["variable"].startswith("<") for n in t["graph"]["nodes"])
        assert t["verification"]["status"] == ("verified" if t["verified"] else "unverified")
        if not t["verified"]:
            assert t["verification"]["reason"]
        if t["method"]["kind"] == "process":
            assert modelspec.match(g).model == t["method"]["model"]
    m7 = next(t for t in c["templates"] if t["id"] == "m7_group_w")
    assert m7["hypothesis_kinds"] == {"direct": 3, "mediation": 1, "moderation": 1, "moderated_mediation": 1}
    assert m7["default_options"] == {"center": 2, "boot": 5000, "conf": 95}


@pytest.mark.parametrize("number,request_,group", [
    (1, {"type": "process", "model": 4, "x": "xa", "m": ["med"], "y": "yv", "total": True, "normal": True}, None),
    (5, {"type": "process", "model": 1, "x": "xa", "w": "wv", "y": "yv", "center": 1, "moments": True,
         "jn": True}, None),
    (6, {"type": "process", "model": 1, "x": "xa", "w": "gender", "y": "yv", "center": 2}, None),
    (7, {"type": "process", "model": 1, "x": "xa", "w": "region", "y": "yv", "center": 2, "mcw": 1}, None),
    (11, {"type": "process", "model": 7, "x": "xa", "m": ["med"], "w": "gender", "y": "yv", "center": 2}, None),
])
def test_template_features_match_engine(number, request_, group):
    """카드의 기본 조합을 S1 에서 실제로 실행한 결과의 verification 이 카드의 verified 와 같다."""
    card = template_catalog()["templates"][number - 1]
    req = dict(request_)
    if req["model"] >= 4:
        req.update(boot=1000, seed=11)
    res = _run(req, group=group)
    assert res["status"] == "ok"
    assert (res["verification"]["status"] == "verified") == card["verified"], (number, res["verification"])
    feats = card["verification"]["parts"][0]["features"]
    assert feats == process_features(card["method"]["model"], card["method"]["n_mediators"],
                                     card["default_options"], card["shape"])


# ---------------------------------------------------------------------------
# 7. modelspec 분석 참조
# ---------------------------------------------------------------------------


def test_hypothesis_read_uses_engine_row_names():
    g = modelspec.template_graph(14, 1)
    hl = modelspec.hypotheses(g, modelspec.match(g))
    mod = next(i for i in hl.items if i.kind == "moderation")
    assert mod.analysis["read"] == [{"output": "interaction", "equation": "Y", "term": "M*W"}]
    res = _run({"type": "process", "model": 14, "x": "xa", "m": ["med"], "w": "wv", "y": "yv", "boot": 1000,
                "seed": 3})
    rows = {tuple(c["row"]) for t in res["tables"] if t["id"] == "eq_y_interactions" for c in t["cells"]}
    assert rows == {("M*W",)}
    g2 = modelspec.template_graph(83, 2)  # 매개변수 둘: M1 그대로
    mod2 = next(i for i in modelspec.hypotheses(g2, modelspec.match(g2)).items if i.kind == "moderation")
    assert mod2.analysis["read"][0]["term"] == "X*W"
    # 예전 문서 (M1*W, 또는 read 없음) 도 읽힌다
    old = hl.to_dict()
    old["items"][4]["analysis"]["read"] = [{"output": "interaction", "equation": "Y", "term": "M1*W"}]
    del old["items"][0]["analysis"]["read"]
    back = modelspec.HypothesisList.from_dict(json.loads(json.dumps(old)))
    assert back.items[4].analysis["read"][0]["term"] == "M1*W"
    merged = modelspec.merge(back, hl)
    assert merged.items[4].analysis["read"][0]["term"] == "M*W"


# ---------------------------------------------------------------------------
# 5. 결과 화면 도우미
# ---------------------------------------------------------------------------


def test_output_blocks_and_marks():
    r4 = _run({"type": "process", "model": 4, "x": "xa", "m": ["med"], "y": "yv", "boot": 1000, "seed": 1,
               "total": True, "normal": True, "stand": True})
    assert [b["block"] for b in screens.output_blocks("process", r4)] == [
        "direct", "indirect", "total", "sobel", "standardized"]
    r1 = _run({"type": "process", "model": 1, "x": "xa", "w": "wv", "y": "yv", "center": 1, "moments": True,
               "jn": True})
    assert [b["block"] for b in screens.output_blocks("process", r1)] == ["conditional_effects", "jn"]
    r7 = _run({"type": "process", "model": 7, "x": "xa", "m": ["med"], "w": "wv", "y": "yv", "boot": 1000,
               "seed": 1, "center": 1, "moments": True})
    assert r7["verification"]["status"] == "verified"
    idx = screens.verification_index(r7)
    assert "indirect_boot/ind1.w=mean/boot_llci" in idx and "eq_m1_coefficients/xa/coeff" not in idx
    marks = {m["id"]: m["verification"]["status"] for m in screens.result_marks(r7)}
    assert marks["eq_m1_coefficients"] == "verified" and marks["indirect_boot"] == "unverified"
    tables = [render(r7, s, DisplaySettings()) for s in table_specs("process", r7)]
    tv = {t.title: screens.rendered_verification(r7, t, idx)[0]["status"] for t in tables}
    assert tv["간접효과의 부트스트랩 신뢰구간"] == "unverified" and tv["계수 (결과변수: med)"] == "verified"
    # 결과 전체가 unverified 이면 모든 표가 unverified (이유와 함께)
    assert screens.rendered_verification(r4, tables[0], screens.verification_index(r4))[0]["status"] == "unverified"
    bk = _run({"type": "baron_kenny", "x": "xa", "m": "med", "y": "yv"})
    assert [b["block"] for b in screens.output_blocks("baron_kenny", bk)] == [
        "direct", "sobel", "standardized", "baron_kenny"]


def test_spss_layouts_for_types():
    rel = _run({"type": "reliability", "items": ["xa1", "xa2", "xa3", "xa4"], "reverse": ["xa3"], "scale_name": "xa"})
    reg = _run({"type": "regression", "dv": "yv", "blocks": [["xb"], ["xa"]]})
    pr = _run({"type": "process", "model": 1, "x": "xa", "w": "wv", "y": "yv"})
    assert exporting.has_spss_layout("reliability", rel) and exporting.has_spss_layout("regression", reg)
    assert not exporting.has_spss_layout("process", pr) and exporting.layouts_for("process", {}, pr) == []
    lay = exporting.layouts_for("regression", {"collin": False}, reg)[0]
    assert lay.title == "계수" and len(lay.column_headers) == 5
    tables = [render(reg, s, DisplaySettings()) for s in table_specs("regression", reg)]
    d = exporting.layout_dict(lay, reg, tables)
    first = d["rows"][0]["cells"][0]
    from statcore.result import get_cell
    assert first["value"] == get_cell(reg, "coefficients", ["1", "(constant)"], "b")
    assert any(c["layout_cell"] != "(SPSS 배치에 없음)" for c in d["correspondence"])


# ---------------------------------------------------------------------------
# 6. 전체 보고서
# ---------------------------------------------------------------------------


def test_report_build_and_export():
    mapping = mapping_doc()
    g = graph(7)
    hl = hypotheses_for(g, mapping)
    std = planner.standard_analyses(mapping, SAMPLE_COLUMNS, {})
    plan = planner.build_plan(g, hl, mapping, {"boot": 1000, "project_seed": 5}, standard=std)
    skip = {"S003"}
    res = run_plan(plan, mapping, ids={a["id"] for a in plan.analyses} - skip)
    out = planner.evaluate(plan, hl, res)
    runs = {aid: {"run_id": aid, "status": "done", "stale": aid == "A003", "stale_reasons":
                  ["mapping_changed"] if aid == "A003" else [], "result": r, "request": plan.analysis(aid)["request"]}
            for aid, r in res.items()}
    rep = build_report(plan.to_dict(), runs, evaluation=out, hypotheses=hl)
    assert [s.key for s in rep.sections] == ["sample", "measurement", "descriptives", "hypotheses", "summary"]
    assert rep.notice[0].startswith("A003") and "재실행 필요" in rep.notice[0] and rep.notice[1].startswith("S003")
    assert {m["analysis_id"] for m in rep.missing} == {"S003", "A003"}
    hyp_ids = {it.analysis_id for it in rep.sections[3].items}
    assert hyp_ids == {"A001", "A002"}  # 낡은 A003 은 넣지 않음
    a002 = [it for it in rep.sections[3].items if it.analysis_id == "A002"]
    assert any("따로 추정" in n or "따로" in n for n in a002[0].table.notes)
    assert any("매개효과 판정 기준: 부트스트랩" in n for n in a002[0].table.notes)
    summary = rep.sections[4].items[0].table
    assert [c.header for c in summary.columns] == ["가설", "경로", "판정", "근거 통계", "비고"]
    h4 = next(r for r in summary.rows if r.cells[0].text == "H4")
    assert h4.cells[1].text == "xa → med → yv" and h4.cells[2].text in ("채택", "기각")
    assert "BootLLCI" in h4.cells[3].text
    italic_paras = [p for it in rep.sections[3].items for p in it.paragraphs if p.italic]
    assert italic_paras
    buf = io.BytesIO()
    n = report_to_docx(rep, buf)
    assert n == sum(len(s.items) for s in rep.sections)
    xml = zipfile.ZipFile(io.BytesIO(buf.getvalue())).read("word/document.xml").decode("utf-8")
    assert "<w:i/>" in xml and "&lt;표 1&gt;" in xml and "재실행 필요" in xml
    p = italic_paras[0]
    s0, e0 = p.italic[0]
    assert p.text[s0:e0] in ("t", "F", "p", "r", "B", "β", "R²", "M", "SD", "N", "n", "χ²", "α", "df", "z", "V")
    names = report_to_xlsx(rep, io.BytesIO())
    assert names[0] == "안내" and len(names) == n + 1
    with pytest.raises(ValueError):
        build_report(plan.to_dict(), runs, sections=["nope"])


# ---------------------------------------------------------------------------
# 10·11. dataprep 프로파일, 범주 빈도, 코드 제안
# ---------------------------------------------------------------------------


def _ds(rows, names=("g", "q")):
    data = "\n".join([",".join(names)] + [",".join(r) for r in rows]).encode("utf-8")
    _raw, ds = dataprep.read_csv_bytes(data, "t.csv")
    return ds


def test_profile_and_codes():
    ds = _ds([("30대", "1"), ("20대", "5"), ("30대", "x"), ("40대", ""), ("20대", "9")])
    snap = dataprep.apply(ds, [{"seq": 1, "op": "set_role", "operator": "", "reason": "",
                                "params": {"column": "q", "role": "item"}},
                               {"seq": 2, "op": "set_scale", "operator": "", "reason": "",
                                "params": {"column": "q", "scale_min": 1, "scale_max": 5}},
                               {"seq": 3, "op": "set_role", "operator": "", "reason": "",
                                "params": {"column": "g", "role": "demographic"}}])
    d = snap.dataset
    p = dataprep.column_profile(d, "q")
    assert (p["n"], p["missing"], p["numeric_count"], p["text_count"], p["min"], p["max"]) == (5, 1, 3, 1, 1.0, 9.0)
    assert p["has_text"] and p["out_of_range"] == [{"row_id": 5, "value": 9.0}]
    assert [(f["value"], f["count"], f["out_of_range"]) for f in p["frequencies"]] == [
        (1.0, 1, False), (5.0, 1, False), ("x", 1, False), (9.0, 1, True)]
    c = dataprep.category_frequencies(d, "g", threshold=2)
    assert [(x["value"], x["count"], x["small"]) for x in c["categories"]] == [
        ("30대", 2, False), ("20대", 2, False), ("40대", 1, True)]
    s = dataprep.suggest_codes(d, "g")
    assert s["basis"] == "natural" and [(x["value"], x["code"]) for x in s["suggestion"]] == [
        ("20대", 1), ("30대", 2), ("40대", 3)] and s["applied"] is False
    s2 = dataprep.suggest_codes(_ds([("남자", "1"), ("여자", "2"), ("남자", "3")]), "g")
    assert s2["basis"] == "first_appearance" and [x["value"] for x in s2["suggestion"]] == ["남자", "여자"]
    with pytest.raises(dataprep.DataprepError):
        dataprep.column_profile(d, "nope")
