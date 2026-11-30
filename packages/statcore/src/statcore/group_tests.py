"""집단 차이 검정 (SPSS 22 T-TEST GROUPS, T-TEST PAIRS, ONEWAY 재현).

- 모든 계산은 float64, 반올림·표시 형식 없음.
- 입력은 1차원 배열. 길이가 같고 결측(NaN)이 없어야 한다.
  문제가 있으면 status 가 error 인 결과를 반환한다 (0 을 돌려주거나 조용히 건너뛰지 않음).
- 분산·표준편차는 n−1 로 나눈다.
- Levene 검정은 SPSS 22 와 같이 각 집단 '평균' 으로부터의 절대 편차에 대한
  일원분산분석 F 다 (중앙값 기준이 아님).

오류 코드 (공통 검사 _checks.py 의 코드 외)
- ``non_integer_group``: 집단 코드가 정수가 아님 (행 이름을 정수 문자열로 만든다)
- ``unknown_group_code``: 요청한 집단 코드가 자료에 없거나, 자료에 요청하지 않은 코드가 있음
  (독립표본 t: 두 코드 이외의 사례를 조용히 버리지 않는다)
- ``same_group_code``: 독립표본 t 의 두 집단 코드가 같음
- ``too_few_groups``: 집단이 2개 미만
- ``group_too_small``: n < 2 인 집단이 있음 (집단 표준편차를 정의할 수 없음)
- ``too_few_cases``: 대응표본 n < 2
- ``zero_variance``: 합동(집단 내) 분산이 0, 또는 대응 차이의 분산이 0
"""

from __future__ import annotations

import numpy as np
from scipy import stats

from statcore import limits
from statcore._checks import check_min_cases, check_variables
from statcore.descriptives import _pearson_p
from statcore.result import ResultBuilder

ALPHA = 0.05
CONFIDENCE = 0.95

REASON_LEVENE_ZERO = "절대 편차의 집단 내 제곱합이 0 이면 Levene 검정을 정의할 수 없음"
REASON_CHOICE_LEVENE = "Levene 검정 p 가 없으면 선택 규칙을 적용할 수 없음"
REASON_WELCH_ZERO = "분산이 0 인 집단이 있으면 Welch 검정을 정의할 수 없음"
REASON_GH_ZERO = "두 집단의 분산이 모두 0 이면 Games-Howell 검정을 정의할 수 없음"
REASON_CORR_ZERO = "분산이 0 인 변수가 있으면 상관을 정의할 수 없음"
REASON_CORR_N = "n < 3 이면 상관의 유의확률을 계산할 수 없음"


# ---------------------------------------------------------------------------
# 도우미
# ---------------------------------------------------------------------------


def _is_constant(x: np.ndarray) -> bool:
    """모든 값이 정확히 같으면 True (부동소수 오차에 기대지 않는 분산 0 판정)."""
    return bool(np.all(x == x[0]))


def _mean(x: np.ndarray) -> float:
    return float(x.sum() / x.shape[0])


def _ss(x: np.ndarray, mean: float) -> float:
    """편차 제곱합. 값이 모두 같으면 정확히 0."""
    if _is_constant(x):
        return 0.0
    d = x - mean
    return float(np.dot(d, d))


def _t_two_tailed(t: float, df: float) -> float:
    return float(2.0 * stats.t.sf(abs(t), df))


def _t_crit(df: float) -> float:
    return float(stats.t.ppf(1.0 - (1.0 - CONFIDENCE) / 2.0, df))


def _group_codes(builder: ResultBuilder, groups: np.ndarray) -> list[int] | None:
    """집단 코드(오름차순 정수 목록). 정수가 아니면 non_integer_group 으로 실패.

    서로 다른 코드가 ``limits.MAX_GROUP_CATEGORIES`` 를 넘으면 목록을 만들기 전에 too_many_groups (T-43).
    """
    distinct = np.unique(groups)
    if not bool(np.all(distinct == np.floor(distinct))):
        bad = [float(v) for v in distinct[distinct != np.floor(distinct)][:10]]
        builder.fail("non_integer_group", {"values": bad})
        return None
    if distinct.shape[0] > limits.MAX_GROUP_CATEGORIES:
        builder.fail(limits.TOO_MANY_GROUPS, limits.categories_detail(
            "groups", int(distinct.shape[0]), limits.MAX_GROUP_CATEGORIES, "집단 비교"))
        return None
    return [int(v) for v in distinct]


