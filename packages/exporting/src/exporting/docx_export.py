"""Word 내보내기 (python-docx). 통계를 계산하지 않고, 표의 문자열을 그대로 옮긴다.

표마다
- 위에 캡션: chapter 가 있으면 ``<표 4-1> 제목``, 없으면 ``<표 1> 제목`` (순서대로 번호)
- 세 줄 표: 표 위 선, 머리글 아래 선, 표 아래 선만 (표 테두리 XML 을 직접 쓴다)
  머리글은 가운데, 출처가 있는 칸(수)은 오른쪽, 이름표는 왼쪽 정렬
- 아래에 각주 (본문보다 1pt 작은 글꼴)
- 호출자가 준 해석 문단 (문자열 그대로 넣고 해석하지 않음)
문서 속성: 작성자·마지막 수정자 "analysis-03", 시각은 created (기본 고정 시각).
T-43: XML 에 쓸 수 없는 제어 문자는 U+FFFD 로 바꾸고 (exporting.textsafe), 표마다(그 표의 해석 문단 포함)
바꾼 수를 각주로 적는다.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from datetime import datetime

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from reporting.table import Table

from exporting._common import CREATOR, FIXED_CREATED, repack_zip, utc, write_output
from exporting.textsafe import Sanitizer, sanitize_table, xml_safe

# 선 굵기 (1/8 pt 단위): 표 위·아래 1pt, 머리글 아래 0.5pt
RULE_OUTER = 8
RULE_HEADER = 4
NOTE_SIZE_DELTA = 1  # 각주 글꼴은 본문보다 1pt 작게


def caption_text(index: int, title: str, heading_prefix: str = "표", chapter=None) -> str:
    """캡션 문자열. index 는 1부터."""
    number = f"{chapter}-{index}" if chapter is not None else f"{index}"
    return f"<{heading_prefix} {number}> {title}"


def _set_run_font(run, font_name: str, size_pt: float, bold: bool = False) -> None:
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), font_name)


def _add_paragraph(container, text: str, font_name: str, size_pt: float, *, bold=False, align=None):
    p = container.add_paragraph()
    if align is not None:
        p.alignment = align
    run = p.add_run(xml_safe(text)[0])
    _set_run_font(run, font_name, size_pt, bold)
    return p


def _border(tag: str, size: int | None):
    el = OxmlElement(tag)
    if size is None:
        el.set(qn("w:val"), "nil")
    else:
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(size))
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "000000")
    return el


def _set_table_borders(table) -> None:
    """표 테두리: 위·아래 선만, 왼쪽·오른쪽·안쪽 선 없음."""
    tbl_pr = table._tbl.tblPr
    for old in tbl_pr.findall(qn("w:tblBorders")):
        tbl_pr.remove(old)
    borders = OxmlElement("w:tblBorders")
    for tag, size in (
        ("w:top", RULE_OUTER),
        ("w:left", None),
        ("w:bottom", RULE_OUTER),
        ("w:right", None),
        ("w:insideH", None),
        ("w:insideV", None),
    ):
        borders.append(_border(tag, size))
    tbl_pr.append(borders)


def _set_header_rule(cell) -> None:
    """머리글 칸 아래 선."""
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:tcBorders")):
        tc_pr.remove(old)
    borders = OxmlElement("w:tcBorders")
    borders.append(_border("w:bottom", RULE_HEADER))
    tc_pr.append(borders)


def _set_cell_text(cell, text: str, font_name: str, size_pt: float, align, bold=False) -> None:
    p = cell.paragraphs[0]
    p.alignment = align
    run = p.add_run(xml_safe(text)[0])
    _set_run_font(run, font_name, size_pt, bold)


def _interpretation_list(interpretations, n: int) -> list[list[str]]:
    if interpretations is None:
        return [[] for _ in range(n)]
    items = list(interpretations)
    if len(items) != n:
        raise ValueError("interpretations: 표 수와 개수가 같아야 함")
    out = []
    for item in items:
        if item is None:
            out.append([])
        elif isinstance(item, str):
            out.append([item])
        else:
            paras = list(item)
            for p in paras:
                if not isinstance(p, str):
                    raise TypeError(f"interpretations: 문자열이어야 함 ({type(p).__name__})")
            out.append(paras)
    return out


def tables_to_docx(
    tables: list[Table],
    path_or_buffer,
    *,
    font_name: str = "맑은 고딕",
    font_size_pt: float = 10,
    heading_prefix: str = "표",
    chapter=None,
    interpretations: Sequence[str | Sequence[str] | None] | None = None,
    created: datetime = FIXED_CREATED,
) -> None:
    """표들을 세 줄 표 Word 문서로 쓴다.

    interpretations: 표마다 해석 문단 (None, 문자열 하나, 또는 문자열 목록). 각주 아래에
    문자열 그대로 넣는다 (마크업으로 해석하지 않음).
    """
    tables = list(tables)
    for t in tables:
        if not isinstance(t, Table):
            raise TypeError(f"tables: reporting.table.Table 이어야 함 ({type(t).__name__})")
    if font_size_pt <= NOTE_SIZE_DELTA:
        raise ValueError(f"font_size_pt: {NOTE_SIZE_DELTA} 보다 커야 함 ({font_size_pt!r})")
    paras = _interpretation_list(interpretations, len(tables))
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

    for index, (table, extra) in enumerate(zip(tables, paras, strict=True), start=1):
        san = Sanitizer()
        extra = [san(t) for t in extra]
        table = sanitize_table(table, extra=san.count)
        _add_paragraph(
            doc, caption_text(index, table.title, heading_prefix, chapter), font_name, font_size_pt,
            bold=True,
        )
        ncols = len(table.columns)
        wt = doc.add_table(rows=1 + len(table.rows), cols=ncols)
        wt.style = None
        wt.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_borders(wt)
        for j, column in enumerate(table.columns):
            cell = wt.rows[0].cells[j]
            _set_cell_text(cell, column.header, font_name, font_size_pt, WD_ALIGN_PARAGRAPH.CENTER)
            _set_header_rule(cell)
        for i, row in enumerate(table.rows, start=1):
            if len(row.cells) != ncols:
                raise ValueError(f"표 {table.title!r}: 행의 칸 수가 열 수와 다름")
            for j, item in enumerate(row.cells):
                align = WD_ALIGN_PARAGRAPH.RIGHT if item.source is not None else WD_ALIGN_PARAGRAPH.LEFT
                _set_cell_text(wt.rows[i].cells[j], item.text, font_name, font_size_pt, align)
        for note in table.notes:
            _add_paragraph(doc, note, font_name, note_size)
        for text in extra:
            _add_paragraph(doc, text, font_name, font_size_pt)

    stamp = utc(created)
    props = doc.core_properties
    props.author = CREATOR
    props.last_modified_by = CREATOR
    props.created = stamp
    props.modified = stamp
    props.revision = 1
    props.title = ""
    props.subject = ""
    props.comments = ""
    props.keywords = ""
    props.category = ""
    props.content_status = ""
    props.identifier = ""
    props.language = ""
    props.version = ""
    buf = io.BytesIO()
    doc.save(buf)
    write_output(repack_zip(buf.getvalue(), created), path_or_buffer)
