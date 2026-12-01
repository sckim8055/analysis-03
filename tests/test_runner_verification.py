"""T-39 runner 검증 표시: statcore 의 verification·표·셀 표시와 계산 환경이 runner 를 지나도 그대로 남고,
runner 가 직접 계산하거나 바꾼 것(결측 사례 빼기, 두 집단 밖 사례 빼기, 결측 문항이 있는 척도 점수,
쌍별 상관, 셀 빼기, 조절 항 중심화)은 골든으로 확인된 경우에만 verified 로 남는다.

골든 케이스 전체에 대한 "표시 없는 수치 셀 ⊆ 대조한 셀, statcore 표시가 모두 남음" 은
tests/test_runner_golden.py 의 ``check_verification`` 이 케이스마다 확인한다.
"""

from __future__ import annotations

import copy

import pytest

from golden_runner import assert_valid_result
from runner import execute
from runner.compose import Part, Plan, build
from runner.execute import (
    MODERATION_GROUP_VERIFIED,
    MODERATION_VERIFIED,
    OMITTED_VERIFIED,
    R_MODERATION_GROUP,
    R_PAIRWISE,
)
from runner_fixtures import SCORES, golden_sample
from statcore import verified as registry
from statcore.context import make_context
from statcore.descriptives import frequencies
from statcore.environment import environment
from statcore.result import ResultBuilder
from statcore.serialize import result_hash
from test_runner_execute import SAMPLE, SC, NanSample
from test_runner_golden import S1_PROCESS, marked_cells

BOOT_TABLES = ("indirect_boot", "index_modmed_boot", "contrasts_boot", "standardized_boot", "bootstrap")


def _run(request, sample=SAMPLE, scores=SC, group=None) -> dict:
    analysis = {"id": "a1", "request": request}
    if group is not None:
        analysis["group"] = group
    res = execute(sample, scores, analysis)
    assert_valid_result(res)
    assert res["status"] == "ok", res["messages"]
    return res


def _golden(request, group=None) -> dict:
    return _run(request, golden_sample("s1"), SCORES["s1"], group)


def _verified(res: dict) -> dict:
    v = res["verification"]
    assert v["level"] == v["status"] == "verified", v
    assert v["golden"] and v["basis"]
    return v


def _unverified(res: dict, *needles: str) -> str:
    v = res["verification"]
    assert v["level"] == v["status"] == "unverified", v
    assert v["golden"] == [] and "basis" not in v
    assert not marked_cells(res)  # 형식 v1: 표·셀 표시는 verified 결과에만
    for needle in needles:
        assert needle in v["reason"], (needle, v["reason"])
    return v["reason"]


# ---------------------------------------------------------------------------
# PROCESS 부트스트랩
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("index", [1, 2, 7, 9])
def test_process_bootstrap_tables_marked_after_runner(index):
    req = {**S1_PROCESS[index - 1], "boot": 1000}
    assert req["boot"] > 0
    res = _golden(req)
    _verified(res)
    tables = {t["id"]: t for t in res["tables"]}
    present = [t for t in BOOT_TABLES if t in tables]
    assert "indirect_boot" in present and "bootstrap" in present
    for tid in present:
        mark = tables[tid]["verification"]
        assert mark["status"] == "unverified"
        assert mark["reason"] == dict(registry.PROCESS_BOOT_UNVERIFIED)[f"{tid}/*/*"]
    assert "verification" not in tables["indirect"]  # 점추정은 골든 대조


def test_all_five_bootstrap_tables_are_unverified():
    """다섯 부트스트랩 표 모두: 골든 갈래이면 표 단위 표시, 골든 밖이면 결과 전체가 미검증.

    T-51: 매개변수 2개 모형 4 + contrast=1 은 total·normal 과 함께일 때 골든(S4 D002)이 되었다 — 대비 부트스트랩
    표도 표 단위 표시로 확인하고, total·normal 없는 contrast=1 은 여전히 골든 밖."""
    seen = set()
    for index in (1, 7):
        res = _golden({**S1_PROCESS[index - 1], "boot": 1000})
        _verified(res)
        for t in res["tables"]:
            if t["id"] in BOOT_TABLES:
                assert t["verification"]["status"] == "unverified"
                seen.add(t["id"])
    res = _golden({"type": "process", "y": "yv", "x": "xa", "m": ["med", "wv"], "model": 4, "contrast": 1,
                   "total": True, "normal": True, "boot": 1000, "seed": 1})
    _verified(res)
    for t in res["tables"]:
        if t["id"] in BOOT_TABLES:
            assert t["verification"]["status"] == "unverified"
            seen.add(t["id"])
    res = _golden({"type": "process", "y": "yv", "x": "xa", "m": ["med", "wv"], "model": 4, "contrast": 1,
                   "total": False, "normal": False, "boot": 1000, "seed": 1})
    _unverified(res, "normal=0 (골든: 1)", "total=0 (골든: 1)")
    assert {"indirect_boot", "contrasts_boot", "bootstrap"} <= {t["id"] for t in res["tables"]}
    assert seen == set(BOOT_TABLES)


