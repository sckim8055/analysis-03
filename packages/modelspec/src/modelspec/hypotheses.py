"""가설 목록: 그래프 구조 → 순서가 고정된 가설 항목 나무 (통계 계산 없음).

순서 (부모 항목, 구조 관계마다 하나)
1. 직접효과: X→Y, X→M (M1, M2 …), M→Y, (직렬) M→M
2. 매개: 간접 경로마다 하나 (엔진 순서 ind1, ind2, …)
3. 조절: 조절된 경로마다 하나 (엔진 식·항 순서)
4. 조절된 매개: 조절된 경로를 포함하는 간접 경로마다 하나

id 는 ``H1``, ``H2`` … (자식 ``H1-1`` …). 구조가 같으면 다시 만들어도 같은 id 이다.
항목의 구조 식별자(``key``)는 노드 id 로 만든다: ``direct:a>b``, ``mediation:x>m>y``,
``moderation:w|x>y`` (3원: ``w+z|x>y``), ``moderated_mediation:w|x>m>y``.
``merge(old, new)`` 는 key 가 같은 항목의 id·기대 방향·사용자가 고친 문장을 유지하고,
새 항목은 뒤에 이어 붙인다 (기존 최대 번호 다음부터).

하위요인: ``sub_factors = {변수: [하위요인 변수, …]}``. 항목에 관련된 변수(항목 노드 순서) 중
하위요인이 있는 것들의 곱마다 자식 하나 — 자식은 분석할 구체적 변수 이름과 인자를 가진다.

분석 참조 (``analysis["read"]``, 기호 참조 — 결과 표 id 는 statcore.process.engine 문서)
- ``{"output": "coefficient", "equation": <결과 역할>, "term": <예측 역할>}`` (eq_<eq>_coefficients)
- ``{"output": "indirect", "path": "ind1"}`` (indirect)
- ``{"output": "interaction", "equation": <결과 역할>, "term": "X*W"}`` (eq_<eq>_interactions 의 행 이름:
  엔진 항 문자열, 단 매개변수가 하나인 모형은 ``M1`` 을 ``M`` 으로 — ``M*W``. planner.locate 와 같은 규칙.
  T-40 이전에 만든 문서에는 ``M1*W`` 가 남아 있을 수 있다: 읽기는 그대로 되고, 판정·표는 이 참조를 쓰지
  않으며 (연결은 planner 계획의 locator 하나), 가설 목록을 다시 만들면 ``merge`` 가 새 참조로 바꾼다)
- ``{"output": "index_modmed", "path": "ind1"}`` — 간접효과가 W 에 대해 선형인 모형이 아니면
  (엔진 LINEAR_INDEX_MODELS 밖: 58, 59, 92) 지수는 W 가 이분형·다범주일 때만 있으므로
  ``"w_kind": ["dichotomous", "multicategorical"]`` 조건을 달고, 조건부 간접효과
  ``{"output": "indirect", "path": "ind1", "by": "w"}`` 를 함께 둔다.
- 회귀(regression): ``{"output": "coefficient", "equation": "Y", "term": <변수 이름>}``
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field, replace

from statcore.process import models as pm

from modelspec.canonical import canonical
from modelspec.graph import Graph
from modelspec.matching import MatchResult

KINDS = ("direct", "mediation", "moderation", "moderated_mediation")
EXPECTED = (None, "+", "−")


@dataclass(frozen=True)
class HypothesisItem:
    id: str
    key: str
    kind: str
    nodes: tuple[str, ...]  # 관련 노드 id (문장 순서)
    roles: tuple[str, ...]  # 노드별 역할 (X, M1, W, Y … / 회귀: X, Y)
    variables: tuple[str, ...]  # 노드별 분석 변수 (자식은 하위요인 변수)
    labels: tuple[str, ...]  # 노드별 문장용 이름
    expected: str | None
    text: str
    text_edited: bool
    analysis: dict
    children: tuple[HypothesisItem, ...] = ()

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "key": self.key,
            "kind": self.kind,
            "nodes": list(self.nodes),
            "roles": list(self.roles),
            "variables": list(self.variables),
            "labels": list(self.labels),
            "expected": self.expected,
            "text": self.text,
            "text_edited": self.text_edited,
            "analysis": _plain(self.analysis),
            "children": [c.to_dict() for c in self.children],
        }

    @classmethod
    def from_dict(cls, d: dict) -> HypothesisItem:
        return cls(
            id=d["id"],
            key=d["key"],
            kind=d["kind"],
            nodes=tuple(d["nodes"]),
            roles=tuple(d["roles"]),
            variables=tuple(d["variables"]),
            labels=tuple(d["labels"]),
            expected=d["expected"],
            text=d["text"],
            text_edited=d["text_edited"],
            analysis=d["analysis"],
            children=tuple(cls.from_dict(c) for c in d["children"]),
        )


@dataclass(frozen=True)
class HypothesisList:
    status: str  # "ok" | "error"
    items: tuple[HypothesisItem, ...] = ()
    errors: tuple[dict, ...] = ()
    model: int | None = None  # None 이면 회귀(또는 오류)
    decisions: tuple[dict, ...] = field(default=())

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "model": self.model,
            "items": [i.to_dict() for i in self.items],
            "errors": [dict(e) for e in self.errors],
            "decisions": [dict(d) for d in self.decisions],
        }

    @classmethod
    def from_dict(cls, d: dict) -> HypothesisList:
        return cls(
            status=d["status"],
            items=tuple(HypothesisItem.from_dict(i) for i in d["items"]),
            errors=tuple(d["errors"]),
            model=d["model"],
            decisions=tuple(d["decisions"]),
        )

    def find(self, item_id: str) -> HypothesisItem:
        for it in _walk(self.items):
            if it.id == item_id:
                return it
        raise KeyError(item_id)


def _plain(obj):
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(v) for v in obj]
    return obj


def _walk(items):
    for it in items:
        yield it
        yield from _walk(it.children)


# ---------------------------------------------------------------------------
# 한국어 문장 (조사는 마지막 글자의 받침으로 고른다)
# ---------------------------------------------------------------------------


# 숫자·로마자는 한국어 읽기의 받침으로 판단한다 (1=일, 3=삼, 6=육, 7=칠, 8=팔, 0=영 / L=엘, M=엠, N=엔, R=알).
_BATCHIM_CHARS = set("013678LMNRlmnr")


def _has_batchim(word: str) -> bool:
    word = word.rstrip(")]}' \"")
    if not word:
        return False
    ch = word[-1]
    if "가" <= ch <= "힣":
        return (ord(ch) - 0xAC00) % 28 != 0
    return ch in _BATCHIM_CHARS


def _j(word: str, pair: str) -> str:
    """pair: '은는', '이가', '을를', '과와'."""
    return word + (pair[0] if _has_batchim(word) else pair[1])


def _and(words: list[str]) -> str:
    """'A와 B와 C' (마지막 조사는 붙이지 않음)."""
    return "".join(_j(w, "과와") + " " for w in words[:-1]) + words[-1]


def default_text(kind: str, labels: tuple[str, ...], roles: tuple[str, ...], expected: str | None) -> str:
    mods = [lab for lab, r in zip(labels, roles) if r in ("W", "Z")]
    chain = [lab for lab, r in zip(labels, roles) if r not in ("W", "Z")]
    if kind == "direct":
        a, b = chain
        sign = {None: "", "+": "정(+)의 ", "−": "부(−)의 "}[expected]
        return f"{_j(a, '은는')} {b}에 {sign}영향을 미칠 것이다."
    if kind == "mediation":
        a, *ms, b = chain
        if len(ms) == 1:
            return f"{_j(a, '과와')} {b}의 관계에서 {_j(ms[0], '은는')} 매개역할을 할 것이다."
        return f"{_j(a, '과와')} {b}의 관계에서 {_j(_and(ms), '은는')} 순차적으로 매개역할을 할 것이다."
    if kind == "moderation":
        a, b = chain
        if len(mods) == 1:
            return f"{_j(mods[0], '은는')} {_j(a, '과와')} {b}의 관계를 조절할 것이다."
        w, z = mods
        return f"{_j(z, '은는')} {_j(w, '이가')} {_j(a, '과와')} {b}의 관계를 조절하는 효과를 조절할 것이다."
    if kind == "moderated_mediation":
        a, *ms, b = chain
        via = _j(ms[0], "을를") if len(ms) == 1 else f"{_j(_and(ms), '을를')} 순차적으로"
        return f"{_j(_and(mods), '은는')} {_j(a, '이가')} {via} 거쳐 {b}에 미치는 간접효과를 조절할 것이다."
    raise ValueError(kind)


# ---------------------------------------------------------------------------
# 생성
# ---------------------------------------------------------------------------


def _role_rank(role: str) -> tuple:
    if role == "X":
        return (0, 0)
    if role.startswith("M"):
        return (1, int(role[1:]))
    return (2, 0)


def _direct_order(paths: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """X→Y, X→M, M→Y, M→M 순 (같은 부류 안에서는 매개변수 번호 순)."""

    def cls(p):
        s, t = p
        if s == "X" and t == "Y":
            return 0
        if s == "X":
            return 1
        if t == "Y":
            return 2
        return 3

    return sorted(paths, key=lambda p: (cls(p), _role_rank(p[0]), _role_rank(p[1])))


def _relations(graph: Graph, match: MatchResult):
    """(kind, key 접두, 역할 목록, 노드 목록, analysis) — 부모 항목 순서대로."""
    if match.status == "regression":
        y = graph.by_role("Y")[0]
        preds = list(match.predictors)
        for x in graph.by_role("X"):
            yield (
                "direct",
                f"direct:{x.id}>{y.id}",
                ("X", "Y"),
                (x.id, y.id),
                {
                    "method": "regression",
                    "model": None,
                    "arguments": {"y": y.variable, "predictors": preds},
                    "read": [{"output": "coefficient", "equation": "Y", "term": x.variable}],
                },
            )
        return
    c = canonical(match.model, match.n_mediators)
    amap = match.assignment
    args = match.arguments

    def proc(read: list[dict]) -> dict:
        return {"method": "process", "model": c.model, "arguments": args, "read": read}

    def ids(roles) -> tuple[str, ...]:
        return tuple(amap[r] for r in roles)

    for s, t in _direct_order(list(c.paths)):
        yield (
            "direct",
            f"direct:{amap[s]}>{amap[t]}",
            (s, t),
            ids((s, t)),
            proc([{"output": "coefficient", "equation": t, "term": s}]),
        )
    for p in c.indirect:
        yield (
            "mediation",
            "mediation:" + ">".join(ids(p.roles)),
            p.roles,
            ids(p.roles),
            proc([{"output": "indirect", "path": p.key}]),
        )
    for m in c.moderations:
        roles = m.moderators + (m.source, m.target)
        yield (
            "moderation",
            "moderation:" + "+".join(ids(m.moderators)) + f"|{amap[m.source]}>{amap[m.target]}",
            roles,
            ids(roles),
            proc([{"output": "interaction", "equation": m.target,
                   "term": engine_interaction_label(m.term, match.n_mediators)}]),
        )
    for p in c.indirect:
        if not p.moderated:
            continue
        segs = set(itertools.pairwise(p.roles))
        mods = sorted({w for m in c.moderations if (m.source, m.target) in segs for w in m.moderators})
        if c.model in pm.LINEAR_INDEX_MODELS:
            read = [{"output": "index_modmed", "path": p.key}]
        else:
            read = [
                {"output": "index_modmed", "path": p.key, "w_kind": ["dichotomous", "multicategorical"]},
                {"output": "indirect", "path": p.key, "by": "w"},
            ]
        roles = tuple(mods) + p.roles
        yield (
            "moderated_mediation",
            "moderated_mediation:" + "+".join(ids(mods)) + "|" + ">".join(ids(p.roles)),
            roles,
            ids(roles),
            proc(read),
        )


def engine_interaction_label(term: str, n_mediators: int | None) -> str:
    """곱항 문자열 → 엔진 상호작용 행 이름 (매개변수가 하나인 모형은 ``M1`` → ``M``; planner.locate 와 같음)."""
    if n_mediators == 1:
        return "*".join("M" if f == "M1" else f for f in term.split("*"))
    return term


def _substitute(analysis: dict, graph: Graph, nodes, variables) -> dict:
    """자식 항목의 분석 인자: 노드의 원래 변수를 하위요인 변수로 바꾼다."""
    swap = {graph.node(n).variable: v for n, v in zip(nodes, variables) if graph.node(n).variable != v}
    a = dict(analysis)
    args = dict(a["arguments"])
    for k, v in args.items():
        if isinstance(v, list):
            args[k] = [swap.get(x, x) for x in v]
        elif isinstance(v, str):
            args[k] = swap.get(v, v)
    a["arguments"] = args
    a["read"] = [
        {k: (swap.get(v, v) if a["method"] == "regression" and k == "term" else v) for k, v in r.items()}
        for r in a["read"]
    ]
    return a


def hypotheses(graph: Graph, match: MatchResult, *, sub_factors: dict | None = None) -> HypothesisList:
    """그래프와 대응 결과에서 가설 목록을 만든다 (match 는 matched 또는 regression 이어야 함)."""
    sub_factors = sub_factors or {}
    if match.status not in ("matched", "regression"):
        err = {"code": "not_matched", "detail": {"status": match.status}}
        return HypothesisList("error", errors=(err,), decisions=tuple(graph.decisions))
    bad = [v for v, subs in sub_factors.items() if not isinstance(subs, (list, tuple)) or not subs]
    known = {n.variable for n in graph.nodes}
    unknown = [v for v in sub_factors if v not in known]
    if bad or unknown:
        err = {"code": "invalid_sub_factors", "detail": {"empty": sorted(bad), "unknown": sorted(unknown)}}
        return HypothesisList("error", errors=(err,), decisions=tuple(graph.decisions))
    items = []
    for i, (kind, key, roles, nodes, analysis) in enumerate(_relations(graph, match), start=1):
        hid = f"H{i}"
        ns = [graph.node(n) for n in nodes]
        labels = tuple(n.display() for n in ns)
        variables = tuple(n.variable for n in ns)
        options = [sub_factors.get(v, [v]) for v in variables]
        children = []
        if any(v in sub_factors for v in variables):
            for j, combo in enumerate(itertools.product(*options), start=1):
                combo = tuple(combo)
                ckey = key + "|" + ",".join(f"{n}={v}" for n, v in zip(nodes, combo))
                children.append(
                    HypothesisItem(
                        id=f"{hid}-{j}",
                        key=ckey,
                        kind=kind,
                        nodes=tuple(nodes),
                        roles=tuple(roles),
                        variables=combo,
                        labels=combo,
                        expected=None,
                        text=default_text(kind, combo, tuple(roles), None),
                        text_edited=False,
                        analysis=_substitute(analysis, graph, nodes, combo),
                    )
                )
        items.append(
            HypothesisItem(
                id=hid,
                key=key,
                kind=kind,
                nodes=tuple(nodes),
                roles=tuple(roles),
                variables=variables,
                labels=labels,
                expected=None,
                text=default_text(kind, labels, tuple(roles), None),
                text_edited=False,
                analysis=analysis,
                children=tuple(children),
            )
        )
    return HypothesisList("ok", items=tuple(items), model=match.model, decisions=tuple(graph.decisions))


# ---------------------------------------------------------------------------
# 편집과 병합
# ---------------------------------------------------------------------------


_UNSET = object()


def edit(hlist: HypothesisList, item_id: str, *, text=_UNSET, expected=_UNSET) -> HypothesisList:
    """항목 하나의 문장(사용자 수정 표시) 또는 기대 방향("+", "−", None) 을 바꾼다.

    기대 방향의 "-" (ASCII) 는 "−" 로 바꾼다. 잘못된 값이면 status "error" 목록 (원래 항목 유지).
    문장을 고치지 않은 항목은 기대 방향에 맞춰 기본 문장을 다시 만든다.
    """
    if expected == "-":
        expected = "−"
    if expected is not _UNSET and expected not in EXPECTED:
        err = {"code": "invalid_expected", "detail": {"id": item_id, "expected": expected}}
        return replace(hlist, status="error", errors=hlist.errors + (err,))
    if text is not _UNSET and (not isinstance(text, str) or not text.strip()):
        err = {"code": "invalid_text", "detail": {"id": item_id}}
        return replace(hlist, status="error", errors=hlist.errors + (err,))
    found = []

    def upd(it: HypothesisItem) -> HypothesisItem:
        kids = tuple(upd(c) for c in it.children)
        if it.id != item_id:
            return replace(it, children=kids)
        found.append(it.id)
        new = replace(it, children=kids)
        if expected is not _UNSET:
            new = replace(new, expected=expected)
        if text is not _UNSET:
            new = replace(new, text=text, text_edited=True)
        elif not new.text_edited:
            new = replace(new, text=default_text(new.kind, new.labels, new.roles, new.expected))
        return new

    items = tuple(upd(i) for i in hlist.items)
    if not found:
        err = {"code": "unknown_id", "detail": {"id": item_id}}
        return replace(hlist, status="error", errors=hlist.errors + (err,))
    return replace(hlist, items=items)


def _num(item_id: str) -> int:
    return int(item_id.rsplit("-", 1)[-1].lstrip("H"))


def _carry(old: HypothesisItem, new: HypothesisItem, new_id: str) -> HypothesisItem:
    expected = old.expected if old is not None else new.expected
    if old is not None and old.text_edited:
        text, edited = old.text, True
    else:
        text, edited = default_text(new.kind, new.labels, new.roles, expected), False
    return replace(new, id=new_id, expected=expected, text=text, text_edited=edited)


def _merge_items(old_items, new_items, make_id) -> tuple[HypothesisItem, ...]:
    new_by_key = {n.key: n for n in new_items}
    old_keys = {o.key for o in old_items}
    out = []
    for o in old_items:
        n = new_by_key.get(o.key)
        if n is None:
            continue
        merged = _carry(o, n, o.id)
        kids = _merge_items(o.children, n.children, lambda k, pid=o.id: f"{pid}-{k}")
        out.append(replace(merged, children=kids))
    next_n = max((_num(o.id) for o in old_items), default=0)
    for n in new_items:
        if n.key in old_keys:
            continue
        next_n += 1
        nid = make_id(next_n)
        kids = tuple(
            replace(_carry(None, c, f"{nid}-{j}"), children=()) for j, c in enumerate(n.children, start=1)
        )
        out.append(replace(_carry(None, n, nid), children=kids))
    return tuple(out)


def merge(old: HypothesisList, new: HypothesisList) -> HypothesisList:
    """구조 식별자(key)로 이전 목록의 id·기대 방향·사용자 문장을 새 목록에 옮긴다.

    이전에 있던 항목은 이전 순서대로, 새로 생긴 항목은 뒤에 (이전 최대 번호 다음 id). 사라진 항목은 빠진다.
    분석 참조(모형 번호 등)는 새 목록의 것을 쓴다.
    """
    if new.status != "ok":
        return new
    items = _merge_items(old.items if old.status == "ok" else (), new.items, lambda k: f"H{k}")
    return replace(new, items=items)
