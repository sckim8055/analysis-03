"""T-08 집단 차이 검정 테스트 (독립표본 t, 대응표본 t, 일원분산분석: SPSS 22 골든 대조, 성질, 오류)."""

from __future__ import annotations

import json

import numpy as np
import pytest

from golden_data_group import INDEPENDENT, ONEWAY, PAIRED, group_data, spss_code
from golden_runner import (
    assert_golden,
    assert_valid_result,
    load_expected,
    uncovered_expected,
)
from statcore.context import make_context
from statcore.group_tests import independent_t, oneway_anova, paired_t
from statcore.result import get_cell


def _table_ids(expected: dict, prefix: str) -> set[str]:
    return {t["id"] for t in expected["tables"] if t["id"].startswith(prefix + "/")}


# ---------------------------------------------------------------------------
# 골든: 독립표본 t 검정
# ---------------------------------------------------------------------------

IND_T_COLS = {
    "t": ["평균 등식에 대한 T 검정", "t"],
    "df": ["평균 등식에 대한 T 검정", "df"],
    "p": ["평균 등식에 대한 T 검정", "유의수준(양쪽)"],
    "mean_difference": ["평균 등식에 대한 T 검정", "평균 차이"],
    "se_difference": ["평균 등식에 대한 T 검정", "표준 오류 편차"],
    "ci_low": ["평균 등식에 대한 T 검정", "차이의 95% 신뢰구간", "하한"],
    "ci_high": ["평균 등식에 대한 T 검정", "차이의 95% 신뢰구간", "상한"],
}
IND_T_ROWS = {"equal_variances": "등분산을 가정함", "welch": "등분산을 가정하지 않음"}
GROUP_STAT_COLS = {"n": ["N"], "mean": ["평균"], "sd": ["표준 편차"], "se": ["표준 오차 평균"]}
IND_COMPARED = {"s1": 72, "s2": 72}


def _independent_mapping(prefix: str, var: str, codes) -> list:
    gs = f"{prefix}/group_statistics#1"
    ist = f"{prefix}/independent_samples_test#1"
    mapping = []
    for code in codes:
        label = str(code)
        for col, exp_col in GROUP_STAT_COLS.items():
            mapping.append(
                (("group_statistics", [label], col), (gs, [var, spss_code(label)], exp_col))
            )
    lev_row = [var, IND_T_ROWS["equal_variances"]]
    mapping += [
        (("levene", ["mean_based"], "statistic"), (ist, lev_row, ["Levene의 등분산 검정", "F"])),
        (("levene", ["mean_based"], "p"), (ist, lev_row, ["Levene의 등분산 검정", "유의수준"])),
    ]
    for row, exp_row in IND_T_ROWS.items():
        for col, exp_col in IND_T_COLS.items():
            mapping.append((("t_test", [row], col), (ist, [var, exp_row], exp_col)))
    return mapping


@pytest.mark.parametrize("set_name", ["s1", "s2"])
def test_independent_t_golden(set_name):
    spec = INDEPENDENT[set_name]
    expected = load_expected(set_name)
    data = group_data(set_name)
    prefix = spec["table"]
    targeted = [f"{prefix}/group_statistics#1", f"{prefix}/independent_samples_test#1"]
    assert _table_ids(expected, prefix) == set(targeted)  # 이 명령의 표는 모두 대상
    all_mapping = []
    a, b = spec["codes"]
    for var in spec["vars"]:
        y, g = data[var], data[spec["group"]]
        result = independent_t(make_context(len(y)), y, g, a, b)
        assert_valid_result(result)
        assert result["status"] == "ok"
        mapping = _independent_mapping(prefix, var, spec["codes"])
        assert_golden(result, mapping, expected)
        all_mapping += mapping
        # 선택 규칙: Levene p < .05 이면 Welch
        lev_p = get_cell(result, "levene", ["mean_based"], "p")
        assert get_cell(result, "choice", ["default"], "use_welch") == (1 if lev_p < 0.05 else 0)
    assert uncovered_expected(expected, targeted, all_mapping) == []
    assert len(all_mapping) == IND_COMPARED[set_name]


# ---------------------------------------------------------------------------
# 골든: 대응표본 t 검정
# ---------------------------------------------------------------------------

