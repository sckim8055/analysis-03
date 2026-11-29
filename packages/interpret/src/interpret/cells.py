"""statcore 결과 형식 v1 dict 에서 셀을 읽는다 (읽기만 하고 계산하지 않는다).

statcore 를 import 하지 않는다 (결과 형식만 쓴다). 주소 형식은 reporting.table.address 와 같다.
"""

from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass
from typing import Any

from reporting.table import address

REASON_MISSING_CELL = "missing_cell"
REASON_RESULT_ERROR = "result_error"


@dataclass(frozen=True)
class Cell:
    """결과 셀 하나의 정확한 값.

    value 가 None 이면 reason 에 이유가 있다: 셀의 reason (엔진이 계산할 수 없었던 이유),
    ``missing_cell`` (결과에 그 셀이 없음), ``result_error:<오류 코드>`` (결과 status 가 error).
    """

    address: str
    value: Any
    kind: str | None = None
    reason: str | None = None

    @property
    def ok(self) -> bool:
        v = self.value
        return (
            isinstance(v, (int, float))
            and not isinstance(v, bool)
            and math.isfinite(v)
        )


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def error_codes(result: dict) -> list[str]:
    return [m.get("code", "") for m in result.get("messages", []) if m.get("level") == "error"]


def is_ok(result: dict) -> bool:
    return result.get("status") == "ok"


def read(result: dict, table_id: str, row, col: str) -> Cell:
    """셀 하나. 없거나 결과가 오류이면 value None 과 이유."""
    row = [str(r) for r in row]
    addr = address(table_id, row, col)
    if not is_ok(result):
        return Cell(addr, None, None, f"{REASON_RESULT_ERROR}:{','.join(error_codes(result))}")
    key = (tuple(_nfc(r) for r in row), _nfc(col))
    for table in result.get("tables", []):
        if table.get("id") != table_id:
            continue
        for cell in table.get("cells", []):
            if (tuple(_nfc(r) for r in cell["row"]), _nfc(cell["col"])) == key:
                value = cell.get("value")
                reason = cell.get("reason")
                if value is None and reason is None:
                    reason = "null"
                return Cell(addr, value, cell.get("kind"), reason)
    return Cell(addr, None, None, REASON_MISSING_CELL)


def rows(result: dict, table_id: str) -> list[tuple[str, ...]]:
    """표의 행 키 (처음 나온 순서, 중복 없음). 표가 없으면 빈 목록."""
    seen: dict[tuple[str, ...], None] = {}
    for table in result.get("tables", []):
        if table.get("id") == table_id:
            for cell in table["cells"]:
                seen.setdefault(tuple(cell["row"]), None)
    return list(seen)


def columns(result: dict, table_id: str) -> list[str]:
    seen: dict[str, None] = {}
    for table in result.get("tables", []):
        if table.get("id") == table_id:
            for cell in table["cells"]:
                seen.setdefault(cell["col"], None)
    return list(seen)


def has_table(result: dict, table_id: str) -> bool:
    return any(t.get("id") == table_id for t in result.get("tables", []))


def option(result: dict, key: str) -> Cell:
    """결과 options 의 값 (주소 ``options/<키>``)."""
    opts = result.get("options", {})
    if key not in opts:
        return Cell(f"options/{key}", None, None, REASON_MISSING_CELL)
    return Cell(f"options/{key}", opts[key], "option", None)
