"""modelspec 가설 항목 + 분석 결과 → 판정 (T-16b 서버가 쓰는 덧붙인 도우미, 통계 계산 없음).

가설 항목(``modelspec.HypothesisItem.to_dict()``)의 ``analysis`` 는 분석 방법·인자와 기호 참조
(``read``)를 가진다. 이 모듈은
1. ``matches(analysis, request)``: 실행한 요청(repro 정규화 요청)이 그 항목의 분석인지 본다.
   - process: 요청 type process, model 같음, y·x·w·z 같음, m 순서까지 같음, cov 집합 같음
   - regression: 요청 type regression, dv = y, 블록을 모두 합친 예측변수 집합 = predictors
2. ``claim(item, request, result, alpha)``: 첫 번째 read 참조를 interpret.evidence 의 읽기 함수로
   옮겨 Claim 을 만든다.
   - coefficient: PROCESS 는 식 역할(Y, M1 …)을 식 id(y, m1 …)로, 항 역할을 결과 options 의 변수로
     바꿔 ``eq_<eq>_coefficients`` 를 읽는다. 회귀는 마지막 단계의 계수 (항 = 변수 이름).
   - indirect: 판정 기준은 항목 설정의 ``method`` (bootstrap 기본 / sobel / baron_kenny; Claim.method).
     기준의 근거가 결과에 없으면 interpret 규칙대로 undetermined (``criterion_unavailable``) —
     다른 기준으로 대신하지 않는다.
   - interaction: ``eq_<eq>_interactions`` / index_modmed: ``index_modmed`` (경로; 지수 행이 여럿이면
     항목 설정의 ``multi_index_rule`` any 기본 / all / manual).
3. ``evaluate(hypotheses, runs, overrides, alpha)``: 항목마다 (자식이 있으면 자식마다) 맞는 실행을
   찾아 판정하고 자식 판정을 ``aggregate`` 로 모은다. 맞는 실행이 없으면 undetermined
   (이유 ``no_matching_run``). 수동 판정(overrides: {id: {"status", "reason"}})은 자동 판정을 둔 채
   ``override`` 로 덧씌운다 (자식의 수동 판정은 모으기 전에 적용).
   항목 설정(criteria: {id: {"method", "multi_index_rule"}})은 자식에 없으면 부모의 것을 쓴다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from interpret import evidence as E
from interpret.catalog import paragraph_dict, verdict_dict
from interpret.sentences import hypothesis_paragraph
from interpret.verdict import (
    ALPHA,
    LEAF_STATUSES,
    MEDIATION_METHODS,
    MULTI_INDEX_RULES,
    PARENT_STATUSES,
    UNDETERMINED,
    Claim,
    Verdict,
    aggregate,
    judge,
    override,
)

NO_MATCHING_RUN = "no_matching_run"
DEFAULT_METHOD = "bootstrap"
DEFAULT_RULE = "any"
UNSUPPORTED_READ = "unsupported_read"


def _role_var(opts: Mapping, role: str) -> str | None:
    m = list(opts.get("m") or [])
    if role in ("X", "W", "Z", "Y"):
        return opts.get(role.lower())
    if role == "M":
        return m[0] if m else None
    if role.startswith("M") and role[1:].isdigit():
        k = int(role[1:]) - 1
        return m[k] if 0 <= k < len(m) else None
    return None


def _eq_id(role: str) -> str:
    return "m1" if role == "M" else role.lower()


def matches(analysis: Mapping, request: Mapping) -> bool:
    method = analysis.get("method")
    args = analysis.get("arguments") or {}
    if method == "process":
        if request.get("type") != "process" or request.get("model") != analysis.get("model"):
            return False
        if any(request.get(k) != args.get(k) for k in ("y", "x", "w", "z")):
            return False
        return list(request.get("m") or []) == list(args.get("m") or []) and \
            sorted(request.get("cov") or []) == sorted(args.get("cov") or [])
    if method == "regression":
        if request.get("type") != "regression" or request.get("dv") != args.get("y"):
            return False
        flat = [v for block in request.get("blocks") or [] for v in block]
        return sorted(flat) == sorted(args.get("predictors") or [])
    return False


def criteria_for(item: Mapping, criteria: Mapping | None, parent: Mapping | None = None) -> dict:
    """항목의 판정 설정 {"method", "multi_index_rule"} (자식 → 부모 → 기본값 순).

    method 는 매개(mediation) 항목에만 있고 (기본 bootstrap), 그 밖의 항목은 None.
    """
    criteria = criteria or {}
    own = dict(criteria.get(item["id"]) or {})
    up = dict(criteria.get(parent["id"]) or {}) if parent is not None else {}
    method = own.get("method") or up.get("method")
    rule = own.get("multi_index_rule") or up.get("multi_index_rule") or DEFAULT_RULE
    if item["kind"] == "mediation":
        method = method or DEFAULT_METHOD
        if method not in MEDIATION_METHODS:
            raise ValueError(f"가설 {item['id']}: method 는 {MEDIATION_METHODS} 중 하나 ({method!r})")
    elif method is not None:
        raise ValueError(f"가설 {item['id']}: method 는 매개 가설에만 씀")
    if rule not in MULTI_INDEX_RULES:
        raise ValueError(f"가설 {item['id']}: multi_index_rule 은 {MULTI_INDEX_RULES} 중 하나 ({rule!r})")
    return {"method": method, "multi_index_rule": rule}


def claim(item: Mapping, request: Mapping, result: dict, alpha: float = ALPHA,
          criteria: Mapping | None = None) -> Claim | None:
    """항목 하나의 Claim (read 참조를 옮길 수 없으면 None). criteria: criteria_for 의 결과."""
    crit = dict(criteria or criteria_for(item, None))
    analysis = item["analysis"]
    reads = analysis.get("read") or []
    if not reads:
        return None
    ref = reads[0]
    out = ref.get("output")
    kind = item["kind"]
    opts = result.get("options", {}) if isinstance(result, dict) else {}
    ev = None
    if analysis.get("method") == "regression" and out == "coefficient":
        step = str(len(request.get("blocks") or []))
        ev = E.regression_coefficient(result, step, ref["term"])
    elif out == "coefficient":
        term = _role_var(opts, ref["term"])
        if term is None:
            return None
        ev = E.process_coefficient(result, _eq_id(ref["equation"]), term)
    elif out == "indirect":
        ev = E.process_indirect(result, [ref["path"]], "sobel" if crit["method"] == "sobel" else "bootstrap")
    elif out == "interaction":
        ev = E.process_interaction(result, _eq_id(ref["equation"]), ref["term"])
    elif out == "index_modmed":
        ev = E.process_index(result, ref["path"])
    if ev is None:
        return None
    return Claim(item["id"], kind, ev, item.get("expected"), alpha,
                 method=crit["method"] if kind == "mediation" else None,
                 multi_index_rule=crit["multi_index_rule"])


def _undetermined(item: Mapping, reason: str) -> Verdict:
    return Verdict(item["id"], item["kind"], UNDETERMINED, UNDETERMINED, None, reason, (),
                   expected=item.get("expected"))


def _apply_override(verdict, overrides: Mapping, allowed) -> object:
    hid = verdict.claim_id if isinstance(verdict, Verdict) else verdict.id
    o = overrides.get(hid)
    if o is None:
        return verdict
    if o.get("status") not in allowed:
        raise ValueError(f"가설 {hid}: 수동 판정 status 는 {allowed} 중 하나 ({o.get('status')!r})")
    return override(verdict, o["status"], o.get("reason", ""))


def _leaf(item: Mapping, runs: Sequence[Mapping], overrides: Mapping, alpha: float,
          crit: Mapping) -> tuple[Verdict, str | None]:
    for run in runs:
        if matches(item["analysis"], run["request"]):
            c = claim(item, run["request"], run["result"], alpha, crit)
            v = _undetermined(item, UNSUPPORTED_READ) if c is None else judge(c)
            return _apply_override(v, overrides, LEAF_STATUSES), run.get("run_id")
    return _apply_override(_undetermined(item, NO_MATCHING_RUN), overrides, LEAF_STATUSES), None


def evaluate(hypotheses: Mapping, runs: Sequence[Mapping], overrides: Mapping | None = None,
             alpha: float = ALPHA, criteria: Mapping | None = None) -> list[dict]:
    """가설 목록 dict (HypothesisList.to_dict()) 와 실행 [{"run_id", "request", "result"}] → 항목별 판정.

    반환: [{"id", "kind", "text", "method", "multi_index_rule", "verdict", "run_id",
    "children": [{"id", "text", "method", "multi_index_rule", "verdict", "run_id"}], "paragraph"}]
    (가설 목록 순서).
    """
    overrides = dict(overrides or {})
    out = []
    for item in hypotheses.get("items", []):
        children = item.get("children") or []
        crit = criteria_for(item, criteria)
        child_out = []
        if children:
            leaves = []
            for child in children:
                ccrit = criteria_for(child, criteria, item)
                v, rid = _leaf(child, runs, overrides, alpha, ccrit)
                leaves.append(v)
                child_out.append({"id": child["id"], "text": child.get("text"), **ccrit,
                                  "verdict": verdict_dict(v), "run_id": rid})
            verdict = _apply_override(aggregate(item["id"], leaves), overrides, PARENT_STATUSES)
            run_id = None
        else:
            verdict, run_id = _leaf(item, runs, overrides, alpha, crit)
        out.append({
            "id": item["id"],
            "kind": item["kind"],
            "text": item.get("text"),
            **crit,
            "verdict": verdict_dict(verdict),
            "run_id": run_id,
            "children": child_out,
            "paragraph": paragraph_dict(hypothesis_paragraph(verdict)),
        })
    return out


def verdict_inputs(hypotheses: Mapping, request: Mapping, result: dict, alpha: float = ALPHA,
                   criteria: Mapping | None = None) -> list[dict]:
    """이 실행에 맞는 가설 항목(자식 포함)마다 판정에 쓸 근거 셀 주소와 판정 설정:
    [{"id", "kind", "expected", "method", "multi_index_rule", "evidence"}]."""
    out = []

    def walk(items, parent=None):
        for item in items:
            if matches(item["analysis"], request):
                crit = criteria_for(item, criteria, parent)
                c = claim(item, request, result, alpha, crit)
                if c is not None:
                    v = judge(c)
                    out.append({"id": item["id"], "kind": item["kind"], "expected": item.get("expected"),
                                **crit, "evidence": list(v.evidence)})
            walk(item.get("children") or [], item)

    walk(hypotheses.get("items", []))
    return out
