"""T-10 위계적 다중회귀 테스트 (SPSS 22 REGRESSION 골든 대조, 성질, 오류)."""

from __future__ import annotations

import numpy as np
import pytest

from golden_data import scores
from golden_data_regression import s1_moderation_variables
from golden_runner import (
    assert_golden,
    assert_valid_result,
    compare,
    load_expected,
    uncovered_expected,
)
from statcore.context import make_context
from statcore.regression import CONSTANT, hierarchical_regression, ols_fit
from statcore.result import get_cell

# ---------------------------------------------------------------------------
# 골든: SPSS REGRESSION
# ---------------------------------------------------------------------------

MS_COLS = {
    "r": ["R"],
    "r2": ["R 제곱"],
    "adj_r2": ["조정된 R 제곱"],
    "se_estimate": ["표준 추정값 오류"],
    "r2_change": ["통계 변경", "R 제곱 변화량"],
    "f_change": ["통계 변경", "F 변화량"],
    "df1": ["통계 변경", "df1"],
    "df2": ["통계 변경", "df2"],
    "p_f_change": ["통계 변경", "유의수준 F 변화량"],
    "durbin_watson": ["Durbin-Watson"],
}
ANOVA_ROWS = {"regression": "회귀분석", "residual": "잔차", "total": "총계"}
ANOVA_COLS = {"ss": ["제곱합"], "df": ["df"], "ms": ["평균 제곱"], "f": ["F"], "p": ["유의수준"]}
COEF_COLS = {
    "b": ["비표준 계수", "B"],
    "se": ["비표준 계수", "표준 오차"],
    "beta": ["표준 계수", "베타"],
    "t": ["t"],
    "p": ["유의수준"],
    "tolerance": ["공선성 통계", "허용 오차"],
    "vif": ["공선성 통계", "VIF"],
}
EXCL_COLS = {
    "beta_in": ["베타 IN"],
    "t": ["t"],
    "p": ["유의수준"],
    "partial_r": ["편상관"],
    "tolerance": ["공선성 통계", "허용 오차"],
    "vif": ["공선성 통계", "VIF"],
    "min_tolerance": ["공선성 통계", "최소 허용 오차"],
}
# /STATISTICS 에 TOL 이 없으면 SPSS 가 내지 않는 열 (제외된 변수의 허용 오차는 항상 나옴)
TOL_ONLY = {("coefficients", "tolerance"), ("coefficients", "vif"),
            ("excluded_variables", "vif"), ("excluded_variables", "min_tolerance")}


def _term(term: str) -> str:
    return "(상수)" if term == CONSTANT else term


def _reg_mapping(result: dict, prefix: str, *, tol: bool, collin: bool, durbin: bool) -> list:
    """우리 결과의 모든 셀을 기대 주소로 옮긴다. SPSS 가 그 실행에서 내지 않는 셀
    (신택스에 TOL / COLLIN / DURBIN 이 없음) 만 건너뛴다."""
    mapping = []
    for table in result["tables"]:
        tid = table["id"]
        for cell in table["cells"]:
            row, col = cell["row"], cell["col"]
            ours = (tid, row, col)
            if not tol and (tid, col) in TOL_ONLY:
                continue
            if tid == "model_summary":
                if col == "durbin_watson" and not durbin:
                    continue
                theirs = (f"{prefix}/model_summary#1", row, MS_COLS[col])
            elif tid == "anova":
                theirs = (f"{prefix}/anova#1", [row[0], ANOVA_ROWS[row[1]]], ANOVA_COLS[col])
            elif tid == "coefficients":
                theirs = (f"{prefix}/coefficients#1", [row[0], _term(row[1])], COEF_COLS[col])
            elif tid == "excluded_variables":
                theirs = (f"{prefix}/excluded_variables#1", row, EXCL_COLS[col])
            elif tid == "collinearity_diagnostics":
                if not collin:
                    continue
                table_id = f"{prefix}/collinearity_diagnostics#1"
                if col == "eigenvalue":
                    theirs = (table_id, row, ["고유값"])
                elif col == "condition_index":
                    theirs = (table_id, row, ["조건 지수"])
                else:
                    theirs = (table_id, row[:2], ["분산 비율", _term(row[2])])
            else:
                raise AssertionError(f"알 수 없는 표: {tid}")
            mapping.append((ours, theirs))
    return mapping