# ---------------------------------------------------------------------------
# 여러 부분을 합친 결과
# ---------------------------------------------------------------------------
def test_parts_mixing_verified_and_unverified():
    # gender 는 정수 값(골든 갈래), 척도 점수 xa 는 정수가 아닌 값 → statcore 가 미검증
    res = _golden({"type": "frequencies", "variables": ["gender", "xa"]})
    # 부분마다 따로 부르면 gender 는 verified, xa 는 unverified (statcore 의 이유가 그대로 옮겨짐)
    assert _verified(_golden({"type": "frequencies", "variables": ["gender"]}))
    part_reason = _unverified(_golden({"type": "frequencies", "variables": ["xa"]}))
    xa = golden_sample("s1").column("xa1") + 0.5
    assert frequencies(make_context(320), "xa", xa)["verification"]["reason"] == part_reason  # statcore 이유
    reason = _unverified(res, "부분 결과 1/2개가 미검증", f'p2 {{"variable": "xa"}}: {part_reason}')
    assert "p1 " not in reason


def test_merge_of_verified_parts_dedups_golden_and_basis_and_keeps_marks():
    res = _golden({"type": "baron_kenny", "x": "xa", "m": "med", "y": "yv", "cov": ["xb", "xc"]})
    v = _verified(res)
    # 두 부분 (baron_kenny, sobel) 의 golden 을 중복 없이 이음 (S1 PROCESS 1 은 양쪽에 있음)
    assert v["golden"] == ["S1 PROCESS 1", "S4 R002"]
    bk = next(e for e in registry.REGISTRY
              if e.analysis == "mediation.baron_kenny" and e.feature_dict() == {"covariates": True})
    sob = next(e for e in registry.REGISTRY
               if e.analysis == "mediation.sobel" and e.feature_dict()["input"] == "data"
               and e.feature_dict()["covariates"])
    assert v["basis"] == f"{bk.basis}; {sob.basis}"
    tables = {t["id"]: t for t in res["tables"]}
    assert tables["judgment"]["verification"]["reason"] == registry.R_RULE
    assert all("verification" in c or "verification" in tables["judgment"] for c in tables["judgment"]["cells"])
    # 수정 R² 는 T-51 에서 SPSS REGRESSION (S4 R002) 과 대조되어 더는 표시하지 않는다
    adj = [c for c in tables["model_summary"]["cells"] if c["col"] == "adj_r2"]
    assert adj and all("verification" not in c for c in adj)


def _toy_result(name: str, *, verified: bool, table_mark: str | None = None, cell_mark: str | None = None,
                env: dict | None = None) -> dict:
    b = ResultBuilder("toy", {"version": "t", "lock_hash": ""}, make_context(3)["inputs"], {"v": name})
    b.add_cell("stats", [name], "mean", 1.5, "estimate")
    b.add_cell("stats", [name], "sd", 0.5, "estimate")
    b.add_cell("other", [name], "n", 3, "n")
    if verified:
        b.set_verification("verified", [f"G {name}"], basis=f"근거 {name}")
    else:
        b.set_verification("unverified", [], reason=f"이유 {name}")
    res = b.build()
    tables = {t["id"]: t for t in res["tables"]}
    if table_mark:
        tables["other"]["verification"] = {"status": "unverified", "reason": table_mark}
    if cell_mark:
        tables["stats"]["cells"][0]["verification"] = {"status": "unverified", "reason": cell_mark}
    if env is not None:
        res["engine"]["environment"] = env
    assert_valid_result(res)
    return res


def _compose(mode, results, **plan_kw) -> dict:
    plan = Plan(mode, [Part(r, {"variable": r["options"]["v"]}) for r in results], **plan_kw)
    res = build(plan, {"version": "t", "lock_hash": ""}, make_context(3)["inputs"], {"analysis_id": "x"})
    assert_valid_result(res)
    return res


