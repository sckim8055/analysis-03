"""Excel 내보내기 (openpyxl). 통계를 계산하지 않고 다시 반올림하지 않는다.

- ``tables_to_xlsx``: reporting.table.Table 하나당 시트 하나 (A1 제목, 머리글 행, 본문, 아래 각주).
  평범한 수 칸(별표 없음, 빈 칸 아님)은 출처의 전체 정밀도 값을 숫자 셀로 쓰고, reporting 이 쓴
  소수 자리와 같은 자릿수를 보이는 서식(numformat.number_format)을 붙인다. 그 서식으로 보이는
  문자열이 표의 문자열과 다를 칸(numformat 참고)은 표의 문자열을 텍스트로 쓴다.
  별표·기호가 있는 칸과 이름표·머리글·제목·각주는 텍스트이며, reporting 의 스프레드시트 수식 주입
  방지 규칙(formula_like)에 걸리는 문자열은 셀 서식 quotePrefix 를 켠다 (자료에 작은따옴표를 넣지 않음; T-43).
- T-43: XML 1.0 에 쓸 수 없는 제어 문자는 exporting.textsafe 가 U+FFFD 로 바꾸고, 표마다 바꾼 수를 각주로 적는다
  (step 내보내기는 meta 시트에 적는다).
  얇은 세 줄: 머리글 위, 머리글 아래, 표 아래.
- ``step_data_to_xlsx``: dataprep.export.step_export 의 4개 시트 (수는 숫자 셀, 문자열은 주입 방지).
- 시트 이름은 Excel 규칙(31 자 이하, ``[]:*?/\\`` 없음, 앞뒤 작은따옴표 없음)으로 고치고
  대소문자 구분 없이 겹치지 않게 한다.
- 문서 속성: 작성자 "analysis-03", 시각은 created (기본 고정 시각). 사용자 이름·경로를 쓰지 않는다.
"""

from __future__ import annotations

import io
import math
import re
import threading
import zipfile
from collections.abc import Sequence
from contextlib import contextmanager
from datetime import datetime

import openpyxl.cell._writer as _cell_writer
from openpyxl import Workbook
from openpyxl.packaging.core import DocumentProperties
from openpyxl.styles import Border, Font, Side
from openpyxl.writer.excel import ExcelWriter
from reporting.table import Cell, Table, formula_like

from exporting._common import CREATOR, FIXED_CREATED, repack_zip, utc, write_output
from exporting.numformat import PLAIN_NUMBER, excel_display, number_format
from exporting.textsafe import Sanitizer, replaced_note, sanitize_table, xml_safe

SHEET_NAME_MAX = 31
_SHEET_BAD = re.compile(r"[\[\]:*?/\\]")
DEFAULT_SHEET_NAME = "표"

THIN = Side(style="thin", color="000000")
BOLD = Font(bold=True)


# ---------------------------------------------------------------------------
# 시트 이름
# ---------------------------------------------------------------------------


def sanitize_sheet_name(name: str) -> str:
    """Excel 시트 이름 규칙으로 고친다: 금지 문자 → ``_``, 제어 문자 제거, 앞뒤 ``'`` 제거, 31 자."""
    if not isinstance(name, str):
        raise TypeError(f"시트 이름은 문자열이어야 함 ({type(name).__name__})")
    text = _SHEET_BAD.sub("_", name)
    text = "".join(ch for ch in text if ch >= " " and ch != "\x7f")
    text = text.strip().strip("'").strip()
    text = text[:SHEET_NAME_MAX].rstrip("'").strip()
    if not text or text.casefold() == "history":  # 'History' 는 Excel 예약 이름
        text = DEFAULT_SHEET_NAME if not text else text + "_"
    return text


def unique_sheet_names(names: Sequence[str]) -> list[str]:
    """시트 이름들을 고치고 겹치면(대소문자 무시) 뒤에 ``(2)``, ``(3)`` … 을 붙인다 (31 자 안에서)."""
    used: set[str] = set()
    out: list[str] = []
    for raw in names:
        base = sanitize_sheet_name(raw)
        name = base
        k = 2
        while name.casefold() in used:
            suffix = f" ({k})"
            name = base[: SHEET_NAME_MAX - len(suffix)].rstrip().rstrip("'") + suffix
            k += 1
        used.add(name.casefold())
        out.append(name)
    return out


