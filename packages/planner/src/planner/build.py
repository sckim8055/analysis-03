"""``build_plan``: 연구모형 그래프 + 가설 목록 + mapping + 설정 → 분석 계획 (순수 함수, 결정적).

검정 방법 배정 (가설 종류별)
- direct (직접효과): 대응한 모형에서 그 경로를 가진 식. 회귀 모형(매개·조절 없음)은 위계적 회귀
  (공변량이 있으면 1단계 공변량, 2단계 X; 없으면 X 한 단계). PROCESS 모형은 그 모형 자체의 그 식의 계수.
  조절되는 경로이면 ``conditional_main_effect`` 문제(info)를 남긴다.
- mediation (매개): 그린 모형이 4·6 (조절 없음) 이면 그 모형 자체의 간접효과. 조절된 모형
  (5·7·8·14·15·58·59·83·85·92) 이면 그 경로의 X, 경로 위의 매개변수, Y, 공변량으로 만든 PROCESS 모형 4
  (매개변수 하나) 또는 6 (직렬 두 개) — 조절된 모형의 간접효과는 조건부라 무조건적 간접효과가 없기 때문
  (``separately_estimated``; 결정은 link 의 ``decision`` 에 남는다). 판정 기준이 baron_kenny 이면
  Baron–Kenny 요청 (매개변수 하나인 경로만).
- moderation (조절): 그린 모형이 1·2·3 이면 그 모형. 그 밖에는 그 경로의 PROCESS 모형 1
  (X = 경로 시작, Y = 경로 끝, W; 그 식의 나머지 예측변수와 공변량은 공변량) — ``separately_estimated``.
- moderated_mediation (조절된 매개): 그린 모형 자체 (조절된 매개지수). 58·59·92 에서 조절변수가 연속형이면
  지수가 없어 사용자 판정 (``no_index_for_model``).

T-41
- X 여럿(매개·조절변수가 있을 때)·Y 여럿 그래프: ``modelspec.expand`` 로 나눈 그래프마다 계획한다. 가설 항목의
  ``expansion`` ({"x", "y"}) 이 가리키는 나눈 그래프의 대응으로 그 항목을 계획한다 (없으면 항목의 노드를 모두
  가진 첫 나눈 그래프). 같은 요청은 한 번만 계획한다 (요청 해시). 대응하지 않는 나눈 그래프는
  ``expansion_not_matched``. 계획의 ``match`` 에 ``expansions`` (나눈 그래프마다 x, y, 상태, 모형) 를 덧붙인다.
- 조절변수 종류: 척도 점수 → 연속형, mapping 의 열 변수 → 서버가 표본에서 정한 종류 (코드 2개 이분형, 3~9개
  다범주 — mcw 는 settings.multicategorical 의 값, 없으면 1 지시코딩, 기준 집단 = 가장 작은 코드:
  ``multicategorical_reference``), settings.multicategorical 이 언제나 우선. 그 밖에는 ``moderator_kind_assumed``.

요청 옵션: 매개 모형(4 이상)은 boot·conf·seed, 모형 4·6 은 total=True, 모형 4 는 normal=True
(Sobel 기준을 쓸 수 있게; 계산 비용이 작다). 조절변수가 있는 모형은 center, 연속형 조절변수가 있으면
moments, 모형 1 의 연속형 W 는 jn=True, 다범주 조절변수는 mcw.

계획 (``Plan.to_dict()``)
- ``analyses``: 중복 없는 분석 요청. 여러 가설이 같은 요청을 쓰면 한 번만 계획한다. id 는 처음 쓰인 순서로
  ``A001`` … (가설 분석), ``S001`` … (기본 분석, standard_analyses). 비교 집단 모드의 집단별 분석은
  ``<기준 id>-g<코드>``.
- ``links``: 가설 항목(분석 단위가 하위요인이면 자식)마다 분석 id, 판정 근거 위치(locator), 판정 기준
  (criterion), ``separately_estimated``, 집단별 분석 id.
- ``issues``: 계획할 수 없거나 주의할 상황 (코드는 planner.common 문서). 조용히 빼지 않는다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

import modelspec
from modelspec.canonical import canonical
from statcore.process import models as pm

from planner import locate
from planner.common import MappingInfo, canonical_json, finish_request, group_dict, issue, sha256
from planner.settings import code_key, normalize_settings

PLAN_FORMAT = "planner.plan.v1"
MEDIATION_MODELS = (4, 6)
MODERATION_MODELS = (1, 2, 3)
NO_INDEX_MODELS = frozenset({58, 59, 92})


@dataclass(frozen=True)
class Plan:
    settings: dict
    analyses: tuple[dict, ...] = ()
    links: tuple[dict, ...] = ()
    issues: tuple[dict, ...] = ()
    sources: dict = field(default_factory=dict)
    match: dict = field(default_factory=dict)

    def body(self) -> dict:
        return {
            "format": PLAN_FORMAT,
            "settings": self.settings,
            "sources": self.sources,
            "match": self.match,
            "analyses": [dict(a) for a in self.analyses],
            "links": [dict(x) for x in self.links],
            "issues": [dict(i) for i in self.issues],
        }

    @property
    def hash(self) -> str:
        return sha256(self.body())

    def to_dict(self) -> dict:
        return {**self.body(), "hash": self.hash}

    def canonical_json(self) -> str:
        return canonical_json(self.to_dict())

    @classmethod
    def from_dict(cls, d: Mapping) -> Plan:
        if d.get("format") != PLAN_FORMAT:
            raise ValueError(f"계획 형식이 아님: {d.get('format')!r}")
        plan = cls(settings=dict(d["settings"]), analyses=tuple(dict(a) for a in d["analyses"]),
                   links=tuple(dict(x) for x in d["links"]), issues=tuple(dict(i) for i in d["issues"]),
                   sources=dict(d.get("sources") or {}), match=dict(d.get("match") or {}))
        if "hash" in d and d["hash"] != plan.hash:
            raise ValueError("계획 해시가 내용과 다름")
        return plan

    def analysis(self, analysis_id: str) -> dict:
        for a in self.analyses:
            if a["id"] == analysis_id:
                return a
        raise KeyError(analysis_id)

    def link(self, hypothesis_id: str) -> dict | None:
        for x in self.links:
            if x["hypothesis"] == hypothesis_id:
                return x
        return None


# ---------------------------------------------------------------------------
# 입력 읽기
# ---------------------------------------------------------------------------


def _hypotheses_doc(hypotheses) -> tuple[dict | None, dict, dict]:
    """(가설 목록 dict, criteria, overrides). 가설 문서 본문 또는 HypothesisList(.to_dict()) 를 받는다."""
    if hypotheses is None:
        return None, {}, {}
    if hasattr(hypotheses, "to_dict"):
        hypotheses = hypotheses.to_dict()
    if "hypotheses" in hypotheses and "items" not in hypotheses:
        return (dict(hypotheses["hypotheses"]), dict(hypotheses.get("criteria") or {}),
                dict(hypotheses.get("overrides") or {}))
    return dict(hypotheses), {}, {}


def _walk(items, parent=None):
    for it in items:
        yield it, parent
        yield from _walk(it.get("children") or [], it)


@dataclass
class _Leaf:
    item: dict
    parent: dict | None

    @property
    def id(self) -> str:
        return self.item["id"]


class _Builder:
    def __init__(self, graph, hl: dict | None, criteria: dict, mapping: MappingInfo, s: dict):
        self.graph = graph
        self.hl = hl
        self.criteria = criteria
        self.mapping = mapping
        self.s = s
        self.issues: list[dict] = []
        self.analyses: list[dict] = []  # 기준 분석 (집단 복제 전)
        self.by_hash: dict[str, dict] = {}
        self.links: list[dict] = []
        self.match = modelspec.match(graph)
        self.subs = mapping.sub_factors
        exps = modelspec.expand(graph)
        self.expansions = exps if len(exps) > 1 else None

    # ---- 변수 ----
    def gvar(self, node_id: str) -> str:
        return self.graph.node(node_id).variable

    def leaf_vars(self, leaf: _Leaf) -> dict[str, str]:
        it = leaf.item
        return {n: v for n, v in zip(it["nodes"], it["variables"])}

    def var(self, leaf_map: dict, node_id: str) -> str:
        return leaf_map.get(node_id, self.gvar(node_id))

    def siblings(self, leaf_map: dict, node_id: str) -> list[str]:
        """동시 투입: node 가 하위요인으로 바뀌었으면 같은 변수의 나머지 하위요인."""
        if self.s["sub_factor_entry"] != "simultaneous":
            return []
        base = self.gvar(node_id)
        v = leaf_map.get(node_id, base)
        if v == base or base not in self.subs:
            return []
        return [x for x in self.subs[base] if x != v]

    def moderator_kind(self, var: str) -> str:
        if var in self.s["multicategorical"]:
            return "multicategorical"
        if self.mapping.is_scale(var):
            return "continuous"
        derived = self.mapping.column_kind(var)
        if derived is not None:
            return derived
        return "assumed"

    def mcw(self, var: str) -> int:
        code = self.s["multicategorical"].get(var)
        if code is None:
            code = 1
            d = self.mapping.columns.get(var, {}).get("derived", {})
            self.issues.append(issue("multicategorical_reference", "info", variable=var,
                                     reference_code=d.get("reference_code"), codes=list(d.get("codes") or []),
                                     mcw=code))
        return code

    # ---- 요청 ----
    def process_request(self, model: int, *, x, y, m=(), w=None, z=None, cov=()) -> dict:
        req = {"type": "process", "model": model, "x": x, "y": y, "m": list(m), "cov": list(dict.fromkeys(cov))}
        mods = [v for v in (w, z) if v is not None]
        if w is not None:
            req["w"] = w
        if z is not None:
            req["z"] = z
        if mods:
            req["center"] = self.s["center"]
            kinds = {v: self.moderator_kind(v) for v in mods}
            if any(k == "continuous" for k in kinds.values()) and self.s["moments"]:
                req["moments"] = True
            if model == 1 and kinds.get(w) == "continuous":
                req["jn"] = True
            mc = [self.mcw(v) for v in mods if kinds[v] == "multicategorical"]
            if mc:
                req["mcw"] = mc[0]
            for v, k in kinds.items():
                if k == "assumed":
                    self.issues.append(issue("moderator_kind_assumed", "warning", variable=v))
        if model >= 4:
            req["boot"] = self.s["boot"]
            req["conf"] = self.s["conf"]
            if model in MEDIATION_MODELS:
                req["total"] = True
            if model == 4:
                req["normal"] = True
        elif self.s["conf"] != 95:
            req["conf"] = self.s["conf"]
        return req

    def plan_analysis(self, request: dict, used_by: str, purpose: str, *, separately: bool,
                      section: str = "hypotheses") -> str:
        norm, h = finish_request(request, self.s["project_seed"], None)
        entry = self.by_hash.get(h)
        if entry is None:
            prefix = "A" if section == "hypotheses" else "S"
            n = sum(1 for a in self.analyses if a["section"] == section) + 1
            entry = {"id": f"{prefix}{n:03d}", "section": section, "purpose": purpose, "request": norm,
                     "group": None, "request_hash": h, "used_by": [], "separately_estimated": separately,
                     "base": None}
            self.analyses.append(entry)
            self.by_hash[h] = entry
        if used_by and used_by not in entry["used_by"]:
            entry["used_by"].append(used_by)
        return entry["id"]

    # ---- 가설 ----
    def criterion(self, leaf: _Leaf) -> str:
        own = (self.criteria.get(leaf.id) or {}).get("method")
        up = (self.criteria.get(leaf.parent["id"]) or {}).get("method") if leaf.parent else None
        return own or up or self.s["mediation_criterion"]

    def multi_index_rule(self, leaf: _Leaf) -> str:
        own = (self.criteria.get(leaf.id) or {}).get("multi_index_rule")
        up = (self.criteria.get(leaf.parent["id"]) or {}).get("multi_index_rule") if leaf.parent else None
        return own or up or "any"

    def leaves(self) -> list[_Leaf]:
        out = []
        for item in self.hl.get("items", []):
            kids = item.get("children") or []
            if self.s["unit"] == "sub_factor" and kids:
                out.extend(_Leaf(c, item) for c in kids)
                continue
            if self.s["unit"] == "sub_factor" and any(self.gvar(n) in self.subs for n in item["nodes"]
                                                      if self._known(n)):
                self.issues.append(issue("sub_factors_not_expanded", "warning", hypothesis=item["id"]))
            out.append(_Leaf(item, None))
        return out

    def _known(self, node_id: str) -> bool:
        try:
            self.graph.node(node_id)
        except KeyError:
            return False
        return True

    def _contexts(self) -> list[tuple[dict, object, object]]:
        """[(ref, graph, match)] — 나눈 그래프들 (여럿이 아니면 그래프 자신 하나)."""
        if self.expansions is None:
            return [(None, self.graph, self.match)]
        return [(e.ref(), e.graph, e.match) for e in self.expansions]

    def _use(self, graph, match) -> None:
        self.graph, self.match = graph, match
        self.canon = canonical(match.model, match.n_mediators) if match.status == "matched" else None
        self.amap = dict(match.assignment or {})
        self.rmap = {v: k for k, v in self.amap.items()}  # 노드 id → 역할

    def _context_for(self, item: dict):
        ctxs = self._contexts()
        if len(ctxs) == 1:
            return ctxs[0]
        ref = item.get("expansion")
        for c in ctxs:
            if ref is not None and c[0] == {"x": ref.get("x"), "y": ref.get("y")}:
                return c
        for c in ctxs:
            ids = {n.id for n in c[1].nodes}
            if all(n in ids for n in item["nodes"]):
                return c
        return None

    def _check_columns(self) -> None:
        for n in self.root.nodes:
            col = self.mapping.columns.get(n.variable)
            if col is None:
                continue
            if col["type"] != n.role:
                self.issues.append(issue("column_role_mismatch", "warning", node=n.id, variable=n.variable,
                                         role=n.role, type=col["type"]))

    def build(self) -> None:
        self.root = self.graph
        self._check_columns()
        if self.expansions is not None:
            self._build_expanded()
            return
        status = self.match.status
        if status not in ("matched", "regression"):
            self.issues.append(issue("model_not_matched", "error", status=status,
                                     errors=[dict(e) for e in self.match.errors]))
            return
        if self.hl is None or not self.hl.get("items"):
            if self.hl is not None and self.hl.get("status") == "error":
                self.issues.append(issue("hypotheses_invalid", "error", errors=list(self.hl.get("errors") or [])))
            else:
                self.issues.append(issue("no_hypotheses", "info"))
            return
        if self.hl.get("status") != "ok":
            self.issues.append(issue("hypotheses_invalid", "error", errors=list(self.hl.get("errors") or [])))
            return
        self._use(self.graph, self.match)
        self._plan_leaves(self.leaves())

    def _hypotheses_ok(self) -> bool:
        if self.hl is None or not self.hl.get("items"):
            if self.hl is not None and self.hl.get("status") == "error":
                self.issues.append(issue("hypotheses_invalid", "error", errors=list(self.hl.get("errors") or [])))
            else:
                self.issues.append(issue("no_hypotheses", "info"))
            return False
        if self.hl.get("status") != "ok":
            self.issues.append(issue("hypotheses_invalid", "error", errors=list(self.hl.get("errors") or [])))
            return False
        return True

    def _build_expanded(self) -> None:
        bad = set()
        for ref, _g, m in self._contexts():
            if m.status not in ("matched", "regression"):
                bad.add((ref["x"], ref["y"]))
                self.issues.append(issue("expansion_not_matched", "error", x=ref["x"], y=ref["y"], status=m.status,
                                         errors=[dict(e) for e in m.errors]))
        if not self._hypotheses_ok():
            return
        for leaf in self.leaves():
            ctx = self._context_for(leaf.parent or leaf.item)
            if ctx is None:
                self.issues.append(issue("unknown_hypothesis_node", "error", hypothesis=leaf.id,
                                         nodes=list(leaf.item["nodes"])))
                self.links.append(self._empty_link(leaf, "unknown_hypothesis_node"))
                continue
            ref, g, m = ctx
            if (ref["x"], ref["y"]) in bad:
                self.links.append(self._empty_link(leaf, "expansion_not_matched"))
                continue
            self._use(g, m)
            self._plan_leaves([leaf])
        self._use(self.root, modelspec.match(self.root))

    def _plan_leaves(self, leaves) -> None:
        for leaf in leaves:
            bad = [n for n in leaf.item["nodes"] if not self._known(n)]
            if bad:
                self.issues.append(issue("unknown_hypothesis_node", "error", hypothesis=leaf.id, nodes=bad))
                self.links.append(self._empty_link(leaf, "unknown_hypothesis_node"))
                continue
            handler = {"direct": self.direct, "mediation": self.mediation, "moderation": self.moderation,
                       "moderated_mediation": self.moderated_mediation}.get(leaf.item["kind"])
            if handler is None:
                self.issues.append(issue("unsupported_kind", "error", hypothesis=leaf.id, kind=leaf.item["kind"]))
                self.links.append(self._empty_link(leaf, "unsupported_kind"))
                continue
            link = handler(leaf)
            if link is not None:
                self.links.append(link)

    def _link(self, leaf: _Leaf, analysis_id: str | None, locator: dict | None, *, criterion=None,
              separately=False, method=None, model=None, decision=None) -> dict:
        return {
            "hypothesis": leaf.id,
            "parent": None if leaf.parent is None else leaf.parent["id"],
            "kind": leaf.item["kind"],
            "analysis": analysis_id,
            "locator": locator,
            "criterion": criterion,
            "multi_index_rule": self.multi_index_rule(leaf),
            "separately_estimated": separately,
            "method": method,
            "model": model,
            "decision": decision,
            "groups": [],
        }

    def _empty_link(self, leaf: _Leaf, reason: str) -> dict:
        return {**self._link(leaf, None, None), "decision": {"not_planned": reason}}

    def _mismatch(self, leaf: _Leaf, what: str) -> dict:
        self.issues.append(issue("hypothesis_structure_mismatch", "error", hypothesis=leaf.id, what=what))
        return self._empty_link(leaf, "hypothesis_structure_mismatch")

    def _matched_args(self, lm: dict, extra_cov=()) -> dict:
        """대응한 모형의 인자를 이 항목의 변수로 바꾼 것."""
        a = self.amap

        def v(role):
            return self.var(lm, a[role]) if role in a and not str(a[role]).startswith("<") else None

        ms = [v(r) for r in self.canon.mediators]
        cov = [n.variable for n in self.graph.by_role("COV")] + list(extra_cov)
        return {"x": v("X"), "y": v("Y"), "m": ms, "w": v("W"), "z": v("Z"), "cov": cov}

    def _x_siblings(self, lm: dict) -> list[str]:
        if "X" not in self.amap:
            return []
        return self.siblings(lm, self.amap["X"])

    # ---- direct ----
    def direct(self, leaf: _Leaf) -> dict:
        lm = self.leaf_vars(leaf)
        src, dst = leaf.item["nodes"]
        if self.match.status == "regression":
            xs_nodes = [n.id for n in self.graph.by_role("X")]
            if src not in xs_nodes:
                return self._mismatch(leaf, "regression_path")
            preds: list[str] = []
            for xn in xs_nodes:
                base = self.gvar(xn)
                if self.s["sub_factor_entry"] == "simultaneous" and leaf.parent is not None and base in self.subs:
                    preds.extend(self.subs[base])  # 하위요인 전부를 한 회귀식에 (표 4-19 방식)
                else:
                    preds.append(self.var(lm, xn))
            covs = [n.variable for n in self.graph.by_role("COV")]
            blocks = [covs, preds] if covs else [preds]
            req = {"type": "regression", "dv": self.var(lm, dst), "blocks": blocks}
            aid = self.plan_analysis(req, leaf.id, "hypothesis", separately=False)
            return self._link(leaf, aid, locate.regression(len(blocks), self.var(lm, src)),
                              method="regression")
        rs, rt = self.rmap.get(src), self.rmap.get(dst)
        if (rs, rt) not in self.canon.paths:
            return self._mismatch(leaf, "path")
        args = self._matched_args(lm, self._x_siblings(lm))
        req = self.process_request(self.canon.model, **args)
        aid = self.plan_analysis(req, leaf.id, "hypothesis", separately=False)
        if any((m.source, m.target) == (rs, rt) for m in self.canon.moderations):
            self.issues.append(issue("conditional_main_effect", "info", hypothesis=leaf.id))
        return self._link(leaf, aid, locate.coefficient(locate.eq_id(rt), self.var(lm, src)),
                          method="process", model=self.canon.model)

    # ---- mediation ----
    def mediation(self, leaf: _Leaf) -> dict:
        lm = self.leaf_vars(leaf)
        roles = tuple(self.rmap.get(n) for n in leaf.item["nodes"])
        path = next((p for p in self.canon.indirect if p.roles == roles), None) if self.canon else None
        if path is None:
            return self._mismatch(leaf, "indirect_path")
        crit = self.criterion(leaf)
        nodes = leaf.item["nodes"]
        x, ms, y = self.var(lm, nodes[0]), [self.var(lm, n) for n in nodes[1:-1]], self.var(lm, nodes[-1])
        cov = [n.variable for n in self.graph.by_role("COV")] + self._x_siblings(lm)
        drawn = self.canon.model
        if crit == "baron_kenny":
            if len(ms) != 1:
                self.issues.append(issue("baron_kenny_single_mediator_only", "error", hypothesis=leaf.id))
                return {**self._empty_link(leaf, "baron_kenny_single_mediator_only"), "criterion": crit}
            separately = not (drawn == 4 and self.canon.n_mediators == 1)
            req = {"type": "baron_kenny", "x": x, "m": ms[0], "y": y, "cov": cov}
            aid = self.plan_analysis(req, leaf.id, "hypothesis", separately=separately)
            if separately:
                self.issues.append(issue("separately_estimated", "info", hypothesis=leaf.id, drawn_model=drawn,
                                         method="baron_kenny"))
            return self._link(leaf, aid, locate.baron_kenny(), criterion=crit, separately=separately,
                              method="baron_kenny", decision={"drawn_model": drawn} if separately else None)
        if drawn in MEDIATION_MODELS:
            args = self._matched_args(lm, self._x_siblings(lm))
            model, key, separately, decision = drawn, path.key, False, None
        else:
            model = 4 if len(ms) == 1 else 6
            sub = canonical(model, len(ms))
            want = ("X", *[f"M{i}" for i in range(1, len(ms) + 1)], "Y")
            key = next(p.key for p in sub.indirect if p.roles == want)
            args = {"x": x, "y": y, "m": ms, "cov": cov}
            separately = True
            decision = {"drawn_model": drawn, "estimated_model": model, "drawn_path": path.key,
                        "reason": "unconditional_indirect_effect"}
            self.issues.append(issue("separately_estimated", "info", hypothesis=leaf.id, drawn_model=drawn,
                                     estimated_model=model))
        req = self.process_request(model, **args)
        aid = self.plan_analysis(req, leaf.id, "hypothesis", separately=separately)
        if crit == "sobel" and model != 4:
            self.issues.append(issue("sobel_unavailable", "warning", hypothesis=leaf.id, model=model))
        if crit == "bootstrap" and self.s["boot"] == 0:
            self.issues.append(issue("bootstrap_off", "warning", hypothesis=leaf.id))
        return self._link(leaf, aid, locate.indirect(key, crit), criterion=crit, separately=separately,
                          method="process", model=model, decision=decision)

    # ---- moderation ----
    def moderation(self, leaf: _Leaf) -> dict:
        lm = self.leaf_vars(leaf)
        roles = [self.rmap.get(n) for n in leaf.item["nodes"]]
        mods, (rs, rt) = roles[:-2], roles[-2:]
        mod = next((m for m in self.canon.moderations
                    if (m.source, m.target) == (rs, rt) and set(m.moderators) == set(mods)), None) \
            if self.canon else None
        if mod is None:
            return self._mismatch(leaf, "moderation")
        drawn = self.canon.model
        src_node, dst_node = leaf.item["nodes"][-2:]
        mod_vars = [self.var(lm, n) for n in leaf.item["nodes"][:-2]]
        if drawn in MODERATION_MODELS:
            args = self._matched_args(lm, self._x_siblings(lm))
            req = self.process_request(drawn, **args)
            eq = locate.eq_id(rt)
            terms = dict(pm.equations_for(drawn, self.canon.n_mediators))[rt]
            label = locate.interaction_label(mod.term, self.canon.n_mediators)
            multicat = any(self.moderator_kind(v) == "multicategorical" for v in (args["w"], args["z"]) if v)
            product = None if multicat else locate.product_name(terms, mod.term)
            aid = self.plan_analysis(req, leaf.id, "hypothesis", separately=False)
            lower = drawn == 3 and len(mod.moderators) == 1  # 3원 상호작용이 있는 식의 2원 곱항
            if lower:
                self.issues.append(issue("conditional_main_effect", "info", hypothesis=leaf.id, term=mod.term))
            return self._link(leaf, aid, locate.interaction(eq, label, product, change_row=not lower),
                              method="process", model=drawn)
        if len(mods) != 1:
            return self._mismatch(leaf, "three_way_moderation")
        terms = dict(pm.equations_for(drawn, self.canon.n_mediators))[rt]
        others = [t for t in terms if "*" not in t and t not in (rs, *pm.MODERATORS)]
        a = self.amap
        cov = [self.var(lm, a[t]) for t in others] + [n.variable for n in self.graph.by_role("COV")]
        if rs == "X":
            cov += self._x_siblings(lm)
        req = self.process_request(1, x=self.var(lm, src_node), y=self.var(lm, dst_node), w=mod_vars[0], cov=cov)
        aid = self.plan_analysis(req, leaf.id, "hypothesis", separately=True)
        multicat = self.moderator_kind(mod_vars[0]) == "multicategorical"
        self.issues.append(issue("separately_estimated", "info", hypothesis=leaf.id, drawn_model=drawn,
                                 estimated_model=1))
        return self._link(leaf, aid, locate.interaction("y", "X*W", None if multicat else "Int_1"),
                          separately=True, method="process", model=1,
                          decision={"drawn_model": drawn, "estimated_model": 1, "drawn_term": mod.term,
                                    "reason": "moderation_of_single_path"})

    # ---- moderated mediation ----
    def moderated_mediation(self, leaf: _Leaf) -> dict:
        lm = self.leaf_vars(leaf)
        nodes = leaf.item["nodes"]
        chain = tuple(self.rmap.get(n) for n in nodes if self.rmap.get(n) not in pm.MODERATORS)
        path = next((p for p in self.canon.indirect if p.roles == chain and p.moderated), None) \
            if self.canon else None
        if path is None:
            return self._mismatch(leaf, "moderated_indirect_path")
        drawn = self.canon.model
        args = self._matched_args(lm, self._x_siblings(lm))
        req = self.process_request(drawn, **args)
        aid = self.plan_analysis(req, leaf.id, "hypothesis", separately=False)
        w_kind = self.moderator_kind(args["w"])
        has_index = drawn not in NO_INDEX_MODELS or w_kind != "continuous"
        if not has_index:
            self.issues.append(issue("no_index_for_model", "info", hypothesis=leaf.id, model=drawn))
        if self.s["boot"] == 0:
            self.issues.append(issue("bootstrap_required", "error", hypothesis=leaf.id))
        return self._link(leaf, aid, locate.index(path.key, w_kind, has_index), method="process", model=drawn,
                          decision=None if has_index else {"user_judgement": "no_index_for_model"})


# ---------------------------------------------------------------------------
# 비교 집단
# ---------------------------------------------------------------------------
# 비교 집단 모드 (계획서 4.8): 분석마다 집단 코드별 복제본 ``<id>-g<코드>`` 을 만든다.
# - 비교 집단 변수를 W·Z(조절 회귀의 W)로 쓰는 분석: 복제하지 않음 (comparison_group_blocked + excluded)
# - t 검정 집단·분산분석 요인·교차표·EXAMINE BY 가 그 변수: 복제하지 않음 (not_replicated + excluded)
# - 요인분석·Harman: group_efa 가 아니면 전체 표본만 (excluded measurement_model)
# - settings.comparison_sizes 가 있으면: n < 30 → group_small (경고, 계획은 함),
#   n ≤ 예측변수 수 + 1 (회귀·조절 회귀·Baron–Kenny·PROCESS) → 그 집단의 그 분석은 계획하지 않음
#   (group_too_small; 가설 연결의 groups 에 {"value", "analysis": None, "not_planned": "group_too_small"})


def _exclusion(request: dict, g: str, group_efa: bool) -> str | None:
    t = request["type"]
    if t == "process" and g in (request.get("w"), request.get("z")):
        return "moderator"
    if t == "moderated_regression" and g == request.get("w"):
        return "moderator"
    if t in ("crosstabs",) and g in request["rows"] + request["columns"]:
        return "own_variable"
    if t == "ttest_independent" and request["group"] == g:
        return "own_variable"
    if t == "oneway" and request["factor"] == g:
        return "own_variable"
    if t == "examine" and request.get("by") == g:
        return "own_variable"
    if t in ("factor", "harman") and not group_efa:
        return "measurement_model"
    return None


MIN_GROUP_N = 30  # 계획서 4.8: 집단 n < 30 이면 경고


def _predictors(request: dict) -> tuple[int | None, bool]:
    """(회귀식의 예측변수 수 최댓값, 하한인지). 회귀 계열이 아니면 (None, False)."""
    t = request["type"]
    if t == "regression":
        return sum(len(b) for b in request["blocks"]), False
    if t == "moderated_regression":
        return 3, False
    if t == "baron_kenny":
        return 2 + len(request.get("cov") or []), False
    if t == "process":
        n_cov = len(request.get("cov") or [])
        eqs = pm.equations_for(request["model"], len(request.get("m") or []))
        return max(len(terms) for _eq, terms in eqs) + n_cov, bool(request.get("mcw"))
    return None, False


def _replicate_role(request: dict, g: str) -> tuple[str | None, str | None]:
    """비교 집단 변수의 쓰임: ("blocked", 역할) / ("not_replicated", 역할) / (None, None)."""
    t = request["type"]
    if t == "process":
        for role in ("w", "z"):
            if request.get(role) == g:
                return "blocked", role
    if t == "moderated_regression" and request.get("w") == g:
        return "blocked", "w"
    if t == "ttest_independent" and request["group"] == g:
        return "not_replicated", "group"
    if t == "oneway" and request["factor"] == g:
        return "not_replicated", "factor"
    if t == "crosstabs" and g in request["rows"] + request["columns"]:
        return "not_replicated", "crosstabs"
    if t == "examine" and request.get("by") == g:
        return "not_replicated", "by"
    return None, None


def _code_suffix(code, i: int) -> str:
    return f"g{int(code)}" if float(code).is_integer() and code >= 0 else f"g{i}"


def _group_copies(analyses: list[dict], s: dict, issues: list[dict]) -> list[dict]:
    g, codes = s["comparison_group"], s["comparison_codes"]
    if g is None:
        return []
    if not codes:
        issues.append(issue("comparison_codes_missing", "error", variable=g))
        return []
    sizes = s.get("comparison_sizes")
    if sizes is None:
        issues.append(issue("comparison_sizes_missing", "warning", variable=g))
    else:
        for code in codes:
            n = sizes[code_key(code)]
            if n < MIN_GROUP_N:
                issues.append(issue("group_small", "warning", variable=g, value=code, n=n, threshold=MIN_GROUP_N))
    out = []
    for a in analyses:
        req = dict(a["request"])
        kind, role = _replicate_role(req, g)
        if kind == "blocked":
            issues.append(issue("comparison_group_blocked", "warning", analysis=a["id"], role=role, variable=g))
        elif kind == "not_replicated":
            issues.append(issue("comparison_group_not_replicated", "info", analysis=a["id"], role=role,
                                variable=g))
        if req["type"] == "frequencies" and g in req["variables"]:
            issues.append(issue("comparison_group_excluded", "info", analysis=a["id"], reason="own_variable",
                                variable=g))
            req["variables"] = [v for v in req["variables"] if v != g]
            if not req["variables"]:
                continue
        reason = _exclusion(req, g, s["group_efa"])
        if reason is not None:
            issues.append(issue("comparison_group_excluded", "info", analysis=a["id"], reason=reason))
            continue
        if req.get("type") == "process":
            req.pop("seed", None)
        n_pred, lower = _predictors(req)
        for i, code in enumerate(codes, start=1):
            n = None if sizes is None else sizes[code_key(code)]
            if n is not None and n_pred is not None and n <= n_pred + 1:
                issues.append(issue("group_too_small", "warning", analysis=a["id"], variable=g, value=code, n=n,
                                    predictors=n_pred, lower_bound=lower))
                a.setdefault("_skipped_groups", []).append({"value": float(code), "analysis": None,
                                                             "not_planned": "group_too_small"})
                continue
            grp = group_dict(g, code)
            norm, h = finish_request(req, s["project_seed"], grp)
            base = {k: v for k, v in a.items() if k != "_skipped_groups"}
            out.append({**base, "id": f"{a['id']}-{_code_suffix(code, i)}", "request": norm, "group": grp,
                        "request_hash": h, "base": a["id"], "used_by": list(a["used_by"])})
    return out


# ---------------------------------------------------------------------------
# 진입점
# ---------------------------------------------------------------------------


def _graph(graph):
    if isinstance(graph, modelspec.Graph):
        return graph
    g, errors = modelspec.load_graph(graph)
    if g is None:
        raise ValueError(f"그래프 형식 오류: {errors}")
    return g


def build_plan(graph, hypotheses, mapping: Mapping | None, settings: Mapping | None = None, *,
               standard: Mapping | None = None, sources: Mapping | None = None) -> Plan:
    """분석 계획 (모듈 문서). standard: ``standard_analyses`` 의 결과 (기본 분석을 함께 계획할 때).

    sources: 계획을 만든 문서의 버전·해시 등 (그대로 계획에 기록; 서버가 '낡음' 판정에 쓴다).
    """
    s = normalize_settings(settings)
    g = _graph(graph)
    hl, criteria, _overrides = _hypotheses_doc(hypotheses)
    info = MappingInfo(mapping)
    b = _Builder(g, hl, criteria, info, s)
    b.build()
    if standard is not None:
        b.issues.extend(dict(i) for i in standard.get("issues", []))
        for entry in standard.get("analyses", []):
            b.plan_analysis(entry["request"], "", entry["purpose"], separately=False, section="standard")
    copies = _group_copies(b.analyses, s, b.issues)
    by_base: dict[str, list[dict]] = {}
    for c in copies:
        by_base.setdefault(c["base"], []).append(c)
    skipped = {a["id"]: a.pop("_skipped_groups") for a in b.analyses if "_skipped_groups" in a}
    links = []
    for link in b.links:
        groups = [{"value": c["group"]["value"], "analysis": c["id"]} for c in by_base.get(link["analysis"], [])]
        groups += skipped.get(link["analysis"], [])
        groups.sort(key=lambda x: x["value"])
        links.append({**link, "groups": groups})
    analyses = []
    for a in b.analyses:
        analyses.append(a)
        analyses.extend(by_base.get(a["id"], []))
    match = b.match.to_dict()
    match_summary = {k: match[k] for k in ("status", "model", "n_mediators", "assignment", "arguments")}
    if b.expansions is not None:
        match_summary["status"] = "expanded"
        match_summary["expansions"] = [e.summary() for e in b.expansions]
    srcs = dict(sources or {})
    srcs.setdefault("graph_sha256", modelspec.canonical_hash(g))
    srcs.setdefault("hypotheses_sha256", None if hl is None else sha256({"h": hl, "c": criteria}))
    srcs.setdefault("mapping_sha256", None if mapping is None else sha256(dict(mapping)))
    return Plan(settings=s, analyses=tuple(analyses), links=tuple(links), issues=tuple(_dedupe(b.issues)),
                sources=srcs, match=match_summary)


def _dedupe(issues: list[dict]) -> list[dict]:
    seen, out = set(), []
    for i in issues:
        key = canonical_json(i)
        if key not in seen:
            seen.add(key)
            out.append(i)
    return out


__all__ = ["PLAN_FORMAT", "Plan", "build_plan"]
