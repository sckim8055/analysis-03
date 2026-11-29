"""계획의 연결(links)로 가설을 판정한다 (가설 ↔ 결과 셀의 연결은 이 모듈 하나뿐).

- ``evaluate(plan, hypotheses, results_by_analysis_id, …)``: 항목마다 (분석 단위가 하위요인이면 자식마다)
  연결된 분석의 결과에서 locator 의 읽기 함수로 근거를 읽어 interpret 규칙으로 판정하고, 자식 판정을
  ``aggregate`` 로 모은다. 결과가 없으면 undetermined (``no_matching_run``), 계획하지 못한 항목은
  undetermined (``not_planned``: 계획 문제 코드는 plan.issues). 수동 판정(overrides)은 자동 판정을 둔 채
  덧씌운다. 비교 집단이 있으면 집단마다 같은 판정을 ``groups`` 에 낸다.
- ``match_runs(plan, runs)``: 실행 목록([{"run_id", "request", "group", "result"}])을 계획의 분석 id 에
  대응시킨다. 요청 해시가 같으면 그 실행, 아니면 분석의 정체(종류·모형·변수 역할·공변량 집합·집단)가
  같은 첫 실행 (부트스트랩 수·시드·표시 옵션은 보지 않음).
- ``verdict_inputs(plan, hypotheses, analysis_ids, result, …)``: 그 결과를 쓰는 가설 항목의 판정 근거 주소.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from interpret.catalog import paragraph_dict, verdict_dict
from interpret.sentences import hypothesis_paragraph
from interpret.verdict import (
    ALPHA,
    LEAF_STATUSES,
    PARENT_STATUSES,
    UNDETERMINED,
    Claim,
    Verdict,
    aggregate,
    judge,
    override,
)
from runner import request_hash

from planner.build import Plan, _hypotheses_doc
from planner.locate import read_evidence

NO_MATCHING_RUN = "no_matching_run"
NOT_PLANNED = "not_planned"


def _plan(plan) -> Plan:
    return plan if isinstance(plan, Plan) else Plan.from_dict(plan)


def _undetermined(item: Mapping, reason: str) -> Verdict:
    return Verdict(item["id"], item["kind"], UNDETERMINED, UNDETERMINED, None, reason, (),
                   expected=item.get("expected"))


def _apply_override(verdict, overrides: Mapping, allowed):
    hid = verdict.claim_id if isinstance(verdict, Verdict) else verdict.id
    o = overrides.get(hid)
    if o is None:
        return verdict
    if o.get("status") not in allowed:
        raise ValueError(f"가설 {hid}: 수동 판정 status 는 {allowed} 중 하나 ({o.get('status')!r})")
    return override(verdict, o["status"], o.get("reason", ""))


def judge_link(item: Mapping, link: Mapping | None, result: dict | None, alpha: float = ALPHA) -> Verdict:
    """항목 하나를 연결과 결과로 판정한다."""
    if link is None or link.get("analysis") is None or link.get("locator") is None:
        return _undetermined(item, NOT_PLANNED)
    if result is None:
        return _undetermined(item, NO_MATCHING_RUN)
    ev = read_evidence(link["locator"], result)
    method = link["criterion"] if item["kind"] == "mediation" else None
    claim = Claim(item["id"], item["kind"], ev, item.get("expected"), alpha, method=method,
                  multi_index_rule=link.get("multi_index_rule") or "any")
    return judge(claim)


def _criteria_out(link: Mapping | None, item: Mapping) -> dict:
    method = None
    if item["kind"] == "mediation":
        method = (link or {}).get("criterion") or "bootstrap"
    return {"method": method, "multi_index_rule": (link or {}).get("multi_index_rule") or "any"}


def _leaf_out(item, link, results, run_ids, overrides, alpha, analysis_key="analysis"):
    aid = None if link is None else link.get(analysis_key)
    v = judge_link(item, link, None if aid is None else results.get(aid), alpha)
    return _apply_override(v, overrides, LEAF_STATUSES), aid, (run_ids or {}).get(aid)


def _link_extra(link: Mapping | None) -> dict:
    if link is None:
        return {"analysis_id": None, "separately_estimated": False, "criterion": None, "locator": None,
                "decision": None}
    return {"analysis_id": link.get("analysis"), "separately_estimated": bool(link.get("separately_estimated")),
            "criterion": link.get("criterion"), "locator": link.get("locator"), "decision": link.get("decision")}


def _group_link(link: Mapping | None, value) -> dict | None:
    if link is None:
        return None
    for g in link.get("groups") or []:
        if g["value"] == value:
            return {**link, "analysis": g["analysis"]}
    return {**link, "analysis": None}


def evaluate(plan, hypotheses, results_by_analysis_id: Mapping, *, run_ids: Mapping | None = None,
             overrides: Mapping | None = None, alpha: float = ALPHA) -> list[dict]:
    """가설 목록 순서의 판정: [{"id", "kind", "text", "method", "multi_index_rule", "verdict", "run_id",
    "analysis_id", "separately_estimated", "criterion", "locator", "decision", "children", "paragraph",
    "groups"}]. groups: 비교 집단 코드마다 {"value", "verdict", "children", "paragraph"}."""
    p = _plan(plan)
    hl, _criteria, doc_overrides = _hypotheses_doc(hypotheses)
    overrides = dict(doc_overrides if overrides is None else overrides)
    results = dict(results_by_analysis_id)
    links = {x["hypothesis"]: x for x in p.links}
    codes = list(p.settings.get("comparison_codes") or []) if p.settings.get("comparison_group") else []
    out = []
    for item in (hl or {}).get("items", []):
        children = item.get("children") or []
        use_children = bool(children) and any(c["id"] in links for c in children)

        def one(link_of, ovr):
            if use_children:
                leaves, child_out = [], []
                for child in children:
                    link = link_of(links.get(child["id"]))
                    v, aid, rid = _leaf_out(child, link, results, run_ids, ovr, alpha)
                    leaves.append(v)
                    child_out.append({"id": child["id"], "text": child.get("text"), **_criteria_out(link, child),
                                      "verdict": verdict_dict(v), "run_id": rid, **_link_extra(link)})
                verdict = _apply_override(aggregate(item["id"], leaves), ovr, PARENT_STATUSES)
                return verdict, None, child_out, _link_extra(None), _criteria_out(
                    link_of(links.get(children[0]["id"])), item)
            link = link_of(links.get(item["id"]))
            v, _aid, rid = _leaf_out(item, link, results, run_ids, ovr, alpha)
            return v, rid, [], _link_extra(link), _criteria_out(link, item)

        verdict, rid, child_out, extra, crit = one(lambda x: x, overrides)
        groups = []
        for code in codes:
            gv, grid, gchildren, gextra, _ = one(lambda x, c=code: _group_link(x, float(c)), {})
            groups.append({"value": code, "verdict": verdict_dict(gv), "run_id": grid, "children": gchildren,
                           "analysis_id": gextra["analysis_id"], "paragraph": paragraph_dict(hypothesis_paragraph(gv))})
        out.append({"id": item["id"], "kind": item["kind"], "text": item.get("text"), **crit,
                    "verdict": verdict_dict(verdict), "run_id": rid, **extra, "children": child_out,
                    "paragraph": paragraph_dict(hypothesis_paragraph(verdict)), "groups": groups})
    return out


# ---------------------------------------------------------------------------
# 실행 ↔ 분석 대응
# ---------------------------------------------------------------------------


def identity(request: Mapping, group: Mapping | None = None) -> tuple:
    """분석의 정체: 같은 모형·변수 역할이면 같다 (boot, seed, total, normal, stand 같은 옵션은 보지 않음)."""
    t = request.get("type")
    g = None if group is None else (group["variable"], float(group["value"]))
    if t == "process":
        return (t, request.get("model"), request.get("x"), tuple(request.get("m") or ()), request.get("y"),
                request.get("w"), request.get("z"), frozenset(request.get("cov") or ()), g)
    if t == "regression":
        flat = frozenset(v for b in request.get("blocks") or [] for v in b)
        return (t, request.get("dv"), flat, g)
    if t == "baron_kenny":
        return (t, request.get("x"), request.get("m"), request.get("y"), frozenset(request.get("cov") or ()), g)
    return (t, request_hash(request, group))


def match_runs(plan, runs: Sequence[Mapping]) -> dict[str, Mapping]:
    """{분석 id: 실행}. 실행 하나가 여러 분석에 맞을 수 있다 (같은 정체)."""
    p = _plan(plan)
    out: dict[str, Mapping] = {}
    for a in p.analyses:
        exact = [r for r in runs if request_hash(r["request"], r.get("group")) == a["request_hash"]]
        if exact:
            out[a["id"]] = exact[0]
            continue
        want = identity(a["request"], a.get("group"))
        same = [r for r in runs if identity(r["request"], r.get("group")) == want]
        if same:
            out[a["id"]] = same[0]
    return out


def verdict_inputs(plan, hypotheses, analysis_ids: Sequence[str], result: dict, alpha: float = ALPHA) -> list[dict]:
    """이 결과(분석 id 들의 결과)를 쓰는 항목마다 판정 근거: [{"id", "kind", "expected", "method",
    "multi_index_rule", "analysis_id", "locator", "evidence"}] (가설 목록 순서)."""
    p = _plan(plan)
    hl, _c, _o = _hypotheses_doc(hypotheses)
    ids = set(analysis_ids)
    links = {x["hypothesis"]: x for x in p.links}
    out = []

    def walk(items):
        for item in items:
            link = links.get(item["id"])
            if link is not None and link.get("analysis") in ids and link.get("locator") is not None:
                v = judge_link(item, link, result, alpha)
                out.append({"id": item["id"], "kind": item["kind"], "expected": item.get("expected"),
                            **_criteria_out(link, item), "analysis_id": link["analysis"],
                            "locator": link["locator"], "evidence": list(v.evidence)})
            walk(item.get("children") or [])

    walk((hl or {}).get("items", []))
    return out
