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

T-41
- X 가 여럿(매개·조절변수가 있을 때)이거나 Y 가 여럿인 그래프: ``modelspec.expansion.expand`` 로 나눈 그래프
  (X 하나·Y 하나)마다 관계를 모아 하나의 번호로 매긴다. 나눈 그래프 하나라도 대응하지 않으면 ``not_matched``
  (detail.expansions). 순서는 고정: 직접효과 X→Y (모든 X·Y 쌍), X→M, M→Y, M→M, 그다음 매개, 조절, 조절된 매개.
  같은 종류 안에서는 X 순서 → Y 순서 (그린 순서), 그 안에서는 나눈 그래프의 순서. 같은 구조 식별자(key)의 관계가
  여러 나눈 그래프에 나오면 (예: X 가 둘일 때 M→Y) 처음 것 하나만 둔다 (그 그래프에서 추정).
- 항목마다 ``expansion`` = 속한 나눈 그래프 ``{"x": 노드 id | None, "y": 노드 id}`` (X 를 나누지 않은 회귀
  그래프는 x = None). 목록에는 ``expansions`` (나눈 그래프마다 x, y, 대응 상태, 모형).
- 하위가설 문장: 하위요인 변수는 ``labels`` (mapping 의 하위요인 레이블; 없으면 이름), 하위요인이 아닌 노드는
  부모와 같은 노드 이름(``Node.display``).
- 표시 순서와 번호 (``default_order``, ``resolve_order``, ``merge_order``, ``display_numbers``): id 는 바뀌지 않는
  내부 키이고 화면에 번호로 보이지 않는다. 표시 번호 H1, H2 … (자식 H1-1 …) 는 순서(order: 부모 id 목록)에서
  만든다. 기본 순서는 항목을 종류 묶음(직접 → 매개 → 조절 → 조절된 매개) 안에서 목록 순서대로 둔 것이라,
  ``merge`` 가 뒤에 붙인 새 항목은 자기 종류 묶음의 끝에 보인다. 사용자가 순서를 바꿨으면 (저장된 order 가 기본
  순서와 다름) 새 항목은 순서 맨 끝에 붙는다. ``numbers`` 의 잠근 번호(locked)는 자동 번호에서 빠지고, 나머지는
  잠근 번호를 건너뛰며 순서대로 번호를 받는다.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field, replace

from statcore.process import models as pm

from modelspec.canonical import canonical
from modelspec.expansion import Expansion, expand, others_as_cov_option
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
    expansion: dict | None = None  # T-41: 속한 나눈 그래프 {"x", "y"}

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
            "expansion": None if self.expansion is None else dict(self.expansion),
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
            expansion=None if d.get("expansion") is None else dict(d["expansion"]),
        )


