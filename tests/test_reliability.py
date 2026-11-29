"""T-07 Cronbach 알파와 항목 총계 통계 테스트 (SPSS 22 골든 대조, 성질, 오류)."""

from __future__ import annotations

import numpy as np
import pytest

from golden_data import raw
from golden_runner import (
    assert_golden,
    assert_valid_result,
    load_expected,
    uncovered_expected,
)
from statcore.context import make_context
from statcore.reliability import cronbach_alpha
from statcore.result import get_cell

# .sps 의 RELIABILITY 실행 순서 = 기대 표 reliability#<i>.
# (결과의 문항 이름, 원자료 변수, 역문항(결과 이름 기준), 척도 최소, 최대)
# 역문항은 cronbach_alpha 의 reverse 로 뒤집는다 (원자료를 그대로 넘김).
RUNS = {
    "s1": [
        # RELIABILITY /VARIABLES=xa1 xa2 xa3r xa4 (xa3r = 8 - xa3)
        ({"xa1": "xa1", "xa2": "xa2", "xa3r": "xa3", "xa4": "xa4"}, ("xa3r",), 1, 7),
        # RELIABILITY /VARIABLES=xa1 xa2 xa3 xa4 (역문항을 뒤집지 않은 원값)
        ({"xa1": "xa1", "xa2": "xa2", "xa3": "xa3", "xa4": "xa4"}, (), 1, 7),
        # RELIABILITY /VARIABLES=xc1 xc2 xc3
        ({"xc1": "xc1", "xc2": "xc2", "xc3": "xc3"}, (), 1, 7),
        # RELIABILITY /VARIABLES=m1 m2 m3 m4r m5 (m4r = 8 - m4)
        ({"m1": "m1", "m2": "m2", "m3": "m3", "m4r": "m4", "m5": "m5"}, ("m4r",), 1, 7),
    ],
    "s2": [
        ({"p1": "p1", "p2": "p2", "p3": "p3", "p4": "p4"}, (), 1, 5),
        ({"yb1": "yb1", "yb2": "yb2", "yb3": "yb3"}, (), 1, 5),
    ],
}
ITEM_COLS = {
    "scale_mean_if_deleted": "항목 삭제 시 척도 평균",
    "scale_variance_if_deleted": "항목 삭제 시 척도 분산",
    "corrected_item_total_r": "수정된 항목 총계 상관",
    "alpha_if_deleted": "항목 삭제 시 Cronbach의 알파",
}
# 실행별 비교 셀 수 (신뢰도 통계 2 + 항목 총계 통계 4×k)
REL_COMPARED = {"s1": [18, 18, 14, 22], "s2": [18, 14]}


def _items(set_name: str, spec: dict) -> dict:
    data = raw(set_name)
    return {name: data[src] for name, src in spec.items()}


def _mapping(index: int, names) -> list:
    stats = f"reliability#{index}/reliability_statistics#1"
    items = f"reliability#{index}/item_total_statistics#1"
    mapping = [
        (("reliability", ["scale"], "alpha"), (stats, [], ["Cronbach의 알파"])),
        (("reliability", ["scale"], "n_items"), (stats, [], ["항목의 N"])),
    ]
    for name in names:
        for col, exp_col in ITEM_COLS.items():
            mapping.append((("item_total", [name], col), (items, [name], [exp_col])))
    return mapping


def _cases(set_name):
    return [(set_name, i) for i in range(1, len(RUNS[set_name]) + 1)]


@pytest.mark.parametrize("set_name, index", _cases("s1") + _cases("s2"))
def test_reliability_golden(set_name, index):
    expected = load_expected(set_name)
    spec, reverse, lo, hi = RUNS[set_name][index - 1]
    items = _items(set_name, spec)
    result = cronbach_alpha(
        make_context(len(next(iter(items.values())))),
        items,
        reverse=reverse,
        scale_min=lo,
        scale_max=hi,
    )
    assert_valid_result(result)
    assert result["status"] == "ok"
    mapping = _mapping(index, spec)
    assert_golden(result, mapping, expected)
    tables = [
        f"reliability#{index}/reliability_statistics#1",
        f"reliability#{index}/item_total_statistics#1",
    ]
    assert uncovered_expected(expected, tables, mapping) == []
    assert len(mapping) == REL_COMPARED[set_name][index - 1]


def test_raw_xa3_negative_item_total_sign():
    # S1 xa 원값: xa3 의 수정된 항목-총계 상관은 음수 (부호 유지)
    items = _items("s1", RUNS["s1"][1][0])
    res = cronbach_alpha(make_context(320), items)
    assert get_cell(res, "item_total", ["xa3"], "corrected_item_total_r") < 0
    assert get_cell(res, "item_total", ["xa1"], "alpha_if_deleted") < 0


def test_reverse_parameter_equals_caller_reversed():
    data = raw("s1")
    pre = {"xa1": data["xa1"], "xa2": data["xa2"], "xa3r": 8 - data["xa3"], "xa4": data["xa4"]}
    rawi = {"xa1": data["xa1"], "xa2": data["xa2"], "xa3r": data["xa3"], "xa4": data["xa4"]}
    a = cronbach_alpha(make_context(320), pre)
    b = cronbach_alpha(make_context(320), rawi, reverse=["xa3r"], scale_min=1, scale_max=7)
    assert a["tables"] == b["tables"]
    assert b["options"]["reverse"] == ["xa3r"]
    # 원자료는 바뀌지 않는다
    np.testing.assert_array_equal(rawi["xa3r"], raw("s1")["xa3"])


