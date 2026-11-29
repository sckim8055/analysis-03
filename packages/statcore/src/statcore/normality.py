"""탐색(SPSS 22 EXAMINE /PLOT NPPLOT /STATISTICS DESCRIPTIVES) 의 기술통계와 정규성 검정.

- 모든 계산은 float64, 반올림·표시 형식 없음.
- 입력은 변수 하나의 1차원 배열 (집단별 분석은 호출자가 그 집단의 부분 배열과
  ctx 의 inputs.group 을 넘긴다).
- 분산·표준편차는 n−1 로 나눈다. 왜도·첨도와 표준오차는 statcore.descriptives 와 같다.

기술통계 (표 ``descriptives``, 행 ``[name]``)
- 평균, 평균의 표준오차 s/√n, 평균의 95% 신뢰구간 평균 ± t(0.975, n−1)·SE
- 5% 잘린 평균: g = 0.05·n, k1 = floor(g), k2 = n − k1 (1부터 센 정렬 순서),
  ((k1+1−g)·x[k1+1] + Σ_{i=k1+2}^{k2−1} x[i] + (k1+1−g)·x[k2]) / (0.9·n)
- 중앙값·사분위수: SPSS HAVERAGE. t = (n+1)·q, k = floor(t), f = t − k,
  값 = (1−f)·x[k] + f·x[k+1] (1부터 센 정렬 순서, k < 1 이면 x[1], k ≥ n 이면 x[n])
- 사분위수 범위 = Q3 − Q1, 범위 = 최대 − 최소

정규성 검정 (표 ``normality``, 행 ``[name]``)
- Kolmogorov–Smirnov (Lilliefors): 서로 다른 값마다 max(ECDF 오른쪽 − Φ(z), Φ(z) − ECDF 왼쪽)
  의 최댓값. z 는 표본 평균과 표준편차(n−1). df = n.
- Lilliefors 유의확률: 아래 ``lilliefors_p`` 참고 (SPSS 22 출력으로 확인한 규칙).
- Shapiro–Wilk W 와 p: Royston AS R94 (scipy.stats.shapiro). df = n. n < 3 이면 null.
"""

from __future__ import annotations

import itertools
import math

import numpy as np
from scipy import special, stats

from statcore._checks import check_min_cases, check_variables
from statcore.result import ResultBuilder

# 셀 값이 null 일 때의 이유
REASON_SKEW_N = "n < 3 이면 왜도를 계산할 수 없음"
REASON_KURT_N = "n < 4 이면 첨도를 계산할 수 없음"
REASON_ZERO_VARIANCE = "분산이 0 이면 정의되지 않음"
REASON_SW_N = "n < 3 이면 Shapiro-Wilk 검정을 계산할 수 없음"
REASON_LILLIEFORS_N = "n < 4 이면 Lilliefors 유의확률 표가 없음"
REASON_LILLIEFORS_015_020 = "lilliefors_p_between_0.15_and_0.2_unverified"

CONFIDENCE = 0.95

# ---------------------------------------------------------------------------
# Lilliefors 유의확률
# ---------------------------------------------------------------------------

# Dallal–Wilkinson (1986) 근사식 계수.
# exp(A·D²·(n+B) + C·D·√(n+B) + E0 + E1/√n + E2/n)
_DW_A = -7.01256
_DW_B = 2.78019
_DW_C = 2.99587
_DW_E0 = -0.122119
_DW_E1 = 0.974598
_DW_E2 = 1.67997
# SPSS 22 는 n ≤ 100 경로에서 C 를 단정도(float32)로 저장한 값으로 계산한다.
# (S1·S2 의 n ≤ 100 인 p ≤ .1 셀 4개가 이 값으로 상대오차 2e-15 안에서 맞고,
#  배정도 2.99587 로는 상대오차 1.0e-7~1.2e-7 로 어긋난다. n > 100 경로는 배정도 값과 맞는다.)
_DW_C_SMALL_N = float(np.float32(_DW_C))

