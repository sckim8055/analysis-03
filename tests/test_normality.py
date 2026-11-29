"""T-26 탐색 기술통계·정규성 검정 테스트 (SPSS 22 EXAMINE 골든 대조, 성질, 오류)."""

from __future__ import annotations

import math

import numpy as np
import pytest
from golden_data_explore import category_label, group_subsets, variables
from golden_runner import (
    assert_golden,
    assert_valid_result,
    compare,
    load_expected,
    uncovered_expected,
)
from scipy import stats
from statcore.context import make_context
from statcore.normality import (
    _DW_C_SMALL_N,
    _LF_TABLE,
    _dw_critical,
    _table_critical,
    explore,
    haverage,
    lilliefors_p,
    trimmed_mean_5,
)
from statcore.result import get_cell

# ---------------------------------------------------------------------------
# 골든
# ---------------------------------------------------------------------------

# 기대 표 '기술통계' 의 (행 끝부분, 열) → 우리 descriptives 열
DESC_MAP = [
    (("평균",), "통계", "mean"),
    (("평균",), "표준 오류", "mean_se"),
    (("평균의 95% 신뢰구간", "하한"), "통계", "mean_ci_low"),
    (("평균의 95% 신뢰구간", "상한"), "통계", "mean_ci_high"),
    (("5% 잘린 평균",), "통계", "trimmed_mean_5"),
    (("중앙값",), "통계", "median"),
    (("분산",), "통계", "variance"),
    (("표준 편차",), "통계", "sd"),
    (("최소값",), "통계", "min"),
    (("최대값",), "통계", "max"),
    (("범위",), "통계", "range"),
    (("사분위수 범위",), "통계", "iqr"),
    (("왜도",), "통계", "skewness"),
    (("왜도",), "표준 오류", "skewness_se"),
    (("첨도",), "통계", "kurtosis"),
    (("첨도",), "표준 오류", "kurtosis_se"),
]
NORM_MAP = [
    (["Kolmogorov-Smirnov", "통계"], "ks_statistic"),
    (["Kolmogorov-Smirnov", "df"], "ks_df"),
    (["Kolmogorov-Smirnov", "유의수준"], "ks_p"),
    (["Shapiro-Wilk", "통계"], "sw_statistic"),
    (["Shapiro-Wilk", "df"], "sw_df"),
    (["Shapiro-Wilk", "유의수준"], "sw_p"),
]
CPS_COLS = [
    ["케이스", "유효함", "N"],
    ["케이스", "유효함", "퍼센트"],
    ["케이스", "결측값", "N"],
    ["케이스", "결측값", "퍼센트"],
    ["케이스", "총계", "N"],
    ["케이스", "총계", "퍼센트"],
]

# EXAMINE 실행: (기대 표 접두어, 변수들, BY 변수 또는 None)
RUNS = {
    "s1": [
        ("explore#1", ("nrm1", "nrm2", "nrm3", "xa"), None),
        ("explore#2", ("nrm1", "nrm2"), "region"),
    ],
    "s2": [
        ("explore#1", ("pv", "qv", "ybv"), None),
        ("explore#2", ("ybv",), "g3"),
    ],
}

# 비교한 셀 수 (mapping 쌍 수): 실행별
COMPARED = {
    ("s1", "explore#1"): 92,
    ("s1", "explore#2"): 184,
    ("s2", "explore#1"): 69,
    ("s2", "explore#2"): 69,
}


def _cps_excluded(prefix: str, exp_rows) -> list:
    """케이스 처리 요약에서 계산하지 않는 셀 (유효 N 만 대조).

    결측값 N·퍼센트, 총계 N·퍼센트, 유효 퍼센트: 제품은 분석 표본에 결측이 없음을 보장하며
    (입력 조건) 엔진은 결측 사례를 받지 않으므로 계산하지 않음.
    """
    table = f"{prefix}/case_processing_summary#1"
    return [
        (table, tuple(row), tuple(col))
        for row in exp_rows
        for col in CPS_COLS
        if col != ["케이스", "유효함", "N"]
    ]