PAIRED_TEST_COLS = {
    "mean": ["대응 차이", "평균"],
    "sd": ["대응 차이", "표준 편차"],
    "se": ["대응 차이", "표준 오차 평균"],
    "ci_low": ["대응 차이", "차이의 95% 신뢰구간", "하한"],
    "ci_high": ["대응 차이", "차이의 95% 신뢰구간", "상한"],
    "t": ["t"],
    "df": ["df"],
    "p": ["유의수준(양쪽)"],
}
PAIRED_COMPARED = 19


def test_paired_t_golden():
    spec = PAIRED["s2"]
    expected = load_expected("s2")
    data = group_data("s2")
    prefix = spec["table"]
    ps = f"{prefix}/paired_samples_statistics#1"
    pc = f"{prefix}/paired_samples_correlations#1"
    pt = f"{prefix}/paired_samples_test#1"
    targeted = [ps, pc, pt]
    assert _table_ids(expected, prefix) == set(targeted)
    a, b = spec["a"], spec["b"]
    result = paired_t(make_context(len(data[a])), data[a], data[b])
    assert_valid_result(result)
    assert result["status"] == "ok"
    mapping = []
    for ours, name in (("a", a), ("b", b)):
        for col, exp_col in GROUP_STAT_COLS.items():
            mapping.append((("paired_statistics", [ours], col), (ps, ["쌍 1", name], exp_col)))
    corr_row = ["쌍 1", f"{a} & {b}"]
    mapping += [
        (("paired_correlation", ["a", "b"], "n"), (pc, corr_row, ["N"])),
        (("paired_correlation", ["a", "b"], "r"), (pc, corr_row, ["상관"])),
        (("paired_correlation", ["a", "b"], "p"), (pc, corr_row, ["유의수준"])),
    ]
    for col, exp_col in PAIRED_TEST_COLS.items():
        mapping.append((("paired_test", ["difference"], col), (pt, ["쌍 1", f"{a} - {b}"], exp_col)))
    assert_golden(result, mapping, expected)
    assert uncovered_expected(expected, targeted, mapping) == []
    assert len(mapping) == PAIRED_COMPARED


# ---------------------------------------------------------------------------
# 골든: 일원분산분석
# ---------------------------------------------------------------------------

DESC_COLS = {
    "n": ["N"],
    "mean": ["평균"],
    "sd": ["표준 편차"],
    "se": ["표준 오차"],
    "ci_low": ["평균의 95% 신뢰구간", "하한"],
    "ci_high": ["평균의 95% 신뢰구간", "상한"],
    "min": ["최소값"],
    "max": ["최대값"],
}
LEVENE_COLS = {"statistic": ["Levene 통계"], "df1": ["df1"], "df2": ["df2"], "p": ["유의수준"]}
ANOVA_CELLS = [
    ("between", "그룹 사이", {"ss": "제곱합", "df": "df", "ms": "평균 제곱", "f": "F", "p": "유의수준"}),
    ("within", "그룹 내", {"ss": "제곱합", "df": "df", "ms": "평균 제곱"}),
    ("total", "총계", {"ss": "제곱합", "df": "df"}),
]
WELCH_COLS = {"statistic": ["통계"], "df1": ["df1"], "df2": ["df2"], "p": ["유의수준"]}
POSTHOC_COLS = {
    "difference": ["평균 차이(I-J)"],
    "se": ["표준 오차"],
    "p": ["유의수준"],
    "ci_low": ["95% 신뢰구간", "하한"],
    "ci_high": ["95% 신뢰구간", "상한"],
}
POSTHOC_METHODS = {"scheffe": "Scheffe", "games_howell": "Games-Howell"}

# 승인된 예외 (Fable 검토): Games-Howell 의 p 와 95% 신뢰구간 경계는 상대 허용오차 1e-5 로 비교한다.
# SPSS 와 SciPy(scipy.stats.studentized_range) 가 스튜던트화 범위 분포를 서로 다른 방법으로
# 수치적분하기 때문이다 (관측 오차 약 1e-6). 평균 차이와 표준오차는 기본 허용오차로 비교한다.
GH_REL_TOL = 1e-5
GH_LOOSE_COLS = ("p", "ci_low", "ci_high")

# 대상이 아닌 표와 이유
ONEWAY_NOT_TARGETED_REASON = (
    "동질적 부분집합(Scheffé) 표는 이 티켓의 필수 범위가 아니어서 계산하지 않음 "
    "(집단 크기가 다를 때 SPSS 가 쓰는 조화평균 표본크기와 부분집합 구성 규칙을 재현하지 않았음)"
)

