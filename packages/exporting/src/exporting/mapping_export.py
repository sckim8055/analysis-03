"""변수 매핑표 엑셀 (T-41, 계획서 4.4 "엑셀 다운로드: 매핑표"; 계산 없음).

``mapping_rows(mapping, measurement=None)``: 행마다 (변수 종류, 변수, 하위요인, 문항, 레이블, 역문항, 측정 모형 제외).
척도 변수는 문항마다 한 행 (레이블은 하위요인 레이블, 없으면 변수 레이블), 열 변수(kind column)는 한 행
(종류 = ``column:<type>``, 하위요인·문항 칸은 비움, 문항 칸에 열 이름). 측정 모형 제외는 measurement 문서의
excluded 에 있는 문항이면 "예".
``mapping_to_xlsx(mapping, buf, measurement=None)``: 시트 ``매핑표`` 하나 (머리글 + 행; 모든 칸은 텍스트).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from exporting._common import FIXED_CREATED
from exporting.textsafe import Sanitizer, replaced_note
from exporting.xlsx import BOLD, _new_workbook, _save, _set_text

SHEET = "매핑표"
HEADER = ("변수 종류", "변수", "하위요인", "문항", "레이블", "역문항", "측정 모형 제외")


def mapping_rows(mapping: Mapping, measurement: Mapping | None = None) -> list[tuple[str, ...]]:
    excluded = {e["item"] for e in (measurement or {}).get("excluded") or []}
    rows = []
    for v in mapping["variables"]:
        for sf in v["sub_factors"]:
            label = sf.get("label") or v.get("label") or ""
            for it in sf["items"]:
                rows.append((v.get("type") or "", v["name"], sf["name"], it["name"], label,
                             "예" if it.get("reverse") else "", "예" if it["name"] in excluded else ""))
    for c in mapping.get("columns") or []:
        rows.append((f"column:{c['type']}", c["name"], "", c["name"], c.get("label") or "", "", ""))
    return rows


def mapping_to_xlsx(mapping: Mapping, path_or_buffer, measurement: Mapping | None = None, *,
                    created: datetime = FIXED_CREATED) -> int:
    """매핑표를 쓴다. 쓴 행 수(머리글 제외)를 돌려준다."""
    wb = _new_workbook(created)
    ws = wb.active
    ws.title = SHEET
    for j, h in enumerate(HEADER, start=1):
        _set_text(ws, 1, j, h).font = BOLD
    rows = mapping_rows(mapping, measurement)
    san = Sanitizer()
    for i, row in enumerate(rows, start=2):
        for j, text in enumerate(row, start=1):
            _set_text(ws, i, j, san(text))
    if san.count:  # T-43: 제어 문자를 바꾼 수를 표 아래에 적는다
        _set_text(ws, len(rows) + 3, 1, replaced_note(san.count))
    _save(wb, path_or_buffer, created)
    return len(rows)


__all__ = ["HEADER", "SHEET", "mapping_rows", "mapping_to_xlsx"]
