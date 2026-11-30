"""xlsx·docx 작성기가 함께 쓰는 문자 정리 (T-43).

XML 1.0 에 쓸 수 없는 문자(제어 문자 U+0000–U+0008, U+000B, U+000C, U+000E–U+001F, 홀로 쓴 서로게이트
U+D800–U+DFFF, U+FFFE, U+FFFF)가 열 이름·셀 값에 있으면 openpyxl·python-docx 가 예외를 던져 tables.xlsx /
tables.docx / step.xlsx 내보내기가 500 으로 실패했다. 모든 작성기는 문자열을 쓰기 전에 이 모듈을 거친다.

- ``xml_safe(text)`` → (바꾼 문자열, 바꾼 문자 수). 쓸 수 없는 문자 하나를 U+FFFD(�) 하나로 바꾼다 (지우지 않음:
  글자 수와 위치가 보이도록). 탭·줄바꿈·캐리지 리턴은 XML 에 쓸 수 있으므로 그대로 둔다.
- ``Sanitizer``: 바꾼 문자 수를 세며 문자열을 정리한다 (문서 하나·시트 하나 단위로 쓴다).
- ``sanitize_table(table, extra=0)``: 표의 제목·머리글·칸·각주를 정리한 새 Table. 바꾼 문자가 있으면 (extra 는
  그 표에 딸린 문단에서 바꾼 수) 각주 ``replaced_note(n)`` 를 덧붙인다.

수식 주입 방지는 reporting.table 의 규칙(``formula_like``)을 쓰고, xlsx 는 따옴표 문자를 넣지 않고 셀 서식의
quotePrefix 로 막는다 (exporting.xlsx).
"""

from __future__ import annotations

import dataclasses
import re

from reporting.table import Row, Table

REPLACEMENT = "�"
_XML_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]")


def replaced_note(n: int) -> str:
    return f"문서에 쓸 수 없는 제어 문자 {n}개를 '{REPLACEMENT}'(U+FFFD)로 바꿈"


def xml_safe(text: str) -> tuple[str, int]:
    if not isinstance(text, str):
        raise TypeError(f"문자열이어야 함 ({type(text).__name__})")
    out, n = _XML_ILLEGAL.subn(REPLACEMENT, text)
    return out, n


class Sanitizer:
    """바꾼 문자 수를 세는 정리기. ``san(text)`` → 정리한 문자열."""

    def __init__(self) -> None:
        self.count = 0

    def __call__(self, text: str) -> str:
        out, n = xml_safe(text)
        self.count += n
        return out


def sanitize_table(table: Table, extra: int = 0) -> Table:
    san = Sanitizer()
    columns = [dataclasses.replace(c, header=san(c.header)) for c in table.columns]
    rows = [Row(tuple(dataclasses.replace(cell, text=san(cell.text)) for cell in row.cells)) for row in table.rows]
    notes = [san(n) for n in table.notes]
    title = san(table.title)
    total = san.count + int(extra)
    if total:
        notes.append(replaced_note(total))
    return Table(title, columns, rows, notes)
