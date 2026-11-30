"""SPSS 배치 시트: 결과 셀을 SPSS 22 (한국어) 피벗 표와 같은 모양으로 늘어놓는다 (계산 없음).

배치(SpssLayout)는 선언적 설명이다.
- title: SPSS 가 보이는 표 제목 (한국어)
- label_headers: 행 이름표 열의 머리글 (SPSS 모서리; 예: 회귀 계수의 ``모형``)
- column_headers: 데이터 열마다 머리글 (바깥 → 안쪽; 예: ``("비표준 계수", "B")``)
- rows: 행마다 이름표와, 데이터 열마다 결과 셀 주소 (``<표 id>/<행>/<열>``, reporting.table.address
  형식) 또는 None (SPSS 에서도 빈 칸)

``spss_layout_to_xlsx`` 는 첫 시트에 그 배치대로 전체 정밀도 값을 숫자 셀(일반 서식)로 쓰고,
둘째 시트 ``대응`` 에 넘겨받은 논문 표(reporting.table.Table)의 칸마다 출처 주소(Cell.source)가
SPSS 배치 시트의 어느 칸인지 적는다.

이 모듈의 배치 함수 (S1·S2 골든의 SPSS 표 제목·머리글과 같게):
- ``item_total_layout``: RELIABILITY /SUMMARY=TOTAL 의 항목 총계 통계
- ``coefficients_layout``: REGRESSION 계수 (/STATISTICS COEFF TOL)
- ``descriptives_layout``: DESCRIPTIVES 기술통계. SPSS 의 ``유효한 N(목록별)`` 행은 결과에 그
  셀이 없어서 넣지 않는다.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from openpyxl.styles import Alignment, Border
from openpyxl.utils import get_column_letter
from reporting.table import Table, address, table_rows

from exporting._common import FIXED_CREATED
from exporting.textsafe import replaced_note, sanitize_table, xml_safe
from exporting.xlsx import (
    BOLD,
    THIN,
    _new_workbook,
    _save,
    _set_text,
    unique_sheet_names,
)

MAPPING_SHEET = "대응"
DEFAULT_DECIMALS = 3  # T-41: SPSS 피벗 표의 대부분 통계량 기본 표시 (소수 셋째 자리, 1 미만은 정수부 0 생략)
MAPPING_HEADER = ("표", "표 행", "행 이름", "열 머리글", "표시", "출처 주소", "SPSS 배치 칸")
NOT_IN_LAYOUT = "(SPSS 배치에 없음)"


@dataclass(frozen=True)
class LayoutRow:
    labels: tuple[str, ...]
    cells: tuple[str | None, ...]


@dataclass(frozen=True)
class SpssLayout:
    title: str
    label_headers: tuple[str, ...]
    column_headers: tuple[tuple[str, ...], ...]
    rows: tuple[LayoutRow, ...]
    sheet_name: str | None = None  # None 이면 title
    # T-41: 데이터 열마다 SPSS 기본 표시 소수 자리 (None 이면 모두 DEFAULT_DECIMALS; 0 = 개수, 소수 없음)
    decimals: tuple[int, ...] | None = None
    # 결과 셀 주소 → 이 배치의 (행 번호, 데이터 열 번호) (0부터). __post_init__ 이 만든다.
    positions: Mapping[str, tuple[int, int]] = field(default_factory=dict, compare=False)

    def __post_init__(self) -> None:
        if not self.column_headers:
            raise ValueError("column_headers: 열이 하나 이상 있어야 함")
        for h in self.column_headers:
            if not h:
                raise ValueError("column_headers: 빈 머리글 튜플")
        pos: dict[str, tuple[int, int]] = {}
        for i, row in enumerate(self.rows):
            if len(row.labels) != len(self.label_headers):
                raise ValueError(f"rows[{i}].labels: label_headers 와 개수가 다름")
            if len(row.cells) != len(self.column_headers):
                raise ValueError(f"rows[{i}].cells: column_headers 와 개수가 다름")
            for j, addr in enumerate(row.cells):
                if addr is None:
                    continue
                if addr in pos:
                    raise ValueError(f"결과 셀 주소가 배치에 두 번 나옴: {addr}")
                pos[addr] = (i, j)
        object.__setattr__(self, "positions", pos)
        if self.decimals is not None and len(self.decimals) != len(self.column_headers):
            raise ValueError("decimals: column_headers 와 개수가 다름")

    def decimals_for(self, col_index: int) -> int:
        return DEFAULT_DECIMALS if self.decimals is None else self.decimals[col_index]


# ---------------------------------------------------------------------------
# 결과 읽기 (계산 없음)
# ---------------------------------------------------------------------------


def _cell_index(result: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for table in result.get("tables", []):
        for cell in table["cells"]:
            out[address(table["id"], cell["row"], cell["col"])] = cell
    return out


def _require_ok(result: dict) -> None:
    if result.get("status") != "ok":
        codes = [m.get("code") for m in result.get("messages", []) if m.get("level") == "error"]
        raise ValueError(f"오류 결과는 SPSS 배치로 쓸 수 없음 ({', '.join(map(str, codes))})")


def _addr_if_present(index: Mapping[str, dict], table_id: str, row, col: str) -> str | None:
    addr = address(table_id, row, col)
    return addr if addr in index else None


# ---------------------------------------------------------------------------
# 배치 함수
# ---------------------------------------------------------------------------

ITEM_TOTAL_COLUMNS = (
    (("항목 삭제 시 척도 평균",), "scale_mean_if_deleted"),
    (("항목 삭제 시 척도 분산",), "scale_variance_if_deleted"),
    (("수정된 항목 총계 상관",), "corrected_item_total_r"),
    (("항목 삭제 시 Cronbach의 알파",), "alpha_if_deleted"),
)


def item_total_layout(result: dict, item_labels: Mapping[str, str] | None = None) -> SpssLayout:
    """항목 총계 통계 (statcore.reliability.cronbach_alpha).

    item_labels: 결과 행 이름 → SPSS 행 이름 (예: 역문항을 COMPUTE 로 만든 ``xa3`` → ``xa3r``).
    """
    _require_ok(result)
    index = _cell_index(result)
    labels = dict(item_labels or {})
    rows = tuple(
        LayoutRow(
            (labels.get(key[0], key[0]),),
            tuple(_addr_if_present(index, "item_total", key, col) for _, col in ITEM_TOTAL_COLUMNS),
        )
        for key in table_rows(result, "item_total")
    )
    return SpssLayout(
        title="항목 총계 통계",
        label_headers=("",),
        column_headers=tuple(h for h, _ in ITEM_TOTAL_COLUMNS),
        rows=rows,
    )


COEFFICIENT_COLUMNS = (
    (("비표준 계수", "B"), "b"),
    (("비표준 계수", "표준 오차"), "se"),
    (("표준 계수", "베타"), "beta"),
    (("t",), "t"),
    (("유의수준",), "p"),
    (("공선성 통계", "허용 오차"), "tolerance"),
    (("공선성 통계", "VIF"), "vif"),
)
CONSTANT = "(constant)"  # statcore.regression.CONSTANT 와 같은 문자열


COLLINEARITY_COLUMNS = ("tolerance", "vif")


def coefficients_layout(result: dict, *, collinearity: bool = True) -> SpssLayout:
    """REGRESSION 계수 (statcore.regression.hierarchical_regression). 상수항은 ``(상수)``.

    상수항의 베타·공차·VIF 처럼 결과에 셀이 없는 칸은 SPSS 에서도 빈 칸이다.
    collinearity=False 이면 공선성 통계 열을 뺀다 (SPSS 는 /STATISTICS 에 TOL 이 있을 때만 냄).
    """
    _require_ok(result)
    index = _cell_index(result)
    columns = [
        (h, col) for h, col in COEFFICIENT_COLUMNS if collinearity or col not in COLLINEARITY_COLUMNS
    ]
    rows = tuple(
        LayoutRow(
            (key[0], "(상수)" if key[1] == CONSTANT else key[1]),
            tuple(_addr_if_present(index, "coefficients", key, col) for _, col in columns),
        )
        for key in table_rows(result, "coefficients")
    )
    return SpssLayout(
        title="계수",
        label_headers=("모형", ""),
        column_headers=tuple(h for h, _ in columns),
        rows=rows,
    )


DESCRIPTIVES_COLUMNS = (
    (("N", "통계"), "n"),
    (("최소값", "통계"), "min"),
    (("최대값", "통계"), "max"),
    (("평균", "통계"), "mean"),
    (("표준 편차", "통계"), "sd"),
    (("왜도", "통계"), "skewness"),
    (("왜도", "표준 오차"), "skewness_se"),
    (("첨도", "통계"), "kurtosis"),
    (("첨도", "표준 오차"), "kurtosis_se"),
)


def descriptives_layout(result: dict) -> SpssLayout:
    """DESCRIPTIVES 기술통계 (statcore.descriptives.descriptives). ``유효한 N(목록별)`` 행은 없음."""
    _require_ok(result)
    index = _cell_index(result)
    rows = tuple(
        LayoutRow(
            (key[0],),
            tuple(_addr_if_present(index, "descriptives", key, col) for _, col in DESCRIPTIVES_COLUMNS),
        )
        for key in table_rows(result, "descriptives")
    )
    return SpssLayout(
        title="기술통계",
        label_headers=("",),
        column_headers=tuple(h for h, _ in DESCRIPTIVES_COLUMNS),
        rows=rows,
        decimals=tuple(0 if col == "n" else DEFAULT_DECIMALS for _h, col in DESCRIPTIVES_COLUMNS),
    )


# ---------------------------------------------------------------------------
# 시트 쓰기
# ---------------------------------------------------------------------------


def layout_geometry(layout: SpssLayout) -> tuple[int, int]:
    """(머리글 행 수, 이름표 열 수). 첫 머리글 행은 2, 본문 첫 행은 2 + 머리글 행 수."""
    return max(len(h) for h in layout.column_headers), len(layout.label_headers)


def layout_cell_ref(layout: SpssLayout, row_index: int, col_index: int) -> str:
    """배치의 (행, 데이터 열) (0부터) 이 SPSS 배치 시트에서 놓이는 칸 (예: ``D5``)."""
    depth, nlab = layout_geometry(layout)
    return f"{get_column_letter(nlab + col_index + 1)}{2 + depth + row_index}"


def _write_headers(ws, layout: SpssLayout) -> None:
    depth, nlab = layout_geometry(layout)
    top, bottom = 2, 1 + depth
    for k, text in enumerate(layout.label_headers, start=1):
        c = _set_text(ws, top, k, text)
        c.font = BOLD
        if depth > 1:
            ws.merge_cells(start_row=top, start_column=k, end_row=bottom, end_column=k)
    ncols = len(layout.column_headers)
    for level in range(depth):
        j = 0
        while j < ncols:
            h = layout.column_headers[j]
            if level >= len(h):
                j += 1
                continue
            if len(h) == 1 and level == 0:
                col = nlab + j + 1
                c = _set_text(ws, top, col, h[0])
                c.font = BOLD
                c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                if depth > 1:
                    ws.merge_cells(start_row=top, start_column=col, end_row=bottom, end_column=col)
                j += 1
                continue
            # 같은 바깥 머리글이 이어지는 열을 하나로 합친다 (안쪽 수준은 각자)
            end = j
            if level < len(h) - 1:
                while (
                    end + 1 < ncols
                    and len(layout.column_headers[end + 1]) > level + 1
                    and layout.column_headers[end + 1][: level + 1] == h[: level + 1]
                ):
                    end += 1
            col = nlab + j + 1
            c = _set_text(ws, top + level, col, h[level])
            c.font = BOLD
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            if end > j:
                ws.merge_cells(
                    start_row=top + level, start_column=col, end_row=top + level, end_column=nlab + end + 1
                )
            j = end + 1
    total = nlab + ncols
    for k in range(1, total + 1):
        ws.cell(row=top, column=k).border = Border(top=THIN)
        ws.cell(row=bottom, column=k).border = Border(
            top=THIN if bottom == top else None, bottom=THIN
        )


def _write_layout_sheet(ws, result: dict, layout: SpssLayout) -> None:
    index = _cell_index(result)
    depth, nlab = layout_geometry(layout)
    _set_text(ws, 1, 1, layout.title).font = BOLD
    _write_headers(ws, layout)
    first = 2 + depth
    previous: tuple[str, ...] | None = None
    for i, row in enumerate(layout.rows):
        r = first + i
        # 피벗 표처럼 바깥 이름표는 바뀔 때만 보인다 (가장 안쪽 이름표는 언제나)
        for k, label in enumerate(row.labels):
            same_outer = previous is not None and previous[: k + 1] == row.labels[: k + 1]
            if k < nlab - 1 and same_outer:
                continue
            if label != "":
                _set_text(ws, r, k + 1, label)
        previous = row.labels
        for j, addr in enumerate(row.cells):
            if addr is None:
                continue
            cell = index.get(addr)
            if cell is None:
                raise ValueError(f"결과에 셀이 없음: {addr}")
            value = cell["value"]
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"수가 아닌 셀: {addr} ({value!r})")
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"유한하지 않은 값: {addr} ({value!r})")
            ws.cell(row=r, column=nlab + j + 1).value = value  # 전체 정밀도, 일반 서식
    if layout.rows:
        last = first + len(layout.rows) - 1
        for k in range(1, nlab + len(layout.column_headers) + 1):
            ws.cell(row=last, column=k).border = Border(bottom=THIN)


def _row_label(table: Table, row) -> str:
    return " / ".join(c.text for c in row.cells if c.source is None and c.text != "")


def _write_mapping_sheet(ws, layout: SpssLayout, tables: Sequence[Table]) -> None:
    for j, text in enumerate(MAPPING_HEADER, start=1):
        _set_text(ws, 1, j, text).font = BOLD
    r = 2
    for table in tables:
        for i, row in enumerate(table.rows, start=1):
            label = _row_label(table, row)
            for j, cell in enumerate(row.cells):
                if cell.source is None:
                    continue
                pos = layout.positions.get(cell.source)
                ref = NOT_IN_LAYOUT if pos is None else layout_cell_ref(layout, *pos)
                values = (table.title, None, label, table.columns[j].header, cell.text, cell.source, ref)
                for k, v in enumerate(values, start=1):
                    if k == 2:
                        ws.cell(row=r, column=k).value = i
                    else:
                        _set_text(ws, r, k, v)
                r += 1


def spss_layout_to_xlsx(
    result: dict,
    layout: SpssLayout,
    path_or_buffer,
    *,
    tables: Sequence[Table] = (),
    created: datetime = FIXED_CREATED,
) -> list[str]:
    """SPSS 배치 시트와 ``대응`` 시트를 쓴다. 쓴 시트 이름 목록을 돌려준다.

    tables: 같은 결과를 렌더링한 논문 표들. 칸마다 출처 주소가 배치의 어느 칸인지 ``대응`` 에 적는다
    (배치에 없는 출처는 ``(SPSS 배치에 없음)``).
    """
    _require_ok(result)
    if not isinstance(layout, SpssLayout):
        raise TypeError("layout: SpssLayout 이어야 함")
    tables = list(tables)
    for t in tables:
        if not isinstance(t, Table):
            raise TypeError(f"tables: reporting.table.Table 이어야 함 ({type(t).__name__})")
    names = unique_sheet_names([layout.sheet_name or layout.title, MAPPING_SHEET])
    # T-43: 제어 문자는 _set_text 가 U+FFFD 로 바꾼다. 바꾼 수를 시트 아래에 적는다.
    texts = [layout.title, *layout.label_headers, *(h for hs in layout.column_headers for h in hs),
             *(lab for row in layout.rows for lab in row.labels)]
    replaced = sum(xml_safe(t)[1] for t in texts if isinstance(t, str))
    tables = [sanitize_table(t) for t in tables]
    wb = _new_workbook(created)
    ws = wb.active
    ws.title = names[0]
    _write_layout_sheet(ws, result, layout)
    if replaced:
        depth, _nlab = layout_geometry(layout)
        _set_text(ws, 3 + depth + len(layout.rows), 1, replaced_note(replaced))
    _write_mapping_sheet(wb.create_sheet(title=names[1]), layout, tables)
    _save(wb, path_or_buffer, created)
    return names


# ---------------------------------------------------------------------------
# 분석 종류 → 배치 (T-40: 서버의 GET runs/{id}/spss-layout)
# ---------------------------------------------------------------------------

LAYOUT_TYPES = ("reliability", "regression", "moderated_regression", "descriptives")


def has_spss_layout(analysis_type: str, result: dict) -> bool:
    """이 결과에 SPSS 배치가 있는가 (배치 함수가 있는 종류이고, 결과가 ok 이며 그 표가 있음)."""
    if analysis_type not in LAYOUT_TYPES or result.get("status") != "ok":
        return False
    need = {"reliability": "item_total", "descriptives": "descriptives"}.get(analysis_type, "coefficients")
    return any(t.get("id") == need for t in result.get("tables", []))


def layouts_for(analysis_type: str, request: Mapping, result: dict) -> list[SpssLayout]:
    """분석 종류의 SPSS 배치 목록 (없으면 빈 목록). 회귀의 공선성 열은 요청의 collin 을 따른다."""
    if not has_spss_layout(analysis_type, result):
        return []
    if analysis_type == "reliability":
        return [item_total_layout(result)]
    if analysis_type == "descriptives":
        return [descriptives_layout(result)]
    return [coefficients_layout(result, collinearity=bool(request.get("collin", True)))]


def display_text(value, decimals: int) -> str:
    """T-41: SPSS 기본 표시 문자열 (reporting.numfmt 로 한 번 반올림). decimals 0 은 개수(정수), 그 밖에는
    소수 decimals 자리에 1 미만이면 정수부 0 생략 (SPSS 의 ``.953``, ``-.062``). 값이 없으면 빈 문자열."""
    from reporting import numfmt

    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return ""
    if isinstance(value, float) and not math.isfinite(value):
        return ""
    if decimals == 0:
        return numfmt.fmt_int(value) if numfmt.is_integral(value) else numfmt.round_half_up(value, 0)
    return numfmt.fmt_stat(value, decimals, drop_leading_zero=True)


def layout_dict(layout: SpssLayout, result: dict, tables: Sequence[Table] = ()) -> dict:
    """배치 하나를 JSON 으로: 머리글, 행(이름표·칸마다 주소, 전체 정밀도 값, T-41 SPSS 기본 표시 문자열 text 와
    쓴 소수 자리 decimals), 논문 표 칸 ↔ 배치 칸 대응. ``column_decimals`` 는 열마다 표시 소수 자리."""
    index = _cell_index(result)
    depth, _nlab = layout_geometry(layout)
    rows = []
    for row in layout.rows:
        cells = []
        for j, a in enumerate(row.cells):
            if a is None:
                cells.append(None)
                continue
            v = index[a]["value"]
            d = layout.decimals_for(j)
            cells.append({"address": a, "value": v, "text": display_text(v, d), "decimals": d})
        rows.append({"labels": list(row.labels), "cells": cells})
    corr = []
    for table in tables:
        for i, row in enumerate(table.rows, start=1):
            label = _row_label(table, row)
            for j, cell in enumerate(row.cells):
                if cell.source is None:
                    continue
                pos = layout.positions.get(cell.source)
                corr.append({"table": table.title, "table_row": i, "row_label": label,
                             "column": table.columns[j].header, "text": cell.text, "source": cell.source,
                             "layout_row": None if pos is None else pos[0],
                             "layout_column": None if pos is None else pos[1],
                             "layout_cell": NOT_IN_LAYOUT if pos is None else layout_cell_ref(layout, *pos)})
    return {"title": layout.title, "sheet_name": layout.sheet_name or layout.title,
            "label_headers": list(layout.label_headers), "column_headers": [list(h) for h in layout.column_headers],
            "header_depth": depth, "rows": rows, "correspondence": corr,
            "column_decimals": [layout.decimals_for(j) for j in range(len(layout.column_headers))]}
