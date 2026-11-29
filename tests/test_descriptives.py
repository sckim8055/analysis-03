"""T-07 빈도, 기술통계, 상관 테스트 (SPSS 22 골든 대조, 성질, 오류)."""

from __future__ import annotations

import numpy as np
import pytest

from golden_data import raw, scores
from golden_runner import (
    assert_golden,
    assert_valid_result,
    load_expected,
    uncovered_expected,
)
from statcore.context import make_context
from statcore.descriptives import correlations, descriptives, frequencies
from statcore.result import get_cell

# ---------------------------------------------------------------------------
# 골든: 빈도
# ---------------------------------------------------------------------------

# FREQUENCIES VARIABLES=… 의 순서 = 기대 표 frequencies#1/frequencies#<i>
FREQ_VARS = {"s1": ("gender", "agegrp", "region", "xa1"), "s2": ("grp", "g3")}

FREQ_STATS_TABLE = "frequencies#1/statistics#1"

# 제외한 기대 셀과 이유
FREQ_EXCLUDED = {
    "s1": [
        # 결측값 N 은 계산하지 않음: 제품은 분석 표본에 결측이 없음을 보장한다(입력 조건).
        (FREQ_STATS_TABLE, ("N", "결측값"), (v,))
        for v in FREQ_VARS["s1"]
    ],
    "s2": [
        # 결측값 N 은 계산하지 않음: 제품은 분석 표본에 결측이 없음을 보장한다(입력 조건).
        (FREQ_STATS_TABLE, ("N", "결측값"), (v,))
        for v in FREQ_VARS["s2"]
    ],
}

# 비교한 셀 수 (mapping 쌍 수)
FREQ_COMPARED = {"s1": 80, "s2": 28}


def _freq_mapping(result: dict, index: int, name: str) -> list:
    table = f"frequencies#1/frequencies#{index}"
    mapping = []
    rows = sorted(
        {tuple(c["row"]) for c in result["tables"][0]["cells"]} - {("total",)},
        key=lambda r: float(r[0]),
    )
    for (label,) in rows:
        exp_row = ["유효함", f"{float(label):.2f}"]  # SPSS 범주 이름 (F8.2)
        ours = lambda col: ("frequencies", [label], col)  # noqa: E731
        mapping += [
            (ours("count"), (table, exp_row, ["빈도"])),
            (ours("percent"), (table, exp_row, ["퍼센트"])),
            (ours("percent"), (table, exp_row, ["올바른 퍼센트"])),  # 결측 없음 → 같음
            (ours("cumulative_percent"), (table, exp_row, ["누적 퍼센트"])),
        ]
    total = ["유효함", "총계"]
    mapping += [
        (("frequencies", ["total"], "count"), (table, total, ["빈도"])),
        (("frequencies", ["total"], "percent"), (table, total, ["퍼센트"])),
        (("frequencies", ["total"], "percent"), (table, total, ["올바른 퍼센트"])),
        # 통계 표의 유효 N = 총계 빈도
        (("frequencies", ["total"], "count"), (FREQ_STATS_TABLE, ["N", "유효함"], [name])),
    ]
    return mapping


@pytest.mark.parametrize("set_name", ["s1", "s2"])
def test_frequencies_golden(set_name):
    expected = load_expected(set_name)
    data = raw(set_name)
    titles = {t["id"]: t["title"] for t in expected["tables"]}
    all_mapping = []
    table_ids = [FREQ_STATS_TABLE]
    for i, name in enumerate(FREQ_VARS[set_name], start=1):
        table_id = f"frequencies#1/frequencies#{i}"
        assert titles[table_id] == name
        result = frequencies(make_context(len(data[name])), name, data[name])
        assert_valid_result(result)
        assert result["status"] == "ok"
        mapping = _freq_mapping(result, i, name)
        assert_golden(result, mapping, expected)
        all_mapping += mapping
        table_ids.append(table_id)
    uncovered = uncovered_expected(expected, table_ids, all_mapping)
    excluded = FREQ_EXCLUDED[set_name]
    assert [c for c in uncovered if c not in excluded] == []
    assert sorted(uncovered) == sorted(excluded)  # 제외 목록이 낡지 않았는지
    assert len(all_mapping) == FREQ_COMPARED[set_name]


# ---------------------------------------------------------------------------
# 골든: 기술통계
# ---------------------------------------------------------------------------

