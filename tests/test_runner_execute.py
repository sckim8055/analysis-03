"""T-34 runner.execute: 이름 해석, 점수 규칙, 결측 규칙, 집단 선택, 오류 결과, 결정성, Baron–Kenny.

결측: dataprep.AnalysisSample 은 item·demographic 열에 결측을 허용하지 않고, role other 열에 결측이
있으면 column() 이 column_not_numeric 을 낸다 (실제 표본으로는 NaN 이 들어오지 않음 — 아래 테스트로
확인). 분석별 결측 규칙은 같은 인터페이스에서 column() 이 NaN 을 돌려주는 표본(NanSample)으로 시험한다.
"""

from __future__ import annotations

import copy

import numpy as np
import pytest

from dataprep import AnalysisSample, Dataset, apply
from golden_runner import assert_valid_result
from repro import build_files
from repro.aliases import AliasMap
from repro.errors import ReproError
from repro.syntax import ANALYSIS_TYPES, analysis_commands, normalize_request
from repro_fixtures import normalize
from runner import RESULT_TYPES, execute, request_hash, spss_mean
from runner_fixtures import SCORES, golden_sample
from statcore.context import make_context
from statcore.descriptives import correlations, descriptives
from statcore.process import process_model
from statcore.regression import hierarchical_regression
from statcore.result import get_cell
from statcore.scores import scale_score
from statcore.serialize import result_hash, to_bytes

N = 80
RNG_SEED = 20261129


def _dataset(n: int = N, extra: dict | None = None, extra_book: dict | None = None) -> Dataset:
    rng = np.random.default_rng(RNG_SEED)
    z = rng.normal(size=n)
    cols: dict[str, list] = {}
    for i in range(1, 7):
        v = np.clip(np.round(3 + z * 0.8 + rng.normal(scale=0.9, size=n)), 1, 5)
        cols[f"q{i}"] = [float(x) for x in (6 - v if i == 3 else v)]
    for i in (1, 2):
        cols[f"a{i}"] = [float(x) for x in np.clip(np.round(4 + z + rng.normal(size=n)), 1, 7)]
    cols["gender"] = [float(x) for x in rng.integers(1, 3, size=n)]
    cols["grp3"] = [float(x) for x in rng.integers(1, 4, size=n)]
    cols["x"] = [float(v) for v in z + rng.normal(scale=0.5, size=n)]
    cols["txt"] = ["가" if i % 2 else "1" for i in range(n)]
    cols.update(extra or {})
    book = {f"q{i}": {"role": "item", "scale_min": 1.0, "scale_max": 5.0} for i in range(1, 7)}
    book.update({f"a{i}": {"role": "item", "scale_min": 1.0, "scale_max": 7.0} for i in (1, 2)})
    book.update({"gender": {"role": "demographic"}, "grp3": {"role": "demographic"}})
    book.update(extra_book or {})
    return Dataset(cols, codebook=book)


def _sample(**kw) -> AnalysisSample:
    s = AnalysisSample.confirm(apply(_dataset(**kw), []))
    assert s.ok, s
    return s


SAMPLE = _sample()
SC = [
    {"name": "s1", "items": ["q1", "q2", "q3"], "reverse": ["q3"]},
    {"name": "s2", "items": ["q4", "q5", "q6"]},
]


class NanSample:
    """AnalysisSample 과 같은 인터페이스. column() 이 지정한 행에 NaN 을 넣어 돌려준다."""

    def __init__(self, base: AnalysisSample, holes: dict[str, list[int]]) -> None:
        self._base, self._holes = base, holes
        self.names, self.n, self.sample_hash = base.names, base.n, base.sample_hash

    def meta(self, name):
        return self._base.meta(name)

    def column(self, name):
        arr = self._base.column(name)
        arr[self._holes.get(name, [])] = np.nan
        return arr


def _run(request, scores=SC, sample=SAMPLE, group=None, aid="a1", **kw) -> dict:
    analysis = {"id": aid, "request": request}
    if group is not None:
        analysis["group"] = group
    res = execute(sample, scores, analysis, **kw)
    assert_valid_result(res)
    return res


def _ok(res: dict) -> dict:
    assert res["status"] == "ok", res["messages"]
    return res


