"""T-17 기본 표 명세 테스트 (golden/synthetic 자료로 계산한 실제 결과).

- 분석마다 표 배치(행·열·이름표), 별표 위치, 각주를 확인한다.
- 성질 검사: 렌더링한 모든 숫자 문자열이 출처 셀 값의 round_half_up 과 같고,
  별표가 같은 행 p 셀의 정확한 값으로 정해졌는지 여러 실제 결과의 모든 칸에서 확인한다.
"""

from __future__ import annotations

import re
from functools import cache

import pytest

from golden_data import raw, scores
from golden_data_group import group_data
from golden_data_regression import s1_moderation_variables
from golden_runner import assert_valid_result
from reporting import specs
from reporting.numfmt import DisplaySettings, round_half_up, stars
from reporting.table import (
    NOTE_P000,
    NOTE_STARS,
    TableSpec,
    render,
    to_html,
    to_markdown,
    to_rows,
)
from statcore.context import make_context
from statcore.descriptives import correlations, descriptives
from statcore.group_tests import independent_t, oneway_anova
from statcore.regression import CONSTANT, hierarchical_regression
from statcore.reliability import cronbach_alpha
from statcore.result import get_cell

# ---------------------------------------------------------------------------
# 실제 결과 (golden_s1.sps / golden_s2.sps 와 같은 자료)
# ---------------------------------------------------------------------------


@cache
def _results() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for s in ("s1", "s2"):
        sc = scores(s)
        n = len(next(iter(sc.values())))
        out[f"{s}_descriptives"] = descriptives(make_context(n), sc)
        out[f"{s}_correlations"] = correlations(make_context(n), sc)
    r1 = raw("s1")
    xa = {k: r1[k] for k in ("xa1", "xa2", "xa3", "xa4")}
    out["s1_alpha_xa"] = cronbach_alpha(make_context(320), xa, reverse=["xa3"], scale_min=1, scale_max=7)
    r2 = raw("s2")
    out["s2_alpha_pv"] = cronbach_alpha(make_context(len(r2["p1"])), {k: r2[k] for k in ("p1", "p2", "p3", "p4")})
    sc1 = scores("s1")
    out["s1_reg1"] = hierarchical_regression(
        make_context(320), sc1["yv"], "yv",
        [{k: sc1[k] for k in ("xa", "xb", "xc")}, {"med": sc1["med"]}],
    )
    mod = s1_moderation_variables()
    out["s1_reg2"] = hierarchical_regression(
        make_context(320), mod["yv"], "yv",
        [{"cmed": mod["cmed"]}, {"cwv": mod["cwv"]}, {"cmedwv": mod["cmedwv"]}],
    )
    sc2 = scores("s2")
    out["s2_reg1"] = hierarchical_regression(
        make_context(len(sc2["ybv"])), sc2["ybv"], "ybv", [{"pv": sc2["pv"]}, {"qv": sc2["qv"]}]
    )
    for s, group, var in (("s1", "gender", "yv"), ("s1", "gender", "xa"), ("s2", "grp", "pv"), ("s2", "grp", "ybv")):
        d = group_data(s)
        out[f"{s}_t_{var}"] = independent_t(make_context(len(d[var])), d[var], d[group], 1, 2)
    for s, group, var in (("s1", "region", "yv"), ("s1", "agegrp", "med"), ("s2", "g3", "pv")):
        d = group_data(s)
        out[f"{s}_anova_{group}_{var}"] = oneway_anova(make_context(len(d[var])), d[var], d[group])
    for res in out.values():
        assert_valid_result(res)
        assert res["status"] == "ok"
    return out


# 결과의 analysis → 기본 명세 함수
SPEC_FUNCS = {
    "descriptives": [specs.descriptives_spec],
    "correlations": [specs.correlation_spec],
    "reliability.alpha": [specs.reliability_spec, specs.item_total_spec],
    "regression.hierarchical": [specs.regression_coefficients_spec, specs.regression_model_summary_spec],
    "ttest.independent": [specs.independent_t_spec, specs.independent_t_group_spec],
    "anova.oneway": [specs.oneway_anova_spec],
}