# ---------------------------------------------------------------------------
# 셀 쓰기
# ---------------------------------------------------------------------------


def _set_text(ws, row: int, col: int, text: str):
    """문자열을 텍스트 셀로 쓴다 (형식을 's' 로 고정해 수식으로 해석되지 않게).

    - 수식으로 해석될 수 있는 문자열(reporting.table.formula_like)은 셀 서식 quotePrefix 를 켠다 (Excel 에서 고쳐
      입력해도 수식이 되지 않음). 자료 자체에는 작은따옴표를 넣지 않는다 (T-43).
    - XML 에 쓸 수 없는 제어 문자는 U+FFFD 로 바꾼다 (마지막 방어; 각주는 부르는 쪽이 sanitize_table 등으로 적는다).
    빈 문자열은 값 없는 셀로 둔다 (xlsx 에는 빈 문자열 셀이 남지 않음).
    """
    cell = ws.cell(row=row, column=col)
    if text == "":
        return cell
    clean, _n = xml_safe(text)
    cell.value = clean
    cell.data_type = "s"
    if formula_like(clean):
        cell.quotePrefix = True
    return cell


def numeric_format_for(cell: Cell) -> str | None:
    """표의 칸을 숫자 셀로 쓸 수 있으면 그 Excel 서식, 아니면 None (텍스트로 쓴다).

    조건: 출처 값과 소수 자리가 있고, 문자열이 평범한 수(별표·기호 없음)이며, 그 서식으로
    Excel 이 보일 문자열이 표의 문자열과 같다.
    """
    value = cell.value
    if cell.source is None or cell.decimals is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if not PLAIN_NUMBER.fullmatch(cell.text):
        return None
    fmt = number_format(cell.decimals, cell.drop_leading_zero)
    if excel_display(value, fmt) != cell.text:
        return None
    return fmt


def _write_table(ws, table: Table) -> None:
    ncols = len(table.columns)
    title = _set_text(ws, 1, 1, table.title)
    title.font = BOLD
    for j, column in enumerate(table.columns, start=1):
        c = _set_text(ws, 2, j, column.header)
        c.font = BOLD
    r = 3
    for row in table.rows:
        if len(row.cells) != ncols:
            raise ValueError(f"표 {table.title!r}: 행의 칸 수가 열 수와 다름")
        for j, item in enumerate(row.cells, start=1):
            fmt = numeric_format_for(item)
            if fmt is None:
                if item.text != "":
                    _set_text(ws, r, j, item.text)
            else:
                c = ws.cell(row=r, column=j)
                c.value = item.value  # 전체 정밀도 값 그대로 (다시 반올림하지 않음)
                c.number_format = fmt
        r += 1
    last_body = r - 1  # 본문이 없으면 머리글 행
    # 세 줄: 머리글 위, 머리글 아래, 표 아래
    for j in range(1, ncols + 1):
        ws.cell(row=2, column=j).border = Border(top=THIN, bottom=THIN)
        if last_body > 2:
            ws.cell(row=last_body, column=j).border = Border(bottom=THIN)
    for note in table.notes:
        _set_text(ws, r, 1, note)
        r += 1


def _new_workbook(created: datetime) -> Workbook:
    wb = Workbook()
    stamp = utc(created).replace(tzinfo=None)
    wb.properties = DocumentProperties(
        creator=CREATOR, lastModifiedBy=CREATOR, created=stamp, modified=stamp, title=None
    )
    return wb


# openpyxl 은 숫자 셀 값을 "%.16g" 로 쓴다 (openpyxl.compat.strings.safe_string). 16 자리는 모든
# double 을 되살리지 못하므로 (예: 1.5123476660191335 → 1.512347666019134), 저장하는 동안만
# 셀 작성기의 safe_string 을 float 의 repr (가장 짧은, 되읽으면 같은 비트가 되는 십진 표기)로 바꾼다.
_SAVE_LOCK = threading.Lock()
_original_safe_string = _cell_writer.safe_string


def _exact_safe_string(value):
    if isinstance(value, float) and math.isfinite(value):
        return repr(value)
    return _original_safe_string(value)