def _error(res: dict, code: str) -> dict:
    assert res["status"] == "error"
    assert res["tables"] == []
    errors = [m for m in res["messages"] if m["level"] == "error"]
    assert [m["code"] for m in errors] == [code], res["messages"]
    return errors[0]["detail"]


def _codes(res: dict) -> list[str]:
    return [m["code"] for m in res["messages"]]


# ---------------------------------------------------------------------------
# 모든 분석 종류
# ---------------------------------------------------------------------------
ALL_TYPES = {
    "frequencies": {"type": "frequencies", "variables": ["gender", "q1"]},
    "descriptives": {"type": "descriptives", "variables": ["s1", "s2", "x"]},
    "correlations": {"type": "correlations", "variables": ["s1", "s2", "x"]},
    "reliability": {"type": "reliability", "items": ["q1", "q2", "q3"], "reverse": ["q3"], "scale_name": "척도"},
    "examine": {"type": "examine", "variables": ["s1", "x"], "by": "gender"},
    "ttest_independent": {"type": "ttest_independent", "group": "gender", "values": [1, 2], "variables": ["s1", "x"]},
    "ttest_paired": {"type": "ttest_paired", "pairs": [["s1", "s2"], ["q1", "q2"]]},
    "oneway": {"type": "oneway", "variables": ["s1"], "factor": "grp3"},
    "crosstabs": {"type": "crosstabs", "rows": ["gender"], "columns": ["grp3", "q1"]},
    "regression": {"type": "regression", "dv": "s2", "blocks": [["s1"], ["x"]]},
    "moderated_regression": {"type": "moderated_regression", "dv": "s2", "x": "s1", "w": "x"},
    "factor": {"type": "factor", "items": ["q1", "q2", "q3", "q4", "q5", "q6"], "reverse": ["q3"]},
    "harman": {"type": "harman", "items": ["q1", "q2", "q3", "q4", "q5", "q6"], "reverse": ["q3"]},
    "process": {"type": "process", "model": 4, "y": "s2", "x": "s1", "m": ["x"], "boot": 1000, "seed": 7},
    "baron_kenny": {"type": "baron_kenny", "x": "s1", "m": "x", "y": "s2"},
}
ANALYSIS_NAMES = {
    "frequencies": "frequencies", "descriptives": "descriptives", "correlations": "correlations",
    "reliability": "reliability.alpha", "examine": "explore", "ttest_independent": "ttest.independent",
    "oneway": "anova.oneway", "crosstabs": "crosstabs", "regression": "regression.hierarchical",
    "moderated_regression": "regression.hierarchical", "process": "process.model4",
    "baron_kenny": "mediation.baron_kenny",
}


def test_every_analysis_type_is_handled():
    assert set(RESULT_TYPES) == set(ANALYSIS_TYPES) == set(ALL_TYPES)


@pytest.mark.parametrize("kind", list(ALL_TYPES))
def test_every_type_runs(kind):
    res = _ok(_run(ALL_TYPES[kind]))
    if kind in ANALYSIS_NAMES:
        assert res["analysis"] == ANALYSIS_NAMES[kind]
    assert res["messages"][0]["code"] == "runner"
    detail = res["messages"][0]["detail"]
    assert detail["analysis_id"] == "a1" and detail["type"] == kind
    assert res["inputs"]["model_hash"] == detail["request_hash"] == request_hash(ALL_TYPES[kind])
    assert res["inputs"]["sample_hash"] == SAMPLE.sample_hash
    assert res["inputs"]["seed"] == (7 if kind == "process" else None)
    # 같은 요청으로 신택스도 만들 수 있다
    aliases = AliasMap.generate(SAMPLE.names, ["q3"], ["s1", "s2"])
    assert analysis_commands(ALL_TYPES[kind], aliases)


def test_parts_tables_are_prefixed():
    res = _ok(_run(ALL_TYPES["crosstabs"]))
    ids = {t["id"] for t in res["tables"]}
    assert ids == {f"p{i}_{t}" for i in (1, 2) for t in ("crosstabulation", "chi_square", "symmetric_measures")}
    assert [p["label"] for p in res["options"]["parts"]] == [{"row": "gender", "column": "grp3"},
                                                             {"row": "gender", "column": "q1"}]
    res = _ok(_run(ALL_TYPES["examine"]))
    labels = [p["label"] for p in res["options"]["parts"]]
    assert labels == [{"variable": v, "by": "gender", "value": g} for v in ("s1", "x") for g in (1.0, 2.0)]


