"""T-17 중립 표 렌더링 테스트: 별표·각주 규칙, null, 오류·미검증 결과, HTML/스프레드시트 이스케이프,
렌더러가 numpy/scipy 를 import 하지 않음."""

from __future__ import annotations

import ast
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

import reporting
from reporting.numfmt import DisplaySettings
from reporting.table import (
    NOTE_P000,
    NOTE_STARS,
    NOTE_UNVERIFIED,
    Cell,
    Column,
    ColumnSpec,
    Row,
    RowSpec,
    Table,
    TableSpec,
    render,
    sanitize_spreadsheet,
    to_html,
    to_markdown,
    to_rows,
)
from statcore.context import make_context
from statcore.result import ResultBuilder


def _toy(verified: bool = False) -> dict:
    """손으로 만든 결과: 행 a (p 작음), b (p = .0496), c (값 null)."""
    ctx = make_context(10)
    b = ResultBuilder("toy", ctx["engine"], ctx["inputs"])
    t = "tests"
    for row, stat, p, coef in (("a", 20.5614, 0.0, 1.2345), ("b", -2.01, 0.0496, -0.0621)):
        b.add_cell(t, [row], "b", coef, "estimate")
        b.add_cell(t, [row], "se", 0.25, "se")
        b.add_cell(t, [row], "beta", coef / 2, "estimate")
        b.add_cell(t, [row], "stat", stat, "statistic", p_ref="p")
        b.add_cell(t, [row], "p", p, "p")
        b.add_cell(t, [row], "ci_low", coef - 0.5, "ci_low")
        b.add_cell(t, [row], "n", 10, "n")
    b.add_cell(t, ["c"], "b", None, "estimate", reason="계산할 수 없음")
    b.add_cell(t, ["c"], "stat", None, "statistic", reason="계산할 수 없음")
    b.add_cell(t, ["c"], "p", None, "p", reason="다른 이유")
    if verified:
        b.set_verification("verified", ["s1"])
    return b.build()


def _spec(**kw) -> TableSpec:
    base = dict(
        title="검사",
        table_id="tests",
        label_headers=("행",),
        columns=(
            ColumnSpec("B", "b"),
            ColumnSpec("SE", "se"),
            ColumnSpec("β", "beta", beta=True, star_from="p"),
            ColumnSpec("통계량", "stat", star=True),
            ColumnSpec("p", "p"),
            ColumnSpec("하한", "ci_low"),
            ColumnSpec("N", "n"),
        ),
    )
    base.update(kw)
    return TableSpec(**base)


def _texts(table: Table) -> list[list[str]]:
    return [[c.text for c in r.cells] for r in table.rows]


# ---------------------------------------------------------------------------
# 기본 렌더링, 별표, 각주
# ---------------------------------------------------------------------------


def test_render_basic_and_stars_only_on_statistic():
    # 1.2345 와 1.2345 − 0.5 의 2진 값은 동점보다 조금 작으므로 1.234, 0.734 (정확한 값 기준).
    assert Decimal(1.2345) < Decimal("1.2345") and Decimal(1.2345 - 0.5) < Decimal("0.7345")
    table = render(_toy(), _spec())
    assert [c.header for c in table.columns] == ["행", "B", "SE", "β", "통계량", "p", "하한", "N"]
    assert _texts(table) == [
        ["a", "1.234", "0.250", "0.617", "20.561***", ".000", "0.734", "10"],
        ["b", "-0.062", "0.250", "-0.031", "-2.010*", ".050", "-0.562", "10"],
        ["c", "", "", "", "", "", "", ""],
    ]
    assert table.notes == [NOTE_STARS, NOTE_P000, NOTE_UNVERIFIED]


def test_cells_carry_source_address():
    table = render(_toy(), _spec())
    row_a = table.rows[0].cells
    assert row_a[0] == Cell("a", None)  # 이름표
    assert row_a[4] == Cell("20.561***", "tests/a/stat")
    assert row_a[5].source == "tests/a/p"
    # null 셀도 출처는 남는다; 셀이 아예 없는 칸(c 행의 se)은 출처가 없다.
    row_c = table.rows[2].cells
    assert row_c[1] == Cell("", "tests/c/b")
    assert row_c[2] == Cell("", None)


def test_star_target_beta_moves_stars_to_beta_column():
    table = render(_toy(), _spec(), DisplaySettings(star_target="beta"))
    assert _texts(table)[0][3:5] == ["0.617***", "20.561"]
    assert _texts(table)[1][3:5] == ["-0.031*", "-2.010"]
    assert NOTE_STARS in table.notes


def test_star_target_beta_without_beta_column_keeps_statistic_stars():
    cols = tuple(c for c in _spec().columns if c.col != "beta")
    table = render(_toy(), _spec(columns=cols), DisplaySettings(star_target="beta"))
    assert _texts(table)[0][3] == "20.561***"