# ---------------------------------------------------------------------------
# 성질
# ---------------------------------------------------------------------------

SEED = 20261129


def test_alpha_at_most_one_random():
    rng = np.random.default_rng(SEED)
    for _ in range(50):
        n = int(rng.integers(5, 200))
        k = int(rng.integers(2, 8))
        z = rng.normal(size=n)
        loading = rng.uniform(-1, 2, size=k)
        items = {f"i{j}": loading[j] * z + rng.normal(size=n) for j in range(k)}
        res = cronbach_alpha(make_context(n), items)
        assert_valid_result(res)
        alpha = get_cell(res, "reliability", ["scale"], "alpha")
        assert alpha <= 1.0
        assert get_cell(res, "reliability", ["scale"], "n_items") == k
        if k > 2:
            for j in range(k):
                assert get_cell(res, "item_total", [f"i{j}"], "alpha_if_deleted") <= 1.0


def test_alpha_matches_formula():
    rng = np.random.default_rng(SEED)
    x = rng.integers(1, 6, size=(80, 5)).astype(float)
    items = {f"q{j}": x[:, j] for j in range(5)}
    res = cronbach_alpha(make_context(80), items)
    cov = np.cov(x, rowvar=False, ddof=1)
    k = 5
    ref = k / (k - 1) * (1 - np.trace(cov) / cov.sum())
    assert get_cell(res, "reliability", ["scale"], "alpha") == pytest.approx(ref, rel=1e-12)
    rest = x[:, 1:].sum(axis=1)
    assert get_cell(res, "item_total", ["q0"], "scale_mean_if_deleted") == pytest.approx(rest.mean(), rel=1e-14)
    assert get_cell(res, "item_total", ["q0"], "scale_variance_if_deleted") == pytest.approx(rest.var(ddof=1), rel=1e-12)
    assert get_cell(res, "item_total", ["q0"], "corrected_item_total_r") == pytest.approx(
        np.corrcoef(x[:, 0], rest)[0, 1], rel=1e-12
    )


def test_two_items_alpha_if_deleted_null():
    res = cronbach_alpha(make_context(4), {"a": [1.0, 2.0, 3.0, 5.0], "b": [2.0, 2.0, 4.0, 5.0]})
    assert_valid_result(res)
    assert res["status"] == "ok"
    for name in ("a", "b"):
        cell = next(
            c for c in res["tables"][1]["cells"] if c["row"] == [name] and c["col"] == "alpha_if_deleted"
        )
        assert cell["value"] is None and "1개" in cell["reason"]
    assert get_cell(res, "reliability", ["scale"], "alpha") is not None


def test_constant_item_r_null():
    res = cronbach_alpha(
        make_context(4),
        {"a": [1.0, 2.0, 3.0, 5.0], "b": [2.0, 2.0, 4.0, 5.0], "c": [3.0, 3.0, 3.0, 3.0]},
    )
    assert_valid_result(res)
    assert get_cell(res, "item_total", ["c"], "corrected_item_total_r") is None


# ---------------------------------------------------------------------------
# 오류
# ---------------------------------------------------------------------------


def _assert_error(result: dict, code: str) -> None:
    assert_valid_result(result)
    assert result["status"] == "error"
    assert result["tables"] == []
    assert [m["code"] for m in result["messages"] if m["level"] == "error"] == [code]


def test_errors():
    ok = [1.0, 2.0, 3.0, 4.0]
    ok2 = [2.0, 1.0, 4.0, 4.0]
    ctx = make_context(4)
    _assert_error(cronbach_alpha(ctx, {"a": ok}), "too_few_items")
    _assert_error(cronbach_alpha(ctx, {}), "too_few_variables")
    _assert_error(cronbach_alpha(ctx, {"a": [1.0, np.nan, 3.0, 4.0], "b": ok2}), "missing_values")
    _assert_error(cronbach_alpha(ctx, {"a": ok, "b": [1.0, 2.0]}), "length_mismatch")
    _assert_error(cronbach_alpha(make_context(1), {"a": [1.0], "b": [2.0]}), "too_few_cases")
    _assert_error(cronbach_alpha(make_context(3), {"a": ok, "b": ok2}), "n_mismatch")
    _assert_error(cronbach_alpha(ctx, {"a": ok, "b": ok2}, reverse=["z"]), "unknown_reverse_item")
    _assert_error(
        cronbach_alpha(ctx, {"a": ok, "b": [2.0, 1.0, 4.0, 9.0]}, reverse=["a"], scale_min=1, scale_max=5),
        "out_of_range",
    )
    _assert_error(
        cronbach_alpha(ctx, {"a": ok, "b": ok2}, reverse=["a"], scale_min=5, scale_max=1),
        "invalid_scale",
    )
    # 합계가 상수: a + b = 5
    _assert_error(
        cronbach_alpha(ctx, {"a": ok, "b": [4.0, 3.0, 2.0, 1.0]}), "zero_variance"
    )