# ---------------------------------------------------------------------------
# 점수와 역문항
# ---------------------------------------------------------------------------
def test_spss_mean_rule():
    a = np.array([1.0, np.nan, np.nan, 4.0])
    b = np.array([3.0, 2.0, np.nan, 5.0])
    c = np.array([5.0, 4.0, np.nan, np.nan])
    out = spss_mean([a, b, c])
    assert out[0] == 3.0 and out[1] == 3.0 and np.isnan(out[2]) and out[3] == 4.5


def test_score_equals_statcore_scale_score_bitwise_without_missing():
    """결측이 없으면 MEAN 규칙은 statcore.scores.scale_score 와 비트 단위로 같다 (골든 S1 의 점수)."""
    sample = golden_sample("s1")
    for s in SCORES["s1"]:
        res = _ok(execute(sample, SCORES["s1"], {"id": "d", "request": {"type": "descriptives", "variables": [s["name"]]}}))
        items = {i: sample.column(i) for i in s["items"]}
        ref = scale_score(items, s["reverse"], 1, 7)
        ours = spss_mean([(8 - sample.column(i)) if i in s["reverse"] else sample.column(i) for i in s["items"]])
        assert np.array_equal(ours, ref)
        assert get_cell(res, "descriptives", [s["name"]], "mean") == ref.sum() / ref.shape[0]


def test_reverse_uses_codebook_scale():
    res = _ok(_run({"type": "descriptives", "variables": ["s1"]}))
    q = {i: SAMPLE.column(f"q{i}") for i in (1, 2, 3)}
    ref = (q[1] + q[2] + (6 - q[3])) / 3
    assert get_cell(res, "descriptives", ["s1"], "mean") == pytest.approx(ref.mean(), rel=1e-15)
    # 7점 척도 문항은 8 − x
    res = _ok(_run({"type": "descriptives", "variables": ["sa"]}, scores=[{"name": "sa", "items": ["a1", "a2"],
                                                                           "reverse": ["a2"]}]))
    ref = (SAMPLE.column("a1") + 8 - SAMPLE.column("a2")) / 2
    assert get_cell(res, "descriptives", ["sa"], "mean") == pytest.approx(ref.mean(), rel=1e-15)


def test_reliability_reverse_equals_prereversed():
    rev = _ok(_run(ALL_TYPES["reliability"]))
    assert rev["options"]["reverse"] == ["q3"] and rev["options"]["scale_max"] == 5.0
    alpha = get_cell(rev, "reliability", ["scale"], "alpha")
    raw = _ok(_run({**ALL_TYPES["reliability"], "reverse": []}))
    assert get_cell(raw, "reliability", ["scale"], "alpha") < alpha  # 뒤집지 않으면 알파가 낮다


# ---------------------------------------------------------------------------
# 결측 (NanSample)
# ---------------------------------------------------------------------------
HOLES = {"q1": [0, 1], "q2": [1], "q3": [1, 2], "x": [5, 6, 7], "q4": [10]}


def test_score_mean_of_present_items_and_missing_only_when_all_missing():
    smp = NanSample(SAMPLE, HOLES)
    res = _ok(_run({"type": "descriptives", "variables": ["s1", "s2", "x"]}, sample=smp))
    # 행 1 은 s1 의 세 문항이 모두 결측 → s1 결측. 행 0, 2 는 남은 문항 평균.
    assert get_cell(res, "descriptives", ["s1"], "n") == N - 1
    assert get_cell(res, "descriptives", ["s2"], "n") == N  # q4 하나만 결측 → 평균 유지
    assert get_cell(res, "descriptives", ["x"], "n") == N - 3  # DESCRIPTIVES: 변수별 결측
    q = {i: smp.column(f"q{i}") for i in (1, 2, 3)}
    s1 = spss_mean([q[1], q[2], 6 - q[3]])
    assert s1[0] == (q[2][0] + 6 - q[3][0]) / 2 and np.isnan(s1[1]) and s1[2] == (q[1][2] + q[2][2]) / 2
    assert get_cell(res, "descriptives", ["s1"], "mean") == pytest.approx(np.nanmean(s1), rel=1e-14)
    assert "missing_cases_excluded" in _codes(res)