DESC_TABLE = "descriptives#1/descriptive_statistics#1"
DESC_COLS = {
    "n": ["N", "통계"],
    "min": ["최소값", "통계"],
    "max": ["최대값", "통계"],
    "mean": ["평균", "통계"],
    "sd": ["표준 편차", "통계"],
    "skewness": ["왜도", "통계"],
    "skewness_se": ["왜도", "표준 오차"],
    "kurtosis": ["첨도", "통계"],
    "kurtosis_se": ["첨도", "표준 오차"],
}
DESC_EXCLUDED = [
    # 목록별 유효 N 은 입력 표본 크기(inputs.n)이며 엔진이 계산하는 셀이 아님.
    (DESC_TABLE, ("유효한 N(목록별)",), ("N", "통계")),
]
DESC_COMPARED = {"s1": 54, "s2": 27}


def _desc_mapping(names) -> list:
    return [
        (("descriptives", [v], col), (DESC_TABLE, [v], exp_col))
        for v in names
        for col, exp_col in DESC_COLS.items()
    ]


@pytest.mark.parametrize("set_name", ["s1", "s2"])
def test_descriptives_golden(set_name):
    expected = load_expected(set_name)
    sc = scores(set_name)
    result = descriptives(make_context(len(next(iter(sc.values())))), sc)
    assert_valid_result(result)
    assert result["status"] == "ok"
    mapping = _desc_mapping(sc)
    assert_golden(result, mapping, expected)
    uncovered = uncovered_expected(expected, [DESC_TABLE], mapping)
    assert [c for c in uncovered if c not in DESC_EXCLUDED] == []
    assert uncovered == DESC_EXCLUDED
    assert len(mapping) == DESC_COMPARED[set_name]


# ---------------------------------------------------------------------------
# 골든: 상관
# ---------------------------------------------------------------------------

CORR_TABLE = "correlations#1/correlations#1"
CORR_COMPARED = {"s1": 102, "s2": 24}


def _corr_mapping(names) -> list:
    mapping = []
    for a in names:
        for b in names:
            mapping.append(
                (("correlations", [a, b], "r"), (CORR_TABLE, [a, "Pearson 상관계수"], [b]))
            )
            if a != b:  # 대각선 p 는 SPSS 에도 없음 (빈 셀)
                mapping.append(
                    (("correlations", [a, b], "p"), (CORR_TABLE, [a, "유의수준(양쪽)"], [b]))
                )
            mapping.append((("correlations", [a, b], "n"), (CORR_TABLE, [a, "N"], [b])))
    return mapping


@pytest.mark.parametrize("set_name", ["s1", "s2"])
def test_correlations_golden(set_name):
    expected = load_expected(set_name)
    sc = scores(set_name)
    result = correlations(make_context(len(next(iter(sc.values())))), sc)
    assert_valid_result(result)
    assert result["status"] == "ok"
    mapping = _corr_mapping(sc)
    assert_golden(result, mapping, expected)
    assert uncovered_expected(expected, [CORR_TABLE], mapping) == []
    assert len(mapping) == CORR_COMPARED[set_name]


# ---------------------------------------------------------------------------
# 성질 (무작위 자료, 고정 시드)
# ---------------------------------------------------------------------------

SEED = 20261129


def test_frequencies_percent_sums_to_100():
    rng = np.random.default_rng(SEED)
    for n in (7, 13, 101, 997):
        x = rng.integers(-3, 9, size=n).astype(float)
        result = frequencies(make_context(n), "v", x)
        assert_valid_result(result)
        cells = result["tables"][0]["cells"]
        pcts = [c["value"] for c in cells if c["col"] == "percent" and c["row"] != ["total"]]
        counts = [c["value"] for c in cells if c["col"] == "count" and c["row"] != ["total"]]
        assert abs(sum(pcts) - 100.0) <= 1e-12
        assert sum(counts) == n
        rows = [c["row"][0] for c in cells if c["col"] == "count" and c["row"] != ["total"]]
        assert rows == [str(v) for v in sorted({int(v) for v in x})]
        last = max(rows, key=int)
        assert get_cell(result, "frequencies", [last], "cumulative_percent") == 100.0


def test_frequencies_non_integer_values():
    """T-36: 정수가 아닌 값도 빈도표를 만든다. 행 키에는 '.' 이 없고 수치는 value 셀에 있다."""
    x = np.array([2.5, 1.0, -0.25, 2.5, 1e-05, 3.0, 0.1])
    result = frequencies(make_context(7), "v", x)
    assert_valid_result(result)
    assert result["status"] == "ok"
    rows = [c["row"][0] for c in result["tables"][0]["cells"] if c["col"] == "count"]
    assert rows == ["v=-0p25", "v=1e-05", "v=0p1", "1", "v=2p5", "3", "total"]
    for row, value in zip(rows, [-0.25, 1e-05, 0.1, 1.0, 2.5, 3.0]):
        assert get_cell(result, "frequencies", [row], "value") == value
    assert get_cell(result, "frequencies", ["v=2p5"], "count") == 2
    assert get_cell(result, "frequencies", ["3"], "cumulative_percent") == 100.0
    # 정수가 아닌 값은 골든에 없으므로 미검증
    assert result["verification"]["status"] == "unverified"
    assert "values='non_integer'" in result["verification"]["reason"]
    # 정수 값만 있으면 키·셀이 T-36 이전과 같다 (value 셀 없음)
    ints = frequencies(make_context(3), "v", [2.0, 1.0, 2.0])
    assert {c["col"] for c in ints["tables"][0]["cells"]} == {"count", "percent", "cumulative_percent"}
    assert ints["verification"]["status"] == "verified"