def test_no_star_note_when_no_star():
    cols = tuple(c for c in _spec().columns if c.col not in ("stat", "beta"))
    table = render(_toy(), _spec(columns=cols))
    assert NOTE_STARS not in table.notes
    assert not any("*" in t for row in _texts(table) for t in row)


def test_star_on_non_statistic_column_is_rejected():
    spec = _spec(columns=(ColumnSpec("B", "b", star=True, star_from="p"),))
    with pytest.raises(ValueError, match="검정통계량"):
        render(_toy(), spec)


def test_star_without_p_reference_is_rejected():
    spec = _spec(columns=(ColumnSpec("SE", "se", kind="statistic", star=True),))
    with pytest.raises(ValueError, match="p 셀"):
        render(_toy(), spec)


def test_p_mode_notes():
    for mode, p_text, has_note in (("A", ".000", False), ("B", "<.001", False), ("C", ".000", True)):
        table = render(_toy(), _spec(), DisplaySettings(p_mode=mode))
        assert _texts(table)[0][5] == p_text
        assert (NOTE_P000 in table.notes) is has_note


def test_p000_note_absent_when_no_p_rounds_to_zero():
    rows = (RowSpec(("b",), ("b",)),)
    table = render(_toy(), _spec(rows=rows))
    assert NOTE_P000 not in table.notes


def test_explain_nulls_collects_reasons():
    table = render(_toy(), _spec(explain_nulls=True))
    assert table.notes[:2] == ["빈 칸: 계산할 수 없음", "빈 칸: 다른 이유"]
    table = render(_toy(), _spec(explain_nulls=False))
    assert not any(n.startswith("빈 칸") for n in table.notes)


def test_decimals_and_kind_overrides():
    spec = _spec(
        columns=(
            ColumnSpec("B", "b", decimals=1),
            ColumnSpec("β", "beta", drop_leading_zero=True),
            ColumnSpec("N", "n", kind="other", decimals=2),
        )
    )
    assert _texts(render(_toy(), spec))[1] == ["b", "-0.1", "-.031", "10.00"]
    spec = _spec(
        rows=(RowSpec(("a",), ("a",), blank=frozenset({1}), decimals={0: 0}),),
        columns=(ColumnSpec("B", "b"), ColumnSpec("SE", "se")),
    )
    assert _texts(render(_toy(), spec)) == [["a", "1", ""]]
    settings = DisplaySettings(decimals={"estimate": 1, "se": 4})
    spec = _spec(columns=(ColumnSpec("B", "b"), ColumnSpec("SE", "se")))
    assert _texts(render(_toy(), spec, settings))[0] == ["a", "1.2", "0.2500"]


def test_spec_errors():
    with pytest.raises(ValueError, match="열"):
        render(_toy(), _spec(columns=(ColumnSpec("x", "no_such_col"),)))
    with pytest.raises(ValueError, match="행"):
        render(_toy(), _spec(rows=(RowSpec(("zz",), ("zz",)),)))
    with pytest.raises(ValueError, match="표"):
        render(_toy(), _spec(table_id="no_such_table"))
    with pytest.raises(ValueError, match="label_headers"):
        render(_toy(), _spec(rows=(RowSpec(("a",), ("a", "extra")),)))
    with pytest.raises(ValueError):
        render(_toy(), _spec(columns=(ColumnSpec("p", "p", decimals=4),)))
    with pytest.raises(ValueError):
        render(_toy(), _spec(columns=(ColumnSpec("x", "b", kind="nonsense"),)))


# ---------------------------------------------------------------------------
# 오류 결과, 미검증 각주
# ---------------------------------------------------------------------------


def test_error_result_renders_no_rows_and_codes():
    ctx = make_context(3)
    b = ResultBuilder("toy", ctx["engine"], ctx["inputs"])
    b.add_cell("tests", ["a"], "b", 1.0, "estimate")
    b.fail("zero_variance", {"variable": "y"})
    b.add_message("error", "second_problem")
    b.add_message("warning", "just_warning")
    result = b.build()
    table = render(result, _spec())
    assert table.rows == []
    assert table.notes == ["분석 오류: zero_variance, second_problem", NOTE_UNVERIFIED]
    # 0 으로 채운 표가 아니다
    md = to_markdown(table)
    assert "0.000" not in md and "| 0 |" not in md
    assert "zero_variance" in md


def test_unverified_note_and_verified():
    assert NOTE_UNVERIFIED in render(_toy(), _spec()).notes
    assert NOTE_UNVERIFIED not in render(_toy(verified=True), _spec()).notes
    assert NOTE_UNVERIFIED == "미검증: 이 분석·옵션 조합은 SPSS 대조를 거치지 않았습니다."