def test_correlations_pairwise():
    smp = NanSample(SAMPLE, HOLES)
    res = _ok(_run({"type": "correlations", "variables": ["s1", "s2", "x"]}, sample=smp))
    s1 = _ok(_run({"type": "descriptives", "variables": ["s1"]}, sample=smp))
    assert get_cell(res, "correlations", ["s1", "x"], "n") == N - 4  # 행 1 (s1) + 5, 6, 7 (x)
    assert get_cell(res, "correlations", ["s1", "s2"], "n") == N - 1
    assert get_cell(res, "correlations", ["x", "x"], "n") == N - 3
    assert get_cell(res, "correlations", ["s1", "s1"], "r") == 1.0
    assert get_cell(res, "correlations", ["s1", "s1"], "p") is None
    assert res["options"]["missing"] == "pairwise"
    # 쌍별 값 = 그 쌍의 완전 사례로 statcore.correlations
    from runner.resolve import Data, normalize_scores
    d = Data(smp, normalize_scores(SC, smp))
    a, b = d.var("s1"), smp.column("x")
    keep = ~np.isnan(a) & ~np.isnan(b)
    ref = correlations(make_context(int(keep.sum())), {"s1": a[keep], "x": b[keep]})
    assert get_cell(res, "correlations", ["s1", "x"], "r") == get_cell(ref, "correlations", ["s1", "x"], "r")
    assert get_cell(res, "correlations", ["x", "s1"], "p") == get_cell(ref, "correlations", ["x", "s1"], "p")
    assert get_cell(s1, "descriptives", ["s1"], "n") == N - 1


def test_listwise_regression_process_and_reliability():
    smp = NanSample(SAMPLE, HOLES)
    reg = _ok(_run({"type": "regression", "dv": "s2", "blocks": [["s1"], ["x"]]}, sample=smp))
    assert reg["inputs"]["n"] == N - 4
    assert get_cell(reg, "anova", ["2", "total"], "df") == N - 5
    proc = _ok(_run({"type": "process", "model": 4, "y": "s2", "x": "s1", "m": ["x"], "boot": 0}, sample=smp))
    assert proc["inputs"]["n"] == N - 4
    rel = _ok(_run(ALL_TYPES["reliability"], sample=smp))
    assert rel["inputs"]["n"] == N - 3  # 행 0, 1, 2
    msg = next(m for m in rel["messages"] if m["code"] == "missing_cases_excluded")
    assert msg["detail"] == {"rule": "listwise", "variables": ["q1", "q2", "q3"], "excluded": 3}
    freq = _ok(_run({"type": "frequencies", "variables": ["q1", "gender"]}, sample=smp))
    assert get_cell(part(freq, 1), "frequencies", ["total"], "count") == N - 2
    assert get_cell(part(freq, 2), "frequencies", ["total"], "count") == N


def part(res, i):
    from runner_fixtures import part_view
    return part_view(res, i)


def test_moderation_centering_uses_aggregate_mean_not_listwise_rows():
    """AGGREGATE MEAN(x) 는 x 가 결측이 아닌 모든 행의 평균 (REGRESSION 의 목록별 사례와 다를 수 있음)."""
    smp = NanSample(SAMPLE, {"x": [5, 6, 7], "q1": [9, 10]})  # q1 (종속변수) 결측 행은 x 평균에는 들어감
    res = _ok(_run({"type": "moderated_regression", "dv": "q1", "x": "x", "w": "s2", "durbin": True},
                   sample=smp, scores=SC))
    terms = next(m for m in res["messages"] if m["code"] == "moderation_terms")["detail"]
    x = smp.column("x")
    assert terms["x"]["mean"] == x[~np.isnan(x)].sum() / (N - 3)
    y = smp.column("q1")
    listwise = ~np.isnan(x) & ~np.isnan(y)
    assert terms["x"]["mean"] != pytest.approx(x[listwise].mean(), rel=1e-12)  # 목록별 사례의 평균이 아님
    assert terms["product"]["term"] == "c_x×c_s2"
    from runner.resolve import Data, normalize_scores
    s2 = Data(smp, normalize_scores(SC, smp)).var("s2")
    cx, cw = x - terms["x"]["mean"], s2 - terms["w"]["mean"]
    keep = ~np.isnan(cx) & ~np.isnan(cw) & ~np.isnan(y)
    assert res["inputs"]["n"] == int(keep.sum()) == N - 5
    ref = hierarchical_regression(make_context(int(keep.sum())), y[keep], "q1",
                                  [{"c_x": cx[keep]}, {"c_s2": cw[keep]}, {"c_x×c_s2": (cx * cw)[keep]}])
    for row in (["3", "c_x"], ["3", "c_x×c_s2"], ["3", "(constant)"]):
        assert get_cell(res, "coefficients", row, "b") == get_cell(ref, "coefficients", row, "b")
    assert get_cell(res, "model_summary", ["3"], "durbin_watson") == get_cell(ref, "model_summary", ["3"], "durbin_watson")


