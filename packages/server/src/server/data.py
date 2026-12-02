"""패키지를 이어 붙이는 도우미 (통계·SQL·표시 형식 없음).

스냅숏과 변경 기록의 저장 규칙
- 업로드한 원자료 = 단계 0 스냅숏 (부모 없음, 변경 기록 없음).
- 변경 요청마다 새 스냅숏을 만든다 (제자리 수정 없음). 변경 기록은 ``from_snapshot`` = 그 계통의 원자료 스냅숏,
  ``entries`` = 원자료부터의 전체 작업 목록이다. T-55: 저장은 덧붙여서 — 새 행에는 이번에 붙인 작업만 두고 바로 앞
  변경 기록 행(``prev_id``)을 가리킨다 (store.Store.latest_change_log 가 사슬을 이어 전체 목록을 돌려줌; 저장 바이트가
  작업 수에 비례).
  그래서 스냅숏 하나는 ``apply(원자료, entries)`` 로 언제든 다시 만들 수 있고, 다시 만든 해시가
  저장된 해시와 다르면 거부한다. 스냅숏의 ``parent_id`` 는 바로 앞 스냅숏이다.
- 같은 내용의 스냅숏은 store 가 하나로 합치므로 (프로젝트 안 같은 해시), 한 스냅숏에 변경 기록이
  여럿일 수 있다 — 가장 나중 것을 쓴다 (어느 것이든 같은 자료를 만든다).

스냅숏 캐시 (T-43; 보안 검토: 스냅숏 GET 마다 다시 풀어 31 초)
- ``SnapshotCache``: 프로세스 메모리 안의 작은 LRU. 키 = (프로젝트 id, 스냅숏 id, 평문 스냅숏 해시), 값 = 다시 만든
  SnapshotState. 평문 자료는 메모리에만 있고 디스크·데이터베이스에 쓰지 않는다. 항목 수와 (압축을 푼 스냅숏 바이트
  기준) 크기 합계로 제한하며, 프로젝트를 지우면 그 프로젝트의 항목을 버린다.
- ``load_snapshot(st, pid, sid, cache)`` 는 먼저 스냅숏 메타데이터(봉인한 평문 해시)만 읽어 캐시를 찾고, 없을 때만
  복호화·압축 해제·변경 기록 재적용을 한다. 한 요청 안에서 같은 스냅숏을 여러 번 불러도 한 번만 푼다.

업로드 읽기 (T-43): API 프로세스는 업로드를 읽지(파싱하지) 않는다. 원본을 암호화해 저장하고 작업 ``ingest`` 를
넣으면 워커가 ``ingest_upload`` 로 읽어 원자료 스냅숏을 만든다.
"""

from __future__ import annotations

import contextvars
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass

import dataprep
from dataprep.canonical import dataset_canonical_bytes
from dataprep.snapshot_io import dataset_from_bytes
from runner.resolve import normalize_scores
from store.canonical import canonical_json

from server.errors import ApiError, not_found


# T-54 (N1): 계정 모드의 light 경로 요청 (server.routeclass) 동안 True — 그 안에서 스냅숏을 풀면 거절한다 (분류 실수를
# 실행 중에도 막음; 부모 프로세스의 요청 스레드에서 자료 크기에 비례하는 일을 하지 않게). 미들웨어가 설정하고, 처리기
# 스레드는 contextvars 를 물려받는다.
_LIGHT_REQUEST: contextvars.ContextVar[bool] = contextvars.ContextVar("a03_light_request", default=False)


def mark_light_request():
    return _LIGHT_REQUEST.set(True)


def reset_light_request(token) -> None:
    _LIGHT_REQUEST.reset(token)


def in_light_request() -> bool:
    return _LIGHT_REQUEST.get()


def forbid_in_light_request(what: str) -> None:
    """light 경로 요청 안이면 500 ``heavy_in_light_route`` (내부 오류 — 경로 분류를 고쳐야 함)."""
    if _LIGHT_REQUEST.get():
        raise ApiError(500, "heavy_in_light_route", "가벼운 경로에서 자료를 풀려고 함 (경로 분류 오류)", {"what": what})


@dataclass(frozen=True)
class SnapshotState:
    info: object  # store.Snapshot
    base_id: uuid.UUID
    raw: dataprep.Dataset
    entries: list
    snapshot: dataprep.Snapshot
    log_id: uuid.UUID | None = None  # T-55: 이 상태를 만든 변경 기록 행 (원자료면 None)


def require_owned(obj, project_id: uuid.UUID, what: str):
    """프로젝트가 소유한 대상인지 확인한다 (아니면 없는 것과 같은 404 — 다른 프로젝트의 존재를 알리지 않음)."""
    if obj.project_id != project_id:
        raise not_found(what)
    return obj


