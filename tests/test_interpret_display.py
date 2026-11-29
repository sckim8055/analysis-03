"""T-33 interpret: 표시 일관성 규칙, 조사, 문장 틀 테스트."""

from __future__ import annotations

import re
import string

import pytest

from interpret import templates as T
from interpret.cells import Cell
from interpret.display import p_piece, show_ci_bound, show_p
from interpret.josa import josa
from interpret.paragraph import SYMBOL_TEXTS, fill, sym
from reporting.numfmt import DisplaySettings

C = DisplaySettings()
A = DisplaySettings(p_mode="A")
B = DisplaySettings(p_mode="B")


# ---------------------------------------------------------------------------
# p 와 유의수준
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("p", "alpha", "settings", "text", "fmt"),
    [
        (0.04996, 0.05, C, "p = .04996", "pext:5"),  # .050 / .0500 은 α 와 같아 보임
        (0.0496, 0.05, C, "p = .0496", "pext:4"),  # 티켓 예: .0496 → .050 이면 안 됨
        (0.05, 0.05, C, "p = .050", "ptext:C"),  # 정확히 α: 늘리지 않음 (p < α 아님이 보임)
        (0.050004, 0.05, C, "p = .050004", "pext:6"),
        (0.0504, 0.05, C, "p = .0504", "pext:4"),
        (0.0499999, 0.05, C, "p < .050", "pcap:3"),  # 여섯째 자리로도 같게 보임 → 부등호
        (0.0500001, 0.05, C, "p > .050", "pcap:3"),
        (0.024, 0.05, C, "p = .024", "ptext:C"),
        (0.051, 0.05, C, "p = .051", "ptext:C"),
        (0.00001, 0.05, C, "p < .001", "ptext:C"),
        (0.00001, 0.05, B, "p < .001", "ptext:B"),
        (0.00001, 0.05, A, "p = .000", "ptext:A"),
        (0.0005, 0.001, C, "p = .0005", "pext:4"),  # α = .001 이면 'p < .001' 로는 대소가 안 보임
        (0.0096, 0.01, C, "p = .0096", "pext:4"),
        (1.0, 0.05, C, "p = 1.000", "ptext:C"),
    ],
)
def test_show_p(p, alpha, settings, text, fmt):
    shown = show_p(p, alpha, settings)
    assert (shown.text, shown.fmt) == (text, fmt)


def test_p_piece_italic_and_evidence():
    piece = p_piece(Cell("t/r/p", 0.04996, "p"), 0.05, C)
    assert piece.text == "p = .04996"
    assert piece.italic == ((0, 1),)
    (e,) = piece.evidence
    assert (e.address, e.span, e.fmt, e.value) == ("t/r/p", (0, 10), "pext:5", 0.04996)
    with pytest.raises(ValueError):
        p_piece(Cell("t/r/p", None, None, "n < 3"), 0.05, C)


# ---------------------------------------------------------------------------
# 신뢰구간 한계
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("x", "text", "fmt"),
    [
        (0.00004, "0.00004", "ci:5"),
        (-0.00004, "-0.00004", "ci:5"),
        (0.0004, "0.0004", "ci:4"),
        (-0.0004, "-0.0004", "ci:4"),
        (0.0005, "0.001", "stat:3"),  # 셋째 자리에서 이미 0 이 아님
        (0.0, "0.000", "stat:3"),  # 정확히 0
        (-0.0, "0.000", "stat:3"),
        (0.0000004, "0.000000", None),  # 여섯째 자리로도 0 → 부호 (아래에서 확인)
        (0.123456, "0.123", "stat:3"),
    ],
)
def test_show_ci_bound(x, text, fmt):
    shown = show_ci_bound(x, C)
    if fmt is None:
        assert (shown.text, shown.fmt) == ("+0.000000", "cisign:6")
        assert show_ci_bound(-x, C).text == "-0.000000"
    else:
        assert (shown.text, shown.fmt) == (text, fmt)


# ---------------------------------------------------------------------------
# 조사
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("word", "name", "out"),
    [
        ("직무만족", "은", "은"), ("직무열의", "은", "는"), ("성별", "으로", "로"),
        ("직무만족", "으로", "으로"), ("자기효능감", "이", "이"), ("학교", "과", "와"),
        ("α = .812", "으로", "로"), ("α = .830", "으로", "으로"), ("α = .867", "으로", "로"),
        ("1-2", "은", "는"), ("1", "은", "은"), ("3", "은", "은"), ("Model 4", "을", "를"),
        ("Model 58", "을", "을"), ("72.13%", "이었", "였"), ("1.979", "이었", "였"),
        ("남성(M = 3.947, SD = 1.121)", "과", "과"), ("학교(M = 4.104)", "과", "와"),
        ("X", "은", "는"), ("M", "은", "은"), ("R²", "이", "이"), ("", "은", "은(는)"),
    ],
)
def test_josa(word, name, out):
    assert josa(word, name) == out


def test_josa_unknown():
    with pytest.raises(ValueError):
        josa("가", "에서")


# ---------------------------------------------------------------------------
# 문장 틀
# ---------------------------------------------------------------------------


def _templates():
    return {k: v for k, v in vars(T).items() if k.isupper() and isinstance(v, str)}


def test_templates_have_no_digits_and_known_fields():
    fmt = string.Formatter()
    for name, tpl in _templates().items():
        for literal, field, spec, _conv in fmt.parse(tpl):
            assert not re.search(r"\d", literal), (name, literal)
            if field and field.startswith("_"):
                assert spec == "", name


def test_templates_no_causal_overclaim():
    banned = ("인과", "원인", "야기", "초래", "결정짓", "때문", "입증", "증명")
    for name, tpl in _templates().items():
        assert not any(b in tpl for b in banned), name


def test_fill_rejects_digits_and_marks_symbols():
    with pytest.raises(ValueError):
        fill("가설 1은 {x}", x="a")
    with pytest.raises(KeyError):
        fill("{x}")
    with pytest.raises(ValueError):
        fill("{x:에서}", x="a")
    piece = fill("독립표본 {_t} 검정과 {_chi2} 검정, {a:은}", a="직무만족")
    assert piece.text == "독립표본 t 검정과 χ² 검정, 직무만족은"
    assert [piece.text[s:e] for s, e in piece.italic] == ["t", "χ²"]
    with pytest.raises(ValueError):
        sym("KMO")
    assert SYMBOL_TEXTS >= {"t", "F", "p", "r", "B", "β", "R²", "M", "SD", "N", "n", "χ²", "α", "df"}
