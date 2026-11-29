"""PROCESS 부트스트랩 — 준비된 설계행렬의 행 재추출과 일괄(batch) 재추정.

규칙
- 난수: ``np.random.Generator(np.random.PCG64(seed))``. 재표본 k 는 ``rng.integers(0, n, size=n)``
  한 번 호출이다 (재표본마다 한 번, 순서대로). 일괄 크기·스레드 수와 무관한 난수열이다.
- 중심화·조절변수 값은 원표본에서 한 번 정한 그대로 쓴다: ``prepare`` 로 만든 행렬의 행을 재추출한다.
- 재표본마다 모든 식을 같은 행으로 다시 추정한다. 재추출 행렬 대신 행별 뽑힌 횟수 w 로
  교차곱 ``Σ w·x·xᵀ`` 를 만들고(재표본마다 같은 모양의 행렬곱이므로 일괄 크기와 무관하게
  비트 단위로 같은 값), 쌓은 정규방정식을 ``np.linalg.solve`` 로 푼다.
- 추정할 수 없는 재표본(예: 다범주 W 의 한 집단이 빠지거나 한 사례만 남음, 설계행렬 계수 부족)은
  식마다 중심화·표준화한 교차곱(상관행렬)의 최소 고유값 < ``SINGULAR_TOL`` 또는 분산 0 인 열로
  판정해 버리고 난수열의 다음 재표본을 쓴다. 버린 수(redraws) > 0.1·boot 이면 ``BootstrapUnstable``.
- 백분위 신뢰구간: 오름차순 s[1..B], α = 1 − conf/100,
  LLCI = s[max(1, ⌊B·α/2⌋)], ULCI = s[min(B, ⌊B·(1 − α/2)⌋ + 1)] (정수·유리수 연산).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction

import numpy as np

from statcore.process import models as pm
from statcore.regression import SINGULAR_TOL

# 한 번에 처리하는 재표본 수 (결과에 영향 없음: 테스트에서 1, 7, 5000 으로 바꿔 확인)
_BATCH = 500

# 버린 재표본이 boot 의 이 비율을 넘으면 불안정
REDRAW_LIMIT = Fraction(1, 10)


class BootstrapUnstable(Exception):
    """버린 재표본이 한도를 넘음. at_draw = 한도를 넘긴 재표본이 난수열에서 몇 번째인지 (1부터)."""

    def __init__(self, boot: int, max_redraws: int, at_draw: int, accepted: int) -> None:
        super().__init__(f"redraws > {max_redraws} (boot {boot})")
        self.detail = {"boot": boot, "max_redraws": max_redraws, "at_draw": at_draw,
                       "accepted_before": accepted}


@dataclass(frozen=True)
class BootQuantity:
    table: str  # 결과 표 id (indirect_boot …)
    row: tuple[str, ...]


@dataclass(frozen=True)
class BootOutcome:
    quantities: tuple[BootQuantity, ...]
    estimates: np.ndarray  # (boot, 수량 수) — 받아들인 재표본 순서
    redraws: int


def percentile_ranks(boot: int, conf: float) -> tuple[int, int]:
    """(k_lo, k_hi): 1부터 센 순서통계량 번호. conf 는 십진 표기 그대로 유리수로 계산한다."""
    alpha_half = (100 - Fraction(repr(float(conf)))) / 200
    k_lo = max(1, math.floor(boot * alpha_half))
    k_hi = min(boot, math.floor(boot * (1 - alpha_half)) + 1)
    return k_lo, k_hi


def summarize(values: np.ndarray, k_lo: int, k_hi: int) -> tuple[float, float, float]:
    """(BootSE (ddof=1), LLCI, ULCI)."""
    v = np.ascontiguousarray(values)
    s = np.sort(v)
    return float(np.std(v, ddof=1)), float(s[k_lo - 1]), float(s[k_hi - 1])


def _equation_index(eq: pm.EquationSpec) -> tuple[list[int], int]:
    """교차곱 행렬(0 = 상수, j + 1 = 행렬 열 j)에서 식의 설계 열 위치와 결과 열 위치."""
    return [0] + [c + 1 for c in eq.cols], eq.outcome_col + 1


def _estimable(a: np.ndarray, n: int, ref_ss: np.ndarray) -> np.ndarray:
    """a: (m, k+1, k+1) 교차곱 (상수 포함). 추정 가능하면 True 인 (m,) 배열.

    예측 열을 재표본 안에서 중심화한 교차곱 C 의 대각(제곱합)이 원표본 제곱합의 SINGULAR_TOL 배
    이하이면 상수 열, 아니면 상관행렬 C/√(d dᵀ) 의 최소 고유값 < SINGULAR_TOL 이면 계수 부족.
    """
    s = a[:, 0, 1:]
    c = a[:, 1:, 1:] - s[:, :, None] * s[:, None, :] / n
    d = np.diagonal(c, axis1=1, axis2=2)
    ok = np.all(d > SINGULAR_TOL * ref_ss, axis=1)
    safe = np.where(ok[:, None], d, 1.0)
    r = c / np.sqrt(safe[:, :, None] * safe[:, None, :])
    r = np.where(ok[:, None, None], r, np.eye(r.shape[1]))
    return ok & (np.linalg.eigvalsh(r)[:, 0] >= SINGULAR_TOL)


def _batch_values(coefs: list[np.ndarray], spec: pm.Spec, plan: list, sd_cols: tuple | None,
                  cross: np.ndarray, n: int) -> np.ndarray:
    """받아들인 재표본들의 계수(식마다 (m, k+1))에서 수량 (m, Q)."""

    def dot(c, g):
        # 행마다 같은 순서의 원소별 연산 (BLAS 행렬·벡터 곱은 행 수에 따라 합산 순서가 달라질 수 있음)
        v = c[:, 0] * g[0]
        for j in range(1, g.shape[0]):
            v = v + c[:, j] * g[j]
        return v

    def chain(roles, coords):
        v = np.ones(coefs[0].shape[0])
        for i, g in pm._chain(spec, roles, coords):
            v = v * dot(coefs[i], g)
        return v

    ind: dict[tuple[str, ...], np.ndarray] = {}
    for path in spec.paths:
        for pt in pm.path_points(spec, path):
            ind[(path.key,) + pt.keys] = chain(path.roles, dict(pt.coords))
    if spec.model in (4, 6) and len(spec.paths) > 1:
        total = np.zeros(coefs[0].shape[0])
        for p in spec.paths:
            total = total + ind[(p.key,)]
        ind[("total",)] = total
    index: dict[tuple[str, ...], np.ndarray] = {}
    for key, row, hi, lo in spec.index_plan:
        roles = next(p.roles for p in spec.paths if p.key == key)
        index[(key,) + row] = chain(roles, dict(hi)) - chain(roles, dict(lo))
    if sd_cols is not None:
        def sd(j):
            ss = cross[:, j + 1, j + 1] - cross[:, 0, j + 1] ** 2 / n
            return np.sqrt(ss / (n - 1))
        ratio = sd(sd_cols[0]) / sd(sd_cols[1])
    out = []
    for kind, key in plan:
        if kind == "indirect":
            out.append(ind[key])
        elif kind == "index":
            out.append(index[key])
        elif kind == "contrast":
            out.append(ind[(key[0],)] - ind[(key[1],)])
        else:  # standardized
            out.append(ind[key] * ratio)
    return np.column_stack(out)


def run_bootstrap(
    matrix: np.ndarray,
    spec: pm.Spec,
    *,
    boot: int,
    seed: int,
    stand: bool,
    contrast_pairs: list[tuple[str, str]],
    progress: Callable[[int, int], object] | None = None,
) -> BootOutcome:
    """boot 개의 추정 가능한 재표본에서 간접효과·지수·대비·표준화 간접효과."""
    n, p = matrix.shape
    full = np.column_stack([np.ones(n), matrix])
    k = p + 1
    products = np.ascontiguousarray((full[:, :, None] * full[:, None, :]).reshape(n, k * k))
    centered = matrix - matrix.sum(axis=0) / n
    ref_ss = np.concatenate([[0.0], np.einsum("ij,ij->j", centered, centered)])
    eq_index = [_equation_index(eq) for eq in spec.equations]

    # 수량 목록 (점추정 표와 같은 행 키)
    point = pm.indirect_effects([np.zeros(len(eq.cols) + 1) for eq in spec.equations], spec)
    plan: list[tuple[str, tuple]] = []
    quantities: list[BootQuantity] = []
    for key in point["indirect"]:
        plan.append(("indirect", key))
        quantities.append(BootQuantity("indirect_boot", key))
    for key in point["index"]:
        plan.append(("index", key))
        quantities.append(BootQuantity("index_modmed_boot", key))
    for i, pair in enumerate(contrast_pairs, 1):
        plan.append(("contrast", pair))
        quantities.append(BootQuantity("contrasts_boot", (f"c{i}",)))
    sd_cols = None
    if stand:
        y_eq = spec.equation("Y")
        sd_cols = (y_eq.cols[0], y_eq.outcome_col)
        for key in point["indirect"]:
            plan.append(("standardized", key))
            quantities.append(BootQuantity("standardized_boot", ("indirect",) + key))

    rng = np.random.Generator(np.random.PCG64(seed))
    blocks: list[np.ndarray] = []
    done = redraws = draws = 0
    reported = 0
    max_redraws = math.floor(boot * REDRAW_LIMIT)
    while done < boot:
        m = min(_BATCH, boot - done)
        weights = np.empty((m, n))
        for r in range(m):
            weights[r] = np.bincount(rng.integers(0, n, size=n), minlength=n)
        cross = (weights[:, None, :] @ products)[:, 0, :].reshape(m, k, k)
        ok = np.ones(m, dtype=bool)
        for cols, _out in eq_index:
            ok &= _estimable(cross[:, cols][:, :, cols], n, ref_ss[cols[1:]])
        bad = np.flatnonzero(~ok)
        if redraws + bad.shape[0] > max_redraws:
            # 일괄 크기와 무관하게: 한도를 넘긴 바로 그 재표본의 위치로 보고한다
            j = int(bad[max_redraws - redraws])
            raise BootstrapUnstable(boot, max_redraws, draws + j + 1, done + int(ok[:j].sum()))
        redraws += int(bad.shape[0])
        draws += m
        if ok.any():
            good = cross[ok]
            coefs = []
            for cols, out in eq_index:
                a = good[:, cols][:, :, cols]
                c = good[:, cols, out]
                coefs.append(np.linalg.solve(a, c[:, :, None])[:, :, 0])
            blocks.append(_batch_values(coefs, spec, plan, sd_cols, good, n))
            done += int(ok.sum())
        if progress is not None and done * 100 // boot > reported:
            reported = done * 100 // boot
            progress(done, boot)
    estimates = np.concatenate(blocks, axis=0)
    return BootOutcome(tuple(quantities), estimates, redraws)