def test_frequencies_value_labels():
    x = np.array([2.0, -0.0, 1.0, 2.0, -1.0, 10.0])
    result = frequencies(make_context(6), "v", x)
    rows = {tuple(c["row"]) for c in result["tables"][0]["cells"]}
    assert rows == {("-1",), ("0",), ("1",), ("2",), ("10",), ("total",)}
    assert get_cell(result, "frequencies", ["2"], "count") == 2
    assert get_cell(result, "frequencies", ["total"], "percent") == 100.0


@pytest.mark.parametrize("a, b", [(3.0, 2.5), (-1.0, 0.5), (10.0, -2.0), (0.0, -1.0)])
def test_descriptives_linear_transform(a, b):
    rng = np.random.default_rng(SEED)
    x = rng.gamma(2.0, 1.5, size=200)
    n = x.shape[0]
    base = descriptives(make_context(n), {"x": x})
    trans = descriptives(make_context(n), {"x": a + b * x})
    assert_valid_result(trans)

    def g(res, col):
        return get_cell(res, "descriptives", ["x"], col)

    assert g(trans, "mean") == pytest.approx(a + b * g(base, "mean"), rel=1e-12, abs=1e-12)
    assert g(trans, "sd") == pytest.approx(abs(b) * g(base, "sd"), rel=1e-12)
    sign = 1.0 if b > 0 else -1.0
    assert g(trans, "skewness") == pytest.approx(sign * g(base, "skewness"), rel=1e-9)
    assert g(trans, "kurtosis") == pytest.approx(g(base, "kurtosis"), rel=1e-9)
    assert g(base, "skewness") > 0  # 감마 분포는 오른쪽 꼬리
    if b < 0:
        assert g(trans, "skewness") < 0
    assert g(trans, "skewness_se") == g(base, "skewness_se")
    assert g(trans, "kurtosis_se") == g(base, "kurtosis_se")


def test_descriptives_small_n_and_zero_variance():
    res = descriptives(make_context(3), {"x": [1.0, 2.0, 4.0], "c": [5.0, 5.0, 5.0]})
    assert_valid_result(res)
    cell = {
        (c["row"][0], c["col"]): c for c in res["tables"][0]["cells"]
    }
    assert cell[("x", "skewness")]["value"] is not None
    assert cell[("x", "kurtosis")]["value"] is None and "n < 4" in cell[("x", "kurtosis")]["reason"]
    assert cell[("x", "kurtosis_se")]["value"] is None
    assert cell[("c", "sd")]["value"] == 0.0
    assert cell[("c", "mean")]["value"] == 5.0
    assert cell[("c", "skewness")]["value"] is None
    assert "분산이 0" in cell[("c", "skewness")]["reason"]
    assert cell[("c", "skewness_se")]["value"] is not None

    res2 = descriptives(make_context(2), {"x": [1.0, 2.0]})
    assert_valid_result(res2)
    assert get_cell(res2, "descriptives", ["x"], "skewness") is None
    assert get_cell(res2, "descriptives", ["x"], "skewness_se") is None
    assert get_cell(res2, "descriptives", ["x"], "sd") == pytest.approx(np.sqrt(0.5), rel=1e-15)

    res5 = descriptives(make_context(5), {"c": [2.0] * 5})
    assert get_cell(res5, "descriptives", ["c"], "kurtosis") is None
    assert get_cell(res5, "descriptives", ["c"], "kurtosis_se") is not None


