"""분석 계획 도우미 (planner 를 저장된 문서에 잇는다; 통계·SQL 없음).

문서 종류
- ``plan``: planner.Plan.to_dict() (``POST /plan`` 이 만들고 버전을 올린다). ``sources`` 에 계획을 만든
  model·hypotheses·mapping 문서의 버전·해시와 표본 스냅숏 id 를 적는다.
- ``plan_run``: 계획으로 제출한 실행 기록 ``{"runs": [{"analysis_id", "run_id", "job_id", "request_hash",
  "sample_snapshot_id", "plan_version"}]}`` (누적; 같은 실행은 한 번).

낡음 (``GET /plan/status``): 실행 뒤에 바뀐 것을 이유 코드로 알린다.
- ``plan_outdated``: 계획을 만든 뒤 model·hypotheses·mapping 문서가 바뀜 (계획을 다시 만들어야 함)
- ``request_changed``: 지금 문서로 다시 계획하면 이 분석의 요청이 달라짐 (또는 없어짐)
- ``mapping_changed``: 실행 요청에 기록된 mapping 버전이 지금 mapping 문서 버전과 다름
- ``sample_changed``: 실행의 표본 스냅숏이 지금 mapping 문서의 표본 스냅숏과 다름
"""

from __future__ import annotations

import planner

PLAN_DOC = "plan"
PLAN_RUN_DOC = "plan_run"
SOURCE_KINDS = ("model", "hypotheses", "mapping")


def doc_source(doc) -> dict | None:
    return None if doc is None else {"version": doc.version, "sha256": doc.sha256}


def sources(docs: dict) -> dict:
    out = {kind: doc_source(docs.get(kind)) for kind in SOURCE_KINDS}
    mapping = docs.get("mapping")
    out["sample_snapshot_id"] = None if mapping is None else str(mapping.body["sample_snapshot_id"])
    return out


def outdated(plan_sources: dict, docs: dict) -> list[str]:
    """계획을 만든 뒤 바뀐 문서 종류."""
    current = sources(docs)
    return [k for k in SOURCE_KINDS + ("sample_snapshot_id",) if plan_sources.get(k) != current.get(k)]


def settings_for(base: dict | None, project_seed: int) -> dict:
    """계획 설정 dict (planner.settings 키만; 프로젝트 시드는 언제나 서버의 값)."""
    s = {k: v for k, v in (base or {}).items() if k in planner.DEFAULTS}
    s["project_seed"] = int(project_seed)
    return s


def comparison_codes(sample, variable: str) -> list:
    """표본의 인구통계 열에 나온 코드 (정렬, 정수 값은 int)."""
    values = sorted({float(v) for v in sample.column(variable).tolist()})
    return [int(v) if v.is_integer() else v for v in values]


def record_runs(previous: dict | None, entries: list[dict]) -> dict:
    runs = list((previous or {}).get("runs") or [])
    seen = {r["run_id"] for r in runs}
    for e in entries:
        if e["run_id"] not in seen:
            runs.append(e)
            seen.add(e["run_id"])
    return {"runs": runs}


def stale_reasons(analysis: dict, run, plan_outdated: list[str], fresh_hashes: set[str],
                  mapping_doc) -> list[str]:
    reasons = []
    if plan_outdated:
        reasons.append("plan_outdated")
    if analysis["request_hash"] not in fresh_hashes:
        reasons.append("request_changed")
    if run is not None and mapping_doc is not None:
        if run.request.get("mapping_version") != mapping_doc.version:
            reasons.append("mapping_changed")
        if run.request.get("sample_snapshot_id") != str(mapping_doc.body["sample_snapshot_id"]):
            reasons.append("sample_changed")
    return reasons
