"""교차분석 (SPSS 22 CROSSTABS /STATISTICS=CHISQ PHI /CELLS=COUNT EXPECTED ROW 재현).

- 모든 계산은 float64, 반올림·표시 형식 없음.
- 입력은 같은 길이의 행 변수·열 변수 (정수 코드). 결측(NaN)이 없어야 한다.
- 범주는 관측된 서로 다른 코드 (오름차순). 행·열 이름은 코드의 정수 문자열 ('1', '2', …),
  합계는 ``total``.

표 ``crosstabulation`` — 행 ``[행 코드 또는 total, 통계]``, 열 ``열 코드 또는 total``
- count (관측 빈도), expected (기대 빈도 = 행 합·열 합 / N),
  row_percent, col_percent, total_percent (퍼센트, 0~100)

표 ``chi_square`` — 열 value, df, p (점근 양측)
- pearson: χ² = Σ (O−E)²/E, df = (r−1)(c−1)
- continuity_correction (2×2 만): N·max(0, |ad−bc| − N/2)² / (행 합₁·행 합₂·열 합₁·열 합₂), df 1
- likelihood_ratio: G² = 2·Σ_{O>0} O·ln(O/E), df = (r−1)(c−1)
- fisher_exact (2×2 만): 열 p_two_sided (확률이 관측 표 확률 이하인 표들의 확률 합),
  p_one_sided (두 단측 p 중 작은 값)
- linear_by_linear: M² = (N−1)·r², r = 행 코드와 열 코드의 Pearson 상관, df 1
- n_valid: 열 value = N
- expected_lt_5: 열 count (기대 빈도 < 5 인 칸 수), percent (그 비율, 0~100)
- min_expected: 열 value (최소 기대 빈도)

표 ``symmetric_measures`` — 열 value, p (근사 유의확률 = Pearson p)
- phi: 2×2 이면 부호 있는 φ (ad − bc 의 부호), 그 밖에는 sqrt(χ²/N)
- cramers_v: sqrt(χ²/(N·(min(r,c)−1)))
- n_valid: 열 value = N
"""

from __future__ import annotations

import math

import numpy as np
from scipy import stats

from statcore import limits
from statcore._checks import check_min_cases, check_variables
from statcore.result import ResultBuilder

# Fisher 양측 p: 관측 표 확률의 (1 + 1e-7) 배 이하인 표를 '같거나 더 극단' 으로 본다
# (부동소수 오차로 같은 확률의 표가 빠지지 않게; scipy.stats.fisher_exact 와 같은 상대 허용).
_FISHER_REL_TOL = 1e-7


def _code_labels(values: np.ndarray) -> tuple[np.ndarray, list[str]] | None:
    codes = np.unique(values)
    if not all(float(v).is_integer() for v in codes):
        return None
    return codes, [str(int(v)) for v in codes]


def _chi2_sf(stat: float, df: int) -> float:
    return float(stats.chi2.sf(stat, df))


def _fisher(a: int, b: int, c: int, d: int) -> tuple[float, float]:
    """2×2 Fisher 정확 검정 (양측, 작은 쪽 단측)."""
    row1 = a + b
    col1 = a + c
    n = a + b + c + d
    lo = max(0, row1 + col1 - n)
    hi = min(row1, col1)
    support = np.arange(lo, hi + 1)
    pmf = stats.hypergeom.pmf(support, n, col1, row1)
    p_obs = pmf[a - lo]
    two = float(pmf[pmf <= p_obs * (1.0 + _FISHER_REL_TOL)].sum())
    less = float(pmf[: a - lo + 1].sum())
    greater = float(pmf[a - lo :].sum())
    return min(1.0, two), min(1.0, less, greater)


