"""전체 보고서 내보내기 (T-40): reporting.report.Report → Word (.docx), Excel (.xlsx). 계산·반올림 없음.

Word
- 첫 쪽: 보고서 제목, 빠진·낡은 실행 안내(notice; 없으면 "빠진 분석 없음")
- 절 제목(굵게) → 표마다 캡션 ``<표 n> 제목`` (보고서 전체에서 순서대로 번호; chapter 를 주면 ``<표 4-n>``),
  세 줄 표, 각주, 문단. 문단의 기울임 범위(통계 기호)는 기울임 run 으로 쓴다.
Excel
- 첫 시트 ``안내``: 제목과 notice 줄, 그 뒤 표마다 시트 하나 (시트 이름은 ``표 n``; 첫 행에 캡션),
  값은 tables_to_xlsx 와 같은 규칙(수는 전체 정밀도 숫자 셀 + 표시 형식).
T-43: 제어 문자는 U+FFFD 로 바꾸고 (exporting.textsafe) 표마다(그 표의 문단 포함) 바꾼 수를 각주로, 제목·안내·절
제목에서 바꾼 수는 문서 끝(Excel 은 안내 시트) 안내로 적는다.
"""

from __future__ import annotations

import io
from datetime import datetime

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from reporting.report import Report, ReportParagraph
from reporting.table import Table

from exporting._common import CREATOR, FIXED_CREATED, repack_zip, utc, write_output
from exporting.docx_export import (
    NOTE_SIZE_DELTA,
    _add_paragraph,
    _set_cell_text,
    _set_header_rule,
    _set_run_font,
    _set_table_borders,
    caption_text,
)
from exporting.textsafe import Sanitizer, replaced_note, sanitize_table
from exporting.xlsx import BOLD, _new_workbook, _save, _set_text, _write_table, unique_sheet_names

NO_MISSING = "빠진 분석 없음: 계획한 분석이 모두 끝났고 낡지 않았습니다."
NOTICE_HEAD = "보고서에 넣지 않은 분석 (재실행 필요·미실행):"


def report_tables(report: Report) -> list[Table]:
    return [it.table for s in report.sections for it in s.items]


def _italic_runs(p, para: ReportParagraph, font_name: str, size: float, text: str | None = None) -> None:
    """text: 정리한 문단 문자열 (제어 문자를 한 글자씩 바꾸므로 기울임 범위는 그대로 맞다)."""
    text, spans = (para.text if text is None else text), sorted(para.italic)
    pos = 0
    for start, end in spans:
        if start < pos or end > len(text) or start >= end:
            raise ValueError(f"기울임 범위가 올바르지 않음: {(start, end)}")
        if start > pos:
            _set_run_font(p.add_run(text[pos:start]), font_name, size)
        r = p.add_run(text[start:end])
        _set_run_font(r, font_name, size)
        r.font.italic = True
        pos = end
    if pos < len(text):
        _set_run_font(p.add_run(text[pos:]), font_name, size)


def _table(doc, table: Table, font_name: str, size: float) -> None:
    ncols = len(table.columns)
    wt = doc.add_table(rows=1 + len(table.rows), cols=ncols)
    wt.style = None
    wt.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(wt)
    for j, column in enumerate(table.columns):
        cell = wt.rows[0].cells[j]
        _set_cell_text(cell, column.header, font_name, size, WD_ALIGN_PARAGRAPH.CENTER)
        _set_header_rule(cell)
    for i, row in enumerate(table.rows, start=1):
        if len(row.cells) != ncols:
            raise ValueError(f"표 {table.title!r}: 행의 칸 수가 열 수와 다름")
        for j, item in enumerate(row.cells):
            align = WD_ALIGN_PARAGRAPH.RIGHT if item.source is not None else WD_ALIGN_PARAGRAPH.LEFT
            _set_cell_text(wt.rows[i].cells[j], item.text, font_name, size, align)


