"""패키지를 이어 붙이는 도우미 (통계·SQL·표시 형식 없음).

스냅숏과 변경 기록의 저장 규칙
- 업로드한 원자료 = 단계 0 스냅숏 (부모 없음, 변경 기록 없음).
- 변경 요청마다 새 스냅숏을 만든다 (제자리 수정 없음). 저장하는 변경 기록 행은
  ``from_snapshot`` = 그 계통의 원자료 스냅숏, ``entries`` = 원자료부터의 전체 작업 목록이다.
  그래서 스냅숏 하나는 ``apply(원자료, entries)`` 로 언제든 다시 만들 수 있고, 다시 만든 해시가
  저장된 해시와 다르면 거부한다. 스냅숏의 ``parent_id`` 는 바로 앞 스냅숏이다.
- 같은 내용의 스냅숏은 store 가 하나로 합치므로 (프로젝트 안 같은 해시), 한 스냅숏에 변경 기록이
  여럿일 수 있다 — 가장 나중 것을 쓴다 (어느 것이든 같은 자료를 만든다).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import dataprep
from dataprep.canonical import dataset_canonical_bytes
from dataprep.snapshot_io import dataset_from_bytes
from runner.resolve import normalize_scores

from server.errors import ApiError, not_found


@dataclass(frozen=True)
class SnapshotState:
    info: object  # store.Snapshot
    base_id: uuid.UUID
    raw: dataprep.Dataset
    entries: list
    snapshot: dataprep.Snapshot


def require_owned(obj, project_id: uuid.UUID, what: str):
    """프로젝트가 소유한 대상인지 확인한다 (아니면 없는 것과 같은 404 — 다른 프로젝트의 존재를 알리지 않음)."""
    if obj.project_id != project_id:
        raise not_found(what)
    return obj


def _latest_log(st, project_id: uuid.UUID, snapshot_id: uuid.UUID):
    logs = [c for c in st.list_change_logs(project_id) if c.to_snapshot == snapshot_id]
    return max(logs, key=lambda c: c.created_at) if logs else None


def load_snapshot(st, project_id: uuid.UUID, snapshot_id: uuid.UUID) -> SnapshotState:
    info = require_owned(st.get_snapshot(snapshot_id), project_id, "스냅숏")
    log = _latest_log(st, project_id, snapshot_id)
    if log is None:
        base_id, base_payload, entries = info.id, info.payload, []
    else:
        base = require_owned(st.get_snapshot(log.from_snapshot), project_id, "스냅숏")
        base_id, base_payload, entries = base.id, base.payload, list(log.entries)
    raw = dataset_from_bytes(base_payload)
    snap = dataprep.apply(raw, entries)
    if snap.snapshot_hash != info.sha256:
        raise ApiError(500, "integrity_error", "변경 기록을 다시 적용한 자료가 저장된 스냅숏과 다름")
    return SnapshotState(info, base_id, raw, entries, snap)


def store_raw_snapshot(st, project_id: uuid.UUID, dataset: dataprep.Dataset):
    return st.put_snapshot(project_id, dataset_canonical_bytes(dataset), step=0,
                           n_rows=dataset.n_rows, n_cols=len(dataset.names))


def apply_changes(st, project_id: uuid.UUID, state: SnapshotState, operations: list[dict], operator: str):
    """작업을 덧붙여 새 스냅숏과 변경 기록을 저장한다. 반환: (스냅숏 정보, 새로 만들었는지, 변경 기록)."""
    start = len(state.entries)
    entries = list(state.entries) + [
        {"seq": start + i, "op": op["op"], "operator": operator, "reason": op.get("reason", ""),
         "params": op.get("params", {})}
        for i, op in enumerate(operations, start=1)
    ]
    log = dataprep.ChangeLog.from_list(entries, base=state.raw, operator=operator)
    snap = dataprep.apply(state.raw, log)
    payload = dataset_canonical_bytes(snap.dataset)
    info, created = st.put_snapshot(project_id, payload, step=state.info.step + 1, n_rows=snap.dataset.n_rows,
                                    n_cols=len(snap.dataset.names), parent_id=state.info.id)
    change = st.add_change_log(project_id, info.id, log.to_list(), from_snapshot=state.base_id)
    return info, created, change, snap


def confirm(state: SnapshotState):
    return dataprep.AnalysisSample.confirm(state.snapshot)


def confirmed_sample(state: SnapshotState):
    sample = confirm(state)
    if not sample.ok:
        raise ApiError(409, "sample_not_confirmable", "분석 표본을 확정할 수 없는 스냅숏",
                       {"offenses": [dict(o) for o in sample.offenses]})
    return sample


# ---------------------------------------------------------------------------
# mapping 문서 → 척도 점수 정의 (runner·repro 가 같은 목록을 받는다)
# ---------------------------------------------------------------------------


def mapping_scores(body: dict) -> list[dict]:
    """변수마다 모든 하위요인 문항의 점수 하나, 하위요인이 둘 이상이면 하위요인마다 점수 하나 더.

    순서: 변수 순서, 그 안에서 변수 점수 다음 하위요인 점수. 이름이 겹치면 422.
    """
    scores: list[dict] = []
    for var in body["variables"]:
        subs = var["sub_factors"]
        items = [it["name"] for sf in subs for it in sf["items"]]
        reverse = [it["name"] for sf in subs for it in sf["items"] if it["reverse"]]
        scores.append({"name": var["name"], "items": items, "reverse": reverse})
        if len(subs) > 1:
            for sf in subs:
                scores.append({"name": sf["name"], "items": [it["name"] for it in sf["items"]],
                               "reverse": [it["name"] for it in sf["items"] if it["reverse"]]})
    names = [s["name"] for s in scores]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise ApiError(422, "duplicate_score_name", "점수(변수·하위요인) 이름이 겹침", {"names": dup})
    return scores


def mapping_sub_factors(body: dict) -> dict[str, list[str]]:
    """modelspec.hypotheses 의 sub_factors (하위요인이 둘 이상인 변수만)."""
    return {v["name"]: [sf["name"] for sf in v["sub_factors"]]
            for v in body["variables"] if len(v["sub_factors"]) > 1}


def check_mapping(body: dict, sample) -> list[dict]:
    """점수 정의를 만들고 표본의 열(문항 역할, 척도)로 검사한다 (runner.normalize_scores)."""
    scores = mapping_scores(body)
    normalize_scores(scores, sample)
    return scores