@contextmanager
def _exact_float_writer():
    with _SAVE_LOCK:
        saved = _cell_writer.safe_string
        _cell_writer.safe_string = _exact_safe_string
        try:
            yield
        finally:
            _cell_writer.safe_string = saved


def _save(wb: Workbook, path_or_buffer, created: datetime) -> None:
    buf = io.BytesIO()
    # Workbook.save 는 문서 속성의 수정 시각을 현재 시각으로 바꾸므로 ExcelWriter 를 직접 쓴다.
    with _exact_float_writer():
        archive = zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, allowZip64=True)
        ExcelWriter(wb, archive).save()
    write_output(repack_zip(buf.getvalue(), created), path_or_buffer)


# ---------------------------------------------------------------------------
# 공개 함수
# ---------------------------------------------------------------------------


def tables_to_xlsx(
    tables: list[Table],
    path_or_buffer,
    *,
    sheet_names: Sequence[str] | None = None,
    created: datetime = FIXED_CREATED,
) -> list[str]:
    """표 하나당 시트 하나인 xlsx 를 쓴다. 실제로 쓴 시트 이름 목록을 돌려준다."""
    tables = list(tables)
    if not tables:
        raise ValueError("tables: 표가 하나 이상 있어야 함")
    for t in tables:
        if not isinstance(t, Table):
            raise TypeError(f"tables: reporting.table.Table 이어야 함 ({type(t).__name__})")
    if sheet_names is None:
        raw_names = [t.title for t in tables]
    else:
        raw_names = list(sheet_names)
        if len(raw_names) != len(tables):
            raise ValueError("sheet_names: 표 수와 개수가 같아야 함")
    names = unique_sheet_names(raw_names)
    tables = [sanitize_table(t) for t in tables]
    wb = _new_workbook(created)
    wb.remove(wb.active)
    for name, table in zip(names, tables, strict=True):
        _write_table(wb.create_sheet(title=name), table)
    _save(wb, path_or_buffer, created)
    return names


STEP_SHEETS = ("data", "codebook", "changelog", "meta")


def _write_value(ws, row: int, col: int, value, san: Sanitizer | None = None) -> None:
    if value is None:
        return
    if isinstance(value, bool):
        ws.cell(row=row, column=col).value = value
    elif isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"유한하지 않은 수는 쓸 수 없음 ({value!r}, 행 {row}, 열 {col})")
        ws.cell(row=row, column=col).value = value
    elif isinstance(value, str):
        _set_text(ws, row, col, value if san is None else san(value))
    else:
        raise TypeError(f"쓸 수 없는 값 형식: {type(value).__name__} (행 {row}, 열 {col})")


def step_data_to_xlsx(
    step_export: dict, path_or_buffer, *, created: datetime = FIXED_CREATED
) -> None:
    """dataprep.export.step_export 의 4개 시트(data, codebook, changelog, meta)를 xlsx 로 쓴다.

    수(int, float)는 숫자 셀, bool 은 논리 셀, None 은 빈 셀, 문자열은 주입 방지를 거친 텍스트.
    T-43: 제어 문자를 바꿨으면 meta 시트 끝에 ``["sanitized_characters", 바꾼 수]`` 와 안내 문구 행을 더한다.
    """
    if list(step_export) != list(STEP_SHEETS):
        raise ValueError(f"step_export: 시트가 {list(STEP_SHEETS)} 순서여야 함 ({list(step_export)})")
    wb = _new_workbook(created)
    wb.remove(wb.active)
    san = Sanitizer()
    sheets = {}
    for name in STEP_SHEETS:
        ws = sheets[name] = wb.create_sheet(title=name)
        for i, row in enumerate(step_export[name], start=1):
            for j, value in enumerate(row, start=1):
                _write_value(ws, i, j, value, san)
            if i == 1:
                for j in range(1, len(row) + 1):
                    ws.cell(row=1, column=j).font = BOLD
    if san.count:
        meta = sheets["meta"]
        r = len(step_export["meta"]) + 1
        _set_text(meta, r, 1, "sanitized_characters")
        meta.cell(row=r, column=2).value = san.count
        _set_text(meta, r + 1, 1, "note")
        _set_text(meta, r + 1, 2, replaced_note(san.count))
    _save(wb, path_or_buffer, created)
