"""문장 속 수 표시 (모든 반올림은 reporting.numfmt 가 한다) 와 표시 일관성 규칙.

표시 일관성 규칙
- p: 본문 p 를 소수 셋째 자리로 표시했을 때 유의수준 α 의 같은 자리 표시와 같아지면
  (예: 정확한 p = .0496 → ``.050``, α = .05 → ``.050``) 독자가 p 와 α 의 대소를 알 수 없으므로
  넷째, 다섯째, 여섯째 자리까지 늘려 처음으로 다르게 보이는 자리로 쓴다 (``p = .04996``).
  p 가 α 와 정확히 같으면 늘리지 않는다 (``p = .050``: p < α 가 아님이 보인다).
  여섯째 자리로도 같게 보이면 부등호로 쓴다: p < α 이면 ``p < .050``, p > α 이면 ``p > .050``.
  ``p < .001`` (방식 B·C) 은 α > .001 이면 대소가 보이므로 그대로 쓴다.
- 신뢰구간 한계: 설정 자릿수로 ``0.000`` (음수 0 은 numfmt 가 ``0.000`` 으로 냄) 이 되는데
  정확한 값이 0 이 아니면, 0 이 아닌 숫자가 보일 때까지 여섯째 자리까지 늘린다
  (0.00004 → ``0.00004``). 여섯째 자리로도 0 으로 보이면 부호를 붙여 ``+0.000000`` / ``-0.000000``
  으로 쓴다 (0 을 포함하는지가 보이도록). 정확히 0 이면 ``0.000``.

정수부 0 생략: 크기가 1 을 넘을 수 없는 통계 (p, r, β, R², ΔR², α, KMO, 요인 적재량, Cramér's V) 만.
"""

from __future__ import annotations

from dataclasses import dataclass

from reporting import numfmt
from reporting.numfmt import DisplaySettings

from interpret.cells import Cell
from interpret.paragraph import Piece, number, sym

MAX_DECIMALS = 6
P_BASE_DECIMALS = numfmt.P_DECIMALS


def _looks_zero(text: str) -> bool:
    return text.lstrip("+-").replace("0", "").replace(".", "") == ""


@dataclass(frozen=True)
class Shown:
    """표시 문자열과 그 fmt 코드 (interpret.paragraph 참고)."""

    text: str
    fmt: str


def show_p(p: float, alpha: float, settings: DisplaySettings) -> Shown:
    """본문 p 표기 (``p = .024``, ``p < .001``, ``p = .04996``, ``p < .050``). 기호 p 를 포함한다."""
    mode = settings.p_mode
    base = numfmt.fmt_p(p, mode, "text")
    if p < numfmt.P_THRESHOLD and mode in ("B", "C") and alpha > numfmt.P_THRESHOLD:
        return Shown(base, f"ptext:{mode}")
    if p == alpha:
        return Shown(base, f"ptext:{mode}")
    for d in range(P_BASE_DECIMALS, MAX_DECIMALS + 1):
        shown = numfmt.fmt_stat(p, d, drop_leading_zero=True)
        if shown != numfmt.fmt_stat(alpha, d, drop_leading_zero=True):
            if d == P_BASE_DECIMALS:
                if p < numfmt.P_THRESHOLD and mode in ("B", "C"):
                    # α ≤ .001 인데 p < .001 이라 ``p < .001`` 로는 대소가 안 보일 때
                    return Shown(f"p = {shown}", f"pext:{d}")
                return Shown(base, f"ptext:{mode}")
            return Shown(f"p = {shown}", f"pext:{d}")
    op = "<" if p < alpha else ">"
    return Shown(f"p {op} {numfmt.fmt_stat(alpha, P_BASE_DECIMALS, drop_leading_zero=True)}",
                 f"pcap:{P_BASE_DECIMALS}")


def show_ci_bound(x: float, settings: DisplaySettings) -> Shown:
    """신뢰구간 한계 표시 (0 과 구별되게)."""
    d0 = settings.decimals_for("ci_low")
    shown = numfmt.fmt_stat(x, d0)
    if x == 0 or not _looks_zero(shown):
        return Shown(shown, f"stat:{d0}")
    for d in range(d0 + 1, MAX_DECIMALS + 1):
        shown = numfmt.fmt_stat(x, d)
        if not _looks_zero(shown):
            return Shown(shown, f"ci:{d}")
    sign = "-" if x < 0 else "+"
    return Shown(sign + numfmt.fmt_stat(abs(x), MAX_DECIMALS), f"cisign:{MAX_DECIMALS}")