def test_baron_kenny_refuses_different_listwise_sets():
    smp = NanSample(SAMPLE, {"x": [4]})  # M(=x) 만 결측 → M~X 와 Y~X 의 사례가 다름
    detail = _error(_run({"type": "baron_kenny", "x": "s1", "m": "x", "y": "s2"}, sample=smp), "unsupported_missing")
    assert detail["n_by_regression"] == [N - 1, N, N - 1]
    smp = NanSample(SAMPLE, {"q1": [4], "q2": [4], "q3": [4]})  # X(=s1) 결측 → 세 회귀 모두 같은 사례
    assert _ok(_run({"type": "baron_kenny", "x": "s1", "m": "x", "y": "s2"}, sample=smp))["inputs"]["n"] == N


def test_real_sample_other_column_with_missing_is_error():
    """실제 AnalysisSample: role other 열의 결측은 column() 이 거부한다 → column_not_numeric 오류 결과."""
    smp = _sample(extra={"o": [None if i < 3 else float(i) for i in range(N)]})
    assert _ok(_run({"type": "descriptives", "variables": ["x"]}, sample=smp))  # 참조하지 않으면 문제 없음
    detail = _error(_run({"type": "descriptives", "variables": ["o"]}, sample=smp), "column_not_numeric")
    assert detail["column"] == "o" and detail["count"] == 3


# ---------------------------------------------------------------------------
# 집단 선택
# ---------------------------------------------------------------------------
def test_group_filter_selects_rows_and_centers_within_group():
    g = SAMPLE.column("gender")
    res = _ok(_run({"type": "descriptives", "variables": ["x"]}, group={"variable": "gender", "value": 2}))
    assert res["inputs"]["group"] == {"var": "gender", "value": 2.0}
    assert res["inputs"]["n"] == int((g == 2).sum())
    assert get_cell(res, "descriptives", ["x"], "mean") == pytest.approx(SAMPLE.column("x")[g == 2].mean(), rel=1e-14)
    mod = _ok(_run(ALL_TYPES["moderated_regression"], group={"variable": "gender", "value": 1}))
    terms = next(m for m in mod["messages"] if m["code"] == "moderation_terms")["detail"]
    assert terms["w"]["mean"] == pytest.approx(SAMPLE.column("x")[g == 1].mean(), rel=1e-14)


def test_group_process_equals_engine_on_subset():
    g = SAMPLE.column("gender")
    req = {"type": "process", "model": 1, "y": "q1", "x": "x", "w": "q2", "moments": True}
    res = _ok(_run(req, group={"variable": "gender", "value": 1}))
    keep = g == 1
    data = {k: SAMPLE.column(k)[keep] for k in ("q1", "x", "q2")}
    ref = process_model(make_context(int(keep.sum())), data, model=1, y="q1", x="x", w="q2", moments=1)
    assert res["tables"] == ref["tables"]
    assert res["options"] == ref["options"]


@pytest.mark.parametrize("group, code", [
    ({"variable": "gender", "value": 3}, "empty_group"),
    ({"variable": "없음", "value": 1}, "unknown_variable"),
    ({"variable": "s1", "value": 1}, "invalid_group"),
    ({"variable": "gender"}, "invalid_group"),
    ({"variable": "gender", "value": float("nan")}, "invalid_group"),
])
def test_group_errors(group, code):
    _error(_run({"type": "descriptives", "variables": ["x"]}, group=group), code)


