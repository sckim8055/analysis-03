"""T-38 새 논문 표 명세(reporting.specs_extra)와 해석 문단(interpret.sentences_extra, Baron–Kenny 연결).

골든 대조 (runner 전체 경로: S1/S2 .sav → 표본 → 요청 → runner.execute)
1. 숫자: 기존 엔진 테스트의 mapping 으로 우리 셀 = SPSS 기대값 (assert_golden, 기본 허용 오차).
2. 표: 결과의 셀 값을 기대값으로 바꾼 사본을 같은 명세로 렌더링한 칸 = 우리 렌더링 칸
   (기대값을 reporting 으로 표시한 문자열 = 우리 표의 문자열; 출처 주소가 mapping 에 있는 칸).
3. 문단: 근거(evidence)의 fmt 대로 기대값을 reporting.numfmt 로 표시한 문자열 = 문단의 그 범위 문자열.
Baron–Kenny 는 SPSS 출력이 아니라 PROCESS 출력(소수 넷째 자리 토큰)과 대조하므로, 토큰 대조 뒤
렌더링 칸은 전체 정밀도 값의 reporting 표시와 비교한다 (토큰을 셋째 자리로 다시 반올림하면 이중 반올림).
Harman 은 S1 A2 (독립변수 11문항) 의 '설명된 총분산' 첫 행 (test_factor 와 같은 기대 셀).
"""

from __future__ import annotations

import copy

import numpy as np
import pytest
from golden_data_explore import category_label, variables
from golden_data_group import PAIRED
from golden_data_regression import process_block, process_fmt, process_run, process_text
from golden_runner import assert_golden, assert_valid_result, expected_cell, load_expected
from runner_fixtures import SCORES, golden_sample
from test_crosstabs import RUNS as CT_RUNS
from test_crosstabs import _mapping as ct_mapping
from test_descriptives import FREQ_VARS, _freq_mapping
from test_group_tests import GROUP_STAT_COLS, PAIRED_TEST_COLS
from test_normality import RUNS as EXAMINE_RUNS
from test_normality import _mapping as explore_mapping

import repro
from interpret.catalog import PARAGRAPH_TYPES, paragraphs
from interpret.paragraph import Paragraph
from reporting import numfmt
from reporting.catalog import SPEC_TYPES, table_specs
from reporting.table import address, render
from runner import execute
from statcore.regression import CONSTANT

S1_IV = ["xa1", "xa2", "xa3", "xa4", "xb1", "xb2", "xb3", "xb4", "xc1", "xc2", "xc3"]


def _run(set_name: str, request: dict) -> dict:
    res = execute(golden_sample(set_name), SCORES[set_name], {"id": "t38", "request": request})
    assert_valid_result(res)
    assert res["status"] == "ok", res["messages"]
    return res


def _view(result: dict, index: int) -> dict:
    prefix = f"p{index}_"
    tables = [{**t, "id": t["id"][len(prefix):]} for t in result["tables"] if t["id"].startswith(prefix)]
    return {**result, "tables": tables}


def _prefixed(mapping: list, index: int | None) -> list:
    if index is None:
        return mapping
    return [((f"p{index}_{t}", row, col), theirs) for (t, row, col), theirs in mapping]


