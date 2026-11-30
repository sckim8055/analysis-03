"""T-18 tables_to_xlsx 테스트 (golden/synthetic 실제 결과를 reporting.specs 로 렌더링한 표).

- 평범한 수 칸은 숫자 셀: 값은 출처 결과 셀과 비트까지 같은 float, 서식은 reporting 의 소수 자리
  (정수부 0 생략 열은 ``.000;-.000``), 서식을 적용한 문자열 = 표의 문자열.
- 별표·기호가 있는 칸, 이름표, 머리글, 제목, 각주는 텍스트 (수식 주입 방지).
- 얇은 세 줄: 머리글 위, 머리글 아래, 표 아래에만.
- 시트 이름 고치기·겹침 피하기, 문서 속성, 같은 입력의 바이트 결정성.
"""

from __future__ import annotations

import io
import re
import struct
from datetime import UTC, datetime

import pytest
from exporting import tables_to_xlsx
from exporting.numformat import PLAIN_NUMBER, excel_display
from exporting.xlsx import numeric_format_for, sanitize_sheet_name, unique_sheet_names
from exporting_helpers import (
    FORBIDDEN_METADATA,
    INJECTIONS,
    SETTINGS,
    all_results,
    descriptives_result,
    load_xlsx,
    regression_result,
    rendered_tables,
    source_cell,
    zip_parts,
)
from reporting import specs
from reporting.table import (
    Cell,
    Column,
    ColumnSpec,
    Row,
    Table,
    TableSpec,
    formula_like,
    render,
    sanitize_spreadsheet,
)


def _write(tables, **kw) -> bytes:
    buf = io.BytesIO()
    tables_to_xlsx(tables, buf, **kw)
    return buf.getvalue()


def _bits(x: float) -> bytes:
    return struct.pack("<d", float(x))


def _text_ok(c, text: str) -> bool:
    """T-43: 자료에는 작은따옴표를 넣지 않고, 수식으로 해석될 수 있는 문자열은 셀 서식 quotePrefix 를 켠다."""
    if text == "":
        return c.value is None
    return c.value == text and c.data_type == "s" and bool(c.quotePrefix) == formula_like(text)


def _check_sheet(ws, table: Table, result: dict | None) -> dict[str, int]:
    """시트 한 장을 표와 대조한다. 숫자 셀·텍스트 셀·대체(텍스트로 쓴 평범한 수) 개수를 돌려준다."""
    counts = {"numeric": 0, "text": 0, "fallback": 0}
    assert _text_ok(ws["A1"], table.title)
    for j, col in enumerate(table.columns, start=1):
        assert _text_ok(ws.cell(row=2, column=j), col.header), (j, col)
    for i, row in enumerate(table.rows, start=3):
        for j, item in enumerate(row.cells, start=1):
            c = ws.cell(row=i, column=j)
            if item.text == "":
                assert c.value is None
                continue
            plain = item.source is not None and PLAIN_NUMBER.fullmatch(item.text)
            if plain and numeric_format_for(item) is not None:
                counts["numeric"] += 1
                assert c.data_type == "n", (i, j, item)
                assert isinstance(c.value, (int, float)) and not isinstance(c.value, bool)
                # 전체 정밀도: 출처 셀 값과 비트까지 같다
                if result is not None:
                    src = source_cell(result, item.source)["value"]
                    assert _bits(c.value) == _bits(src), (item.source, c.value, src)
                assert _bits(c.value) == _bits(item.value)
                # 서식을 적용해 보이는 문자열 = 표의 문자열
                assert excel_display(c.value, c.number_format) == item.text, (c.number_format, item)
                if item.drop_leading_zero and item.decimals:
                    assert c.number_format == "." + "0" * item.decimals + ";-." + "0" * item.decimals
            else:
                if plain:
                    counts["fallback"] += 1
                counts["text"] += 1
                assert c.data_type == "s", (i, j, item, c.value)
                assert _text_ok(c, item.text), (i, j, item)
    r = 3 + len(table.rows)
    for k, note in enumerate(table.notes):
        assert _text_ok(ws.cell(row=r + k, column=1), note)
    assert ws.max_row == 2 + len(table.rows) + len(table.notes)
    assert ws.max_column == len(table.columns)
    return counts