# Dallal–Wilkinson (1986) 표 1 의 임계값 중 상단 확률 .20, .15 열.
# (n, D_.20, D_.15). 표의 n 사이 값은 1/√n 에 대해 선형 보간한다
# (임계값이 대략 1/√n 에 비례하므로; 표 사이 n 의 보간 방식은 SPSS 출력으로 확인하지 못함).
_LF_TABLE = (
    (4, 0.303, 0.321),
    (5, 0.289, 0.303),
    (6, 0.269, 0.281),
    (7, 0.252, 0.264),
    (8, 0.239, 0.250),
    (9, 0.227, 0.238),
    (10, 0.217, 0.228),
    (11, 0.208, 0.218),
    (12, 0.200, 0.210),
    (13, 0.193, 0.202),
    (14, 0.187, 0.196),
    (15, 0.181, 0.190),
    (16, 0.176, 0.184),
    (17, 0.171, 0.179),
    (18, 0.167, 0.175),
    (19, 0.163, 0.170),
    (20, 0.159, 0.166),
    (25, 0.143, 0.150),
    (30, 0.131, 0.138),
    (40, 0.115, 0.120),
    (100, 0.074, 0.077),
)
LILLIEFORS_MIN_N = _LF_TABLE[0][0]


def _dw_scaled(d: float, n: int) -> tuple[float, int, float]:
    """(D', n', C): n > 100 이면 D' = D·(n/100)^0.49, n' = 100."""
    if n > 100:
        return d * (n / 100.0) ** 0.49, 100, _DW_C
    return d, n, _DW_C_SMALL_N


def _dw_exponent(d: float, n: int, c: float) -> float:
    m = n + _DW_B
    return (
        _DW_A * d * d * m
        + c * d * math.sqrt(m)
        + _DW_E0
        + _DW_E1 / math.sqrt(n)
        + _DW_E2 / n
    )


def _dw_critical(n: int, c: float, p: float) -> float:
    """근사식이 p 가 되는 D (큰 쪽 근). A·D² + B·D + K = ln p 의 해."""
    m = n + _DW_B
    a = _DW_A * m
    b = c * math.sqrt(m)
    k = _DW_E0 + _DW_E1 / math.sqrt(n) + _DW_E2 / n - math.log(p)
    return (-b - math.sqrt(b * b - 4.0 * a * k)) / (2.0 * a)


def _table_critical(n: int) -> tuple[float, float]:
    """(D_.20, D_.15) — 표의 n 이면 그대로, 사이면 1/√n 에 대해 선형 보간."""
    for (n0, a0, b0), (n1, a1, b1) in itertools.pairwise(_LF_TABLE):
        if n0 <= n <= n1:
            if n == n0:
                return a0, b0
            if n == n1:
                return a1, b1
            f = (1.0 / math.sqrt(n) - 1.0 / math.sqrt(n0)) / (
                1.0 / math.sqrt(n1) - 1.0 / math.sqrt(n0)
            )
            return a0 + f * (a1 - a0), b0 + f * (b1 - b0)
    raise ValueError(f"표 밖의 n: {n}")


def lilliefors_p(d: float, n: int) -> tuple[float | None, str]:
    """Lilliefors 유의확률과 그 출처.

    반환: (p, method). method 는
    - ``"dallal_wilkinson"``: 근사식 값이 .1 이하 → 그 값
    - ``"interpolated_0.10_0.15"``: 근사식 값이 .1 보다 크고 D' ≥ D_.15
      → p = .10 + .05·(D_.10 − D')/(D_.10 − D_.15). D_.10 은 근사식이 .1 이 되는 D,
      D_.15 는 Dallal–Wilkinson 표 1 의 값.
    - ``"lower_bound_0.2"``: D' ≤ D_.20 → 0.2 (SPSS 의 '.200*' = 실제 유의확률의 하한)
    - ``"unverified_0.15_0.2"``: D_.20 < D' < D_.15 → None (SPSS 출력으로 확인하지 못한 구간)
    n > 100 이면 D' = D·(n/100)^0.49, n' = 100 으로 바꾼 뒤 같은 규칙을 쓴다.
    n < 4 이면 ValueError.

    S1·S2 골든 KS 유의확률 셀 18개로 확인한 갈래: dallal_wilkinson 7개 (상대오차 ≤ 2e-12),
    lower_bound_0.2 10개 (SPSS 저장값 정확히 0.2), interpolated_0.10_0.15 1개 (S1 region 3,
    n = 20 표 행, 상대오차 2.1e-9). unverified_0.15_0.2 구간과 표 사이 n 의 보간은 확인하지 못했다.
    """
    if n < LILLIEFORS_MIN_N:
        raise ValueError(f"n < {LILLIEFORS_MIN_N}")
    ds, ns, c = _dw_scaled(d, n)
    p = math.exp(_dw_exponent(ds, ns, c))
    if p <= 0.1:
        return p, "dallal_wilkinson"
    d20, d15 = _table_critical(ns)
    d10 = _dw_critical(ns, c, 0.1)
    if ds <= d20:
        return 0.2, "lower_bound_0.2"
    if ds >= d15:
        return 0.10 + 0.05 * (d10 - ds) / (d10 - d15), "interpolated_0.10_0.15"
    return None, "unverified_0.15_0.2"