def _specs_for(result: dict):
    return SPEC_FUNCS[result["analysis"]]


SETTINGS = [
    DisplaySettings(),
    DisplaySettings(p_mode="A"),
    DisplaySettings(p_mode="B", star_target="beta"),
    DisplaySettings(decimals={"estimate": 2, "se": 4, "statistic": 2, "df": 1, "ci": 4, "other": 1}),
]


def _source_cell(result: dict, source: str) -> dict:
    table_id, row_text, col = source.split("/")
    row = row_text.split(".")
    for table in result["tables"]:
        if table["id"] == table_id:
            for cell in table["cells"]:
                if cell["row"] == row and cell["col"] == col:
                    return cell
    raise KeyError(source)


_NUM = re.compile(r"-?\d*\.?\d+")


def _undrop(text: str) -> str:
    if text.startswith("."):
        return "0" + text
    if text.startswith("-."):
        return "-0" + text[1:]
    return text


# ---------------------------------------------------------------------------
# 성질: 모든 숫자 문자열 = round_half_up(출처 값), 별표 = stars(정확한 p)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("settings", SETTINGS, ids=["C", "A", "B_beta", "decimals"])
@pytest.mark.parametrize("name", sorted(_results()))
def test_every_rendered_number_equals_round_half_up_of_source(name, settings):
    result = _results()[name]
    checked = 0
    for func in _specs_for(result):
        spec: TableSpec = func(result)
        table = render(result, spec, settings)
        n_labels = len(spec.label_headers)
        rendered_sources = set()
        for r_i, row in enumerate(table.rows):
            for c_i, cell in enumerate(row.cells):
                if c_i < n_labels:
                    assert cell.source is None
                    continue
                cs = spec.columns[c_i - n_labels]
                if cell.source is None:
                    assert cell.text == ""
                    continue
                rendered_sources.add(cell.source)
                src = _source_cell(result, cell.source)
                value = src["value"]
                if value is None:
                    assert cell.text == ""
                    continue
                text = cell.text
                mark = re.search(r"\*+$", text)
                mark = mark.group(0) if mark else ""
                text = text[: len(text) - len(mark)]
                # 별표: 정확한 p 로
                beta_mode = settings.star_target == "beta" and any(c.beta for c in spec.columns)
                starred = (cs.beta and beta_mode) or (cs.star and not beta_mode)
                if starred:
                    p_col = cs.star_from or src["p_ref"]
                    p_src = cell.source.rsplit("/", 1)[0] + "/" + p_col
                    p = _source_cell(result, p_src)["value"]
                    assert mark == ("" if p is None else stars(p)), cell.source
                else:
                    assert mark == "", cell.source
                kind = cs.kind or src["kind"]
                if text == "<.001":
                    assert kind == "p" and settings.p_mode == "B" and value < 0.001
                    checked += 1
                    continue
                assert _NUM.fullmatch(text), (cell.source, cell.text)
                full = _undrop(text)
                decimals = len(full.split(".")[1]) if "." in full else 0
                assert full == round_half_up(value, decimals), (cell.source, cell.text, value)
                # 소수 자리가 종류별 규칙과 맞는지
                if kind in ("n", "count"):
                    assert decimals == 0
                elif kind == "df" and float(value).is_integer():
                    assert decimals == 0
                elif kind == "p":
                    assert decimals == 3
                elif spec.rows is not None and spec.rows[r_i].decimals.get(c_i - n_labels) is not None:
                    assert decimals == spec.rows[r_i].decimals[c_i - n_labels]
                elif cs.decimals is not None:
                    assert decimals == cs.decimals
                else:
                    assert decimals == settings.decimals_for(kind)
                # 정수부 0 생략은 명세가 지정한 열에서만
                if text != full:
                    assert cs.drop_leading_zero or kind == "p", cell.source
                checked += 1
        assert len(rendered_sources) == sum(
            1 for row in table.rows for c in row.cells if c.source is not None
        )
    assert checked > 0