def report_to_docx(report: Report, path_or_buffer, *, font_name: str = "맑은 고딕", font_size_pt: float = 10,
                   heading_prefix: str = "표", chapter=None, created: datetime = FIXED_CREATED) -> int:
    """보고서를 Word 로 쓴다. 쓴 표 수를 돌려준다."""
    note_size = font_size_pt - NOTE_SIZE_DELTA
    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = font_name
    normal.font.size = Pt(font_size_pt)
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:eastAsia"), font_name)
    doc_san = Sanitizer()
    _add_paragraph(doc, doc_san(report.title), font_name, font_size_pt + 4, bold=True,
                   align=WD_ALIGN_PARAGRAPH.CENTER)
    if report.notice:
        _add_paragraph(doc, NOTICE_HEAD, font_name, font_size_pt, bold=True)
        for line in report.notice:
            _add_paragraph(doc, "• " + doc_san(line), font_name, font_size_pt)
    else:
        _add_paragraph(doc, NO_MISSING, font_name, font_size_pt)
    n = 0
    for section in report.sections:
        _add_paragraph(doc, doc_san(section.title), font_name, font_size_pt + 2, bold=True)
        if not section.items:
            _add_paragraph(doc, "(이 절에 넣을 끝난 분석이 없음 — 첫 쪽 안내 참고)", font_name, font_size_pt)
        for item in section.items:
            n += 1
            san = Sanitizer()
            texts = [san(para.text) for para in item.paragraphs]
            table = sanitize_table(item.table, extra=san.count)
            _add_paragraph(doc, caption_text(n, table.title, heading_prefix, chapter), font_name,
                           font_size_pt, bold=True)
            _table(doc, table, font_name, font_size_pt)
            for note in table.notes:
                _add_paragraph(doc, note, font_name, note_size)
            for para, text in zip(item.paragraphs, texts, strict=True):
                _italic_runs(doc.add_paragraph(), para, font_name, font_size_pt, text)
    if doc_san.count:
        _add_paragraph(doc, replaced_note(doc_san.count), font_name, note_size)
    stamp = utc(created)
    props = doc.core_properties
    props.author = CREATOR
    props.last_modified_by = CREATOR
    props.created = stamp
    props.modified = stamp
    props.revision = 1
    buf = io.BytesIO()
    doc.save(buf)
    write_output(repack_zip(buf.getvalue(), created), path_or_buffer)
    return n


def report_to_xlsx(report: Report, path_or_buffer, *, heading_prefix: str = "표", chapter=None,
                   created: datetime = FIXED_CREATED) -> list[str]:
    """첫 시트 안내 + 표마다 시트. 쓴 시트 이름 목록."""
    tables = [sanitize_table(t) for t in report_tables(report)]
    names = unique_sheet_names(["안내"] + [f"{heading_prefix} {i}" for i in range(1, len(tables) + 1)])
    wb = _new_workbook(created)
    ws = wb.active
    ws.title = names[0]
    doc_san = Sanitizer()
    _set_text(ws, 1, 1, doc_san(report.title)).font = BOLD
    lines = [NOTICE_HEAD, *(doc_san(x) for x in report.notice)] if report.notice else [NO_MISSING]
    for i, line in enumerate(lines, start=3):
        _set_text(ws, i, 1, line)
    r = len(lines) + 4
    k = 0
    for section in report.sections:
        _set_text(ws, r, 1, doc_san(section.title)).font = BOLD
        r += 1
        for _item in section.items:
            _set_text(ws, r, 2, caption_text(k + 1, tables[k].title, heading_prefix, chapter))
            k += 1
            r += 1
    if doc_san.count:
        _set_text(ws, r + 1, 1, replaced_note(doc_san.count))
    for name, (i, table) in zip(names[1:], enumerate(tables, start=1), strict=True):
        sheet = wb.create_sheet(title=name)
        captioned = Table(title=caption_text(i, table.title, heading_prefix, chapter), columns=table.columns,
                          rows=table.rows, notes=table.notes)
        _write_table(sheet, captioned)
    _save(wb, path_or_buffer, created)
    return names


__all__ = ["report_tables", "report_to_docx", "report_to_xlsx"]