def _run_cases(set_name: str, variables_, by):
    """[(결과, 기대 행 접두어)] — BY 가 있으면 집단마다 부분 배열로 실행."""
    data = variables(set_name)
    out = []
    for var in variables_:
        if by is None:
            x = data[var]
            out.append((explore(make_context(len(x)), x, var), [var]))
        else:
            for value, sub in group_subsets(set_name, var, by):
                ctx = make_context(len(sub), group={"var": by, "value": value})
                out.append((explore(ctx, sub, var), [var, category_label(value)]))
    return out


def _mapping(prefix: str, var: str, exp_row: list) -> list:
    desc = f"{prefix}/descriptives#1"
    norm = f"{prefix}/tests_of_normality#1"
    cps = f"{prefix}/case_processing_summary#1"
    mapping = [
        (("descriptives", [var], ours), (desc, exp_row + list(tail), [col]))
        for tail, col, ours in DESC_MAP
    ]
    mapping += [(("normality", [var], ours), (norm, exp_row, col)) for col, ours in NORM_MAP]
    mapping.append((("descriptives", [var], "n"), (cps, exp_row, ["케이스", "유효함", "N"])))
    return mapping


@pytest.mark.parametrize(
    "set_name, run", [(s, i) for s in RUNS for i in range(len(RUNS[s]))]
)
def test_explore_golden(set_name, run):
    expected = load_expected(set_name)
    prefix, vars_, by = RUNS[set_name][run]
    all_mapping = []
    exp_rows = []
    for result, exp_row in _run_cases(set_name, vars_, by):
        assert_valid_result(result)
        assert result["status"] == "ok"
        mapping = _mapping(prefix, exp_row[0], exp_row)
        assert_golden(result, mapping, expected)
        all_mapping += mapping
        exp_rows.append(exp_row)
    tables = [
        f"{prefix}/descriptives#1",
        f"{prefix}/tests_of_normality#1",
        f"{prefix}/case_processing_summary#1",
    ]
    uncovered = uncovered_expected(expected, tables, all_mapping)
    excluded = _cps_excluded(prefix, exp_rows)
    assert [c for c in uncovered if c not in excluded] == []
    assert sorted(uncovered) == sorted(excluded)  # 제외 목록이 낡지 않았는지
    assert len(all_mapping) == COMPARED[(set_name, prefix)]


def _ks_p_methods() -> list[tuple[str, tuple, str, float]]:
    """모든 골든 KS 유의확률 셀의 (세트, 기대 행, 방법, 기대값)."""
    out = []
    for set_name, runs in RUNS.items():
        expected = load_expected(set_name)
        for prefix, vars_, by in runs:
            norm = f"{prefix}/tests_of_normality#1"
            for result, exp_row in _run_cases(set_name, vars_, by):
                method = next(
                    m["detail"]["method"]
                    for m in result["messages"]
                    if m["code"] == "lilliefors_p_method"
                )
                cell = next(
                    c
                    for t in expected["tables"]
                    if t["id"] == norm
                    for c in t["cells"]
                    if c["row"] == exp_row and c["col"] == ["Kolmogorov-Smirnov", "유의수준"]
                )
                out.append((set_name, tuple(exp_row), method, cell["value"]))
    return out


def test_lilliefors_rule_coverage():
    """규칙의 각 갈래를 골든 셀 몇 개가 확인하는지 고정한다."""
    methods = _ks_p_methods()
    counts: dict[str, int] = {}
    for _s, _row, method, _v in methods:
        counts[method] = counts.get(method, 0) + 1
    assert counts == {
        "dallal_wilkinson": 7,
        "lower_bound_0.2": 10,
        "interpolated_0.10_0.15": 1,
    }
    for _s, _row, method, value in methods:
        if method == "lower_bound_0.2":
            assert value == 0.2  # SPSS 가 저장한 값도 정확히 0.2 ('.200*')


