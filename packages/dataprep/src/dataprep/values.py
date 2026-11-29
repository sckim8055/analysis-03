"""셀 값 규칙.

- 셀 값은 ``float`` (유한), ``str`` (NFC 정규화), ``None`` (결측) 중 하나다.
  int 는 float 로 바꾼다. bool, NaN, 무한대는 받지 않는다.
- 숫자 해석은 엄격하다: ``[+-]?숫자[.숫자][e지수]`` 꼴만 숫자다
  (앞뒤 공백 허용, 천 단위 구분 기호·nan·inf·'1_000' 은 숫자가 아님).
- 숫자 셀의 '숫자 값'(numeric_value): float 는 그대로, 엄격한 숫자 문자열은 float 로,
  그 밖의 문자열은 None (숫자가 아님). 결측은 별도로 판정한다.
- 코드 표기(format_code): 값 라벨의 키, 내보내기 등에 쓰는 정규 문자열.
  정수인 float 는 정수로('1'), 그 밖의 float 는 repr, 문자열은 그대로.
"""

from __future__ import annotations

import math
import re
import unicodedata

_NUMBER_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def parse_number(text: str) -> float | None:
    """엄격한 숫자 문자열이면 float, 아니면 None."""
    s = text.strip()
    if not _NUMBER_RE.fullmatch(s):
        return None
    value = float(s)
    if not math.isfinite(value):
        return None
    return value


def normalize_cell(value: object) -> float | str | None:
    """외부에서 들어온 값을 셀 값으로 바꾼다. 받을 수 없는 값이면 ValueError."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"bool 은 셀 값으로 쓸 수 없음: {value!r}")
    if isinstance(value, (int, float)):
        v = float(value)
        if not math.isfinite(v):
            raise ValueError(f"유한하지 않은 숫자는 셀 값으로 쓸 수 없음: {value!r}")
        return v
    if isinstance(value, str):
        return nfc(value)
    raise ValueError(f"셀 값은 float, str, None 만 가능: {type(value).__name__}")


def numeric_value(cell: float | str | None) -> float | None:
    """셀의 숫자 값. 결측이거나 숫자로 해석할 수 없으면 None."""
    if cell is None:
        return None
    if isinstance(cell, float):
        return cell
    return parse_number(cell)


def cells_equal(a: object, b: object) -> bool:
    """두 셀 값이 같은가 (타입까지 같아야 함: 1.0 과 '1' 은 다름)."""
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, float) and isinstance(b, float):
        return a == b
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    return False


def format_number(value: float) -> str:
    """정수인 float 는 정수 표기, 그 밖은 repr."""
    if value.is_integer():
        return str(int(value))
    return repr(value)


def format_code(value: object) -> str:
    """값 라벨 키 등에 쓰는 정규 코드 문자열."""
    if isinstance(value, bool):
        raise ValueError(f"bool 은 코드로 쓸 수 없음: {value!r}")
    if isinstance(value, (int, float)):
        v = float(value)
        if not math.isfinite(v):
            raise ValueError(f"유한하지 않은 숫자는 코드로 쓸 수 없음: {value!r}")
        return format_number(v)
    if isinstance(value, str):
        if value == "":
            raise ValueError("빈 문자열은 코드로 쓸 수 없음")
        return nfc(value)
    raise ValueError(f"코드는 숫자 또는 문자열만 가능: {type(value).__name__}")
