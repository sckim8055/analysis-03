"""T-11 Baron–Kenny 3단계 매개 회귀와 Sobel 검정 테스트.

골든: PROCESS 4.3.1 모델 4 출력 (expected_process.json) 과 4자리 표시 토큰으로 대조.
- S1 실행 1 (공변량 xb xc), S1 실행 24 (boot=0), S2 실행 1.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from golden_data import scores
from golden_data_regression import process_block, process_fmt, process_run, process_text
from golden_runner import assert_valid_result
from statcore.context import make_context
from statcore.mediation_regression import baron_kenny, sobel_from_data, sobel_test
from statcore.regression import CONSTANT
from statcore.result import get_cell

# (세트, 실행 번호, X, M, Y, 공변량)
PROCESS_RUNS = {
    "s1_run1": ("s1", 1, "xa", "med", "yv", ("xb", "xc")),
    "s1_run24": ("s1", 24, "xa", "med", "yv", ()),
    "s2_run1": ("s2", 1, "pv", "qv", "ybv", ()),
}

NORMAL_THEORY = ("TOTAL, DIRECT, AND INDIRECT EFFECTS OF X ON Y", "Normal theory test for indirect effect(s):")

# PROCESS 블록 중 계산하지 않는 열과 이유
NOT_COMPUTED = {
    "Model": {
        "LLCI": "계수 신뢰구간은 이 티켓 범위 밖 (Baron–Kenny 출력에 없음)",
        "ULCI": "계수 신뢰구간은 이 티켓 범위 밖 (Baron–Kenny 출력에 없음)",
    },
    "Model Summary": {"MSE": "Baron–Kenny 출력에 MSE 없음 (회귀 엔진의 OlsFit.mse 로는 있음)"},
}


def _inputs(key):
    set_name, index, x, m, y, cov = PROCESS_RUNS[key]
    sc = scores(set_name)
    return sc, process_run(set_name, index), x, m, y, {c: sc[c] for c in cov}


def _compare_tokens(pairs) -> list:
    """[(설명, 우리 값, PROCESS 토큰)] 중 4자리 표시가 다른 것."""
    return [(what, ours, process_fmt(ours), text) for what, ours, text in pairs if process_fmt(ours) != text]


# ---------------------------------------------------------------------------
# 골든: Sobel (Normal theory test)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("key", list(PROCESS_RUNS))
def test_sobel_golden(key):
    sc, run, x, m, y, cov = _inputs(key)
    assert run["info"]["M"] == m and run["info"]["X"] == x and run["info"]["Y"] == y
    assert run["info"].get("Covariates", "") == " ".join(cov)
    n = len(sc[y])
    res = sobel_from_data(make_context(n), sc[x], sc[m], sc[y], covariates=cov)
    assert_valid_result(res)
    assert res["status"] == "ok", res["messages"]
    block = process_block(run, *NORMAL_THEORY)
    assert block["header"] == ["Effect", "se", "Z", "p"]
    pairs = [
        (col, get_cell(res, "sobel", ["indirect"], ours), process_text(block, m, col))
        for ours, col in (("effect", "Effect"), ("se", "se"), ("z", "Z"), ("p", "p"))
    ]
    assert _compare_tokens(pairs) == []
    assert len(block["rows"]) == 1  # 간접효과 하나만 있음: 모든 셀 대조

    # 요약값 입력판도 같은 값
    a = get_cell(res, "paths", ["a"], "estimate")
    se_a = get_cell(res, "paths", ["a"], "se")
    b = get_cell(res, "paths", ["b"], "estimate")
    se_b = get_cell(res, "paths", ["b"], "se")
    res2 = sobel_test(make_context(n), a, se_a, b, se_b)
    assert_valid_result(res2)
    for col in ("effect", "se", "z", "p"):
        assert get_cell(res2, "sobel", ["indirect"], col) == get_cell(res, "sobel", ["indirect"], col)
    # a, b 는 PROCESS 의 M 식 X 계수, Y 식 M 계수
    model_m = process_block(run, f"OUTCOME VARIABLE: {m}", "Model")
    model_y = process_block(run, f"OUTCOME VARIABLE: {y}", "Model")
    assert process_fmt(a) == process_text(model_m, x, "coeff")
    assert process_fmt(se_a) == process_text(model_m, x, "se")
    assert process_fmt(b) == process_text(model_y, m, "coeff")
    assert process_fmt(se_b) == process_text(model_y, m, "se")


def test_sobel_formulas():
    a, se_a, b, se_b = 0.4, 0.05, 0.3, 0.06
    r2 = sobel_test(make_context(100), a, se_a, b, se_b)
    r1 = sobel_test(make_context(100), a, se_a, b, se_b, order=1)
    for r in (r1, r2):
        assert_valid_result(r)
        assert r["analysis"] == "mediation.sobel"
        assert get_cell(r, "sobel", ["indirect"], "effect") == a * b
    se1 = math.sqrt(a * a * se_b * se_b + b * b * se_a * se_a)
    se2 = math.sqrt(a * a * se_b * se_b + b * b * se_a * se_a + se_a * se_a * se_b * se_b)
    assert get_cell(r1, "sobel", ["indirect"], "se") == pytest.approx(se1, rel=1e-15)
    assert get_cell(r2, "sobel", ["indirect"], "se") == pytest.approx(se2, rel=1e-15)
    z2 = a * b / se2
    assert get_cell(r2, "sobel", ["indirect"], "z") == pytest.approx(z2, rel=1e-15)
    p2 = math.erfc(abs(z2) / math.sqrt(2.0))
    assert get_cell(r2, "sobel", ["indirect"], "p") == pytest.approx(p2, rel=1e-12)
    assert r1["options"]["order"] == 1 and r2["options"]["order"] == 2
    # 부호가 음수여도 p 는 양측
    rn = sobel_test(make_context(100), -a, se_a, b, se_b)
    assert get_cell(rn, "sobel", ["indirect"], "z") == pytest.approx(-z2, rel=1e-15)
    assert get_cell(rn, "sobel", ["indirect"], "p") == pytest.approx(p2, rel=1e-12)


# ---------------------------------------------------------------------------
# 골든: Baron–Kenny 단계 계수 = PROCESS 계수 행
# ---------------------------------------------------------------------------

# 단계 → PROCESS 구역 (M 은 실행마다 다름)
def _step_sections(m: str, y: str) -> dict:
    return {"1": f"OUTCOME VARIABLE: {m}", "2": "TOTAL EFFECT MODEL", "3": f"OUTCOME VARIABLE: {y}"}


COEF_COLS = {"coeff": "b", "se": "se", "t": "t", "p": "p"}
SUMMARY_COLS = {"R": "r", "R-sq": "r2", "F": "f", "df1": "df1", "df2": "df2", "p": "p"}

# 비교한 토큰 수 (실행별)
BK_COMPARED = {"s1_run1": 4 * (4 + 4 + 5) + 6 * 3 + 3 + 3 + 4, "s1_run24": 4 * (2 + 2 + 3) + 6 * 3, "s2_run1": 4 * (2 + 2 + 3) + 6 * 3}


@pytest.mark.parametrize("key", list(PROCESS_RUNS))
def test_baron_kenny_golden(key):
    sc, run, x, m, y, cov = _inputs(key)
    n = len(sc[y])
    res = baron_kenny(make_context(n), sc[x], sc[m], sc[y], (x, m, y), covariates=cov)
    assert_valid_result(res)
    assert res["status"] == "ok", res["messages"]
    cov_names = list(cov)
    assert res["equations"] == [
        f"{m} ~ " + " + ".join([x, *cov_names]),
        f"{y} ~ " + " + ".join([x, *cov_names]),
        f"{y} ~ " + " + ".join([x, m, *cov_names]),
    ]

    pairs = []
    for step, section in _step_sections(m, y).items():
        model = process_block(run, section, "Model")
        assert model["header"] == ["coeff", "se", "t", "p", "LLCI", "ULCI"]
        assert set(model["header"]) - set(COEF_COLS) == set(NOT_COMPUTED["Model"])
        for row in model["rows"]:
            term = CONSTANT if row["label"] == "constant" else row["label"]
            for col, ours in COEF_COLS.items():
                value = get_cell(res, "coefficients", [step, term], ours)
                pairs.append((f"{step}/{term}/{col}", value, process_text(model, row["label"], col)))
        summary = process_block(run, section, "Model Summary")
        assert set(summary["header"]) - set(SUMMARY_COLS) == set(NOT_COMPUTED["Model Summary"])
        for col, ours in SUMMARY_COLS.items():
            value = get_cell(res, "model_summary", [step], ours)
            pairs.append((f"{step}/summary/{col}", value, process_text(summary, None, col)))
        # 표준화 계수 (/stand=1 인 실행만 출력됨)
        std = [b for b in run["blocks"] if b["section"] == section and b["heading"] == "Standardized coefficients"]
        for block in std:
            for row in block["rows"]:
                value = get_cell(res, "coefficients", [step, row["label"]], "beta")
                pairs.append((f"{step}/{row['label']}/beta", value, process_text(block, row["label"], "coeff")))
    assert _compare_tokens(pairs) == []
    assert len(pairs) == BK_COMPARED[key]

    # 우리 계수 행 수 = PROCESS 계수 행 수 (빠뜨린 항 없음)
    rows = {tuple(c["row"]) for t in res["tables"] if t["id"] == "coefficients" for c in t["cells"]}
    expected_rows = sum(len(process_block(run, s, "Model")["rows"]) for s in _step_sections(m, y).values())
    assert len(rows) == expected_rows

    # 판정 (보고용으로 결과 고정): 세 실행의 판정과 근거 플래그
    judgment = {c["col"]: c["value"] for t in res["tables"] if t["id"] == "judgment" for c in t["cells"]}
    assert judgment == EXPECTED_JUDGMENT[key]


# PROCESS 출력의 p (4자리) 로 손으로 확인한 판정:
# S1 실행 1·24: 모든 경로 p < .05, 3단계 X 도 유의, |c'| < |c| → 부분매개.
# S2 실행 1: 3단계 M(qv) p = .3354 → 매개 없음.
EXPECTED_JUDGMENT = {
    "s1_run1": {"step1_x_significant": 1, "step2_x_significant": 1, "step3_m_significant": 1,
                "step3_x_significant": 1, "coefficient_reduced": 1, "outcome": 1},
    "s1_run24": {"step1_x_significant": 1, "step2_x_significant": 1, "step3_m_significant": 1,
                 "step3_x_significant": 1, "coefficient_reduced": 1, "outcome": 1},
    "s2_run1": {"step1_x_significant": 1, "step2_x_significant": 1, "step3_m_significant": 0,
                "step3_x_significant": 1, "coefficient_reduced": 1, "outcome": 0},
}


def test_process_fmt():
    assert process_fmt(0.02524) == ".0252"
    assert process_fmt(3.96431) == "3.9643"
    assert process_fmt(-0.00149) == "-.0015"
    assert process_fmt(0.00001) == ".0000"
    assert process_fmt(109.639) == "109.6390"
    assert process_fmt(-1.5) == "-1.5000"
    with pytest.raises(ValueError):
        process_fmt(float("nan"))


# ---------------------------------------------------------------------------
# 판정: 구성한 자료
# ---------------------------------------------------------------------------

SEED = 20261129


def _bk(x, m, y, **kw):
    n = len(x)
    res = baron_kenny(make_context(n), x, m, y, ("x", "m", "y"), **kw)
    assert_valid_result(res)
    assert res["status"] == "ok", res["messages"]
    return res


def _outcome(res):
    codes = [msg["code"] for msg in res["messages"] if msg["level"] == "info"]
    assert len(codes) == 1
    value = get_cell(res, "judgment", ["judgment"], "outcome")
    assert codes[0] == {2: "mediation_full", 1: "mediation_partial", 0: "mediation_none"}[value]
    return value


def _flags(res):
    return {c["col"]: c["value"] for t in res["tables"] if t["id"] == "judgment" for c in t["cells"]}


def _data(seed, direct, a=0.6, b=0.6, n=300):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    m = a * x + rng.normal(size=n)
    y = direct * x + b * m + rng.normal(size=n)
    return x, m, y


def test_judgment_full():
    x, m, y = _data(SEED, direct=0.0)
    res = _bk(x, m, y)
    flags = _flags(res)
    assert flags["step3_x_significant"] == 0
    assert _outcome(res) == 2


def test_judgment_partial():
    x, m, y = _data(SEED, direct=0.5)
    res = _bk(x, m, y)
    flags = _flags(res)
    assert flags["step3_x_significant"] == 1 and flags["coefficient_reduced"] == 1
    assert _outcome(res) == 1


def test_judgment_none_when_step1_fails():
    x, m, y = _data(SEED, direct=0.5, a=0.0)
    res = _bk(x, m, y)
    assert _flags(res)["step1_x_significant"] == 0
    assert _outcome(res) == 0


def test_judgment_none_when_step3_m_fails():
    x, m, y = _data(SEED, direct=0.5, b=0.0)
    res = _bk(x, m, y)
    flags = _flags(res)
    assert flags["step1_x_significant"] == 1 and flags["step2_x_significant"] == 1
    assert flags["step3_m_significant"] == 0
    assert _outcome(res) == 0


def test_judgment_none_when_step2_fails():
    # 비일관 매개: 직접효과와 간접효과가 상쇄되어 총효과가 0 근처
    x, m, y = _data(SEED, direct=-0.36, a=0.6, b=0.6)
    res = _bk(x, m, y)
    flags = _flags(res)
    assert flags["step2_x_significant"] == 0
    assert flags["step1_x_significant"] == 1 and flags["step3_m_significant"] == 1
    assert _outcome(res) == 0


def test_judgment_none_when_not_reduced():
    # 억제: 3단계 X 계수(1.0)가 2단계 총효과(1.0 − 0.8·0.6 ≈ 0.52)보다 큼
    x, m, y = _data(SEED, direct=1.0, a=0.6, b=-0.8)
    res = _bk(x, m, y)
    flags = _flags(res)
    assert flags["step1_x_significant"] == 1 and flags["step2_x_significant"] == 1
    assert flags["step3_m_significant"] == 1 and flags["step3_x_significant"] == 1
    assert flags["coefficient_reduced"] == 0
    assert _outcome(res) == 0


def test_judgment_compare_beta_vs_b():
    x, m, y = _data(SEED, direct=0.5)
    y = 10.0 * y  # 척도를 바꿔 B 와 beta 가 다르게
    rb = _bk(x, m, y, compare="beta")
    rB = _bk(x, m, y, compare="B")
    assert rb["options"]["compare"] == "beta" and rB["options"]["compare"] == "B"
    db = next(msg["detail"] for msg in rb["messages"] if msg["level"] == "info")
    dB = next(msg["detail"] for msg in rB["messages"] if msg["level"] == "info")
    assert db["step2_x_coefficient"] == pytest.approx(
        get_cell(rb, "coefficients", ["2", "x"], "beta"), rel=1e-15
    )
    assert dB["step2_x_coefficient"] == get_cell(rB, "coefficients", ["2", "x"], "b")
    assert dB["step3_x_coefficient"] == get_cell(rB, "coefficients", ["3", "x"], "b")
    assert db["step2_x_coefficient"] != dB["step2_x_coefficient"]
    # 2·3단계의 X, Y 가 같으므로 beta = B·s_x/s_y 의 배율이 같아 판정은 같다 (보고서 참고)
    assert _outcome(rb) == _outcome(rB) == 1


def test_alpha_changes_judgment():
    x, m, y = _data(SEED, direct=0.5)
    res = _bk(x, m, y)
    p3x = get_cell(res, "coefficients", ["3", "x"], "p")
    strict = _bk(x, m, y, alpha=p3x)  # p < alpha 이어야 유의 → 3단계 X 비유의
    assert _flags(strict)["step3_x_significant"] == 0
    assert strict["options"]["alpha"] == p3x


def test_covariates_enter_all_steps():
    rng = np.random.default_rng(SEED + 7)
    n = 200
    c = rng.normal(size=n)
    x = rng.normal(size=n) + 0.5 * c
    m = 0.5 * x + 0.3 * c + rng.normal(size=n)
    y = 0.4 * m + 0.2 * x + 0.3 * c + rng.normal(size=n)
    res = baron_kenny(make_context(n), x, m, y, ("x", "m", "y"), covariates={"c": c})
    assert_valid_result(res)
    for step in ("1", "2", "3"):
        get_cell(res, "coefficients", [step, "c"], "b")
    assert res["options"]["covariates"] == ["c"]


# ---------------------------------------------------------------------------
# 오류
# ---------------------------------------------------------------------------


def _assert_error(result: dict, code: str) -> dict:
    assert_valid_result(result)
    assert result["status"] == "error"
    errors = [msg for msg in result["messages"] if msg["level"] == "error"]
    assert [msg["code"] for msg in errors] == [code]
    return errors[0]["detail"]


X = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
M = [2.0, 1.0, 4.0, 3.0, 6.0, 5.0, 8.0, 9.0]
Y = [1.0, 3.0, 2.0, 5.0, 4.0, 6.0, 8.0, 7.0]


def test_baron_kenny_errors():
    ctx = make_context(8)
    _assert_error(baron_kenny(ctx, X, M, Y, ("x", "m")), "invalid_names")
    _assert_error(baron_kenny(ctx, X, M, Y, "xmy"), "invalid_names")
    _assert_error(baron_kenny(ctx, X, M, Y, ("x", "m", "y"), compare="b"), "invalid_option")
    _assert_error(baron_kenny(ctx, X, M, Y, ("x", "m", "y"), alpha=0.0), "invalid_option")
    _assert_error(baron_kenny(ctx, X, M, Y, ("x", "m", "y"), alpha=1.0), "invalid_option")
    _assert_error(baron_kenny(ctx, X, M, Y, ("x", "m", "y"), alpha=float("nan")), "invalid_option")
    _assert_error(baron_kenny(ctx, X, M, Y, ("x", "m", "y"), covariates=[X]), "invalid_covariates")
    _assert_error(baron_kenny(ctx, X, M, Y, ("x", "x", "y")), "duplicate_name")
    _assert_error(baron_kenny(ctx, X, M, Y, ("x", "m", "y"), covariates={"m": X}), "duplicate_name")
    _assert_error(baron_kenny(ctx, [np.nan] + X[1:], M, Y, ("x", "m", "y")), "missing_values")
    _assert_error(baron_kenny(ctx, X[:-1], M, Y, ("x", "m", "y")), "length_mismatch")
    _assert_error(baron_kenny(make_context(9), X, M, Y, ("x", "m", "y")), "n_mismatch")
    _assert_error(baron_kenny(ctx, X, [3.0] * 8, Y, ("x", "m", "y")), "zero_variance")
    _assert_error(baron_kenny(ctx, X, M, [3.0] * 8, ("x", "m", "y")), "zero_variance")
    detail = _assert_error(
        baron_kenny(ctx, X, [2.0 * v + 1.0 for v in X], Y, ("x", "m", "y")), "singular_design"
    )
    assert detail["variable"] == "m"
    detail = _assert_error(
        baron_kenny(ctx, X, M, Y, ("x", "m", "y"), covariates={"c": [v - 1.0 for v in X]}),
        "singular_design",
    )
    assert detail["variable"] == "c"
    _assert_error(baron_kenny(make_context(3), X[:3], M[:3], Y[:3], ("x", "m", "y")), "too_few_cases")


def test_sobel_errors():
    ctx = make_context(10)
    _assert_error(sobel_test(ctx, 0.4, 0.0, 0.3, 0.1), "invalid_input")
    _assert_error(sobel_test(ctx, 0.4, -0.1, 0.3, 0.1), "invalid_input")
    _assert_error(sobel_test(ctx, float("nan"), 0.1, 0.3, 0.1), "invalid_input")
    _assert_error(sobel_test(ctx, 0.4, 0.1, float("inf"), 0.1), "invalid_input")
    _assert_error(sobel_test(ctx, "0.4", 0.1, 0.3, 0.1), "invalid_input")
    _assert_error(sobel_test(ctx, 0.4, 0.1, 0.3, 0.1, order=3), "invalid_option")
    _assert_error(sobel_test(ctx, 0.4, 0.1, 0.3, 0.1, order=True), "invalid_option")
    _assert_error(sobel_test(ctx, 0.0, 0.1, 0.0, 0.1, order=1), "zero_standard_error")
    # order 2 는 a = b = 0 이어도 SE = se_a·se_b > 0
    ok = sobel_test(ctx, 0.0, 0.1, 0.0, 0.1)
    assert_valid_result(ok)
    assert get_cell(ok, "sobel", ["indirect"], "z") == 0.0
    assert get_cell(ok, "sobel", ["indirect"], "p") == 1.0
    ctx8 = make_context(8)
    _assert_error(sobel_from_data(ctx8, X, M, Y, order=0), "invalid_option")
    _assert_error(sobel_from_data(ctx8, X, M, Y, covariates=[1]), "invalid_covariates")
    _assert_error(sobel_from_data(ctx8, X, M, Y, covariates={"x": M}), "duplicate_name")
    _assert_error(sobel_from_data(ctx8, X, [np.nan] + M[1:], Y), "missing_values")
    _assert_error(sobel_from_data(ctx8, X, X, Y), "singular_design")
