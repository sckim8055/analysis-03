"""회귀 기반 매개 분석: Baron–Kenny 3단계와 Sobel 검정.

- Baron–Kenny 판정은 SPSS 출력이 아니라 이 제품의 규칙(곱 규칙)이다. 기준은 options 에 기록한다.
- Sobel 검정 2차(기본) = PROCESS 4.3.1 의 "Normal theory test for indirect effect(s)".
- 모든 계산은 float64, 반올림·표시 형식 없음. 회귀는 ``statcore.regression.ols_fit``.

오류 코드 (``_checks``, ``regression`` 의 코드 외)
- ``invalid_option``: compare 가 "beta"/"B" 가 아님, alpha 가 (0, 1) 밖, order 가 1/2 가 아님
- ``invalid_names``: names 가 문자열 3개 (x, m, y) 가 아님
- ``invalid_covariates``: covariates 가 dict 가 아님
- ``invalid_input``: Sobel 입력값이 유한한 수가 아니거나 표준오차가 0 이하
- ``zero_standard_error``: Sobel 표준오차가 0 (z 를 정의할 수 없음)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from statcore._checks import check_variables
from statcore.regression import (
    OlsFit,
    check_design,
    check_fit,
    check_regression_names,
    equation,
    f_upper_p,
    normal_two_tailed_p,
    ols_fit,
    sample_sd,
)
from statcore.result import ResultBuilder
from statcore.validate import is_finite_number, is_int

JUDGMENT_RULE = (
    "1단계 X 유의 AND 2단계 X 유의 AND 3단계 M 유의 일 때: "
    "3단계 X 비유의 → 완전매개(2), 3단계 X 유의 이고 |3단계 X 계수| < |2단계 X 계수| → 부분매개(1); "
    "그 밖에는 매개 없음(0). 유의 = p < alpha."
)

SOBEL_SE = {
    1: "sqrt(a²·se_b² + b²·se_a²)",
    2: "sqrt(a²·se_b² + b²·se_a² + se_a²·se_b²)",
}

OUTCOME_CODES = {2: "mediation_full", 1: "mediation_partial", 0: "mediation_none"}
OUTCOME_TEXT = {
    2: "완전매개: 3단계에서 X 의 효과가 유의하지 않음",
    1: "부분매개: 3단계에서 X 의 효과가 유의하지만 2단계보다 작음",
    0: "매개효과 없음: 판정 조건을 충족하지 않음",
}


def _covariate_dict(covariates: object) -> dict | None:
    if covariates is None:
        return {}
    if isinstance(covariates, Mapping):
        return dict(covariates)
    return None


# ---------------------------------------------------------------------------
# Sobel
# ---------------------------------------------------------------------------


def _sobel_values(a: float, se_a: float, b: float, se_b: float, order: int):
    var = a * a * se_b * se_b + b * b * se_a * se_a
    if order == 2:
        var += se_a * se_a * se_b * se_b
    return a * b, float(np.sqrt(var))


def _add_sobel(builder: ResultBuilder, a, se_a, b, se_b, order) -> bool:
    effect, se = _sobel_values(a, se_a, b, se_b, order)
    if se == 0.0:
        builder.fail("zero_standard_error", {"a": a, "b": b, "order": order})
        return False
    z = effect / se
    paths = "paths"
    builder.add_cell(paths, ["a"], "estimate", a, "estimate")
    builder.add_cell(paths, ["a"], "se", se_a, "se")
    builder.add_cell(paths, ["b"], "estimate", b, "estimate")
    builder.add_cell(paths, ["b"], "se", se_b, "se")
    table = "sobel"
    builder.add_cell(table, ["indirect"], "effect", effect, "estimate")
    builder.add_cell(table, ["indirect"], "se", se, "se")
    builder.add_cell(table, ["indirect"], "z", z, "statistic", p_ref="p")
    builder.add_cell(table, ["indirect"], "p", normal_two_tailed_p(z), "p")
    return True


def _valid_order(order: object) -> bool:
    return is_int(order) and int(order) in (1, 2)


def _sobel_options(order: object) -> dict:
    valid = _valid_order(order)
    return {
        "order": int(order) if valid else str(order),
        "se_formula": SOBEL_SE[int(order)] if valid else None,
        "p_tails": 2,
        "distribution": "normal",
    }


def _check_order(builder: ResultBuilder, order: object) -> bool:
    if not _valid_order(order):
        builder.fail("invalid_option", {"option": "order", "value": str(order), "allowed": [1, 2]})
        return False
    return True


def sobel_test(ctx: dict, a, se_a, b, se_b, order: int = 2) -> dict:
    """요약값(a, se_a, b, se_b)으로 하는 Sobel 검정.

    - 간접효과 = a·b, z = a·b / SE, p = 2·Φ(−|z|).
    - order 2 (기본, PROCESS "Normal theory test"): SE = sqrt(a²se_b² + b²se_a² + se_a²se_b²)
    - order 1: SE = sqrt(a²se_b² + b²se_a²)
    표: ``paths`` [a|b]: estimate, se / ``sobel`` [indirect]: effect, se, z, p.
    """
    builder = ResultBuilder(
        "mediation.sobel", ctx["engine"], ctx["inputs"], options=_sobel_options(order)
    )
    if not _check_order(builder, order):
        return builder.build()
    values = {"a": a, "se_a": se_a, "b": b, "se_b": se_b}
    for key, value in values.items():
        if not is_finite_number(value):
            builder.fail("invalid_input", {"argument": key, "problem": "유한한 수가 아님"})
            return builder.build()
    for key in ("se_a", "se_b"):
        if float(values[key]) <= 0.0:
            builder.fail("invalid_input", {"argument": key, "problem": "표준오차는 0 보다 커야 함"})
            return builder.build()
    _add_sobel(builder, float(a), float(se_a), float(b), float(se_b), order)
    builder.classify({"input": "summary", "order": int(order)})
    return builder.build()


def _fit_paths(
    builder: ResultBuilder,
    ctx: dict,
    x,
    m,
    y,
    names: tuple[str, str, str],
    covariates: dict,
) -> tuple[dict[str, np.ndarray], list[str]] | None:
    """공통 입력 검사. 문제가 있으면 fail 후 None, 없으면 (배열, 공변량 이름)."""
    x_name, m_name, y_name = names
    cov_names = list(covariates)
    if not check_regression_names(builder, y_name, [x_name, m_name, *cov_names]):
        return None
    arrays = check_variables(
        builder, ctx, {x_name: x, m_name: m, y_name: y, **covariates}
    )
    if arrays is None:
        return None
    # 3단계 모형(Y ~ X + M + 공변량)이 가장 크다. M 은 1단계의 종속변수이기도 하다.
    if not check_design(
        builder,
        arrays[m_name],
        m_name,
        [arrays[x_name]] + [arrays[c] for c in cov_names],
        [x_name, *cov_names],
    ):
        return None
    if not check_design(
        builder,
        arrays[y_name],
        y_name,
        [arrays[x_name], arrays[m_name]] + [arrays[c] for c in cov_names],
        [x_name, m_name, *cov_names],
    ):
        return None
    return arrays, cov_names


def sobel_from_data(ctx: dict, x, m, y, covariates=None, order: int = 2) -> dict:
    """자료로 a (M ~ X + 공변량 의 X 계수) 와 b (Y ~ X + M + 공변량 의 M 계수) 를
    추정해 Sobel 검정을 한다. 변수 이름은 "x", "m", "y" 와 공변량 dict 의 키.
    """
    builder = ResultBuilder(
        "mediation.sobel", ctx["engine"], ctx["inputs"], options=_sobel_options(order)
    )
    if not _check_order(builder, order):
        return builder.build()
    cov = _covariate_dict(covariates)
    if cov is None:
        builder.fail("invalid_covariates", {"type": type(covariates).__name__})
        return builder.build()
    names = ("x", "m", "y")
    checked = _fit_paths(builder, ctx, x, m, y, names, cov)
    if checked is None:
        return builder.build()
    arrays, cov_names = checked
    covs = [arrays[c] for c in cov_names]
    fit_m = ols_fit(arrays["m"], [arrays["x"], *covs], ["x", *cov_names])
    fit_y = ols_fit(arrays["y"], [arrays["x"], arrays["m"], *covs], ["x", "m", *cov_names])
    if not (check_fit(builder, fit_m, "m") and check_fit(builder, fit_y, "y")):
        return builder.build()
    builder.add_equation(equation("m", ["x", *cov_names]))
    builder.add_equation(equation("y", ["x", "m", *cov_names]))
    _add_sobel(
        builder,
        float(fit_m.coef[1]),
        float(fit_m.se[1]),
        float(fit_y.coef[2]),
        float(fit_y.se[2]),
        order,
    )
    builder.classify({"input": "data", "order": int(order), "covariates": bool(cov_names)})
    return builder.build()


# ---------------------------------------------------------------------------
# Baron–Kenny
# ---------------------------------------------------------------------------


def _add_step(
    builder: ResultBuilder,
    step: str,
    fit: OlsFit,
    sd: dict[str, float],
    sd_dep: float,
) -> None:
    co, ms = "coefficients", "model_summary"
    for j, term in enumerate(fit.terms):
        row = [step, term]
        builder.add_cell(co, row, "b", fit.coef[j], "estimate")
        builder.add_cell(co, row, "se", fit.se[j], "se")
        if j > 0:
            builder.add_cell(co, row, "beta", fit.coef[j] * sd[term] / sd_dep, "estimate")
        builder.add_cell(co, row, "t", fit.t[j], "statistic", p_ref="p")
        builder.add_cell(co, row, "p", fit.p[j], "p")
    n, k, df2 = fit.n, fit.k, fit.df_resid
    f = (fit.ssr / k) / fit.mse
    builder.add_cell(ms, [step], "r", float(np.sqrt(fit.r2)), "estimate")
    builder.add_cell(ms, [step], "r2", fit.r2, "estimate")
    builder.add_cell(ms, [step], "adj_r2", 1.0 - (1.0 - fit.r2) * (n - 1) / df2, "estimate")
    builder.add_cell(ms, [step], "f", f, "statistic", p_ref="p")
    builder.add_cell(ms, [step], "df1", int(k), "df")
    builder.add_cell(ms, [step], "df2", int(df2), "df")
    builder.add_cell(ms, [step], "p", f_upper_p(f, k, df2), "p")


def baron_kenny(
    ctx: dict,
    x,
    m,
    y,
    names: Sequence[str],
    covariates=None,
    compare: str = "beta",
    alpha: float = 0.05,
) -> dict:
    """Baron–Kenny 3단계 매개 회귀와 판정.

    names = (X 이름, M 이름, Y 이름). covariates = {이름: 배열} 또는 None.
    1단계 M ~ X (+공변량), 2단계 Y ~ X (+공변량), 3단계 Y ~ X + M (+공변량).

    표
    - ``coefficients`` [단계, 항]: b, se, beta(상수항 없음), t, p
    - ``model_summary`` [단계]: r, r2, adj_r2, f, df1, df2, p
    - ``judgment`` [judgment]: step1_x_significant, step2_x_significant,
      step3_m_significant, step3_x_significant, coefficient_reduced (1/0),
      outcome (2 완전매개 / 1 부분매개 / 0 없음)
    판정 메시지(info): mediation_full / mediation_partial / mediation_none.
    비교 계수는 compare="beta"(기본, 표준화 계수) 또는 "B"(비표준화 계수).
    """
    cov = _covariate_dict(covariates)
    names_ok = (
        isinstance(names, Sequence)
        and not isinstance(names, (str, bytes))
        and len(names) == 3
        and all(isinstance(nm, str) for nm in names)
    )
    builder = ResultBuilder(
        "mediation.baron_kenny",
        ctx["engine"],
        ctx["inputs"],
        options={
            "x": names[0] if names_ok else None,
            "m": names[1] if names_ok else None,
            "y": names[2] if names_ok else None,
            "covariates": [str(c) for c in cov] if cov is not None else [],
            "compare": str(compare),
            "alpha": alpha if is_finite_number(alpha) else str(alpha),
            "significance": "p < alpha (양측 t 검정)",
            "judgment_rule": JUDGMENT_RULE,
            "judgment_source": "제품 규칙 (SPSS 출력 아님)",
        },
    )
    if not names_ok:
        builder.fail("invalid_names", {"problem": "names 는 (x, m, y) 문자열 3개여야 함"})
        return builder.build()
    if compare not in ("beta", "B"):
        builder.fail("invalid_option", {"option": "compare", "value": str(compare), "allowed": ["beta", "B"]})
        return builder.build()
    if not is_finite_number(alpha) or not (0.0 < float(alpha) < 1.0):
        builder.fail("invalid_option", {"option": "alpha", "value": str(alpha), "allowed": "0 < alpha < 1"})
        return builder.build()
    if cov is None:
        builder.fail("invalid_covariates", {"type": type(covariates).__name__})
        return builder.build()

    x_name, m_name, y_name = names
    checked = _fit_paths(builder, ctx, x, m, y, (x_name, m_name, y_name), cov)
    if checked is None:
        return builder.build()
    arrays, cov_names = checked
    covs = [arrays[c] for c in cov_names]
    xa, ma, ya = arrays[x_name], arrays[m_name], arrays[y_name]

    fit1 = ols_fit(ma, [xa, *covs], [x_name, *cov_names])
    fit2 = ols_fit(ya, [xa, *covs], [x_name, *cov_names])
    fit3 = ols_fit(ya, [xa, ma, *covs], [x_name, m_name, *cov_names])
    for fit, dep in ((fit1, m_name), (fit2, y_name), (fit3, y_name)):
        if not check_fit(builder, fit, dep):
            return builder.build()

    sd = {name: sample_sd(arr) for name, arr in arrays.items()}
    builder.set_spss_table("coefficients", None)
    builder.set_spss_table("model_summary", None)
    for step, fit, dep, preds in (
        ("1", fit1, m_name, [x_name, *cov_names]),
        ("2", fit2, y_name, [x_name, *cov_names]),
        ("3", fit3, y_name, [x_name, m_name, *cov_names]),
    ):
        builder.add_equation(equation(dep, preds))
        _add_step(builder, step, fit, sd, sd[dep])

    alpha = float(alpha)
    s1_x = bool(fit1.p[1] < alpha)
    s2_x = bool(fit2.p[1] < alpha)
    s3_x = bool(fit3.p[1] < alpha)
    s3_m = bool(fit3.p[2] < alpha)
    if compare == "beta":
        c2 = fit2.coef[1] * sd[x_name] / sd[y_name]
        c3 = fit3.coef[1] * sd[x_name] / sd[y_name]
    else:
        c2, c3 = fit2.coef[1], fit3.coef[1]
    reduced = bool(abs(c3) < abs(c2))
    if s1_x and s2_x and s3_m:
        outcome = 2 if not s3_x else (1 if reduced else 0)
    else:
        outcome = 0

    jt, row = "judgment", ["judgment"]
    builder.set_spss_table(jt, None)
    builder.add_cell(jt, row, "step1_x_significant", int(s1_x), "other")
    builder.add_cell(jt, row, "step2_x_significant", int(s2_x), "other")
    builder.add_cell(jt, row, "step3_m_significant", int(s3_m), "other")
    builder.add_cell(jt, row, "step3_x_significant", int(s3_x), "other")
    builder.add_cell(jt, row, "coefficient_reduced", int(reduced), "other")
    builder.add_cell(jt, row, "outcome", outcome, "other")
    builder.add_message(
        "info",
        OUTCOME_CODES[outcome],
        {
            "text": OUTCOME_TEXT[outcome],
            "compare": compare,
            "alpha": alpha,
            "step2_x_coefficient": float(c2),
            "step3_x_coefficient": float(c3),
        },
    )
    builder.classify({"covariates": bool(cov_names)})
    return builder.build()
