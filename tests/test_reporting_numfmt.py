"""T-17 표시 규칙 테스트: 반올림(ROUND_HALF_UP, 정확한 2진 값), p 표기, 별표, 정수·퍼센트."""

from __future__ import annotations

import ast
import math
from decimal import Decimal
from pathlib import Path

import pytest

from reporting import numfmt
from reporting.numfmt import (
    DisplaySettings,
    fmt_df,
    fmt_int,
    fmt_p,
    fmt_percent,
    fmt_stat,
    round_half_up,
    stars,
)

# ---------------------------------------------------------------------------
# round_half_up
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("x", "decimals", "expected"),
    [
        (6.25, 1, "6.3"),  # 6.25 는 2진수로 정확 → 동점 → 올림
        (0.125, 2, "0.13"),  # Python round 는 0.12 (짝수 쪽)
        (2.5, 0, "3"),  # Python round 는 2
        (-0.125, 2, "-0.13"),  # 동점은 0 에서 먼 쪽
        (-2.5, 0, "-3"),
        (1e-20, 3, "0.000"),
        (20.5614, 3, "20.561"),
        (123456789.125, 2, "123456789.13"),
        (7, 3, "7.000"),
        (0.0, 3, "0.000"),
    ],
)
def test_round_half_up_ties_and_examples(x, decimals, expected):
    assert round_half_up(x, decimals) == expected


def test_round_half_up_differs_from_python_round_on_exact_ties():
    # 정확한 동점에서 Python round(짝수 쪽)와 다름을 확인한다.
    assert round_half_up(0.125, 2) != f"{round(0.125, 2):.2f}"
    assert round_half_up(2.5, 0) != str(round(2.5))


def test_round_half_up_uses_exact_binary_value():
    # 2.675 의 2진 값은 2.67499999… 이므로 내려간다 (문자열 '2.675' 의 동점이 아님).
    assert Decimal(2.675) < Decimal("2.675")
    assert round_half_up(2.675, 2) == "2.67"


@pytest.mark.parametrize(
    "x", [0.0005, math.nextafter(0.0005, 0.0), math.nextafter(0.0005, 1.0)]
)
def test_round_half_up_0_0005_follows_decimal(x):
    # 0.0005 근처의 double: 정확한 2진 값이 .0005 이상이면 올림, 미만이면 내림.
    expected = "0.001" if Decimal(x) >= Decimal("0.0005") else "0.000"
    assert round_half_up(x, 3) == expected


def test_0_0005_neighbours_are_on_both_sides():
    # 위 테스트가 양쪽 경우를 모두 검사하는지 확인
    assert Decimal(math.nextafter(0.0005, 0.0)) < Decimal("0.0005")
    assert Decimal(math.nextafter(0.0005, 1.0)) > Decimal("0.0005")


@pytest.mark.parametrize("x", [-0.0, -1e-20, -0.0004, -0.00049999])
def test_no_negative_zero(x):
    assert round_half_up(x, 3) == "0.000"
    assert fmt_stat(x, 3, drop_leading_zero=True) == ".000"


def test_no_negative_zero_integer():
    assert round_half_up(-0.4, 0) == "0"
    assert fmt_int(-0.0) == "0"


def test_round_half_up_many_decimals_no_exponent():
    assert round_half_up(0.0, 10) == "0.0000000000"
    assert round_half_up(1e-12, 15) == "0.000000000001000"
    assert round_half_up(1e22, 1) == "10000000000000000000000.0"


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_round_half_up_rejects_non_finite(bad):
    with pytest.raises(ValueError):
        round_half_up(bad, 3)


@pytest.mark.parametrize("bad", [True, None, "1.0", [1.0]])
def test_round_half_up_rejects_non_numbers(bad):
    with pytest.raises(TypeError):
        round_half_up(bad, 3)


@pytest.mark.parametrize("bad", [-1, 1.5, True, None])
def test_round_half_up_rejects_bad_decimals(bad):
    with pytest.raises(ValueError):
        round_half_up(1.0, bad)


def test_numfmt_does_not_call_round_builtin():
    # 반올림에 Python round 를 쓰지 않는다 (정적 검사).
    tree = ast.parse(Path(numfmt.__file__).read_text(encoding="utf-8"))
    calls = [
        n.func.id
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    ]
    assert "round" not in calls


# ---------------------------------------------------------------------------
# fmt_stat, fmt_percent, fmt_int, fmt_df
# ---------------------------------------------------------------------------


def test_fmt_stat():
    assert fmt_stat(20.5614) == "20.561"
    assert fmt_stat(0.9531, drop_leading_zero=True) == ".953"
    assert fmt_stat(-0.0621, drop_leading_zero=True) == "-.062"
    assert fmt_stat(0.9531) == "0.953"
    assert fmt_stat(-0.0621) == "-0.062"
    # 1 이상은 그대로, 반올림해 1.000 이 되는 값도 정수부가 0 이 아니므로 그대로
    assert fmt_stat(1.5, drop_leading_zero=True) == "1.500"
    assert fmt_stat(0.9996, drop_leading_zero=True) == "1.000"
    assert fmt_stat(-0.9996, drop_leading_zero=True) == "-1.000"
    assert fmt_stat(1.23456, 2) == "1.23"


def test_fmt_percent():
    assert fmt_percent(46.875) == "46.88"  # 2진수로 정확한 동점 → 올림
    assert fmt_percent(100.0) == "100.00"
    assert fmt_percent(33.33333, 1) == "33.3"


def test_fmt_int():
    assert fmt_int(320) == "320"
    assert fmt_int(320.0) == "320"
    assert fmt_int(320.0000000001) == "320"  # 1e-9 이내
    assert fmt_int(-3.0) == "-3"
    with pytest.raises(ValueError):
        fmt_int(320.5)
    with pytest.raises(ValueError):
        fmt_int(320.00001)


