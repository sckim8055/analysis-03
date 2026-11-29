"""수 표시 규칙 (반올림, p 값 표기, 유의성 별표).

- 반올림은 double 의 정확한 2진 값(``decimal.Decimal(x)``)을 ROUND_HALF_UP
  (동점은 0 에서 먼 쪽)으로 한 번만 한다. Python 의 ``round`` 나 ``format`` 으로
  반올림하지 않는다. 그래서 0.125 처럼 2진수로 정확한 동점은 올라가고 (``0.13``),
  2.675 처럼 2진 값이 동점보다 조금 작은 수는 내려간다 (``2.67``).
- 음수 0 은 표시하지 않는다 (``-0.000`` → ``0.000``).
- 별표는 언제나 정확한 p 에서 정한다 (표시된 p 문자열에서 정하지 않는다).
"""

from __future__ import annotations

import decimal
import math
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

P_MODES = ("A", "B", "C")
P_WHERE = ("table", "text")
STAR_TARGETS = ("statistic", "beta")

# fmt_p 의 기준: p 표기는 소수 셋째 자리 기준이다.
P_DECIMALS = 3
P_THRESHOLD = 0.001

# fmt_int 의 정수 판정 허용 오차
INT_TOL = 1e-9


def _check_number(x: Any, what: str = "x") -> float | int:
    """유한한 실수(int, float)인지 확인한다. bool, None, 문자열은 오류."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        raise TypeError(f"{what}: 수(int, float)여야 함 ({type(x).__name__})")
    if isinstance(x, float) and not math.isfinite(x):
        raise ValueError(f"{what}: 유한한 수여야 함 ({x!r})")
    return x


def _check_decimals(decimals: Any) -> int:
    if isinstance(decimals, bool) or not isinstance(decimals, int) or decimals < 0:
        raise ValueError(f"decimals: 0 이상의 정수여야 함 ({decimals!r})")
    return decimals


def _quantize(x: float | int, decimals: int) -> Decimal:
    """x 의 정확한 값을 소수 decimals 자리로 ROUND_HALF_UP 한 Decimal (음수 0 없음)."""
    d = Decimal(x)  # float 의 정확한 2진 값 (int 는 그대로)
    # 큰 수도 자릿수가 모자라지 않도록 정밀도를 충분히 잡는다.
    prec = max(28, d.adjusted() + decimals + 5)
    ctx = decimal.Context(prec=prec, rounding=ROUND_HALF_UP)
    q = d.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP, context=ctx)
    if q.is_zero():
        q = q.copy_abs()
    return q


def round_half_up(x: float, decimals: int) -> str:
    """x 의 정확한 2진 값을 소수 decimals 자리로 ROUND_HALF_UP 한 고정 소수 문자열.

    예: 6.25 → ``6.3`` (1자리), 0.125 → ``0.13``, 2.5 → ``3`` (0자리), −0.125 → ``-0.13``,
    1e-20 → ``0.000`` (3자리). 음수 0 은 ``0.000`` 으로 낸다.
    """
    _check_number(x)
    decimals = _check_decimals(decimals)
    # format(Decimal, "f") 는 이미 반올림된 Decimal 을 지수 없이 쓰기만 한다 (반올림하지 않음).
    return format(_quantize(x, decimals), "f")


def _drop_zero(text: str) -> str:
    """``0.953`` → ``.953``, ``-0.062`` → ``-.062``. 그 밖에는 그대로."""
    if text.startswith("0."):
        return text[1:]
    if text.startswith("-0."):
        return "-" + text[2:]
    return text


def fmt_stat(x: float, decimals: int = 3, *, drop_leading_zero: bool = False) -> str:
    """통계량·추정값 표시. 예: 20.561.

    drop_leading_zero=True 이면 (−1, 1) 안의 값은 정수부 0 을 뺀다 (``.953``, ``-.062``).
    반올림해 1.000 이 된 값은 정수부가 0 이 아니므로 그대로 둔다.
    """
    text = round_half_up(x, decimals)
    if drop_leading_zero and -1 < x < 1:
        text = _drop_zero(text)
    return text


def fmt_p(p: float, mode: str = "C", where: str = "table") -> str:
    """p 값 표기.

    정확한 p < .001 일 때
    - A (SPSS 식): 표 ``.000``, 본문 ``p = .000``
    - B (APA 식): 표 ``<.001``, 본문 ``p < .001``
    - C (혼합, 기본): 표 ``.000``, 본문 ``p < .001``
    그 밖에는 모든 방식에서 표 ``.024``, 본문 ``p = .024`` (소수 셋째 자리 ROUND_HALF_UP,
    정수부 0 생략). p 가 정확히 1 이면 ``1.000``.

    표 ``.000`` 과 A 본문의 수는 언제나 p 를 반올림한 값이다. 그래서 .0005 ≤ p < .001 이면
    A·C 표와 A 본문은 반올림 값 ``.001`` 을 낸다 (B 표와 B·C 본문은 ``< .001``).
    """
    _check_number(p, "p")
    if not 0 <= p <= 1:
        raise ValueError(f"p: 0 이상 1 이하여야 함 ({p!r})")
    if mode not in P_MODES:
        raise ValueError(f"mode: {P_MODES} 중 하나여야 함 ({mode!r})")
    if where not in P_WHERE:
        raise ValueError(f"where: {P_WHERE} 중 하나여야 함 ({where!r})")
    rounded = _drop_zero(round_half_up(p, P_DECIMALS))
    small = p < P_THRESHOLD
    if where == "table":
        if small and mode == "B":
            return "<.001"
        return rounded
    if small and mode in ("B", "C"):
        return "p < .001"
    return f"p = {rounded}"


def stars(p_exact: float) -> str:
    """정확한 p 로 정한 유의성 별표: p < .001 ``***``, p < .01 ``**``, p < .05 ``*``, 그 밖 ``""``.

    표시된 p 문자열이 아니라 정확한 값으로 정한다 (p = .0496 → 표시 ``.050``, 별표 ``*``).
    """
    _check_number(p_exact, "p")
    if not 0 <= p_exact <= 1:
        raise ValueError(f"p: 0 이상 1 이하여야 함 ({p_exact!r})")
    if p_exact < 0.001:
        return "***"
    if p_exact < 0.01:
        return "**"
    if p_exact < 0.05:
        return "*"
    return ""


def fmt_percent(x: float, decimals: int = 2) -> str:
    """퍼센트 값(이미 ×100 된 값) 표시. '%' 기호는 붙이지 않는다 (열 머리글에 쓴다)."""
    return round_half_up(x, decimals)


def is_integral(x: float, tol: float = INT_TOL) -> bool:
    """x 가 가장 가까운 정수와 tol 이내이면 True."""
    _check_number(x)
    d = Decimal(x)
    return abs(d - d.to_integral_value(rounding=ROUND_HALF_UP)) <= Decimal(tol)


def fmt_int(x: float) -> str:
    """정수 표시 (n, 빈도). 정수와 1e-9 넘게 다르면 ValueError."""
    _check_number(x)
    if not is_integral(x):
        raise ValueError(f"정수가 아님: {x!r}")
    return round_half_up(x, 0)


def fmt_df(x: float, decimals: int = 3) -> str:
    """자유도 표시: 정확히 정수이면 정수로, 아니면 소수 decimals 자리 (Welch df 등).

    정수 판정은 허용 오차 없이 정확히 한다 (197.9999999 같은 Welch df 를 198 로 숨기지 않음).
    """
    _check_number(x)
    if float(x).is_integer():
        return round_half_up(x, 0)
    return round_half_up(x, decimals)


_DEFAULT_DECIMALS = {
    "estimate": 3,
    "se": 3,
    "statistic": 3,
    "p": P_DECIMALS,
    "percent": 2,
    "df": 3,  # 정수가 아닐 때만 쓴다
    "ci": 3,  # ci_low, ci_high
    "other": 3,
}


@dataclass(frozen=True)
class DisplaySettings:
    """표시 설정.

    - p_mode: ``"A"`` | ``"B"`` | ``"C"`` (기본 C, fmt_p 참고)
    - decimals: 종류별 소수 자리. 키는 estimate, se, statistic, p, percent, df(정수가 아닐 때),
      ci(ci_low·ci_high), other. n·count 는 언제나 정수다. p 는 표기 규칙이 셋째 자리
      기준이므로 3 이어야 한다. 주지 않은 키는 기본값을 쓴다.
    - star_target: ``"statistic"`` (기본, 검정통계량 열에 별표) 또는 ``"beta"``
      (표 명세가 β 열을 지정한 표에서는 β 열에 별표).
    정수부 0 생략(drop_leading_zero)은 설정이 아니라 표 명세의 열마다 지정한다
    (값을 보고 추측하지 않는다).
    """

    p_mode: str = "C"
    decimals: dict = field(default_factory=dict)
    star_target: str = "statistic"

    def __post_init__(self) -> None:
        if self.p_mode not in P_MODES:
            raise ValueError(f"p_mode: {P_MODES} 중 하나여야 함 ({self.p_mode!r})")
        if self.star_target not in STAR_TARGETS:
            raise ValueError(
                f"star_target: {STAR_TARGETS} 중 하나여야 함 ({self.star_target!r})"
            )
        unknown = set(self.decimals) - set(_DEFAULT_DECIMALS)
        if unknown:
            raise ValueError(f"decimals: 알 수 없는 종류 {sorted(unknown)!r}")
        merged = dict(_DEFAULT_DECIMALS)
        for kind, value in self.decimals.items():
            merged[kind] = _check_decimals(value)
        if merged["p"] != P_DECIMALS:
            raise ValueError("decimals['p']: p 표기는 소수 셋째 자리 기준이므로 3 이어야 함")
        object.__setattr__(self, "decimals", merged)

    def decimals_for(self, kind: str) -> int:
        """셀 종류(kind)의 소수 자리. ci_low, ci_high 는 ci 를 쓴다."""
        if kind in ("ci_low", "ci_high"):
            return self.decimals["ci"]
        if kind not in self.decimals:
            raise ValueError(f"소수 자리를 정할 수 없는 종류: {kind!r}")
        return self.decimals[kind]