def _latest_log(st, project_id: uuid.UUID, snapshot_id: uuid.UUID):
    """T-55: 가장 나중 변경 기록 행 하나와 그 사슬만 읽는다 (예전: 프로젝트의 모든 기록을 풀었음)."""
    return st.latest_change_log(project_id, snapshot_id)


DEFAULT_CACHE_ENTRIES = 4
DEFAULT_CACHE_BYTES = 256 * 1024 * 1024


class SnapshotCache:
    """다시 만든 스냅숏 상태의 작은 LRU (프로세스 메모리 안; 스레드 안전)."""

    def __init__(self, max_entries: int = DEFAULT_CACHE_ENTRIES, max_bytes: int = DEFAULT_CACHE_BYTES) -> None:
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self._items: OrderedDict[tuple, tuple[SnapshotState, int]] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: tuple) -> SnapshotState | None:
        with self._lock:
            item = self._items.get(key)
            if item is None:
                self.misses += 1
                return None
            self._items.move_to_end(key)
            self.hits += 1
            return item[0]

    def put(self, key: tuple, state: SnapshotState, size: int) -> None:
        if size > self.max_bytes or self.max_entries < 1:
            return
        with self._lock:
            old = self._items.pop(key, None)
            if old is not None:
                self._bytes -= old[1]
            self._items[key] = (state, size)
            self._bytes += size
            while self._items and (len(self._items) > self.max_entries or self._bytes > self.max_bytes):
                _k, (_s, n) = self._items.popitem(last=False)
                self._bytes -= n

    def drop_project(self, project_id: uuid.UUID) -> None:
        with self._lock:
            for key in [k for k in self._items if k[0] == project_id]:
                self._bytes -= self._items.pop(key)[1]

    def drop_snapshot(self, project_id: uuid.UUID, snapshot_id: uuid.UUID) -> None:
        """F8: 같은 내용으로 합쳐진 스냅숏에 새 변경 기록이 생기면 앞 기록으로 만든 항목을 버린다 (가장 나중 기록을 쓰게)."""
        with self._lock:
            for key in [k for k in self._items if k[0] == project_id and k[1] == snapshot_id]:
                self._bytes -= self._items.pop(key)[1]

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._bytes = 0

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)

    @property
    def size_bytes(self) -> int:
        with self._lock:
            return self._bytes


def load_snapshot(st, project_id: uuid.UUID, snapshot_id: uuid.UUID,
                  cache: SnapshotCache | None = None) -> SnapshotState:
    forbid_in_light_request("snapshot")
    meta = require_owned(st.get_snapshot_info(snapshot_id), project_id, "스냅숏")
    key = (project_id, meta.id, meta.sha256)
    if cache is not None:
        hit = cache.get(key)
        if hit is not None:
            return hit
    info = require_owned(st.get_snapshot(snapshot_id), project_id, "스냅숏")
    log = _latest_log(st, project_id, snapshot_id)
    if log is None:
        base_id, base_payload, entries = info.id, info.payload, []
    else:
        base = require_owned(st.get_snapshot(log.from_snapshot), project_id, "스냅숏")
        base_id, base_payload, entries = base.id, base.payload, list(log.entries)
    size = len(base_payload) + (0 if log is None else len(info.payload))
    raw = dataset_from_bytes(base_payload)
    del base_payload
    snap = dataprep.apply(raw, entries)
    if snap.snapshot_hash != info.sha256:
        raise ApiError(500, "integrity_error", "변경 기록을 다시 적용한 자료가 저장된 스냅숏과 다름")
    state = SnapshotState(meta, base_id, raw, entries, snap,
                          None if log is None else log.id)  # 평문 바이트(payload)는 두지 않는다
    if cache is not None:
        cache.put(key, state, size)
    return state


def store_raw_snapshot(st, project_id: uuid.UUID, dataset: dataprep.Dataset):
    return st.put_snapshot(project_id, dataset_canonical_bytes(dataset), step=0,
                           n_rows=dataset.n_rows, n_cols=len(dataset.names))


def apply_changes(st, project_id: uuid.UUID, state: SnapshotState, operations: list[dict], operator: str):
    """작업을 덧붙여 새 스냅숏과 변경 기록을 저장한다. 반환: (스냅숏 정보, 새로 만들었는지, 변경 기록)."""
    forbid_in_light_request("changes")
    start = len(state.entries)
    entries = list(state.entries) + [
        {"seq": start + i, "op": op["op"], "operator": operator, "reason": op.get("reason", ""),
         "params": op.get("params", {})}
        for i, op in enumerate(operations, start=1)
    ]
    log = dataprep.ChangeLog.from_list(entries, base=state.raw, operator=operator)
    snap = dataprep.apply(state.raw, log)
    payload = dataset_canonical_bytes(snap.dataset)
    full = log.to_list()
    # T-55: 덧붙여 저장 — 앞 상태의 기록 행 사슬이 이미 가진 앞부분은 다시 저장하지 않는다 (앞부분이 정확히 같을 때만;
    # 아니면 예전처럼 전체 목록 한 행)
    prev = None
    if state.log_id is not None and canonical_json(full[:start]) == canonical_json(list(state.entries)):
        prev = (state.log_id, start)
    # T-54 (N10): 스냅숏과 변경 기록을 한 트랜잭션에서 (하나만 남지 않게)
    info, created, change = st.put_snapshot(project_id, payload, step=state.info.step + 1, n_rows=snap.dataset.n_rows,
                                            n_cols=len(snap.dataset.names), parent_id=state.info.id,
                                            change_log=(full, state.base_id) if prev is None
                                            else (full, state.base_id, prev))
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