# 비교한 셀 수 (strict mapping, Games-Howell 예외 mapping)
ONEWAY_COMPARED = {
    ("s1", "oneway#1"): (426, 108),
    ("s1", "oneway#2"): (276, 54),
    ("s2", "oneway#1"): (276, 54),
}


def _oneway_mapping(prefix: str, var: str, labels) -> tuple[list, list]:
    """(기본 허용오차 mapping, Games-Howell p·CI mapping)."""
    desc = f"{prefix}/descriptives#1"
    lev = f"{prefix}/test_of_homogeneity_of_variances#1"
    anova = f"{prefix}/anova#1"
    welch = f"{prefix}/robust_tests_of_equality_of_means#1"
    mc = f"{prefix}/multiple_comparisons#1"
    strict, loose = [], []
    for label in list(labels) + ["total"]:
        exp_label = "총계" if label == "total" else spss_code(label)
        for col, exp_col in DESC_COLS.items():
            strict.append((("descriptives", [label], col), (desc, [var, exp_label], exp_col)))
    for col, exp_col in LEVENE_COLS.items():
        strict.append((("levene", ["mean_based"], col), (lev, [var], exp_col)))
    for row, exp_row, cols in ANOVA_CELLS:
        for col, exp_col in cols.items():
            strict.append((("anova", [row], col), (anova, [var, exp_row], [exp_col])))
    for col, exp_col in WELCH_COLS.items():
        strict.append((("welch", ["welch"], col), (welch, [var, "Welch"], exp_col)))
    for table, method in POSTHOC_METHODS.items():
        for i in labels:
            for j in labels:
                if i == j:
                    continue
                exp_row = [var, method, spss_code(i), spss_code(j)]
                for col, exp_col in POSTHOC_COLS.items():
                    pair = ((table, [i, j], col), (mc, exp_row, exp_col))
                    if table == "games_howell" and col in GH_LOOSE_COLS:
                        loose.append(pair)
                    else:
                        strict.append(pair)
    return strict, loose


ONEWAY_CASES = [
    (set_name, i) for set_name, specs in ONEWAY.items() for i in range(len(specs))
]


@pytest.mark.parametrize("set_name,index", ONEWAY_CASES)
def test_oneway_golden(set_name, index):
    spec = ONEWAY[set_name][index]
    expected = load_expected(set_name)
    data = group_data(set_name)
    prefix = spec["table"]
    targeted = [
        f"{prefix}/descriptives#1",
        f"{prefix}/test_of_homogeneity_of_variances#1",
        f"{prefix}/anova#1",
        f"{prefix}/robust_tests_of_equality_of_means#1",
        f"{prefix}/multiple_comparisons#1",
    ]
    not_targeted = {
        f"{prefix}/homogeneous_subsets#{i}": ONEWAY_NOT_TARGETED_REASON
        for i in range(1, len(spec["vars"]) + 1)
    }
    # 이 명령의 표는 모두 대상이거나, 대상이 아님을 이유와 함께 명시한 것이다.
    assert _table_ids(expected, prefix) == set(targeted) | set(not_targeted)
    strict_all, loose_all = [], []
    g = data[spec["group"]]
    labels = [str(int(c)) for c in np.unique(g)]
    for var in spec["vars"]:
        y = data[var]
        result = oneway_anova(make_context(len(y)), y, g)
        assert_valid_result(result)
        assert result["status"] == "ok"
        strict, loose = _oneway_mapping(prefix, var, labels)
        assert_golden(result, strict, expected)
        assert_golden(result, loose, expected, rel_tol=GH_REL_TOL)
        strict_all += strict
        loose_all += loose
        lev_p = get_cell(result, "levene", ["mean_based"], "p")
        flag = 1 if lev_p < 0.05 else 0
        assert get_cell(result, "choice", ["default"], "use_games_howell") == flag
        assert get_cell(result, "choice", ["default"], "use_welch_f") == flag
    assert uncovered_expected(expected, targeted, strict_all + loose_all) == []
    assert (len(strict_all), len(loose_all)) == ONEWAY_COMPARED[(set_name, prefix)]


# ---------------------------------------------------------------------------
# 성질 (무작위 자료, 고정 시드)
# ---------------------------------------------------------------------------

