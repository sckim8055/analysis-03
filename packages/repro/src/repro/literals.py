"""사용자 문자열 정리와 SPSS 문자열 리터럴, 숫자 표기.

사용자 문자열(변수 이름·라벨·값 라벨·제목 등)은 신택스에 코드로 들어가지 않는다.
들어갈 때는 반드시 ``quote()`` 로 만든 작은따옴표 리터럴로만 들어간다.

- ``clean_text``: NFC 정규화 후 제어 문자(Cc), 서식 문자(Cf: 너비 없는 문자·양방향 제어 등),
  줄·문단 구분자(Zl, Zp), 서로게이트(Cs)를 지운다. CR/LF/탭도 지워진다.
- ``truncate_utf8``: UTF-8 바이트 길이로 자르되 글자 중간에서 자르지 않는다.
- ``quote``: clean_text → 120 바이트로 자름 → ``'`` 를 ``''`` 로 겹침 → 작은따옴표로 감쌈.
  길이 제한은 겹치기 전 값(SPSS 가 받는 문자열 값)에 적용한다.
- ``spss_number``: 유한한 실수를 SPSS 숫자 표기로 (정수는 정수, 나머지는 지수 없는 소수).
"""

from __future__ import annotations

import math
import unicodedata
from decimal import Decimal

from repro.errors import ReproError

LITERAL_MAX_BYTES = 120
_REMOVED_CATEGORIES = frozenset({"Cc", "Cf", "Zl", "Zp", "Cs"})


def clean_text(text: str) -> str:
    """NFC 정규화 후 제어·서식·줄 구분 문자를 지운 문자열."""
    if not isinstance(text, str):
        raise ReproError("not_text", f"문자열이 아님: {type(text).__name__}")
    text = unicodedata.normalize("NFC", text)
    return "".join(ch for ch in text if unicodedata.category(ch) not in _REMOVED_CATEGORIES)


def truncate_utf8(text: str, max_bytes: int) -> str:
    """UTF-8 로 max_bytes 바이트 이하가 되게 자른다 (글자 단위)."""
    data = text.encode("utf-8")
    if len(data) <= max_bytes:
        return text
    return data[:max_bytes].decode("utf-8", errors="ignore")


def safe_text(text: str, max_bytes: int) -> str:
    """clean_text 후 max_bytes 로 자른 문자열 (.sav 라벨, README 등)."""
    return truncate_utf8(clean_text(text), max_bytes)


def quote(text: str) -> str:
    """사용자 문자열을 안전한 SPSS 작은따옴표 리터럴로 만든다."""
    value = safe_text(text, LITERAL_MAX_BYTES)
    return "'" + value.replace("'", "''") + "'"


def spss_number(value: float) -> str:
    """유한한 실수의 SPSS 숫자 표기. 정수는 '8', 그 밖은 지수 없는 최단 왕복 소수 '0.05'."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ReproError("not_number", f"숫자가 아님: {value!r}")
    v = float(value)
    if not math.isfinite(v):
        raise ReproError("not_finite", f"유한하지 않은 숫자: {value!r}")
    if v == 0.0:
        return "0"
    if v.is_integer():
        return str(int(v))
    text = format(Decimal(repr(v)), "f")
    return text