def ks_lilliefors_statistic(x: np.ndarray) -> float:
    """정렬 여부와 무관. 분산이 0 이 아니어야 한다."""
    xs = np.sort(x)
    n = xs.shape[0]
    mean = xs.sum() / n
    d = xs - mean
    sd = math.sqrt(float(np.dot(d, d)) / (n - 1))
    values, first = np.unique(xs, return_index=True)
    upto = np.append(first[1:], n)  # 각 값 이하 개수
    cdf = special.ndtr((values - mean) / sd)
    right = upto / n - cdf
    left = cdf - first / n
    return float(max(right.max(), left.max()))


# ---------------------------------------------------------------------------
# 분위수·잘린 평균
# ---------------------------------------------------------------------------


def haverage(xs: np.ndarray, q: float) -> float:
    """SPSS HAVERAGE 분위수. xs 는 오름차순 정렬된 배열."""
    n = xs.shape[0]
    t = (n + 1) * q
    k = math.floor(t)
    f = t - k
    if k < 1:
        return float(xs[0])
    if k >= n:
        return float(xs[n - 1])
    return float((1.0 - f) * xs[k - 1] + f * xs[k])


def trimmed_mean_5(xs: np.ndarray) -> float:
    """5% 잘린 평균. xs 는 오름차순 정렬된 배열, n ≥ 2."""
    n = xs.shape[0]
    g = 0.05 * n
    k1 = math.floor(g)
    k2 = n - k1
    w = k1 + 1 - g
    # 1부터 센 x[k1+1] = xs[k1], x[k2] = xs[k2-1], Σ_{i=k1+2}^{k2−1} = xs[k1+1:k2-1]
    total = w * xs[k1] + float(xs[k1 + 1 : k2 - 1].sum()) + w * xs[k2 - 1]
    return float(total / (0.9 * n))


def _skewness_se(n: int) -> float:
    return float(np.sqrt(6.0 * n * (n - 1) / ((n - 2) * (n + 1) * (n + 3))))


def _kurtosis_se(n: int) -> float:
    return float(2.0 * _skewness_se(n) * np.sqrt((n * n - 1.0) / ((n - 3) * (n + 5))))


# ---------------------------------------------------------------------------
# 공개 함수
# ---------------------------------------------------------------------------