def crosstab(ctx: dict, row_values, col_values, row_name: str, col_name: str) -> dict:
    """행 변수 × 열 변수 교차표, 카이제곱 검정, 대칭적 측도.

    오류 결과 코드: 공통 입력 검사 코드 (``invalid_name``, ``not_1d``, ``length_mismatch``,
    ``n_mismatch``, ``missing_values``, ``non_finite``), ``too_few_cases`` (N < 1),
    ``non_integer_code`` (정수가 아닌 코드), ``single_category`` (한쪽 범주가 하나뿐),
    ``too_many_categories`` (한쪽 변수의 서로 다른 값이 ``limits.MAX_CROSSTAB_CATEGORIES`` 초과),
    ``too_many_cells`` (행 범주 × 열 범주가 ``limits.MAX_CROSSTAB_CELLS`` 초과). 한도는 빈도 배열을
    만들기 전에 검사한다 (T-43).
    """
    builder = ResultBuilder(
        "crosstabs",
        ctx["engine"],
        ctx["inputs"],
        options={
            "row_variable": row_name if isinstance(row_name, str) else None,
            "col_variable": col_name if isinstance(col_name, str) else None,
            "p_tails": 2,
        },
    )
    if isinstance(row_name, str) and isinstance(col_name, str) and row_name == col_name:
        builder.fail("invalid_name", {"name": row_name, "problem": "행 변수와 열 변수 이름이 같음"})
        return builder.build()
    arrays = check_variables(
        builder, ctx, {row_name: row_values, col_name: col_values}, min_count=2
    )
    if arrays is None:
        return builder.build()
    x = arrays[row_name]
    y = arrays[col_name]
    n = int(x.shape[0])
    if not check_min_cases(builder, n, 1):
        return builder.build()

    # T-43: 범주 수 한도는 빈도 배열을 만들기 전에 검사한다 (정수가 아닌 코드 검사가 먼저 — 연속 변수는
    # non_integer_code 로 알린다).
    uniques = {}
    for name, arr in ((row_name, x), (col_name, y)):
        codes = np.unique(arr)
        if not bool(np.all(codes == np.floor(codes))):
            bad = [float(v) for v in codes[codes != np.floor(codes)][:10]]
            builder.fail("non_integer_code", {"variable": name, "values": bad})
            return builder.build()
        if codes.shape[0] > limits.MAX_CROSSTAB_CATEGORIES:
            builder.fail(limits.TOO_MANY_CATEGORIES, limits.categories_detail(
                name, int(codes.shape[0]), limits.MAX_CROSSTAB_CATEGORIES, "교차분석"))
            return builder.build()
        uniques[name] = codes
    if uniques[row_name].shape[0] * uniques[col_name].shape[0] > limits.MAX_CROSSTAB_CELLS:
        builder.fail(limits.TOO_MANY_CELLS, limits.cells_detail(
            row_name, int(uniques[row_name].shape[0]), col_name, int(uniques[col_name].shape[0]),
            limits.MAX_CROSSTAB_CELLS))
        return builder.build()

    labelled = {}
    for name, arr in ((row_name, x), (col_name, y)):
        out = _code_labels(arr)
        if out is None:  # pragma: no cover - 위에서 정수 코드임을 확인함
            builder.fail("non_integer_code", {"variable": name, "values": []})
            return builder.build()
        if len(out[0]) < 2:
            builder.fail(
                "single_category", {"variable": name, "categories": len(out[0])}
            )
            return builder.build()
        labelled[name] = out
    row_codes, row_labels = labelled[row_name]
    col_codes, col_labels = labelled[col_name]
    r, c = len(row_codes), len(col_codes)

    # 관측 빈도
    ri = np.searchsorted(row_codes, x)
    ci = np.searchsorted(col_codes, y)
    obs = np.zeros((r, c), dtype=np.int64)
    np.add.at(obs, (ri, ci), 1)
    row_tot = obs.sum(axis=1)
    col_tot = obs.sum(axis=0)
    expected = np.outer(row_tot, col_tot).astype(np.float64) / n

    # 교차표
    table = "crosstabulation"
    builder.set_spss_table(table, "교차 분석표")
    for i in range(r + 1):
        rlab = row_labels[i] if i < r else "total"
        for j in range(c + 1):
            clab = col_labels[j] if j < c else "total"
            if i < r and j < c:
                o, e = int(obs[i, j]), float(expected[i, j])
            elif i < r:
                o, e = int(row_tot[i]), float(row_tot[i])
            elif j < c:
                o, e = int(col_tot[j]), float(col_tot[j])
            else:
                o, e = n, float(n)
            rt = int(row_tot[i]) if i < r else n
            ct = int(col_tot[j]) if j < c else n
            builder.add_cell(table, [rlab, "count"], clab, o, "count")
            builder.add_cell(table, [rlab, "expected"], clab, e, "count")
            builder.add_cell(table, [rlab, "row_percent"], clab, o / rt * 100.0, "percent")
            builder.add_cell(table, [rlab, "col_percent"], clab, o / ct * 100.0, "percent")
            builder.add_cell(table, [rlab, "total_percent"], clab, o / n * 100.0, "percent")

    # 카이제곱 검정
    obs_f = obs.astype(np.float64)
    df = (r - 1) * (c - 1)
    pearson = float(np.sum((obs_f - expected) ** 2 / expected))
    pearson_p = _chi2_sf(pearson, df)
    pos = obs > 0
    g2 = 2.0 * float(np.sum(obs_f[pos] * np.log(obs_f[pos] / expected[pos])))
    g2 = max(g2, 0.0)  # 음의 반올림 오차 방지 (G² ≥ 0)

    table = "chi_square"
    builder.set_spss_table(table, "카이제곱 검정")
    builder.add_cell(table, ["pearson"], "value", pearson, "statistic", p_ref="p")
    builder.add_cell(table, ["pearson"], "df", df, "df")
    builder.add_cell(table, ["pearson"], "p", pearson_p, "p")

    two_by_two = r == 2 and c == 2
    if two_by_two:
        a, b, cc, d = (int(v) for v in obs.ravel())
        diff = max(0.0, abs(a * d - b * cc) - n / 2.0)
        denom = float(row_tot[0]) * float(row_tot[1]) * float(col_tot[0]) * float(col_tot[1])
        yates = n * diff * diff / denom
        builder.add_cell(
            table, ["continuity_correction"], "value", yates, "statistic", p_ref="p"
        )
        builder.add_cell(table, ["continuity_correction"], "df", 1, "df")
        builder.add_cell(table, ["continuity_correction"], "p", _chi2_sf(yates, 1), "p")

    builder.add_cell(table, ["likelihood_ratio"], "value", g2, "statistic", p_ref="p")
    builder.add_cell(table, ["likelihood_ratio"], "df", df, "df")
    builder.add_cell(table, ["likelihood_ratio"], "p", _chi2_sf(g2, df), "p")

    if two_by_two:
        two, one = _fisher(a, b, cc, d)
        builder.add_cell(table, ["fisher_exact"], "p_two_sided", two, "p")
        builder.add_cell(table, ["fisher_exact"], "p_one_sided", one, "p")

    # 선형 대 선형: 사례 단위 코드의 Pearson 상관
    # (행·열 모두 범주가 2개 이상이므로 두 코드의 분산은 0 보다 크다)
    dx = x - x.sum() / n
    dy = y - y.sum() / n
    corr = float(np.dot(dx, dy)) / math.sqrt(float(np.dot(dx, dx)) * float(np.dot(dy, dy)))
    m2 = (n - 1) * corr * corr
    builder.add_cell(table, ["linear_by_linear"], "value", m2, "statistic", p_ref="p")
    builder.add_cell(table, ["linear_by_linear"], "df", 1, "df")
    builder.add_cell(table, ["linear_by_linear"], "p", _chi2_sf(m2, 1), "p")
    builder.add_cell(table, ["n_valid"], "value", n, "n")

    low = int(np.sum(expected < 5.0))
    builder.add_cell(table, ["expected_lt_5"], "count", low, "count")
    builder.add_cell(table, ["expected_lt_5"], "percent", low / (r * c) * 100.0, "percent")
    builder.add_cell(table, ["min_expected"], "value", float(expected.min()), "other")

    # 대칭적 측도
    table = "symmetric_measures"
    builder.set_spss_table(table, "대칭적 측도")
    if two_by_two:
        num = float(a) * float(d) - float(b) * float(cc)
        phi = math.copysign(math.sqrt(pearson / n), num) if num != 0 else 0.0
    else:
        phi = math.sqrt(pearson / n)
    cramers_v = math.sqrt(pearson / (n * (min(r, c) - 1)))
    builder.add_cell(table, ["phi"], "value", phi, "statistic", p_ref="p")
    builder.add_cell(table, ["phi"], "p", pearson_p, "p")
    builder.add_cell(table, ["cramers_v"], "value", cramers_v, "statistic", p_ref="p")
    builder.add_cell(table, ["cramers_v"], "p", pearson_p, "p")
    builder.add_cell(table, ["n_valid"], "value", n, "n")
    builder.classify({"two_by_two": two_by_two})
    return builder.build()
