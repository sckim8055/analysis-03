"""T-27 교차분석 테스트 (SPSS 22 CROSSTABS 골든 대조, 성질, 오류)."""

from __future__ import annotations

import numpy as np
import pytest
from golden_data_explore import category_label, variables
from golden_runner import (
    assert_golden,
    assert_valid_result,
    compare,
    load_expected,
    uncovered_expected,
)
from scipy import stats
from statcore.context import make_context
from statcore.crosstabs import crosstab
from statcore.result import get_cell

# ---------------------------------------------------------------------------
# 골든
# ---------------------------------------------------------------------------

# CROSSTABS /TABLES=r BY c1 c2 → 같은 명령 그룹 안의 표 번호 1, 2
RUNS = {
    "s1": ("gender", ("region", "agegrp")),
    "s2": ("grp", ("g3", "g2")),
}
CPS_TABLE = "crosstabs#1/case_processing_summary#1"
CPS_COLS = [
    ["케이스", "유효함", "N"],
    ["케이스", "유효함", "퍼센트"],
    ["케이스", "결측값", "N"],
    ["케이스", "결측값", "퍼센트"],
    ["케이스", "총계", "N"],
    ["케이스", "총계", "퍼센트"],
]
CHI_ROWS = {
    "pearson": "Pearson 카이제곱",
    "continuity_correction": "연속성 보정",
    "likelihood_ratio": "우도비",
    "linear_by_linear": "선형 대 선형 연결",
}
COMPARED = {"s1": 113, "s2": 100}


def _labels(values: np.ndarray) -> list[str]:
    return [str(int(v)) for v in np.unique(values)]


def _mapping(result: dict, index: int, row_var: str, col_var: str, data: dict) -> list:
    ct = f"crosstabs#1/crosstabulation#{index}"
    chi = f"crosstabs#1/chi_square_tests#{index}"
    sym = f"crosstabs#1/symmetric_measures#{index}"
    rows = _labels(data[row_var]) + ["total"]
    cols = _labels(data[col_var]) + ["total"]
    stat_names = {"count": "개수", "expected": "기대개수", "row_percent": f"{row_var} 내 %"}
    mapping = []
    for r in rows:
        exp_r = ["총계"] if r == "total" else [row_var, category_label(float(r))]
        for c in cols:
            exp_c = ["총계"] if c == "total" else [col_var, category_label(float(c))]
            for ours, theirs in stat_names.items():
                mapping.append((("crosstabulation", [r, ours], c), (ct, exp_r + [theirs], exp_c)))
    two_by_two = len(rows) == 3 and len(cols) == 3
    for ours, theirs in CHI_ROWS.items():
        if ours == "continuity_correction" and not two_by_two:
            continue
        mapping += [
            (("chi_square", [ours], "value"), (chi, [theirs], ["값"])),
            (("chi_square", [ours], "df"), (chi, [theirs], ["df"])),
            (("chi_square", [ours], "p"), (chi, [theirs], ["점근 유의수준(양면)"])),
        ]
    if two_by_two:
        fisher = ["Fisher의 정확 검정"]
        mapping += [
            (("chi_square", ["fisher_exact"], "p_two_sided"), (chi, fisher, ["정확한 유의수준(양면)"])),
            (("chi_square", ["fisher_exact"], "p_one_sided"), (chi, fisher, ["정확한 유의수준(단면)"])),
        ]
    mapping.append((("chi_square", ["n_valid"], "value"), (chi, ["유효 케이스 N"], ["값"])))
    mapping += [
        (("symmetric_measures", ["phi"], "value"), (sym, ["명목 대 명목", "파이"], ["값"])),
        (("symmetric_measures", ["phi"], "p"), (sym, ["명목 대 명목", "파이"], ["근사 유의수준"])),
        (("symmetric_measures", ["cramers_v"], "value"), (sym, ["명목 대 명목", "Cramer의 V"], ["값"])),
        (("symmetric_measures", ["cramers_v"], "p"), (sym, ["명목 대 명목", "Cramer의 V"], ["근사 유의수준"])),
        (("symmetric_measures", ["n_valid"], "value"), (sym, ["유효 케이스 N"], ["값"])),
        # 케이스 처리 요약의 유효 N
        (("chi_square", ["n_valid"], "value"), (CPS_TABLE, [f"{row_var} * {col_var}"], CPS_COLS[0])),
    ]
    return mapping


