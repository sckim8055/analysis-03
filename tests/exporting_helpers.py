"""T-18 내보내기 테스트 공용 도우미.

- 실제 결과: golden/synthetic 자료(golden_data*.py)로 계산한 statcore 결과와, reporting.specs 의
  기본 명세로 렌더링한 표.
- xlsx·docx 를 다시 여는 작은 도우미 (openpyxl, python-docx).
"""

from __future__ import annotations

import io
import zipfile
from functools import cache

import openpyxl
from golden_data import raw, scores
from golden_data_group import group_data
from golden_data_regression import s1_moderation_variables
from golden_runner import assert_valid_result
from reporting import specs
from reporting.numfmt import DisplaySettings
from reporting.table import Table, render
from statcore.context import make_context
from statcore.descriptives import correlations, descriptives
from statcore.group_tests import independent_t, oneway_anova
from statcore.regression import hierarchical_regression
from statcore.reliability import cronbach_alpha

# 결과의 analysis → 기본 명세 함수
SPEC_FUNCS = {
    "descriptives": [specs.descriptives_spec],
    "correlations": [specs.correlation_spec],
    "reliability.alpha": [specs.reliability_spec, specs.item_total_spec],
    "regression.hierarchical": [specs.regression_coefficients_spec, specs.regression_model_summary_spec],
    "ttest.independent": [specs.independent_t_spec, specs.independent_t_group_spec],
    "anova.oneway": [specs.oneway_anova_spec],
}

SETTINGS = [
    DisplaySettings(),
    DisplaySettings(p_mode="A"),
    DisplaySettings(p_mode="B", star_target="beta"),
    DisplaySettings(decimals={"estimate": 2, "se": 4, "statistic": 2, "df": 1, "ci": 4, "other": 1}),
]

# 신뢰도 실행: (세트, 문항, 역문항, 척도 최소, 척도 최대, 결과 행 → SPSS 행, 기대 표 번호)
# golden_s1.sps 의 RELIABILITY 4개, golden_s2.sps 의 2개와 같은 순서.
RELIABILITY_RUNS = {
    "s1_xa": ("s1", ("xa1", "xa2", "xa3", "xa4"), ("xa3",), 1, 7, {"xa3": "xa3r"}, 1),
    "s1_xa_raw": ("s1", ("xa1", "xa2", "xa3", "xa4"), (), None, None, {}, 2),
    "s1_xc": ("s1", ("xc1", "xc2", "xc3"), (), None, None, {}, 3),
    "s1_med": ("s1", ("m1", "m2", "m3", "m4", "m5"), ("m4",), 1, 7, {"m4": "m4r"}, 4),
    "s2_pv": ("s2", ("p1", "p2", "p3", "p4"), (), None, None, {}, 1),
    "s2_ybv": ("s2", ("yb1", "yb2", "yb3"), (), None, None, {}, 2),
}

# 회귀 실행: (세트, 기대 표 번호, 종속변수, 블록, /STATISTICS 에 TOL 이 있는지)
REGRESSION_RUNS = {
    "s1_r1": ("s1", 1, "yv", [["xa", "xb", "xc"], ["med"]], True),
    "s1_r2": ("s1", 2, "yv", [["cmed"], ["cwv"], ["cmedwv"]], True),
    "s1_r3": ("s1", 3, "med", [["cxa"], ["gdum"], ["cxag"]], False),
    "s2_r1": ("s2", 1, "ybv", [["pv"], ["qv"]], True),
}


def _checked(result: dict) -> dict:
    assert_valid_result(result)
    assert result["status"] == "ok", result["messages"]
    return result


@cache
def reliability_result(key: str) -> dict:
    set_name, items, reverse, lo, hi, _labels, _index = RELIABILITY_RUNS[key]
    data = raw(set_name)
    kwargs = {"reverse": list(reverse), "scale_min": lo, "scale_max": hi} if reverse else {}
    n = len(data[items[0]])
    return _checked(cronbach_alpha(make_context(n), {k: data[k] for k in items}, **kwargs))


def _regression_data(set_name: str) -> dict:
    out = dict(scores(set_name))
    if set_name == "s1":
        out.update(s1_moderation_variables())
    return out


@cache
def regression_result(key: str) -> dict:
    set_name, _index, dep, block_names, _tol = REGRESSION_RUNS[key]
    data = _regression_data(set_name)
    blocks = [{nm: data[nm] for nm in names} for names in block_names]
    return _checked(hierarchical_regression(make_context(len(data[dep])), data[dep], dep, blocks))


@cache
def descriptives_result(set_name: str) -> dict:
    sc = scores(set_name)
    return _checked(descriptives(make_context(len(next(iter(sc.values())))), sc))


@cache
def all_results() -> dict[str, dict]:
    """여러 분석의 실제 결과 (T-17 명세 테스트와 같은 범위)."""
    out: dict[str, dict] = {}
    for s in ("s1", "s2"):
        out[f"{s}_descriptives"] = descriptives_result(s)
        sc = scores(s)
        out[f"{s}_correlations"] = _checked(correlations(make_context(len(next(iter(sc.values())))), sc))
    for key in RELIABILITY_RUNS:
        out[f"alpha_{key}"] = reliability_result(key)
    for key in REGRESSION_RUNS:
        out[f"reg_{key}"] = regression_result(key)
    for s, group, var in (("s1", "gender", "yv"), ("s1", "gender", "xa"), ("s2", "grp", "pv"), ("s2", "grp", "ybv")):
        d = group_data(s)
        out[f"{s}_t_{var}"] = _checked(independent_t(make_context(len(d[var])), d[var], d[group], 1, 2))
    for s, group, var in (("s1", "region", "yv"), ("s1", "agegrp", "med"), ("s2", "g3", "pv")):
        d = group_data(s)
        out[f"{s}_anova_{group}_{var}"] = _checked(oneway_anova(make_context(len(d[var])), d[var], d[group]))
    return out


def rendered_tables(settings: DisplaySettings | None = None) -> list[tuple[dict, Table]]:
    """모든 실제 결과를 기본 명세로 렌더링한 (결과, 표) 목록."""
    out = []
    for result in all_results().values():
        for spec_func in SPEC_FUNCS[result["analysis"]]:
            out.append((result, render(result, spec_func(result), settings)))
    return out


def source_cell(result: dict, source: str) -> dict:
    """출처 주소 ``<표 id>/<행>/<열>`` 의 결과 셀."""
    table_id, row_text, col = source.split("/")
    row = row_text.split(".")
    for table in result["tables"]:
        if table["id"] == table_id:
            for cell in table["cells"]:
                if cell["row"] == row and cell["col"] == col:
                    return cell
    raise KeyError(source)


def load_xlsx(data: bytes) -> openpyxl.Workbook:
    return openpyxl.load_workbook(io.BytesIO(data))


def zip_parts(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {name: z.read(name) for name in z.namelist()}


# 문서 부품 어디에도 나오면 안 되는 문자열 (사용자 이름·컴퓨터 경로·라이브러리 기본 작성자)
FORBIDDEN_METADATA = (b"/home/", b"/Users/", b"C:\\", b"\\Users\\", b"python-docx", b"openpyxl</dc:creator")

INJECTIONS = ('=HYPERLINK("http://x","y")', "+cmd|' /C calc'!A0", "@SUM(1)", "-2+3", "=1+1")