@pytest.mark.parametrize("settings_index", range(len(SETTINGS)))
def test_real_tables_roundtrip(settings_index):
    pairs = rendered_tables(SETTINGS[settings_index])
    data = _write([t for _, t in pairs])
    wb = load_xlsx(data)
    assert len(wb.worksheets) == len(pairs)
    total = {"numeric": 0, "text": 0, "fallback": 0}
    for ws, (result, table) in zip(wb.worksheets, pairs, strict=True):
        for k, v in _check_sheet(ws, table, result).items():
            total[k] += v
    assert total["numeric"] > 400
    # 실제 결과에는 reporting 과 Excel 표시가 갈리는 칸이 없다 (갈리면 텍스트로 씀; 아래 별도 시험)
    assert total["fallback"] == 0


def test_types_and_formats_on_regression_table():
    res = regression_result("s1_r1")
    table = render(res, specs.regression_coefficients_spec(res))
    ws = load_xlsx(_write([table])).worksheets[0]
    header = [c.value for c in ws[2]]
    col = {h: i + 1 for i, h in enumerate(header)}
    # 3행 = 모형 1 상수항
    assert ws.cell(3, col["변수"]).value == "(상수)"
    b = ws.cell(3, col["B"])
    assert b.data_type == "n" and b.number_format == "0.000"
    p = ws.cell(3, col["p"])
    assert p.data_type == "n" and p.number_format == ".000;-.000" and p.value < 0.001
    assert excel_display(p.value, p.number_format) == ".000"
    t = ws.cell(3, col["t"])
    assert t.data_type == "s" and t.value.endswith("***")  # 별표가 있으면 텍스트
    assert ws.cell(3, col["β"]).value is None  # 상수항의 β 는 빈 칸
    tol = ws.cell(4, col["공차"])
    assert tol.data_type == "n" and tol.number_format == ".000;-.000"


def test_negative_numbers_stay_numeric():
    res = descriptives_result("s1")
    base = specs.descriptives_spec(res)
    # 왜도 열을 정수부 0 생략으로 (xa 의 왜도 −0.0624 → "-.062")
    columns = tuple(
        ColumnSpec(c.header, c.col, drop_leading_zero=True) if c.col == "skewness" else c
        for c in base.columns
    )
    spec = TableSpec(base.title, base.table_id, base.label_headers, columns, base.rows, base.explain_nulls)
    table = render(res, spec)
    skew_j = [c.header for c in table.columns].index("왜도")
    xa_row = next(r for r in table.rows if r.cells[0].text == "xa")
    assert xa_row.cells[skew_j].text == "-.062"
    ws = load_xlsx(_write([table])).worksheets[0]
    i = 3 + table.rows.index(xa_row)
    c = ws.cell(i, skew_j + 1)
    assert c.data_type == "n" and c.number_format == ".000;-.000"
    assert _bits(c.value) == _bits(source_cell(res, "descriptives/xa/skewness")["value"])
    assert excel_display(c.value, c.number_format) == "-.062"
    # 기본 명세(정수부 0 유지)의 음수도 숫자 셀
    table0 = render(res, base)
    ws0 = load_xlsx(_write([table0])).worksheets[0]
    c0 = ws0.cell(i, skew_j + 1)
    assert c0.data_type == "n" and c0.number_format == "0.000" and c0.value < 0
    assert excel_display(c0.value, c0.number_format) == "-0.062"
    kurt_j = [c.header for c in table0.columns].index("첨도")
    assert ws0.cell(i, kurt_j + 1).data_type == "n" and ws0.cell(i, kurt_j + 1).value < 0


def test_integer_cells_use_zero_decimals():
    res = descriptives_result("s1")
    ws = load_xlsx(_write([render(res, specs.descriptives_spec(res))])).worksheets[0]
    n = ws.cell(3, 2)
    assert n.data_type == "n" and n.value == 320 and n.number_format == "0"


def _evil_table() -> Table:
    rows = [
        Row((Cell(INJECTIONS[0]), Cell("1.234", "t/a/x", 1.2344, 3, False), Cell("-.062", "t/a/y", -0.0624, 3, True))),
        Row((Cell(INJECTIONS[1]), Cell("-3.210***", "t/b/x", -3.21, 3, False), Cell("<.001", "t/b/p", 1e-5, 3, True))),
        Row((Cell(INJECTIONS[2]), Cell("", "t/c/x"), Cell(INJECTIONS[3], "t/c/y"))),
    ]
    return Table(
        INJECTIONS[4],
        [Column(INJECTIONS[2]), Column("x"), Column(INJECTIONS[0])],
        rows,
        [INJECTIONS[1], "*p<.05, **p<.01, ***p<.001"],
    )