def _check_group_sizes(
    builder: ResultBuilder, sizes: dict[int, int]
) -> bool:
    small = {str(code): n for code, n in sizes.items() if n < 2}
    if small:
        builder.fail("group_too_small", {"groups": small, "min_n": 2})
        return False
    return True


def _levene(
    parts: list[np.ndarray], means: list[float]
) -> tuple[float | None, int, int, float | None]:
    """평균 기준 Levene 검정: z = |y − 집단 평균| 의 일원분산분석 F 와 p.

    집단 내 제곱합이 0 이면 (None, df1, df2, None).
    """
    z_parts = [np.abs(x - m) for x, m in zip(parts, means)]
    k = len(parts)
    n_total = sum(z.shape[0] for z in z_parts)
    z_all = np.concatenate(z_parts)
    z_mean = _mean(z_all)
    z_means = [_mean(z) for z in z_parts]
    ss_between = float(
        sum(z.shape[0] * (zm - z_mean) ** 2 for z, zm in zip(z_parts, z_means))
    )
    ss_within = float(sum(_ss(z, zm) for z, zm in zip(z_parts, z_means)))
    df1, df2 = k - 1, n_total - k
    if ss_within == 0.0:
        return None, df1, df2, None
    f = (ss_between / df1) / (ss_within / df2)
    return f, df1, df2, float(stats.f.sf(f, df1, df2))


# ---------------------------------------------------------------------------
# 독립표본 t 검정
# ---------------------------------------------------------------------------


