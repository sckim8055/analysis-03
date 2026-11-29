"""T-18 tables_to_docx 테스트 (실제 결과를 reporting.specs 로 렌더링한 표).

캡션·번호, 표 칸 문자열, 세 줄 테두리(표 위·머리글 아래·표 아래만), 정렬, 각주 글꼴,
해석 문단(그대로 삽입), 글꼴, 문서 속성(작성자 analysis-03, 경로 없음), 바이트 결정성.
"""

from __future__ import annotations

import io
import re
from datetime import UTC, datetime

import docx
import pytest
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt
from exporting import caption_text, tables_to_docx
from exporting_helpers import (
    FORBIDDEN_METADATA,
    INJECTIONS,
    regression_result,
    rendered_tables,
    zip_parts,
)
from reporting import specs
from reporting.table import render


def _tables():
    res = regression_result("s1_r1")
    return [
        render(res, specs.regression_coefficients_spec(res)),
        render(res, specs.regression_model_summary_spec(res)),
    ]


def _write(tables, **kw) -> bytes:
    buf = io.BytesIO()
    tables_to_docx(tables, buf, **kw)
    return buf.getvalue()


def _body_items(document):
    """본문의 (종류, 객체) 순서: ('p', Paragraph) 또는 ('tbl', Table)."""
    out = []
    paras = iter(document.paragraphs)
    tables = iter(document.tables)
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            out.append(("p", next(paras)))
        elif child.tag == qn("w:tbl"):
            out.append(("tbl", next(tables)))
    return out


def test_captions_numbering_and_order():
    tables = _tables()
    interp = [["첫 해석 문단.", "둘째 문단 " + INJECTIONS[0] + " <b>굵게</b> **별**"], None]
    doc = docx.Document(io.BytesIO(_write(tables, chapter=4, interpretations=interp)))
    items = _body_items(doc)
    seq = []
    k = 0
    for table, extra in zip(tables, interp, strict=True):
        k += 1
        seq.append(("p", caption_text(k, table.title, "표", 4)))
        seq.append(("tbl", None))
        seq.extend(("p", n) for n in table.notes)
        seq.extend(("p", t) for t in (extra or []))
    got = [(kind, obj.text if kind == "p" else None) for kind, obj in items]
    got = [g for g in got if g != ("p", "")]  # python-docx 기본 문서의 빈 문단은 무시
    assert got == seq
    assert seq[0] == ("p", "<표 4-1> 계수") and ("p", "<표 4-2> 모형 요약") in seq


def test_caption_without_chapter_and_prefix():
    tables = _tables()
    doc = docx.Document(io.BytesIO(_write(tables)))
    texts = [p.text for p in doc.paragraphs]
    assert "<표 1> 계수" in texts and "<표 2> 모형 요약" in texts
    doc = docx.Document(io.BytesIO(_write(tables, heading_prefix="Table", chapter="IV")))
    texts = [p.text for p in doc.paragraphs]
    assert "<Table IV-1> 계수" in texts and "<Table IV-2> 모형 요약" in texts


def test_table_cells_match_rendered_text_and_alignment():
    for _res, table in rendered_tables():
        doc = docx.Document(io.BytesIO(_write([table])))
        (wt,) = doc.tables
        assert len(wt.rows) == 1 + len(table.rows)
        assert [c.text for c in wt.rows[0].cells] == [c.header for c in table.columns]
        for c in wt.rows[0].cells:
            assert c.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
        for wrow, row in zip(wt.rows[1:], table.rows, strict=True):
            assert [c.text for c in wrow.cells] == [c.text for c in row.cells]
            for wc, cell in zip(wrow.cells, row.cells, strict=True):
                want = WD_ALIGN_PARAGRAPH.RIGHT if cell.source is not None else WD_ALIGN_PARAGRAPH.LEFT
                assert wc.paragraphs[0].alignment == want


