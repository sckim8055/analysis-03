"""T-36 검증 표시: 등록부(statcore.verified)와 골든 테스트가 서로 맞는지, 골든 밖 호출은 미검증인지."""

from __future__ import annotations

from collections import defaultdict

import numpy as np
import pytest

from golden_cases import golden_cases
from golden_data_process import parse_command, run_data, runs
from golden_runner import assert_valid_result
from statcore import verified
from statcore.context import make_context
from statcore.factor import efa
from statcore.group_tests import independent_t
from statcore.mediation_regression import sobel_from_data
from statcore.normality import explore
from statcore.process import process_model
from statcore.regression import hierarchical_regression
from test_factor import _run as factor_run
from test_process import _toy


def _marked(result: dict) -> set:
    """표·셀 단위 미검증 표시가 붙은 셀 주소."""
    out = set()
    for table in result["tables"]:
        for cell in table["cells"]:
            if "verification" in table or "verification" in cell:
                out.add((table["id"], tuple(cell["row"]), cell["col"]))
    return out


@pytest.fixture(scope="module")
def cases():
    return golden_cases()


def test_every_golden_case_is_verified(cases):
    # 골든 테스트 실행 수 (줄어들면 대조 범위가 준 것): S1·S2 117 + 검증 묶음 S3·S4 의 SPSS 16 + PROCESS 86
    assert len(cases) == 219
    for case in cases:
        assert_valid_result(case.result)
        v = case.result["verification"]
        assert case.result["status"] == "ok", case.case_id
        assert v["level"] == v["status"] == "verified", (case.case_id, v)
        assert v["golden"] and v["basis"], case.case_id


def test_every_registry_entry_has_a_golden_case(cases):
    used = {(c.result["analysis"], tuple(c.result["verification"]["golden"])) for c in cases}
    for entry in verified.REGISTRY:
        assert (entry.analysis, entry.golden) in used, entry


# 같은 갈래의 다른 골든 실행에서 대조한 (표, 열) 이면 이 실행에서 대조하지 않았어도 된다:
# SPSS REGRESSION 은 신택스에 TOL·COLLIN·DURBIN 이 없으면 그 셀을 출력하지 않는데 (S1 REGRESSION 2·3),
# 엔진은 항상 계산하고 그 열은 S1 REGRESSION 1·S2 REGRESSION 1 에서 대조했다.
# T-51: Baron–Kenny 의 수정 R²·(공변량 없는) 표준화 계수는 PROCESS 가 출력하지 않아 S1·S2 에서는 대조하지 못했고
# 검증 묶음 4 의 SPSS REGRESSION (S4 R001·R002) 에서 대조했다. PROCESS 의 조건부 효과 표는 상호작용 p ≥ .10 이면
# 출력되지 않는데 (예: S2 실행 2), 같은 갈래의 다른 실행(S4 D004)에서 출력·대조했다.
CLASS_UNION_ANALYSES = frozenset({"regression.hierarchical", "mediation.baron_kenny"})


def _class_union(analysis: str) -> bool:
    return analysis in CLASS_UNION_ANALYSES or analysis.startswith("process.model")


def test_unmarked_cells_were_compared_and_marked_were_not(cases):
    """표시되지 않은 수치 셀은 그 골든 실행에서 대조한 셀이고 (회귀만: 같은 갈래의 다른 실행에서
    대조한 (표, 열)), 표시된 셀은 그 실행에서 대조하지 않은 셀이다 (등록부가 낡거나 너무 넓지 않음)."""
    by_entry: dict[tuple, set] = defaultdict(set)
    for case in cases:
        key = (case.result["analysis"], tuple(case.result["verification"]["golden"]))
        by_entry[key] |= {(t, col) for t, _row, col in case.compared}
    unmarked_total = marked_total = 0
    for case in cases:
        key = (case.result["analysis"], tuple(case.result["verification"]["golden"]))
        marked = _marked(case.result)
        assert not (marked & case.compared), (case.case_id, sorted(marked & case.compared)[:5])
        for table in case.result["tables"]:
            for cell in table["cells"]:
                addr = (table["id"], tuple(cell["row"]), cell["col"])
                if addr in marked:
                    marked_total += 1
                    continue
                if cell["value"] is None:
                    continue
                unmarked_total += 1
                if addr in case.compared:
                    continue
                assert _class_union(case.result["analysis"]), (case.case_id, addr)
                assert (table["id"], cell["col"]) in by_entry[key], (case.case_id, addr)
        # 대조한 셀은 모두 결과에 있는 수치 셀
        cells = {(t["id"], tuple(c["row"]), c["col"]) for t in case.result["tables"] for c in t["cells"]}
        assert case.compared <= cells, (case.case_id, sorted(case.compared - cells)[:5])
    assert (unmarked_total, marked_total) == (20189, 2119)  # T-51 전: S1·S2 만 (8481, 1040)