def independent_t(ctx: dict, values, groups, group_a, group_b) -> dict:
    """독립표본 t 검정 (SPSS ``T-TEST GROUPS=g(a b)``).

    - 집단 통계: 집단별 n, 평균, 표준편차(n−1), 평균의 표준오차.
    - Levene 검정: 집단 평균 기준 절대 편차의 일원분산분석 F(1, n1+n2−2) 와 p.
    - 등분산 가정: t = (ȳa − ȳb) / sqrt(sp²(1/na + 1/nb)), df = na+nb−2.
    - 등분산 가정 안 함 (Welch): SE = sqrt(sa²/na + sb²/nb),
      df = SE⁴ / ((sa²/na)²/(na−1) + (sb²/nb)²/(nb−1)) (Welch–Satterthwaite).
    - 평균 차이 = ȳa − ȳb, 95% 신뢰구간 = 차이 ± t(.975; df)·SE.
    - choice 표: Levene p < .05 이면 use_welch = 1, 아니면 0.
    groups 의 값은 정수이고 모두 group_a 또는 group_b 여야 한다.
    """
    builder = ResultBuilder(
        "ttest.independent",
        ctx["engine"],
        ctx["inputs"],
        options={
            "group_a": group_a,
            "group_b": group_b,
            "confidence": CONFIDENCE,
            "levene_center": "mean",
            "choice_alpha": ALPHA,
        },
    )
    arrays = check_variables(builder, ctx, {"values": values, "groups": groups})
    if arrays is None:
        return builder.build()
    y, g = arrays["values"], arrays["groups"]

    requested = []
    for code in (group_a, group_b):
        if isinstance(code, bool) or not isinstance(code, (int, float, np.integer, np.floating)):
            builder.fail("non_integer_group", {"values": [str(code)]})
            return builder.build()
        if not float(code).is_integer():
            builder.fail("non_integer_group", {"values": [float(code)]})
            return builder.build()
        requested.append(int(code))
    a, b = requested
    if a == b:
        builder.fail("same_group_code", {"group_a": a, "group_b": b})
        return builder.build()
    codes = _group_codes(builder, g)
    if codes is None:
        return builder.build()
    absent = [c for c in (a, b) if c not in codes]
    extra = [c for c in codes if c not in (a, b)]
    if absent or extra:
        builder.fail(
            "unknown_group_code",
            {"absent_requested": absent, "unrequested_in_data": extra[:10]},
        )
        return builder.build()

    xa, xb = y[g == a], y[g == b]
    na, nb = xa.shape[0], xb.shape[0]
    if not _check_group_sizes(builder, {a: na, b: nb}):
        return builder.build()
    ma, mb = _mean(xa), _mean(xb)
    ssa, ssb = _ss(xa, ma), _ss(xb, mb)
    if ssa == 0.0 and ssb == 0.0:
        builder.fail("zero_variance", {"groups": [str(a), str(b)]})
        return builder.build()
    va, vb = ssa / (na - 1), ssb / (nb - 1)

    table = "group_statistics"
    builder.set_spss_table(table, "그룹 통계")
    for code, n, m, v in ((a, na, ma, va), (b, nb, mb, vb)):
        row = [str(code)]
        sd = float(np.sqrt(v))
        builder.add_cell(table, row, "n", int(n), "n")
        builder.add_cell(table, row, "mean", m, "estimate")
        builder.add_cell(table, row, "sd", sd, "estimate")
        builder.add_cell(table, row, "se", sd / float(np.sqrt(n)), "se")

    lev_f, lev_df1, lev_df2, lev_p = _levene([xa, xb], [ma, mb])
    table = "levene"
    builder.set_spss_table(table, "독립표본 검정")
    row = ["mean_based"]
    if lev_f is None:
        builder.add_cell(table, row, "statistic", None, "statistic", reason=REASON_LEVENE_ZERO)
        builder.add_cell(table, row, "p", None, "p", reason=REASON_LEVENE_ZERO)
    else:
        builder.add_cell(table, row, "statistic", lev_f, "statistic", p_ref="p")
        builder.add_cell(table, row, "p", lev_p, "p")
    builder.add_cell(table, row, "df1", lev_df1, "df")
    builder.add_cell(table, row, "df2", lev_df2, "df")

    diff = ma - mb
    df_pooled = na + nb - 2
    sp2 = (ssa + ssb) / df_pooled
    se_pooled = float(np.sqrt(sp2 * (1.0 / na + 1.0 / nb)))
    qa, qb = va / na, vb / nb
    se_welch = float(np.sqrt(qa + qb))
    df_welch = (qa + qb) ** 2 / (qa**2 / (na - 1) + qb**2 / (nb - 1))

    table = "t_test"
    builder.set_spss_table(table, "독립표본 검정")
    for row_name, se, df in (
        ("equal_variances", se_pooled, df_pooled),
        ("welch", se_welch, df_welch),
    ):
        row = [row_name]
        t = diff / se
        half = _t_crit(df) * se
        builder.add_cell(table, row, "t", t, "statistic", p_ref="p")
        builder.add_cell(table, row, "df", df, "df")
        builder.add_cell(table, row, "p", _t_two_tailed(t, df), "p")
        builder.add_cell(table, row, "mean_difference", diff, "estimate")
        builder.add_cell(table, row, "se_difference", se, "se")
        builder.add_cell(table, row, "ci_low", diff - half, "ci_low")
        builder.add_cell(table, row, "ci_high", diff + half, "ci_high")

    table = "choice"
    if lev_p is None:
        builder.add_cell(table, ["default"], "use_welch", None, "other", reason=REASON_CHOICE_LEVENE)
    else:
        builder.add_cell(table, ["default"], "use_welch", 1 if lev_p < ALPHA else 0, "other")
    builder.classify({})
    return builder.build()


# ---------------------------------------------------------------------------
# 대응표본 t 검정
# ---------------------------------------------------------------------------