def _cps_excluded(row_var: str, col_vars) -> list:
    """케이스 처리 요약에서 유효 N 외의 셀.

    결측값 N·퍼센트, 총계 N·퍼센트, 유효 퍼센트: 제품은 분석 표본에 결측이 없음을 보장하며
    (입력 조건) 엔진은 결측 사례를 받지 않으므로 계산하지 않음.
    """
    return [
        (CPS_TABLE, (f"{row_var} * {c}",), tuple(col))
        for c in col_vars
        for col in CPS_COLS[1:]
    ]


@pytest.mark.parametrize("set_name", ["s1", "s2"])
def test_crosstabs_golden(set_name):
    expected = load_expected(set_name)
    data = variables(set_name)
    row_var, col_vars = RUNS[set_name]
    all_mapping = []
    tables = [CPS_TABLE]
    for index, col_var in enumerate(col_vars, start=1):
        result = crosstab(
            make_context(len(data[row_var])), data[row_var], data[col_var], row_var, col_var
        )
        assert_valid_result(result)
        assert result["status"] == "ok"
        mapping = _mapping(result, index, row_var, col_var, data)
        assert_golden(result, mapping, expected)
        all_mapping += mapping
        tables += [
            f"crosstabs#1/crosstabulation#{index}",
            f"crosstabs#1/chi_square_tests#{index}",
            f"crosstabs#1/symmetric_measures#{index}",
        ]
    uncovered = uncovered_expected(expected, tables, all_mapping)
    excluded = _cps_excluded(row_var, col_vars)
    assert [c for c in uncovered if c not in excluded] == []
    assert sorted(uncovered) == sorted(excluded)  # 제외 목록이 낡지 않았는지
    assert len(all_mapping) == COMPARED[set_name]


def test_crosstabs_footnote_facts_golden_sets():
    """각주 사실(기대 빈도 < 5 인 칸 수·비율, 최소 기대 빈도). SPSS 각주 문장은 기대 JSON 에 없어
    값으로 대조하지 못하고, 기대 빈도 셀로부터 다시 센다."""
    for set_name, (row_var, col_vars) in RUNS.items():
        data = variables(set_name)
        for col_var in col_vars:
            res = crosstab(
                make_context(len(data[row_var])), data[row_var], data[col_var], row_var, col_var
            )
            exp = [
                c["value"]
                for c in res["tables"][0]["cells"]
                if c["row"][1] == "expected" and c["row"][0] != "total" and c["col"] != "total"
            ]
            low = sum(e < 5 for e in exp)
            assert get_cell(res, "chi_square", ["expected_lt_5"], "count") == low
            assert get_cell(res, "chi_square", ["expected_lt_5"], "percent") == low / len(exp) * 100
            assert get_cell(res, "chi_square", ["min_expected"], "value") == min(exp)


# ---------------------------------------------------------------------------
# 성질 (무작위 자료, 고정 시드)
# ---------------------------------------------------------------------------

SEED = 20261129


def _random_table(rng, n, r, c):
    x = rng.integers(1, r + 1, size=n).astype(float)
    y = rng.integers(1, c + 1, size=n).astype(float)
    return x, y


@pytest.mark.parametrize("r, c", [(2, 2), (2, 3), (3, 4), (5, 2)])
def test_chi_square_invariant_under_transpose(r, c):
    rng = np.random.default_rng(SEED)
    x, y = _random_table(rng, 150, r, c)
    a = crosstab(make_context(150), x, y, "a", "b")
    b = crosstab(make_context(150), y, x, "b", "a")
    assert_valid_result(a)
    assert_valid_result(b)
    for row in (["pearson"], ["likelihood_ratio"], ["linear_by_linear"]):
        for col in ("value", "p"):
            assert get_cell(a, "chi_square", row, col) == pytest.approx(
                get_cell(b, "chi_square", row, col), rel=1e-12, abs=1e-15
            )
    assert get_cell(a, "symmetric_measures", ["cramers_v"], "value") == pytest.approx(
        get_cell(b, "symmetric_measures", ["cramers_v"], "value"), rel=1e-12
    )
    if r == c == 2:
        for col in ("p_two_sided", "p_one_sided"):
            assert get_cell(a, "chi_square", ["fisher_exact"], col) == pytest.approx(
                get_cell(b, "chi_square", ["fisher_exact"], col), rel=1e-12
            )


