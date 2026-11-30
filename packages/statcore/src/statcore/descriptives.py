"""빈도, 기술통계, 상관 (SPSS 22 FREQUENCIES, DESCRIPTIVES, CORRELATIONS 재현).

- 모든 계산은 float64, 반올림·표시 형식 없음.
- 입력은 {변수 이름: 1차원 배열}. 길이가 같고 결측(NaN)이 없어야 한다.
  문제가 있으면 status 가 error 인 결과를 반환한다 (0 을 돌려주거나 조용히 건너뛰지 않음).
- 분산·표준편차는 n−1 로 나눈다.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
from scipy import special

from statcore import limits
from statcore._checks import check_min_cases, check_variables
from statcore.result import ResultBuilder

# 셀 값이 null 일 때의 이유
REASON_SKEW_N = "n < 3 이면 왜도를 계산할 수 없음"
REASON_KURT_N = "n < 4 이면 첨도를 계산할 수 없음"
REASON_ZERO_VARIANCE = "분산이 0 이면 정의되지 않음"
REASON_DIAGONAL = "diagonal"


def _value_label(value: float) -> str:
    """빈도표 행 이름 (값의 정규 키).

    - 정수: '.0' 없는 정수 문자열 (``2``, ``-1``; -0.0 도 ``0``). T-36 이전과 같다.
    - 정수가 아닌 값: ``v=`` + Python 최단 왕복 표현(repr)에서 '.' 을 'p' 로 바꾼 것
      (``2.5`` → ``v=2p5``, ``-0.25`` → ``v=-0p25``, ``1e-05`` → ``v=1e-05``).
      결과 형식 v1 의 행 이름에는 '.' 을 쓸 수 없기 때문이다. repr 에는 'p' 가 없으므로
      서로 다른 값은 서로 다른 키가 되고, 정수 키(숫자와 '-' 만)와도 겹치지 않는다.
      실제 수치는 같은 행의 ``value`` 셀에 있다.
    """
    v = float(value)
    if v.is_integer():
        return str(int(v))  # -0.0 도 "0"
    return "v=" + repr(v).replace(".", "p")


def _is_constant(x: np.ndarray) -> bool:
    """모든 값이 정확히 같으면 True (부동소수 오차에 기대지 않는 분산 0 판정)."""
    return bool(np.all(x == x[0]))


# ---------------------------------------------------------------------------
# 빈도
# ---------------------------------------------------------------------------


def frequencies(ctx: dict, name: str, values) -> dict:
    """빈도표: 서로 다른 값마다 빈도, 퍼센트, 누적 퍼센트 + 총계 행.

    결측이 없으므로 SPSS 의 '퍼센트' 와 '올바른 퍼센트' 는 같다 (percent 하나로 낸다).
    행 이름은 ``_value_label`` 의 정규 키 (정수는 '.0' 없는 문자열, 정수가 아니면 ``v=2p5`` 꼴).
    정수가 아닌 값이 하나라도 있으면 모든 값 행에 수치 ``value`` 셀(kind other)을 더하고,
    검증 갈래는 ``values=non_integer`` (골든 FREQUENCIES 는 정수 코드만 있어 미검증)이다.
    서로 다른 값이 ``limits.MAX_FREQUENCY_CATEGORIES`` 를 넘으면 ``too_many_categories`` 오류 결과 (T-43).
    """
    builder = ResultBuilder(
        "frequencies", ctx["engine"], ctx["inputs"], options={"variable": name}
    )
    arrays = check_variables(builder, ctx, {name: values})
    if arrays is None:
        return builder.build()
    x = arrays[name]
    n = x.shape[0]
    if not check_min_cases(builder, n, 1):
        return builder.build()

    distinct, counts = np.unique(x, return_counts=True)  # 오름차순
    if distinct.shape[0] > limits.MAX_FREQUENCY_CATEGORIES:  # T-43: 표를 만들기 전에 거부
        builder.fail(limits.TOO_MANY_CATEGORIES, limits.categories_detail(
            name, int(distinct.shape[0]), limits.MAX_FREQUENCY_CATEGORIES, "빈도분석"))
        return builder.build()
    labels = [_value_label(v) for v in distinct]
    non_integer = any(not float(v).is_integer() for v in distinct)

    table = "frequencies"
    builder.set_spss_table(table, name)
    cumulative = 0
    for value, label, count in zip(distinct, labels, counts):
        count = int(count)
        cumulative += count
        if non_integer:
            builder.add_cell(table, [label], "value", float(value), "other")
        builder.add_cell(table, [label], "count", count, "count")
        builder.add_cell(table, [label], "percent", count / n * 100.0, "percent")
        builder.add_cell(
            table, [label], "cumulative_percent", cumulative / n * 100.0, "percent"
        )
    builder.add_cell(table, ["total"], "count", int(n), "count")
    builder.add_cell(table, ["total"], "percent", n / n * 100.0, "percent")
    builder.classify({"values": "non_integer" if non_integer else "integer"})
    return builder.build()


# ---------------------------------------------------------------------------
# 기술통계
# ---------------------------------------------------------------------------


def _skewness_se(n: int) -> float:
    return float(np.sqrt(6.0 * n * (n - 1) / ((n - 2) * (n + 1) * (n + 3))))


def _kurtosis_se(n: int) -> float:
    return float(2.0 * _skewness_se(n) * np.sqrt((n * n - 1.0) / ((n - 3) * (n + 5))))


def descriptives(ctx: dict, variables: Mapping[str, object]) -> dict:
    """변수별 N, 최소, 최대, 평균, 표준편차(n−1), 왜도(G1)와 표준오차, 첨도(G2)와 표준오차.

    - 왜도 G1 = n·Σd³ / ((n−1)(n−2)·s³)
    - 첨도 G2 = n(n+1)·Σd⁴ / ((n−1)(n−2)(n−3)·s⁴) − 3(n−1)² / ((n−2)(n−3))
      (d = x − 평균, s = 표본 표준편차)
    - 왜도 표준오차 = sqrt(6n(n−1) / ((n−2)(n+1)(n+3)))
    - 첨도 표준오차 = 2·(왜도 표준오차)·sqrt((n²−1) / ((n−3)(n+5)))
    n < 3 이면 왜도 셀, n < 4 이면 첨도 셀이 null (이유 포함).
    분산이 0 이면 왜도·첨도 값이 null (평균·표준편차·표준오차는 낸다).
    n < 2 이면 표준편차를 정의할 수 없으므로 오류 ``too_few_cases``.
    """
    builder = ResultBuilder(
        "descriptives",
        ctx["engine"],
        ctx["inputs"],
        options={
            "variance_denominator": "n-1",
            "skewness": "G1",
            "kurtosis": "G2_excess",
        },
    )
    arrays = check_variables(builder, ctx, variables)
    if arrays is None:
        return builder.build()
    n = ctx["inputs"]["n"]
    if not check_min_cases(builder, n, 2):
        return builder.build()

    table = "descriptives"
    builder.set_spss_table(table, "기술통계")
    for name, x in arrays.items():
        row = [name]
        mean = x.sum() / n
        constant = _is_constant(x)
        if constant:
            sd = 0.0
        else:
            d = x - mean
            m2 = float(np.dot(d, d))
            sd = float(np.sqrt(m2 / (n - 1)))
        builder.add_cell(table, row, "n", int(n), "n")
        builder.add_cell(table, row, "min", float(x.min()), "other")
        builder.add_cell(table, row, "max", float(x.max()), "other")
        builder.add_cell(table, row, "mean", float(mean), "estimate")
        builder.add_cell(table, row, "sd", sd, "estimate")

        # 왜도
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

        # 첨도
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
    builder.classify({})
    return builder.build()


# ---------------------------------------------------------------------------
# 상관
# ---------------------------------------------------------------------------


def _pearson_p(r: float, df: int) -> float:
    """양측 p. t = r·sqrt(df / (1−r²)) 의 t(df) 분포 양측 확률.

    2·P(T > |t|) = I_{df/(df+t²)}(df/2, 1/2) = I_{1−r²}(df/2, 1/2) (정규화 불완전 베타).
    """
    one_minus_r2 = 1.0 - r * r
    if one_minus_r2 <= 0.0:
        return 0.0
    return float(special.betainc(df / 2.0, 0.5, one_minus_r2))


def correlations(ctx: dict, variables: Mapping[str, object]) -> dict:
    """Pearson 상관 행렬: 모든 순서쌍 (i, j) (i == j 포함) 의 r, 양측 p, N.

    - p 는 t = r·sqrt((n−2)/(1−r²)), 자유도 n−2 의 양측 확률.
    - 대각선 (i == j): r = 1, p 는 null (이유 "diagonal").
    - 변수가 2개 미만이면 ``too_few_variables``, n < 3 이면 ``too_few_cases``,
      분산이 0 인 변수가 있으면 ``zero_variance`` 오류.
    """
    builder = ResultBuilder(
        "correlations",
        ctx["engine"],
        ctx["inputs"],
        options={"method": "pearson", "p_tails": 2},
    )
    arrays = check_variables(builder, ctx, variables, min_count=2)
    if arrays is None:
        return builder.build()
    n = ctx["inputs"]["n"]
    if not check_min_cases(builder, n, 3):
        return builder.build()
    constant = [name for name, x in arrays.items() if _is_constant(x)]
    if constant:
        builder.fail("zero_variance", {"variables": constant})
        return builder.build()

    names = list(arrays)
    centered = {name: x - x.sum() / n for name, x in arrays.items()}
    ss = {name: float(np.dot(d, d)) for name, d in centered.items()}
    df = n - 2

    # i < j 만 계산하고 (j, i) 에 같은 값을 쓴다 (정확한 대칭).
    pair: dict[tuple[str, str], tuple[float, float]] = {}
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            r = float(np.dot(centered[a], centered[b])) / float(np.sqrt(ss[a] * ss[b]))
            r = min(1.0, max(-1.0, r))
            pair[(a, b)] = pair[(b, a)] = (r, _pearson_p(r, df))

    table = "correlations"
    builder.set_spss_table(table, "상관")
    for a in names:
        for b in names:
            row = [a, b]
            if a == b:
                builder.add_cell(table, row, "r", 1.0, "statistic", p_ref="p")
                builder.add_cell(table, row, "p", None, "p", reason=REASON_DIAGONAL)
            else:
                r, p = pair[(a, b)]
                builder.add_cell(table, row, "r", r, "statistic", p_ref="p")
                builder.add_cell(table, row, "p", p, "p")
            builder.add_cell(table, row, "n", int(n), "n")
    builder.classify({})
    return builder.build()
