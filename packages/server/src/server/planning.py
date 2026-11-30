"""분석 계획 도우미 (planner 를 저장된 문서에 잇는다; 통계·SQL 없음).

문서 종류
- ``plan``: planner.Plan.to_dict() (``POST /plan`` 이 만들고 버전을 올린다). ``sources`` 에 계획을 만든
  model·hypotheses·mapping 문서의 버전·해시와 표본 스냅숏 id 를 적는다.
- ``plan_run``: 계획으로 제출한 실행 기록 ``{"runs": [{"analysis_id", "run_id", "job_id", "request_hash",
  "sample_snapshot_id", "plan_version"}]}`` (누적; 같은 실행은 한 번).

낡음 (``GET /plan/status``): 실행 뒤에 바뀐 것을 이유 코드로 알린다.
T-41: 낡음은 문서 버전이 아니라 계획한 요청 해시로 판단한다. 계획을 만든 뒤 문서(model·hypotheses·verdicts·
mapping·측정 모형·표본)가 바뀌었으면 지금 문서로 계획을 다시 만들어 보고, 분석 요청 해시 집합이 같으면 낡지 않았다
(가설 문장·순서·번호·기대 방향·수동 판정·요청을 바꾸지 않는 판정 기준). 다르면 계획 수준 ``plan_outdated`` 에
바뀐 문서 종류를 적고 (계획을 다시 만들어야 실행할 수 있음) 분석마다 아래 이유를 단다. 분석별 이유에는 더 이상
``plan_outdated`` 를 넣지 않는다 (자기 요청이 같은 분석은 낡지 않음).
- ``request_changed``: 지금 문서로 다시 계획하면 이 분석의 요청이 달라짐 (또는 없어짐)
- ``mapping_changed``: 실행 요청에 기록된 mapping 버전이 지금 mapping 문서 버전과 다름
- ``sample_changed``: 실행의 표본 스냅숏이 지금 mapping 문서의 표본 스냅숏과 다름
- ``measurement_changed`` (T-40): 실행 요청에 기록된 측정 모형 버전(``measurement_version``)이 지금 유효한
  측정 모형 버전과 다름 (측정 모형을 새로 확정했거나, mapping 이 바뀌어 측정 모형이 더는 유효하지 않음)

측정 모형 (T-40): 유효한 측정 모형 = 최신 ``measurement`` 문서 중 mapping_version 이 지금 mapping 문서 버전과
같고 표본 스냅숏이 같은 것. 계획의 sources 에 ``measurement`` (버전·해시 또는 None) 를 적고, 바뀌면 계획이
낡는다 (plan_outdated 에 "measurement").
"""

from __future__ import annotations

import planner

PLAN_DOC = "plan"
PLAN_RUN_DOC = "plan_run"
SOURCE_KINDS = ("model", "hypotheses", "mapping")
LINK_KINDS = SOURCE_KINDS + ("verdicts",)  # T-41: 판정 연결(기준)을 다시 만들어야 하는지 볼 때


def doc_source(doc) -> dict | None:
    return None if doc is None else {"version": doc.version, "sha256": doc.sha256}


def sources(docs: dict) -> dict:
    out = {kind: doc_source(docs.get(kind)) for kind in SOURCE_KINDS}
    if docs.get("verdicts") is not None:
        out["verdicts"] = doc_source(docs.get("verdicts"))
    mapping = docs.get("mapping")
    out["sample_snapshot_id"] = None if mapping is None else str(mapping.body["sample_snapshot_id"])
    out["measurement"] = doc_source(docs.get("measurement"))
    return out


def outdated(plan_sources: dict, docs: dict) -> list[str]:
    """계획을 만든 뒤 바뀐 문서 종류 (문서 수준; T-41 이후 낡음 판정에는 request_hashes 비교를 함께 쓴다)."""
    current = sources(docs)
    return [k for k in LINK_KINDS + ("sample_snapshot_id", "measurement") if plan_sources.get(k) != current.get(k)]


def request_hashes(plan) -> set[str]:
    return {a["request_hash"] for a in plan.analyses}


def settings_for(base: dict | None, project_seed: int) -> dict:
    """계획 설정 dict (planner.settings 키만; 프로젝트 시드는 언제나 서버의 값)."""
    s = {k: v for k, v in (base or {}).items() if k in planner.DEFAULTS}
    s["project_seed"] = int(project_seed)
    return s


def comparison_codes(sample, variable: str) -> list:
    """표본의 인구통계 열에 나온 코드 (정렬, 정수 값은 int)."""
    values = sorted({float(v) for v in sample.column(variable).tolist()})
    return [int(v) if v.is_integer() else v for v in values]


def comparison_sizes(sample, variable: str, codes) -> dict:
    """집단 코드 → 표본에서 그 코드인 행 수 (planner.settings.comparison_sizes; 키는 code_key)."""
    from planner.settings import code_key

    values = [float(v) for v in sample.column(variable).tolist()]
    return {code_key(c): sum(1 for v in values if v == float(c)) for c in codes}


def record_runs(previous: dict | None, entries: list[dict]) -> dict:
    runs = list((previous or {}).get("runs") or [])
    seen = {r["run_id"] for r in runs}
    for e in entries:
        if e["run_id"] not in seen:
            runs.append(e)
            seen.add(e["run_id"])
    return {"runs": runs}


def stale_reasons(analysis: dict, run, fresh_hashes: set[str], mapping_doc, measurement_doc=None) -> list[str]:
    reasons = []
    if analysis["request_hash"] not in fresh_hashes:
        reasons.append("request_changed")
    if run is not None and mapping_doc is not None:
        if run.request.get("mapping_version") != mapping_doc.version:
            reasons.append("mapping_changed")
        if run.request.get("sample_snapshot_id") != str(mapping_doc.body["sample_snapshot_id"]):
            reasons.append("sample_changed")
    if run is not None:
        want = None if measurement_doc is None else measurement_doc.version
        if run.request.get("measurement_version") != want:
            reasons.append("measurement_changed")
    return reasons


def effective_measurement(measurement_doc, mapping_doc):
    """유효한 측정 모형 문서 (모듈 문서) 또는 None."""
    if measurement_doc is None or mapping_doc is None:
        return None
    body = measurement_doc.body
    if body.get("mapping_version") != mapping_doc.version:
        return None
    if body.get("sample_snapshot_id") != str(mapping_doc.body["sample_snapshot_id"]):
        return None
    return measurement_doc


def diff_requests(previous: dict, current: dict | None) -> list[dict]:
    """T-41: 두 분석 요청의 다른 최상위 키 [{"key", "previous", "current"}] (키 순서; current 가 None 이면 빈 목록)."""
    if current is None:
        return []
    keys = sorted(set(previous) | set(current))
    return [{"key": k, "previous": previous.get(k), "current": current.get(k)} for k in keys
            if previous.get(k) != current.get(k)]