@pytest.mark.parametrize("r, c", [(2, 2), (2, 3), (3, 4)])
def test_phi_squared_and_expected_sum(r, c):
    rng = np.random.default_rng(SEED)
    for n in (20, 77, 400):
        x, y = _random_table(rng, n, r, c)
        res = crosstab(make_context(n), x, y, "a", "b")
        assert_valid_result(res)
        chi2 = get_cell(res, "chi_square", ["pearson"], "value")
        phi = get_cell(res, "symmetric_measures", ["phi"], "value")
        assert phi * phi == pytest.approx(chi2 / n, rel=1e-12, abs=1e-15)
        cells = res["tables"][0]["cells"]
        inner = [
            c_["value"]
            for c_ in cells
            if c_["row"][1] == "expected" and c_["row"][0] != "total" and c_["col"] != "total"
        ]
        assert sum(inner) == pytest.approx(n, rel=1e-13)
        counts = [
            c_["value"]
            for c_ in cells
            if c_["row"][1] == "count" and c_["row"][0] != "total" and c_["col"] != "total"
        ]
        assert sum(counts) == n
        obs = np.zeros((r, c))
        for i, j in zip(x.astype(int) - 1, y.astype(int) - 1):
            obs[i, j] += 1
        keep_r, keep_c = obs.sum(axis=1) > 0, obs.sum(axis=0) > 0
        ref = stats.chi2_contingency(obs[keep_r][:, keep_c], correction=False)
        assert chi2 == pytest.approx(ref.statistic, rel=1e-12)
        g2 = stats.chi2_contingency(obs[keep_r][:, keep_c], correction=False, lambda_="log-likelihood")
        assert get_cell(res, "chi_square", ["likelihood_ratio"], "value") == pytest.approx(
            g2.statistic, rel=1e-10
        )


def test_fisher_two_sided_ge_one_sided_and_matches_scipy():
    rng = np.random.default_rng(SEED)
    for _ in range(40):
        n = int(rng.integers(8, 120))
        x, y = _random_table(rng, n, 2, 2)
        if len(np.unique(x)) < 2 or len(np.unique(y)) < 2:
            continue
        res = crosstab(make_context(n), x, y, "a", "b")
        two = get_cell(res, "chi_square", ["fisher_exact"], "p_two_sided")
        one = get_cell(res, "chi_square", ["fisher_exact"], "p_one_sided")
        assert two >= one
        obs = np.zeros((2, 2), dtype=int)
        for i, j in zip(x.astype(int) - 1, y.astype(int) - 1):
            obs[i, j] += 1
        assert two == pytest.approx(stats.fisher_exact(obs).pvalue, rel=1e-9)
        less = stats.fisher_exact(obs, alternative="less").pvalue
        greater = stats.fisher_exact(obs, alternative="greater").pvalue
        assert one == pytest.approx(min(less, greater), rel=1e-9)
        a, b, c, d = obs.ravel()
        yates = n * max(0.0, abs(a * d - b * c) - n / 2) ** 2 / (
            (a + b) * (c + d) * (a + c) * (b + d)
        )
        assert get_cell(res, "chi_square", ["continuity_correction"], "value") == pytest.approx(
            yates, rel=1e-12, abs=1e-15
        )
        ref = stats.chi2_contingency(obs, correction=True).statistic
        assert yates == pytest.approx(ref, rel=1e-12, abs=1e-15)