# ---------------------------------------------------------------------------
# 분석별 배치
# ---------------------------------------------------------------------------


def test_descriptives_layout():
    res = _results()["s1_descriptives"]
    table = render(res, specs.descriptives_spec(res))
    assert table.title == "기술통계"
    assert [c.header for c in table.columns][:6] == ["변수", "N", "최솟값", "최댓값", "평균", "표준편차"]
    assert [r.cells[0].text for r in table.rows] == ["xa", "xb", "xc", "med", "wv", "yv"]
    xa = table.rows[0].cells
    assert xa[1].text == "320"
    assert xa[4].text == round_half_up(get_cell(res, "descriptives", ["xa"], "mean"), 3)
    # T-36: 골든 DESCRIPTIVES 와 같은 갈래이므로 verified — 미검증 각주가 없다.
    assert res["verification"]["level"] == "verified"
    assert table.notes == []


def test_descriptives_nulls_explained():
    ctx = make_context(3)
    res = descriptives(ctx, {"a": [1.0, 2.0, 4.0], "b": [5.0, 5.0, 5.0]})
    table = render(res, specs.descriptives_spec(res))
    assert table.rows[1].cells[6].text == ""  # b 의 왜도 (분산 0)
    assert table.rows[0].cells[8].text == ""  # 첨도 (n < 4)
    assert "빈 칸: 분산이 0 이면 정의되지 않음" in table.notes
    assert "빈 칸: n < 4 이면 첨도를 계산할 수 없음" in table.notes


def test_correlation_lower_triangle():
    res = _results()["s1_correlations"]
    table = render(res, specs.correlation_spec(res))
    names = ["xa", "xb", "xc", "med", "wv", "yv"]
    assert [c.header for c in table.columns] == ["변수", "1", "2", "3", "4", "5", "6"]
    assert [r.cells[0].text for r in table.rows] == [f"{i}. {n}" for i, n in enumerate(names, 1)]
    for i, row in enumerate(table.rows):
        for j, cell in enumerate(row.cells[1:]):
            if j > i:
                assert cell.text == "" and cell.source is None
            elif j == i:
                assert cell.text == "1"
                assert cell.source == f"correlations/{names[i]}.{names[i]}/r"
            else:
                r = get_cell(res, "correlations", [names[i], names[j]], "r")
                p = get_cell(res, "correlations", [names[i], names[j]], "p")
                assert cell.text == round_half_up(r, 3).replace("0.", ".", 1) + stars(p)
                assert cell.source == f"correlations/{names[i]}.{names[j]}/r"
    assert table.rows[1].cells[1].text.endswith("***")
    assert NOTE_STARS in table.notes
    # 상관 행렬에는 p 열이 없으므로 .000 각주도 없다
    assert NOTE_P000 not in table.notes


def test_reliability_tables():
    res = _results()["s1_alpha_xa"]
    summary = render(res, specs.reliability_spec(res))
    alpha = get_cell(res, "reliability", ["scale"], "alpha")
    assert [[c.text for c in r.cells] for r in summary.rows] == [["척도", round_half_up(alpha, 3), "4"]]
    items = render(res, specs.item_total_spec(res))
    assert [r.cells[0].text for r in items.rows] == ["xa1", "xa2", "xa3", "xa4"]
    r = get_cell(res, "item_total", ["xa1"], "corrected_item_total_r")
    assert items.rows[0].cells[3].text == round_half_up(r, 3).replace("0.", ".", 1)
    assert not any("*" in c.text for row in items.rows for c in row.cells)


def test_reliability_two_items_null_explained():
    r = raw("s1")
    res = cronbach_alpha(make_context(320), {"xa1": r["xa1"], "xa2": r["xa2"]})
    table = render(res, specs.item_total_spec(res))
    assert table.rows[0].cells[4].text == ""
    assert "빈 칸: 문항을 빼면 1개만 남아 알파가 정의되지 않음" in table.notes