def paired_t(ctx: dict, a, b) -> dict:
    """대응표본 t 검정 (SPSS ``T-TEST PAIRS=a WITH b (PAIRED)``).

    - 대응표본 통계 (행 a, b): 평균, n, 표준편차(n−1), 평균의 표준오차.
    - 대응표본 상관 (행 a, b): n, Pearson r, 양측 p (t = r·sqrt((n−2)/(1−r²)), df n−2).
      분산이 0 인 변수가 있으면 r, p 는 null, n < 3 이면 p 는 null (이유 포함).
    - 대응 차이 (행 difference, d = a − b): 평균, 표준편차, 표준오차, 95% 신뢰구간,
      t = 평균/표준오차, df = n−1, 양측 p.
    n < 2 이면 ``too_few_cases``, 차이의 분산이 0 이면 ``zero_variance``.
    """
    builder = ResultBuilder(
        "ttest.paired",
        ctx["engine"],
        ctx["inputs"],
        options={"confidence": CONFIDENCE, "difference": "a-b"},
    )
    arrays = check_variables(builder, ctx, {"a": a, "b": b})
    if arrays is None:
        return builder.build()
    xa, xb = arrays["a"], arrays["b"]
    n = xa.shape[0]
    if not check_min_cases(builder, n, 2):
        return builder.build()
    d = xa - xb
    md = _mean(d)
    ssd = _ss(d, md)
    if ssd == 0.0:
        builder.fail("zero_variance", {"variables": ["a-b"]})
        return builder.build()

    table = "paired_statistics"
    builder.set_spss_table(table, "대응표본 통계")
    means, sss = {}, {}
    for name, x in (("a", xa), ("b", xb)):
        row = [name]
        m = _mean(x)
        ss = _ss(x, m)
        means[name], sss[name] = m, ss
        sd = float(np.sqrt(ss / (n - 1)))
        builder.add_cell(table, row, "mean", m, "estimate")
        builder.add_cell(table, row, "n", int(n), "n")
        builder.add_cell(table, row, "sd", sd, "estimate")
        builder.add_cell(table, row, "se", sd / float(np.sqrt(n)), "se")

    table = "paired_correlation"
    builder.set_spss_table(table, "대응표본 상관")
    row = ["a", "b"]
    builder.add_cell(table, row, "n", int(n), "n")
    if sss["a"] == 0.0 or sss["b"] == 0.0:
        builder.add_cell(table, row, "r", None, "statistic", reason=REASON_CORR_ZERO)
        builder.add_cell(table, row, "p", None, "p", reason=REASON_CORR_ZERO)
    else:
        cp = float(np.dot(xa - means["a"], xb - means["b"]))
        r = min(1.0, max(-1.0, cp / float(np.sqrt(sss["a"] * sss["b"]))))
        builder.add_cell(table, row, "r", r, "statistic", p_ref="p")
        if n < 3:
            builder.add_cell(table, row, "p", None, "p", reason=REASON_CORR_N)
        else:
            builder.add_cell(table, row, "p", _pearson_p(r, n - 2), "p")

    table = "paired_test"
    builder.set_spss_table(table, "대응표본 검정")
    row = ["difference"]
    df = n - 1
    sd = float(np.sqrt(ssd / df))
    se = sd / float(np.sqrt(n))
    t = md / se
    half = _t_crit(df) * se
    builder.add_cell(table, row, "mean", md, "estimate")
    builder.add_cell(table, row, "sd", sd, "estimate")
    builder.add_cell(table, row, "se", se, "se")
    builder.add_cell(table, row, "ci_low", md - half, "ci_low")
    builder.add_cell(table, row, "ci_high", md + half, "ci_high")
    builder.add_cell(table, row, "t", t, "statistic", p_ref="p")
    builder.add_cell(table, row, "df", int(df), "df")
    builder.add_cell(table, row, "p", _t_two_tailed(t, df), "p")
    builder.classify({})
    return builder.build()


# ---------------------------------------------------------------------------
# 일원분산분석
# ---------------------------------------------------------------------------