def _without_excluded(mapping: list, excluded: list) -> list:
    drop = set(excluded)
    return [(o, t) for o, t in mapping if (t[0], tuple(t[1]), tuple(t[2])) not in drop]


# 실행별 설정: (세트, 기대 표 접두사, 종속변수, 블록 이름, TOL, COLLIN, DURBIN)
RUNS = {
    "s1_r1": ("s1", "regression#1", "yv", [["xa", "xb", "xc"], ["med"]], True, True, True),
    "s1_r2": ("s1", "regression#2", "yv", [["cmed"], ["cwv"], ["cmedwv"]], True, True, False),
    "s1_r3": ("s1", "regression#3", "med", [["cxa"], ["gdum"], ["cxag"]], False, False, False),
    "s2_r1": ("s2", "regression#1", "ybv", [["pv"], ["qv"]], True, True, True),
}

# 대조하는 기대 표 (모두 셀 단위로 덮는다)
TARGET_TABLES = {
    "s1_r1": ["model_summary#1", "anova#1", "coefficients#1", "excluded_variables#1",
              "collinearity_diagnostics#1"],
    "s1_r2": ["model_summary#1", "anova#1", "coefficients#1", "excluded_variables#1",
              "collinearity_diagnostics#1"],
    "s1_r3": ["model_summary#1", "anova#1", "coefficients#1", "excluded_variables#1"],
    "s2_r1": ["model_summary#1", "anova#1", "coefficients#1", "excluded_variables#1",
              "collinearity_diagnostics#1"],
}

# 대조하지 않는 기대 표와 이유
NOT_TARGETED = {
    "s1_r1": {
        # 잔차 통계는 이 티켓 범위 밖 (티켓: Residuals Statistics 대상 아님).
        "residuals_statistics#1": "잔차 통계는 대상 아님 (티켓 범위 밖)",
        "variables_entered_removed#1": "수치 셀이 없음 (입력 변수 이름 목록만 있음)",
    },
    "s1_r2": {"variables_entered_removed#1": "수치 셀이 없음 (입력 변수 이름 목록만 있음)"},
    "s1_r3": {"variables_entered_removed#1": "수치 셀이 없음 (입력 변수 이름 목록만 있음)"},
    "s2_r1": {
        "residuals_statistics#1": "잔차 통계는 대상 아님 (티켓 범위 밖)",
        "variables_entered_removed#1": "수치 셀이 없음 (입력 변수 이름 목록만 있음)",
    },
}

# 대조 대상 표 안에서 제외한 셀과 이유
EXCLUDED: dict[str, list] = {key: [] for key in RUNS}
# S1 조절 회귀 1단계 (상수 + 평균중심화한 cmed): 두 열이 (반올림 오차 수준에서만 빼고) 직교라서
# 척도화 교차곱 행렬의 고유값이 둘 다 1 (SPSS 1 ± 1.3e-15, 우리 1, 1) 로 겹친다.
# 고유값이 겹치면 고유벡터가 유일하지 않아 분산 비율이 1e-15 수준 반올림 오차(중심화 평균의
# 마지막 자리)에 따라 0.5/0.5 (SPSS) 와 1/0 (우리) 사이에서 정해진다. 자료로 정해지는 값이
# 아니므로 재현하지 못했고 비교에서 뺀다 (고유값·조건 지수는 비교함). 보고서에 기록.
EXCLUDED["s1_r2"] = [
    ("regression#2/collinearity_diagnostics#1", step_dim, ("분산 비율", term))
    for step_dim in (("1", "1"), ("1", "2"))
    for term in ("(상수)", "cmed")
]

# 비교한 셀 수 (mapping 쌍 수)
COMPARED = {"s1_r1": 162, "s1_r2": 175, "s1_r3": 114, "s2_r1": 98}


def _data(set_name: str) -> dict:
    if set_name == "s1":
        out = dict(scores("s1"))
        out.update(s1_moderation_variables())
        return out
    return scores(set_name)


def _run(key: str) -> dict:
    set_name, _prefix, dep, block_names, *_ = RUNS[key]
    data = _data(set_name)
    blocks = [{nm: data[nm] for nm in names} for names in block_names]
    return hierarchical_regression(make_context(len(data[dep])), data[dep], dep, blocks)