def show_value(value, kind: str | None, settings: DisplaySettings, bounded: bool = False) -> Shown:
    """셀 kind 에 맞는 표시 (p 는 show_p 를 쓴다)."""
    if kind in ("n", "count"):
        return Shown(numfmt.fmt_int(value), "int")
    if kind == "df":
        d = settings.decimals_for("df")
        return Shown(numfmt.fmt_df(value, d), f"df:{d}")
    if kind == "percent":
        d = settings.decimals_for("percent")
        return Shown(numfmt.fmt_percent(value, d), f"pct:{d}")
    if kind in ("ci_low", "ci_high"):
        return show_ci_bound(value, settings)
    d = settings.decimals_for(kind if kind in ("estimate", "se", "statistic") else "other")
    if bounded:
        return Shown(numfmt.fmt_stat(value, d, drop_leading_zero=True), f"bstat:{d}")
    return Shown(numfmt.fmt_stat(value, d), f"stat:{d}")


def plain(value: float) -> Shown:
    """설정 기준값 표시 (예: 2, 7, .40, 10): 값을 정확히 나타내는 가장 짧은 자리 (최대 3자리)."""
    for d in range(0, 4):
        text = numfmt.round_half_up(value, d)
        if float(text) == float(value):
            return Shown(text, f"stat:{d}")
    return Shown(numfmt.round_half_up(value, 3), "stat:3")


# ---------------------------------------------------------------------------
# 조각
# ---------------------------------------------------------------------------


def value_piece(cell: Cell, settings: DisplaySettings, *, bounded: bool = False,
                kind: str | None = None) -> Piece:
    """셀 값 조각 (셀이 ok 여야 함)."""
    if not cell.ok:
        raise ValueError(f"표시할 값이 없음: {cell.address} ({cell.reason})")
    shown = show_value(cell.value, kind or cell.kind, settings, bounded)
    return number(shown.text, cell.address, shown.fmt, cell.value)


def eq_piece(symbol: str, cell: Cell, settings: DisplaySettings, *, bounded: bool = False,
             prefix: str = "") -> Piece:
    """``t = 4.168`` 같은 조각 (기호 기울임). prefix 는 기호 앞의 평문 (예: ``Δ``)."""
    return prefix + sym(symbol) + " = " + value_piece(cell, settings, bounded=bounded)


def p_piece(cell: Cell, alpha: float, settings: DisplaySettings) -> Piece:
    """``p = .024`` 조각 (표시 일관성 규칙 적용). 근거 범위는 ``p`` 기호를 포함한 전체."""
    if not cell.ok:
        raise ValueError(f"표시할 p 가 없음: {cell.address} ({cell.reason})")
    shown = show_p(cell.value, alpha, settings)
    piece = number(shown.text, cell.address, shown.fmt, cell.value)
    return Piece(piece.text, ((0, 1),), piece.evidence)


def ci_piece(low: Cell, high: Cell, settings: DisplaySettings) -> Piece:
    """``[0.056, 0.149]``."""
    return "[" + value_piece(low, settings) + ", " + value_piece(high, settings) + "]"


def setting_piece(name: str, value: float, *, decimals: int | None = None,
                  bounded: bool = False) -> Piece:
    """사용자 설정 기준값 (주소 ``settings/<이름>``). decimals 를 주면 그 자리로 표시한다."""
    if decimals is None:
        shown = plain(value)
    elif bounded:
        shown = Shown(numfmt.fmt_stat(value, decimals, drop_leading_zero=True), f"bstat:{decimals}")
    else:
        shown = Shown(numfmt.fmt_stat(value, decimals), f"stat:{decimals}")
    return number(shown.text, f"settings/{name}", shown.fmt, value)


def option_piece(cell: Cell) -> Piece:
    """결과 options 의 수 (예: 신뢰수준 95, 모형 번호 4)."""
    if not cell.ok:
        raise ValueError(f"표시할 값이 없음: {cell.address}")
    shown = plain(cell.value)
    return number(shown.text, cell.address, shown.fmt, cell.value)


def label_piece(text: str, address: str) -> Piece:
    """행 키 원소를 그대로 쓴 조각 (수가 들어 있을 수 있으므로 근거로 남긴다)."""
    if any(ch.isdigit() for ch in text):
        return number(text, address, "label", text)
    return Piece(text)


def count_piece(n: int, address: str) -> Piece:
    return number(numfmt.fmt_int(n), address, "count", n)


def const_piece(text: str) -> Piece:
    return number(text, f"const/{text}", "const", text)
