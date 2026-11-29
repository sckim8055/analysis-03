"""PROCESS 모형 표와 설계(design) 준비 — 결과 형식과 무관한 순수 계산.

역할(role) 이름
- ``X`` 초점 예측변수, ``Y`` 결과변수, ``M1``…``Mk`` 매개변수, ``W``·``Z`` 조절변수,
  공변량은 ``C`` (요인 ``("C", i)``).
- 요인(factor) = ``(역할, j)``. ``j`` 는 다범주 W(mcw=1)의 더미 번호(0부터), 그 밖에는 0.
  예측 열 하나는 요인들의 곱이다: ``(("X", 0), ("W", 1))`` = X × W2 더미.

모형 표(모든 식에 상수항, 모든 식의 끝에 공변량)는 ``MODEL_EQUATIONS`` 에 항 문자열로 둔다.
항의 순서가 PROCESS 4.3.1 출력의 계수 순서이며, 곱항 번호 Int_1, Int_2 … 도 이 순서로 매긴다.

``prepare`` 는 원자료에서 중심화·더미·곱항 열을 만든 행렬과 ``Spec`` 을 돌려주고,
``estimate(matrix, spec)`` 는 그 행렬(또는 행을 재추출한 행렬)에서 점추정값만 계산한다
(부트스트랩용: 결과 빌더 없음, 조절변수 값은 원자료에서 정한 값을 그대로 쓴다).
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

import numpy as np

Factor = tuple[str, int]
Coords = dict  # {요인: 값} — 조절변수(W 더미, Z) 의 값

# 매개변수가 여럿인 모형 4 는 _equations_for 에서 만든다.
MODEL_EQUATIONS: dict[int, tuple[tuple[str, tuple[str, ...]], ...]] = {
    1: (("Y", ("X", "W", "X*W")),),
    2: (("Y", ("X", "W", "X*W", "Z", "X*Z")),),
    3: (("Y", ("X", "W", "X*W", "Z", "X*Z", "W*Z", "X*W*Z")),),
    5: (("M1", ("X",)), ("Y", ("X", "M1", "W", "X*W"))),
    6: (("M1", ("X",)), ("M2", ("X", "M1")), ("Y", ("X", "M1", "M2"))),
    7: (("M1", ("X", "W", "X*W")), ("Y", ("X", "M1"))),
    8: (("M1", ("X", "W", "X*W")), ("Y", ("X", "M1", "W", "X*W"))),
    14: (("M1", ("X",)), ("Y", ("X", "M1", "W", "M1*W"))),
    15: (("M1", ("X",)), ("Y", ("X", "M1", "W", "X*W", "M1*W"))),
    58: (("M1", ("X", "W", "X*W")), ("Y", ("X", "M1", "W", "M1*W"))),
    59: (("M1", ("X", "W", "X*W")), ("Y", ("X", "M1", "W", "X*W", "M1*W"))),
    83: (("M1", ("X", "W", "X*W")), ("M2", ("X", "M1")), ("Y", ("X", "M1", "M2"))),
    85: (
        ("M1", ("X", "W", "X*W")),
        ("M2", ("X", "M1", "W", "X*W")),
        ("Y", ("X", "M1", "M2", "W", "X*W")),
    ),
    92: (
        ("M1", ("X", "W", "X*W")),
        ("M2", ("X", "M1", "W", "X*W", "M1*W")),
        ("Y", ("X", "M1", "M2", "W", "X*W", "M1*W", "M2*W")),
    ),
}
SUPPORTED_MODELS = (1, 2, 3, 4, 5, 6, 7, 8, 14, 15, 58, 59, 83, 85, 92)

# 매개변수 개수: (최소, 최대)
MEDIATOR_COUNT = {
    1: (0, 0), 2: (0, 0), 3: (0, 0), 4: (1, 10), 5: (1, 1), 6: (2, 2), 7: (1, 1), 8: (1, 1),
    14: (1, 1), 15: (1, 1), 58: (1, 1), 59: (1, 1), 83: (2, 2), 85: (2, 2), 92: (2, 2),
}
W_MODELS = frozenset(SUPPORTED_MODELS) - {4, 6}
Z_MODELS = frozenset({2, 3})
# 간접효과가 W 에 대해 선형인 모형 (연속형 W 에서도 조절된 매개 지수를 계산)
LINEAR_INDEX_MODELS = frozenset({7, 8, 14, 15, 83, 85})
# 매개 모형 (간접효과가 있음)
MEDIATION_MODELS = frozenset(SUPPORTED_MODELS) - {1, 2, 3}

MODERATORS = ("W", "Z")


def equations_for(model: int, n_mediators: int) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """모형의 (결과 역할, 항 문자열들) 목록. 모형 4 는 매개변수 개수에 맞춰 만든다."""
    if model == 4:
        ms = tuple(f"M{i}" for i in range(1, n_mediators + 1))
        return tuple((mm, ("X",)) for mm in ms) + (("Y", ("X",) + ms),)
    return MODEL_EQUATIONS[model]


def is_dichotomous(values: np.ndarray) -> bool:
    return np.unique(values).shape[0] == 2


def percentile_lower(values: np.ndarray, q: int) -> float:
    """누적 비율이 q/100 이상이 되는 가장 작은 관측값 (정렬 후 ceil(n·q/100) 번째).

    정의는 PROCESS 와 같은지 확인되지 않았다 (골든 자료에서는 흔한 정의들이 모두 같은 값).
    """
    x = np.sort(values)
    n = x.shape[0]
    k = -(-n * q // 100)  # 정수 연산 ceil(n·q/100)
    return float(x[max(k, 1) - 1])


def code_key(value: float) -> str:
    """범주 코드를 행 이름 조각으로 (정수면 '2', 아니면 '.' → '_', 예: '1_5')."""
    if float(value).is_integer():
        return str(int(value))
    return repr(float(value)).replace(".", "_")


# ---------------------------------------------------------------------------
# 사양 자료형
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EquationSpec:
    """식 하나: outcome ~ 상수 + cols. ``factors[i]`` 는 i 번째 예측 열의 요인 곱."""

    outcome: str  # 결과 역할 ("M1", "M2", "Y")
    outcome_col: int  # 행렬에서 결과변수 열
    cols: tuple[int, ...]  # 행렬에서 예측 열 (항 순서, 공변량은 끝)
    labels: tuple[str, ...]  # 계수 행 이름 (변수 이름, W1…, Int_k)
    factors: tuple[tuple[Factor, ...], ...]
    terms: tuple[str, ...]  # 열마다 항 문자열 ("X", "X*W", "C" …)
    products: tuple[tuple[str, tuple[str, ...]], ...]  # (Int_k, 변수 이름들)
    # 상호작용 검정: (PROCESS 라벨, 빼는 예측 열 위치들)
    interaction_sets: tuple[tuple[str, tuple[int, ...]], ...]


@dataclass(frozen=True)
class Point:
    """조절변수 값 조합 하나 (조건부 효과 표의 행)."""

    keys: tuple[str, ...]  # 행 이름 조각 ("w=-1sd", "z=1" …)
    values: tuple[tuple[str, float], ...]  # (역할, 표시 값) — 표의 첫 열들
    coords: tuple[tuple[Factor, float], ...]  # 요인 값 (기울기 계산용)


@dataclass(frozen=True)
class PathSpec:
    key: str  # "ind1", "ind2", …
    roles: tuple[str, ...]  # ("X", "M1", "Y") …
    moderated: bool


@dataclass(frozen=True)
class Spec:
    model: int
    roles: tuple[tuple[str, str], ...]  # (역할, 변수 이름)
    covariates: tuple[str, ...]
    column_names: tuple[str, ...]
    equations: tuple[EquationSpec, ...]
    total_equation: EquationSpec | None
    w_points: tuple[Point, ...]  # W 값 (W 없으면 빈 키 점 하나)
    points: tuple[Point, ...]  # W × Z 조합 (Z 없으면 w_points 와 같음)
    z_points: tuple[Point, ...]
    paths: tuple[PathSpec, ...]
    # 조절된 매개 지수: (경로 키, 행 이름 조각들, 높은 쪽 좌표, 낮은 쪽 좌표)
    index_plan: tuple[tuple[str, tuple[str, ...], tuple, tuple], ...]
    w_kind: str | None  # "continuous" | "dichotomous" | "multicategorical" | None
    z_kind: str | None

    def role_name(self, role: str) -> str:
        return dict(self.roles)[role]

    def equation(self, outcome: str) -> EquationSpec:
        for eq in self.equations:
            if eq.outcome == outcome:
                return eq
        raise KeyError(outcome)


class SpecError(ValueError):
    """입력으로 설계를 만들 수 없음 (code, detail 은 결과 오류 메시지로 쓴다)."""

    def __init__(self, code: str, detail: dict) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


# ---------------------------------------------------------------------------
# 기울기와 점추정
# ---------------------------------------------------------------------------


def gradient(eq: EquationSpec, predictor: str, coords: Coords) -> np.ndarray:
    """coords 에서 predictor → eq.outcome 효과 = g·b 가 되는 g (상수항 자리 포함).

    predictor 를 포함한 열마다 나머지 요인(조절변수)의 값을 곱한다.
    """
    g = np.zeros(len(eq.cols) + 1)
    for i, factors in enumerate(eq.factors):
        roles = [f[0] for f in factors]
        if predictor not in roles:
            continue
        val = 1.0
        for f in factors:
            if f[0] == predictor:
                continue
            if f not in coords:
                raise ValueError(f"조절변수가 아닌 요인 {f} 와의 곱: {eq.outcome}")
            val *= coords[f]
        g[i + 1] = val
    return g


def is_moderated(eq: EquationSpec, predictor: str) -> bool:
    """eq 에서 predictor 가 조절변수와의 곱항에 들어 있으면 True."""
    for factors in eq.factors:
        roles = {f[0] for f in factors}
        if predictor in roles and roles & set(MODERATORS):
            return True
    return False


def _chain(spec: Spec, roles: tuple[str, ...], coords: Coords) -> list[tuple[int, np.ndarray]]:
    out = []
    eq_index = {eq.outcome: i for i, eq in enumerate(spec.equations)}
    for a, b in zip(roles[:-1], roles[1:]):
        i = eq_index[b]
        out.append((i, gradient(spec.equations[i], a, coords)))
    return out


def _chain_value(chain, coefs) -> float:
    v = 1.0
    for i, g in chain:
        v *= float(g @ coefs[i])
    return v


def path_points(spec: Spec, path: PathSpec) -> tuple[Point, ...]:
    """경로가 조절되면 W 값들, 아니면 빈 키 점 하나."""
    if path.moderated:
        return spec.w_points
    return (Point((), (), ()),)


def indirect_effects(coefs: list[np.ndarray], spec: Spec) -> dict:
    """계수 벡터들(식 순서)에서 간접효과·총간접효과·대비·조절된 매개 지수 점추정값.

    반환: ``{"indirect": {(경로 키, *행 조각): 값}, "index": {(경로 키, *행 조각): 값}}``.
    모형 4(매개 2개 이상)·6 은 ``("total",)`` 에 경로 합.
    """
    ind: dict[tuple[str, ...], float] = {}
    for path in spec.paths:
        for pt in path_points(spec, path):
            ind[(path.key,) + pt.keys] = _chain_value(_chain(spec, path.roles, dict(pt.coords)), coefs)
    if spec.model in (4, 6) and len(spec.paths) > 1:
        ind[("total",)] = sum(ind[(p.key,)] for p in spec.paths)
    index: dict[tuple[str, ...], float] = {}
    for key, row, hi, lo in spec.index_plan:
        roles = next(p.roles for p in spec.paths if p.key == key)
        index[(key,) + row] = _chain_value(_chain(spec, roles, dict(hi)), coefs) - _chain_value(
            _chain(spec, roles, dict(lo)), coefs
        )
    return {"indirect": ind, "index": index}


def fit_coefficients(matrix: np.ndarray, eq: EquationSpec) -> np.ndarray:
    """최소제곱 계수 (상수항 첫째). 부트스트랩 경로용 — 표준오차 없음."""
    design = np.column_stack([np.ones(matrix.shape[0]), matrix[:, list(eq.cols)]])
    coef, *_ = np.linalg.lstsq(design, matrix[:, eq.outcome_col], rcond=None)
    return coef


def estimate(matrix: np.ndarray, spec: Spec) -> dict:
    """행렬(행 재추출 가능)에서 점추정값: ``{"coef": [식별 계수], "indirect": …, "index": …}``."""
    coefs = [fit_coefficients(matrix, eq) for eq in spec.equations]
    out = indirect_effects(coefs, spec)
    out["coef"] = coefs
    return out


# ---------------------------------------------------------------------------
# 설계 준비
# ---------------------------------------------------------------------------


def _moderator_points(role: str, values: np.ndarray, kind: str, moments: int, prefix: str):
    """연속형/이분형 조절변수의 (행 조각, 값) 목록. values 는 (중심화된) 변수."""
    if kind == "dichotomous":
        return [(f"{prefix}=", v) for v in np.unique(values)]
    if moments:
        n = values.shape[0]
        mean = values.sum() / n
        d = values - mean
        sd = math.sqrt(float(d @ d) / (n - 1))
        lo, hi = float(values.min()), float(values.max())
        return [
            (f"{prefix}=-1sd", max(mean - sd, lo)),
            (f"{prefix}=mean", float(mean)),
            (f"{prefix}=+1sd", min(mean + sd, hi)),
        ]
    return [(f"{prefix}=p{q}", percentile_lower(values, q)) for q in (16, 50, 84)]


def prepare(
    model: int,
    roles: dict[str, str],
    arrays: dict[str, np.ndarray],
    covariates: tuple[str, ...],
    *,
    center: int,
    mcw: int,
    moments: int,
    total: int,
) -> tuple[np.ndarray, Spec, list[str]]:
    """중심화·더미·곱항 열 행렬, Spec, 중심화한 변수 이름 목록 (W, Z, M1, M2, X 순서).

    arrays 는 변수 이름 → 검사된 float64 배열. 문제가 있으면 SpecError.
    """
    n_med = sum(1 for r in roles if r.startswith("M"))
    eq_defs = equations_for(model, n_med)
    raw = {role: arrays[name] for role, name in roles.items()}

    for role in ("Y", "X", *[f"M{i}" for i in range(1, n_med + 1)], "W", "Z"):
        if role in raw and bool(np.all(raw[role] == raw[role][0])):
            raise SpecError("zero_variance", {"variable": roles[role], "role": role})

    in_products = {q for _o, terms in eq_defs for t in terms if "*" in t for q in t.split("*")}
    dich = {role: is_dichotomous(a) for role, a in raw.items()}
    centered_roles = []
    for role in ("W", "Z", "M1", "M2", "X"):
        if role not in in_products or role not in raw:
            continue
        if role == "W" and mcw:
            continue
        if center == 1 or (center == 2 and not dich[role]):
            centered_roles.append(role)
    v = {
        role: (a - a.sum() / a.shape[0] if role in centered_roles else a.copy())
        for role, a in raw.items()
    }

    # 기본 열(요인) — W 는 mcw 면 더미들
    base: dict[Factor, np.ndarray] = {}
    base_names: dict[Factor, str] = {}
    for role, a in v.items():
        if role == "W" and mcw:
            continue
        base[(role, 0)] = a
        base_names[(role, 0)] = roles[role]
    w_levels: np.ndarray | None = None
    if "W" in raw and mcw:
        w_levels = np.unique(raw["W"])
        for j, lev in enumerate(w_levels[1:]):
            base[("W", j)] = (raw["W"] == lev).astype(np.float64)
            base_names[("W", j)] = f"W{j + 1}"
    n_w = len(w_levels) - 1 if w_levels is not None else 1
    for i, name in enumerate(covariates):
        base[("C", i)] = arrays[name]
        base_names[("C", i)] = name

    columns: list[np.ndarray] = []
    column_names: list[str] = []
    col_index: dict[tuple[Factor, ...], int] = {}

    def col_of(factors: tuple[Factor, ...]) -> int:
        if factors not in col_index:
            c = np.ones(next(iter(base.values())).shape[0])
            for f in factors:
                c = c * base[f]
            col_index[factors] = len(columns)
            columns.append(c)
            column_names.append("*".join(base_names[f] for f in factors))
        return col_index[factors]

    def expand(term: str) -> list[tuple[Factor, ...]]:
        opts = []
        for q in term.split("*"):
            opts.append([("W", j) for j in range(n_w)] if q == "W" else [(q, 0)])
        return [tuple(c) for c in itertools.product(*opts)]

    m_label = (lambda r: "M") if n_med == 1 else (lambda r: r)

    def build_eq(outcome: str, terms: tuple[str, ...]) -> EquationSpec:
        out_col = col_of(((outcome, 0),))
        cols, labels, factors, term_of, products, sets = [], [], [], [], [], []
        k = 0
        for t in terms:
            positions = []
            for fs in expand(t):
                positions.append(len(cols))
                cols.append(col_of(fs))
                factors.append(fs)
                term_of.append(t)
                if len(fs) == 1:
                    labels.append(base_names[fs[0]])
                else:
                    k += 1
                    labels.append(f"Int_{k}")
                    products.append((f"Int_{k}", tuple(base_names[f] for f in fs)))
            if "*" in t:
                label = "*".join(m_label(q) if q.startswith("M") else q for q in t.split("*"))
                sets.append((label, tuple(positions)))
        for i in range(len(covariates)):
            cols.append(col_of((("C", i),)))
            labels.append(covariates[i])
            factors.append((("C", i),))
            term_of.append("C")
        if model == 3:
            sets = [s for s in sets if s[0] == "X*W*Z"]
        if model == 2 and len(sets) == 2:
            sets.append(("BOTH", sets[0][1] + sets[1][1]))
        return EquationSpec(
            outcome=outcome,
            outcome_col=out_col,
            cols=tuple(cols),
            labels=tuple(labels),
            factors=tuple(factors),
            terms=tuple(term_of),
            products=tuple(products),
            interaction_sets=tuple(sets),
        )

    equations = tuple(build_eq(o, t) for o, t in eq_defs)
    total_eq = build_eq("Y", ("X",)) if total else None

    # 조절변수 값
    w_kind = z_kind = None
    w_pts: list[Point] = []
    if "W" in raw:
        if mcw:
            w_kind = "multicategorical"
            for g, lev in enumerate(w_levels):
                coords = tuple((("W", j), 1.0 if j == g - 1 else 0.0) for j in range(n_w))
                w_pts.append(Point((f"g={code_key(lev)}",), (("W", float(lev)),), coords))
        else:
            w_kind = "dichotomous" if dich["W"] else "continuous"
            for prefix, val in _moderator_points("W", v["W"], w_kind, moments, "w"):
                key = prefix + code_key(_uncentered(raw["W"], v["W"], val)) if prefix.endswith("=") else prefix
                w_pts.append(Point((key,), (("W", float(val)),), ((("W", 0), float(val)),)))
    else:
        w_pts.append(Point((), (), ()))
    z_pts: list[Point] = []
    if "Z" in raw:
        z_kind = "dichotomous" if dich["Z"] else "continuous"
        for prefix, val in _moderator_points("Z", v["Z"], z_kind, moments, "z"):
            key = prefix + code_key(_uncentered(raw["Z"], v["Z"], val)) if prefix.endswith("=") else prefix
            z_pts.append(Point((key,), (("Z", float(val)),), ((("Z", 0), float(val)),)))
        points = tuple(
            Point(a.keys + b.keys, a.values + b.values, a.coords + b.coords)
            for a in w_pts
            for b in z_pts
        )
    else:
        points = tuple(w_pts)

    # 간접 경로 (모형 6·83·85·92: M1, M2, M1→M2 순서 = PROCESS 의 Ind1, Ind2, Ind3)
    paths: list[PathSpec] = []
    if model in MEDIATION_MODELS:
        chains = [("X", f"M{i}", "Y") for i in range(1, n_med + 1)]
        if model in (6, 83, 85, 92):
            chains.append(("X", "M1", "M2", "Y"))
        eqs = {eq.outcome: eq for eq in equations}
        for i, ch in enumerate(chains, start=1):
            mod = any(is_moderated(eqs[b], a) for a, b in zip(ch[:-1], ch[1:]))
            paths.append(PathSpec(f"ind{i}", ch, mod))

    index_plan = []
    for p in paths:
        if not p.moderated:
            continue
        if w_kind == "continuous":
            if model in LINEAR_INDEX_MODELS:
                index_plan.append((p.key, (), ((("W", 0), 1.0),), ((("W", 0), 0.0),)))
        elif w_kind == "dichotomous":
            index_plan.append((p.key, (), w_pts[1].coords, w_pts[0].coords))
        elif w_kind == "multicategorical":
            for pt in w_pts[1:]:
                index_plan.append((p.key, pt.keys, pt.coords, w_pts[0].coords))

    spec = Spec(
        model=model,
        roles=tuple(roles.items()),
        covariates=tuple(covariates),
        column_names=tuple(column_names),
        equations=equations,
        total_equation=total_eq,
        w_points=tuple(w_pts),
        points=points,
        z_points=tuple(z_pts),
        paths=tuple(paths),
        index_plan=tuple(index_plan),
        w_kind=w_kind,
        z_kind=z_kind,
    )
    matrix = np.column_stack(columns)
    return matrix, spec, [roles[r] for r in centered_roles]


def _uncentered(raw: np.ndarray, centered: np.ndarray, value: float) -> float:
    """이분형 조절변수의 (중심화되었을 수 있는) 값 → 원래 코드."""
    shift = float(raw[0] - centered[0])
    levels = np.unique(raw)
    return float(levels[np.argmin(np.abs(levels - (value + shift)))])