SEED = 20261129


def _cell(result, table, row, col):
    return get_cell(result, table, row, col)


def test_independent_swap_flips_sign():
    rng = np.random.default_rng(SEED)
    y = rng.normal(3.0, 1.0, size=57)
    g = np.where(rng.random(57) < 0.4, 1.0, 2.0)
    ctx = make_context(57)
    r12 = independent_t(ctx, y, g, 1, 2)
    r21 = independent_t(ctx, y, g, 2, 1)
    assert_valid_result(r12)
    assert_valid_result(r21)
    for row in ("equal_variances", "welch"):
        for col in ("t", "mean_difference"):
            assert _cell(r12, "t_test", [row], col) == -_cell(r21, "t_test", [row], col)
        for col in ("df", "p", "se_difference"):
            assert _cell(r12, "t_test", [row], col) == pytest.approx(
                _cell(r21, "t_test", [row], col), rel=1e-12
            )
        assert _cell(r12, "t_test", [row], "ci_low") == pytest.approx(
            -_cell(r21, "t_test", [row], "ci_high"), rel=1e-12
        )


def test_welch_equals_pooled_when_n_and_variance_equal():
    rng = np.random.default_rng(SEED)
    base = rng.normal(0.0, 1.0, size=20)
    # 두 집단: 같은 n, 같은 분산 (이동만 다름)
    y = np.concatenate([base, base + 0.7])
    g = np.repeat([1.0, 2.0], 20)
    result = independent_t(make_context(40), y, g, 1, 2)
    assert_valid_result(result)
    for col in ("t", "se_difference", "p", "ci_low", "ci_high"):
        assert _cell(result, "t_test", ["welch"], col) == pytest.approx(
            _cell(result, "t_test", ["equal_variances"], col), rel=1e-12
        )
    assert _cell(result, "t_test", ["welch"], "df") == pytest.approx(38.0, rel=1e-12)


def test_anova_k2_f_equals_pooled_t_squared():
    rng = np.random.default_rng(SEED)
    for n in (9, 31, 120):
        y = rng.normal(5.0, 2.0, size=n)
        g = np.where(rng.random(n) < 0.5, 3.0, 7.0)
        g[:2], g[2:4] = 3.0, 7.0  # 두 집단 모두 n >= 2
        ctx = make_context(n)
        anova = oneway_anova(ctx, y, g)
        ttest = independent_t(ctx, y, g, 3, 7)
        assert_valid_result(anova)
        assert_valid_result(ttest)
        t = _cell(ttest, "t_test", ["equal_variances"], "t")
        assert _cell(anova, "anova", ["between"], "f") == pytest.approx(t * t, rel=1e-10)
        assert _cell(anova, "anova", ["between"], "p") == pytest.approx(
            _cell(ttest, "t_test", ["equal_variances"], "p"), rel=1e-9
        )
        # Levene 도 두 함수에서 같다
        assert _cell(anova, "levene", ["mean_based"], "statistic") == pytest.approx(
            _cell(ttest, "levene", ["mean_based"], "statistic"), rel=1e-12
        )


def test_posthoc_antisymmetric():
    rng = np.random.default_rng(SEED)
    n = 90
    y = rng.normal(0.0, 1.0, size=n)
    g = rng.integers(1, 5, size=n).astype(float)
    result = oneway_anova(make_context(n), y, g)
    assert_valid_result(result)
    labels = [str(c) for c in sorted({int(v) for v in g})]
    for table in ("scheffe", "games_howell"):
        for i in labels:
            for j in labels:
                if i == j:
                    continue
                assert _cell(result, table, [i, j], "difference") == -_cell(
                    result, table, [j, i], "difference"
                )
                for col in ("se", "p"):
                    assert _cell(result, table, [i, j], col) == _cell(result, table, [j, i], col)
                assert _cell(result, table, [i, j], "ci_low") == pytest.approx(
                    -_cell(result, table, [j, i], "ci_high"), rel=1e-12, abs=1e-15
                )


def test_results_deterministic():
    rng = np.random.default_rng(SEED)
    y = rng.normal(0.0, 1.0, size=40)
    g = np.repeat([1.0, 2.0, 3.0, 4.0], 10)
    ctx = make_context(40)
    for fn, args in (
        (oneway_anova, (y, g)),
        (independent_t, (y[:20], g[:20], 1, 2)),
        (paired_t, (y[:20], y[20:])),
    ):
        c = ctx if fn is oneway_anova else make_context(20)
        first = json.dumps(fn(c, *args), sort_keys=True)
        assert json.dumps(fn(c, *args), sort_keys=True) == first