@pytest.mark.parametrize("key", list(RUNS))
def test_regression_golden(key):
    set_name, prefix, dep, block_names, tol, collin, durbin = RUNS[key]
    expected = load_expected(set_name)
    result = _run(key)
    assert_valid_result(result)
    assert result["status"] == "ok", result["messages"]
    mapping = _reg_mapping(result, prefix, tol=tol, collin=collin, durbin=durbin)
    mapping = _without_excluded(mapping, EXCLUDED[key])
    assert_golden(result, mapping, expected)

    # 대상 표는 모두 덮고, 나머지 회귀 표는 이유와 함께 대상 아님으로 명시
    table_ids = [f"{prefix}/{t}" for t in TARGET_TABLES[key]]
    uncovered = uncovered_expected(expected, table_ids, mapping)
    assert [c for c in uncovered if c not in EXCLUDED[key]] == []
    assert sorted(uncovered) == sorted(EXCLUDED[key])
    all_reg = {t["id"] for t in expected["tables"] if t["id"].startswith(prefix + "/")}
    named = set(table_ids) | {f"{prefix}/{t}" for t in NOT_TARGETED[key]}
    assert all_reg == named
    assert len(mapping) == COMPARED[key]

    # 식
    steps, acc = [], []
    for names in block_names:
        acc = acc + names
        steps.append(f"{dep} ~ " + " + ".join(acc))
    assert result["equations"] == steps


def test_regression_golden_max_rel_error():
    """보고용: 실행별 최대 상대오차 (허용 오차 1e-7 보다 훨씬 작아야 함)."""
    from golden_runner import _rel_error, expected_cell

    for key, (set_name, prefix, _dep, _b, tol, collin, durbin) in RUNS.items():
        expected = load_expected(set_name)
        result = _run(key)
        mapping = _reg_mapping(result, prefix, tol=tol, collin=collin, durbin=durbin)
        mapping = _without_excluded(mapping, EXCLUDED[key])
        assert compare(result, mapping, expected) == []
        # |기대값| <= 1e-9 인 셀(예: 1e-29 수준 분산 비율)은 절대 오차로 통과하므로 상대오차에서 뺀다
        worst = max(
            _rel_error(get_cell(result, o[0], o[1], o[2]), e)
            for o, t in mapping
            if abs(e := expected_cell(expected, *t)) > 1e-9
        )
        assert worst < 1e-10, (key, worst)


# ---------------------------------------------------------------------------
# 성질 (무작위 자료, 고정 시드)
# ---------------------------------------------------------------------------

SEED = 20261129


def _random_data(rng, n=120, k=3):
    x = rng.normal(size=(n, k)) @ np.array([[1.0, 0.3, 0.1], [0.0, 1.0, 0.4], [0.0, 0.0, 1.0]])[:k, :k]
    y = x @ np.array([0.5, -0.3, 0.2])[:k] + rng.normal(size=n)
    return x, y


def _cell(result, table, row, col):
    return get_cell(result, table, row, col)


def test_r2_invariant_to_rescaling():
    rng = np.random.default_rng(SEED)
    x, y = _random_data(rng)
    n = len(y)
    base = hierarchical_regression(
        make_context(n), y, "y", [{"a": x[:, 0], "b": x[:, 1]}, {"c": x[:, 2]}]
    )
    scaled = hierarchical_regression(
        make_context(n),
        y,
        "y",
        [{"a": 10.0 * x[:, 0] + 3.0, "b": -0.01 * x[:, 1] - 7.0}, {"c": 1e3 * x[:, 2]}],
    )
    for res in (base, scaled):
        assert_valid_result(res)
    for step in ("1", "2"):
        for col in ("r2", "adj_r2", "f_change", "r2_change"):
            a = _cell(base, "model_summary", [step], col)
            b = _cell(scaled, "model_summary", [step], col)
            assert abs(a - b) <= 1e-12 * max(1.0, abs(a))
        for name in ("a", "b"):
            for col in ("beta", "t", "tolerance"):
                a = _cell(base, "coefficients", [step, name], col)
                b = _cell(scaled, "coefficients", [step, name], col)
                assert abs(abs(a) - abs(b)) <= 1e-10 * max(1.0, abs(a))


