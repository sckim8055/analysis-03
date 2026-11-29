"""신뢰도: Cronbach 알파와 항목 총계 통계 (SPSS 22 RELIABILITY /MODEL=ALPHA /SUMMARY=TOTAL 재현).

- 알파 = k/(k−1)·(1 − Σ 문항 분산 / 합계 분산), 분산은 n−1 로 나눈다.
- 항목 총계 통계 (문항마다)
  - scale_mean_if_deleted: 그 문항을 뺀 나머지 문항 합의 평균
  - scale_variance_if_deleted: 그 문항을 뺀 나머지 문항 합의 분산 (n−1)
  - corrected_item_total_r: 그 문항과 '나머지 문항 합' 의 Pearson 상관
  - alpha_if_deleted: 그 문항을 뺀 k−1 개 문항의 알파 (k == 2 이면 정의되지 않아 null)
- 문항은 보통 호출자가 이미 역코딩해서 넘긴다. reverse 에 이름을 주면 scores 의 규칙
  (scale_min + scale_max − 값)으로 이 함수가 뒤집는다. 결과의 문항 이름은 넘긴 이름 그대로다.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping

import numpy as np

from statcore._checks import check_min_cases, check_variables
from statcore.result import ResultBuilder
from statcore.scores import reverse_code

REASON_ONE_ITEM_LEFT = "문항을 빼면 1개만 남아 알파가 정의되지 않음"
REASON_ZERO_VARIANCE = "분산이 0 이면 정의되지 않음"


def _is_constant(x: np.ndarray) -> bool:
    return bool(np.all(x == x[0]))


def _var(x: np.ndarray, n: int) -> float:
    d = x - x.sum() / n
    return float(np.dot(d, d)) / (n - 1)


def _alpha(columns: list[np.ndarray], n: int) -> float | None:
    """k 개 문항의 알파. 합계가 상수(분산 0)이면 None."""
    k = len(columns)
    total = np.sum(columns, axis=0)
    if _is_constant(total):
        return None
    item_var_sum = sum(_var(c, n) for c in columns)
    return k / (k - 1) * (1.0 - item_var_sum / _var(total, n))


def cronbach_alpha(
    ctx: dict,
    items: Mapping[str, object],
    *,
    reverse: Collection[str] = (),
    scale_min: float = 1,
    scale_max: float = 5,
) -> dict:
    """Cronbach 알파와 항목 총계 통계.

    오류 결과 코드: 공통 입력 검사 코드, ``too_few_items`` (k < 2), ``too_few_cases`` (n < 2),
    ``unknown_reverse_item``, ``invalid_scale``, ``out_of_range`` (reverse 가 있을 때 척도 밖 값),
    ``zero_variance`` (문항 합계의 분산이 0 이라 알파가 정의되지 않음).
    """
    if isinstance(reverse, str):
        reverse = (reverse,)
    reverse_list = list(reverse)
    builder = ResultBuilder(
        "reliability.alpha",
        ctx["engine"],
        ctx["inputs"],
        options={
            "model": "alpha",
            "variance_denominator": "n-1",
            "reverse": reverse_list,
            "scale_min": scale_min,
            "scale_max": scale_max,
        },
    )
    arrays = check_variables(builder, ctx, items)
    if arrays is None:
        return builder.build()
    k = len(arrays)
    if k < 2:
        builder.fail("too_few_items", {"k": k, "min_k": 2})
        return builder.build()
    n = ctx["inputs"]["n"]
    if not check_min_cases(builder, n, 2):
        return builder.build()

    if reverse_list:
        unknown = sorted(set(reverse_list) - set(arrays))
        if unknown:
            builder.fail("unknown_reverse_item", {"items": unknown})
            return builder.build()
        if not (
            np.isfinite(scale_min) and np.isfinite(scale_max) and scale_min < scale_max
        ):
            builder.fail(
                "invalid_scale",
                {"scale_min": float(scale_min), "scale_max": float(scale_max)},
            )
            return builder.build()
        # 척도를 지정했으므로 모든 문항이 그 범위 안이어야 한다.
        for name, x in arrays.items():
            outside = int(((x < scale_min) | (x > scale_max)).sum())
            if outside:
                builder.fail(
                    "out_of_range",
                    {
                        "item": name,
                        "count": outside,
                        "scale_min": float(scale_min),
                        "scale_max": float(scale_max),
                    },
                )
                return builder.build()
        reverse_set = set(reverse_list)
        arrays = {
            name: reverse_code(x, scale_min, scale_max) if name in reverse_set else x
            for name, x in arrays.items()
        }

    names = list(arrays)
    columns = [arrays[name] for name in names]
    total = np.sum(columns, axis=0)
    if _is_constant(total):
        builder.fail("zero_variance", {"what": "scale_total"})
        return builder.build()
    alpha = _alpha(columns, n)

    builder.set_spss_table("reliability", "신뢰도 통계")
    builder.add_cell("reliability", ["scale"], "alpha", alpha, "estimate")
    builder.add_cell("reliability", ["scale"], "n_items", k, "count")

    table = "item_total"
    builder.set_spss_table(table, "항목 총계 통계")
    for idx, name in enumerate(names):
        row = [name]
        item = columns[idx]
        others = columns[:idx] + columns[idx + 1 :]
        rest = np.sum(others, axis=0)
        builder.add_cell(
            table, row, "scale_mean_if_deleted", float(rest.sum() / n), "estimate"
        )
        rest_constant = _is_constant(rest)
        builder.add_cell(
            table,
            row,
            "scale_variance_if_deleted",
            0.0 if rest_constant else _var(rest, n),
            "estimate",
        )
        if rest_constant or _is_constant(item):
            builder.add_cell(
                table,
                row,
                "corrected_item_total_r",
                None,
                "estimate",
                reason=REASON_ZERO_VARIANCE,
            )
        else:
            di = item - item.sum() / n
            dr = rest - rest.sum() / n
            r = float(np.dot(di, dr)) / float(np.sqrt(np.dot(di, di) * np.dot(dr, dr)))
            builder.add_cell(
                table, row, "corrected_item_total_r", min(1.0, max(-1.0, r)), "estimate"
            )
        if k == 2:
            builder.add_cell(
                table, row, "alpha_if_deleted", None, "estimate", reason=REASON_ONE_ITEM_LEFT
            )
        else:
            a = _alpha(others, n)
            if a is None:
                builder.add_cell(
                    table,
                    row,
                    "alpha_if_deleted",
                    None,
                    "estimate",
                    reason=REASON_ZERO_VARIANCE,
                )
            else:
                builder.add_cell(table, row, "alpha_if_deleted", a, "estimate")
    builder.classify({})
    return builder.build()