def test_correlations_symmetric_unit_diagonal():
    rng = np.random.default_rng(SEED)
    n = 150
    z = rng.normal(size=n)
    data = {
        "a": z + rng.normal(size=n),
        "b": -z + rng.normal(size=n),
        "c": rng.normal(size=n),
        "d": 2 * z + 0.1 * rng.normal(size=n),
    }
    res = correlations(make_context(n), data)
    assert_valid_result(res)
    names = list(data)
    for a in names:
        assert get_cell(res, "correlations", [a, a], "r") == 1.0
        assert get_cell(res, "correlations", [a, a], "p") is None
        for b in names:
            r_ab = get_cell(res, "correlations", [a, b], "r")
            assert r_ab == get_cell(res, "correlations", [b, a], "r")
            assert -1.0 <= r_ab <= 1.0
            assert get_cell(res, "correlations", [a, b], "n") == n
            if a != b:
                ref = np.corrcoef(data[a], data[b])[0, 1]
                assert r_ab == pytest.approx(ref, rel=1e-12)
                p = get_cell(res, "correlations", [a, b], "p")
                assert 0.0 <= p <= 1.0
    assert get_cell(res, "correlations", ["a", "b"], "r") < 0
    diag = next(c for c in res["tables"][0]["cells"] if c["row"] == ["a", "a"] and c["col"] == "p")
    assert diag["reason"] == "diagonal"


def test_correlation_p_matches_scipy():
    from scipy import stats

    rng = np.random.default_rng(SEED)
    n = 40
    x = rng.normal(size=n)
    y = 0.3 * x + rng.normal(size=n)
    res = correlations(make_context(n), {"x": x, "y": y})
    ref = stats.pearsonr(x, y)
    assert get_cell(res, "correlations", ["x", "y"], "r") == pytest.approx(ref.statistic, rel=1e-12)
    assert get_cell(res, "correlations", ["x", "y"], "p") == pytest.approx(ref.pvalue, rel=1e-9)


def test_inputs_not_modified():
    x = np.array([1.0, 2.0, 3.0, 5.0])
    y = np.array([2.0, 1.0, 4.0, 3.0])
    x0, y0 = x.copy(), y.copy()
    descriptives(make_context(4), {"x": x, "y": y})
    correlations(make_context(4), {"x": x, "y": y})
    frequencies(make_context(4), "x", x)
    np.testing.assert_array_equal(x, x0)
    np.testing.assert_array_equal(y, y0)


def test_deterministic_bytes():
    from statcore.serialize import to_bytes

    sc = scores("s2")
    ctx = make_context(60)
    assert to_bytes(descriptives(ctx, sc)) == to_bytes(descriptives(ctx, sc))
    assert to_bytes(correlations(ctx, sc)) == to_bytes(correlations(ctx, sc))


# ---------------------------------------------------------------------------
# 오류
# ---------------------------------------------------------------------------


def _assert_error(result: dict, code: str) -> None:
    assert_valid_result(result)
    assert result["status"] == "error"
    assert result["tables"] == []
    assert [m["code"] for m in result["messages"] if m["level"] == "error"] == [code]


@pytest.mark.parametrize("func", [descriptives, correlations])
def test_variable_errors(func):
    ok = [1.0, 2.0, 3.0, 4.0]
    _assert_error(func(make_context(4), {"x": [1.0, np.nan, 3.0, 4.0], "y": ok}), "missing_values")
    _assert_error(func(make_context(4), {"x": ok, "y": [1.0, 2.0, 3.0]}), "length_mismatch")
    _assert_error(func(make_context(4), {"x": [1.0, np.inf, 3.0, 4.0], "y": ok}), "non_finite")
    _assert_error(func(make_context(5), {"x": ok, "y": ok}), "n_mismatch")
    _assert_error(func(make_context(4), {"x.1": ok, "y": ok}), "invalid_name")
    _assert_error(func(make_context(4), {}), "too_few_variables")
    _assert_error(func(make_context(4), {"x": [ok], "y": ok}), "not_1d")


def test_descriptives_too_few_cases():
    _assert_error(descriptives(make_context(1), {"x": [1.0]}), "too_few_cases")
    _assert_error(descriptives(make_context(0), {"x": []}), "too_few_cases")


def test_correlations_errors():
    _assert_error(correlations(make_context(2), {"x": [1.0, 2.0], "y": [2.0, 1.0]}), "too_few_cases")
    _assert_error(correlations(make_context(3), {"x": [1.0, 2.0, 3.0]}), "too_few_variables")
    _assert_error(
        correlations(make_context(3), {"x": [1.0, 2.0, 3.0], "c": [1.0, 1.0, 1.0]}),
        "zero_variance",
    )


def test_frequencies_errors():
    _assert_error(frequencies(make_context(3), "x", [1.0, np.nan, 2.0]), "missing_values")
    _assert_error(frequencies(make_context(0), "x", []), "too_few_cases")
    _assert_error(frequencies(make_context(4), "x", [1.0, 2.0]), "n_mismatch")
    _assert_error(frequencies(make_context(2), "a/b", [1.0, 2.0]), "invalid_name")