def test_regression_tied_eigenvalue_cells_are_the_excluded_cells(cases):
    case = next(c for c in cases if c.case_id == "REGRESSION s1_r2")
    marked = _marked(case.result)
    assert marked == {
        ("collinearity_diagnostics", ("1", dim, term), "variance_proportion")
        for dim in ("1", "2")
        for term in ("(constant)", "cmed")
    }


# ---------------------------------------------------------------------------
# 골든 밖 호출
# ---------------------------------------------------------------------------


def _unverified(result: dict, *needles: str) -> str:
    assert_valid_result(result)
    v = result["verification"]
    assert v["level"] == v["status"] == "unverified", v
    assert not _marked(result)
    for needle in needles:
        assert needle in v["reason"], (needle, v["reason"])
    return v["reason"]


def _process_golden_kwargs(set_name: str, index: int) -> tuple[dict, dict, int]:
    run = next(r for r in runs(set_name) if r["index"] == index)
    data, _group = run_data(set_name, index)
    return parse_command(run["command"]), data, next(iter(data.values())).shape[0]


def test_process_off_golden_options_unverified():
    # 모형 4 conf=90 은 골든(S1 실행 23)이므로 verified, conf=99 는 아님
    kw, data, n = _process_golden_kwargs("s1", 23)
    assert kw["conf"] == 90.0
    assert process_model(make_context(n), data, **kw)["verification"]["status"] == "verified"
    _unverified(process_model(make_context(n), data, **{**kw, "conf": 99.0}), "conf=99.0")
    # conf=90 은 모형 4 에서만 골든에 있다: 모형 1 conf=90 은 미검증
    kw1, data1, n1 = _process_golden_kwargs("s1", 26)
    assert process_model(make_context(n1), data1, **kw1)["verification"]["status"] == "verified"
    _unverified(process_model(make_context(n1), data1, **{**kw1, "conf": 90.0}), "conf=90.0 (골든: 95.0)")
    # 다범주 W + center=1: 골든에는 center=0 (S1 실행 19·20, S2 실행 3) 과 center=2 (S4 D007 등) 뿐
    kw3, data3, n3 = _process_golden_kwargs("s2", 3)
    assert kw3.get("mcw") == 1
    _unverified(process_model(make_context(n3), data3, **{**kw3, "center": 1}), "center=1")
    # 공변량 추가: 모형 4 + 공변량 + total·normal 은 골든(S4 D033)이므로 verified, 거기에 conf=90 이면 미검증
    # (가장 가까운 갈래와의 차이를 이유로)
    kw4, data4, n4 = _process_golden_kwargs("s2", 1)
    assert process_model(make_context(n4), data4, **{**kw4, "cov": ["g3"]})["verification"]["status"] == "verified"
    _unverified(process_model(make_context(n4), data4, **{**kw4, "cov": ["g3"], "conf": 90.0}),
                "conf=90.0 (골든: 95.0)", "S4 D033")
    # contrast=1 (매개변수 2개 모형 4): 골든은 total·normal 과 함께인 조합(S4 D002)뿐 — total·normal 없이는 미검증
    d = _toy()
    assert process_model(make_context(80), d, model=4, y="y", x="x", m=["m1", "m2"], contrast=1, total=1,
                         normal=1)["verification"]["status"] == "verified"
    _unverified(process_model(make_context(80), d, model=4, y="y", x="x", m=["m1", "m2"], contrast=1),
                "normal=0 (골든: 1)", "total=0 (골든: 1)", "S4 D002")


