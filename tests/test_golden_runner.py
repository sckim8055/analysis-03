"""T-03 골든 비교 실행기 자체의 테스트."""

from __future__ import annotations

import pytest

from golden_runner import (
    Mismatch,
    assert_golden,
    close,
    compare,
    expected_cell,
    load_expected,
    uncovered_expected,
)
from statcore.context import make_context
from statcore.result import ResultBuilder

EXPECTED = {
    "schema": "golden-spss/1",
    "source": "test",
    "tables": [
        {
            "id": "t#1/a#1",
            "cells": [
                {"row": ["x"], "col": ["평균"], "layer": [], "value": 2.5},
                {"row": ["x"], "col": ["상관"], "layer": [], "value": -0.7},
                {"row": ["y"], "col": ["평균"], "layer": [], "value": 0.0},
            ],
        },
        {
            "id": "t#1/b#1",
            "cells": [{"row": [], "col": ["알파"], "layer": [], "value": 0.8}],
        },
    ],
}


def _result(values: dict) -> dict:
    ctx = make_context(10)
    b = ResultBuilder("test", ctx["engine"], ctx["inputs"])
    for (row, col), value in values.items():
        kw = {"reason": "테스트"} if value is None else {}
        b.add_cell("tab", [row], col, value, "estimate", **kw)
    return b.build()


MAPPING = [
    (("tab", ["x"], "mean"), ("t#1/a#1", ["x"], ["평균"])),
    (("tab", ["x"], "r"), ("t#1/a#1", ["x"], ["상관"])),
    (("tab", ["y"], "mean"), ("t#1/a#1", ["y"], ["평균"])),
]


def test_close_tolerance_edges():
    # 절대 오차 1e-9 경계
    assert close(1e-9, 0.0)
    assert not close(1.1e-9, 0.0)
    assert close(-1e-9, 0.0)
    # 상대 오차 1e-7 경계 (e = 1000 이면 1e-4 까지 허용)
    assert close(1000.0 + 1e-4 * 0.999, 1000.0)
    assert not close(1000.0 + 1e-4 * 1.01, 1000.0)
    assert close(-1000.0 - 1e-4 * 0.999, -1000.0)
    # 정확히 같음
    assert close(0.8650391428623896, 0.8650391428623896)
    # NaN 은 같지 않음
    assert not close(float("nan"), float("nan"))
    assert not close(None, 1.0)


def test_close_sign_matters():
    assert not close(0.7, -0.7)
    assert not close(-0.7031054890032293, 0.7031054890032293)
    # 차이 4e-9 > 1e-9 이고 상대 오차도 크므로 부호가 다르면 False
    assert not close(-2e-9, 2e-9)


def test_compare_all_ok():
    result = _result({("x", "mean"): 2.5, ("x", "r"): -0.7, ("y", "mean"): 0.0})
    assert compare(result, MAPPING, EXPECTED) == []
    assert_golden(result, MAPPING, EXPECTED)


def test_compare_reports_every_mismatch():
    # 틀린 값, 부호 뒤집힘, null 을 모두 보고해야 한다 (첫 불일치에서 멈추지 않음).
    result = _result({("x", "mean"): 2.6, ("x", "r"): 0.7, ("y", "mean"): None})
    mismatches = compare(result, MAPPING, EXPECTED)
    assert len(mismatches) == 3
    wrong, flipped, null = mismatches
    assert isinstance(wrong, Mismatch)
    assert wrong.actual == 2.6 and wrong.expected == 2.5
    assert wrong.rel_error == pytest.approx(0.04)
    assert flipped.actual == 0.7 and flipped.expected == -0.7
    assert flipped.rel_error == pytest.approx(2.0)
    assert null.actual is None and "null" in null.note
    with pytest.raises(AssertionError) as info:
        assert_golden(result, MAPPING, EXPECTED)
    text = str(info.value)
    assert "불일치 3개" in text
    assert "2.6" in text and "-0.7" in text


def test_compare_missing_our_cell():
    result = _result({("x", "mean"): 2.5, ("x", "r"): -0.7})
    mismatches = compare(result, MAPPING, EXPECTED)
    assert len(mismatches) == 1
    assert mismatches[0].actual is None and "없음" in mismatches[0].note


def test_compare_rel_error_when_expected_zero():
    result = _result({("x", "mean"): 2.5, ("x", "r"): -0.7, ("y", "mean"): 1e-3})
    (m,) = compare(result, MAPPING, EXPECTED)
    assert m.rel_error == float("inf")


def test_expected_cell_and_near_matches():
    assert expected_cell(EXPECTED, "t#1/a#1", ["x"], ["평균"]) == 2.5
    assert expected_cell(EXPECTED, "t#1/b#1", [], ["알파"]) == 0.8
    with pytest.raises(KeyError) as info:
        expected_cell(EXPECTED, "t#1/a#1", ["x"], ["평균값"])
    assert "평균" in str(info.value)
    with pytest.raises(KeyError) as info:
        expected_cell(EXPECTED, "t#1/a#2", ["x"], ["평균"])
    assert "t#1/a#1" in str(info.value)


def test_compare_raises_on_bad_expected_address():
    result = _result({("x", "mean"): 2.5})
    with pytest.raises(KeyError):
        compare(result, [(("tab", ["x"], "mean"), ("t#1/a#1", ["z"], ["평균"]))], EXPECTED)


def test_uncovered_expected():
    assert uncovered_expected(EXPECTED, ["t#1/a#1"], MAPPING) == []
    assert uncovered_expected(EXPECTED, ["t#1/a#1"], MAPPING[:2]) == [
        ("t#1/a#1", ("y",), ("평균",))
    ]
    assert uncovered_expected(EXPECTED, ["t#1/a#1", "t#1/b#1"], MAPPING) == [
        ("t#1/b#1", (), ("알파",))
    ]
    with pytest.raises(KeyError):
        uncovered_expected(EXPECTED, ["없는 표"], MAPPING)


def test_load_expected_real_files():
    for set_name in ("s1", "s2"):
        expected = load_expected(set_name)
        assert expected["schema"] == "golden-spss/1"
        assert expected["tables"]
