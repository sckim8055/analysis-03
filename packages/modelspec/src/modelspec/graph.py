"""연구모형 그래프 자료형, 정규 JSON, 구조 검사.

- 노드: ``id``, ``role`` ∈ {X, M, W, Z, Y, COV}, ``variable`` (척도 점수 또는 열 이름), ``label`` (선택).
- 경로 간선 ``source → target`` (인과 경로).
- 조절 간선 ``moderator → (source → target)`` (조절변수가 경로를 가리킨다).
  ``co_moderator`` 를 주면 3원 상호작용: co_moderator 와 moderator 가 함께 경로를 조절한다
  (PROCESS 모형 3 의 X*W*Z).
- 공변량(COV)은 간선 없이 둔다. 공변량은 모든 식에 들어간다(PROCESS 기본) — ``options["cov_scope"] = "all"``.
- 템플릿은 같은 구조에 자리표시 변수(``<X>`` 등)를 넣은 그래프이다 (``template_graph``).

사용자가 그린 잘못된 그래프는 예외가 아니라 오류 코드 목록으로 알린다 (``validate``).
``Graph.from_dict`` 는 dict 모양이 틀리면 ``GraphFormatError`` 를 낸다 (프로그램 오류);
외부 입력에는 ``load_graph`` (예외 대신 ``malformed`` 오류) 를 쓴다.

검사 오류 코드 (``validate``)
- ``malformed``: dict 모양이 틀림 (load_graph)
- ``duplicate_node_id`` / ``invalid_role`` / ``missing_variable`` / ``duplicate_variable``
- ``unknown_node``: 간선이 없는 노드를 가리킴 / ``self_loop`` / ``duplicate_edge``
- ``no_y`` / ``multiple_y`` / ``no_x`` / ``multiple_w`` / ``multiple_z``
- ``cycle``: 경로 간선의 순환 / ``path_into_x`` / ``path_out_of_y``
- ``moderator_causal_path``: W/Z 에서 나가는 인과 경로 / ``path_into_moderator``: W/Z 로 들어오는 경로
- ``covariate_edge``: 공변량 노드에 간선이 있음
- ``invalid_moderator_role``: 조절 간선의 조절변수가 W/Z 가 아님
- ``invalid_moderation``: co_moderator 가 moderator 와 같음
- ``moderator_target_missing``: 조절 간선이 가리키는 경로 간선이 없음
- ``duplicate_moderation`` / ``isolated_node``: 간선이 하나도 없는 노드 (공변량 제외)
- ``too_many_mediators``: 엔진이 지원하는 최대 매개변수 개수보다 많음
- ``invalid_option``: options 의 cov_scope 가 "all" 이 아님 (다른 범위는 엔진이 지원하지 않음), 또는
  ``others_as_cov`` 가 bool 이 아님, 또는 모르는 옵션

T-41: 모형 옵션 ``others_as_cov`` (bool, 없으면 True) — X 가 여럿인 그래프를 X 하나짜리로 나눌 때
나머지 X 를 공변량으로 넣을지 (modelspec.expansion). ``validate(graph, multi=True)`` 는 Y 가 여럿인 그래프를
허용한다 (``multiple_y`` 를 내지 않음; 나눈 그래프마다 대응을 본다).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from modelspec.canonical import MAX_MEDIATORS, canonical

ROLES = ("X", "M", "W", "Z", "Y", "COV")
MODERATOR_NODE_ROLES = ("W", "Z")
DEFAULT_OPTIONS = {"cov_scope": "all"}
OPTION_KEYS = frozenset({"cov_scope", "others_as_cov"})


class GraphFormatError(ValueError):
    """dict 를 그래프로 읽을 수 없음."""


@dataclass(frozen=True)
class Node:
    id: str
    role: str
    variable: str | None
    label: str | None = None

    def display(self) -> str:
        return self.label or self.variable or self.id

    def to_dict(self) -> dict:
        return {"id": self.id, "role": self.role, "variable": self.variable, "label": self.label}

    @classmethod
    def from_dict(cls, d: dict) -> Node:
        _expect_keys(d, {"id", "role", "variable"}, {"label"})
        return cls(d["id"], d["role"], d["variable"], d.get("label"))


@dataclass(frozen=True)
class PathEdge:
    source: str
    target: str

    def to_dict(self) -> dict:
        return {"source": self.source, "target": self.target}

    @classmethod
    def from_dict(cls, d: dict) -> PathEdge:
        _expect_keys(d, {"source", "target"}, set())
        return cls(d["source"], d["target"])


@dataclass(frozen=True)
class ModerationEdge:
    moderator: str
    source: str
    target: str
    co_moderator: str | None = None

    def moderators(self) -> frozenset[str]:
        return frozenset(m for m in (self.moderator, self.co_moderator) if m is not None)

    def to_dict(self) -> dict:
        return {
            "moderator": self.moderator,
            "source": self.source,
            "target": self.target,
            "co_moderator": self.co_moderator,
        }

    @classmethod
    def from_dict(cls, d: dict) -> ModerationEdge:
        _expect_keys(d, {"moderator", "source", "target"}, {"co_moderator"})
        return cls(d["moderator"], d["source"], d["target"], d.get("co_moderator"))


@dataclass(frozen=True)
class Graph:
    nodes: tuple[Node, ...]
    paths: tuple[PathEdge, ...] = ()
    moderations: tuple[ModerationEdge, ...] = ()
    options: dict = field(default_factory=lambda: dict(DEFAULT_OPTIONS))
    # 다중 X/Y 분리 등으로 내린 결정 기록 (expand_multi_x / expand_multi_y)
    decisions: tuple[dict, ...] = ()

    def node(self, node_id: str) -> Node:
        for n in self.nodes:
            if n.id == node_id:
                return n
        raise KeyError(node_id)

    def by_role(self, role: str) -> list[Node]:
        return [n for n in self.nodes if n.role == role]

    def to_dict(self) -> dict:
        """정규 dict: 노드는 그린 순서(병렬 매개변수 순서), 간선은 정렬."""
        return {
            "nodes": [n.to_dict() for n in self.nodes],
            "paths": [p.to_dict() for p in sorted(self.paths, key=lambda p: (p.source, p.target))],
            "moderations": [
                m.to_dict()
                for m in sorted(
                    self.moderations, key=lambda m: (m.source, m.target, m.moderator, m.co_moderator or "")
                )
            ],
            "options": dict(sorted(self.options.items())),
            "decisions": [dict(d) for d in self.decisions],
        }

    @classmethod
    def from_dict(cls, d: dict) -> Graph:
        _expect_keys(d, {"nodes"}, {"paths", "moderations", "options", "decisions"})
        for key in ("nodes", "paths", "moderations", "decisions"):
            if key in d and not isinstance(d[key], list):
                raise GraphFormatError(f"{key} 는 목록이어야 함")
        options = d.get("options", DEFAULT_OPTIONS)
        if not isinstance(options, dict):
            raise GraphFormatError("options 는 dict 여야 함")
        return cls(
            nodes=tuple(Node.from_dict(n) for n in d["nodes"]),
            paths=tuple(PathEdge.from_dict(p) for p in d.get("paths", [])),
            moderations=tuple(ModerationEdge.from_dict(m) for m in d.get("moderations", [])),
            options=dict(options),
            decisions=tuple(dict(x) for x in d.get("decisions", [])),
        )


def _expect_keys(d, required: set[str], optional: set[str]) -> None:
    if not isinstance(d, dict):
        raise GraphFormatError(f"dict 가 아님: {type(d).__name__}")
    missing = required - set(d)
    extra = set(d) - required - optional
    if missing or extra:
        raise GraphFormatError(f"키 오류: 없음 {sorted(missing)}, 모르는 키 {sorted(extra)}")
    for k, v in d.items():
        if k in ("label", "co_moderator", "variable"):
            if v is not None and not isinstance(v, str):
                raise GraphFormatError(f"{k} 는 문자열 또는 null")
        elif k in ("id", "role", "source", "target", "moderator") and not isinstance(v, str):
            raise GraphFormatError(f"{k} 는 문자열")


def load_graph(d) -> tuple[Graph | None, list[dict]]:
    """외부 입력용: (그래프, []) 또는 (None, [malformed 오류])."""
    try:
        return Graph.from_dict(d), []
    except GraphFormatError as e:
        return None, [{"code": "malformed", "detail": {"message": str(e)}}]


def canonical_json(obj) -> str:
    """정렬된 키, 공백 없는 구분자, UTF-8 그대로 (ensure_ascii=False)."""
    if hasattr(obj, "to_dict"):
        obj = obj.to_dict()
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def canonical_hash(obj) -> str:
    """정규 JSON 의 SHA-256 (16진수). 간선 순서와 무관하다."""
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 구조 검사
# ---------------------------------------------------------------------------


def _err(code: str, **detail) -> dict:
    return {"code": code, "detail": detail}


def validate(graph: Graph, *, multi: bool = False) -> list[dict]:
    """구조 오류 목록 (없으면 빈 목록). 모든 오류를 결정적 순서로 모은다.

    multi=True 이면 Y 가 여럿이어도 오류가 아니다 (X 가 여럿인 것은 언제나 구조 오류가 아님).
    """
    errors: list[dict] = []
    ids: dict[str, Node] = {}
    for n in graph.nodes:
        if n.id in ids:
            errors.append(_err("duplicate_node_id", node=n.id))
        ids.setdefault(n.id, n)
        if n.role not in ROLES:
            errors.append(_err("invalid_role", node=n.id, role=n.role))
        if not n.variable:
            errors.append(_err("missing_variable", node=n.id))
    seen_var: dict[str, str] = {}
    for n in graph.nodes:
        if n.variable:
            if n.variable in seen_var and seen_var[n.variable] != n.id:
                errors.append(_err("duplicate_variable", variable=n.variable, nodes=[seen_var[n.variable], n.id]))
            seen_var.setdefault(n.variable, n.id)
    oac = graph.options.get("others_as_cov", True)
    if graph.options.get("cov_scope") != "all" or set(graph.options) - OPTION_KEYS or not isinstance(oac, bool):
        errors.append(_err("invalid_option", options=dict(graph.options)))

    role = {i: n.role for i, n in ids.items()}
    ys = [n.id for n in graph.nodes if n.role == "Y"]
    xs = [n.id for n in graph.nodes if n.role == "X"]
    if not ys:
        errors.append(_err("no_y"))
    elif len(ys) > 1 and not multi:
        errors.append(_err("multiple_y", nodes=ys))
    if not xs:
        errors.append(_err("no_x"))
    for r, code in (("W", "multiple_w"), ("Z", "multiple_z")):
        rs = [n.id for n in graph.nodes if n.role == r]
        if len(rs) > 1:
            errors.append(_err(code, nodes=rs))
    n_med = sum(1 for n in graph.nodes if n.role == "M")
    if n_med > MAX_MEDIATORS:
        errors.append(_err("too_many_mediators", count=n_med, max=MAX_MEDIATORS))

    used: set[str] = set()
    path_keys: set[tuple[str, str]] = set()
    good_paths: list[tuple[str, str]] = []
    for p in graph.paths:
        bad = [e for e in (p.source, p.target) if e not in ids]
        if bad:
            errors.append(_err("unknown_node", edge=p.to_dict(), nodes=bad))
            continue
        used.update((p.source, p.target))
        if p.source == p.target:
            errors.append(_err("self_loop", edge=p.to_dict()))
            continue
        key = (p.source, p.target)
        if key in path_keys:
            errors.append(_err("duplicate_edge", edge=p.to_dict()))
            continue
        path_keys.add(key)
        rs, rt = role[p.source], role[p.target]
        if "COV" in (rs, rt):
            errors.append(_err("covariate_edge", edge=p.to_dict()))
        if rt == "X":
            errors.append(_err("path_into_x", edge=p.to_dict()))
        if rs == "Y":
            errors.append(_err("path_out_of_y", edge=p.to_dict()))
        if rs in MODERATOR_NODE_ROLES:
            errors.append(_err("moderator_causal_path", edge=p.to_dict()))
        if rt in MODERATOR_NODE_ROLES:
            errors.append(_err("path_into_moderator", edge=p.to_dict()))
        good_paths.append(key)
    cyc = _find_cycle(good_paths)
    if cyc:
        errors.append(_err("cycle", nodes=cyc))

    mod_keys: set[tuple] = set()
    for m in graph.moderations:
        ends = [m.moderator, m.source, m.target] + ([m.co_moderator] if m.co_moderator is not None else [])
        bad = [e for e in ends if e not in ids]
        if bad:
            errors.append(_err("unknown_node", edge=m.to_dict(), nodes=bad))
            continue
        used.update(ends)
        if m.co_moderator == m.moderator:
            errors.append(_err("invalid_moderation", edge=m.to_dict()))
            continue
        for mm in m.moderators():
            if role[mm] not in MODERATOR_NODE_ROLES:
                errors.append(_err("invalid_moderator_role", edge=m.to_dict(), node=mm, role=role[mm]))
        if (m.source, m.target) not in path_keys:
            errors.append(_err("moderator_target_missing", edge=m.to_dict()))
        key = (m.moderators(), m.source, m.target)
        if key in mod_keys:
            errors.append(_err("duplicate_moderation", edge=m.to_dict()))
        mod_keys.add(key)
    for n in graph.nodes:
        if n.role != "COV" and n.id not in used and n.role in ROLES:
            errors.append(_err("isolated_node", node=n.id))
    return errors


def _find_cycle(edges: list[tuple[str, str]]) -> list[str] | None:
    succ: dict[str, list[str]] = {}
    for s, t in edges:
        succ.setdefault(s, []).append(t)
    state: dict[str, int] = {}
    stack: list[str] = []

    def dfs(v: str) -> list[str] | None:
        state[v] = 1
        stack.append(v)
        for w in succ.get(v, []):
            if state.get(w) == 1:
                return stack[stack.index(w):] + [w]
            if w not in state:
                found = dfs(w)
                if found:
                    return found
        stack.pop()
        state[v] = 2
        return None

    for v in sorted(succ):
        if v not in state:
            found = dfs(v)
            if found:
                return found
    return None


# ---------------------------------------------------------------------------
# 템플릿
# ---------------------------------------------------------------------------


def template_graph(model: int, n_mediators: int | None = None) -> Graph:
    """모형의 표준 그래프를 자리표시 변수(``<X>``, ``<M1>`` …)로 만든 템플릿.

    노드 id 는 역할 소문자 (x, m1, m2, w, z, y). n_mediators 를 생략하면 엔진의 최소 개수.
    """
    from modelspec.canonical import mediator_range

    k = mediator_range(model)[0] if n_mediators is None else n_mediators
    c = canonical(model, k)
    nodes = tuple(Node(r.lower(), "M" if r.startswith("M") else r, f"<{r}>", r) for r in c.roles)
    paths = tuple(PathEdge(s.lower(), t.lower()) for s, t in c.paths)
    mods = tuple(
        ModerationEdge(
            m.moderators[0].lower(),
            m.source.lower(),
            m.target.lower(),
            m.moderators[1].lower() if len(m.moderators) > 1 else None,
        )
        for m in c.moderations
    )
    return Graph(nodes, paths, mods)