# ---------------------------------------------------------------------------
# 오류 결과 (예외 아님)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("request_, scores, code", [
    ({"type": "descriptives", "variables": ["없는변수"]}, SC, "unknown_variable"),
    ({"type": "descriptives", "variables": ["x"]}, [{"name": "x", "items": ["q1", "q2"]}], "score_name_clash"),
    ({"type": "descriptives", "variables": ["txt"]}, SC, "column_not_numeric"),
    ({"type": "descriptives", "variables": ["s9"]}, [{"name": "s9", "items": ["q1", "zz"]}], "unknown_variable"),
    ({"type": "descriptives", "variables": ["s9"]}, [{"name": "s9", "items": ["q1", "x"]}], "not_item"),
    ({"type": "descriptives", "variables": ["s9"]}, [{"name": "s9", "items": ["q1"], "reverse": ["q2"]}], "invalid_score"),
    ({"type": "reliability", "items": ["s1", "q2"], "scale_name": "a"}, SC, "not_item"),
    ({"type": "reliability", "items": ["gender", "q2"], "scale_name": "a"}, SC, "not_item"),
    ({"type": "factor", "items": ["q1", "a1", "q2"], "reverse": ["q1", "a1"]}, SC, "unsupported_option"),
    ({"type": "ttest_independent", "group": "gender", "values": [1, 2], "variables": ["x"], "ci": 0.9}, SC,
     "unsupported_option"),
    ({"type": "ttest_paired", "pairs": [["q1", "q2"]], "ci": 0.99}, SC, "unsupported_option"),
    ({"type": "oneway", "variables": ["x"], "factor": "grp3", "alpha": 0.01}, SC, "unsupported_option"),
    ({"type": "frequencies"}, SC, "invalid_request"),
    ({"type": "nope"}, SC, "unknown_analysis"),
    ({"type": "process", "model": 4, "y": "s2", "x": "s1", "m": ["x"]}, SC, "invalid_request"),
    ({"type": "baron_kenny", "x": "s1", "y": "s2"}, SC, "invalid_request"),
    ({"type": "crosstabs", "rows": ["gender"], "columns": ["gender"]}, SC, "invalid_request"),
    ({"type": "correlations", "variables": ["x", "q1"]}, SC, None),
])
def test_user_errors_are_error_results(request_, scores, code):
    res = _run(request_, scores=scores)
    if code is None:
        _ok(res)
    else:
        _error(res, code)


def test_statcore_errors_pass_through_with_part():
    smp = _sample(extra={"c": [3.0] * N}, extra_book={"c": {"role": "demographic"}})
    detail = _error(_run({"type": "correlations", "variables": ["x", "c"]}, sample=smp), "zero_variance")
    assert detail == {"variables": ["c"]}
    # T-36: 정수가 아닌 값의 빈도표는 이제 오류가 아니다 (행 키 v=…). 부분 번호가 붙는 오류 전달은
    # 교차분석의 정수가 아닌 범주 코드로 확인한다.
    _ok(_run({"type": "frequencies", "variables": ["gender", "x"]}))
    detail = _error(_run({"type": "crosstabs", "rows": ["gender"], "columns": ["grp3", "x"]}),
                    "non_integer_code")
    assert detail["part"] == 2 and detail["label"] == {"row": "gender", "column": "x"}


def test_invalid_analysis_items():
    _error(execute(SAMPLE, SC, {"id": "bad id!", "request": ALL_TYPES["descriptives"]}), "invalid_analysis_id")
    _error(execute(SAMPLE, SC, {"id": "a", "request": ALL_TYPES["descriptives"], "title": "x"}), "invalid_analysis")
    _error(execute(SAMPLE, SC, ["not", "a", "dict"]), "invalid_analysis")
    _error(execute(SAMPLE, "s1", {"id": "a", "request": ALL_TYPES["descriptives"]}), "invalid_score")
    with pytest.raises(ValueError):
        execute(SAMPLE, SC, {"id": "a", "request": ALL_TYPES["descriptives"]}, engine_options={"bogus": 1})


