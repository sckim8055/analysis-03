"""최소제곱 회귀와 위계적(블록 입력) 다중회귀 (SPSS 22 REGRESSION 재현).

재현 대상 신택스::

    REGRESSION /STATISTICS COEFF OUTS R ANOVA COLLIN TOL CHANGE
      /DEPENDENT y /METHOD=ENTER … /METHOD=ENTER … /RESIDUALS DURBIN.

- 모든 계산은 float64, 반올림·표시 형식 없음. 같은 입력이면 같은 결과.
- 상수항은 항상 포함한다.
- 표준편차는 n−1 로 나눈다. 곱항(상호작용항)도 하나의 변수로 다룬다
  (표준화 계수 beta = B·s_x/s_y 에서 s_x 는 곱항 열 자체의 표준편차).
- 잔차 통계(Residuals Statistics) 표는 계산하지 않는다.

``ols_fit`` 은 결과 형식과 무관한 순수 수치 도우미로, PROCESS 엔진 등에서 다시 쓴다.

오류 코드 (``_checks`` 의 공통 코드 외)
- ``invalid_blocks``: blocks 가 비어 있거나, 목록이 아니거나, 원소가 dict 가 아님
- ``empty_block``: 변수가 없는 블록 (detail 에 블록 번호)
- ``duplicate_name``: 예측변수 이름이 블록 사이에서 겹치거나 종속변수 이름과 같음
- ``invalid_name``: 상수항 행 이름 ``(constant)`` 와 같은 이름
- ``too_few_cases``: n ≤ 최종 모형의 모수 개수 (잔차 자유도가 1 미만)
- ``zero_variance``: 종속변수의 분산이 0
- ``singular_design``: 예측변수가 상수이거나 앞선 예측변수들의 선형결합
  (detail 의 variable 이 첫 문제 예측변수, tolerance 는 순차 공차. 위계적 회귀는 variables·tolerances
  (문제 예측변수 전부)와 spss_behavior 를 더한다: SPSS 22 는 공차 .0001 미만 예측변수를 빼고 계속하지만
  이 엔진은 오류로 멈춘다)

검증 표시 (statcore.verified): 공차가 .0001 미만인 예측변수가 있으면 (SPSS 는 그 변수를 뺌) 결과는
unverified. 공선성 진단의 고유값이 겹친 차원의 분산 비율은 셀 단위 unverified.
- ``perfect_fit``: 잔차제곱합이 0 (t, F 를 정의할 수 없음)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from scipy import linalg, special

from statcore._checks import check_min_cases, check_variables, name_problem
from statcore.result import ResultBuilder
from statcore.validate import nfc

CONSTANT = "(constant)"

# 순차 공차(앞선 예측변수들과 상수로 설명되지 않는 분산 비율)가 이 값보다 작으면
# 설계행렬이 특이(완전 공선)하다고 본다. 수치 계수(rank) 판정용이며 SPSS 의
# 입력 기준 TOLERANCE(.0001) 과는 다르다.
SINGULAR_TOL = 1e-10

# 잔차제곱합 / 총제곱합 이 이 값 이하이면 완전 적합으로 본다.
PERFECT_FIT_TOL = 1e-20

# SPSS 22 REGRESSION 의 입력 기준 /CRITERIA TOLERANCE 기본값. 공차가 이보다 작은 예측변수는
# SPSS 가 모형에서 빼고 '제외된 변수' 표에 둔 채 분석을 계속한다. 이 엔진은 그렇게 하지 않으므로
# (SINGULAR_TOL 미만은 오류, 그 사이는 계산) 공차가 이보다 작으면 결과를 미검증으로 표시한다.
SPSS_TOLERANCE = 1e-4

SPSS_SINGULAR_NOTE = (
    "SPSS 22 REGRESSION 은 공차(TOLERANCE)가 .0001 미만인 예측변수를 모형에서 빼고 "
    "'제외된 변수' 표에 둔 채 분석을 계속한다. 이 엔진은 완전 공선 예측변수를 빼지 않고 "
    "오류로 멈춘다 — 위 변수를 모형에서 빼고 다시 실행하면 SPSS 의 나머지 결과와 대응한다."
)

# 공선성 진단의 두 고유값이 이 상대 차(최대 고유값 대비) 안이면 겹친 것으로 본다.
EIGEN_TIE_REL = 1e-8


# ---------------------------------------------------------------------------
# 분포 꼬리 확률
# ---------------------------------------------------------------------------


def t_two_tailed_p(t: float, df: float) -> float:
    """t(df) 분포 양측 확률 2·P(T > |t|) = I_{df/(df+t²)}(df/2, 1/2)."""
    return float(special.betainc(df / 2.0, 0.5, df / (df + t * t)))


def f_upper_p(f: float, df1: float, df2: float) -> float:
    """F(df1, df2) 분포 위쪽 꼬리 확률 = I_{df2/(df2+df1·F)}(df2/2, df1/2)."""
    return float(special.betainc(df2 / 2.0, df1 / 2.0, df2 / (df2 + df1 * f)))


def normal_two_tailed_p(z: float) -> float:
    """표준정규분포 양측 확률 2·Φ(−|z|)."""
    return float(2.0 * special.ndtr(-abs(z)))


# ---------------------------------------------------------------------------
# 순수 수치 도우미
# ---------------------------------------------------------------------------


class SingularDesignError(ValueError):
    """설계행렬이 특이함. ``variable`` 은 처음 문제가 된 예측변수 이름."""

    def __init__(self, variable: str, tolerance: float) -> None:
        super().__init__(f"특이 설계행렬: {variable!r} (순차 공차 {tolerance!r})")
        self.variable = variable
        self.tolerance = tolerance


@dataclass(frozen=True)
class OlsFit:
    """상수항 포함 최소제곱 적합 결과. 계수 순서는 ``terms`` (상수항이 첫째)."""

    terms: tuple[str, ...]
    coef: np.ndarray
    cov: np.ndarray  # 계수 공분산 행렬 = MSE·(X'X)⁻¹
    se: np.ndarray
    t: np.ndarray
    p: np.ndarray  # 양측
    n: int
    k: int  # 예측변수 개수 (상수항 제외)
    df_resid: int
    sse: float
    ssr: float
    sst: float
    mse: float
    r2: float
    fitted: np.ndarray
    resid: np.ndarray


def collinear_predictor(
    columns: Sequence[np.ndarray], names: Sequence[str]
) -> tuple[str, float] | None:
    """순서대로 보아 처음으로 상수이거나 앞선 열들의 선형결합인 예측변수.

    열을 평균중심화하고 길이 1 로 맞춘 뒤 QR 분해하면 R 의 대각 원소 제곱이
    '앞선 열들과 상수항에 대한 공차' 가 된다. 문제가 없으면 None,
    있으면 (이름, 순차 공차).
    """
    if not columns:
        return None
    for col, name in zip(columns, names):
        if bool(np.all(col == col[0])):
            return name, 0.0
    centered = np.column_stack([c - c.sum() / c.shape[0] for c in columns])
    norms = np.sqrt(np.einsum("ij,ij->j", centered, centered))
    for j, norm in enumerate(norms):
        if norm == 0.0:
            return names[j], 0.0
    z = centered / norms
    r = np.linalg.qr(z, mode="r")
    tol = np.diag(r) ** 2
    for j, value in enumerate(tol):
        if value < SINGULAR_TOL:
            return names[j], float(value)
    return None


def collinear_predictors(
    columns: Sequence[np.ndarray], names: Sequence[str]
) -> list[tuple[str, float]]:
    """입력 순서대로 보아, 상수이거나 앞서 남긴 예측변수들의 선형결합인 예측변수 전부.

    문제 예측변수는 남기지 않고(SPSS 가 빼는 것처럼) 다음 예측변수를 본다. 반환은
    [(이름, 남긴 예측변수와 상수에 대한 공차)]. 첫 원소는 ``collinear_predictor`` 와 같다.
    """
    out: list[tuple[str, float]] = []
    kept: list[np.ndarray] = []
    for col, name in zip(columns, names):
        c = np.asarray(col, dtype=np.float64)
        if bool(np.all(c == c[0])):
            out.append((name, 0.0))
            continue
        d = c - c.sum() / c.shape[0]
        d = d / np.sqrt(float(np.dot(d, d)))
        if kept:
            basis = np.column_stack(kept)
            coef, *_ = np.linalg.lstsq(basis, d, rcond=None)
            r = d - basis @ coef
            tol = float(np.dot(r, r))
        else:
            tol = 1.0
        if tol < SINGULAR_TOL:
            out.append((name, tol))
        else:
            kept.append(d)
    return out


def ols_fit(y, X_columns: Sequence, names: Sequence[str]) -> OlsFit:
    """y 를 상수항 + X_columns 에 최소제곱 회귀한다 (Householder QR).

    - 계수 공분산 = MSE·(R'R)⁻¹, SE = 대각 원소의 제곱근, t = B/SE, p 는 t(n−k−1) 양측.
    - SST = Σ(y−ȳ)², SSR = Σ(ŷ−ȳ)², SSE = Σe², R² = SSR/SST.
    - 설계행렬이 특이하면 SingularDesignError, n ≤ k+1 이면 ValueError.
    입력 검사는 하지 않는다 (엔진 함수가 먼저 검사한다).
    """
    y = np.asarray(y, dtype=np.float64)
    cols = [np.asarray(c, dtype=np.float64) for c in X_columns]
    names = tuple(names)
    if len(cols) != len(names):
        raise ValueError("X_columns 와 names 의 길이가 다름")
    n = y.shape[0]
    k = len(cols)
    df_resid = n - k - 1
    if df_resid < 1:
        raise ValueError(f"잔차 자유도가 1 미만: n={n}, 예측변수 {k}개")
    problem = collinear_predictor(cols, names)
    if problem is not None:
        raise SingularDesignError(*problem)

    design = np.column_stack([np.ones(n)] + cols)
    q, r = np.linalg.qr(design, mode="reduced")
    coef = linalg.solve_triangular(r, q.T @ y)
    r_inv = linalg.solve_triangular(r, np.eye(k + 1))
    fitted = design @ coef
    resid = y - fitted
    sse = float(np.dot(resid, resid))
    y_mean = y.sum() / n
    dy = y - y_mean
    sst = float(np.dot(dy, dy))
    dfit = fitted - y_mean
    ssr = float(np.dot(dfit, dfit))
    mse = sse / df_resid
    cov = mse * (r_inv @ r_inv.T)
    se = np.sqrt(np.diag(cov))
    with np.errstate(divide="ignore", invalid="ignore"):
        t = coef / se
    p = np.array([t_two_tailed_p(float(v), df_resid) for v in t])
    r2 = ssr / sst if sst > 0 else float("nan")
    return OlsFit(
        terms=(CONSTANT,) + names,
        coef=coef,
        cov=cov,
        se=se,
        t=t,
        p=p,
        n=n,
        k=k,
        df_resid=df_resid,
        sse=sse,
        ssr=ssr,
        sst=sst,
        mse=mse,
        r2=r2,
        fitted=fitted,
        resid=resid,
    )


def sample_sd(x: np.ndarray) -> float:
    """표본 표준편차 (n−1)."""
    n = x.shape[0]
    d = x - x.sum() / n
    return float(np.sqrt(np.dot(d, d) / (n - 1)))


def tolerances(columns: Sequence[np.ndarray], names: Sequence[str]) -> list[float]:
    """예측변수마다 공차 = 1 − R²_j (그 변수를 나머지 예측변수 + 상수에 회귀).

    1 − R² 대신 SSE/SST 로 계산한다 (같은 값, 뺄셈 오차 없음). 예측변수가 하나면 1.
    """
    if len(columns) == 1:
        return [1.0]
    out = []
    for j, col in enumerate(columns):
        others = [c for i, c in enumerate(columns) if i != j]
        other_names = [nm for i, nm in enumerate(names) if i != j]
        fit = ols_fit(col, others, other_names)
        out.append(fit.sse / fit.sst)
    return out


def collinearity_diagnostics(columns: Sequence[np.ndarray]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """SPSS 공선성 진단: 상수항을 포함한 설계행렬의 각 열을 길이 1 로 맞춘 뒤
    (중심화하지 않음) 교차곱 행렬 S'S 의 고유값 (큰 순서), 조건 지수 sqrt(λ_max/λ_i),
    분산 비율 (행 = 차원, 열 = 계수; φ_ki = v_ki²/λ_i 를 계수별로 합 1 이 되게 나눔).

    고유값은 S 의 특이값 분해로 구한다 (λ = d²).
    """
    n = columns[0].shape[0]
    design = np.column_stack([np.ones(n)] + list(columns))
    norms = np.sqrt(np.einsum("ij,ij->j", design, design))
    s = design / norms
    _u, d, vt = np.linalg.svd(s, full_matrices=False)  # d 는 내림차순
    eig = d * d
    cond = np.sqrt(eig[0] / eig)
    v = vt.T  # 열 i = 차원 i 의 고유벡터, 행 k = 계수 k
    phi = (v * v) / eig[np.newaxis, :]
    prop = phi / phi.sum(axis=1, keepdims=True)  # 계수 k 별로 합 1
    return eig, cond, prop.T  # prop.T: [차원, 계수]


def durbin_watson(resid: np.ndarray) -> float:
    """Durbin–Watson = Σ(e_t − e_{t−1})² / Σe_t² (자료 순서)."""
    diff = np.diff(resid)
    return float(np.dot(diff, diff) / np.dot(resid, resid))


# ---------------------------------------------------------------------------
# 엔진 함수 공통 입력 검사
# ---------------------------------------------------------------------------


def check_regression_names(
    builder: ResultBuilder, dependent: object, predictors: Sequence[object]
) -> bool:
    """종속변수·예측변수 이름의 겹침과 상수항 이름 충돌을 검사한다. 문제가 있으면 fail."""
    seen: dict[str, str] = {}
    for name in [dependent, *predictors]:
        if name_problem(name) is not None:
            continue  # check_variables 가 invalid_name 으로 보고한다
        if nfc(name) == CONSTANT:
            builder.fail(
                "invalid_name", {"name": name, "problem": f"상수항 행 이름 {CONSTANT!r} 와 같음"}
            )
            return False
        key = nfc(name)
        if key in seen:
            builder.fail("duplicate_name", {"name": name, "other": seen[key]})
            return False
        seen[key] = name
    return True


def check_design(
    builder: ResultBuilder,
    y: np.ndarray,
    y_name: str,
    columns: Sequence[np.ndarray],
    names: Sequence[str],
    *,
    spss_note: bool = False,
) -> bool:
    """사례 수, 종속변수 분산, 설계행렬 특이 여부를 검사한다. 문제가 있으면 fail.

    ``singular_design`` 의 detail: variable (첫 문제 예측변수), tolerance (그 순차 공차).
    spss_note=True (SPSS REGRESSION 재현) 이면 variables·tolerances (문제 예측변수 전부:
    앞의 문제 변수를 뺀 뒤에도 문제인 것까지)와 spss_behavior (SPSS 는 빼고 계속한다는 설명)를 더한다.
    """
    n = y.shape[0]
    if not check_min_cases(builder, n, len(columns) + 2):
        return False
    if bool(np.all(y == y[0])):
        builder.fail("zero_variance", {"variable": y_name})
        return False
    problem = collinear_predictor(columns, names)
    if problem is not None:
        detail: dict = {"variable": problem[0], "tolerance": problem[1]}
        if spss_note:
            found = collinear_predictors(columns, names)
            if not found or found[0][0] != problem[0]:
                found = [problem]  # 수치상 판정이 다르면 첫 변수만 (방어적)
            detail["variables"] = [name for name, _tol in found]
            detail["tolerances"] = [tol for _name, tol in found]
            detail["spss_behavior"] = SPSS_SINGULAR_NOTE
        builder.fail("singular_design", detail)
        return False
    return True


def check_fit(builder: ResultBuilder, fit: OlsFit, y_name: str) -> bool:
    """완전 적합(SSE = 0)이면 fail."""
    if fit.sse <= PERFECT_FIT_TOL * fit.sst:
        builder.fail("perfect_fit", {"dependent": y_name, "predictors": list(fit.terms[1:])})
        return False
    return True


def equation(y_name: str, names: Sequence[str]) -> str:
    return f"{y_name} ~ " + " + ".join(names)


# ---------------------------------------------------------------------------
# 위계적 회귀
# ---------------------------------------------------------------------------


def _block_names(blocks: object) -> list[list[str]]:
    """options 기록용 블록 이름 목록 (잘못된 입력이어도 예외 없이)."""
    if not isinstance(blocks, Sequence) or isinstance(blocks, (str, bytes)):
        return []
    return [[str(k) for k in b] if isinstance(b, Mapping) else [] for b in blocks]


def hierarchical_regression(
    ctx: dict, y, y_name: str, blocks: Sequence[Mapping[str, object]]
) -> dict:
    """블록을 차례로 누적 입력하는 위계적 다중회귀 (블록 하나 = 일반 다중회귀).

    단계 s 의 예측변수 = 1..s 번째 블록의 변수 (입력 순서 유지).

    표 (행의 첫 원소는 단계 번호 "1", "2", …)
    - ``model_summary`` [단계]: r, r2, adj_r2 = 1 − (1−R²)(n−1)/(n−k−1),
      se_estimate = sqrt(MSE), r2_change, f_change = (ΔR²/q)/((1−R²)/(n−k−1)),
      df1 = q, df2 = n−k−1, p_f_change. 마지막 단계에만 durbin_watson.
    - ``anova`` [단계, regression|residual|total]: ss, df, ms(총계 제외), f, p(회귀 행).
    - ``coefficients`` [단계, 항]: b, se, beta(상수항 없음), t, p,
      tolerance = 1 − R²_j, vif = 1/tolerance (상수항 없음).
    - ``excluded_variables`` [단계, 변수] (마지막 단계 제외; 아직 입력되지 않은 뒤 블록의 변수):
      beta_in, t, p, partial_r = t/sqrt(t² + (n−k−2)), tolerance, vif, min_tolerance
      (그 변수를 더한 모형의 예측변수 공차 중 최솟값).
    - ``collinearity_diagnostics`` [단계, 차원]: eigenvalue, condition_index,
      [단계, 차원, 항]: variance_proportion.
    """
    builder = ResultBuilder(
        "regression.hierarchical",
        ctx["engine"],
        ctx["inputs"],
        options={
            "method": "enter",
            "dependent": str(y_name),
            "blocks": _block_names(blocks),
            "variance_denominator": "n-1",
            "p_tails": 2,
            "durbin_watson": "final_step",
            "residuals_statistics": False,
        },
    )

    if (
        not isinstance(blocks, Sequence)
        or isinstance(blocks, (str, bytes))
        or len(blocks) == 0
        or not all(isinstance(b, Mapping) for b in blocks)
    ):
        builder.fail("invalid_blocks", {"problem": "blocks 는 dict 를 원소로 하는 비어 있지 않은 목록이어야 함"})
        return builder.build()
    for i, block in enumerate(blocks, start=1):
        if len(block) == 0:
            builder.fail("empty_block", {"block": i})
            return builder.build()

    ordered = [name for block in blocks for name in block]
    if not check_regression_names(builder, y_name, ordered):
        return builder.build()

    variables: dict[str, object] = {y_name: y}
    for block in blocks:
        variables.update(block)
    arrays = check_variables(builder, ctx, variables)
    if arrays is None:
        return builder.build()
    yv = arrays[y_name]
    n = yv.shape[0]
    columns = [arrays[name] for name in ordered]
    if not check_design(builder, yv, y_name, columns, ordered, spss_note=True):
        return builder.build()

    # 단계별 예측변수 (누적)
    steps: list[list[str]] = []
    acc: list[str] = []
    for block in blocks:
        acc = acc + list(block)
        steps.append(acc)

    fits = [ols_fit(yv, [arrays[nm] for nm in names], names) for names in steps]
    if not check_fit(builder, fits[-1], y_name):
        return builder.build()

    sd = {name: sample_sd(arr) for name, arr in arrays.items()}
    sd_y = sd[y_name]

    ms_t, an_t, co_t, ex_t, cd_t = (
        "model_summary",
        "anova",
        "coefficients",
        "excluded_variables",
        "collinearity_diagnostics",
    )
    builder.set_spss_table(ms_t, "모형 요약")
    builder.set_spss_table(an_t, "분산 분석")
    builder.set_spss_table(co_t, "계수")
    if len(steps) > 1:
        builder.set_spss_table(ex_t, "제외된 변수")
    builder.set_spss_table(cd_t, "공선성 진단")

    prev_r2 = 0.0
    prev_k = 0
    low_tolerance: dict[str, float] = {}  # SPSS 가 뺐을 예측변수 (공차 < .0001)
    for s, (names, fit) in enumerate(zip(steps, fits), start=1):
        step = str(s)
        k = fit.k
        df2 = fit.df_resid
        builder.add_equation(equation(y_name, names))

        # 모형 요약
        r2 = fit.r2
        q = k - prev_k
        r2_change = r2 - prev_r2
        f_change = (r2_change / q) / ((1.0 - r2) / df2)
        row = [step]
        builder.add_cell(ms_t, row, "r", float(np.sqrt(r2)), "estimate")
        builder.add_cell(ms_t, row, "r2", r2, "estimate")
        builder.add_cell(ms_t, row, "adj_r2", 1.0 - (1.0 - r2) * (n - 1) / df2, "estimate")
        builder.add_cell(ms_t, row, "se_estimate", float(np.sqrt(fit.mse)), "estimate")
        builder.add_cell(ms_t, row, "r2_change", r2_change, "estimate")
        builder.add_cell(ms_t, row, "f_change", f_change, "statistic", p_ref="p_f_change")
        builder.add_cell(ms_t, row, "df1", int(q), "df")
        builder.add_cell(ms_t, row, "df2", int(df2), "df")
        builder.add_cell(ms_t, row, "p_f_change", f_upper_p(f_change, q, df2), "p")
        if s == len(steps):
            builder.add_cell(ms_t, row, "durbin_watson", durbin_watson(fit.resid), "statistic")

        # 분산 분석
        ms_reg = fit.ssr / k
        f = ms_reg / fit.mse
        builder.add_cell(an_t, [step, "regression"], "ss", fit.ssr, "estimate")
        builder.add_cell(an_t, [step, "regression"], "df", int(k), "df")
        builder.add_cell(an_t, [step, "regression"], "ms", ms_reg, "estimate")
        builder.add_cell(an_t, [step, "regression"], "f", f, "statistic", p_ref="p")
        builder.add_cell(an_t, [step, "regression"], "p", f_upper_p(f, k, df2), "p")
        builder.add_cell(an_t, [step, "residual"], "ss", fit.sse, "estimate")
        builder.add_cell(an_t, [step, "residual"], "df", int(df2), "df")
        builder.add_cell(an_t, [step, "residual"], "ms", fit.mse, "estimate")
        builder.add_cell(an_t, [step, "total"], "ss", fit.sst, "estimate")
        builder.add_cell(an_t, [step, "total"], "df", int(n - 1), "df")

        # 계수
        cols = [arrays[nm] for nm in names]
        tols = tolerances(cols, names)
        for j, term in enumerate(fit.terms):
            row = [step, term]
            builder.add_cell(co_t, row, "b", fit.coef[j], "estimate")
            builder.add_cell(co_t, row, "se", fit.se[j], "se")
            if j > 0:
                beta = fit.coef[j] * sd[term] / sd_y
                builder.add_cell(co_t, row, "beta", beta, "estimate")
            builder.add_cell(co_t, row, "t", fit.t[j], "statistic", p_ref="p")
            builder.add_cell(co_t, row, "p", fit.p[j], "p")
            if j > 0:
                tol = tols[j - 1]
                builder.add_cell(co_t, row, "tolerance", tol, "other")
                builder.add_cell(co_t, row, "vif", 1.0 / tol, "other")
                if tol < SPSS_TOLERANCE:
                    low_tolerance[term] = min(tol, low_tolerance.get(term, tol))

        # 제외된 변수 (뒤 블록의 변수를 하나씩 더해 본 모형)
        if s < len(steps):
            for cand in ordered[len(names):]:
                aug_names = names + [cand]
                aug_cols = cols + [arrays[cand]]
                aug = ols_fit(yv, aug_cols, aug_names)
                t_c = float(aug.t[-1])
                df_aug = aug.df_resid
                aug_tols = tolerances(aug_cols, aug_names)
                row = [step, cand]
                builder.add_cell(ex_t, row, "beta_in", aug.coef[-1] * sd[cand] / sd_y, "estimate")
                builder.add_cell(ex_t, row, "t", t_c, "statistic", p_ref="p")
                builder.add_cell(ex_t, row, "p", aug.p[-1], "p")
                builder.add_cell(
                    ex_t, row, "partial_r", t_c / float(np.sqrt(t_c * t_c + df_aug)), "estimate"
                )
                builder.add_cell(ex_t, row, "tolerance", aug_tols[-1], "other")
                builder.add_cell(ex_t, row, "vif", 1.0 / aug_tols[-1], "other")
                builder.add_cell(ex_t, row, "min_tolerance", min(aug_tols), "other")

        # 공선성 진단
        eig, cond, prop = collinearity_diagnostics(cols)
        tied = {
            i
            for i in range(eig.shape[0])
            for j in range(eig.shape[0])
            if i != j and abs(eig[i] - eig[j]) <= EIGEN_TIE_REL * eig[0]
        }
        for i in range(eig.shape[0]):
            dim = str(i + 1)
            builder.add_cell(cd_t, [step, dim], "eigenvalue", eig[i], "estimate")
            builder.add_cell(cd_t, [step, dim], "condition_index", cond[i], "statistic")
            for j, term in enumerate(fit.terms):
                builder.add_cell(
                    cd_t, [step, dim, term], "variance_proportion", prop[i, j], "other"
                )
                if i in tied:
                    builder.mark_unverified(
                        cd_t, [step, dim, term], "variance_proportion",
                        "고유값이 겹쳐 고유벡터가 유일하지 않음 — 분산 비율이 반올림 오차로 정해져 "
                        "SPSS 와 대조할 수 없음 (골든 S1 REGRESSION 2 의 제외 셀과 같은 경우)",
                    )

        prev_r2, prev_k = r2, k

    builder.classify({"spss_tolerance_ok": not low_tolerance})
    if low_tolerance:
        builder.set_verification(
            "unverified",
            [],
            reason=(
                "공차 .0001 미만 예측변수가 있음 ("
                + ", ".join(f"{name} {tol:.3g}" for name, tol in low_tolerance.items())
                + "): SPSS 22 는 이 변수를 모형에서 빼므로 결과가 SPSS 와 다름"
            ),
        )
    return builder.build()