def test_lilliefors_lower_bound_cells_robust_to_n_interpolation():
    """.2 하한 셀은 표 사이 n 의 보간 방식과 무관하다.

    D' 가 D_.20 보다 작다: 1/√n 보간(구현), n 선형 보간, 점근식 0.736/√n 셋 모두에서.
    """
    data = {s: variables(s) for s in RUNS}
    checked = 0
    for set_name, row, method, _v in _ks_p_methods():
        if method != "lower_bound_0.2":
            continue
        x = data[set_name][row[0]]
        if len(row) > 1:
            by = "region" if set_name == "s1" else "g3"
            x = x[data[set_name][by] == float(row[1])]
        res = explore(make_context(len(x)), x, row[0])
        d = get_cell(res, "normality", [row[0]], "ks_statistic")
        n = len(x)
        ds, ns = (d * (n / 100.0) ** 0.49, 100) if n > 100 else (d, n)
        lo = max(r for r in _LF_TABLE if r[0] <= ns)
        hi = min(r for r in _LF_TABLE if r[0] >= ns)
        linear_n = lo[1] if hi[0] == lo[0] else lo[1] + (ns - lo[0]) / (hi[0] - lo[0]) * (
            hi[1] - lo[1]
        )
        candidates = [_table_critical(ns)[0], linear_n, 0.736 / math.sqrt(ns)]
        assert ds < min(candidates), (row, ds, candidates)
        checked += 1
    assert checked == 10


def test_lilliefors_interpolated_cell():
    """S1 EXAMINE nrm1 BY region, region 3 (n = 20): 근사식 .1333, SPSS .13114…"""
    p, method = lilliefors_p(0.17022508660505553, 20)
    assert method == "interpolated_0.10_0.15"
    assert p == pytest.approx(0.13114223865057492, rel=1e-8)
    p_dw = math.exp(
        -7.01256 * 0.17022508660505553**2 * 22.78019
        + 2.99587 * 0.17022508660505553 * math.sqrt(22.78019)
        - 0.122119
        + 0.974598 / math.sqrt(20)
        + 1.67997 / 20
    )
    assert p_dw == pytest.approx(0.1333067254, rel=1e-8)  # 근사식 그대로는 SPSS 와 다름


def test_lilliefors_table_order():
    """모든 n (4…100) 에서 D_.20 < D_.15 < D_.10 이고 p 가 D 에 대해 단조 감소."""
    for n in range(4, 101):
        d20, d15 = _table_critical(n)
        d10 = _dw_critical(n, _DW_C_SMALL_N, 0.1)
        assert d20 < d15 < d10, n
        grid = np.linspace(0.01, 0.6, 400)
        ps = []
        for d in grid:
            p, _m = lilliefors_p(float(d), n)
            ps.append(np.nan if p is None else p)
        ps = np.array(ps)
        ok = ~np.isnan(ps)
        assert np.all(np.diff(ps[ok]) <= 1e-15), n
        assert np.all((ps[ok] >= 0) & (ps[ok] <= 0.2))
    # 경계에서 연속: D = D_.10 이면 .1, D = D_.15 이면 .15
    d20, d15 = _table_critical(20)
    d10 = _dw_critical(20, _DW_C_SMALL_N, 0.1)
    assert lilliefors_p(d15, 20) == (pytest.approx(0.15, abs=1e-15), "interpolated_0.10_0.15")
    assert lilliefors_p(d10 * (1 + 1e-12), 20)[0] == pytest.approx(0.1, rel=1e-9)
    assert lilliefors_p(d20, 20) == (0.2, "lower_bound_0.2")
    p, method = lilliefors_p((d20 + d15) / 2, 20)
    assert p is None and method == "unverified_0.15_0.2"