def explore(ctx: dict, values, name: str) -> dict:
    """변수 하나의 탐색 기술통계(표 ``descriptives``)와 정규성 검정(표 ``normality``).

    오류 결과 코드: 공통 입력 검사 코드 (``invalid_name``, ``not_1d``, ``n_mismatch``,
    ``missing_values``, ``non_finite``), ``too_few_cases`` (n < 2).
    분산이 0 이면 왜도·첨도·KS·Shapiro–Wilk 값이 null (이유 포함).
    """
    builder = ResultBuilder(
        "explore",
        ctx["engine"],
        ctx["inputs"],
        options={
            "variable": name if isinstance(name, str) else None,
            "variance_denominator": "n-1",
            "confidence": CONFIDENCE,
            "percentile_method": "haverage",
            "trim": 0.05,
            "ks": "lilliefors",
            "shapiro_wilk": "royston_as_r94",
        },
    )
    arrays = check_variables(builder, ctx, {name: values})
    if arrays is None:
        return builder.build()
    x = arrays[name]
    n = int(x.shape[0])
    if not check_min_cases(builder, n, 2):
        return builder.build()

    xs = np.sort(x)
    mean = float(xs.sum() / n)
    constant = bool(np.all(xs == xs[0]))
    if constant:
        m2 = 0.0
        d = np.zeros_like(xs)
    else:
        d = xs - mean
        m2 = float(np.dot(d, d))
    variance = m2 / (n - 1)
    sd = math.sqrt(variance)
    se = sd / math.sqrt(n)
    t_crit = float(stats.t.ppf(0.5 + CONFIDENCE / 2.0, n - 1))
    q1 = haverage(xs, 0.25)
    q3 = haverage(xs, 0.75)

    table = "descriptives"
    builder.set_spss_table(table, "기술통계")
    row = [name]
    builder.add_cell(table, row, "n", n, "n")
    builder.add_cell(table, row, "mean", mean, "estimate")
    builder.add_cell(table, row, "mean_se", se, "se")
    builder.add_cell(table, row, "mean_ci_low", mean - t_crit * se, "ci_low")
    builder.add_cell(table, row, "mean_ci_high", mean + t_crit * se, "ci_high")
    builder.add_cell(table, row, "trimmed_mean_5", trimmed_mean_5(xs), "estimate")
    builder.add_cell(table, row, "median", haverage(xs, 0.5), "estimate")
    builder.add_cell(table, row, "variance", variance, "estimate")
    builder.add_cell(table, row, "sd", sd, "estimate")
    builder.add_cell(table, row, "min", float(xs[0]), "other")
    builder.add_cell(table, row, "max", float(xs[-1]), "other")
    builder.add_cell(table, row, "range", float(xs[-1] - xs[0]), "other")
    builder.add_cell(table, row, "q1", q1, "other")
    builder.add_cell(table, row, "q3", q3, "other")
    builder.add_cell(table, row, "iqr", q3 - q1, "other")

    if n < 3:
        builder.add_cell(table, row, "skewness", None, "estimate", reason=REASON_SKEW_N)
        builder.add_cell(table, row, "skewness_se", None, "se", reason=REASON_SKEW_N)
    else:
        if constant:
            builder.add_cell(
                table, row, "skewness", None, "estimate", reason=REASON_ZERO_VARIANCE
            )
        else:
            g1 = n * float(np.sum(d**3)) / ((n - 1) * (n - 2) * sd**3)
            builder.add_cell(table, row, "skewness", g1, "estimate")
        builder.add_cell(table, row, "skewness_se", _skewness_se(n), "se")
    if n < 4:
        builder.add_cell(table, row, "kurtosis", None, "estimate", reason=REASON_KURT_N)
        builder.add_cell(table, row, "kurtosis_se", None, "se", reason=REASON_KURT_N)
    else:
        if constant:
            builder.add_cell(
                table, row, "kurtosis", None, "estimate", reason=REASON_ZERO_VARIANCE
            )
        else:
            g2 = n * (n + 1) * float(np.sum(d**4)) / (
                (n - 1) * (n - 2) * (n - 3) * sd**4
            ) - 3.0 * (n - 1) ** 2 / ((n - 2) * (n - 3))
            builder.add_cell(table, row, "kurtosis", g2, "estimate")
        builder.add_cell(table, row, "kurtosis_se", _kurtosis_se(n), "se")

    # 정규성 검정
    table = "normality"
    builder.set_spss_table(table, "정규성 검정")
    builder.add_cell(table, row, "ks_df", n, "df")
    builder.add_cell(table, row, "sw_df", n, "df")
    if constant:
        builder.add_cell(
            table, row, "ks_statistic", None, "statistic", reason=REASON_ZERO_VARIANCE
        )
        builder.add_cell(table, row, "ks_p", None, "p", reason=REASON_ZERO_VARIANCE)
        builder.add_cell(
            table, row, "sw_statistic", None, "statistic", reason=REASON_ZERO_VARIANCE
        )
        builder.add_cell(table, row, "sw_p", None, "p", reason=REASON_ZERO_VARIANCE)
        builder.classify({})
        return builder.build()

    ks_d = ks_lilliefors_statistic(xs)
    builder.add_cell(table, row, "ks_statistic", ks_d, "statistic", p_ref="ks_p")
    if n < LILLIEFORS_MIN_N:
        builder.add_cell(table, row, "ks_p", None, "p", reason=REASON_LILLIEFORS_N)
    else:
        p, method = lilliefors_p(ks_d, n)
        if p is None:
            builder.add_cell(table, row, "ks_p", None, "p", reason=REASON_LILLIEFORS_015_020)
            builder.mark_unverified(
                table, row, "ks_p",
                "Lilliefors p 의 .15–.2 구간은 SPSS 22 규칙을 골든으로 확인하지 못함 (null)",
            )
        else:
            builder.add_cell(table, row, "ks_p", p, "p")
        # 1 이면 ks_p 는 실제 유의확률의 하한(.2) 이다 (SPSS 각주 '*').
        builder.add_cell(
            table, row, "ks_p_lower_bound", 1 if method == "lower_bound_0.2" else 0, "other"
        )
        builder.add_message("info", "lilliefors_p_method", {"variable": name, "method": method})

    if n < 3:
        builder.add_cell(table, row, "sw_statistic", None, "statistic", reason=REASON_SW_N)
        builder.add_cell(table, row, "sw_p", None, "p", reason=REASON_SW_N)
    else:
        sw = stats.shapiro(xs)
        builder.add_cell(
            table, row, "sw_statistic", float(sw.statistic), "statistic", p_ref="sw_p"
        )
        builder.add_cell(table, row, "sw_p", min(1.0, float(sw.pvalue)), "p")
    builder.classify({})
    return builder.build()