def test_regression_coefficients_layout_and_stars():
    res = _results()["s1_reg1"]
    table = render(res, specs.regression_coefficients_spec(res))
    assert [c.header for c in table.columns] == ["모형", "변수", "B", "표준오차", "β", "t", "p", "공차", "VIF"]
    labels = [(r.cells[0].text, r.cells[1].text) for r in table.rows]
    assert labels == [
        ("1", "(상수)"), ("1", "xa"), ("1", "xb"), ("1", "xc"),
        ("2", "(상수)"), ("2", "xa"), ("2", "xb"), ("2", "xc"), ("2", "med"),
    ]
    const = table.rows[0].cells
    assert const[4].text == "" and const[7].text == "" and const[8].text == ""  # β, 공차, VIF 없음
    for row in table.rows:
        b, se, beta, t, p = (c.text for c in row.cells[2:7])
        assert "*" not in b + se + beta + p
        key = [row.cells[0].text, CONSTANT if row.cells[1].text == "(상수)" else row.cells[1].text]
        assert t == round_half_up(get_cell(res, "coefficients", key, "t"), 3) + stars(
            get_cell(res, "coefficients", key, "p")
        )
    assert NOTE_STARS in table.notes and NOTE_P000 in table.notes

    beta_table = render(res, specs.regression_coefficients_spec(res), DisplaySettings(star_target="beta"))
    for row in beta_table.rows:
        assert "*" not in row.cells[5].text  # t
    xa = beta_table.rows[1].cells
    assert xa[4].text == round_half_up(get_cell(res, "coefficients", ["1", "xa"], "beta"), 3) + "***"


def test_regression_model_summary_layout():
    res = _results()["s1_reg2"]
    table = render(res, specs.regression_model_summary_spec(res))
    assert [c.header for c in table.columns] == ["모형", "R²", "수정된 R²", "ΔR²", "F 변화량", "df1", "df2", "p"]
    assert [r.cells[0].text for r in table.rows] == ["1", "2", "3"]
    for row in table.rows:
        step = [row.cells[0].text]
        f = get_cell(res, "model_summary", step, "f_change")
        p = get_cell(res, "model_summary", step, "p_f_change")
        assert row.cells[4].text == round_half_up(f, 3) + stars(p)
        assert row.cells[1].text.startswith(".")  # R² 는 정수부 0 생략
        assert "*" not in "".join(c.text for i, c in enumerate(row.cells) if i != 4)
    b = render(res, specs.regression_model_summary_spec(res), DisplaySettings(p_mode="B"))
    assert b.rows[0].cells[7].text == "<.001"


@pytest.mark.parametrize("name", ["s1_t_yv", "s1_t_xa", "s2_t_pv", "s2_t_ybv"])
def test_independent_t_default_row_from_choice(name):
    res = _results()[name]
    use_welch = get_cell(res, "choice", ["default"], "use_welch")
    table = render(res, specs.independent_t_spec(res))
    assert len(table.rows) == 1
    chosen = "welch" if use_welch == 1 else "equal_variances"
    assert table.rows[0].cells[1].source == f"t_test/{chosen}/t"
    assert table.notes[0] == (specs.NOTE_T_WELCH if use_welch == 1 else specs.NOTE_T_EQUAL)
    groups = render(res, specs.independent_t_group_spec(res))
    assert [r.cells[0].text for r in groups.rows] == ["1", "2"]


def _welch_result() -> dict:
    """분산이 크게 다른 두 집단 (Levene p < .05 → use_welch = 1)."""
    a = [float(v) for v in range(1, 21)]
    b = [10.0 + 0.01 * ((v * 7) % 5) for v in range(20)]
    return independent_t(make_context(40), a + b, [1] * 20 + [2] * 20, 1, 2)