def test_injection_strings_neutralized():
    table = _evil_table()
    data = _write([table])
    ws = load_xlsx(data).worksheets[0]
    _check_sheet(ws, table, None)
    texts = {c.value: c for row in ws.iter_rows() for c in row if c.data_type == "s"}
    for evil in INJECTIONS:
        assert sanitize_spreadsheet(evil) == "'" + evil  # 글자 목록(CSV)용 규칙은 그대로
        assert evil in texts and texts[evil].quotePrefix  # xlsx: 자료 그대로 + quotePrefix (T-43)
    assert ws["A3"].value == INJECTIONS[0] and ws["A3"].quotePrefix
    assert ws["B4"].value == "-3.210***" and ws["B4"].quotePrefix
    assert ws["C3"].data_type == "n" and ws["C3"].value == -0.0624  # -.062 는 숫자 셀
    # 수식 셀이 하나도 없다 (xml 에 <f> 요소 없음)
    for name, part in zip_parts(data).items():
        if name.startswith("xl/worksheets/"):
            assert b"<f>" not in part and b"<f " not in part


def test_injection_in_real_result_labels():
    from golden_data import scores
    from statcore.context import make_context
    from statcore.descriptives import descriptives

    sc = scores("s1")
    # statcore 는 '.' 이나 '/' 가 든 변수 이름을 받지 않으므로 그것이 없는 주입 문자열을 쓴다
    names = ('=HYPERLINK("x","y")', "+cmd|' -C calc'!A0", "@SUM(1)")
    evil = {names[0]: sc["xa"], names[1]: sc["xb"], names[2]: sc["yv"]}
    res = descriptives(make_context(320), evil)
    assert res["status"] == "ok"
    table = render(res, specs.descriptives_spec(res))
    ws = load_xlsx(_write([table])).worksheets[0]
    _check_sheet(ws, table, res)
    assert [ws.cell(r, 1).value for r in (3, 4, 5)] == list(names)
    assert all(ws.cell(r, 1).quotePrefix for r in (3, 4, 5))


def test_fallback_to_text_when_excel_would_differ():
    # reporting 은 2진 값에서 반올림 (2.675 → 2.67), Excel 은 15 자리 십진에서 (→ 2.68).
    # 반올림해 0 이 되는 음수: reporting ".000", Excel "-.000".
    tie = Cell("2.67", "t/a/x", 2.675, 2, False)
    negzero = Cell(".000", "t/a/y", -0.0001, 3, True)
    ok = Cell("2.68", "t/a/z", 2.6751, 2, False)
    assert numeric_format_for(tie) is None
    assert numeric_format_for(negzero) is None
    assert numeric_format_for(ok) == "0.00"
    table = Table("t", [Column("a"), Column("b"), Column("c")], [Row((tie, negzero, ok))], [])
    ws = load_xlsx(_write([table])).worksheets[0]
    assert (ws["A3"].data_type, ws["A3"].value) == ("s", "2.67")
    assert (ws["B3"].data_type, ws["B3"].value) == ("s", ".000")
    assert ws["C3"].data_type == "n" and ws["C3"].value == 2.6751


def _bordered(ws) -> dict[tuple[int, int], set[str]]:
    out = {}
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row + 2, max_col=ws.max_column + 2):
        for c in row:
            sides = {
                name for name in ("left", "right", "top", "bottom", "diagonal")
                if getattr(c.border, name) is not None and getattr(c.border, name).style is not None
            }
            if sides:
                out[(c.row, c.column)] = sides
    return out


def test_three_line_borders():
    res = regression_result("s1_r1")
    table = render(res, specs.regression_coefficients_spec(res))
    ws = load_xlsx(_write([table])).worksheets[0]
    ncols = len(table.columns)
    last = 2 + len(table.rows)
    expected = {(2, j): {"top", "bottom"} for j in range(1, ncols + 1)}
    expected.update({(last, j): {"bottom"} for j in range(1, ncols + 1)})
    assert _bordered(ws) == expected
    for (r, j) in expected:
        c = ws.cell(r, j)
        for side in expected[(r, j)]:
            assert getattr(c.border, side).style == "thin"


def test_three_line_borders_error_table_without_rows():
    res = {"status": "error", "messages": [{"level": "error", "code": "too_few_cases"}],
           "verification": {"level": "unverified"}}
    table = render(res, specs.descriptives_spec(res))
    assert table.rows == []
    ws = load_xlsx(_write([table])).worksheets[0]
    ncols = len(table.columns)
    assert _bordered(ws) == {(2, j): {"top", "bottom"} for j in range(1, ncols + 1)}
    assert ws["A3"].value.startswith("분석 오류: too_few_cases")