def test_parts_marks_follow_the_prefixed_tables():
    a = _toy_result("a", verified=True, table_mark="표 이유 a")
    b = _toy_result("b", verified=True, cell_mark="셀 이유 b")
    res = _compose("parts", [a, b])
    v = _verified(res)
    assert v["golden"] == ["G a", "G b"] and v["basis"] == "근거 a; 근거 b"
    tables = {t["id"]: t for t in res["tables"]}
    assert tables["p1_other"]["verification"] == {"status": "unverified", "reason": "표 이유 a"}
    assert "verification" not in tables["p2_other"]
    assert tables["p2_stats"]["cells"][0]["verification"] == {"status": "unverified", "reason": "셀 이유 b"}
    assert marked_cells(res) == {("p1_other", ("a",), "n"), ("p2_stats", ("b",), "mean")}


def test_merge_with_table_mark_on_one_part_marks_only_that_parts_cells():
    a = _toy_result("a", verified=True, table_mark="표 이유 a")
    b = _toy_result("b", verified=True)
    res = _compose("merge", [a, b])
    tables = {t["id"]: t for t in res["tables"]}
    assert "verification" not in tables["other"]
    assert marked_cells(res) == {("other", ("a",), "n")}
    # 같은 표 표시가 모든 부분에 있으면 표 단위 그대로
    res = _compose("merge", [a, _toy_result("b", verified=True, table_mark="표 이유 a")])
    assert {t["id"]: t for t in res["tables"]}["other"]["verification"]["reason"] == "표 이유 a"


def test_single_part_verification_dict_passes_through_whole():
    a = _toy_result("a", verified=True, cell_mark="셀 이유 a")
    res = _compose("single", [a])
    assert res["verification"] == a["verification"]
    assert marked_cells(res) == marked_cells(a)
    u = _toy_result("u", verified=False)
    assert _compose("single", [u])["verification"] == u["verification"]


def test_unverified_part_makes_merge_unverified_and_drops_marks():
    a = _toy_result("a", verified=True, table_mark="표 이유 a")
    u = _toy_result("u", verified=False)
    res = _compose("merge", [a, u])
    reason = _unverified(res, "부분 결과 1/2개가 미검증", '호출 2 {"variable": "u"}: 이유 u')
    assert "호출 1" not in reason


def test_runner_plan_marks():
    a = _toy_result("a", verified=True)
    b = _toy_result("b", verified=True)
    # 부분 하나만 runner 처리가 골든 밖
    res = _compose("parts", [a, b], unverified=[(2, "runner 처리 X")])
    _unverified(res, 'p2 {"variable": "b"}: runner 처리가 골든과 대조되지 않음: runner 처리 X', "엔진 판정은 verified — 근거 b")
    # 전체에 해당
    res = _compose("parts", [a, b], unverified=[(None, "runner 처리 Y")])
    _unverified(res, "runner 처리 Y", "엔진 판정은 verified — 근거 a; 근거 b")
    # 골든으로 확인된 runner 처리는 basis 에 덧붙음
    res = _compose("single", [a], basis=["runner 근거 Z"])
    assert _verified(res)["basis"] == "근거 a; runner 근거 Z"


# ---------------------------------------------------------------------------
# runner 가 계산하거나 바꾼 것
# ---------------------------------------------------------------------------
def test_cases_outside_two_groups_unverified():
    _verified(_run({"type": "ttest_independent", "group": "gender", "values": [1, 2], "variables": ["s1", "x"]}))
    res = _run({"type": "ttest_independent", "group": "grp3", "values": [1, 2], "variables": ["s1", "x"]})
    reason = _unverified(res, "부분 결과 2/2개가 미검증", "두 집단 코드 밖의 사례", "GROUPS=grp3(1 2)",
                         "엔진 판정은 verified")
    assert 'p1 {"variable": "s1"}' in reason and 'p2 {"variable": "x"}' in reason


def test_missing_cases_dropped_by_runner_unverified():
    nan = NanSample(SAMPLE, {"x": [0, 5]})
    res = _run({"type": "descriptives", "variables": ["s1", "x"]}, sample=nan)
    reason = _unverified(res, "부분 결과 1/2개가 미검증", '호출 2 {"variable": "x"}', "결측 사례를 runner 가 뺌",
                         "2사례")
    assert "호출 1" not in reason
    _unverified(_run({"type": "regression", "dv": "s2", "blocks": [["s1"], ["x"]]}, sample=nan),
                "결측 사례를 runner 가 뺌 (규칙 listwise")