def test_display_options_drop_unrequested_cells():
    full = _ok(_run({"type": "regression", "dv": "s2", "blocks": [["s1"], ["x"]]}))
    thin = _ok(_run({"type": "regression", "dv": "s2", "blocks": [["s1"], ["x"]], "collin": False, "durbin": False}))
    ids = {t["id"] for t in thin["tables"]}
    assert "collinearity_diagnostics" in {t["id"] for t in full["tables"]} and "collinearity_diagnostics" not in ids
    cols = {c["col"] for t in thin["tables"] for c in t["cells"]}
    assert not cols & {"vif", "min_tolerance", "durbin_watson"}
    assert get_cell(full, "model_summary", ["2"], "durbin_watson") is not None
    assert get_cell(thin, "coefficients", ["2", "x"], "b") == get_cell(full, "coefficients", ["2", "x"], "b")
    assert get_cell(thin, "excluded_variables", ["1", "x"], "tolerance") is not None  # SPSS 가 항상 출력
    assert "omitted_cells" in _codes(thin) and "omitted_cells" not in _codes(full)


# ---------------------------------------------------------------------------
# 결정성과 요청 해시
# ---------------------------------------------------------------------------
def test_deterministic_bytes():
    for kind in ("process", "examine", "correlations", "baron_kenny"):
        a = _run(ALL_TYPES[kind], group={"variable": "gender", "value": 1})
        b = _run(copy.deepcopy(ALL_TYPES[kind]), group={"value": 1.0, "variable": "gender"})
        assert to_bytes(a) == to_bytes(b)
        assert result_hash(a) == result_hash(b)


def test_request_hash_ignores_key_order_and_number_form():
    req = {"type": "process", "model": 7, "y": "s2", "x": "s1", "m": ["x"], "w": "q1", "boot": 1000, "seed": 3,
           "center": 1, "conf": 95}
    shuffled = dict(reversed(list(req.items())))
    shuffled["conf"] = 95.0
    group = {"variable": "gender", "value": 1}
    assert request_hash(req, group) == request_hash(shuffled, {"value": 1.0, "variable": "gender"})
    assert request_hash(req) == request_hash(normalize_request(req))  # 기본값을 채운 요청과 같음
    assert request_hash(req) != request_hash(req, group)
    assert request_hash(req, group) != request_hash(req, {"variable": "gender", "value": 2})
    assert request_hash(req) != request_hash({**req, "seed": 4})
    assert request_hash(req).startswith("sha256:") and len(request_hash(req)) == 71
    with pytest.raises(ReproError):
        request_hash({"type": "nope"})
    res = _run(req, group=group)
    assert res["inputs"]["model_hash"] == request_hash(req, group)


def test_measurement_hash_tracks_score_definitions():
    req = {"type": "descriptives", "variables": ["s1"]}
    a = _run(req)
    b = _run(req, scores=[{"name": "s1", "items": ["q1", "q2", "q3"], "reverse": []}, SC[1]])
    c = _run({"type": "descriptives", "variables": ["x"]})
    assert a["inputs"]["measurement_hash"] != b["inputs"]["measurement_hash"]
    assert a["inputs"]["model_hash"] == b["inputs"]["model_hash"]
    assert c["inputs"]["measurement_hash"] is None


# ---------------------------------------------------------------------------
# Baron–Kenny + Sobel (골든 세트에 해당 REGRESSION 명령이 없음 → runner 회귀 요청과 수치 대조)
# ---------------------------------------------------------------------------
BK = {"type": "baron_kenny", "x": "xa", "m": "med", "y": "yv", "cov": ["xb", "xc"]}
BK_STEPS = [
    ("1", {"type": "regression", "dv": "med", "blocks": [["xa", "xb", "xc"]], "collin": False, "durbin": False}),
    ("2", {"type": "regression", "dv": "yv", "blocks": [["xa", "xb", "xc"]], "collin": False, "durbin": False}),
    ("3", {"type": "regression", "dv": "yv", "blocks": [["xa", "med", "xb", "xc"]], "collin": False, "durbin": False}),
]


def _golden(request):
    res = execute(golden_sample("s1"), SCORES["s1"], {"id": "bk", "request": request})
    assert_valid_result(res)
    return _ok(res)


