"""Excel 숫자 서식: reporting 이 쓴 소수 자리와 같은 표시를 내는 서식 문자열과, 그 서식의 작은 표시기.

내보내기는 다시 반올림하지 않는다. 숫자 셀에는 출처의 전체 정밀도 값을 쓰고, 화면에 보이는
자릿수만 서식으로 맞춘다. 서식은 세 가지뿐이다.

- 소수 0 자리: ``0``
- 소수 d 자리: ``0.000`` (d 개의 0)
- 소수 d 자리, 정수부 0 생략: ``.000;-.000`` (양수 구역, 음수 구역)

``excel_display`` 는 이 세 서식만 해석하는 작은 표시기다. Excel 은 표시할 때 값을 유효숫자
15 자리 십진수로 본 다음 반올림(동점은 0 에서 먼 쪽)한다고 보고 그대로 흉내 낸다. reporting 은
double 의 정확한 2진 값에서 반올림하므로, 둘이 다른 문자열을 내는 칸(예: 2진 값이 동점 바로
아래인 수, 반올림하면 0 이 되는 음수 ``-0.0001`` → reporting ``.000``, Excel ``-.000``)이 있을 수
있다. 그런 칸은 숫자 셀로 쓰지 않고 reporting 문자열을 그대로 텍스트로 쓴다 (xlsx.py).
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Context, Decimal

_SECTION = re.compile(r"(-?)(0?)(?:\.(0+))?")

_CTX = Context(prec=400, rounding=ROUND_HALF_UP)

# 별표·기호 없는 평범한 수 문자열 (reporting 이 낸 수: 20.561, -.062, 320, 1.000)
PLAIN_NUMBER = re.compile(r"-?(?:\d+(?:\.\d+)?|\.\d+)")


def number_format(decimals: int, drop_leading_zero: bool) -> str:
    """reporting 표시와 같은 자릿수를 보이는 Excel 서식 문자열."""
    if isinstance(decimals, bool) or not isinstance(decimals, int) or decimals < 0:
        raise ValueError(f"decimals: 0 이상의 정수여야 함 ({decimals!r})")
    if decimals == 0:
        return "0"
    zeros = "0" * decimals
    if drop_leading_zero:
        return f".{zeros};-.{zeros}"
    return f"0.{zeros}"


def _parse_section(section: str) -> tuple[str, bool, int]:
    m = _SECTION.fullmatch(section)
    if m is None or (m.group(2) == "" and m.group(3) is None):
        raise ValueError(f"지원하지 않는 서식 구역: {section!r}")
    return m.group(1), m.group(2) == "0", len(m.group(3) or "")


def excel_display(value: float | int, fmt: str) -> str:
    """number_format 이 내는 서식으로 Excel 이 보일 문자열 (작은 흉내; 그 세 서식만 지원)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"value: 수여야 함 ({type(value).__name__})")
    sections = fmt.split(";")
    if len(sections) == 1:
        literal, int_zero, decimals = _parse_section(sections[0])
        if literal:
            raise ValueError(f"지원하지 않는 서식: {fmt!r}")
        sign = "-" if value < 0 else ""
    elif len(sections) == 2:
        pos, neg = _parse_section(sections[0]), _parse_section(sections[1])
        if pos[0] != "" or neg[0] != "-":
            raise ValueError(f"지원하지 않는 서식 (양수 구역에 부호 없음, 음수 구역은 '-' 로 시작): {fmt!r}")
        literal, int_zero, decimals = neg if value < 0 else pos
        sign = literal
    else:
        raise ValueError(f"지원하지 않는 서식: {fmt!r}")
    # 유효숫자 15 자리 십진수로 본 다음 반올림
    d = Decimal(format(abs(float(value)), ".15g"))
    q = d.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP, context=_CTX)
    text = format(q, "f")
    int_part, _, frac = text.partition(".")
    if int_part == "0" and not int_zero:
        int_part = ""
    return sign + int_part + (("." + frac) if decimals else "")