def mapping_sub_factors_for(body: dict, variables) -> dict[str, list[str]]:
    """F11: mapping 에서 끌어온 하위요인 중 모형(그래프)이 쓰는 변수 것만 (빈 목록도 뺌).

    mapping 에는 모형이 쓰지 않는 구성개념이 있을 수 있고, 하위요인이 잠시 비어 있을 수도 있다. 그런 항목을
    modelspec.hypotheses 에 그대로 넘기면 ``invalid_sub_factors`` 로 가설 전체가 막히므로 여기서 거른다
    (요청 본문으로 직접 보낸 sub_factors 는 거르지 않고 엄격하게 검사한다)."""
    known = set(variables)
    return {v: list(subs) for v, subs in mapping_sub_factors(body).items() if v in known and subs}


def mapping_names(body: dict) -> set[str]:
    """F11: 모형 노드가 가리킬 수 있는 mapping 의 이름 (변수 + 열 변수)."""
    return {v["name"] for v in body["variables"]} | {c["name"] for c in body.get("columns") or []}


def missing_model_variables(graph_variables, body: dict | None) -> list[str]:
    """F11: 모형 노드의 변수 중 mapping 에 없는 것 (노드 순서, 겹침 없이). mapping 이 없으면 빈 목록."""
    if body is None:
        return []
    names = mapping_names(body)
    return list(dict.fromkeys(v for v in graph_variables if v and v not in names))


def mapping_labels(body: dict) -> dict[str, str]:
    """T-41: 하위요인·변수·열 변수 이름 → 레이블 (레이블이 있는 것만; 가설 문장용)."""
    out: dict[str, str] = {}
    for v in body["variables"]:
        if v.get("label"):
            out[v["name"]] = v["label"]
        for sf in v["sub_factors"]:
            if sf.get("label"):
                out[sf["name"]] = sf["label"]
    for c in body.get("columns") or []:
        if c.get("label"):
            out[c["name"]] = c["label"]
    return out


def check_item_places(body: dict) -> None:
    """T-41 (10): 한 문항이 두 곳에 들어가면 거부 (``item_mapped_twice``: 문항과 두 자리). 열 변수로 쓴 열을
    문항으로도 쓰거나, 같은 열 변수를 두 번 적어도 같은 코드."""
    places: dict[str, str] = {}
    for v in body["variables"]:
        for sf in v["sub_factors"]:
            for it in sf["items"]:
                here = f"{v['name']}/{sf['name']}"
                if it["name"] in places:
                    raise ApiError(422, "item_mapped_twice", "한 문항이 두 곳에 매핑됨",
                                   {"item": it["name"], "places": [places[it["name"]], here]})
                places[it["name"]] = here
    for c in body.get("columns") or []:
        here = f"column:{c['name']}"
        if c["name"] in places:
            raise ApiError(422, "item_mapped_twice", "한 열이 두 곳에 매핑됨",
                           {"item": c["name"], "places": [places[c["name"]], here]})
        places[c["name"]] = here


def column_derived(sample, column: dict) -> dict:
    """T-41: 열 변수의 표본 코드와 조절변수 종류 (서로 다른 코드 2 → dichotomous, 3~9 → multicategorical,
    그 밖 continuous; 다범주의 기준 집단 = 가장 작은 코드)."""
    from planner.common import moderator_kind_from_codes

    name = column["name"]
    if name not in sample.names:
        raise ApiError(422, "unknown_column", "열 변수가 표본의 열이 아님", {"column": name})
    if sample.meta(name).role != "demographic":
        raise ApiError(422, "column_not_demographic", "열 변수는 인구통계(demographic) 열이어야 함",
                       {"column": name, "role": sample.meta(name).role})
    try:
        values = sample.column(name).tolist()
    except Exception:  # noqa: BLE001 — dataprep 오류 (숫자가 아닌 열)
        raise ApiError(422, "column_not_numeric", "열 변수는 숫자 코드 열이어야 함", {"column": name}) from None
    codes = sorted({float(v) for v in values})
    codes = [int(c) if c.is_integer() else c for c in codes]
    kind = moderator_kind_from_codes(len(codes))
    if column["type"] == "X" and len(codes) != 2:
        raise ApiError(422, "column_not_dichotomous", "X 로 쓰는 열 변수는 코드가 둘인 이분형이어야 함",
                       {"column": name, "n_codes": len(codes)})
    return {"codes": codes, "n_codes": len(codes), "moderator_kind": kind,
            "reference_code": codes[0] if kind == "multicategorical" else None}