def test_beta_equals_b_when_z_scored():
    rng = np.random.default_rng(SEED + 1)
    x, y = _random_data(rng)
    n = len(y)

    def z(v):
        d = v - v.mean()
        return d / np.sqrt(np.dot(d, d) / (n - 1))

    res = hierarchical_regression(
        make_context(n), z(y), "y", [{"a": z(x[:, 0]), "b": z(x[:, 1]), "c": z(x[:, 2])}]
    )
    assert_valid_result(res)
    for name in ("a", "b", "c"):
        b = _cell(res, "coefficients", ["1", name], "b")
        beta = _cell(res, "coefficients", ["1", name], "beta")
        assert abs(b - beta) <= 1e-12
    assert abs(_cell(res, "coefficients", ["1", CONSTANT], "b")) <= 1e-12


def test_f_change_equals_t_squared_for_single_added_predictor():
    rng = np.random.default_rng(SEED + 2)
    x, y = _random_data(rng)
    n = len(y)
    res = hierarchical_regression(
        make_context(n), y, "y", [{"a": x[:, 0], "b": x[:, 1]}, {"c": x[:, 2]}]
    )
    f = _cell(res, "model_summary", ["2"], "f_change")
    t = _cell(res, "coefficients", ["2", "c"], "t")
    assert abs(f - t * t) <= 1e-10 * f
    p_f = _cell(res, "model_summary", ["2"], "p_f_change")
    p_t = _cell(res, "coefficients", ["2", "c"], "p")
    assert abs(p_f - p_t) <= 1e-10 * p_t
    # 제외된 변수의 t 는 다음 단계 계수의 t 와 같다
    assert abs(_cell(res, "excluded_variables", ["1", "c"], "t") - t) <= 1e-10 * abs(t)


def test_tolerance_times_vif_is_one():
    rng = np.random.default_rng(SEED + 3)
    x, y = _random_data(rng)
    n = len(y)
    res = hierarchical_regression(
        make_context(n), y, "y", [{"a": x[:, 0]}, {"b": x[:, 1], "c": x[:, 2]}]
    )
    assert_valid_result(res)
    checked = 0
    for table in ("coefficients", "excluded_variables"):
        for t in res["tables"]:
            if t["id"] != table:
                continue
            for cell in t["cells"]:
                if cell["col"] == "tolerance":
                    vif = _cell(res, table, cell["row"], "vif")
                    assert abs(cell["value"] * vif - 1.0) <= 1e-14
                    assert 0.0 < cell["value"] <= 1.0
                    checked += 1
    assert checked == 1 + 3 + 2  # 1단계 a / 2단계 a b c / 제외 b c


def test_ols_fit_matches_lstsq():
    rng = np.random.default_rng(SEED + 4)
    x, y = _random_data(rng)
    fit = ols_fit(y, [x[:, 0], x[:, 1], x[:, 2]], ["a", "b", "c"])
    design = np.column_stack([np.ones(len(y)), x])
    coef, *_ = np.linalg.lstsq(design, y, rcond=None)
    assert np.allclose(fit.coef, coef, rtol=1e-12, atol=1e-13)
    assert fit.terms == (CONSTANT, "a", "b", "c")
    assert fit.df_resid == len(y) - 4
    assert abs(fit.sse + fit.ssr - fit.sst) <= 1e-10 * fit.sst
    cov = fit.mse * np.linalg.inv(design.T @ design)
    assert np.allclose(fit.cov, cov, rtol=1e-10)
    assert np.allclose(fit.se, np.sqrt(np.diag(cov)), rtol=1e-10)


def test_vif_reflects_collinearity_and_dw_bounds():
    rng = np.random.default_rng(SEED + 5)
    n = 200
    a = rng.normal(size=n)
    b = a + 0.1 * rng.normal(size=n)
    y = a + rng.normal(size=n)
    res = hierarchical_regression(make_context(n), y, "y", [{"a": a, "b": b}])
    assert _cell(res, "coefficients", ["1", "a"], "vif") > 50
    dw = _cell(res, "model_summary", ["1"], "durbin_watson")
    assert 0.0 < dw < 4.0
    # 조건 지수 1 번째 차원 = 1, 분산 비율은 계수별 합 1
    assert _cell(res, "collinearity_diagnostics", ["1", "1"], "condition_index") == 1.0
    for term in (CONSTANT, "a", "b"):
        total = sum(
            _cell(res, "collinearity_diagnostics", ["1", str(d), term], "variance_proportion")
            for d in (1, 2, 3)
        )
        assert abs(total - 1.0) <= 1e-12