def oneway_anova(ctx: dict, values, groups) -> dict:
    """일원분산분석 (SPSS ``ONEWAY y BY g /STATISTICS DESCRIPTIVES HOMOGENEITY WELCH
    /POSTHOC=SCHEFFE GH ALPHA(0.05)``).

    - descriptives: 집단별(행 = 정수 코드 문자열)과 total 의 n, 평균, 표준편차, 표준오차,
      평균의 95% 신뢰구간(t, df n−1), 최소, 최대.
    - levene: 집단 평균 기준 Levene 통계, df1 = k−1, df2 = N−k, p.
    - anova: between/within/total 의 제곱합, df, 평균제곱(between, within), F, p.
    - welch: w_i = n_i/s_i², ȳ_w = Σw_iȳ_i/Σw_i, A = Σw_i(ȳ_i−ȳ_w)²/(k−1),
      Λ = Σ(1−w_i/Σw)²/(n_i−1), F = A/(1 + 2(k−2)Λ/(k²−1)), df1 = k−1, df2 = (k²−1)/(3Λ).
    - scheffe (행 [i, j], i ≠ j 모든 순서쌍): d = ȳ_i − ȳ_j, SE = sqrt(MSE(1/n_i+1/n_j)),
      p = F(k−1, N−k) 위꼬리 ((d/SE)²/(k−1)), 95% CI = d ± sqrt((k−1)·Fcrit)·SE.
    - games_howell: SE = sqrt(s_i²/n_i + s_j²/n_j), df Welch–Satterthwaite,
      q = |d|/SE·√2, p = 스튜던트화 범위 (k, df) 위꼬리, 95% CI = d ± qcrit/√2·SE.
    - choice: Levene p < .05 이면 use_games_howell = use_welch_f = 1, 아니면 0.
    분산이 0 인 집단이 있으면 welch 셀은 null, 두 집단 모두 분산 0 인 쌍의 Games-Howell
    셀은 null (이유 포함). 모든 집단의 분산이 0 이면 ``zero_variance`` 오류.
    """
    builder = ResultBuilder(
        "anova.oneway",
        ctx["engine"],
        ctx["inputs"],
        options={
            "confidence": CONFIDENCE,
            "levene_center": "mean",
            "posthoc": ["scheffe", "games_howell"],
            "posthoc_alpha": ALPHA,
            "choice_alpha": ALPHA,
        },
    )
    arrays = check_variables(builder, ctx, {"values": values, "groups": groups})
    if arrays is None:
        return builder.build()
    y, g = arrays["values"], arrays["groups"]
    codes = _group_codes(builder, g)
    if codes is None:
        return builder.build()
    k = len(codes)
    if k < 2:
        builder.fail("too_few_groups", {"count": k, "min_count": 2})
        return builder.build()
    if k > limits.MAX_ANOVA_GROUPS:  # T-43: 집단 배열·사후검정 쌍(k²)을 만들기 전에 거부
        builder.fail(limits.TOO_MANY_GROUPS, limits.categories_detail("groups", k, limits.MAX_ANOVA_GROUPS,
                                                                      "일원분산분석"))
        return builder.build()
    parts = [y[g == c] for c in codes]
    sizes = [p.shape[0] for p in parts]
    if not _check_group_sizes(builder, dict(zip(codes, sizes))):
        return builder.build()
    means = [_mean(p) for p in parts]
    sss = [_ss(p, m) for p, m in zip(parts, means)]
    if all(ss == 0.0 for ss in sss):
        builder.fail("zero_variance", {"groups": [str(c) for c in codes]})
        return builder.build()
    variances = [ss / (n - 1) for ss, n in zip(sss, sizes)]
    n_total = y.shape[0]
    grand = _mean(y)
    labels = [str(c) for c in codes]

    # 기술통계
    table = "descriptives"
    builder.set_spss_table(table, "기술통계")
    rows = list(zip(labels, parts, sizes, means, [ss / (n - 1) for ss, n in zip(sss, sizes)]))
    ss_total = _ss(y, grand)
    rows.append(("total", y, n_total, grand, ss_total / (n_total - 1)))
    for label, x, n, m, v in rows:
        row = [label]
        sd = float(np.sqrt(v))
        se = sd / float(np.sqrt(n))
        half = _t_crit(n - 1) * se
        builder.add_cell(table, row, "n", int(n), "n")
        builder.add_cell(table, row, "mean", m, "estimate")
        builder.add_cell(table, row, "sd", sd, "estimate")
        builder.add_cell(table, row, "se", se, "se")
        builder.add_cell(table, row, "ci_low", m - half, "ci_low")
        builder.add_cell(table, row, "ci_high", m + half, "ci_high")
        builder.add_cell(table, row, "min", float(x.min()), "other")
        builder.add_cell(table, row, "max", float(x.max()), "other")

    # Levene
    lev_f, lev_df1, lev_df2, lev_p = _levene(parts, means)
    table = "levene"
    builder.set_spss_table(table, "분산의 동질성 검정")
    row = ["mean_based"]
    if lev_f is None:
        builder.add_cell(table, row, "statistic", None, "statistic", reason=REASON_LEVENE_ZERO)
        builder.add_cell(table, row, "p", None, "p", reason=REASON_LEVENE_ZERO)
    else:
        builder.add_cell(table, row, "statistic", lev_f, "statistic", p_ref="p")
        builder.add_cell(table, row, "p", lev_p, "p")
    builder.add_cell(table, row, "df1", lev_df1, "df")
    builder.add_cell(table, row, "df2", lev_df2, "df")

    # 분산분석
    df_b, df_w = k - 1, n_total - k
    ss_b = float(sum(n * (m - grand) ** 2 for n, m in zip(sizes, means)))
    ss_w = float(sum(sss))
    ms_b, ms_w = ss_b / df_b, ss_w / df_w
    f = ms_b / ms_w
    table = "anova"
    builder.set_spss_table(table, "분산 분석")
    builder.add_cell(table, ["between"], "ss", ss_b, "statistic")
    builder.add_cell(table, ["between"], "df", df_b, "df")
    builder.add_cell(table, ["between"], "ms", ms_b, "statistic")
    builder.add_cell(table, ["between"], "f", f, "statistic", p_ref="p")
    builder.add_cell(table, ["between"], "p", float(stats.f.sf(f, df_b, df_w)), "p")
    builder.add_cell(table, ["within"], "ss", ss_w, "statistic")
    builder.add_cell(table, ["within"], "df", df_w, "df")
    builder.add_cell(table, ["within"], "ms", ms_w, "statistic")
    builder.add_cell(table, ["total"], "ss", ss_total, "statistic")
    builder.add_cell(table, ["total"], "df", n_total - 1, "df")

    # Welch
    table = "welch"
    builder.set_spss_table(table, "평균 등식의 로버스트 검정")
    row = ["welch"]
    if any(ss == 0.0 for ss in sss):
        for col, kind in (("statistic", "statistic"), ("df2", "df"), ("p", "p")):
            builder.add_cell(table, row, col, None, kind, reason=REASON_WELCH_ZERO)
    else:
        w = [n / v for n, v in zip(sizes, variances)]
        sw = float(sum(w))
        mw = float(sum(wi * m for wi, m in zip(w, means))) / sw
        big_a = float(sum(wi * (m - mw) ** 2 for wi, m in zip(w, means))) / (k - 1)
        lam = float(sum((1.0 - wi / sw) ** 2 / (n - 1) for wi, n in zip(w, sizes)))
        welch_f = big_a / (1.0 + 2.0 * (k - 2) * lam / (k * k - 1.0))
        df2 = (k * k - 1.0) / (3.0 * lam)
        builder.add_cell(table, row, "statistic", welch_f, "statistic", p_ref="p")
        builder.add_cell(table, row, "df2", df2, "df")
        builder.add_cell(table, row, "p", float(stats.f.sf(welch_f, df_b, df2)), "p")
    builder.add_cell(table, row, "df1", df_b, "df")

    # 사후검정: 순서쌍 (i, j) 와 (j, i) 는 같은 SE·p·df 를 쓴다 (정확한 반대칭).
    f_crit = float(stats.f.ppf(CONFIDENCE, df_b, df_w))
    scheffe_mult = float(np.sqrt(df_b * f_crit))
    sqrt2 = float(np.sqrt(2.0))
    scheffe: dict[tuple[int, int], tuple[float, float]] = {}
    gh: dict[tuple[int, int], tuple[float, float, float, float, float] | None] = {}
    for i in range(k):
        for j in range(i + 1, k):
            se_s = float(np.sqrt(ms_w * (1.0 / sizes[i] + 1.0 / sizes[j])))
            d = means[i] - means[j]
            p_s = float(stats.f.sf((d / se_s) ** 2 / df_b, df_b, df_w))
            scheffe[(i, j)] = scheffe[(j, i)] = (se_s, p_s)
            qi, qj = variances[i] / sizes[i], variances[j] / sizes[j]
            if qi + qj == 0.0:
                gh[(i, j)] = gh[(j, i)] = None
                continue
            se_g = float(np.sqrt(qi + qj))
            df_g = (qi + qj) ** 2 / (qi**2 / (sizes[i] - 1) + qj**2 / (sizes[j] - 1))
            q = abs(d) / se_g * sqrt2
            p_g = float(stats.studentized_range.sf(q, k, df_g))
            q_crit = float(stats.studentized_range.ppf(CONFIDENCE, k, df_g))
            gh[(i, j)] = gh[(j, i)] = (se_g, df_g, q, p_g, q_crit / sqrt2 * se_g)

    table = "scheffe"
    builder.set_spss_table(table, "다중 비교")
    for i in range(k):
        for j in range(k):
            if i == j:
                continue
            row = [labels[i], labels[j]]
            d = means[i] - means[j]
            se_s, p_s = scheffe[(i, j)]
            half = scheffe_mult * se_s
            builder.add_cell(table, row, "difference", d, "estimate")
            builder.add_cell(table, row, "se", se_s, "se")
            builder.add_cell(table, row, "p", p_s, "p")
            builder.add_cell(table, row, "ci_low", d - half, "ci_low")
            builder.add_cell(table, row, "ci_high", d + half, "ci_high")

    table = "games_howell"
    builder.set_spss_table(table, "다중 비교")
    for i in range(k):
        for j in range(k):
            if i == j:
                continue
            row = [labels[i], labels[j]]
            d = means[i] - means[j]
            builder.add_cell(table, row, "difference", d, "estimate")
            entry = gh[(i, j)]
            if entry is None:
                for col, kind in (
                    ("se", "se"),
                    ("df", "df"),
                    ("q", "statistic"),
                    ("p", "p"),
                    ("ci_low", "ci_low"),
                    ("ci_high", "ci_high"),
                ):
                    builder.add_cell(table, row, col, None, kind, reason=REASON_GH_ZERO)
                continue
            se_g, df_g, q, p_g, half = entry
            builder.add_cell(table, row, "se", se_g, "se")
            builder.add_cell(table, row, "df", df_g, "df")
            builder.add_cell(table, row, "q", q, "statistic", p_ref="p")
            builder.add_cell(table, row, "p", p_g, "p")
            builder.add_cell(table, row, "ci_low", d - half, "ci_low")
            builder.add_cell(table, row, "ci_high", d + half, "ci_high")

    table = "choice"
    row = ["default"]
    if lev_p is None:
        builder.add_cell(table, row, "use_games_howell", None, "other", reason=REASON_CHOICE_LEVENE)
        builder.add_cell(table, row, "use_welch_f", None, "other", reason=REASON_CHOICE_LEVENE)
    else:
        flag = 1 if lev_p < ALPHA else 0
        builder.add_cell(table, row, "use_games_howell", flag, "other")
        builder.add_cell(table, row, "use_welch_f", flag, "other")
    builder.classify({})
    return builder.build()
