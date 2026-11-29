"""PROCESS 4.3.1 회귀 기반 모형의 결과 형식 v1 엔진.

모형 정의와 점추정의 순수 계산은 ``statcore.process.models`` 에 있다.
여기서는 입력 검사, 식별 OLS(``statcore.regression.ols_fit``), 표준오차가 있는 조건부 효과,
Johnson–Neyman, 총효과 모형, 정규이론 검정, 표준화 계수를 계산해 결과 표를 만든다.

표 id (식 역할 ``<eq>`` = ``m1``, ``m2``, ``y``; 행 이름은 '.' '/' 없음)
- ``eq_<eq>_summary`` [model]: r, r2, mse, f, df1, df2, p
- ``eq_<eq>_coefficients`` [항]: coeff, se, t, p, llci, ulci.
  항 = ``constant``, 변수 이름, 다범주 W 더미 ``W1``…, 곱항 ``Int_1``… (정의는 options.product_terms)
- ``eq_<eq>_interactions`` [PROCESS 라벨 X*W, M*W, M1*W, X*Z, BOTH, X*W*Z]:
  r2_change, f, df1, df2, p (모형 3 은 X*W*Z 만, 모형 2 는 BOTH 포함)
- 조절변수 값 행 조각: 연속형 ``w=-1sd`` ``w=mean`` ``w=+1sd`` (moments=1) 또는
  ``w=p16`` ``w=p50`` ``w=p84``, 이분형 ``w=<원래 코드>``, 다범주 ``g=<코드>``, Z 는 ``z=…``.
  수치 값은 같은 행의 ``w_value`` (``z_value``) 셀 — 중심화된 경우 중심화된 값 (PROCESS 출력과 같음).
- ``conditional_x_on_y`` [w(, z)] (모형 1, 2, 3): w_value(, z_value), effect, se, t, p, llci, ulci
- ``conditional_interaction`` [z] (모형 3): z_value, effect, se, f, df1, df2, p (X*W 의 Z 별 조건부 상호작용)
- ``conditional_direct`` [w] (X→Y 가 조절되는 매개 모형): 위와 같은 열
- ``conditional_x_on_m`` [m1|m2, w]: X→M 이 조절될 때 / ``conditional_m_on_y`` [m1|m2, w]: M→Y /
  ``conditional_m1_on_m2`` [w] (모형 92)
- ``jn_points`` [1, 2]: value, pct_below, pct_above / ``jn_table`` [1 … 22]: w_value, effect, se, t, p, llci, ulci
- ``total_effect_summary``, ``total_effect_coefficients`` (total=1): 식 표와 같은 열
- ``effects`` [total | direct]: effect, se, t, p, llci, ulci (+ stand=1 이면 ps, cs)
- ``indirect`` [경로(, w)]: effect (+ w_value). 경로 키 ``ind1``… (options.indirect_paths), ``total``
- ``index_modmed`` [경로(, g=코드)]: index
- ``contrasts`` [c1 …] (contrast=1): effect (정의는 options.contrasts)
- ``normal_theory`` [경로]: effect, se, z, p (normal=1)
- ``standardized`` [m1|m2|y|total_model, 항]: coeff / [indirect, 경로]: effect (stand=1)
- ``w_coding`` [g=코드] (mcw=1): code, W1, W2, …

부트스트랩 (boot > 0, ``statcore.process.bootstrap``): 점추정 표와 같은 행 키,
열 boot_se (se), boot_llci (ci_low), boot_ulci (ci_high)
- ``indirect_boot`` (← indirect), ``index_modmed_boot`` (← index_modmed),
  ``contrasts_boot`` (← contrasts), ``standardized_boot`` [indirect, 경로(, w)] (← standardized, stand=1:
  재표본마다 그 재표본의 X, Y 표준편차를 쓴다)
- ``bootstrap`` [resamples]: boot, redraws (count) — redraws = 추정할 수 없어 버리고 다시 뽑은 재표본 수
- options: bootstrap=True, boot, seed, redraws, boot_ci="percentile"; inputs.seed = seed

오류 코드 (``_checks`` 의 공통 코드 외)
- ``unsupported_model``: 지원하지 않는 모형 번호
- ``missing_role`` / ``unexpected_role``: 모형에 필요한 역할(y, x, m, w, z) 이 없음 / 모형에 없는 역할
- ``wrong_mediator_count``: 매개변수 개수가 모형과 맞지 않음
- ``duplicate_role``: 한 변수가 두 역할(공변량 포함)에 쓰임
- ``missing_variable``: data 에 없는 변수
- ``invalid_option`` / ``unsupported_option``: 옵션 값이 잘못됨 / 이 모형에서 지원하지 않는 옵션
- ``invalid_name``: 행 이름과 겹치는 이름 (constant, Int_k, mcw 의 Wk)
- ``zero_variance``: 역할 변수가 상수 / ``too_few_cases``: 잔차 자유도 < 1
- ``singular_design`` / ``perfect_fit``: 설계행렬 특이 / 잔차제곱합 0
- ``seed_required``: boot > 0 인데 seed 가 없음 / ``boot_too_small``: 0 < boot < 1000
- ``bootstrap_unstable``: 추정할 수 없는 재표본이 boot 의 10 % 를 넘음
경고 메시지: ``percentile_definition_unverified``, ``jn_not_applicable``, ``contrast_not_applicable``,
``bootstrap_percentile_definition_unverified``, ``boot_below_5000``, ``bootstrap_ci_near_zero`` (효과마다),
``seed_ignored`` (boot = 0 인데 seed 를 줌).
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence

import numpy as np
from scipy import special

from statcore._checks import check_variables
from statcore.process import bootstrap as pb
from statcore.process import models as pm
from statcore.regression import (
    PERFECT_FIT_TOL,
    OlsFit,
    collinear_predictor,
    f_upper_p,
    normal_two_tailed_p,
    ols_fit,
    sample_sd,
    t_two_tailed_p,
)
from statcore.result import ResultBuilder
from statcore.validate import is_bool, is_finite_number, is_int

_COEF_COLS = ("coeff", "se", "t", "p", "llci", "ulci")
_EFFECT_COLS = ("effect", "se", "t", "p", "llci", "ulci")
_RESERVED = re.compile(r"constant|Int_\d+")
_RESERVED_MCW = re.compile(r"W\d+")


class _InputError(Exception):
    def __init__(self, code: str, detail: dict) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


def t_critical(conf: float, df: float) -> float:
    """양측 conf% 신뢰구간의 정확한 t 임계값."""
    return float(special.stdtrit(df, 1.0 - (1.0 - conf / 100.0) / 2.0))


def _names(value: object) -> tuple:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if isinstance(value, Sequence):
        return tuple(value)
    return (value,)


def _jsonable(value: object) -> object:
    """options 기록용: JSON 으로 쓸 수 없는 값은 repr 문자열로."""
    if value is None or isinstance(value, str) or is_bool(value) or is_finite_number(value):
        return value
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return repr(value)


def _flag(name: str, value: object, allowed=(0, 1)) -> None:
    if not is_int(value) or value not in allowed:
        raise _InputError("invalid_option", {"option": name, "value": repr(value), "allowed": list(allowed)})


def _check_args(model, y, x, m, w, z, cov, center, mcw, moments, conf, total, normal, stand, jn, contrast):
    if is_bool(model) or not is_int(model) or model not in pm.SUPPORTED_MODELS:
        raise _InputError("unsupported_model", {"model": repr(model), "supported": list(pm.SUPPORTED_MODELS)})
    for role, val in (("y", y), ("x", x)):
        if val is None or val == "":
            raise _InputError("missing_role", {"role": role, "model": model})
    lo, hi = pm.MEDIATOR_COUNT[model]
    if hi == 0 and m:
        raise _InputError("unexpected_role", {"role": "m", "model": model})
    if hi > 0 and not m:
        raise _InputError("missing_role", {"role": "m", "model": model})
    if not lo <= len(m) <= hi:
        raise _InputError("wrong_mediator_count", {"model": model, "count": len(m), "min": lo, "max": hi})
    if model in pm.W_MODELS and w is None:
        raise _InputError("missing_role", {"role": "w", "model": model})
    if model not in pm.W_MODELS and w is not None:
        raise _InputError("unexpected_role", {"role": "w", "model": model})
    if model in pm.Z_MODELS and z is None:
        raise _InputError("missing_role", {"role": "z", "model": model})
    if model not in pm.Z_MODELS and z is not None:
        raise _InputError("unexpected_role", {"role": "z", "model": model})
    _flag("center", center, (0, 1, 2))
    for name, val in (("mcw", mcw), ("moments", moments), ("total", total), ("normal", normal),
                      ("stand", stand), ("jn", jn), ("contrast", contrast)):
        _flag(name, val)
    if not is_finite_number(conf) or is_bool(conf) or not 0 < float(conf) < 100:
        raise _InputError("invalid_option", {"option": "conf", "value": repr(conf), "allowed": "(0, 100)"})
    if mcw and model == 3:
        raise _InputError("unsupported_option", {"option": "mcw", "model": model})
    for name, val, ok in (("total", total, (4, 6)), ("normal", normal, (4,)), ("stand", stand, (4,)),
                          ("contrast", contrast, (4,)), ("jn", jn, (1,))):
        if val and model not in ok:
            raise _InputError("unsupported_option", {"option": name, "model": model, "models": list(ok)})

    named = [("Y", y), ("X", x)] + [(f"M{i}", v) for i, v in enumerate(m, 1)]
    if w is not None:
        named.append(("W", w))
    if z is not None:
        named.append(("Z", z))
    named += [("cov", c) for c in cov]
    seen: dict[str, str] = {}
    for role, name in named:
        if isinstance(name, str):
            if _RESERVED.fullmatch(name) or (mcw and _RESERVED_MCW.fullmatch(name)):
                raise _InputError("invalid_name", {"name": name, "problem": "결과 행 이름(constant, Int_k, Wk)과 겹침"})
            if name in seen:
                raise _InputError("duplicate_role", {"name": name, "roles": [seen[name], role]})
            seen[name] = role
    return named


BOOT_MIN = 1000
BOOT_RECOMMENDED = 5000
NEAR_ZERO_SE = 0.10  # CI 끝점이 0 에서 이 배수·BootSE 안이면 경고


def _check_boot(model, boot, seed, progress, ctx_seed) -> None:
    if is_bool(boot) or not is_int(boot) or boot < 0:
        raise _InputError("invalid_option", {"option": "boot", "value": repr(boot), "allowed": "0 또는 1000 이상의 정수"})
    if progress is not None and not callable(progress):
        raise _InputError("invalid_option", {"option": "progress", "value": repr(progress), "allowed": "호출 가능한 객체 또는 None"})
    if boot == 0:
        return
    if boot < BOOT_MIN:
        raise _InputError("boot_too_small", {"boot": int(boot), "min": BOOT_MIN})
    if seed is None:
        raise _InputError("seed_required", {"boot": int(boot)})
    if is_bool(seed) or not is_int(seed) or seed < 0:
        raise _InputError("invalid_option", {"option": "seed", "value": repr(seed), "allowed": "0 이상의 정수"})
    if ctx_seed is not None and ctx_seed != seed:
        raise _InputError("invalid_option", {"option": "seed", "value": int(seed), "problem": "ctx.inputs.seed 와 다름",
                                             "ctx_seed": ctx_seed})
    if model not in pm.MEDIATION_MODELS:
        raise _InputError("unsupported_option", {"option": "boot", "model": model,
                                                 "models": sorted(pm.MEDIATION_MODELS)})


def _add_bootstrap(b: ResultBuilder, outcome: pb.BootOutcome, boot: int, conf: float) -> None:
    k_lo, k_hi = pb.percentile_ranks(boot, conf)
    b.add_message("warning", "bootstrap_percentile_definition_unverified",
                  {"definition": "오름차순 s[1..B] 의 s[max(1, ⌊B·α/2⌋)], s[min(B, ⌊B·(1−α/2)⌋+1)]",
                   "k_lo": k_lo, "k_hi": k_hi})
    if boot < BOOT_RECOMMENDED:
        b.add_message("warning", "boot_below_5000", {"boot": boot})
    for j, q in enumerate(outcome.quantities):
        se, lo, hi = pb.summarize(outcome.estimates[:, j], k_lo, k_hi)
        b.add_cell(q.table, list(q.row), "boot_se", se, "se")
        b.add_cell(q.table, list(q.row), "boot_llci", lo, "ci_low")
        b.add_cell(q.table, list(q.row), "boot_ulci", hi, "ci_high")
        if min(abs(lo), abs(hi)) <= NEAR_ZERO_SE * se:
            b.add_message("warning", "bootstrap_ci_near_zero",
                          {"table": q.table, "row": list(q.row), "boot_se": se, "boot_llci": lo, "boot_ulci": hi,
                           "zero_inside": bool(lo <= 0.0 <= hi)})
    b.add_cell("bootstrap", ["resamples"], "boot", boot, "count")
    b.add_cell("bootstrap", ["resamples"], "redraws", outcome.redraws, "count")


def _fit(matrix: np.ndarray, eq: pm.EquationSpec) -> OlsFit:
    n = matrix.shape[0]
    if n < len(eq.cols) + 2:
        raise _InputError("too_few_cases", {"n": int(n), "min_n": len(eq.cols) + 2, "equation": eq.outcome})
    cols = [matrix[:, c] for c in eq.cols]
    problem = collinear_predictor(cols, list(eq.labels))
    if problem is not None:
        raise _InputError("singular_design", {"equation": eq.outcome, "variable": problem[0], "tolerance": problem[1]})
    fit = ols_fit(matrix[:, eq.outcome_col], cols, eq.labels)
    if fit.sse <= PERFECT_FIT_TOL * fit.sst:
        raise _InputError("perfect_fit", {"equation": eq.outcome})
    return fit


def _effect(fit: OlsFit, g: np.ndarray, tc: float) -> dict:
    e = float(g @ fit.coef)
    se = math.sqrt(float(g @ fit.cov @ g))
    t = e / se
    return {"effect": e, "se": se, "t": t, "p": t_two_tailed_p(t, fit.df_resid),
            "llci": e - tc * se, "ulci": e + tc * se}


def _add_effect_row(b: ResultBuilder, table: str, row, vals: dict, extra: dict | None = None) -> None:
    for col, value in (extra or {}).items():
        b.add_cell(table, row, col, value, "other")
    kinds = {"effect": "estimate", "se": "se", "t": "statistic", "p": "p", "llci": "ci_low", "ulci": "ci_high"}
    for col in _EFFECT_COLS:
        b.add_cell(table, row, col, vals[col], kinds[col], p_ref="p" if col == "t" else None)


def _add_equation(b: ResultBuilder, prefix: str, fit: OlsFit, conf: float) -> float:
    tc = t_critical(conf, fit.df_resid)
    k = fit.k
    f = (fit.ssr / k) / fit.mse
    s = f"{prefix}_summary"
    row = ["model"]
    b.add_cell(s, row, "r", math.sqrt(fit.r2), "estimate")
    b.add_cell(s, row, "r2", fit.r2, "estimate")
    b.add_cell(s, row, "mse", fit.mse, "estimate")
    b.add_cell(s, row, "f", f, "statistic", p_ref="p")
    b.add_cell(s, row, "df1", int(k), "df")
    b.add_cell(s, row, "df2", int(fit.df_resid), "df")
    b.add_cell(s, row, "p", f_upper_p(f, k, fit.df_resid), "p")
    c = f"{prefix}_coefficients"
    for j, term in enumerate(fit.terms):
        label = "constant" if j == 0 else term
        vals = {"coeff": fit.coef[j], "se": fit.se[j], "t": fit.t[j], "p": fit.p[j],
                "llci": fit.coef[j] - tc * fit.se[j], "ulci": fit.coef[j] + tc * fit.se[j]}
        kinds = {"coeff": "estimate", "se": "se", "t": "statistic", "p": "p", "llci": "ci_low", "ulci": "ci_high"}
        for col in _COEF_COLS:
            b.add_cell(c, [label], col, vals[col], kinds[col], p_ref="p" if col == "t" else None)
    return tc


def _table_for(spec: pm.Spec, eq: pm.EquationSpec, predictor: str) -> tuple[str, list[str]]:
    """조건부 효과 표 id 와 행 앞부분."""
    if predictor == "X" and eq.outcome == "Y":
        return ("conditional_x_on_y" if spec.model in (1, 2, 3) else "conditional_direct"), []
    if predictor == "X":
        return "conditional_x_on_m", [eq.outcome.lower()]
    if eq.outcome == "Y":
        return "conditional_m_on_y", [predictor.lower()]
    return "conditional_m1_on_m2", []


def _point_extra(pt: pm.Point) -> dict:
    return {f"{role.lower()}_value": val for role, val in pt.values}


def _jn(b: ResultBuilder, spec: pm.Spec, matrix: np.ndarray, fit: OlsFit, tc: float) -> None:
    eq = spec.equation("Y")
    ix = eq.factors.index((("X", 0),)) + 1
    ii = eq.factors.index((("X", 0), ("W", 0))) + 1
    b1, b3 = float(fit.coef[ix]), float(fit.coef[ii])
    v1, v3, c13 = float(fit.cov[ix, ix]), float(fit.cov[ii, ii]), float(fit.cov[ix, ii])
    t2 = tc * tc
    qa = b3 * b3 - t2 * v3
    qb = 2.0 * (b1 * b3 - t2 * c13)
    qc = b1 * b1 - t2 * v1
    wcol = matrix[:, eq.cols[eq.factors.index((("W", 0),))]]
    lo, hi = float(wcol.min()), float(wcol.max())
    roots: list[float] = []
    if qa != 0.0:
        disc = qb * qb - 4.0 * qa * qc
        if disc >= 0.0:
            sq = math.sqrt(disc)
            roots = sorted({(-qb - sq) / (2.0 * qa), (-qb + sq) / (2.0 * qa)})
    elif qb != 0.0:
        roots = [-qc / qb]
    roots = [r for r in roots if lo <= r <= hi]
    n = wcol.shape[0]
    if not roots:
        b.add_message("info", "jn_no_points", {"w_min": lo, "w_max": hi})
    for i, r in enumerate(roots, start=1):
        b.add_cell("jn_points", [str(i)], "value", r, "estimate")
        b.add_cell("jn_points", [str(i)], "pct_below", 100.0 * float(np.sum(wcol < r)) / n, "percent")
        b.add_cell("jn_points", [str(i)], "pct_above", 100.0 * float(np.sum(wcol > r)) / n, "percent")
    grid = sorted(list(np.linspace(lo, hi, 21)) + roots)
    for i, wv in enumerate(grid, start=1):
        g = pm.gradient(eq, "X", {("W", 0): float(wv)})
        _add_effect_row(b, "jn_table", [str(i)], _effect(fit, g, tc), {"w_value": float(wv)})


def process_model(
    ctx: dict,
    data: Mapping[str, object],
    *,
    model,
    y,
    x,
    m=(),
    w=None,
    z=None,
    cov=(),
    center=0,
    mcw=0,
    moments=0,
    conf=95.0,
    total=0,
    normal=0,
    stand=0,
    jn=0,
    contrast=0,
    boot=0,
    seed=None,
    progress=None,
) -> dict:
    """PROCESS 모형 ``model`` 의 회귀식·조건부 효과·간접효과 점추정과 (boot > 0 이면) 부트스트랩.

    boot = 0 이면 부트스트랩 없음 (seed 를 주면 경고 ``seed_ignored``). boot > 0 이면 1000 이상의 정수,
    seed (0 이상의 정수) 가 필요하다. ``progress(done, total)`` 은 진행률 1 % 마다 한 번 (최대 100번) 불린다.
    """
    m = _names(m)
    cov = _names(cov)
    analysis = f"process.model{model}" if is_int(model) and not is_bool(model) and model in pm.SUPPORTED_MODELS else "process.model"
    options = {
        "model": model if is_int(model) and not is_bool(model) else repr(model),
        "y": y, "x": x, "m": list(m), "w": w, "z": z, "cov": list(cov),
        "center": center, "mcw": mcw, "moments": moments, "conf": conf, "total": total,
        "normal": normal, "stand": stand, "jn": jn, "contrast": contrast,
        "bootstrap": False, "variance_denominator": "n-1", "p_tails": 2,
        "ci_critical_value": "exact_t",
    }
    boot_on = is_int(boot) and not is_bool(boot) and boot > 0
    inputs = ctx["inputs"]
    if boot_on:
        options.update({"bootstrap": True, "boot": boot, "seed": seed, "boot_ci": "percentile"})
        if is_int(seed) and not is_bool(seed):
            inputs = {**inputs, "seed": int(seed)}
    elif boot != 0 or is_bool(boot):
        options["boot"] = boot
    options = {k: _jsonable(v) for k, v in options.items()}
    probe = ResultBuilder(analysis, ctx["engine"], inputs, options={**options, "centered": None})
    try:
        named = _check_args(model, y, x, m, w, z, cov, center, mcw, moments, conf, total, normal, stand, jn, contrast)
        _check_boot(model, boot, seed, progress, ctx["inputs"].get("seed"))
        if not isinstance(data, Mapping):
            raise _InputError("missing_variable", {"problem": "data 는 dict 이어야 함"})
        variables = {}
        for _role, name in named:
            if not isinstance(name, str) or name not in data:
                if isinstance(name, str):
                    raise _InputError("missing_variable", {"variable": name})
                variables[name] = None  # check_variables 가 invalid_name 으로 보고
                continue
            variables[name] = data[name]
    except _InputError as err:
        probe.fail(err.code, err.detail)
        return probe.build()
    arrays = check_variables(probe, ctx, variables)
    if arrays is None:
        return probe.build()

    roles = {role: name for role, name in named if role != "cov"}
    conf = float(conf)
    try:
        matrix, spec, centered = pm.prepare(model, roles, arrays, cov, center=center, mcw=mcw,
                                            moments=moments, total=total)
        fits = [_fit(matrix, eq) for eq in spec.equations]
        total_fit = _fit(matrix, spec.total_equation) if spec.total_equation else None
    except (pm.SpecError, _InputError) as err:
        probe.fail(err.code, err.detail)
        return probe.build()

    options["centered"] = centered
    options["product_terms"] = {eq.outcome.lower(): {k: list(v) for k, v in eq.products} for eq in spec.equations}
    options["indirect_paths"] = {p.key: [spec.role_name(r) for r in p.roles] for p in spec.paths}
    options["moderator_values"] = (
        None if spec.w_kind is None else ("groups" if spec.w_kind == "multicategorical" else
                                          "dichotomous" if spec.w_kind == "dichotomous" else
                                          "mean_sd" if moments else "percentiles_16_50_84")
    )
    contrast_pairs = []
    if contrast and len(spec.paths) > 1:
        contrast_pairs = [(a.key, c.key) for i, a in enumerate(spec.paths) for c in spec.paths[i + 1:]]
        options["contrasts"] = {f"c{i}": [a, c] for i, (a, c) in enumerate(contrast_pairs, 1)}
    outcome = None
    if boot_on and model in pm.MEDIATION_MODELS:
        try:
            outcome = pb.run_bootstrap(matrix, spec, boot=int(boot), seed=int(seed), stand=bool(stand),
                                       contrast_pairs=contrast_pairs, progress=progress)
        except pb.BootstrapUnstable as err:
            fail = ResultBuilder(analysis, ctx["engine"], inputs, options=options)
            fail.fail("bootstrap_unstable", err.detail)
            return fail.build()
        options["redraws"] = outcome.redraws
    b = ResultBuilder(analysis, ctx["engine"], inputs, options=options)
    if seed is not None and not boot_on:
        b.add_message("warning", "seed_ignored", {"seed": _jsonable(seed), "boot": 0})
    if moments == 0 and "continuous" in (spec.w_kind, spec.z_kind):
        b.add_message("warning", "percentile_definition_unverified",
                      {"definition": "누적 비율이 p 이상인 가장 작은 관측값", "percentiles": [16, 50, 84]})
    if jn and spec.w_kind != "continuous":
        b.add_message("warning", "jn_not_applicable", {"w_kind": spec.w_kind})
    if contrast and len(spec.paths) < 2:
        b.add_message("warning", "contrast_not_applicable", {"paths": len(spec.paths)})

    def name_of(eq_spec):
        return spec.role_name(eq_spec.outcome)

    # 다범주 W 코딩표
    if spec.w_kind == "multicategorical":
        for pt in spec.w_points:
            b.add_cell("w_coding", list(pt.keys), "code", pt.values[0][1], "other")
            for (f, val) in pt.coords:
                b.add_cell("w_coding", list(pt.keys), f"W{f[1] + 1}", val, "other")

    # 식마다: 요약, 계수, 상호작용 검정, 조건부 효과
    tcs = []
    for eq, fit in zip(spec.equations, fits):
        prefix = f"eq_{eq.outcome.lower()}"
        b.add_equation(f"{name_of(eq)} ~ " + " + ".join(spec.column_names[c] for c in eq.cols))
        tc = _add_equation(b, prefix, fit, conf)
        tcs.append(tc)
        for label, positions in eq.interaction_sets:
            keep = [i for i in range(len(eq.cols)) if i not in positions]
            red = ols_fit(matrix[:, eq.outcome_col], [matrix[:, eq.cols[i]] for i in keep],
                          [eq.labels[i] for i in keep])
            d = (red.sse - fit.sse) / fit.sst
            q = len(positions)
            f = (d / q) / ((1.0 - fit.r2) / fit.df_resid)
            t = f"{prefix}_interactions"
            b.add_cell(t, [label], "r2_change", d, "estimate")
            b.add_cell(t, [label], "f", f, "statistic", p_ref="p")
            b.add_cell(t, [label], "df1", int(q), "df")
            b.add_cell(t, [label], "df2", int(fit.df_resid), "df")
            b.add_cell(t, [label], "p", f_upper_p(f, q, fit.df_resid), "p")
        for pred in ("X", "M1", "M2"):
            if not pm.is_moderated(eq, pred):
                continue
            table, head = _table_for(spec, eq, pred)
            pts = spec.points if any(f[0] == "Z" for fs in eq.factors for f in fs) else spec.w_points
            for pt in pts:
                g = pm.gradient(eq, pred, dict(pt.coords))
                _add_effect_row(b, table, head + list(pt.keys), _effect(fit, g, tc), _point_extra(pt))

    y_eq = spec.equation("Y")
    y_fit = fits[spec.equations.index(y_eq)]
    y_tc = tcs[spec.equations.index(y_eq)]

    # 모형 3: Z 값별 조건부 X*W 상호작용
    if model == 3:
        for pt in spec.z_points:
            zval = dict(pt.coords)[("Z", 0)]
            g = np.zeros(len(y_eq.cols) + 1)
            for i, fs in enumerate(y_eq.factors):
                roles_ = sorted(f[0] for f in fs)
                if roles_ == ["W", "X"]:
                    g[i + 1] = 1.0
                elif roles_ == ["W", "X", "Z"]:
                    g[i + 1] = zval
            e = float(g @ y_fit.coef)
            se = math.sqrt(float(g @ y_fit.cov @ g))
            f = (e / se) ** 2
            row = list(pt.keys)
            b.add_cell("conditional_interaction", row, "z_value", zval, "other")
            b.add_cell("conditional_interaction", row, "effect", e, "estimate")
            b.add_cell("conditional_interaction", row, "se", se, "se")
            b.add_cell("conditional_interaction", row, "f", f, "statistic", p_ref="p")
            b.add_cell("conditional_interaction", row, "df1", 1, "df")
            b.add_cell("conditional_interaction", row, "df2", int(y_fit.df_resid), "df")
            b.add_cell("conditional_interaction", row, "p", f_upper_p(f, 1, y_fit.df_resid), "p")

    if jn and spec.w_kind == "continuous":
        _jn(b, spec, matrix, y_fit, y_tc)

    # 총효과 모형
    if total_fit is not None:
        b.add_equation(f"{spec.role_name('Y')} ~ " + " + ".join(spec.column_names[c] for c in spec.total_equation.cols))
        ttc = _add_equation(b, "total_effect", total_fit, conf)
        g = pm.gradient(spec.total_equation, "X", {})
        _add_effect_row(b, "effects", ["total"], _effect(total_fit, g, ttc))

    # 직접효과 (조절되지 않을 때)
    if model in pm.MEDIATION_MODELS and not pm.is_moderated(y_eq, "X"):
        g = pm.gradient(y_eq, "X", {})
        _add_effect_row(b, "effects", ["direct"], _effect(y_fit, g, y_tc))

    # 간접효과 점추정
    if model in pm.MEDIATION_MODELS:
        est = pm.indirect_effects([f.coef for f in fits], spec)
        w_values = {pt.keys: pt.values for pt in spec.w_points}
        for key, value in est["indirect"].items():
            row = list(key)
            for _role, val in w_values.get(tuple(key[1:]), ()) if len(key) > 1 else ():
                b.add_cell("indirect", row, f"{_role.lower()}_value", val, "other")
            b.add_cell("indirect", row, "effect", value, "estimate")
        for key, value in est["index"].items():
            b.add_cell("index_modmed", list(key), "index", value, "estimate")
        for i, (a, c) in enumerate(contrast_pairs, 1):
            b.add_cell("contrasts", [f"c{i}"], "effect",
                       est["indirect"][(a,)] - est["indirect"][(c,)], "estimate")

        # 정규이론 검정 (모형 4: 2차 표준오차)
        if normal:
            for i, path in enumerate(spec.paths):
                mfit = fits[i]
                a_, sa = float(mfit.coef[1]), float(mfit.se[1])
                j = y_eq.factors.index(((path.roles[1], 0),)) + 1
                b_, sb = float(y_fit.coef[j]), float(y_fit.se[j])
                se = math.sqrt(a_ * a_ * sb * sb + b_ * b_ * sa * sa + sa * sa * sb * sb)
                zz = a_ * b_ / se
                row = [path.key]
                b.add_cell("normal_theory", row, "effect", a_ * b_, "estimate")
                b.add_cell("normal_theory", row, "se", se, "se")
                b.add_cell("normal_theory", row, "z", zz, "statistic", p_ref="p")
                b.add_cell("normal_theory", row, "p", normal_two_tailed_p(zz), "p")

        # 표준화 (모형 4)
        if stand:
            sd = [sample_sd(matrix[:, c]) for c in range(matrix.shape[1])]
            fit_list = list(zip(spec.equations, fits))
            if total_fit is not None:
                fit_list.append((spec.total_equation, total_fit))
            for k, (eq, fit) in enumerate(fit_list):
                tag = "total_model" if k == len(spec.equations) else eq.outcome.lower()
                for j, c in enumerate(eq.cols):
                    b.add_cell("standardized", [tag, eq.labels[j]], "coeff",
                               float(fit.coef[j + 1]) * sd[c] / sd[eq.outcome_col], "estimate")
            sx, sy = sd[y_eq.cols[0]], sd[y_eq.outcome_col]
            for row_key, value in est["indirect"].items():
                b.add_cell("standardized", ["indirect", *row_key], "effect", value * sx / sy, "estimate")
            effs ={"direct": float(pm.gradient(y_eq, "X", {}) @ y_fit.coef)}
            if total_fit is not None:
                effs["total"] = float(pm.gradient(spec.total_equation, "X", {}) @ total_fit.coef)
            for name, value in effs.items():
                b.add_cell("effects", [name], "ps", value / sy, "estimate")
                b.add_cell("effects", [name], "cs", value * sx / sy, "estimate")

    if outcome is not None:
        _add_bootstrap(b, outcome, int(boot), conf)
    b.classify(_verification_features(spec, model, m, cov, center, moments, mcw, conf, total, normal,
                                      stand, jn, contrast))
    return b.build()


def _verification_features(spec, model, m, cov, center, moments, mcw, conf, total, normal, stand, jn,
                           contrast) -> dict:
    """검증 등록부(statcore.verified) 와 대조할 갈래 값.

    효과가 없는 옵션은 None: 조절변수가 없으면 center·moments, 연속형 조절변수가 없으면 moments.
    부트스트랩 여부는 갈래가 아니다 (점추정은 같고, 부트스트랩 표는 등록부가 표 단위로 미검증 표시).
    """
    kinds = (spec.w_kind, spec.z_kind)
    moderated = any(k is not None for k in kinds)
    return {
        "model": int(model),
        "mediators": len(m),
        "w": spec.w_kind,
        "z": spec.z_kind,
        "center": int(center) if moderated else None,
        "moments": int(moments) if "continuous" in kinds else None,
        "mcw": int(mcw),
        "conf": float(conf),
        "total": int(total),
        "normal": int(normal),
        "stand": int(stand),
        "jn": int(jn),
        "contrast": int(contrast),
        "covariates": bool(cov),
    }