def test_efa_off_golden_unverified():
    # 요인 수 고정은 골든(FACTORS(2)·(3)·(4))이므로 verified
    res, _names, _k = factor_run("s1", 4)
    assert res["verification"]["status"] == "verified"
    items, _kw, _k = __import__("golden_data_factor").factor_items("s1", 4)
    n = len(next(iter(items.values())))
    _unverified(efa(make_context(n), items, n_factors=1), "n_factors=1", "single_factor=True")
    _unverified(efa(make_context(n), items, n_factors=5), "n_factors=5")
    _unverified(efa(make_context(n), items, max_iter=50), "max_iter=50")
    _unverified(efa(make_context(n), items, min_eigenvalue=0.7), "min_eigenvalue=0.7")


def test_t_test_has_no_confidence_option():
    """티켓의 예 't 검정 conf ≠ .95' 는 해당 없음: 엔진에 신뢰수준 옵션이 없고 .95 로 고정이다."""
    import inspect

    assert "conf" not in inspect.signature(independent_t).parameters
    rng = np.random.default_rng(1)
    res = independent_t(make_context(30), rng.normal(size=30), np.repeat([1.0, 2.0], 15), 1, 2)
    assert res["options"]["confidence"] == 0.95
    assert res["verification"]["status"] == "verified"


def test_sobel_first_order_unverified():
    rng = np.random.default_rng(3)
    x = rng.normal(size=50)
    m = 0.5 * x + rng.normal(size=50)
    y = 0.4 * m + rng.normal(size=50)
    assert sobel_from_data(make_context(50), x, m, y)["verification"]["status"] == "verified"
    _unverified(sobel_from_data(make_context(50), x, m, y, order=1), "order=1 (골든: 2)")


def test_regression_low_tolerance_unverified():
    """공차가 .0001 미만(그러나 수치상 특이는 아님)이면 SPSS 는 그 변수를 빼므로 미검증."""
    rng = np.random.default_rng(5)
    a = rng.normal(size=60)
    b = rng.normal(size=60)
    c = a + b + 1e-3 * rng.normal(size=60)  # 공차 약 1e-6
    y = a + rng.normal(size=60)
    res = hierarchical_regression(make_context(60), y, "y", [{"a": a, "b": b}, {"c": c}])
    assert res["status"] == "ok"
    reason = _unverified(res, "공차 .0001 미만", "c ")
    assert "SPSS 22 는 이 변수를 모형에서 빼므로" in reason
    ok = hierarchical_regression(make_context(60), y, "y", [{"a": a, "b": b}])
    assert ok["verification"]["status"] == "verified"


def test_error_results_are_unverified():
    res = explore(make_context(1), [1.0], "x")
    assert res["status"] == "error"
    assert _unverified(res) == verified.REASON_ERROR


def test_unknown_analysis_reason():
    v = verified.classify("no.such", {})
    assert v.status == "unverified" and "골든 대조 기록이 없는 분석" in v.reason


# ---------------------------------------------------------------------------
# 자료에 따라 붙는 표시, 부트스트랩
# ---------------------------------------------------------------------------


def test_lilliefors_band_cell_marked():
    rng = np.random.default_rng(20261129)
    for _ in range(2000):
        res = explore(make_context(20), rng.normal(size=20), "x")
        if any(m["detail"].get("method") == "unverified_0.15_0.2" for m in res["messages"]):
            assert_valid_result(res)
            assert res["verification"]["status"] == "verified"
            cell = next(c for t in res["tables"] if t["id"] == "normality" for c in t["cells"]
                        if c["col"] == "ks_p")
            assert cell["value"] is None
            assert cell["verification"]["status"] == "unverified"
            assert ".15–.2" in cell["verification"]["reason"]
            return
    pytest.fail("구간 안의 표본을 찾지 못함")


def test_bootstrap_tables_marked_statistical_only():
    kw, data, n = _process_golden_kwargs("s2", 1)
    res = process_model(make_context(n), data, **kw, boot=1000, seed=7)
    assert_valid_result(res)
    assert res["verification"]["status"] == "verified"
    tables = {t["id"]: t for t in res["tables"]}
    assert tables["indirect_boot"]["verification"]["reason"] == verified.R_BOOT
    assert "verification" in tables["bootstrap"]
    assert "verification" not in tables["indirect"]  # 점추정은 골든 대조
    # 표 단위로 표시되면 셀에는 따로 붙이지 않는다
    assert all("verification" not in c for c in tables["indirect_boot"]["cells"])