def test_deterministic_bytes():
    from statcore.serialize import to_bytes

    assert to_bytes(_run("s1_r1")) == to_bytes(_run("s1_r1"))


# ---------------------------------------------------------------------------
# 오류
# ---------------------------------------------------------------------------


def _assert_error(result: dict, code: str) -> dict:
    assert_valid_result(result)
    assert result["status"] == "error"
    errors = [m for m in result["messages"] if m["level"] == "error"]
    assert [m["code"] for m in errors] == [code]
    return errors[0]["detail"]


N = 8
Y = [1.0, 3.0, 2.0, 5.0, 4.0, 6.0, 8.0, 7.0]
A = [2.0, 1.0, 4.0, 3.0, 6.0, 5.0, 8.0, 9.0]
B = [1.0, 1.0, 2.0, 2.0, 1.0, 3.0, 2.0, 4.0]


def _hr(y=Y, blocks=None, n=N, y_name="y"):
    if blocks is None:
        blocks = [{"a": A}, {"b": B}]
    return hierarchical_regression(make_context(n), y, y_name, blocks)


def test_ok_small():
    res = _hr()
    assert_valid_result(res)
    assert res["status"] == "ok"
    assert res["equations"] == ["y ~ a", "y ~ a + b"]


def test_error_missing_and_non_finite():
    _assert_error(_hr(y=[np.nan] + Y[1:]), "missing_values")
    _assert_error(_hr(blocks=[{"a": A}, {"b": [np.nan] + B[1:]}]), "missing_values")
    _assert_error(_hr(blocks=[{"a": [np.inf] + A[1:]}]), "non_finite")


def test_error_length_and_n_mismatch():
    _assert_error(_hr(blocks=[{"a": A[:-1]}]), "length_mismatch")
    _assert_error(_hr(n=N + 1), "n_mismatch")


def test_error_too_few_cases():
    # 모수 3개 (상수, a, b): n = 3 이면 잔차 자유도 0
    detail = _assert_error(_hr(y=Y[:3], blocks=[{"a": A[:3]}, {"b": B[:3]}], n=3), "too_few_cases")
    assert detail == {"n": 3, "min_n": 4}
    assert _hr(y=Y[:4], blocks=[{"a": A[:4]}, {"b": B[:4]}], n=4)["status"] == "ok"


def test_error_singular_design_names_predictor():
    c = [2.0 * a - b for a, b in zip(A, B)]
    detail = _assert_error(_hr(blocks=[{"a": A, "b": B}, {"c": c}]), "singular_design")
    assert detail["variable"] == "c"
    detail = _assert_error(_hr(blocks=[{"a": A, "dup": list(A)}]), "singular_design")
    assert detail["variable"] == "dup"
    detail = _assert_error(_hr(blocks=[{"a": A}, {"k": [5.0] * N}]), "singular_design")
    assert detail["variable"] == "k"


def test_error_zero_variance_y():
    detail = _assert_error(_hr(y=[3.0] * N), "zero_variance")
    assert detail == {"variable": "y"}


def test_error_perfect_fit():
    y = [1.0 + 2.0 * a for a in A]
    _assert_error(_hr(y=y, blocks=[{"a": A}]), "perfect_fit")


def test_error_duplicate_names():
    detail = _assert_error(_hr(blocks=[{"a": A}, {"a": B}]), "duplicate_name")
    assert detail["name"] == "a"
    _assert_error(_hr(blocks=[{"y": A}]), "duplicate_name")
    # NFC 정규화 후 같은 이름
    _assert_error(_hr(blocks=[{"é": A}, {"é": B}]), "duplicate_name")


def test_error_invalid_names_and_blocks():
    _assert_error(_hr(blocks=[{"a.b": A}]), "invalid_name")
    _assert_error(_hr(blocks=[{CONSTANT: A}]), "invalid_name")
    _assert_error(_hr(y_name="y/1"), "invalid_name")
    _assert_error(_hr(blocks=[]), "invalid_blocks")
    _assert_error(_hr(blocks=[["a"]]), "invalid_blocks")
    _assert_error(_hr(blocks={"a": A}), "invalid_blocks")
    assert _assert_error(_hr(blocks=[{"a": A}, {}]), "empty_block") == {"block": 2}
    _assert_error(_hr(blocks=[{"a": [A]}]), "not_1d")