def test_sheet_name_sanitizing():
    assert sanitize_sheet_name("a[b]c:d*e?f/g\\h") == "a_b_c_d_e_f_g_h"
    assert sanitize_sheet_name("x" * 40) == "x" * 31
    assert sanitize_sheet_name("'인용'") == "인용"
    assert sanitize_sheet_name("") == "표"
    assert sanitize_sheet_name("   ") == "표"
    assert sanitize_sheet_name("History") == "History_"
    assert sanitize_sheet_name("탭\t이름") == "탭이름"
    names = unique_sheet_names(["계수", "계수", "계수", "Data", "data", "y" * 40, "y" * 31])
    assert names == ["계수", "계수 (2)", "계수 (3)", "Data", "data (2)", "y" * 31, "y" * 27 + " (2)"]
    for n in names:
        assert len(n) <= 31 and not re.search(r"[\[\]:*?/\\]", n)


def test_sheet_names_in_workbook():
    res = regression_result("s1_r1")
    t1 = render(res, specs.regression_coefficients_spec(res))
    t2 = render(res, specs.regression_model_summary_spec(res))
    buf = io.BytesIO()
    names = tables_to_xlsx([t1, t1, t2], buf, sheet_names=["표 4-1: 계수/회귀", "표 4-1: 계수/회귀", "*" * 40])
    assert names == ["표 4-1_ 계수_회귀", "표 4-1_ 계수_회귀 (2)", "_" * 31]
    assert load_xlsx(buf.getvalue()).sheetnames == names
    # 기본 이름은 표 제목
    assert tables_to_xlsx([t1, t1], io.BytesIO()) == ["계수", "계수 (2)"]
    with pytest.raises(ValueError):
        tables_to_xlsx([t1], io.BytesIO(), sheet_names=["a", "b"])
    with pytest.raises(ValueError):
        tables_to_xlsx([], io.BytesIO())


def test_metadata_and_determinism(tmp_path):
    tables = [t for _, t in rendered_tables()]
    a = _write(tables)
    b = _write(tables)
    assert a == b
    path = tmp_path / "out.xlsx"
    tables_to_xlsx(tables, path)
    assert path.read_bytes() == a
    fixed = datetime(2026, 11, 29, 12, 30, tzinfo=UTC)
    c = _write(tables, created=fixed)
    d = _write(tables, created=fixed)
    assert c == d and c != a
    wb = load_xlsx(c)
    assert wb.properties.creator == "analysis-03"
    assert wb.properties.lastModifiedBy == "analysis-03"
    assert wb.properties.created == fixed.replace(tzinfo=None)
    assert wb.properties.modified == fixed.replace(tzinfo=None)
    wb0 = load_xlsx(a)
    assert wb0.properties.created == datetime(1980, 1, 1)  # 기본: 고정 시각 (현재 시각 아님)
    for name, part in zip_parts(a).items():
        for bad in FORBIDDEN_METADATA:
            assert bad not in part, (name, bad)
    core = zip_parts(a)["docProps/core.xml"].decode()
    assert re.findall(r"<dc:creator[^>]*>([^<]*)<", core) == ["analysis-03"]


def test_all_results_have_tables():
    assert len(all_results()) >= 20


def test_rendered_cells_carry_source_value_and_decimals():
    """reporting 추가 필드: 수 칸은 출처 값·소수 자리·정수부 0 생략을 갖고, 비교(==)에는 쓰지 않는다."""
    from reporting.numfmt import DisplaySettings

    settings = DisplaySettings(decimals={"estimate": 2, "se": 4})
    res = regression_result("s1_r1")
    table = render(res, specs.regression_model_summary_spec(res), settings)
    header = [c.header for c in table.columns]
    row = table.rows[0]
    r2 = row.cells[header.index("R²")]
    assert (r2.decimals, r2.drop_leading_zero) == (2, True)
    assert _bits(r2.value) == _bits(source_cell(res, r2.source)["value"])
    assert row.cells[header.index("df1")].decimals == 0  # 정수 df
    p = row.cells[header.index("p")]
    assert (p.decimals, p.drop_leading_zero) == (3, True)
    assert row.cells[0].value is None and row.cells[0].decimals is None  # 이름표
    assert r2 == Cell(r2.text, r2.source)  # 추가 필드는 비교에 쓰지 않음
    table = render(res, specs.regression_coefficients_spec(res), settings)
    se = table.rows[0].cells[[c.header for c in table.columns].index("표준오차")]
    assert (se.decimals, se.drop_leading_zero) == (4, False)