# ---------------------------------------------------------------------------
# 출력: markdown, HTML, 스프레드시트
# ---------------------------------------------------------------------------

_EVIL = '<script>alert("x")</script> & \'q\''


def _evil_table() -> Table:
    return Table(
        title=_EVIL,
        columns=[Column(_EVIL), Column("값")],
        rows=[Row((Cell(_EVIL), Cell("-.062", 'tests/a"><b>/x')))],
        notes=[_EVIL],
    )


def test_to_html_escapes_everything():
    out = to_html(_evil_table())
    assert "<script>" not in out
    assert out.count("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; &#x27;q&#x27;") == 4
    assert 'data-source="tests/a&quot;&gt;&lt;b&gt;/x"' in out


def test_to_html_three_line_rules():
    out = to_html(render(_toy(), _spec()))
    assert out.startswith('<table class="three-line"')
    head = out.split("\n")[0]
    assert "border-top:2px solid" in head and "border-bottom:2px solid" in head
    assert out.count('<th style="border-bottom:1px solid #000">') == 8
    assert "<td" in out and "border" not in out.split("<tbody>")[1].split("</tbody>")[0]
    assert '<p class="table-note">*p&lt;.05, **p&lt;.01, ***p&lt;.001</p>' in out
    assert 'data-source="tests/a/stat">20.561***</td>' in out


def test_to_markdown_layout_and_pipe_escape():
    md = to_markdown(render(_toy(), _spec()))
    lines = md.splitlines()
    assert lines[0] == "**검사**"
    assert lines[2] == "| 행 | B | SE | β | 통계량 | p | 하한 | N |"
    assert lines[3] == "|---|---|---|---|---|---|---|---|"
    assert lines[4] == "| a | 1.234 | 0.250 | 0.617 | 20.561*** | .000 | 0.734 | 10 |"
    t = Table("a|b", [Column("x|y")], [Row((Cell("1|2"),))], ["n|m"])
    assert "a\\|b" in to_markdown(t) and "x\\|y" in to_markdown(t) and "1\\|2" in to_markdown(t)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('=HYPERLINK("http://example.invalid","x")', '\'=HYPERLINK("http://example.invalid","x")'),
        ("+cmd", "'+cmd"),
        ("@SUM(A1:A2)", "'@SUM(A1:A2)"),
        ("-2+3", "'-2+3"),
        ("-cmd", "'-cmd"),
        ("=1", "'=1"),
        ("-3.210***", "'-3.210***"),  # 평범한 수가 아님
        # 평범한 수는 그대로
        ("-.062", "-.062"),
        ("-1.234", "-1.234"),
        ("+1.5", "+1.5"),
        ("-3", "-3"),
        ("20.561***", "20.561***"),
        ("<.001", "<.001"),
        (".000", ".000"),
        ("", ""),
        ("변수", "변수"),
    ],
)
def test_sanitize_spreadsheet(text, expected):
    assert sanitize_spreadsheet(text) == expected


def test_to_rows_structure_and_injection():
    t = Table(
        "=title",
        [Column("@h"), Column("값")],
        [Row((Cell("+cmd"), Cell("-.062"))), Row((Cell("x"), Cell("-1.234")))],
        ["=note"],
    )
    assert to_rows(t) == [
        ["'=title"],
        ["'@h", "값"],
        ["'+cmd", "-.062"],
        ["x", "-1.234"],
        ["'=note"],
    ]


def test_to_rows_of_rendered_table():
    rows = to_rows(render(_toy(), _spec()))
    assert rows[0] == ["검사"]
    assert rows[1] == ["행", "B", "SE", "β", "통계량", "p", "하한", "N"]
    assert rows[3] == ["b", "-0.062", "0.250", "-0.031", "'-2.010*", ".050", "-0.562", "10"]
    assert rows[-1] == [NOTE_UNVERIFIED]


# ---------------------------------------------------------------------------
# 렌더러는 numpy / scipy / statcore 를 import 하지 않는다
# ---------------------------------------------------------------------------

FORBIDDEN = ("numpy", "scipy", "statcore")


def test_reporting_sources_have_no_forbidden_imports():
    src = Path(reporting.__file__).parent
    files = sorted(src.glob("*.py"))
    assert {f.name for f in files} >= {"__init__.py", "numfmt.py", "table.py", "specs.py"}
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            for name in names:
                assert name.split(".")[0] not in FORBIDDEN, (path.name, name)


def test_reporting_import_does_not_load_numpy_in_subprocess():
    code = (
        "import sys\n"
        "import reporting, reporting.numfmt, reporting.table, reporting.specs\n"
        f"print(sorted(m for m in {FORBIDDEN!r} if m in sys.modules))\n"
    )
    out = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "[]"