def test_unverified_band_is_null_cell():
    """D_.20 < D < D_.15 인 자료는 ks_p 가 null (이유 포함)."""
    rng = np.random.default_rng(SEED)
    for _ in range(2000):
        x = rng.normal(size=20)
        res = explore(make_context(20), x, "x")
        method = next(m["detail"]["method"] for m in res["messages"])
        if method == "unverified_0.15_0.2":
            assert_valid_result(res)
            cell = next(
                c for c in res["tables"][1]["cells"] if c["col"] == "ks_p"
            )
            assert cell["value"] is None
            assert cell["reason"] == "lilliefors_p_between_0.15_and_0.2_unverified"
            return
    pytest.fail("구간 안의 표본을 찾지 못함")


# ---------------------------------------------------------------------------
# 성질 (무작위 자료, 고정 시드)
# ---------------------------------------------------------------------------

SEED = 20261129


@pytest.mark.parametrize("a, b", [(3.0, 2.5), (-1.0, 0.5), (10.0, -2.0), (0.0, -1.0)])
def test_ks_invariant_under_affine(a, b):
    rng = np.random.default_rng(SEED)
    for n in (7, 20, 60, 150):
        x = np.round(rng.gamma(2.0, 1.5, size=n), 2)
        base = explore(make_context(n), x, "x")
        trans = explore(make_context(n), a + b * x, "x")
        assert_valid_result(trans)
        d0 = get_cell(base, "normality", ["x"], "ks_statistic")
        d1 = get_cell(trans, "normality", ["x"], "ks_statistic")
        assert d1 == pytest.approx(d0, rel=1e-9, abs=1e-12)
        w0 = get_cell(base, "normality", ["x"], "sw_statistic")
        w1 = get_cell(trans, "normality", ["x"], "sw_statistic")
        assert w1 == pytest.approx(w0, rel=1e-6)


def test_ks_statistic_matches_scipy_kstest_without_ties():
    rng = np.random.default_rng(SEED)
    x = rng.normal(size=50)
    res = explore(make_context(50), x, "x")
    dist = stats.norm(loc=x.mean(), scale=x.std(ddof=1))
    ref = stats.kstest(x, dist.cdf).statistic
    assert get_cell(res, "normality", ["x"], "ks_statistic") == pytest.approx(ref, rel=1e-12)


def test_haverage_and_trimmed_mean_small():
    xs = np.array([1.0, 2.0, 3.0, 4.0])
    # t = 5·0.25 = 1.25 → 1.25, t = 2.5 → 2.5, t = 3.75 → 3.75
    assert haverage(xs, 0.25) == 1.25
    assert haverage(xs, 0.5) == 2.5
    assert haverage(xs, 0.75) == 3.75
    assert haverage(np.array([5.0, 7.0]), 0.25) == 5.0  # t = 0.75 → x[1]
    assert haverage(np.array([5.0, 7.0]), 0.75) == 7.0  # t = 2.25 → x[n]
    # n = 20: g = 1, k1 = 1, k2 = 19 → (0·x2 + Σ x3..x18 + 0·x19) / 18 = x3..x18 평균
    x = np.arange(1.0, 21.0)
    assert trimmed_mean_5(x) == pytest.approx(np.mean(np.arange(3.0, 19.0)), rel=1e-15)
    # 대칭 자료의 잘린 평균 = 평균
    rng = np.random.default_rng(SEED)
    for n in (2, 3, 11, 33, 101):
        h = rng.normal(size=n)
        sym = np.sort(np.concatenate([h, -h]))
        assert trimmed_mean_5(sym) == pytest.approx(0.0, abs=1e-12)


