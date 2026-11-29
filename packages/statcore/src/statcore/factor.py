"""탐색적 요인분석: 주성분 추출 + 베리맥스 회전 (SPSS 22 FACTOR 재현), Harman 단일요인 검정.

SPSS 명령::

    FACTOR /VARIABLES … /PRINT INITIAL KMO EXTRACTION ROTATION /FORMAT SORT
      /CRITERIA MINEIGEN(x) | FACTORS(k) ITERATE(25) /EXTRACTION PC
      /ROTATION VARIMAX /METHOD=CORRELATION.

계산 순서 (efa)
1. R = 문항 Pearson 상관행렬. 고유값 분해, 고유값 내림차순.
   요인 수 k = (고유값 > min_eigenvalue 인 개수) 또는 n_factors.
2. 비회전 적재값 L = V_k·sqrt(Λ_k). 부호 규칙: 각 열의 적재값 합이 양수가 되도록 뒤집는다.
   추출 공통성 = L² 의 행 합, 초기 공통성 = 1.
3. KMO = Σr² / (Σr² + Σa²) (비대각), a_ij = −R⁻¹_ij / sqrt(R⁻¹_ii·R⁻¹_jj).
   Bartlett χ² = −(n − 1 − (2p + 5)/6)·ln|R|, df = p(p−1)/2.
4. 베리맥스 (SPSS 방식): Kaiser 정규화 후 요인 쌍 (i < j) 을 차례로 평면 회전하는 sweep 를
   반복한다. sweep 마다 기준값 V = (p·Σa⁴ − Σ_j(Σ_i a_ij²)²)/p² 를 계산하고
   p·|V_new − V_old| < 1e-5 이면 멈춘다. SPSS 가 출력하는 반복 수 = sweep 수 + 1.
5. 회전 후 열을 회전 적재값 제곱합 내림차순으로 정렬하고 부호 규칙을 다시 적용한다.
6. 성분 변환 행렬 T: 회전 = 비회전·T. L 의 열이 직교(LᵀL = Λ_k)이므로 T = Λ_k⁻¹·Lᵀ·회전.
7. /FORMAT SORT 순서: 회전 적재값 절댓값이 가장 큰 요인으로 묶고 (요인 1 먼저),
   묶음 안에서 그 절댓값 내림차순. 요인이 1개이면 비회전 적재값 절댓값 내림차순.

모든 계산은 float64, 반올림·표시 형식 없음.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping

import numpy as np
from scipy import stats

from statcore._checks import check_variables
from statcore.result import ResultBuilder
from statcore.scores import reverse_code

# 베리맥스 수렴 기준: p·|V_new − V_old| < VARIMAX_EPS
VARIMAX_EPS = 1e-5
# 상관행렬 특이 판정: 최소 고유값 <= SINGULAR_TOL·최대 고유값
SINGULAR_TOL = 1e-12

SUPPORTED_ROTATIONS = ("varimax",)


# ---------------------------------------------------------------------------
# 입력 준비
# ---------------------------------------------------------------------------


def _prepare_items(
    builder: ResultBuilder,
    ctx: dict,
    items: Mapping[str, object],
    reverse: list[str],
    scale_min: float,
    scale_max: float,
) -> dict[str, np.ndarray] | None:
    """공통 검사 + 역문항 뒤집기 (cronbach_alpha 와 같은 규칙). 문제가 있으면 None."""
    arrays = check_variables(builder, ctx, items)
    if arrays is None:
        return None
    p = len(arrays)
    if p < 2:
        builder.fail("too_few_items", {"p": p, "min_p": 2})
        return None
    n = ctx["inputs"]["n"]
    if n <= p:
        # 상관행렬이 정칙이려면 n > p 가 필요하다 (n−1 >= p).
        builder.fail("too_few_cases", {"n": int(n), "p": p, "min_n": p + 1})
        return None

    if reverse:
        unknown = sorted(set(reverse) - set(arrays))
        if unknown:
            builder.fail("unknown_reverse_item", {"items": unknown})
            return None
        if not (
            np.isfinite(scale_min) and np.isfinite(scale_max) and scale_min < scale_max
        ):
            builder.fail(
                "invalid_scale",
                {"scale_min": float(scale_min), "scale_max": float(scale_max)},
            )
            return None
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
                return None
        reverse_set = set(reverse)
        arrays = {
            name: reverse_code(x, scale_min, scale_max) if name in reverse_set else x
            for name, x in arrays.items()
        }

    for name, x in arrays.items():
        if bool(np.all(x == x[0])):
            builder.fail("zero_variance", {"item": name})
            return None
    return arrays


def _correlation(columns: list[np.ndarray], n: int) -> np.ndarray:
    """Pearson 상관행렬 (대각 = 1)."""
    x = np.column_stack(columns)
    d = x - x.sum(axis=0) / n
    cross = d.T @ d
    s = np.sqrt(np.diag(cross))
    r = cross / np.outer(s, s)
    r = (r + r.T) / 2.0
    np.fill_diagonal(r, 1.0)
    return r


def _eigen(r: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """고유값 내림차순과 그 고유벡터 (열)."""
    values, vectors = np.linalg.eigh(r)
    order = np.argsort(-values, kind="stable")
    return values[order], vectors[:, order]


def _sign_by_column_sum(a: np.ndarray) -> np.ndarray:
    """각 열의 합이 양수가 되도록 열 부호를 뒤집는다 (합이 정확히 0 이면 그대로)."""
    signs = np.where(a.sum(axis=0) < 0, -1.0, 1.0)
    return a * signs


# ---------------------------------------------------------------------------
# KMO, Bartlett
# ---------------------------------------------------------------------------


def _kmo_bartlett(r: np.ndarray, n: int, eigenvalues: np.ndarray) -> dict:
    p = r.shape[0]
    inv = np.linalg.inv(r)
    d = np.sqrt(np.diag(inv))
    partial = -inv / np.outer(d, d)
    off = ~np.eye(p, dtype=bool)
    r2 = float(np.sum(r[off] ** 2))
    a2 = float(np.sum(partial[off] ** 2))
    kmo = r2 / (r2 + a2)
    log_det = float(np.sum(np.log(eigenvalues)))
    chi2 = -(n - 1 - (2 * p + 5) / 6.0) * log_det
    df = p * (p - 1) // 2
    p_value = float(stats.chi2.sf(chi2, df))
    return {"kmo": kmo, "chi2": chi2, "df": df, "p": p_value}


# ---------------------------------------------------------------------------
# 베리맥스
# ---------------------------------------------------------------------------


def _varimax_criterion(a: np.ndarray) -> float:
    p = a.shape[0]
    sq = a * a
    return float((p * np.sum(sq * sq) - np.sum(np.sum(sq, axis=0) ** 2)) / (p * p))


def _varimax(loadings: np.ndarray, max_iter: int) -> tuple[np.ndarray, int, bool]:
    """SPSS 방식 베리맥스. (회전 적재값(정규화 해제), sweep 수, 수렴 여부)."""
    p, k = loadings.shape
    h = np.sqrt(np.sum(loadings * loadings, axis=1))
    a = loadings / h[:, None]
    v_old = _varimax_criterion(a)
    sweeps = 0
    converged = False
    while sweeps < max_iter:
        for i in range(k - 1):
            for j in range(i + 1, k):
                x = a[:, i]
                y = a[:, j]
                u = x * x - y * y
                v = 2.0 * x * y
                big_a = float(np.sum(u))
                big_b = float(np.sum(v))
                big_c = float(np.sum(u * u - v * v))
                big_d = 2.0 * float(np.sum(u * v))
                num = big_d - 2.0 * big_a * big_b / p
                den = big_c - (big_a * big_a - big_b * big_b) / p
                phi = np.arctan2(num, den) / 4.0
                c, s = np.cos(phi), np.sin(phi)
                new_x = x * c + y * s
                new_y = -x * s + y * c
                a[:, i] = new_x
                a[:, j] = new_y
        sweeps += 1
        v_new = _varimax_criterion(a)
        if p * abs(v_new - v_old) < VARIMAX_EPS:
            converged = True
            break
        v_old = v_new
    return a * h[:, None], sweeps, converged


# ---------------------------------------------------------------------------
# 정렬 (/FORMAT SORT)
# ---------------------------------------------------------------------------


def _sort_order(loadings: np.ndarray) -> list[int]:
    """/FORMAT SORT 행 순서 (원래 행 번호 목록).

    가장 큰 절댓값 적재값의 요인으로 묶고(요인 1 먼저) 묶음 안에서 그 절댓값 내림차순.
    동률은 입력 순서를 유지한다. 요인이 1개이면 절댓값 내림차순과 같다.
    """
    absl = np.abs(loadings)
    group = np.argmax(absl, axis=1)
    key = absl[np.arange(loadings.shape[0]), group]
    return sorted(range(loadings.shape[0]), key=lambda r: (int(group[r]), -float(key[r]), r))


# ---------------------------------------------------------------------------
# 공개 함수
# ---------------------------------------------------------------------------


def _variance_cells(
    builder: ResultBuilder, table: str, prefix: str, totals: np.ndarray, p: int
) -> None:
    cumulative = 0.0
    for idx, total in enumerate(totals):
        row = [str(idx + 1)]
        pct = float(total) / p * 100.0
        cumulative += pct
        builder.add_cell(table, row, f"{prefix}_total", float(total), "estimate")
        builder.add_cell(table, row, f"{prefix}_percent", pct, "percent")
        builder.add_cell(table, row, f"{prefix}_cumulative_percent", cumulative, "percent")


def efa(
    ctx: dict,
    items: Mapping[str, object],
    *,
    n_factors: int | None = None,
    min_eigenvalue: float = 1.0,
    rotation: str = "varimax",
    max_iter: int = 25,
    reverse: Collection[str] = (),
    scale_min: float = 1,
    scale_max: float = 5,
) -> dict:
    """주성분 추출 + 베리맥스 회전 탐색적 요인분석 (SPSS FACTOR /EXTRACTION PC /ROTATION VARIMAX).

    n_factors 를 주면 그 수만큼 추출하고 (SPSS FACTORS(k)), 없으면 고유값이
    min_eigenvalue 보다 큰 성분 수 (SPSS MINEIGEN(x)).

    표
    - ``kmo_bartlett``: 행 ``kmo`` / ``bartlett``, 열 ``kmo``, ``chi_square``, ``df``, ``p``
    - ``communalities``: 행 문항, 열 ``initial``, ``extraction``
    - ``total_variance``: 행 성분 번호 "1".."p". 열 ``initial_*`` (모든 성분),
      ``extraction_*`` (추출 성분), ``rotation_*`` (회전했을 때). * = total, percent,
      cumulative_percent
    - ``component_matrix``: 행 문항, 열 성분 번호 (비회전 적재값)
    - ``rotated_component_matrix``: 행 문항, 열 성분 번호 (회전 적재값; 열 정렬·부호 규칙 적용)
    - ``transformation_matrix``: 행·열 성분 번호, 회전 = 비회전·T
    - ``rotation``: 행 ``varimax``, 열 ``sweeps``, ``iterations_reported`` (= sweeps + 1)
    - ``sort_order``: 행 문항, 열 ``position`` (/FORMAT SORT 순서, 1부터)
    요인이 1개이면 회전 표들이 없고 info 메시지 ``single_factor_no_rotation``.

    오류 결과 코드: 공통 입력 검사 코드, ``too_few_items`` (p < 2), ``too_few_cases`` (n <= p),
    ``unknown_reverse_item``, ``invalid_scale``, ``out_of_range``, ``zero_variance`` (문항 이름),
    ``singular_correlation``, ``invalid_n_factors``, ``invalid_min_eigenvalue``,
    ``invalid_max_iter``, ``unsupported_rotation``, ``no_factors_extracted``,
    ``rotation_not_converged`` (warning 메시지와 함께).
    """
    if isinstance(reverse, str):
        reverse = (reverse,)
    reverse_list = list(reverse)
    builder = ResultBuilder(
        "factor.pca",
        ctx["engine"],
        ctx["inputs"],
        options={
            "extraction": "pc",
            "matrix": "correlation",
            "rotation": rotation if isinstance(rotation, str) else str(rotation),
            "n_factors": n_factors if isinstance(n_factors, int) else None,
            "min_eigenvalue": float(min_eigenvalue)
            if isinstance(min_eigenvalue, (int, float)) and np.isfinite(min_eigenvalue)
            else None,
            "max_iter": max_iter if isinstance(max_iter, int) else None,
            "varimax_eps": VARIMAX_EPS,
            "kaiser_normalization": True,
            "reverse": reverse_list,
            "scale_min": scale_min,
            "scale_max": scale_max,
        },
    )
    if rotation not in SUPPORTED_ROTATIONS:
        builder.fail(
            "unsupported_rotation",
            {"rotation": str(rotation), "supported": list(SUPPORTED_ROTATIONS)},
        )
        return builder.build()
    if not isinstance(max_iter, int) or isinstance(max_iter, bool) or max_iter < 1:
        builder.fail("invalid_max_iter", {"max_iter": str(max_iter)})
        return builder.build()
    if n_factors is None and not (
        isinstance(min_eigenvalue, (int, float))
        and not isinstance(min_eigenvalue, bool)
        and np.isfinite(min_eigenvalue)
    ):
        builder.fail("invalid_min_eigenvalue", {"min_eigenvalue": str(min_eigenvalue)})
        return builder.build()

    arrays = _prepare_items(builder, ctx, items, reverse_list, scale_min, scale_max)
    if arrays is None:
        return builder.build()
    names = list(arrays)
    p = len(names)
    n = ctx["inputs"]["n"]

    if n_factors is not None and (
        not isinstance(n_factors, (int, np.integer))
        or isinstance(n_factors, bool)
        or not 1 <= n_factors <= p
    ):
        builder.fail("invalid_n_factors", {"n_factors": str(n_factors), "p": p})
        return builder.build()

    r = _correlation([arrays[name] for name in names], n)
    eigenvalues, vectors = _eigen(r)
    if not eigenvalues[-1] > SINGULAR_TOL * eigenvalues[0]:
        builder.fail(
            "singular_correlation",
            {"min_eigenvalue": float(eigenvalues[-1]), "max_eigenvalue": float(eigenvalues[0])},
        )
        return builder.build()

    if n_factors is not None:
        k = int(n_factors)
    else:
        k = int(np.sum(eigenvalues > min_eigenvalue))
        if k == 0:
            builder.fail(
                "no_factors_extracted",
                {
                    "min_eigenvalue": float(min_eigenvalue),
                    "largest_eigenvalue": float(eigenvalues[0]),
                },
            )
            return builder.build()

    loadings = _sign_by_column_sum(vectors[:, :k] * np.sqrt(eigenvalues[:k]))
    communality = np.sum(loadings * loadings, axis=1)
    extraction_ss = np.sum(loadings * loadings, axis=0)

    rotated = None
    if k > 1:
        rotated_raw, sweeps, converged = _varimax(loadings, max_iter)
        if not converged:
            builder.add_message(
                "warning", "rotation_not_converged", {"max_iter": max_iter, "sweeps": sweeps}
            )
            builder.fail("rotation_not_converged", {"max_iter": max_iter, "sweeps": sweeps})
            return builder.build()
        ss = np.sum(rotated_raw * rotated_raw, axis=0)
        col_order = np.argsort(-ss, kind="stable")
        rotated = _sign_by_column_sum(rotated_raw[:, col_order])
        rotation_ss = np.sum(rotated * rotated, axis=0)
        transform = (loadings.T @ rotated) / extraction_ss[:, None]

    kb = _kmo_bartlett(r, n, eigenvalues)

    # --- 표 ---
    builder.set_spss_table("kmo_bartlett", "KMO 및 Bartlett의 검정")
    builder.add_cell("kmo_bartlett", ["kmo"], "kmo", kb["kmo"], "estimate")
    builder.add_cell(
        "kmo_bartlett", ["bartlett"], "chi_square", kb["chi2"], "statistic", p_ref="p"
    )
    builder.add_cell("kmo_bartlett", ["bartlett"], "df", kb["df"], "df")
    builder.add_cell("kmo_bartlett", ["bartlett"], "p", kb["p"], "p")

    builder.set_spss_table("communalities", "공통성")
    for idx, name in enumerate(names):
        builder.add_cell("communalities", [name], "initial", 1.0, "estimate")
        builder.add_cell("communalities", [name], "extraction", communality[idx], "estimate")

    table = "total_variance"
    builder.set_spss_table(table, "설명된 총 분산")
    _variance_cells(builder, table, "initial", eigenvalues, p)
    _variance_cells(builder, table, "extraction", extraction_ss, p)
    if rotated is not None:
        _variance_cells(builder, table, "rotation", rotation_ss, p)

    builder.set_spss_table("component_matrix", "성분 행렬")
    for idx, name in enumerate(names):
        for f in range(k):
            builder.add_cell(
                "component_matrix", [name], str(f + 1), loadings[idx, f], "estimate"
            )

    if rotated is not None:
        builder.set_spss_table("rotated_component_matrix", "회전 성분 행렬")
        for idx, name in enumerate(names):
            for f in range(k):
                builder.add_cell(
                    "rotated_component_matrix", [name], str(f + 1), rotated[idx, f], "estimate"
                )
        builder.set_spss_table("transformation_matrix", "성분 변환 행렬")
        for a in range(k):
            for b in range(k):
                builder.add_cell(
                    "transformation_matrix", [str(a + 1)], str(b + 1), transform[a, b], "estimate"
                )
        builder.set_spss_table("rotation", None)
        builder.add_cell("rotation", ["varimax"], "sweeps", sweeps, "count")
        builder.add_cell("rotation", ["varimax"], "iterations_reported", sweeps + 1, "count")
        order = _sort_order(rotated)
    else:
        builder.add_message("info", "single_factor_no_rotation", {"n_factors": 1})
        order = _sort_order(loadings)

    builder.set_spss_table("sort_order", None)
    for position, idx in enumerate(order):
        builder.add_cell("sort_order", [names[idx]], "position", position + 1, "other")
    builder.classify(
        {
            "n_factors": int(n_factors) if n_factors is not None else None,
            "min_eigenvalue": float(min_eigenvalue) if n_factors is None else None,
            "max_iter": int(max_iter),
            "rotation": rotation,
            "single_factor": k == 1,
        }
    )
    return builder.build()


def harman_single_factor(
    ctx: dict,
    items: Mapping[str, object],
    threshold: float = 50.0,
    *,
    reverse: Collection[str] = (),
    scale_min: float = 1,
    scale_max: float = 5,
) -> dict:
    """Harman 단일요인 검정: 비회전 주성분 분석의 첫 성분이 설명하는 분산 비율.

    표 ``harman`` (행 ``first_factor``):
    - ``eigenvalue``: 첫 고유값
    - ``percent_of_variance``: 첫 고유값 / p · 100
    - ``n_eigenvalue_above_1``: 고유값 > 1 인 성분 수
    - ``threshold``: 기준 (%)
    - ``below_threshold``: 첫 성분 분산 % < threshold 이면 1, 아니면 0

    오류 결과 코드: efa 의 입력 오류 코드, ``invalid_threshold``.
    """
    if isinstance(reverse, str):
        reverse = (reverse,)
    reverse_list = list(reverse)
    builder = ResultBuilder(
        "factor.harman",
        ctx["engine"],
        ctx["inputs"],
        options={
            "extraction": "pc",
            "matrix": "correlation",
            "rotation": "none",
            "threshold": float(threshold)
            if isinstance(threshold, (int, float)) and np.isfinite(threshold)
            else None,
            "reverse": reverse_list,
            "scale_min": scale_min,
            "scale_max": scale_max,
        },
    )
    if (
        not isinstance(threshold, (int, float))
        or isinstance(threshold, bool)
        or not np.isfinite(threshold)
        or not 0 < threshold <= 100
    ):
        builder.fail("invalid_threshold", {"threshold": str(threshold)})
        return builder.build()
    arrays = _prepare_items(builder, ctx, items, reverse_list, scale_min, scale_max)
    if arrays is None:
        return builder.build()
    names = list(arrays)
    p = len(names)
    n = ctx["inputs"]["n"]
    r = _correlation([arrays[name] for name in names], n)
    eigenvalues, _vectors = _eigen(r)
    if not eigenvalues[-1] > SINGULAR_TOL * eigenvalues[0]:
        builder.fail(
            "singular_correlation",
            {"min_eigenvalue": float(eigenvalues[-1]), "max_eigenvalue": float(eigenvalues[0])},
        )
        return builder.build()
    first = float(eigenvalues[0])
    pct = first / p * 100.0
    table = "harman"
    builder.set_spss_table(table, None)
    row = ["first_factor"]
    builder.add_cell(table, row, "eigenvalue", first, "estimate")
    builder.add_cell(table, row, "percent_of_variance", pct, "percent")
    builder.add_cell(
        table, row, "n_eigenvalue_above_1", int(np.sum(eigenvalues > 1.0)), "count"
    )
    builder.add_cell(table, row, "threshold", float(threshold), "other")
    builder.add_cell(table, row, "below_threshold", 1 if pct < threshold else 0, "other")
    builder.classify({})
    return builder.build()