def _border_map(el) -> dict[str, str]:
    return {child.tag.split("}")[1]: child.get(qn("w:val")) for child in el}


def test_three_line_borders():
    tables = _tables()
    doc = docx.Document(io.BytesIO(_write(tables)))
    assert len(doc.tables) == 2
    for wt in doc.tables:
        tbl = wt._tbl
        assert tbl.tblPr.find(qn("w:tblStyle")) is None  # 표 스타일 테두리 없음
        (borders,) = tbl.tblPr.findall(qn("w:tblBorders"))
        assert _border_map(borders) == {
            "top": "single", "left": "nil", "bottom": "single", "right": "nil",
            "insideH": "nil", "insideV": "nil",
        }
        # 칸 테두리는 머리글 행의 아래 선뿐
        for i, row in enumerate(wt.rows):
            for c in row.cells:
                tc_borders = c._tc.tcPr.findall(qn("w:tcBorders")) if c._tc.tcPr is not None else []
                if i == 0:
                    (b,) = tc_borders
                    assert _border_map(b) == {"bottom": "single"}
                else:
                    assert tc_borders == []
        # 그 밖의 테두리 요소가 표 안에 없다
        xml = tbl.xml
        assert xml.count("<w:tblBorders>") == 1
        assert xml.count("<w:tcBorders>") == len(wt.columns)
        assert "w:pBdr" not in xml


def test_fonts_and_note_size():
    tables = _tables()
    doc = docx.Document(io.BytesIO(_write(tables, font_name="바탕", font_size_pt=11, interpretations=["해석", "해석2"])))
    notes = set(tables[0].notes) | set(tables[1].notes)
    for p in doc.paragraphs:
        for run in p.runs:
            rfonts = run._element.rPr.find(qn("w:rFonts"))
            assert rfonts.get(qn("w:eastAsia")) == "바탕" and rfonts.get(qn("w:ascii")) == "바탕"
            assert run.font.size == (Pt(10) if p.text in notes else Pt(11)), p.text
    for wt in doc.tables:
        for row in wt.rows:
            for c in row.cells:
                for run in c.paragraphs[0].runs:
                    assert run.font.size == Pt(11) and run.font.name == "바탕"
    with pytest.raises(ValueError):
        _write(tables, interpretations=["하나만"])
    with pytest.raises(ValueError):
        _write(tables, font_size_pt=1)


def test_interpretation_inserted_verbatim():
    tables = _tables()[:1]
    text = "결과 *강조* <i>x</i> & " + INJECTIONS[1] + "\t탭 {{변수}}"
    doc = docx.Document(io.BytesIO(_write(tables, interpretations=[[text]])))
    assert doc.paragraphs[-1].text == text


def test_metadata_no_paths_and_determinism(tmp_path):
    tables = [t for _, t in rendered_tables()][:6]
    a = _write(tables)
    assert a == _write(tables)
    path = tmp_path / "out.docx"
    tables_to_docx(tables, path)
    assert path.read_bytes() == a
    fixed = datetime(2026, 11, 29, 9, 0, tzinfo=UTC)
    c = _write(tables, created=fixed)
    assert c == _write(tables, created=fixed) and c != a
    props = docx.Document(io.BytesIO(c)).core_properties
    assert props.author == "analysis-03" and props.last_modified_by == "analysis-03"
    assert props.created == fixed and props.modified == fixed
    assert props.comments == "" and props.title == "" and props.revision == 1
    props0 = docx.Document(io.BytesIO(a)).core_properties
    assert props0.created == datetime(1980, 1, 1, tzinfo=UTC)
    parts = zip_parts(a)
    for name, part in parts.items():
        for bad in FORBIDDEN_METADATA:
            assert bad not in part, (name, bad)
    core = parts["docProps/core.xml"].decode()
    people = re.findall(r"<(?:dc:creator|cp:lastModifiedBy)>([^<]*)<", core)
    assert people == ["analysis-03", "analysis-03"]
