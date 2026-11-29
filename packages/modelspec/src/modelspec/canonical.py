"""엔진의 모형 표에서 이끌어 낸 표준(canonical) 모형 그래프.

유일한 근거는 ``statcore.process.models`` 이다 (엔진은 PROCESS 출력과 대조해 검증되었다).
여기서 모형 구조를 손으로 적지 않는다. ``equations_for(model, k)`` 의 식마다 항 문자열을 읽어

- 조절변수(W, Z)가 없는 단일 항 ``P`` → 인과 경로 ``P → 결과``
- 예측변수 ``P`` 하나와 조절변수 집합 ``S`` 의 곱항 → 조절된 경로 ``S → (P → 결과)``
  (``X*W*Z`` 는 S = {W, Z}: Z 가 W 의 조절을 다시 조절하는 3원 상호작용)
- 조절변수 단독 항 ``W`` 와 조절변수끼리의 곱 ``W*Z`` → 하위 항 (그래프에는 그리지 않음,
  위의 곱항이 있을 때만 나와야 함을 확인한다)

로 바꾼다. 간접 경로는 경로 그래프에서 X 에서 Y 로 가는 (매개변수를 하나 이상 지나는) 모든 경로이며,
순서는 길이 → 매개변수 번호 순이다 (엔진의 ind1, ind2, … 순서와 같음을 테스트로 확인한다).
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from functools import cache

from statcore.process import models as pm

MODERATOR_ROLES = tuple(pm.MODERATORS)  # ("W", "Z")


class EngineStructureError(RuntimeError):
    """엔진 모형 표를 그래프로 바꿀 수 없음 (엔진이 바뀌었을 때만 생김 — 사용자 입력 오류가 아님)."""


@dataclass(frozen=True)
class Moderation:
    """조절된 경로: ``moderators`` → (source → target). term 은 엔진의 곱항 문자열."""

    moderators: tuple[str, ...]  # 정렬된 역할 ("W",) / ("Z",) / ("W", "Z")
    source: str
    target: str
    term: str  # 예: "X*W", "M1*W", "X*W*Z"


@dataclass(frozen=True)
class IndirectPath:
    key: str  # "ind1", …
    roles: tuple[str, ...]  # ("X", "M1", "Y") …
    moderated: bool


@dataclass(frozen=True)
class CanonicalModel:
    model: int
    n_mediators: int
    roles: tuple[str, ...]  # X, M1…Mk, W, Z, Y (있는 것만)
    paths: tuple[tuple[str, str], ...]  # 엔진 식·항 순서
    moderations: tuple[Moderation, ...]  # 엔진 식·항 순서
    indirect: tuple[IndirectPath, ...]
    serial: bool  # M → M 경로가 있으면 True

    @property
    def mediators(self) -> tuple[str, ...]:
        return tuple(r for r in self.roles if r.startswith("M"))

    def path_set(self) -> frozenset[tuple[str, str]]:
        return frozenset(self.paths)

    def moderation_set(self) -> frozenset[tuple[frozenset[str], str, str]]:
        return frozenset((frozenset(m.moderators), m.source, m.target) for m in self.moderations)

    def is_mediator_symmetric(self) -> bool:
        """매개변수 번호를 어떻게 바꿔도 같은 그래프이면 True (병렬 모형 4)."""
        ms = self.mediators
        if len(ms) < 2:
            return True
        ps, mods = self.path_set(), self.moderation_set()
        for a, b in itertools.pairwise(ms):
            sw = {a: b, b: a}

            def f(r: str, sw=sw) -> str:
                return sw.get(r, r)

            if frozenset((f(s), f(t)) for s, t in ps) != ps:
                return False
            if frozenset((frozenset(f(x) for x in mm), f(s), f(t)) for mm, s, t in mods) != mods:
                return False
        return True


def _role_order(role: str) -> tuple[int, int]:
    if role == "X":
        return (0, 0)
    if role.startswith("M"):
        return (1, int(role[1:]))
    return {"W": (2, 0), "Z": (3, 0), "Y": (4, 0)}[role]


def derive(model: int, n_mediators: int) -> CanonicalModel:
    """엔진 식 표 → 표준 그래프. 엔진 표가 이 해석과 맞지 않으면 EngineStructureError."""
    lo, hi = pm.MEDIATOR_COUNT[model]
    if not lo <= n_mediators <= hi:
        raise EngineStructureError(f"모형 {model} 의 매개변수 개수 범위 밖: {n_mediators}")
    eqs = pm.equations_for(model, n_mediators)
    paths: list[tuple[str, str]] = []
    mods: list[Moderation] = []
    roles: set[str] = {"Y"}
    lower: list[tuple[str, frozenset[str]]] = []  # (결과, 조절변수만의 항)
    for outcome, terms in eqs:
        roles.add(outcome)
        for term in terms:
            factors = term.split("*")
            roles.update(factors)
            preds = [f for f in factors if f not in MODERATOR_ROLES]
            ms = tuple(sorted(f for f in factors if f in MODERATOR_ROLES))
            if len(preds) > 1:
                raise EngineStructureError(f"예측변수끼리의 곱항은 해석하지 않음: 모형 {model} {term}")
            if not preds:
                lower.append((outcome, frozenset(ms)))
            elif not ms:
                paths.append((preds[0], outcome))
            else:
                mods.append(Moderation(ms, preds[0], outcome, term))
    # 하위 항 확인: 조절된 경로마다 경로 자체와 조절변수 주효과가 같은 식에 있고,
    # 조절변수만의 항은 그것을 포함하는 곱항이 있을 때만 나온다.
    for m in mods:
        if (m.source, m.target) not in paths:
            raise EngineStructureError(f"조절된 경로의 주효과 없음: 모형 {model} {m.term}")
        for w in m.moderators:
            if (m.target, frozenset((w,))) not in lower:
                raise EngineStructureError(f"조절변수 주효과 없음: 모형 {model} {m.term}")
    for outcome, ms in lower:
        if not any(m.target == outcome and ms <= set(m.moderators) for m in mods):
            raise EngineStructureError(f"곱항 없는 조절변수 항: 모형 {model} {outcome} {sorted(ms)}")
    if len(set(paths)) != len(paths) or len(set(mods)) != len(mods):
        raise EngineStructureError(f"중복 항: 모형 {model}")

    ordered_roles = tuple(sorted(roles, key=_role_order))
    mediators = [r for r in ordered_roles if r.startswith("M")]
    if len(mediators) != n_mediators:
        raise EngineStructureError(f"매개변수 개수 불일치: 모형 {model}")
    succ: dict[str, list[str]] = {}
    for s, t in paths:
        succ.setdefault(s, []).append(t)
    chains: list[tuple[str, ...]] = []

    def walk(node: str, acc: tuple[str, ...]) -> None:
        for nxt in succ.get(node, []):
            if nxt in acc:
                raise EngineStructureError(f"순환 경로: 모형 {model}")
            if nxt == "Y":
                if len(acc) > 1:
                    chains.append(acc + ("Y",))
            else:
                walk(nxt, acc + (nxt,))

    walk("X", ("X",))
    chains.sort(key=lambda ch: (len(ch), [_role_order(r) for r in ch]))
    mod_pairs = {(m.source, m.target) for m in mods}
    indirect = tuple(
        IndirectPath(f"ind{i}", ch, any(seg in mod_pairs for seg in itertools.pairwise(ch)))
        for i, ch in enumerate(chains, start=1)
    )
    serial = any(s.startswith("M") and t.startswith("M") for s, t in paths)
    return CanonicalModel(model, n_mediators, ordered_roles, tuple(paths), tuple(mods), indirect, serial)


@cache
def canonical_models() -> tuple[CanonicalModel, ...]:
    """지원하는 모든 (모형, 매개변수 개수) 의 표준 그래프 (모형 번호 → 매개변수 개수 순)."""
    out = []
    for model in pm.SUPPORTED_MODELS:
        lo, hi = pm.MEDIATOR_COUNT[model]
        for k in range(lo, hi + 1):
            out.append(derive(model, k))
    return tuple(out)


def canonical(model: int, n_mediators: int) -> CanonicalModel:
    for c in canonical_models():
        if c.model == model and c.n_mediators == n_mediators:
            return c
    raise KeyError((model, n_mediators))


def mediator_range(model: int) -> tuple[int, int]:
    return tuple(pm.MEDIATOR_COUNT[model])


MAX_MEDIATORS = max(hi for _lo, hi in pm.MEDIATOR_COUNT.values())


def structure_table() -> list[dict]:
    """모형별 구조 요약 (보고·문서용): 경로, 조절된 경로, 매개변수 개수 범위, 병렬/직렬."""
    rows = []
    for model, group in itertools.groupby(canonical_models(), key=lambda c: c.model):
        group = list(group)
        c = group[min(1, len(group) - 1)]  # 매개변수 개수가 바뀌는 모형(4)은 2개짜리를 예로 든다
        hi = mediator_range(model)[1]
        kind = "serial" if c.serial else "parallel" if hi > 1 else "simple" if hi == 1 else "none"
        rows.append(
            {
                "model": model,
                "n_mediators": mediator_range(model),
                "paths": [f"{s}→{t}" for s, t in c.paths],
                "moderations": ["×".join(m.moderators) + f"→({m.source}→{m.target})" for m in c.moderations],
                "kind": kind,
                "example_mediators": c.n_mediators,
            }
        )
    return rows