def test_fmt_df():
    assert fmt_df(318) == "318"
    assert fmt_df(318.0) == "318"
    assert fmt_df(310.48917) == "310.489"
    # 정수 판정은 정확히 한다: Welch df 가 정수에 아주 가까워도 소수로 낸다.
    assert fmt_df(197.9999999999) == "198.000"
    assert fmt_df(5.5, 1) == "5.5"


# ---------------------------------------------------------------------------
# fmt_p
# ---------------------------------------------------------------------------

# (p, 방식) → (표, 본문)
P_CASES = {
    0.0: {
        "A": (".000", "p = .000"),
        "B": ("<.001", "p < .001"),
        "C": (".000", "p < .001"),
    },
    0.0004: {
        "A": (".000", "p = .000"),
        "B": ("<.001", "p < .001"),
        "C": (".000", "p < .001"),
    },
    # .0005 ≤ p < .001: 표의 수는 반올림 값 .001 (티켓과 다른 점: 최종 보고 3 참고).
    # '< .001' 판정은 정확한 p 로 한다 (B 표, B·C 본문).
    0.0009999: {
        "A": (".001", "p = .001"),
        "B": ("<.001", "p < .001"),
        "C": (".001", "p < .001"),
    },
    0.001: {
        "A": (".001", "p = .001"),
        "B": (".001", "p = .001"),
        "C": (".001", "p = .001"),
    },
    0.024: {
        "A": (".024", "p = .024"),
        "B": (".024", "p = .024"),
        "C": (".024", "p = .024"),
    },
    0.0496: {
        "A": (".050", "p = .050"),
        "B": (".050", "p = .050"),
        "C": (".050", "p = .050"),
    },
    0.0115: {  # 2진 값이 .0115 보다 조금 작다 → .011
        "A": (".011", "p = .011"),
        "B": (".011", "p = .011"),
        "C": (".011", "p = .011"),
    },
    1.0: {
        "A": ("1.000", "p = 1.000"),
        "B": ("1.000", "p = 1.000"),
        "C": ("1.000", "p = 1.000"),
    },
}


@pytest.mark.parametrize("p", list(P_CASES))
@pytest.mark.parametrize("mode", ["A", "B", "C"])
def test_fmt_p_modes(p, mode):
    table, text = P_CASES[p][mode]
    assert fmt_p(p, mode, "table") == table
    assert fmt_p(p, mode, "text") == text


def test_fmt_p_0_0115_is_below_tie():
    assert Decimal(0.0115) < Decimal("0.0115")


def test_fmt_p_default_mode_is_c():
    assert fmt_p(0.0) == ".000"
    assert fmt_p(0.0, where="text") == "p < .001"


@pytest.mark.parametrize("bad", [-0.0001, 1.0001])
def test_fmt_p_rejects_out_of_range(bad):
    with pytest.raises(ValueError):
        fmt_p(bad, "C", "table")


def test_fmt_p_rejects_bad_mode_and_where():
    with pytest.raises(ValueError):
        fmt_p(0.5, "D", "table")
    with pytest.raises(ValueError):
        fmt_p(0.5, "C", "cell")


# ---------------------------------------------------------------------------
# stars
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("p", "expected"),
    [
        (0.0, "***"),
        (0.0009999, "***"),
        (0.001, "**"),
        (0.0099999, "**"),
        (0.01, "*"),
        (0.0496, "*"),  # 표시는 .050 이지만 별표는 정확한 p 로
        (0.04999999, "*"),
        (0.05, ""),
        (0.0504, ""),  # 표시는 .050, 별표 없음
        (1.0, ""),
    ],
)
def test_stars_from_exact_p(p, expected):
    assert stars(p) == expected


def test_stars_not_from_rounded_text():
    # 같은 표시 문자열 .050 이라도 정확한 p 에 따라 별표가 다르다.
    assert fmt_p(0.0496) == fmt_p(0.0504) == ".050"
    assert stars(0.0496) == "*"
    assert stars(0.0504) == ""
    # 표시 .010 인데 정확한 p 는 .01 미만
    assert fmt_p(0.00996) == ".010"
    assert stars(0.00996) == "**"


def test_stars_rejects_bad_input():
    with pytest.raises(ValueError):
        stars(1.5)
    with pytest.raises(TypeError):
        stars(None)


# ---------------------------------------------------------------------------
# DisplaySettings
# ---------------------------------------------------------------------------


def test_display_settings_defaults():
    s = DisplaySettings()
    assert s.p_mode == "C"
    assert s.star_target == "statistic"
    assert s.decimals_for("estimate") == 3
    assert s.decimals_for("se") == 3
    assert s.decimals_for("statistic") == 3
    assert s.decimals_for("p") == 3
    assert s.decimals_for("percent") == 2
    assert s.decimals_for("df") == 3
    assert s.decimals_for("ci_low") == s.decimals_for("ci_high") == 3
    assert s.decimals_for("other") == 3


def test_display_settings_override_and_validation():
    s = DisplaySettings(p_mode="B", decimals={"estimate": 2}, star_target="beta")
    assert s.decimals_for("estimate") == 2
    assert s.decimals_for("se") == 3
    with pytest.raises(ValueError):
        DisplaySettings(p_mode="X")
    with pytest.raises(ValueError):
        DisplaySettings(star_target="t")
    with pytest.raises(ValueError):
        DisplaySettings(decimals={"unknown": 2})
    with pytest.raises(ValueError):
        DisplaySettings(decimals={"p": 4})
    with pytest.raises(ValueError):
        DisplaySettings(decimals={"se": -1})
    with pytest.raises(ValueError):
        s.decimals_for("n")  # n 은 언제나 정수