# ---------------------------------------------------------------------------
# 오류
# ---------------------------------------------------------------------------


def _error_code(result) -> str:
    assert_valid_result(result)
    assert result["status"] == "error"
    assert result["tables"] == []
    return result["messages"][-1]["code"]


Y6 = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 7.0])
G6 = np.array([1.0, 1.0, 1.0, 2.0, 2.0, 2.0])


def test_errors_nan():
    y = Y6.copy()
    y[2] = np.nan
    ctx = make_context(6)
    assert _error_code(independent_t(ctx, y, G6, 1, 2)) == "missing_values"
    assert _error_code(oneway_anova(ctx, y, G6)) == "missing_values"
    assert _error_code(paired_t(ctx, y, Y6)) == "missing_values"
    g = G6.copy()
    g[0] = np.nan
    assert _error_code(oneway_anova(ctx, Y6, g)) == "missing_values"


def test_errors_length_mismatch():
    ctx = make_context(6)
    assert _error_code(independent_t(ctx, Y6, G6[:5], 1, 2)) == "length_mismatch"
    assert _error_code(oneway_anova(ctx, Y6, G6[:5])) == "length_mismatch"
    assert _error_code(paired_t(ctx, Y6, Y6[:5])) == "length_mismatch"
    assert _error_code(oneway_anova(make_context(5), Y6, G6)) == "n_mismatch"


def test_errors_group_too_small():
    g = np.array([1.0, 2.0, 2.0, 2.0, 2.0, 2.0])
    ctx = make_context(6)
    assert _error_code(independent_t(ctx, Y6, g, 1, 2)) == "group_too_small"
    g3 = np.array([1.0, 1.0, 2.0, 2.0, 2.0, 3.0])
    assert _error_code(oneway_anova(ctx, Y6, g3)) == "group_too_small"
    assert _error_code(paired_t(make_context(1), [1.0], [2.0])) == "too_few_cases"


def test_errors_too_few_groups():
    g = np.ones(6)
    assert _error_code(oneway_anova(make_context(6), Y6, g)) == "too_few_groups"


def test_errors_zero_pooled_variance():
    y = np.array([2.0, 2.0, 2.0, 5.0, 5.0, 5.0])
    ctx = make_context(6)
    assert _error_code(independent_t(ctx, y, G6, 1, 2)) == "zero_variance"
    assert _error_code(oneway_anova(ctx, y, G6)) == "zero_variance"
    assert _error_code(paired_t(ctx, Y6, Y6 + 1.0)) == "zero_variance"


def test_errors_unknown_group_code():
    ctx = make_context(6)
    assert _error_code(independent_t(ctx, Y6, G6, 1, 3)) == "unknown_group_code"
    g = np.array([1.0, 1.0, 1.0, 2.0, 2.0, 3.0])  # 요청하지 않은 코드 3 을 조용히 버리지 않음
    assert _error_code(independent_t(ctx, Y6, g, 1, 2)) == "unknown_group_code"
    assert _error_code(independent_t(ctx, Y6, G6, 1, 1)) == "same_group_code"


def test_errors_non_integer_group():
    g = np.array([1.0, 1.0, 1.0, 2.5, 2.5, 2.5])
    ctx = make_context(6)
    assert _error_code(oneway_anova(ctx, Y6, g)) == "non_integer_group"
    assert _error_code(independent_t(ctx, Y6, g, 1, 2.5)) == "non_integer_group"


def test_partial_zero_variance_gives_null_cells():
    # 한 집단만 분산 0: ANOVA 는 계산, Welch 는 null(이유 포함), 결과는 유효
    y = np.array([2.0, 2.0, 2.0, 1.0, 3.0, 4.0, 6.0, 1.0, 5.0])
    g = np.repeat([1.0, 2.0, 3.0], 3)
    result = oneway_anova(make_context(9), y, g)
    assert_valid_result(result)
    assert result["status"] == "ok"
    assert _cell(result, "welch", ["welch"], "statistic") is None
    assert _cell(result, "games_howell", ["2", "3"], "p") is not None