def _expected_by_address(mapping: list, expected: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    for (t, row, col), theirs in mapping:
        out.setdefault(address(t, row, col), expected_cell(expected, *theirs))
    return out


def rendered_vs_expected(kind: str, result: dict, by_addr: dict[str, float]) -> int:
    """기대값으로 바꾼 사본의 렌더링 = 우리 렌더링 (출처가 mapping 에 있는 칸). 비교한 칸 수."""
    sub = copy.deepcopy(result)
    for t in sub["tables"]:
        for c in t["cells"]:
            a = address(t["id"], c["row"], c["col"])
            if a in by_addr:
                c["value"] = by_addr[a]
    compared = 0
    specs = table_specs(kind, result)
    assert specs
    for spec in specs:
        ours, theirs = render(result, spec), render(sub, spec)
        assert ours.rows, spec.title
        for row_o, row_t in zip(ours.rows, theirs.rows, strict=True):
            for co, ct in zip(row_o.cells, row_t.cells, strict=True):
                if co.source in by_addr:
                    assert co.text == ct.text, (co.source, co.text, ct.text)
                    compared += 1
    return compared


def _fmt(fmt: str, value) -> str:
    """문단 근거의 fmt 로 값을 표시한 문자열 (interpret.paragraph 문서의 fmt)."""
    name, _, arg = fmt.partition(":")
    if name == "stat":
        return numfmt.fmt_stat(value, int(arg))
    if name == "bstat":
        return numfmt.fmt_stat(value, int(arg), drop_leading_zero=True)
    if name == "int":
        return numfmt.fmt_int(value)
    if name == "pct":
        return numfmt.fmt_percent(value, int(arg))
    if name == "df":
        return numfmt.fmt_df(value, int(arg))
    if name == "ptext":
        return numfmt.fmt_p(value, arg, "text")
    raise KeyError(fmt)


def paragraph_vs_expected(paras: list[Paragraph], by_addr: dict[str, float]) -> int:
    compared = 0
    for p in paras:
        for e in p.evidence:
            if e.span is None or e.address not in by_addr or e.fmt in ("label", "count", "const"):
                continue
            text = p.text[e.span[0]:e.span[1]]
            want = _fmt(e.fmt, by_addr[e.address])
            if e.fmt.startswith("ptext"):
                text = text.split(" ", 1)[1].lstrip("=<> ")  # 'p = .024' → '.024'
                want = want.split(" ", 1)[1].lstrip("=<> ")
            assert text == want, (e.address, text, want)
            compared += 1
    return compared


def _check_paragraph_sources(paras: list[Paragraph], result: dict) -> None:
    """문단의 모든 결과 셀 근거가 결과에 실제로 있다 (설정·상수·options 는 결과 셀이 아님)."""
    cells = {address(t["id"], c["row"], c["col"]) for t in result["tables"] for c in t["cells"]}
    for p in paras:
        assert p.text
        for e in p.evidence:
            if e.address.startswith(("settings/", "const/", "options/")) or "/*/" in e.address:
                continue
            assert e.address in cells, e.address


def _paras(kind: str, request: dict, result: dict) -> list[Paragraph]:
    paras = paragraphs(kind, repro.normalize_request(request), result)
    assert paras
    _check_paragraph_sources(paras, result)
    return paras


# ---------------------------------------------------------------------------
# 빈도 (S1 4변수, S2 2변수)
# ---------------------------------------------------------------------------

FREQ_RENDERED = {"s1": 40, "s2": 14}
FREQ_PARA = {"s1": 32, "s2": 10}


@pytest.mark.parametrize("set_name", ["s1", "s2"])
def test_frequencies_table_and_paragraph_golden(set_name):
    expected = load_expected(set_name)
    req = {"type": "frequencies", "variables": list(FREQ_VARS[set_name])}
    res = _run(set_name, req)
    mapping = []
    for i, name in enumerate(FREQ_VARS[set_name], start=1):
        part = _freq_mapping(_view(res, i), i, name)
        assert_golden(_view(res, i), part, expected)
        mapping += _prefixed(part, i)
    by_addr = _expected_by_address(mapping, expected)
    assert rendered_vs_expected("frequencies", res, by_addr) == FREQ_RENDERED[set_name]
    paras = _paras("frequencies", req, res)
    assert paragraph_vs_expected(paras, by_addr) == FREQ_PARA[set_name]
    assert paras[0].text.startswith("조사대상자의 일반적 특성을 살펴보기 위해")
    table = render(res, table_specs("frequencies", res)[0])
    assert [c.header for c in table.columns] == ["변수", "범주", "빈도(N)", "비율(%)"]
    assert all(len(row.cells[3].text.split(".")[1]) == 2 for row in table.rows)  # 소수 둘째 자리


# ---------------------------------------------------------------------------
# 탐색 (정규성)
# ---------------------------------------------------------------------------

EXAMINE_RENDERED = {"s1": 52, "s2": 39}
EXAMINE_PARA = {"s1": 32, "s2": 24}


@pytest.mark.parametrize("set_name", ["s1", "s2"])
def test_examine_table_and_paragraph_golden(set_name):
    expected = load_expected(set_name)
    prefix, vars_, by = EXAMINE_RUNS[set_name][0]
    assert by is None
    req = {"type": "examine", "variables": list(vars_)}
    res = _run(set_name, req)
    mapping = []
    for i, var in enumerate(vars_, start=1):
        part = explore_mapping(prefix, var, [var])
        assert_golden(_view(res, i), part, expected)
        mapping += _prefixed(part, i)
    by_addr = _expected_by_address(mapping, expected)
    assert rendered_vs_expected("examine", res, by_addr) == EXAMINE_RENDERED[set_name]
    paras = _paras("examine", req, res)
    assert len(paras) == len(vars_)
    assert paragraph_vs_expected(paras, by_addr) == EXAMINE_PARA[set_name]
    for p in paras:
        assert {s.verdict.claim_id for s in p.statements} == {"Kolmogorov-Smirnov", "Shapiro-Wilk"}


def test_examine_by_group_tables_golden():
    expected = load_expected("s1")
    prefix, vars_, by = EXAMINE_RUNS["s1"][1]
    req = {"type": "examine", "variables": list(vars_), "by": by}
    res = _run("s1", req)
    data = variables("s1")
    exp_rows = [[v, category_label(float(g))] for v in vars_ for g in np.unique(data[by])]
    mapping = []
    for i, exp_row in enumerate(exp_rows, start=1):
        part = explore_mapping(prefix, exp_row[0], exp_row)
        assert_golden(_view(res, i), part, expected)
        mapping += _prefixed(part, i)
    assert rendered_vs_expected("examine", res, _expected_by_address(mapping, expected)) == 104
    assert paragraphs("examine", repro.normalize_request(req), res) == []  # 집단별 문단은 아직 없음


# ---------------------------------------------------------------------------
# 대응표본 t (S2)
# ---------------------------------------------------------------------------


def test_paired_t_table_golden():
    expected = load_expected("s2")
    spec = PAIRED["s2"]
    prefix, a, b = spec["table"], spec["a"], spec["b"]
    ps, pt = f"{prefix}/paired_samples_statistics#1", f"{prefix}/paired_samples_test#1"
    mapping = []
    for ours, name in (("a", a), ("b", b)):
        for col, exp_col in GROUP_STAT_COLS.items():
            mapping.append((("paired_statistics", [ours], col), (ps, ["쌍 1", name], exp_col)))
    for col, exp_col in PAIRED_TEST_COLS.items():
        mapping.append((("paired_test", ["difference"], col), (pt, ["쌍 1", f"{a} - {b}"], exp_col)))
    req = {"type": "ttest_paired", "pairs": [[a, b]]}
    res = _run("s2", req)
    assert_golden(_view(res, 1), mapping, expected)
    by_addr = _expected_by_address(_prefixed(mapping, 1), expected)
    assert rendered_vs_expected("ttest_paired", res, by_addr) == 16
    specs = table_specs("ttest_paired", res)
    assert [s.title for s in specs] == [f"대응표본 통계 ({a}, {b})", f"대응표본 t 검정 ({a} − {b})"]
    assert paragraph_vs_expected(paragraphs("ttest_paired", req, res), by_addr) == 7


# ---------------------------------------------------------------------------
# 교차분석
# ---------------------------------------------------------------------------

CT_RENDERED = {"s1": 107, "s2": 89}


@pytest.mark.parametrize("set_name", ["s1", "s2"])
def test_crosstabs_table_golden(set_name):
    expected = load_expected(set_name)
    row_var, col_vars = CT_RUNS[set_name]
    req = {"type": "crosstabs", "rows": [row_var], "columns": list(col_vars)}
    res = _run(set_name, req)
    data = variables(set_name)
    mapping = []
    for i, col_var in enumerate(col_vars, start=1):
        part = ct_mapping(_view(res, i), i, row_var, col_var, data)
        assert_golden(_view(res, i), part, expected)
        mapping += _prefixed(part, i)
    by_addr = _expected_by_address(mapping, expected)
    assert rendered_vs_expected("crosstabs", res, by_addr) == CT_RENDERED[set_name]
    titles = [s.title for s in table_specs("crosstabs", res)]
    assert titles[:4] == [f"{row_var} × {col_vars[0]} 교차표 ({row_var}, {col_vars[0]})",
                          f"카이제곱 검정 ({row_var}, {col_vars[0]})", f"기대빈도 ({row_var}, {col_vars[0]})",
                          f"대칭적 측도 ({row_var}, {col_vars[0]})"]
    assert paragraph_vs_expected(paragraphs("crosstabs", req, res), by_addr) == 8


# ---------------------------------------------------------------------------
# Harman (S1 A2 = 독립변수 11문항의 첫 성분)
# ---------------------------------------------------------------------------


def test_harman_table_and_paragraph_golden():
    expected = load_expected("s1")
    req = {"type": "harman", "items": S1_IV, "reverse": ["xa3"]}
    res = _run("s1", req)
    tv = "factor_analysis#2/total_variance_explained#1"
    mapping = [
        (("harman", ["first_factor"], "eigenvalue"), (tv, ["1"], ["초기 고유값", "총계"])),
        (("harman", ["first_factor"], "percent_of_variance"), (tv, ["1"], ["초기 고유값", "분산의 %"])),
    ]
    assert_golden(res, mapping, expected)
    by_addr = _expected_by_address(mapping, expected)
    assert rendered_vs_expected("harman", res, by_addr) == 2
    table = render(res, table_specs("harman", res)[0])
    assert table.notes[0] == "첫 번째 요인이 설명하는 분산이 기준보다 작아 공통방법편의의 우려가 낮음."
    paras = _paras("harman", req, res)
    assert paragraph_vs_expected(paras, by_addr) == 2
    assert "공통방법편의" in paras[0].text and "고유값" in paras[0].text


# ---------------------------------------------------------------------------
# Baron–Kenny (PROCESS 모형 4 출력 토큰과 대조: S1 실행 1)
# ---------------------------------------------------------------------------


def test_baron_kenny_tables_and_paragraph_against_process():
    req = {"type": "baron_kenny", "x": "xa", "m": "med", "y": "yv", "cov": ["xb", "xc"]}
    res = _run("s1", req)
    run = process_run("s1", 1)
    sections = {"1": "OUTCOME VARIABLE: med", "2": "TOTAL EFFECT MODEL", "3": "OUTCOME VARIABLE: yv"}
    values: dict[str, float] = {}
    tokens = 0
    for step, section in sections.items():
        model = process_block(run, section, "Model")
        for row in model["rows"]:
            term = CONSTANT if row["label"] == "constant" else row["label"]
            for col, ours in {"coeff": "b", "se": "se", "t": "t", "p": "p"}.items():
                v = next(c["value"] for t in res["tables"] if t["id"] == "coefficients" for c in t["cells"]
                         if c["row"] == [step, term] and c["col"] == ours)
                assert process_fmt(v) == process_text(model, row["label"], col)
                values[address("coefficients", [step, term], ours)] = v
                tokens += 1
        summary = process_block(run, section, "Model Summary")
        for col, ours in {"R-sq": "r2", "F": "f", "df1": "df1", "df2": "df2", "p": "p"}.items():
            v = next(c["value"] for t in res["tables"] if t["id"] == "model_summary" for c in t["cells"]
                     if c["row"] == [step] and c["col"] == ours)
            assert process_fmt(v) == process_text(summary, None, col)
            values[address("model_summary", [step], ours)] = v
            tokens += 1
    normal = process_block(run, "TOTAL, DIRECT, AND INDIRECT EFFECTS OF X ON Y", "Normal theory test for indirect effect(s):")
    for col, ours in {"Effect": "effect", "se": "se", "Z": "z", "p": "p"}.items():
        v = next(c["value"] for t in res["tables"] if t["id"] == "sobel" for c in t["cells"] if c["col"] == ours)
        assert process_fmt(v) == process_text(normal, "med", col)
        values[address("sobel", ["indirect"], ours)] = v
        tokens += 1
    assert tokens == 4 * (4 + 4 + 5) + 5 * 3 + 4
    specs = table_specs("baron_kenny", res)
    assert [s.title for s in specs] == ["Baron–Kenny 단계별 매개회귀", "단계별 모형 요약", "Sobel 검정"]
    compared = 0
    for spec in specs:
        for row in render(res, spec).rows:
            for c in row.cells:
                if c.source in values:
                    kind = next(cc["kind"] for t in res["tables"] if t["id"] == c.source.split("/")[0]
                                for cc in t["cells"] if address(t["id"], cc["row"], cc["col"]) == c.source)
                    v = values[c.source]
                    if kind == "p":
                        want = numfmt.fmt_p(v, "C", "table")
                    elif kind == "df":
                        want = numfmt.fmt_df(v, 3)
                    else:
                        want = numfmt.fmt_stat(v, 3, drop_leading_zero=c.drop_leading_zero)
                    assert c.text.rstrip("*") == want, (c.source, c.text, want)
                    compared += 1
    assert compared == tokens
    notes = render(res, specs[0]).notes
    assert notes[0] in ("단계별 판정: 완전매개", "단계별 판정: 부분매개", "단계별 판정: 매개효과 없음")
    paras = _paras("baron_kenny", req, res)
    text = paras[0].text
    assert text.startswith("xa와 yv의 관계에서 med의 매개효과를 검증하기 위해") and "Sobel 검정 결과" in text
    roles = {s.verdict.claim_id: s.verdict for s in paras[0].statements}
    assert {"a", "c", "b", "c_prime", "mediation", "sobel"} <= set(roles)
    assert roles["mediation"].criterion == "baron_kenny" and roles["sobel"].criterion == "sobel"


def test_catalog_lists_new_types():
    for kind in ("frequencies", "examine", "ttest_paired", "crosstabs", "harman", "baron_kenny"):
        assert kind in SPEC_TYPES
    for kind in ("frequencies", "examine", "harman", "baron_kenny"):
        assert kind in PARAGRAPH_TYPES


def test_error_results_render_error_note_only():
    res = execute(golden_sample("s1"), SCORES["s1"], {"id": "e", "request": {"type": "harman", "items": ["xa1", "id"]}})
    assert res["status"] == "error"
    for kind in ("harman", "baron_kenny", "frequencies", "examine", "crosstabs", "ttest_paired"):
        for spec in table_specs(kind, res):
            t = render(res, spec)
            assert t.rows == [] and any(n.startswith("분석 오류") for n in t.notes)
