"""T-06 척도 점수 (역문항 뒤집기, 문항 평균) 테스트."""

from __future__ import annotations

import numpy as np
import pytest

from golden_data import raw
from statcore.scores import reverse_code, scale_score


def test_reverse_code_formula():
    x = np.array([1.0, 2.0, 7.0])
    np.testing.assert_array_equal(reverse_code(x, 1, 7), [7.0, 6.0, 1.0])
    np.testing.assert_array_equal(reverse_code([1, 3, 5], 1, 5), [5.0, 3.0, 1.0])
    np.testing.assert_array_equal(reverse_code([0, 4], 0, 4), [4.0, 0.0])


def test_reverse_twice_restores():
    rng = np.random.default_rng(20261129)
    x = rng.integers(1, 8, size=500).astype(float)
    np.testing.assert_array_equal(reverse_code(reverse_code(x, 1, 7), 1, 7), x)


def test_reverse_code_does_not_modify_input():
    x = np.array([1.0, 2.0, 3.0])
    before = x.copy()
    out = reverse_code(x, 1, 5)
    np.testing.assert_array_equal(x, before)
    assert not np.shares_memory(out, x)


def test_reverse_code_rejects_nan_and_out_of_range():
    with pytest.raises(ValueError):
        reverse_code([1.0, np.nan], 1, 5)
    with pytest.raises(ValueError):
        reverse_code([1.0, 6.0], 1, 5)
    with pytest.raises(ValueError):
        reverse_code([1.0], 5, 1)


def test_scale_score_mean_with_reverse():
    items = {"a": [1, 2, 7], "b": [2, 2, 1], "c": [7, 6, 1]}
    # c 를 뒤집으면 [1, 2, 7]
    out = scale_score(items, reverse=["c"], scale_min=1, scale_max=7)
    np.testing.assert_allclose(out, [(1 + 2 + 1) / 3, 2.0, (7 + 1 + 7) / 3], rtol=0, atol=1e-15)


def test_scale_score_matches_sps_definition_s1():
    # golden_s1.sps: COMPUTE xa3r = 8 - xa3. COMPUTE xa = MEAN(xa1, xa2, xa3r, xa4).
    d = raw("s1")
    xa3r = 8 - d["xa3"]
    manual = (d["xa1"] + d["xa2"] + xa3r + d["xa4"]) / 4
    out = scale_score(
        {k: d[k] for k in ("xa1", "xa2", "xa3", "xa4")}, ["xa3"], 1, 7
    )
    np.testing.assert_allclose(out, manual, rtol=0, atol=1e-14)


def test_scale_score_does_not_modify_raw():
    a = np.array([1.0, 2.0, 3.0])
    b = np.array([3.0, 2.0, 1.0])
    a0, b0 = a.copy(), b.copy()
    scale_score({"a": a, "b": b}, reverse=["b"], scale_min=1, scale_max=3)
    np.testing.assert_array_equal(a, a0)
    np.testing.assert_array_equal(b, b0)


@pytest.mark.parametrize(
    "items, reverse",
    [
        ({}, ()),  # 문항 없음
        ({"a": [1.0, np.nan]}, ()),  # 결측
        ({"a": [1.0, 2.0], "b": [1.0]}, ()),  # 길이 다름
        ({"a": [1.0, 6.0]}, ()),  # 범위 밖
        ({"a": [0.0, 2.0]}, ()),  # 범위 밖
        ({"a": [1.0, 2.0]}, ("z",)),  # 없는 역문항
        ({"a": [1.0, 2.0]}, "a"),  # 문자열 하나
        ({"a": [[1.0, 2.0]]}, ()),  # 2차원
    ],
)
def test_scale_score_errors(items, reverse):
    with pytest.raises(ValueError):
        scale_score(items, reverse, 1, 5)


def test_scale_score_invalid_scale():
    with pytest.raises(ValueError):
        scale_score({"a": [1.0]}, (), 5, 5)