def test_baron_kenny_equals_runner_regressions():
    bk = _golden(BK)
    assert res_tables(bk) == {"coefficients", "model_summary", "judgment", "paths", "sobel"}
    assert set(bk["options"]) == {"baron_kenny", "sobel"}
    for step, req in BK_STEPS:
        reg = _golden(req)
        terms = ["(constant)", *req["blocks"][0]]
        for term in terms:
            for col in ("b", "se", "t", "p") + (("beta",) if term != "(constant)" else ()):
                ours = get_cell(bk, "coefficients", [step, term], col)
                ref = get_cell(reg, "coefficients", ["1", term], col)
                assert ours == pytest.approx(ref, rel=1e-12, abs=1e-15), (step, term, col)
        for col in ("r", "r2", "adj_r2"):
            assert get_cell(bk, "model_summary", [step], col) == pytest.approx(
                get_cell(reg, "model_summary", ["1"], col), rel=1e-12)
        assert get_cell(bk, "model_summary", [step], "f") == pytest.approx(
            get_cell(reg, "anova", ["1", "regression"], "f"), rel=1e-12)
        assert get_cell(bk, "model_summary", [step], "p") == pytest.approx(
            get_cell(reg, "anova", ["1", "regression"], "p"), rel=1e-10)
        assert get_cell(bk, "model_summary", [step], "df1") == get_cell(reg, "anova", ["1", "regression"], "df")
        assert get_cell(bk, "model_summary", [step], "df2") == get_cell(reg, "anova", ["1", "residual"], "df")
    # Sobel: a = 1단계 X 계수, b = 3단계 M 계수 (2차 표준오차)
    a, se_a = (get_cell(bk, "coefficients", ["1", "xa"], c) for c in ("b", "se"))
    b, se_b = (get_cell(bk, "coefficients", ["3", "med"], c) for c in ("b", "se"))
    assert get_cell(bk, "paths", ["a"], "estimate") == pytest.approx(a, rel=1e-12)
    assert get_cell(bk, "paths", ["b"], "estimate") == pytest.approx(b, rel=1e-12)
    se = np.sqrt(a * a * se_b * se_b + b * b * se_a * se_a + se_a * se_a * se_b * se_b)
    assert get_cell(bk, "sobel", ["indirect"], "se") == pytest.approx(se, rel=1e-12)
    assert get_cell(bk, "sobel", ["indirect"], "z") == pytest.approx(a * b / se, rel=1e-12)


def res_tables(res):
    return {t["id"] for t in res["tables"]}


def test_baron_kenny_syntax_is_the_three_regressions():
    from runner_fixtures import aliases
    al = aliases("s1")
    bk_cmds = [normalize(c) for c in analysis_commands(BK, al)]
    reg_cmds = [normalize(analysis_commands(req, al)[0]) for _step, req in BK_STEPS]
    assert bk_cmds == reg_cmds
    assert bk_cmds[0] == normalize("REGRESSION /MISSING LISTWISE /STATISTICS COEFF OUTS R ANOVA CHANGE "
                                   "/DEPENDENT med /METHOD=ENTER xa xb xc.")


def test_baron_kenny_options_reach_engine():
    beta = _golden(BK)
    b_rule = _golden({**BK, "compare": "B", "alpha": 0.01, "sobel_order": 1})
    assert beta["options"]["baron_kenny"]["compare"] == "beta"
    assert b_rule["options"]["baron_kenny"]["compare"] == "B" and b_rule["options"]["baron_kenny"]["alpha"] == 0.01
    assert b_rule["options"]["sobel"]["order"] == 1
    assert get_cell(b_rule, "sobel", ["indirect"], "se") < get_cell(beta, "sobel", ["indirect"], "se")
    with pytest.raises(ReproError):
        normalize_request({**BK, "compare": "x"})
    with pytest.raises(ReproError):
        normalize_request({**BK, "cov": ["xa"]})


def test_baron_kenny_in_repro_package():
    files = build_files(SAMPLE, analyses=[{"id": "bk", "result_hash": "sha256:" + "ab" * 32,
                                           "request": {"type": "baron_kenny", "x": "s1", "m": "x", "y": "s2"}}],
                        scores=SC, engine_version="0.1.0", generated_at="2026-11-29T09:30:00Z")
    sps = files["analysis.sps"].decode("utf-8-sig")
    assert sps.count("REGRESSION /MISSING LISTWISE") == 3
