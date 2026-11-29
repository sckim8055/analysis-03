"""그린 그래프 → PROCESS 모형 대응과 역할 지정.

``match(graph)`` 의 상태 (``MatchResult.status``)
- ``matched``: 표준 그래프와 정확히 같은 (모형, 역할 지정) 이 하나 → ``model``, ``assignment``
  (역할 → 노드 id), ``arguments`` (``process_model`` 인자: model, y, x, m(순서), w, z, cov)
- ``ambiguous``: 정확히 같은 것이 둘 이상 → ``matches`` 에 모두 (표준 그래프끼리는 생기지 않음을 테스트)
- ``no_match``: 정확히 같은 것이 없음 → ``candidates`` (대칭차가 가장 작은 순) 마다 사용자 용어의
  ``missing`` (그려야 할 간선) / ``extra`` (지워야 할 간선). 가까운 모형을 골라 주지 않는다.
- ``regression``: 매개·조절변수 없이 X(들) → Y 만 → PROCESS 가 아니라 위계적 회귀. ``predictors``
- ``error``: 구조 오류 (``errors``, 코드는 ``graph`` 모듈 문서). X 가 여럿이면 ``multiple_x``
  (``expand_multi_x`` 로 나눈다), Y 가 여럿이면 ``multiple_y`` (``expand_multi_y``).

같은 정도: 경로 간선 집합과 조절 간선 집합(조절변수 집합, 경로)의 대칭차 크기.
후보마다 대칭차가 가장 작은 역할 지정을 보이며, 같으면 경로 간선이 덜 어긋나는 것, 그래도 같으면
그린 순서에 가까운 것을 고른다.
병렬 모형(매개변수 번호를 바꿔도 같은 표준 그래프)의 매개변수는 서로 바꿀 수 있으므로 그린 순서대로,
직렬 모형에서는 그린 M → M 경로가 순서를 정한다 (가능한 번호 매김을 모두 시도).
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field, replace

from modelspec.canonical import CanonicalModel, canonical_models, mediator_range
from modelspec.graph import Graph, ModerationEdge, Node, validate

MAX_CANDIDATES = 5


@dataclass(frozen=True)
class MatchResult:
    status: str
    model: int | None = None
    n_mediators: int | None = None
    assignment: dict | None = None  # 역할 → 노드 id
    arguments: dict | None = None
    predictors: tuple[str, ...] = ()  # regression: 변수 이름 (X 들, 공변량)
    candidates: tuple[dict, ...] = ()
    matches: tuple[dict, ...] = ()
    errors: tuple[dict, ...] = ()
    decisions: tuple[dict, ...] = ()
    options: dict = field(default_factory=lambda: {"cov_scope": "all"})

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "model": self.model,
            "n_mediators": self.n_mediators,
            "assignment": None if self.assignment is None else dict(self.assignment),
            "arguments": None if self.arguments is None else _copy_args(self.arguments),
            "predictors": list(self.predictors),
            "candidates": [dict(c) for c in self.candidates],
            "matches": [dict(m) for m in self.matches],
            "errors": [dict(e) for e in self.errors],
            "decisions": [dict(d) for d in self.decisions],
            "options": dict(self.options),
        }

    @classmethod
    def from_dict(cls, d: dict) -> MatchResult:
        return cls(
            status=d["status"],
            model=d["model"],
            n_mediators=d["n_mediators"],
            assignment=d["assignment"],
            arguments=d["arguments"],
            predictors=tuple(d["predictors"]),
            candidates=tuple(d["candidates"]),
            matches=tuple(d["matches"]),
            errors=tuple(d["errors"]),
            decisions=tuple(d["decisions"]),
            options=dict(d["options"]),
        )


def _copy_args(a: dict) -> dict:
    out = dict(a)
    out["m"] = list(a["m"])
    out["cov"] = list(a["cov"])
    return out


# ---------------------------------------------------------------------------
# 그린 그래프의 간선 집합 (노드 id)
# ---------------------------------------------------------------------------


def _drawn_sets(graph: Graph):
    paths = [(p.source, p.target) for p in graph.paths]
    mods = [(m.moderators(), m.source, m.target) for m in graph.moderations]
    return paths, mods


def _placeholder(role: str) -> str:
    return f"<{role}>"


def _map_canonical(c: CanonicalModel, amap: dict[str, str]):
    """표준 그래프 간선을 노드 id 로 (amap: 역할 → 노드 id 또는 자리표시)."""
    paths = [(amap[s], amap[t]) for s, t in c.paths]
    mods = [(frozenset(amap[w] for w in m.moderators), amap[m.source], amap[m.target]) for m in c.moderations]
    return paths, mods


def _mediator_maps(c: CanonicalModel, drawn_m: list[str]):
    """표준 매개변수 자리 M1…Mk → 그린 M 노드 (없으면 자리표시). 단사."""
    k = c.n_mediators
    slots = list(c.mediators)
    if k == 0:
        yield {}
        return
    if c.is_mediator_symmetric() and len(drawn_m) == k:
        yield dict(zip(slots, drawn_m))
        return
    pool = list(drawn_m) + [None] * k
    seen = set()
    for perm in itertools.permutations(range(len(pool)), k):
        choice = tuple(pool[i] for i in perm)
        if choice in seen:
            continue
        seen.add(choice)
        yield {s: (v if v is not None else _placeholder(s)) for s, v in zip(slots, choice)}


def _role_options(c: CanonicalModel, graph: Graph) -> dict[str, str]:
    amap = {}
    for r in ("X", "Y", "W", "Z"):
        if r in c.roles:
            nodes = graph.by_role(r)
            amap[r] = nodes[0].id if nodes else _placeholder(r)
    return amap


def _candidate_ks(model: int, n_drawn: int) -> list[int]:
    lo, hi = mediator_range(model)
    if lo == hi:
        return [lo]
    return [min(max(n_drawn, lo), hi)]


def _describe_path(graph: Graph, s: str, t: str) -> dict:
    return {"kind": "path", "source": s, "target": t, "text": f"{_disp(graph, s)} → {_disp(graph, t)}"}


def _describe_mod(graph: Graph, ms: frozenset[str], s: str, t: str) -> dict:
    order = sorted(ms, key=lambda i: (_role_of(graph, i), i))
    return {
        "kind": "moderation",
        "moderators": order,
        "source": s,
        "target": t,
        "text": " × ".join(_disp(graph, m) for m in order) + f" → ({_disp(graph, s)} → {_disp(graph, t)})",
    }


def _role_of(graph: Graph, node_id: str) -> str:
    if node_id.startswith("<"):
        return node_id[1:-1]
    return graph.node(node_id).role


def _disp(graph: Graph, node_id: str) -> str:
    if node_id.startswith("<"):
        return f"{node_id[1:-1]}(새 노드)"
    return graph.node(node_id).display()


def _compare(c: CanonicalModel, graph: Graph, amap: dict[str, str]):
    dp, dm = _drawn_sets(graph)
    cp, cm = _map_canonical(c, amap)
    dps, dms, cps, cms = set(dp), set(dm), set(cp), set(cm)
    missing = [_describe_path(graph, s, t) for s, t in cp if (s, t) not in dps]
    missing += [_describe_mod(graph, ms, s, t) for ms, s, t in cm if (ms, s, t) not in dms]
    extra = [_describe_path(graph, s, t) for s, t in dp if (s, t) not in cps]
    extra += [_describe_mod(graph, ms, s, t) for ms, s, t in dm if (ms, s, t) not in cms]
    return missing, extra


def _arguments(c: CanonicalModel, graph: Graph, amap: dict[str, str]) -> dict:
    var = lambda r: graph.node(amap[r]).variable if r in amap else None
    return {
        "model": c.model,
        "y": var("Y"),
        "x": var("X"),
        "m": [var(m) for m in c.mediators],
        "w": var("W"),
        "z": var("Z"),
        "cov": [n.variable for n in graph.by_role("COV")],
    }


def _evaluate(graph: Graph):
    """(정확히 같은 대응들, 후보들) — 후보는 (모형, k) 마다 가장 가까운 역할 지정."""
    drawn_m = [n.id for n in graph.by_role("M")]
    exact: list[dict] = []
    cands: list[dict] = []
    for c in canonical_models():
        if c.n_mediators not in _candidate_ks(c.model, len(drawn_m)):
            continue
        base = _role_options(c, graph)
        best = None
        for mmap in _mediator_maps(c, drawn_m):
            amap = {**base, **mmap}
            missing, extra = _compare(c, graph, amap)
            dist = len(missing) + len(extra)
            # 같은 거리면 인과 경로가 덜 어긋나는 역할 지정을 고른다 (조절 간선보다 경로 구조를 우선)
            rank = (dist, sum(1 for e in missing + extra if e["kind"] == "path"))
            if dist == 0:
                exact.append({"canonical": c, "amap": amap})
            if best is None or rank < best[0]:
                best = (rank, amap, missing, extra)
        (dist, _paths), amap, missing, extra = best
        mapped = set(amap.values())
        cands.append(
            {
                "model": c.model,
                "n_mediators": c.n_mediators,
                "distance": dist,
                "assignment": {r: (v if not v.startswith("<") else None) for r, v in amap.items()},
                "missing_nodes": sorted(r for r, v in amap.items() if v.startswith("<")),
                "extra_nodes": [n.id for n in graph.nodes if n.role != "COV" and n.id not in mapped],
                "missing": missing,
                "extra": extra,
            }
        )
    cands.sort(key=lambda d: (d["distance"], d["model"], d["n_mediators"]))
    return exact, cands


def _nearest(cands: list[dict]) -> tuple[dict, ...]:
    if not cands:
        return ()
    best = cands[0]["distance"]
    tied = [c for c in cands if c["distance"] == best]
    rest = [c for c in cands if c["distance"] != best]
    return tuple(tied + rest[: max(0, MAX_CANDIDATES - len(tied))])


def match(graph: Graph) -> MatchResult:
    """그린 그래프와 정확히 같은 PROCESS 모형을 찾는다 (모듈 문서 참조)."""
    errors = validate(graph)
    common = {"decisions": tuple(graph.decisions), "options": dict(graph.options)}
    if errors:
        return MatchResult("error", errors=tuple(errors), **common)
    xs = graph.by_role("X")
    if not any(n.role in ("M", "W", "Z") for n in graph.nodes):
        # X… → Y 만: PROCESS 가 아니라 위계적 회귀
        preds = tuple(n.variable for n in xs) + tuple(n.variable for n in graph.by_role("COV"))
        return MatchResult("regression", predictors=preds, **common)
    if len(xs) > 1:
        err = {"code": "multiple_x", "detail": {"nodes": [n.id for n in xs], "hint": "expand_multi_x"}}
        return MatchResult("error", errors=(err,), **common)

    exact, cands = _evaluate(graph)
    if len(exact) == 1:
        e = exact[0]
        c = e["canonical"]
        return MatchResult(
            "matched",
            model=c.model,
            n_mediators=c.n_mediators,
            assignment=dict(e["amap"]),
            arguments=_arguments(c, graph, e["amap"]),
            **common,
        )
    if len(exact) > 1:
        ms = tuple(
            {
                "model": e["canonical"].model,
                "n_mediators": e["canonical"].n_mediators,
                "assignment": dict(e["amap"]),
                "arguments": _arguments(e["canonical"], graph, e["amap"]),
            }
            for e in exact
        )
        return MatchResult("ambiguous", matches=ms, **common)
    return MatchResult("no_match", candidates=_nearest(cands), **common)


# ---------------------------------------------------------------------------
# 다중 X / 다중 Y 분리
# ---------------------------------------------------------------------------


def _drop_nodes(graph: Graph, drop: set[str]) -> tuple:
    paths = tuple(p for p in graph.paths if p.source not in drop and p.target not in drop)
    mods = tuple(
        m
        for m in graph.moderations
        if m.source not in drop and m.target not in drop and not (m.moderators() & drop)
    )
    return paths, mods


def expand_multi_x(graph: Graph, others_as_cov: bool = True) -> list[Graph]:
    """X 노드마다 X 하나짜리 그래프. 나머지 X 는 공변량(others_as_cov) 이 되거나 빠진다.

    X 가 하나 이하면 그래프를 그대로 하나 돌려준다. 결정은 ``Graph.decisions`` 에 남는다.
    나머지 X 의 간선(과 그 간선을 가리키는 조절 간선)은 지운다 (공변량은 간선 없이 모든 식에 들어감).
    """
    xs = [n.id for n in graph.nodes if n.role == "X"]
    if len(xs) <= 1:
        return [graph]
    out = []
    for focal in xs:
        others = [x for x in xs if x != focal]
        paths, mods = _drop_nodes(graph, set(others))
        if others_as_cov:
            nodes = tuple(replace(n, role="COV") if n.id in others else n for n in graph.nodes)
        else:
            nodes = tuple(n for n in graph.nodes if n.id not in others)
        decision = {
            "type": "multi_x",
            "focal": focal,
            "others": others,
            "others_as": "cov" if others_as_cov else "dropped",
        }
        out.append(Graph(nodes, paths, mods, dict(graph.options), tuple(graph.decisions) + (decision,)))
    return out


def expand_multi_y(graph: Graph) -> list[Graph]:
    """Y 노드마다 Y 하나짜리 그래프. 나머지 Y 와 그리로 들어가는 간선은 빠진다 (결정 기록)."""
    ys = [n.id for n in graph.nodes if n.role == "Y"]
    if len(ys) <= 1:
        return [graph]
    out = []
    for focal in ys:
        others = [y for y in ys if y != focal]
        paths, mods = _drop_nodes(graph, set(others))
        nodes = tuple(n for n in graph.nodes if n.id not in others)
        decision = {"type": "multi_y", "focal": focal, "others": others, "others_as": "dropped"}
        out.append(Graph(nodes, paths, mods, dict(graph.options), tuple(graph.decisions) + (decision,)))
    return out


__all__ = ["MatchResult", "ModerationEdge", "Node", "expand_multi_x", "expand_multi_y", "match"]