def test_score_with_missing_items_unverified():
    _verified(_run({"type": "descriptives", "variables": ["s1"]}))
    nan = NanSample(SAMPLE, {"q1": [0, 1, 2]})
    res = _run({"type": "descriptives", "variables": ["s1"]}, sample=nan)
    _unverified(res, "척도 점수 s1", "행 3개", "SPSS MEAN", "엔진 판정은 verified")
    # 점수를 쓰지 않는 분석은 영향 없음
    _verified(_run({"type": "descriptives", "variables": ["s2"]}, sample=nan))


def test_pairwise_correlations_unverified():
    _verified(_run({"type": "correlations", "variables": ["s1", "s2", "x"]}))
    res = _run({"type": "correlations", "variables": ["s1", "s2", "x"]}, sample=NanSample(SAMPLE, {"x": [3]}))
    _unverified(res, R_PAIRWISE)


def test_omitted_cells_registered_by_golden_coverage():
    base = {"type": "regression", "dv": "s2", "blocks": [["s1"], ["x"]]}
    full = _verified(_run(base))
    assert not any(text in full["basis"] for text in OMITTED_VERIFIED.values())
    for (collin, durbin), text in OMITTED_VERIFIED.items():
        v = _verified(_run({**base, "collin": collin, "durbin": durbin}))
        assert v["basis"] == f"{full['basis']}; {text}"
    _unverified(_run({**base, "collin": False, "durbin": True}), "collin=False, durbin=True 은 골든 REGRESSION 에 없음")


def test_moderation_centering_registered_by_golden_coverage():
    req = {"type": "moderated_regression", "dv": "s2", "x": "s1", "w": "x"}
    v = _verified(_run(req))
    assert MODERATION_VERIFIED[("center", "center")] in v["basis"]
    v = _verified(_run({**req, "w": "gender", "w_transform": {"subtract": 1}}))
    assert MODERATION_VERIFIED[("center", "subtract")] in v["basis"]
    _unverified(_run({**req, "x_transform": "none"}), "x none, w center")
    _unverified(_run({**req, "w_transform": "none"}), "x center, w none")
    # 집단 선택 뒤의 평균중심화: (center, center) 는 골든 S3 C10·C11 로 확인 (T-51), 그 밖은 미검증
    v = _verified(_run(req, group={"variable": "grp3", "value": 2}))
    assert MODERATION_GROUP_VERIFIED[("center", "center")] in v["basis"]
    _unverified(_run({**req, "w": "gender", "w_transform": {"subtract": 1}}, group={"variable": "grp3", "value": 2}),
                R_MODERATION_GROUP.format(x="center", w="subtract"))
    # 중심화가 없으면 집단 선택만으로는 미검증으로 보지 않는다 (SELECT IF 뒤 같은 계산)
    group_reason = R_MODERATION_GROUP.format(x="subtract", w="subtract")
    assert group_reason not in _run({**req, "x_transform": {"subtract": 3}, "w_transform": {"subtract": 0}},
                                    group={"variable": "grp3", "value": 2})["verification"]["reason"]


# ---------------------------------------------------------------------------
# 계산 환경과 내용 해시
# ---------------------------------------------------------------------------
def test_environment_passes_through_and_is_not_hashed():
    fake = {"python": "0.0", "numpy": "0.0", "scipy": "0.0", "platform": "test machine"}
    a = _toy_result("a", verified=True, env=fake)
    b = _toy_result("b", verified=True, env=fake)
    for mode, parts in (("single", [a]), ("merge", [a, b]), ("parts", [a, b])):
        assert _compose(mode, parts)["engine"]["environment"] == fake
    with pytest.raises(AssertionError, match="engine 추가 키"):
        _compose("parts", [a, _toy_result("b", verified=True)])

    res = _golden({**S1_PROCESS[23]})  # PROCESS 실행 24 (부트스트랩 없음)
    assert res["engine"]["environment"] == environment()
    other = copy.deepcopy(res)
    other["engine"]["environment"] = fake
    assert_valid_result(other)
    assert result_hash(other) == result_hash(res)
    del other["engine"]["environment"]
    assert result_hash(other) == result_hash(res)


def test_error_results_keep_environment():
    res = execute(SAMPLE, SC, {"id": "e", "request": {"type": "crosstabs", "rows": ["gender"],
                                                      "columns": ["grp3", "x"]}})
    assert_valid_result(res)
    assert res["status"] == "error"
    assert res["engine"]["environment"] == environment()
    _unverified(res, registry.REASON_ERROR)