def test_signed_phi_2x2():
    # ad − bc > 0 → φ > 0, 행을 뒤집으면 φ < 0
    x = np.array([1, 1, 1, 1, 2, 2, 2, 2, 2, 1], dtype=float)
    y = np.array([1, 1, 1, 2, 2, 2, 2, 1, 2, 1], dtype=float)
    pos = crosstab(make_context(10), x, y, "a", "b")
    neg = crosstab(make_context(10), 3 - x, y, "a", "b")
    p = get_cell(pos, "symmetric_measures", ["phi"], "value")
    q = get_cell(neg, "symmetric_measures", ["phi"], "value")
    assert p > 0 and q == pytest.approx(-p, rel=1e-15)
    assert get_cell(pos, "symmetric_measures", ["cramers_v"], "value") == pytest.approx(abs(p))


def test_percents_and_labels():
    x = np.array([-1, -1, 3, 3, 3, 10], dtype=float)
    y = np.array([0, 2, 0, 2, 2, 0], dtype=float)
    res = crosstab(make_context(6), x, y, "a", "b")
    assert_valid_result(res)
    rows = sorted({c["row"][0] for c in res["tables"][0]["cells"]})
    assert rows == sorted(["-1", "3", "10", "total"])
    assert get_cell(res, "crosstabulation", ["3", "row_percent"], "2") == pytest.approx(200 / 3)
    assert get_cell(res, "crosstabulation", ["3", "col_percent"], "2") == pytest.approx(200 / 3)
    assert get_cell(res, "crosstabulation", ["total", "row_percent"], "total") == 100.0
    assert get_cell(res, "crosstabulation", ["total", "count"], "0") == 3
    assert get_cell(res, "chi_square", ["expected_lt_5"], "count") == 6
    assert get_cell(res, "chi_square", ["expected_lt_5"], "percent") == 100.0
    assert get_cell(res, "chi_square", ["min_expected"], "value") == pytest.approx(0.5)


def test_deterministic_and_inputs_not_modified():
    from statcore.serialize import to_bytes

    data = variables("s2")
    x, y = data["grp"], data["g3"]
    x0, y0 = x.copy(), y.copy()
    ctx = make_context(len(x))
    assert to_bytes(crosstab(ctx, x, y, "grp", "g3")) == to_bytes(crosstab(ctx, x, y, "grp", "g3"))
    np.testing.assert_array_equal(x, x0)
    np.testing.assert_array_equal(y, y0)


def test_compare_detects_wrong_value():
    expected = load_expected("s1")
    data = variables("s1")
    res = crosstab(make_context(320), data["gender"], data["agegrp"], "gender", "region")
    assert compare(res, _mapping(res, 1, "gender", "region", data), expected)


# ---------------------------------------------------------------------------
# 오류
# ---------------------------------------------------------------------------


def _assert_error(result: dict, code: str) -> None:
    assert_valid_result(result)
    assert result["status"] == "error"
    assert result["tables"] == []
    assert [m["code"] for m in result["messages"] if m["level"] == "error"] == [code]


def test_crosstab_errors():
    ok = [1.0, 2.0, 1.0, 2.0]
    _assert_error(crosstab(make_context(4), [1.0, 1.5, 2.0, 2.0], ok, "a", "b"), "non_integer_code")
    _assert_error(crosstab(make_context(4), ok, [1.0, 2.0, 2.5, 1.0], "a", "b"), "non_integer_code")
    _assert_error(crosstab(make_context(4), [1.0] * 4, ok, "a", "b"), "single_category")
    _assert_error(crosstab(make_context(4), ok, [3.0] * 4, "a", "b"), "single_category")
    _assert_error(crosstab(make_context(4), [1.0, np.nan, 2.0, 1.0], ok, "a", "b"), "missing_values")
    _assert_error(crosstab(make_context(4), [1.0, np.inf, 2.0, 1.0], ok, "a", "b"), "non_finite")
    _assert_error(crosstab(make_context(4), ok, [1.0, 2.0, 1.0], "a", "b"), "length_mismatch")
    _assert_error(crosstab(make_context(5), ok, ok, "a", "b"), "n_mismatch")
    _assert_error(crosstab(make_context(4), ok, ok, "a.x", "b"), "invalid_name")
    _assert_error(crosstab(make_context(4), ok, ok, "a", "a"), "invalid_name")
    _assert_error(crosstab(make_context(0), [], [], "a", "b"), "too_few_cases")
    _assert_error(crosstab(make_context(1), [[1.0]], [1.0], "a", "b"), "not_1d")