def test_independent_t_welch_row_when_levene_significant():
    # 합성 자료 s1·s2 는 모두 use_welch = 0 이므로 Welch 행 선택은 따로 만든 자료로 확인한다.
    assert {get_cell(_results()[n], "choice", ["default"], "use_welch")
            for n in _results() if _results()[n]["analysis"] == "ttest.independent"} == {0}
    res = _welch_result()
    assert_valid_result(res)
    assert get_cell(res, "choice", ["default"], "use_welch") == 1
    table = render(res, specs.independent_t_spec(res))
    assert [r.cells[0].text for r in table.rows] == ["등분산 가정 안 함 (Welch)"]
    assert table.rows[0].cells[1].source == "t_test/welch/t"
    assert table.notes[0] == specs.NOTE_T_WELCH
    df = get_cell(res, "t_test", ["welch"], "df")
    assert not float(df).is_integer()
    assert table.rows[0].cells[2].text == round_half_up(df, 3)


def test_independent_t_both_rows_when_levene_undefined():
    # 두 집단 모두 집단 평균과의 절대 편차가 상수 → Levene 정의 안 됨 → use_welch null
    y = [1.0, 3.0, 1.0, 3.0, 2.0, 6.0, 2.0, 6.0]
    g = [1, 1, 1, 1, 2, 2, 2, 2]
    res = independent_t(make_context(8), y, g, 1, 2)
    assert get_cell(res, "choice", ["default"], "use_welch") is None
    table = render(res, specs.independent_t_spec(res))
    assert [r.cells[0].text for r in table.rows] == ["등분산 가정", "등분산 가정 안 함 (Welch)"]
    assert table.notes[0] == specs.NOTE_T_BOTH


def test_oneway_anova_layout():
    res = _results()["s1_anova_region_yv"]
    table = render(res, specs.oneway_anova_spec(res))
    assert [c.header for c in table.columns] == ["", "제곱합", "자유도", "평균제곱", "F", "p"]
    assert [r.cells[0].text for r in table.rows] == ["집단 간", "집단 내", "전체"]
    between, within, total = ([c.text for c in r.cells] for r in table.rows)
    f = get_cell(res, "anova", ["between"], "f")
    p = get_cell(res, "anova", ["between"], "p")
    assert between[4] == round_half_up(f, 3) + stars(p)
    assert "*" not in between[1] + between[3]  # 제곱합·평균제곱에는 별표 없음
    assert within[4:] == ["", ""] and total[3:] == ["", "", ""]
    assert total[2] == "319"


# ---------------------------------------------------------------------------
# 오류 결과는 명세도 만들어지고 표는 오류 각주만
# ---------------------------------------------------------------------------


def test_specs_on_error_results():
    ctx = make_context(4)
    errors = [
        (descriptives(make_context(1), {"a": [1.0]}), specs.descriptives_spec),
        (correlations(ctx, {"a": [1.0, 1, 1, 1], "b": [1.0, 2, 3, 4]}), specs.correlation_spec),
        (cronbach_alpha(ctx, {"a": [1.0, 2, 3, 4]}), specs.item_total_spec),
        (cronbach_alpha(ctx, {"a": [1.0, 2, 3, 4]}), specs.reliability_spec),
        (hierarchical_regression(ctx, [1.0, 1, 1, 1], "y", [{"a": [1.0, 2, 3, 4]}]), specs.regression_coefficients_spec),
        (hierarchical_regression(ctx, [1.0, 1, 1, 1], "y", [{"a": [1.0, 2, 3, 4]}]), specs.regression_model_summary_spec),
        (independent_t(ctx, [1.0, 2, 3, 4], [1, 1, 2, 2], 1, 1), specs.independent_t_spec),
        (independent_t(ctx, [1.0, 2, 3, 4], [1, 1, 2, 2], 1, 1), specs.independent_t_group_spec),
        (oneway_anova(ctx, [1.0, 2, 3, 4], [1, 1, 1, 1]), specs.oneway_anova_spec),
    ]
    for res, func in errors:
        assert res["status"] == "error"
        table = render(res, func(res))
        assert table.rows == []
        codes = [m["code"] for m in res["messages"] if m["level"] == "error"]
        assert table.notes[0] == "분석 오류: " + ", ".join(codes)
        for out in (to_markdown(table), to_html(table)):
            assert codes[0] in out
        assert to_rows(table)[2:] == [[n] for n in table.notes]