@dataclass(frozen=True)
class HypothesisList:
    status: str  # "ok" | "error"
    items: tuple[HypothesisItem, ...] = ()
    errors: tuple[dict, ...] = ()
    model: int | None = None  # None 이면 회귀(또는 오류, 또는 나눈 그래프의 모형이 서로 다름)
    decisions: tuple[dict, ...] = field(default=())
    expansions: tuple[dict, ...] = field(default=())  # T-41: 나눈 그래프 요약

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "model": self.model,
            "items": [i.to_dict() for i in self.items],
            "errors": [dict(e) for e in self.errors],
            "decisions": [dict(d) for d in self.decisions],
            "expansions": [dict(e) for e in self.expansions],
        }

    @classmethod
    def from_dict(cls, d: dict) -> HypothesisList:
        return cls(
            status=d["status"],
            items=tuple(HypothesisItem.from_dict(i) for i in d["items"]),
            errors=tuple(d["errors"]),
            model=d["model"],
            decisions=tuple(d["decisions"]),
            expansions=tuple(dict(e) for e in d.get("expansions") or ()),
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


KIND_RANK = {k: i for i, k in enumerate(KINDS)}


def _direct_class(roles) -> int:
    s, t = roles
    if s == "X" and t == "Y":
        return 0
    if s == "X":
        return 1
    if t == "Y":
        return 2
    return 3


def _collect(graph: Graph, expansions: list[Expansion]) -> list[tuple]:
    """나눈 그래프들의 관계 (kind, key, roles, nodes, analysis, expansion ref) — 고정 순서, key 중복 없음."""
    xs = [n.id for n in graph.by_role("X")]
    ys = [n.id for n in graph.by_role("Y")]

    def pos(ids, node, fallback):
        if node in ids:
            return ids.index(node)
        return ids.index(fallback) if fallback in ids else 0

    rows = []
    seen: set[str] = set()
    for ei, e in enumerate(expansions):
        for kind, key, roles, nodes, analysis in _relations(e.graph, e.match):
            if key in seen:
                continue
            seen.add(key)
            rm = dict(zip(roles, nodes))
            sub = _direct_class(roles) if kind == "direct" else 0
            rank = (KIND_RANK[kind], sub, pos(xs, rm.get("X"), e.x), pos(ys, rm.get("Y"), e.y), ei)
            rows.append((rank, len(rows), (kind, key, roles, nodes, analysis, e.ref())))
    rows.sort(key=lambda r: (r[0][:4], r[1]))
    return [r[2] for r in rows]


def _child_label(graph: Graph, node_id: str, variable: str, labels: dict) -> str:
    if variable in labels and labels[variable]:
        return labels[variable]
    n = graph.node(node_id)
    return n.display() if variable == n.variable else variable


def hypotheses(graph: Graph, match: MatchResult | None = None, *, sub_factors: dict | None = None,
               labels: dict | None = None, others_as_cov: bool | None = None) -> HypothesisList:
    """그래프와 대응 결과에서 가설 목록을 만든다 (match 는 matched 또는 regression 이어야 함).

    X 를 나눌 그래프(매개·조절변수가 있고 X 가 여럿) 또는 Y 가 여럿인 그래프는 나눈 그래프마다 대응을 보고
    (match 인자는 쓰지 않음) 모두 대응해야 한다 (모듈 문서 T-41). match 를 주지 않으면 ``match(graph)``.
    labels: 하위요인(또는 변수) 이름 → 문장용 레이블.
    """
    from modelspec.matching import match as do_match

    sub_factors = sub_factors or {}
    labels = dict(labels or {})
    exps = expand(graph, others_as_cov)
    multi = len(exps) > 1
    decisions = tuple(graph.decisions)
    if not multi:
        m = do_match(graph) if match is None else match
        exps = [Expansion(exps[0].x, exps[0].y, graph, m)]
    summaries = tuple(e.summary() for e in exps) if multi else ()
    bad_exp = [e for e in exps if not e.supported]
    if bad_exp:
        detail = {"status": exps[0].match.status if not multi else "expanded_not_matched"}
        if multi:
            detail["expansions"] = [e.summary() for e in exps]
        err = {"code": "not_matched", "detail": detail}
        return HypothesisList("error", errors=(err,), decisions=decisions, expansions=summaries)
    bad = [v for v, subs in sub_factors.items() if not isinstance(subs, (list, tuple)) or not subs]
    known = {n.variable for n in graph.nodes}
    unknown = [v for v in sub_factors if v not in known]
    if bad or unknown:
        err = {"code": "invalid_sub_factors", "detail": {"empty": sorted(bad), "unknown": sorted(unknown)}}
        return HypothesisList("error", errors=(err,), decisions=decisions, expansions=summaries)
    items = []
    for i, (kind, key, roles, nodes, analysis, ref) in enumerate(_collect(graph, exps), start=1):
        hid = f"H{i}"
        ns = [graph.node(n) for n in nodes]
        plabels = tuple(n.display() for n in ns)
        variables = tuple(n.variable for n in ns)
        options = [sub_factors.get(v, [v]) for v in variables]
        children = []
        if any(v in sub_factors for v in variables):
            for j, combo in enumerate(itertools.product(*options), start=1):
                combo = tuple(combo)
                ckey = key + "|" + ",".join(f"{n}={v}" for n, v in zip(nodes, combo))
                clabels = tuple(_child_label(graph, n, v, labels) for n, v in zip(nodes, combo))
                children.append(
                    HypothesisItem(
                        id=f"{hid}-{j}",
                        key=ckey,
                        kind=kind,
                        nodes=tuple(nodes),
                        roles=tuple(roles),
                        variables=combo,
                        labels=clabels,
                        expected=None,
                        text=default_text(kind, clabels, tuple(roles), None),
                        text_edited=False,
                        analysis=_substitute(analysis, graph, nodes, combo),
                        expansion=dict(ref),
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
                labels=plabels,
                expected=None,
                text=default_text(kind, plabels, tuple(roles), None),
                text_edited=False,
                analysis=analysis,
                children=tuple(children),
                expansion=dict(ref),
            )
        )
    models = {e.match.model for e in exps}
    model = models.pop() if len(models) == 1 else None
    if multi:
        oac = others_as_cov_option(graph) if others_as_cov is None else others_as_cov
        decisions = decisions + ({"type": "expansion", "others_as_cov": oac,
                                  "expansions": [e.summary() for e in exps]},)
    return HypothesisList("ok", items=tuple(items), model=model, decisions=decisions, expansions=summaries)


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


# ---------------------------------------------------------------------------
# 표시 순서와 번호 (T-41)
# ---------------------------------------------------------------------------

MAX_NUMBER_LEN = 20


class OrderError(ValueError):
    """잘못된 순서·번호 (code, detail)."""

    def __init__(self, code: str, detail: dict) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


def default_order(hlist: HypothesisList) -> list[str]:
    """종류 묶음(직접 → 매개 → 조절 → 조절된 매개) 안에서 목록 순서대로 둔 부모 id 목록."""
    items = list(hlist.items)
    ranked = sorted(range(len(items)), key=lambda i: (KIND_RANK.get(items[i].kind, len(KINDS)), i))
    return [items[i].id for i in ranked]


def check_order(hlist: HypothesisList, order) -> None:
    """order 는 부모 id 를 하나씩 모두 가진 목록이어야 한다 (아니면 OrderError)."""
    ids = [it.id for it in hlist.items]
    if not isinstance(order, (list, tuple)) or any(not isinstance(x, str) for x in order):
        raise OrderError("invalid_order", {"problem": "order 는 가설 id 목록"})
    unknown = sorted(set(order) - set(ids))
    missing = [i for i in ids if i not in set(order)]
    dup = sorted({x for x in order if list(order).count(x) > 1})
    if unknown or missing or dup:
        raise OrderError("invalid_order", {"unknown": unknown, "missing": missing, "duplicate": dup})


def resolve_order(hlist: HypothesisList, order=None) -> list[str]:
    """저장된 순서에서 없는 id 는 빼고, 빠진 id 는 기본 순서로 뒤에 붙인다 (order 가 None 이면 기본 순서)."""
    base = default_order(hlist)
    if order is None:
        return base
    ids = set(base)
    out = [x for x in dict.fromkeys(order) if x in ids]
    out += [x for x in base if x not in set(out)]
    return out


def merge_order(old: HypothesisList | None, old_order, new: HypothesisList) -> list[str] | None:
    """merge 뒤의 순서. 사용자가 순서를 바꾸지 않았으면 None (기본 순서: 새 항목은 자기 종류 묶음 끝),
    바꿨으면 이전 순서(남은 id) + 새 id (기본 순서) 를 맨 끝에."""
    if old_order is None or old is None or list(old_order) == default_order(old):
        return None
    return resolve_order(new, old_order)


def _check_number(hid: str, spec) -> str:
    if not isinstance(spec, dict) or not isinstance(spec.get("number"), str):
        raise OrderError("invalid_number", {"id": hid, "problem": "number 는 문자열"})
    num = spec["number"].strip()
    if not num or len(num) > MAX_NUMBER_LEN:
        raise OrderError("invalid_number", {"id": hid, "problem": f"1~{MAX_NUMBER_LEN} 글자"})
    return num


def display_numbers(hlist: HypothesisList, order=None, numbers: dict | None = None) -> dict[str, str]:
    """id → 표시 번호. 잠근 번호(numbers[id] = {"number", "locked": True})는 그대로 쓰고 자동 번호에서 뺀다.
    잠그지 않은 부모는 순서대로 H1, H2 … (잠근 번호와 같은 번호는 건너뜀), 자식은 부모 번호-1, -2 ….
    잠그지 않은 numbers 항목은 무시한다 (자동 번호). 표시 번호가 겹치면 OrderError duplicate_number."""
    numbers = dict(numbers or {})
    known = {it.id: it for it in _walk(hlist.items)}
    unknown = sorted(set(numbers) - set(known))
    if unknown:
        raise OrderError("unknown_id", {"ids": unknown})
    locked = {hid: _check_number(hid, spec) for hid, spec in numbers.items() if isinstance(spec, dict)
              and spec.get("locked") is True}
    for hid, spec in numbers.items():
        if not isinstance(spec, dict) or not isinstance(spec.get("locked", False), bool):
            raise OrderError("invalid_number", {"id": hid, "problem": "locked 는 bool"})
    taken = set(locked.values())
    by_id = {it.id: it for it in hlist.items}
    out: dict[str, str] = {}
    n = 0
    for hid in resolve_order(hlist, order):
        if hid in locked:
            num = locked[hid]
        else:
            n += 1
            while f"H{n}" in taken:
                n += 1
            num = f"H{n}"
        out[hid] = num
        for j, child in enumerate(by_id[hid].children, start=1):
            out[child.id] = locked.get(child.id, f"{num}-{j}")
    seen: dict[str, str] = {}
    for hid, num in out.items():
        if num in seen:
            raise OrderError("duplicate_number", {"number": num, "ids": [seen[num], hid]})
        seen[num] = hid
    return out