def check_mapping(body: dict, sample) -> list[dict]:
    """점수 정의를 만들고 표본의 열(문항 역할, 척도)로 검사한다 (runner.normalize_scores).
    T-41: 문항 중복 자리 검사, 열 변수의 표본 정보(derived)를 body 에 덮어쓴다."""
    check_item_places(body)
    scores = mapping_scores(body)
    normalize_scores(scores, sample)
    for c in body.get("columns") or []:
        c["derived"] = column_derived(sample, c)
    return scores


# ---------------------------------------------------------------------------
# 작업 상태 문서 (workspace) — API 와 워커(업로드 읽기)가 함께 쓴다 (T-43)
# ---------------------------------------------------------------------------
WORKSPACE_DOC = "workspace"
WORKSPACE_FORMAT = "server.workspace.v1"


def workspace_body(st, project_id: uuid.UUID) -> dict:
    import json

    import store as store_pkg

    try:
        doc = st.get_doc(project_id, WORKSPACE_DOC)
    except store_pkg.NotFound:
        return {"format": WORKSPACE_FORMAT, "current_snapshot_id": None, "upload_id": None,
                "snapshot_uploads": {}, "steps": {}, "confirmed_sample": None}
    return json.loads(json.dumps(doc.body))


def save_workspace(st, project_id: uuid.UUID, body: dict):
    return st.put_doc(project_id, WORKSPACE_DOC, body)


# ---------------------------------------------------------------------------
# 업로드 읽기 (워커 프로세스에서만; T-43)
# ---------------------------------------------------------------------------
INGEST_JOB = "ingest"


def read_upload_bytes(kind: str, data: bytes, sheet: str | None, encoding: str | None):
    """업로드 종류에 맞는 dataprep 리더 (구글 시트는 내려받은 CSV)."""
    name = f"upload.{'csv' if kind == 'gsheet' else kind}"
    if kind in ("csv", "gsheet"):
        return dataprep.read_csv_bytes(data, name, encoding=encoding)
    if kind == "xlsx":
        return dataprep.read_xlsx_bytes(data, name, sheet=sheet)
    if kind == "sav":
        return dataprep.read_sav_bytes(data, name, encoding=encoding)
    raise ApiError(415, "unsupported_file_type", "csv, xlsx, sav 파일만 받음")


def ingest_upload(st, upload_id: uuid.UUID, limits: dict | None = None) -> dict:
    """저장된 업로드를 읽어 원자료 스냅숏·감사 기록·작업 상태를 만든다. 반환은 작업 결과 (id·인코딩·시트).

    감사 기록 ``upload.ingest`` 에는 시트 이름을 넣지 않는다 (시트 이름은 암호화한 작업 결과와 upload.meta 에만).
    T-50: ``limits`` {"max_cells", "max_rows"} (계정 모드의 사용자 예산; 작업 payload) 를 주면 그 예산으로 읽는다
    (dataprep.limits.budget — 전역 한도보다 작게만).
    """
    up = st.get_upload(upload_id)
    project_id, kind, meta = up.project_id, up.kind, (up.meta or {})
    lim = limits if isinstance(limits, dict) else {}
    cells, rows = lim.get("max_cells"), lim.get("max_rows")
    cells = cells if isinstance(cells, int) and not isinstance(cells, bool) and cells > 0 else None
    rows = rows if isinstance(rows, int) and not isinstance(rows, bool) and rows > 0 else None
    with dataprep.limits.budget(max_cells=cells, max_rows=rows):
        raw, dataset = read_upload_bytes(kind, up.content, meta.get("sheet"), meta.get("encoding"))
    del up
    info, created = store_raw_snapshot(st, project_id, dataset)
    del dataset
    st.append_audit("upload.ingest", {"upload_id": str(upload_id), "snapshot_id": str(info.id), "kind": kind,
                                      "encoding": raw.encoding}, project_id=project_id)
    ws = workspace_body(st, project_id)
    ws["snapshot_uploads"] = {**ws.get("snapshot_uploads", {}), str(info.id): str(upload_id)}
    ws["current_snapshot_id"], ws["upload_id"] = str(info.id), str(upload_id)
    save_workspace(st, project_id, ws)
    return {"upload_id": str(upload_id), "snapshot_id": str(info.id), "snapshot_created": created,
            "encoding": raw.encoding, "sheet": raw.sheet}