def test_explore_ci_and_descriptives_consistent():
    rng = np.random.default_rng(SEED)
    x = rng.normal(5.0, 2.0, size=37)
    res = explore(make_context(37), x, "x")
    assert_valid_result(res)
    g = lambda col: get_cell(res, "descriptives", ["x"], col)
    assert g("mean") == pytest.approx(x.mean(), rel=1e-14)
    assert g("variance") == pytest.approx(x.var(ddof=1), rel=1e-12)
    assert g("mean_se") == pytest.approx(x.std(ddof=1) / math.sqrt(37), rel=1e-12)
    t = stats.t.ppf(0.975, 36)
    assert g("mean_ci_high") - g("mean") == pytest.approx(t * g("mean_se"), rel=1e-12)
    assert g("mean") - g("mean_ci_low") == pytest.approx(t * g("mean_se"), rel=1e-12)
    assert g("median") == float(np.median(x))  # n 홀수: 가운데 값
    assert g("iqr") == g("q3") - g("q1")
    assert g("range") == g("max") - g("min")


def test_small_n_and_constant():
    res = explore(make_context(2), [1.0, 3.0], "x")
    assert_valid_result(res)
    assert get_cell(res, "descriptives", ["x"], "skewness") is None
    assert get_cell(res, "normality", ["x"], "ks_statistic") is not None
    assert get_cell(res, "normality", ["x"], "ks_p") is None
    assert get_cell(res, "normality", ["x"], "sw_p") is None

    res3 = explore(make_context(3), [1.0, 2.0, 4.0], "x")
    assert_valid_result(res3)
    assert get_cell(res3, "normality", ["x"], "sw_statistic") is not None
    assert get_cell(res3, "normality", ["x"], "ks_p") is None

    resc = explore(make_context(5), [2.0] * 5, "x")
    assert_valid_result(resc)
    assert get_cell(resc, "descriptives", ["x"], "sd") == 0.0
    assert get_cell(resc, "descriptives", ["x"], "trimmed_mean_5") == 2.0
    for col in ("ks_statistic", "ks_p", "sw_statistic", "sw_p"):
        assert get_cell(resc, "normality", ["x"], col) is None
    assert get_cell(resc, "descriptives", ["x"], "kurtosis") is None


def test_deterministic_and_inputs_not_modified():
    from statcore.serialize import to_bytes

    x = variables("s2")["ybv"]
    x0 = x.copy()
    ctx = make_context(len(x))
    assert to_bytes(explore(ctx, x, "ybv")) == to_bytes(explore(ctx, x, "ybv"))
    np.testing.assert_array_equal(x, x0)
    # 정렬 순서와 무관
    rng = np.random.default_rng(SEED)
    perm = rng.permutation(len(x))
    assert to_bytes(explore(ctx, x[perm], "ybv")) == to_bytes(explore(ctx, x, "ybv"))


def test_compare_detects_wrong_value():
    """골든 대조가 실제로 값을 보는지: 다른 변수 결과를 넣으면 어긋나야 한다."""
    expected = load_expected("s2")
    data = variables("s2")
    res = explore(make_context(60), data["qv"], "pv")  # 이름만 pv
    assert compare(res, _mapping("explore#1", "pv", ["pv"]), expected)


# ---------------------------------------------------------------------------
# 오류
# ---------------------------------------------------------------------------


def _assert_error(result: dict, code: str) -> None:
    assert_valid_result(result)
    assert result["status"] == "error"
    assert result["tables"] == []
    assert [m["code"] for m in result["messages"] if m["level"] == "error"] == [code]


def test_explore_errors():
    _assert_error(explore(make_context(3), [1.0, np.nan, 2.0], "x"), "missing_values")
    _assert_error(explore(make_context(3), [1.0, np.inf, 2.0], "x"), "non_finite")
    _assert_error(explore(make_context(4), [1.0, 2.0, 3.0], "x"), "n_mismatch")
    _assert_error(explore(make_context(3), [1.0, 2.0, 3.0], "x.y"), "invalid_name")
    _assert_error(explore(make_context(3), [1.0, 2.0, 3.0], ""), "invalid_name")
    _assert_error(explore(make_context(1), [1.0], "x"), "too_few_cases")
    _assert_error(explore(make_context(0), [], "x"), "too_few_cases")
    _assert_error(explore(make_context(2), [[1.0, 2.0]], "x"), "not_1d")
