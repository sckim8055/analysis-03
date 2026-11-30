"""로컬 웹 API (FastAPI). ``create_app(settings, store)``.

이 모듈에는 통계 계산, 수 표시 형식, SQL 이 없다. 입력을 검사하고 패키지(store, dataprep, runner,
repro, modelspec, planner, interpret, reporting, exporting)를 부르고, 그 결과·오류를 HTTP 로 옮길 뿐이다.
가설 ↔ 분석 결과의 연결은 planner 의 계획(links) 하나로 한다 (판정·표의 verdict_inputs 모두).
``web_dist`` 폴더가 있으면 정적 UI 를 ``/`` 에서 낸다 (server.static).
분석은 API 프로세스에서 실행하지 않는다 (작업 큐에 넣고 ``python -m server.worker`` 가 실행한다).
"""

from __future__ import annotations

import io
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import ValidationError
from starlette.datastructures import UploadFile

import dataprep
import exporting
import exporting.report as export_report
import modelspec
import planner
import repro
import statcore
import store as store_pkg
from dataprep.snapshot_io import codebook_dict, dataset_from_bytes, rows_page
from interpret import catalog as interpret_catalog
from interpret import hypotheses as interpret_hypotheses
from interpret import report as interpret_report
from interpret.sentences import InterpretSettings
from reporting.catalog import apply_display_order, table_specs
from reporting import screens as report_screens
from reporting.numfmt import DisplaySettings, fmt_stat
from reporting.table import render
from runner import request_hash
from runner.seed import needs_seed, request_seed
from statcore import serialize

from server import __version__
from server import planning
from server import responses as R
from server import static as static_ui
from server.data import (
    SnapshotState,
    apply_changes,
    check_mapping,
    confirm,
    confirmed_sample,
    load_snapshot,
    mapping_scores,
    mapping_sub_factors,
    require_owned,
    store_raw_snapshot,
)
from server.errors import ApiError, install as install_errors, not_found
from server.middleware import SecurityMiddleware
from server.schemas import (
    DOC_KINDS,
    REPORT_SECTIONS as REPORT_SECTION_KEYS,
    AnalysisSubmit,
    ChangeRequest,
    DocKind,
    DocPut,
    EvaluateRequest,
    GoogleSheetUpload,
    HypothesesDoc,
    EfaSuggestRequest,
    HypothesesRequest,
    MappingDoc,
    MeasurementDoc,
    ReportRequest,
    WorkspacePut,
    MatchRequest,
    OverrideRequest,
    PlanRequest,
    PlanRunRequest,
    ProjectCreate,
    ProjectRename,
    RunIds,
    SettingsDoc,
)
from server.settings import LOCAL_HOST, Settings

API_PREFIX = "/api/v1"
MEASUREMENT_DOC = "measurement"
WORKSPACE_DOC = "workspace"
WORKSPACE_FORMAT = "server.workspace.v1"
SMALL_GROUP_DEFAULT = 30
SMALL_GROUP_MAX = 10_000
STEPS = ("1", "2", "3", "4", "5", "6", "7", "8", "9")
STEP_NAMES = {"1": "업로드", "2": "클린징", "3": "인구통계 처리·분석 표본 확정", "4": "변수 매핑",
              "5": "요인분석·신뢰도 (측정 모형 확정)", "6": "연구모형 빌더", "7": "가설 확정",
              "8": "분석 실행·결과표", "9": "보고서·내보내기"}
RUN_REQUEST_FORMAT = "server.run_request.v1"
JOB_KIND = "analysis"
ENGINE_VERSION = statcore.__version__  # runner.execute 의 기본 engine_version 과 같은 값
UPLOAD_KINDS = {"csv": "csv", "xlsx": "xlsx", "sav": "sav"}
UPLOAD_FIELDS = frozenset({"file", "sheet", "encoding"})
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ZIP_TYPE = "application/zip"
MAX_NAME_LEN = 200


class NonLocalBind(ValueError):
    """127.0.0.1 이 아닌 주소로 서버를 만들려 함."""


# ---------------------------------------------------------------------------
# 응답 모양
# ---------------------------------------------------------------------------


def _project(p) -> dict:
    return {"id": p.id, "name": p.name, "project_seed": str(p.project_seed),
            "created_at": p.created_at, "updated_at": p.updated_at}


def _snapshot(info) -> dict:
    return {"id": info.id, "step": info.step, "parent_id": info.parent_id, "sha256": info.sha256,
            "n_rows": info.n_rows, "n_cols": info.n_cols, "created_at": info.created_at}


def _upload(u) -> dict:
    return {"id": u.id, "kind": u.kind, "original_name": u.original_name, "sha256": u.sha256,
            "size_bytes": u.size_bytes, "created_at": u.created_at}


def _doc(d) -> dict:
    return {"kind": d.kind, "version": d.version, "sha256": d.sha256, "created_at": d.created_at, "body": d.body}


def _job(j) -> dict:
    return {"id": j.id, "kind": j.kind, "status": j.status, "progress": j.progress, "total": j.total,
            "attempts": j.attempts, "max_attempts": j.max_attempts, "cancel_requested": j.cancel_requested,
            "run_id": j.run_id, "error": j.error, "created_at": j.created_at, "started_at": j.started_at,
            "finished_at": j.finished_at}


def _run_meta(r) -> dict:
    return {"id": r.id, "status": r.status, "sample_sha256": r.sample_sha256, "request_sha256": r.request_sha256,
            "seed": r.seed, "engine_version": r.engine_version, "request": r.request, "error": r.error,
            "result_sha256": r.result_sha256, "created_at": r.created_at, "finished_at": r.finished_at}


def _table(t) -> dict:
    return {"title": t.title, "columns": [c.header for c in t.columns],
            "rows": [[{"text": c.text, "source": c.source} for c in row.cells] for row in t.rows],
            "notes": list(t.notes)}


def _download(content: bytes, media_type: str, filename: str) -> Response:
    return Response(content=content, media_type=media_type,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S")


# ---------------------------------------------------------------------------
# 앱
# ---------------------------------------------------------------------------


def create_app(settings: Settings, store, *, gsheet_opener=None) -> FastAPI:
    """앱을 만든다. settings.host 가 127.0.0.1 이 아니면 만들지 않는다 (0.0.0.0 전환 없음)."""
    if not isinstance(settings, Settings):
        raise TypeError("settings 는 server.settings.Settings 여야 함")
    if settings.host != LOCAL_HOST:
        raise NonLocalBind("서버는 127.0.0.1 에만 묶는다 (다른 주소는 거부)")

    app = FastAPI(title="analysis-03 local API", version=__version__, docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.state.settings = settings
    app.state.store = store
    install_errors(app)
    if settings.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_credentials=False,
                           allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                           allow_headers=["Authorization", "Content-Type"])
    app.add_middleware(SecurityMiddleware, settings=settings)
    app.include_router(_router(settings, store, gsheet_opener))
    static_ui.install(app, settings.web_dist)  # API 경로 뒤 (폴더가 없으면 API 만)
    return app


def _router(settings: Settings, st, gsheet_opener) -> APIRouter:
    r = APIRouter(prefix=API_PREFIX, responses={"default": {"model": R.ErrorResponse,
                                                            "description": "오류 (한 가지 형식)"}})

    def project_of(project_id: uuid.UUID):
        return st.get_project(project_id)

    def snapshot_state(project_id: uuid.UUID, snapshot_id: uuid.UUID) -> SnapshotState:
        project_of(project_id)
        return load_snapshot(st, project_id, snapshot_id)

    def latest_doc(project_id: uuid.UUID, kind: str):
        try:
            return st.get_doc(project_id, kind)
        except store_pkg.NotFound:
            return None

    def issues_of(dataset) -> dict:
        """dataprep.detect_issues + 역문항 후보 상관의 표시 문자열 (reporting.numfmt: 소수 셋째 자리, 정수부 0 생략)."""
        out = dataprep.detect_issues(dataset)
        out["reverse_candidates"] = [{**c, "r_text": fmt_stat(c["r"], 3, drop_leading_zero=True)}
                                     for c in out["reverse_candidates"]]
        return out

    def workspace_body(project_id: uuid.UUID) -> dict:
        doc = latest_doc(project_id, WORKSPACE_DOC)
        if doc is None:
            return {"format": WORKSPACE_FORMAT, "current_snapshot_id": None, "upload_id": None,
                    "snapshot_uploads": {}, "steps": {}, "confirmed_sample": None}
        return json.loads(json.dumps(doc.body))

    def save_workspace(project_id: uuid.UUID, body: dict):
        return st.put_doc(project_id, WORKSPACE_DOC, body)

    def display_settings(project_id: uuid.UUID) -> InterpretSettings:
        doc = latest_doc(project_id, "settings")
        if doc is None:
            return InterpretSettings()
        body = SettingsDoc.model_validate(doc.body)
        return InterpretSettings(display=DisplaySettings(**body.display.model_dump()), alpha=body.alpha)

    def effective_measurement_of(project_id: uuid.UUID, mapping):
        return planning.effective_measurement(latest_doc(project_id, MEASUREMENT_DOC), mapping)

    def effective_body(mapping, measurement) -> dict:
        try:
            return planner.measurement.effective_mapping(mapping.body, None if measurement is None else measurement.body)
        except planner.measurement.MeasurementError as exc:
            raise ApiError(422, exc.code, "측정 모형을 적용할 수 없음", exc.detail) from None

    def owned_run(project_id: uuid.UUID, run_id: uuid.UUID):
        project_of(project_id)
        return require_owned(st.get_run(run_id), project_id, "분석 실행")

    def run_result(run) -> dict:
        if run.status != "done" or run.result is None:
            raise ApiError(409, "run_not_finished", "분석 실행이 아직 끝나지 않음", {"status": run.status})
        try:
            return serialize.from_bytes(run.result)
        except ValueError:
            raise ApiError(500, "stored_result_invalid", "저장된 결과가 결과 형식 검증을 통과하지 못함") from None

    def run_display_order(run) -> dict | None:
        for job in st.list_jobs(run.project_id):
            if job.run_id == run.id and job.status == "done" and isinstance(job.result, dict):
                order = job.result.get("display_order")
                if order is not None:
                    return order
        return None

    def render_run(run, isettings: InterpretSettings):
        result = apply_display_order(run_result(run), run_display_order(run))
        analysis = run.request["analysis"]
        kind = analysis["request"]["type"]
        tables = [render(result, spec, isettings.display) for spec in table_specs(kind, result)]
        paras = interpret_catalog.paragraphs(kind, analysis["request"], result, settings=isettings)
        return result, kind, tables, paras

    # ---- 상태 ------------------------------------------------------------
    @r.get("/health", tags=["system"], responses={200: {"model": R.Health}})
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    # ---- 프로젝트 --------------------------------------------------------
    @r.get("/projects", tags=["projects"], responses={200: {"model": R.ProjectList}})
    def list_projects() -> dict:
        return {"projects": [_project(p) for p in st.list_projects()]}

    @r.post("/projects", status_code=201, tags=["projects"], responses={201: {"model": R.Project}})
    def create_project(body: ProjectCreate) -> dict:
        return _project(st.create_project(body.name))

    @r.get("/projects/{project_id}", tags=["projects"], responses={200: {"model": R.Project}})
    def get_project(project_id: uuid.UUID) -> dict:
        return _project(project_of(project_id))

    @r.patch("/projects/{project_id}", tags=["projects"], responses={200: {"model": R.Project}})
    def rename_project(project_id: uuid.UUID, body: ProjectRename) -> dict:
        return _project(st.update_project(project_id, name=body.name))

    @r.delete("/projects/{project_id}", tags=["projects"], responses={200: {"model": R.ProjectDeleted}})
    def delete_project(project_id: uuid.UUID) -> dict:
        return {"deleted": st.delete_project(project_id)}

    # ---- 자료 단계 -------------------------------------------------------
    def _structure(dataset: dataprep.Dataset) -> dict:
        return {"columns": dataset.names, "n_rows": dataset.n_rows,
                "suggested_roles": dataprep.suggest_roles(dataset),
                "issues": issues_of(dataset), "small_groups": dataprep.small_groups(dataset),
                "codebook": codebook_dict(dataset)}

    def _ingest(project_id: uuid.UUID, kind: str, original_name: str, raw_upload, dataset) -> dict:
        up = st.add_upload(project_id, kind, original_name[:MAX_NAME_LEN] or "upload", raw_upload.data)
        info, created = store_raw_snapshot(st, project_id, dataset)
        st.append_audit("upload.ingest", {"upload_id": str(up.id), "snapshot_id": str(info.id), "kind": kind},
                        project_id=project_id)
        ws = workspace_body(project_id)
        ws["snapshot_uploads"] = {**ws.get("snapshot_uploads", {}), str(info.id): str(up.id)}
        ws["current_snapshot_id"], ws["upload_id"] = str(info.id), str(up.id)
        save_workspace(project_id, ws)
        return {"upload": _upload(up), "snapshot": _snapshot(info), "snapshot_created": created,
                "encoding": raw_upload.encoding, "structure": _structure(dataset)}

    def _read_file(kind: str, data: bytes, sheet: str | None, encoding: str | None):
        name = f"upload.{kind}"
        if kind == "csv":
            return dataprep.read_csv_bytes(data, name, encoding=encoding)
        if kind == "xlsx":
            return dataprep.read_xlsx_bytes(data, name, sheet=sheet)
        return dataprep.read_sav_bytes(data, name, encoding=encoding)

    @r.post(
        "/projects/{project_id}/uploads", status_code=201, tags=["data"],
        responses={201: {"model": R.UploadIngest}},
        openapi_extra={"requestBody": {"required": True, "content": {
            "multipart/form-data": {"schema": {"type": "object", "required": ["file"], "properties": {
                "file": {"type": "string", "format": "binary"}, "sheet": {"type": "string"},
                "encoding": {"type": "string"}}}},
            "application/json": {"schema": GoogleSheetUpload.model_json_schema()},
        }}},
    )
    async def upload(project_id: uuid.UUID, request: Request) -> dict:
        await run_in_threadpool(project_of, project_id)
        ctype = (request.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
        if ctype == "multipart/form-data":
            form = await request.form(max_files=1, max_fields=len(UPLOAD_FIELDS))
            unknown = sorted(set(form.keys()) - UPLOAD_FIELDS)
            if unknown:
                raise ApiError(422, "invalid_request", "모르는 양식 필드", {"fields": unknown})
            f = form.get("file")
            if not isinstance(f, UploadFile):
                raise ApiError(422, "missing_file", "file 필드가 없음")
            sheet, encoding = form.get("sheet"), form.get("encoding")
            if (sheet is not None and not isinstance(sheet, str)) or (encoding is not None and not isinstance(encoding, str)):
                raise ApiError(422, "invalid_request", "sheet, encoding 은 문자열")
            data = await f.read(settings.max_upload_bytes + 1)
            if len(data) > settings.max_upload_bytes:
                raise ApiError(413, "payload_too_large", "업로드 파일이 크기 한도를 넘음",
                               {"max_bytes": settings.max_upload_bytes})
            original = f.filename or ""
            ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
            if ext not in UPLOAD_KINDS:
                raise ApiError(415, "unsupported_file_type", "csv, xlsx, sav 파일만 받음", {"allowed": sorted(UPLOAD_KINDS)})
            kind = UPLOAD_KINDS[ext]
            raw, dataset = await run_in_threadpool(_read_file, kind, data, sheet or None, encoding or None)
            return await run_in_threadpool(_ingest, project_id, kind, original, raw, dataset)
        try:
            payload = json.loads(await request.body())
            body = GoogleSheetUpload.model_validate(payload)
        except (ValueError, ValidationError) as exc:
            detail = [{"loc": [str(x) for x in e["loc"]], "type": e["type"], "msg": e["msg"]}
                      for e in exc.errors()] if isinstance(exc, ValidationError) else []
            raise ApiError(422, "invalid_request", "요청 형식이 올바르지 않음", detail) from None
        raw, dataset = await run_in_threadpool(dataprep.read_google_sheet, body.google_sheet_url, gsheet_opener)
        return await run_in_threadpool(_ingest, project_id, "gsheet", raw.file_name, raw, dataset)

    @r.get("/projects/{project_id}/snapshots", tags=["data"], responses={200: {"model": R.SnapshotList}})
    def list_snapshots(project_id: uuid.UUID) -> dict:
        project_of(project_id)
        return {"snapshots": [_snapshot(s) for s in st.list_snapshots(project_id)]}

    @r.get("/projects/{project_id}/snapshots/{snapshot_id}", tags=["data"],
           responses={200: {"model": R.SnapshotDetail}})
    def get_snapshot(project_id: uuid.UUID, snapshot_id: uuid.UUID,
                     small_group_threshold: int = Query(SMALL_GROUP_DEFAULT, ge=1, le=SMALL_GROUP_MAX)) -> dict:
        state = snapshot_state(project_id, snapshot_id)
        ds = state.snapshot.dataset
        return {"snapshot": _snapshot(state.info), "base_snapshot_id": state.base_id,
                "hash": state.snapshot.snapshot_hash, "base_hash": state.snapshot.base_hash,
                "columns": ds.names, "codebook": codebook_dict(ds),
                "excluded": [{"row_id": k, "reason": v} for k, v in ds.excluded.items()],
                "changes": state.entries, "issues": issues_of(ds),
                "small_groups": dataprep.small_groups(ds, small_group_threshold),
                "small_group_threshold": small_group_threshold}

    @r.get("/projects/{project_id}/snapshots/{snapshot_id}/rows", tags=["data"], responses={200: {"model": R.RowsPage}})
    def get_rows(project_id: uuid.UUID, snapshot_id: uuid.UUID, offset: int = Query(0, ge=0),
                 limit: int = Query(100, ge=1, le=500)) -> dict:
        project_of(project_id)
        info = require_owned(st.get_snapshot(snapshot_id), project_id, "스냅숏")
        return rows_page(dataset_from_bytes(info.payload), offset, limit)

    @r.post("/projects/{project_id}/snapshots/{snapshot_id}/changes", status_code=201, tags=["data"], responses={201: {"model": R.ChangesResult}})
    def post_changes(project_id: uuid.UUID, snapshot_id: uuid.UUID, body: ChangeRequest) -> dict:
        state = snapshot_state(project_id, snapshot_id)
        ops = [o.model_dump() for o in body.operations]
        info, created, change, snap = apply_changes(st, project_id, state, ops, body.operator)
        ws = workspace_body(project_id)
        ws["current_snapshot_id"] = str(info.id)
        save_workspace(project_id, ws)
        return {"snapshot_id": info.id, "snapshot": _snapshot(info), "snapshot_created": created,
                "change_log_id": change.id, "n_operations": len(change.entries),
                "issues": issues_of(snap.dataset), "small_groups": dataprep.small_groups(snap.dataset)}

    @r.post("/projects/{project_id}/snapshots/{snapshot_id}/confirm-sample", tags=["data"], responses={200: {"model": R.ConfirmSample}})
    def confirm_sample(project_id: uuid.UUID, snapshot_id: uuid.UUID) -> dict:
        state = snapshot_state(project_id, snapshot_id)
        sample = confirm(state)
        if not sample.ok:
            return {"confirmed": False, "snapshot_id": snapshot_id, "refusals": [dict(o) for o in sample.offenses]}
        st.append_audit("sample.confirm", {"snapshot_id": str(snapshot_id), "sample_hash": sample.sample_hash,
                                           "n": sample.n}, project_id=project_id)
        ws = workspace_body(project_id)
        prev = ws.get("confirmed_sample")
        if prev and prev.get("snapshot_id") == str(snapshot_id) and prev.get("sample_hash") == sample.sample_hash:
            confirmed = prev  # 같은 표본을 다시 확정: 처음 확정한 시각을 유지
        else:
            confirmed = {"snapshot_id": str(snapshot_id), "sample_hash": sample.sample_hash, "n": sample.n,
                         "confirmed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
        ws["confirmed_sample"] = confirmed
        ws["current_snapshot_id"] = str(snapshot_id)
        doc, _created = save_workspace(project_id, ws)
        return {"confirmed": True, "snapshot_id": snapshot_id, "sample_hash": sample.sample_hash, "n": sample.n,
                "snapshot_hash": sample.snapshot_hash, "columns": sample.names,
                "confirmed_at": confirmed["confirmed_at"], "workspace_version": doc.version}

    # ---- T-40: 업로드 목록, 변수 프로파일, 범주 빈도, 코드 제안 ------------
    def _upload_snapshot(project_id: uuid.UUID, upload_id: uuid.UUID):
        for entry in st.list_audit(project_id):
            d = entry.detail or {}
            if entry.action == "upload.ingest" and d.get("upload_id") == str(upload_id):
                return uuid.UUID(d["snapshot_id"])
        return None

    @r.get("/projects/{project_id}/uploads", tags=["data"], responses={200: {"model": R.UploadList}})
    def list_uploads(project_id: uuid.UUID) -> dict:
        project_of(project_id)
        out = []
        for u in st.list_uploads(project_id):
            sid = _upload_snapshot(project_id, u.id)
            out.append({**_upload(u), "snapshot_id": sid})
        return {"uploads": out}

    @r.get("/projects/{project_id}/uploads/{upload_id}", tags=["data"], responses={200: {"model": R.UploadDetail}})
    def get_upload(project_id: uuid.UUID, upload_id: uuid.UUID) -> dict:
        """업로드 정보와 업로드 때의 구조 (원자료 스냅숏에서 dataprep 으로 다시 계산; 파생 자료는 저장하지 않음)."""
        project_of(project_id)
        up = require_owned(st.get_upload(upload_id), project_id, "업로드")
        sid = _upload_snapshot(project_id, up.id)
        if sid is None:
            raise ApiError(404, "not_found", "업로드의 원자료 스냅숏 기록이 없음")
        info = require_owned(st.get_snapshot(sid), project_id, "스냅숏")
        ds = dataset_from_bytes(info.payload)
        return {"upload": _upload(up), "snapshot": _snapshot(info), "structure": _structure(ds)}

    def _dataset(project_id: uuid.UUID, snapshot_id: uuid.UUID):
        return snapshot_state(project_id, snapshot_id).snapshot.dataset

    @r.get("/projects/{project_id}/snapshots/{snapshot_id}/profile", tags=["data"],
           responses={200: {"model": R.ProfilePage}})
    def snapshot_profile(project_id: uuid.UUID, snapshot_id: uuid.UUID, column: str | None = Query(None, min_length=1),
                         offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=200)) -> dict:
        """변수 프로파일 (dataprep.column_profile). column 을 주면 그 열 하나, 아니면 열 순서로 쪽 나눔."""
        ds = _dataset(project_id, snapshot_id)
        names = [column] if column is not None else ds.names[offset:offset + limit]
        return {"snapshot_id": snapshot_id, "total_columns": len(ds.names), "offset": 0 if column else offset,
                "profiles": [dataprep.column_profile(ds, n) for n in names]}

    @r.get("/projects/{project_id}/snapshots/{snapshot_id}/categories", tags=["data"],
           responses={200: {"model": R.CategoryList}})
    def snapshot_categories(project_id: uuid.UUID, snapshot_id: uuid.UUID, column: str | None = Query(None, min_length=1),
                            threshold: int = Query(SMALL_GROUP_DEFAULT, ge=1, le=SMALL_GROUP_MAX)) -> dict:
        """인구통계 변수(또는 column)의 범주 빈도와 소수 집단 표시 (dataprep.category_frequencies)."""
        ds = _dataset(project_id, snapshot_id)
        names = [column] if column is not None else ds.columns_with_role("demographic")
        return {"snapshot_id": snapshot_id, "threshold": threshold,
                "variables": [dataprep.category_frequencies(ds, n, threshold) for n in names]}

    @r.get("/projects/{project_id}/snapshots/{snapshot_id}/code-suggestion", tags=["data"],
           responses={200: {"model": R.CodeSuggestion}})
    def snapshot_code_suggestion(project_id: uuid.UUID, snapshot_id: uuid.UUID,
                                 column: str = Query(..., min_length=1)) -> dict:
        """문자 범주 → 숫자 코드 제안 (dataprep.suggest_codes; 적용하지 않음)."""
        return {"snapshot_id": snapshot_id, **dataprep.suggest_codes(_dataset(project_id, snapshot_id), column)}

    @r.get("/projects/{project_id}/snapshots/{snapshot_id}/export.xlsx", tags=["data"],
           response_class=Response, responses={200: {"content": {XLSX_TYPE: {}}}})
    def export_snapshot(project_id: uuid.UUID, snapshot_id: uuid.UUID) -> Response:
        state = snapshot_state(project_id, snapshot_id)
        model = dataprep.step_export(state.snapshot, state.entries, {"snapshot_id": str(snapshot_id)})
        buf = io.BytesIO()
        exporting.step_data_to_xlsx(model, buf)
        return _download(buf.getvalue(), XLSX_TYPE, f"analysis03-step{state.info.step}-{_stamp()}.xlsx")

    # ---- 문서 ------------------------------------------------------------
    def _validate_doc(project_id: uuid.UUID, kind: str, body: Any) -> Any:
        try:
            if kind == "mapping":
                doc = MappingDoc.model_validate(body)
                plain = json.loads(doc.model_dump_json())
                sample = confirmed_sample(snapshot_state(project_id, doc.sample_snapshot_id))
                check_mapping(plain, sample)
                return plain
            if kind == "settings":
                doc = SettingsDoc.model_validate(body)
                DisplaySettings(**doc.display.model_dump())
                return doc.model_dump()
            if kind == "hypotheses":
                doc = HypothesesDoc.model_validate(body)
                try:
                    hl = modelspec.HypothesisList.from_dict(doc.hypotheses)
                except (KeyError, TypeError, ValueError):
                    raise ApiError(422, "invalid_hypotheses", "가설 목록 형식이 올바르지 않음") from None
                overrides = {k: v.model_dump() for k, v in doc.overrides.items()}
                criteria = {k: v.model_dump() for k, v in doc.criteria.items()}
                _check_overrides(hl, overrides)
                _check_criteria(hl, criteria)
                return {"hypotheses": hl.to_dict(), "criteria": criteria, "overrides": overrides}
            if kind == MEASUREMENT_DOC:
                return _validate_measurement(project_id, MeasurementDoc.model_validate(body))
        except ValidationError as exc:
            detail = [{"loc": [str(x) for x in e["loc"]], "type": e["type"], "msg": e["msg"]} for e in exc.errors()]
            raise ApiError(422, "invalid_document", "문서 형식이 올바르지 않음", detail) from None
        except ValueError as exc:
            raise ApiError(422, "invalid_document", "문서 값이 올바르지 않음", {"problem": str(exc)}) from None
        graph, errors = modelspec.load_graph(body)
        if graph is not None:
            errors = modelspec.validate(graph)
        if errors:
            raise ApiError(422, "invalid_model", "연구모형 그래프 검사 오류", {"errors": errors})
        return graph.to_dict()

    def _validate_measurement(project_id: uuid.UUID, doc: MeasurementDoc) -> dict:
        """측정 모형: mapping 버전이 있고 표본이 같으며, 제외 문항이 mapping 에 있고, 근거 실행이 모두 끝났고
        같은 표본 스냅숏·mapping 버전이며 종류가 맞는지 (요인분석 / 신뢰도)."""
        try:
            mapping = st.get_doc(project_id, "mapping", doc.mapping_version)
        except store_pkg.NotFound:
            raise ApiError(422, "mapping_version_unknown", "측정 모형의 mapping 버전이 없음",
                           {"mapping_version": doc.mapping_version}) from None
        if str(mapping.body["sample_snapshot_id"]) != str(doc.sample_snapshot_id):
            raise ApiError(422, "sample_mismatch", "측정 모형의 표본 스냅숏이 mapping 의 표본과 다름")
        plain = json.loads(doc.model_dump_json())
        plain["thresholds"] = doc.thresholds.given()
        try:
            clean = planner.check_measurement(plain, mapping.body)
        except planner.measurement.MeasurementError as exc:
            raise ApiError(422, exc.code, "측정 모형 값이 올바르지 않음", exc.detail) from None
        except planner.efa.EfaSuggestionError as exc:
            raise ApiError(422, exc.code, "기준값이 올바르지 않음", exc.detail) from None
        for field_name, want in (("efa_run_ids", "factor"), ("reliability_run_ids", "reliability")):
            for rid in clean[field_name]:
                try:
                    run = owned_run(project_id, uuid.UUID(rid))
                except (ApiError, store_pkg.NotFound):
                    raise ApiError(422, "run_unknown", "근거 실행이 이 프로젝트에 없음", {"run_id": rid}) from None
                req = run.request
                problems = []
                if run.status != "done" or run.result is None:
                    problems.append("not_finished")
                if req.get("sample_snapshot_id") != clean["sample_snapshot_id"]:
                    problems.append("sample_mismatch")
                if req.get("mapping_version") != clean["mapping_version"]:
                    problems.append("mapping_version_mismatch")
                if req["analysis"]["request"]["type"] != want:
                    problems.append("wrong_analysis_type")
                if problems:
                    raise ApiError(422, "run_not_usable", "근거 실행을 측정 모형에 쓸 수 없음",
                                   {"run_id": rid, "field": field_name, "problems": problems})
        return clean

    @r.get("/projects/{project_id}/docs/{kind}", tags=["docs"], responses={200: {"model": R.Doc}})
    def get_doc(project_id: uuid.UUID, kind: DocKind, version: int | None = Query(None, ge=1)) -> dict:
        project_of(project_id)
        return _doc(st.get_doc(project_id, kind, version))

    @r.put("/projects/{project_id}/docs/{kind}", tags=["docs"], responses={200: {"model": R.DocPutResult}})
    def put_doc(project_id: uuid.UUID, kind: DocKind, body: DocPut) -> dict:
        project_of(project_id)
        clean = _validate_doc(project_id, kind, body.body)
        doc, created = st.put_doc(project_id, kind, clean)
        return {**_doc(doc), "created": created}

    @r.get("/projects/{project_id}/docs/{kind}/versions", tags=["docs"], responses={200: {"model": R.DocVersions}})
    def doc_versions(project_id: uuid.UUID, kind: DocKind) -> dict:
        project_of(project_id)
        return {"kind": kind, "versions": [{"version": d.version, "sha256": d.sha256, "created_at": d.created_at}
                                           for d in st.list_doc_versions(project_id, kind)]}

    # ---- 모형 도우미 (저장 없음) -----------------------------------------
    def _graph(d: dict):
        graph, errors = modelspec.load_graph(d)
        if graph is None:
            raise ApiError(422, "invalid_model", "연구모형 그래프 형식 오류", {"errors": errors})
        return graph

    @r.post("/projects/{project_id}/model/match", tags=["model"], responses={200: {"model": R.MatchResponse}})
    def model_match(project_id: uuid.UUID, body: MatchRequest) -> dict:
        project_of(project_id)
        graph = _graph(body.graph)
        result = modelspec.match(graph)
        expanded = []
        codes = {e.get("code") for e in result.errors}
        if "multiple_x" in codes or "multiple_y" in codes:
            graphs = modelspec.expand_multi_x(graph, body.others_as_cov) if "multiple_x" in codes else [graph]
            for g in graphs:
                sub = modelspec.expand_multi_y(g) if len(g.by_role("Y")) > 1 else [g]
                for h in sub:
                    expanded.append({"graph": h.to_dict(), "match": modelspec.match(h).to_dict()})
        return {"match": result.to_dict(), "expanded": expanded}

    @r.post("/projects/{project_id}/model/hypotheses", tags=["model"], responses={200: {"model": R.HypothesesResponse}})
    def model_hypotheses(project_id: uuid.UUID, body: HypothesesRequest) -> dict:
        project_of(project_id)
        graph = _graph(body.graph)
        match = modelspec.match(graph)
        sub_factors = body.sub_factors
        mapping = latest_doc(project_id, "mapping")
        if sub_factors is None and mapping is not None:
            sub_factors = mapping_sub_factors(mapping.body)
        new = modelspec.hypotheses(graph, match, sub_factors=sub_factors or {})
        stored = latest_doc(project_id, "hypotheses")
        merged_with = None
        if stored is not None and new.status == "ok":
            new = modelspec.merge(modelspec.HypothesisList.from_dict(stored.body["hypotheses"]), new)
            merged_with = stored.version
        return {"hypotheses": new.to_dict(), "merged_with_version": merged_with, "match": match.to_dict()}

    # ---- 분석 ------------------------------------------------------------
    def submit(project, snapshot_id: uuid.UUID, sample, analysis_id: str, request: dict, group: dict | None,
               mapping, measurement=None) -> dict:
        """분석 하나를 실행으로 만들고 (같은 요청이면 같은 실행) 끝나지 않았으면 작업을 넣는다."""
        req = dict(request)
        seed_derived = needs_seed(req)
        if seed_derived:
            req["seed"] = request_seed(project.project_seed, analysis_id, group)
        normalized = repro.normalize_request(req)
        request_hash(normalized, group)  # group 검사 (runner 규칙)
        scores = [] if mapping is None else mapping_scores(effective_body(mapping, measurement))
        stored_request = {
            "format": RUN_REQUEST_FORMAT,
            "sample_snapshot_id": str(snapshot_id),
            "analysis": {"id": analysis_id, "request": normalized, "group": group},
            "scores": scores,
            "mapping_version": None if mapping is None else mapping.version,
            "measurement_version": None if measurement is None else measurement.version,
        }
        seed = normalized.get("seed") if normalized["type"] == "process" else None
        run, created = st.get_or_create_run(project.id, sample.sample_hash, stored_request, ENGINE_VERSION, seed)
        job = None
        if run.status == "pending":
            active = [j for j in st.list_jobs(project.id) if j.run_id == run.id and j.status in ("queued", "running")]
            job = active[0] if active else st.enqueue(project.id, JOB_KIND, {"run_id": str(run.id)}, run_id=run.id)
        return {"run_id": run.id, "job_id": None if job is None else job.id, "status": run.status,
                "created": created, "seed": seed, "seed_derived": seed_derived}

    @r.post("/projects/{project_id}/analyses", status_code=202, tags=["analyses"], responses={202: {"model": R.SubmitResult}})
    def submit_analysis(project_id: uuid.UUID, body: AnalysisSubmit) -> dict:
        project = project_of(project_id)
        state = load_snapshot(st, project_id, body.sample_snapshot_id)
        sample = confirmed_sample(state)
        a = body.analysis
        group = None if a.group is None else {"variable": a.group.variable, "value": float(a.group.value)}
        mapping = latest_doc(project_id, "mapping")
        measurement = effective_measurement_of(project_id, mapping)
        if mapping is not None:
            check_mapping(effective_body(mapping, measurement), sample)
        out = submit(project, body.sample_snapshot_id, sample, a.id, dict(a.request), group, mapping, measurement)
        return {**out, "measurement_version": None if measurement is None else measurement.version}

    @r.get("/projects/{project_id}/runs/{run_id}", tags=["analyses"], responses={200: {"model": R.RunDetail}})
    def get_run(project_id: uuid.UUID, run_id: uuid.UUID) -> dict:
        run = owned_run(project_id, run_id)
        result = run_result(run) if run.status == "done" and run.result is not None else None
        return {"run": _run_meta(run), "result": result,
                "display_order": None if result is None else run_display_order(run)}

    @r.get("/projects/{project_id}/runs/{run_id}/tables", tags=["analyses"], responses={200: {"model": R.RunTables}})
    def get_run_tables(project_id: uuid.UUID, run_id: uuid.UUID) -> dict:
        run = owned_run(project_id, run_id)
        isettings = display_settings(project_id)
        result, kind, tables, paras = render_run(run, isettings)
        inputs = []
        hyp = latest_doc(project_id, "hypotheses")
        plan = None if hyp is None else hypotheses_plan(project_id)
        if plan is not None:
            a = run.request["analysis"]
            ids = list(planner.match_runs(plan, [{"run_id": str(run.id), "request": a["request"],
                                                  "group": a.get("group")}]))
            inputs = planner.verdict_inputs(plan, hyp.body, ids, result, isettings.alpha)
        index = report_screens.verification_index(result)
        blocks = report_screens.output_blocks(kind, result)
        out_tables = []
        for t in tables:
            tv, cells = report_screens.rendered_verification(result, t, index)
            d = _table(t)
            for drow, crow in zip(d["rows"], cells):
                for dc, mark in zip(drow, crow):
                    if mark is not None:
                        dc["verification"] = mark
            d["verification"] = tv
            d["blocks"] = report_screens.table_blocks(t, blocks)
            out_tables.append(d)
        return {"run_id": run.id, "analysis_type": kind, "result_status": result["status"],
                "tables": out_tables,
                "paragraphs": [interpret_catalog.paragraph_dict(p) for p in paras],
                "verdict_inputs": inputs,
                "verification": result.get("verification"),
                "result_tables": report_screens.result_marks(result),
                "spss_layout": exporting.has_spss_layout(kind, result),
                "output_blocks": blocks}

    @r.get("/projects/{project_id}/runs/{run_id}/spss-layout", tags=["analyses"],
           responses={200: {"model": R.SpssLayoutResponse}})
    def get_run_spss_layout(project_id: uuid.UUID, run_id: uuid.UUID) -> dict:
        """SPSS 배치 (exporting.layouts_for) + 논문 표 칸 ↔ 배치 칸 대응. 배치가 없는 종류는 404 no_spss_layout."""
        run = owned_run(project_id, run_id)
        isettings = display_settings(project_id)
        result, kind, tables, _paras = render_run(run, isettings)
        layouts = exporting.layouts_for(kind, run.request["analysis"]["request"], result)
        if not layouts:
            raise ApiError(404, "no_spss_layout", "이 분석 종류(또는 결과)에는 SPSS 배치가 없음",
                           {"analysis_type": kind, "available_for": list(exporting.spss_layout.LAYOUT_TYPES)})
        return {"run_id": run.id, "analysis_type": kind,
                "layouts": [exporting.layout_dict(lay, result, tables) for lay in layouts]}

    @r.get("/projects/{project_id}/jobs/{job_id}", tags=["analyses"], responses={200: {"model": R.Job}})
    def get_job(project_id: uuid.UUID, job_id: uuid.UUID) -> dict:
        project_of(project_id)
        return _job(require_owned(st.get_job(job_id), project_id, "작업"))

    @r.post("/projects/{project_id}/jobs/{job_id}/cancel", tags=["analyses"], responses={200: {"model": R.Job}})
    def cancel_job(project_id: uuid.UUID, job_id: uuid.UUID) -> dict:
        project_of(project_id)
        require_owned(st.get_job(job_id), project_id, "작업")
        return _job(st.request_cancel(job_id))

    # ---- 가설 ------------------------------------------------------------
    def _runs_for(project_id: uuid.UUID, run_ids) -> list:
        return [owned_run(project_id, rid) for rid in dict.fromkeys(run_ids)]

    def _hypotheses_doc(project_id: uuid.UUID):
        doc = latest_doc(project_id, "hypotheses")
        if doc is None:
            raise ApiError(404, "not_found", "저장된 가설 문서가 없음")
        return doc

    @r.post("/projects/{project_id}/hypotheses/evaluate", tags=["hypotheses"], responses={200: {"model": R.Evaluation}})
    def evaluate(project_id: uuid.UUID, body: EvaluateRequest) -> dict:
        """가설 판정. 계획은 지금 문서(와 저장된 계획의 설정)로 만들고, 실행은 run_ids 를 주면 그 실행,
        주지 않으면 계획으로 제출한 실행 기록에서 찾아 계획의 분석에 대응시킨다 (planner.match_runs)."""
        project_of(project_id)
        doc = _hypotheses_doc(project_id)
        isettings = display_settings(project_id)
        plan = hypotheses_plan(project_id)
        if plan is None:
            raise ApiError(404, "not_found", "저장된 연구모형 문서가 없음 (계획을 만들 수 없음)")
        if body.run_ids is not None:
            runs = [{"run_id": str(run.id), "request": run.request["analysis"]["request"],
                     "group": run.request["analysis"].get("group"), "result": run_result(run)}
                    for run in _runs_for(project_id, body.run_ids)]
        else:
            runs = recorded_runs(project_id)
        matched = planner.match_runs(plan, runs)
        results = {aid: r["result"] for aid, r in matched.items()}
        run_ids = {aid: r["run_id"] for aid, r in matched.items()}
        try:
            out = planner.evaluate(plan, doc.body, results, run_ids=run_ids, alpha=isettings.alpha)
        except ValueError as exc:
            raise ApiError(422, "invalid_override", "저장된 수동 판정이 올바르지 않음", {"problem": str(exc)}) from None
        stored = latest_doc(project_id, planning.PLAN_DOC)
        return {"hypotheses_version": doc.version, "plan_version": None if stored is None else stored.version,
                "plan_hash": plan.hash, "results": out}

    # ---- 분석 계획 -------------------------------------------------------
    def current_docs(project_id: uuid.UUID) -> dict:
        docs = {kind: latest_doc(project_id, kind) for kind in planning.SOURCE_KINDS}
        docs["measurement"] = effective_measurement_of(project_id, docs["mapping"])
        return docs

    def stored_plan(project_id: uuid.UUID):
        doc = latest_doc(project_id, planning.PLAN_DOC)
        return doc, (None if doc is None else planner.Plan.from_dict(doc.body))

    def plan_from_docs(project, docs: dict, settings_body: dict | None, *, with_standard: bool):
        model, mapping, hyp = docs.get("model"), docs.get("mapping"), docs.get("hypotheses")
        if model is None:
            raise ApiError(404, "not_found", "저장된 연구모형 문서가 없음")
        if mapping is None and with_standard:
            raise ApiError(404, "not_found", "저장된 mapping 문서가 없음")
        s = planning.settings_for(settings_body, project.project_seed)
        try:
            planner.normalize_settings(s)
        except planner.PlanSettingsError as exc:
            raise ApiError(422, "invalid_plan_settings", "계획 설정이 올바르지 않음", {"problem": str(exc)}) from None
        standard = None
        if with_standard:
            sample = confirmed_sample(load_snapshot(st, project.id, uuid.UUID(str(mapping.body["sample_snapshot_id"]))))
            g = s.get("comparison_group")
            if g is not None and g in sample.names and sample.meta(g).role == "demographic":
                if not s.get("comparison_codes"):
                    s["comparison_codes"] = planning.comparison_codes(sample, g)
                s["comparison_sizes"] = planning.comparison_sizes(sample, g, s["comparison_codes"])
            columns = [{"name": n, "role": sample.meta(n).role} for n in sample.names]
            standard = planner.standard_analyses(effective_body(mapping, docs.get("measurement")), columns, s)
        try:
            return planner.build_plan(model.body, None if hyp is None else hyp.body,
                                      None if mapping is None else effective_body(mapping, docs.get("measurement")),
                                      s, standard=standard, sources=planning.sources(docs))
        except ValueError as exc:
            raise ApiError(422, "invalid_plan_settings", "계획 설정이 올바르지 않음", {"problem": str(exc)}) from None

    def hypotheses_plan(project_id: uuid.UUID):
        """판정에 쓸 계획: 저장된 계획이 지금 문서로 만든 것이면 그 계획, 아니면 지금 문서로 다시 만든 가설
        계획 (저장된 계획의 설정을 씀). 연구모형 문서가 없으면 None."""
        docs = current_docs(project_id)
        if docs["model"] is None:
            return None
        _doc_, plan = stored_plan(project_id)
        if plan is not None and not planning.outdated(plan.sources, docs):
            return plan
        base = None if plan is None else plan.settings
        return plan_from_docs(project_of(project_id), docs, base, with_standard=False)

    def recorded_runs(project_id: uuid.UUID) -> list[dict]:
        record = latest_doc(project_id, planning.PLAN_RUN_DOC)
        out = []
        for entry in [] if record is None else record.body.get("runs", []):
            run = st.get_run(uuid.UUID(entry["run_id"]))
            if run.project_id != project_id or run.status != "done" or run.result is None:
                continue
            a = run.request["analysis"]
            out.append({"run_id": str(run.id), "request": a["request"], "group": a.get("group"),
                        "result": run_result(run)})
        return out

    @r.post("/projects/{project_id}/plan", tags=["plan"], responses={200: {"model": R.DocPutResult}})
    def make_plan(project_id: uuid.UUID, body: PlanRequest | None = None) -> dict:
        """저장된 model·hypotheses·mapping 문서로 계획을 만들어 문서 종류 plan 으로 저장한다 (버전)."""
        project = project_of(project_id)
        settings_body = None if body is None or body.settings is None else body.settings.model_dump()
        plan = plan_from_docs(project, current_docs(project_id), settings_body, with_standard=True)
        doc, created = st.put_doc(project_id, planning.PLAN_DOC, plan.to_dict())
        return {**_doc(doc), "created": created}

    @r.get("/projects/{project_id}/plan", tags=["plan"], responses={200: {"model": R.Doc}})
    def get_plan(project_id: uuid.UUID, version: int | None = Query(None, ge=1)) -> dict:
        project_of(project_id)
        return _doc(st.get_doc(project_id, planning.PLAN_DOC, version))

    @r.post("/projects/{project_id}/plan/run", status_code=202, tags=["plan"], responses={202: {"model": R.PlanRunResult}})
    def run_plan(project_id: uuid.UUID, body: PlanRunRequest) -> dict:
        """계획한 분석을 모두 제출한다 (같은 요청은 같은 실행 — 다시 불러도 새 작업이 생기지 않음)."""
        project = project_of(project_id)
        doc, plan = stored_plan(project_id)
        if plan is None:
            raise ApiError(404, "not_found", "저장된 계획이 없음 (POST /plan 먼저)")
        docs = current_docs(project_id)
        changed = planning.outdated(plan.sources, docs)
        if changed:
            raise ApiError(409, "plan_stale", "계획을 만든 뒤 문서가 바뀜: 계획을 다시 만드세요", {"changed": changed})
        state = load_snapshot(st, project_id, body.sample_snapshot_id)
        sample = confirmed_sample(state)
        mapping = docs["mapping"]
        measurement = docs["measurement"]
        if mapping is not None:
            check_mapping(effective_body(mapping, measurement), sample)
        sections = ("standard", "hypotheses") if body.which == "all" else (body.which,)
        out, entries = {}, []
        for a in plan.analyses:
            if a["section"] not in sections:
                continue
            sub = submit(project, body.sample_snapshot_id, sample, a["id"], a["request"], a.get("group"), mapping,
                         measurement)
            out[a["id"]] = {"run_id": sub["run_id"], "job_id": sub["job_id"], "status": sub["status"],
                            "created": sub["created"]}
            entries.append({"analysis_id": a["id"], "run_id": str(sub["run_id"]),
                            "job_id": None if sub["job_id"] is None else str(sub["job_id"]),
                            "request_hash": a["request_hash"], "sample_snapshot_id": str(body.sample_snapshot_id),
                            "plan_version": doc.version})
        previous = latest_doc(project_id, planning.PLAN_RUN_DOC)
        st.put_doc(project_id, planning.PLAN_RUN_DOC,
                   planning.record_runs(None if previous is None else previous.body, entries))
        return {"plan_version": doc.version, "plan_hash": plan.hash, "which": body.which, "analyses": out}

    @r.get("/projects/{project_id}/plan/status", tags=["plan"], responses={200: {"model": R.PlanStatus}})
    def plan_status(project_id: uuid.UUID) -> dict:
        """분석마다 실행 상태·진행률과 낡음 (planning 모듈 문서의 이유 코드)."""
        doc, plan, changed, items = plan_items(project_id)
        if plan is None:
            raise ApiError(404, "not_found", "저장된 계획이 없음 (POST /plan 먼저)")
        return {"plan_version": doc.version, "plan_hash": plan.hash, "plan_outdated": changed,
                "analyses": [{k: v for k, v in i.items() if not k.startswith("_")} for i in items]}

    def plan_items(project_id: uuid.UUID):
        """(계획 문서, 계획, 낡은 출처, 분석 항목들). 항목의 ``_run`` 은 실행 객체 (내부용). 계획이 없으면 None 들."""
        project = project_of(project_id)
        doc, plan = stored_plan(project_id)
        if plan is None:
            return None, None, [], []
        docs = current_docs(project_id)
        changed = planning.outdated(plan.sources, docs)
        fresh_hashes = {a["request_hash"] for a in plan.analyses}
        if changed and docs["model"] is not None and docs["mapping"] is not None:
            try:
                fresh = plan_from_docs(project, docs, plan.settings, with_standard=True)
                fresh_hashes = {a["request_hash"] for a in fresh.analyses}
            except ApiError:
                fresh_hashes = set()
        elif changed:
            fresh_hashes = set()
        record = latest_doc(project_id, planning.PLAN_RUN_DOC)
        by_hash: dict[str, dict] = {}
        for entry in [] if record is None else record.body.get("runs", []):
            by_hash[entry["request_hash"]] = entry  # 나중 기록이 앞선다
        jobs = {j.id: j for j in st.list_jobs(project_id)}
        items = []
        for a in plan.analyses:
            entry = by_hash.get(a["request_hash"])
            run = None if entry is None else st.get_run(uuid.UUID(entry["run_id"]))
            job = None
            if entry is not None and entry.get("job_id"):
                job = jobs.get(uuid.UUID(entry["job_id"]))
            reasons = planning.stale_reasons(a, run, changed, fresh_hashes, docs["mapping"], docs["measurement"])
            items.append({
                "id": a["id"], "section": a["section"], "purpose": a["purpose"], "group": a.get("group"),
                "status": "not_run" if run is None else run.status,
                "run_id": None if run is None else run.id,
                "job": None if job is None else {"id": job.id, "status": job.status, "progress": job.progress,
                                                 "total": job.total},
                "stale": run is not None and bool(reasons), "stale_reasons": reasons, "_run": run,
            })
        return doc, plan, changed, items

    @r.post("/projects/{project_id}/hypotheses/{hypothesis_id}/override", tags=["hypotheses"], responses={200: {"model": R.DocPutResult}})
    def override(project_id: uuid.UUID, hypothesis_id: str, body: OverrideRequest) -> dict:
        project_of(project_id)
        doc = _hypotheses_doc(project_id)
        hl = modelspec.HypothesisList.from_dict(doc.body["hypotheses"])
        overrides = dict(doc.body.get("overrides") or {})
        overrides[hypothesis_id] = {"status": body.status, "reason": body.reason}
        _check_overrides(hl, overrides)
        new, created = st.put_doc(project_id, "hypotheses", {"hypotheses": doc.body["hypotheses"],
                                                              "criteria": doc.body.get("criteria") or {},
                                                              "overrides": overrides})
        return {**_doc(new), "created": created}

    # ---- 내보내기 --------------------------------------------------------
    def _rendered(project_id: uuid.UUID, run_ids):
        isettings = display_settings(project_id)
        out = []
        for run in _runs_for(project_id, run_ids):
            _result, _kind, tables, paras = render_run(run, isettings)
            out.append((run, tables, paras))
        if not any(tables for _run, tables, _p in out):
            raise ApiError(422, "no_tables", "이 분석 종류에는 아직 논문 표 명세가 없음")
        return out

    @r.post("/projects/{project_id}/exports/tables.xlsx", tags=["exports"], response_class=Response,
            responses={200: {"content": {XLSX_TYPE: {}}}})
    def export_tables_xlsx(project_id: uuid.UUID, body: RunIds) -> Response:
        project_of(project_id)
        tables = [t for _run, ts, _p in _rendered(project_id, body.run_ids) for t in ts]
        buf = io.BytesIO()
        exporting.tables_to_xlsx(tables, buf)
        return _download(buf.getvalue(), XLSX_TYPE, f"analysis03-tables-{_stamp()}.xlsx")

    @r.post("/projects/{project_id}/exports/tables.docx", tags=["exports"], response_class=Response,
            responses={200: {"content": {DOCX_TYPE: {}}}})
    def export_tables_docx(project_id: uuid.UUID, body: RunIds) -> Response:
        project_of(project_id)
        tables, interpretations = [], []
        for _run, ts, paras in _rendered(project_id, body.run_ids):
            for i, t in enumerate(ts):
                tables.append(t)
                interpretations.append([p.text for p in paras] if i == len(ts) - 1 else None)
        buf = io.BytesIO()
        exporting.tables_to_docx(tables, buf, interpretations=interpretations)
        return _download(buf.getvalue(), DOCX_TYPE, f"analysis03-tables-{_stamp()}.docx")

    @r.post("/projects/{project_id}/exports/repro.zip", tags=["exports"], response_class=Response,
            responses={200: {"content": {ZIP_TYPE: {}}}})
    def export_repro(project_id: uuid.UUID, body: RunIds) -> Response:
        project_of(project_id)
        runs = _runs_for(project_id, body.run_ids)
        return _download(repro_package(runs), ZIP_TYPE, f"analysis03-repro-{_stamp()}.zip")

    def repro_package(runs, notice=()) -> bytes:
        """재현 패키지 (검사는 부르는 쪽). result_hash 는 statcore 내용 해시 (환경과 무관; repro 문서)."""
        snapshots = {run.request["sample_snapshot_id"] for run in runs}
        scores = {json.dumps(run.request["scores"], sort_keys=True) for run in runs}
        engines = {run.engine_version for run in runs}
        if len(snapshots) != 1 or len(scores) != 1 or len(engines) != 1:
            raise ApiError(409, "runs_not_compatible",
                           "재현 패키지의 실행은 같은 표본 스냅숏·점수 정의·엔진 버전이어야 함")
        ids = [run.request["analysis"]["id"] for run in runs]
        if len(set(ids)) != len(ids):
            raise ApiError(409, "duplicate_analysis_id", "재현 패키지의 분석 id 가 겹침")
        state = load_snapshot(st, runs[0].project_id, uuid.UUID(snapshots.pop()))
        sample = confirmed_sample(state)
        if any(run.sample_sha256 != sample.sample_hash for run in runs):
            raise ApiError(500, "integrity_error", "실행의 표본 해시가 스냅숏의 표본과 다름")
        if any(run.status != "done" or run.result_sha256 is None for run in runs):
            raise ApiError(409, "run_not_finished", "끝나지 않은 분석 실행이 있음")
        analyses = [{**run.request["analysis"], "result_hash": serialize.result_hash(run_result(run))}
                    for run in runs]
        return repro.build_package(sample, analyses=analyses, scores=runs[0].request["scores"],
                                   engine_version=engines.pop(),
                                   generated_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), notice=notice)

    # ---- T-40: 템플릿, 메타, 요인분석 제안 ---------------------------------
    @r.get("/templates", tags=["model"], responses={200: {"model": R.TemplateCatalog}})
    def templates() -> dict:
        """템플릿 카드 24개 (네 묶음) + 빈 캔버스 (planner.template_catalog). 그림은 graph 로 UI 가 그린다."""
        return planner.template_catalog()

    @r.get("/meta", tags=["system"], responses={200: {"model": R.Meta}})
    def meta() -> dict:
        """업로드·자료 한도, 받는 파일 종류, 버전, 저장 암호화 상태 (비밀 정보·경로 없음)."""
        from dataprep import limits as dp_limits

        return {"app_version": __version__, "engine_version": ENGINE_VERSION,
                "max_upload_bytes": settings.max_upload_bytes, "max_json_bytes": settings.max_json_bytes,
                "max_file_bytes": dp_limits.MAX_FILE_BYTES, "max_rows": dp_limits.MAX_ROWS,
                "max_columns": dp_limits.MAX_COLUMNS, "upload_kinds": sorted(UPLOAD_KINDS),
                "google_sheet": True, "doc_kinds": list(DOC_KINDS),
                "small_group_threshold": {"default": SMALL_GROUP_DEFAULT, "min": 1, "max": SMALL_GROUP_MAX},
                "efa_thresholds": {k: {"default": d, "min": lo, "max": hi}
                                   for k, (d, lo, hi) in planner.efa.THRESHOLDS.items()},
                "report_sections": list(REPORT_SECTION_KEYS),
                "encryption": st.encryption_info()}

    @r.post("/projects/{project_id}/efa/suggest", tags=["analyses"], responses={200: {"model": R.EfaSuggestion}})
    def efa_suggest(project_id: uuid.UUID, body: EfaSuggestRequest) -> dict:
        """끝난 요인분석 실행의 문항 제거 제안 (planner.efa_suggestion; 적용하지 않음). 설계 구조는 그 실행이
        기록한 mapping 버전의 문서."""
        run = owned_run(project_id, body.run_id)
        if run.request["analysis"]["request"]["type"] != "factor":
            raise ApiError(422, "not_factor_run", "요인분석 실행이 아님")
        result = run_result(run)
        mv = run.request.get("mapping_version")
        if mv is None:
            raise ApiError(422, "mapping_unknown", "실행에 mapping 버전 기록이 없음 (설계 구조를 알 수 없음)")
        mapping = st.get_doc(project_id, "mapping", mv)
        out = planner.efa_suggestion(result, mapping.body, None if body.thresholds is None else body.thresholds.given())
        if out["status"] == "error":
            raise ApiError(422, out["code"], "문항 제거 제안을 만들 수 없음", out["detail"])
        return {"run_id": run.id, "mapping_version": mv, **out}

    # ---- T-40: 작업 상태 (workspace) -----------------------------------------
    def workspace_view(project_id: uuid.UUID) -> dict:
        ws = workspace_body(project_id)
        doc = latest_doc(project_id, WORKSPACE_DOC)
        cur = ws.get("current_snapshot_id")
        upload_id = None
        if cur is not None:
            base = str(load_snapshot(st, project_id, uuid.UUID(cur)).base_id)
            upload_id = ws.get("snapshot_uploads", {}).get(base)
        conf = ws.get("confirmed_sample")
        docs = current_docs(project_id)
        mapping, model, hyp = docs["mapping"], docs["model"], docs["hypotheses"]
        measurement_doc = latest_doc(project_id, MEASUREMENT_DOC)
        marks = ws.get("steps") or {}
        states: dict[str, dict] = {}

        def put(step, state, reasons=()):
            mark = marks.get(step)
            states[step] = {"step": int(step), "name": STEP_NAMES[step], "state": state, "reasons": list(reasons),
                            "marked_done": bool(mark and mark.get("done")),
                            "label": {"stale": "재실행 필요"}.get(state)}

        put("1", "done" if cur is not None else "not_started")
        m2 = marks.get("2")
        if m2 and m2.get("done"):
            put("2", "stale" if m2.get("snapshot_id") != cur else "done",
                ["snapshot_changed"] if m2.get("snapshot_id") != cur else [])
        else:
            put("2", "not_started")
        if conf is None:
            put("3", "not_started")
        else:
            put("3", "stale" if conf["snapshot_id"] != cur else "done",
                ["snapshot_changed"] if conf["snapshot_id"] != cur else [])
        if mapping is None:
            put("4", "not_started")
        else:
            bad = conf is None or str(mapping.body["sample_snapshot_id"]) != conf["snapshot_id"]
            put("4", "stale" if bad else "done", ["sample_changed"] if bad else [])
        if measurement_doc is None:
            put("5", "not_started")
        else:
            ok = docs["measurement"] is not None
            put("5", "done" if ok else "stale", [] if ok else ["mapping_changed"])
        put("6", "done" if model is not None else "not_started")
        if hyp is None:
            put("7", "not_started")
        else:
            older = model is not None and hyp.created_at < model.created_at
            put("7", "stale" if older else "done", ["model_changed"] if older else [])
        _pd, plan, changed, items = plan_items(project_id)
        if plan is None or not any(i["status"] != "not_run" for i in items):
            put("8", "not_started")
        elif changed or any(i["stale"] for i in items):
            put("8", "stale", (["plan_outdated:" + c for c in changed]
                               + sorted({r for i in items for r in i["stale_reasons"]})))
        elif all(i["status"] == "done" for i in items):
            put("8", "done")
        else:
            put("8", "not_started", ["runs_not_finished"])
        m9 = marks.get("9")
        put("9", "done" if (m9 and m9.get("done")) else "not_started")
        # 앞 단계가 낡았거나 시작되지 않았는데 끝난 것으로 보이는 뒤 단계는 재실행 필요
        blocked = None
        for step in STEPS:
            st_ = states[step]
            if blocked is not None and st_["state"] == "done":
                st_["state"], st_["label"] = "stale", "재실행 필요"
                st_["reasons"].append(f"earlier_step_{blocked}")
            if st_["state"] == "stale" and blocked is None:
                blocked = step
        return {"version": None if doc is None else doc.version,
                "current_snapshot_id": cur, "upload_id": upload_id, "confirmed_sample": conf,
                "steps": [states[k] for k in STEPS],
                "marks": {k: v for k, v in marks.items()},
                "docs": {k: None if d is None else {"version": d.version, "sha256": d.sha256}
                         for k, d in (("mapping", mapping), ("model", model), ("hypotheses", hyp),
                                      ("measurement", measurement_doc))},
                "measurement_effective": docs["measurement"] is not None,
                "plan_version": None if _pd is None else _pd.version}

    @r.get("/projects/{project_id}/workspace", tags=["projects"], responses={200: {"model": R.Workspace}})
    def get_workspace(project_id: uuid.UUID) -> dict:
        project_of(project_id)
        return workspace_view(project_id)

    @r.put("/projects/{project_id}/workspace", tags=["projects"], responses={200: {"model": R.Workspace}})
    def put_workspace(project_id: uuid.UUID, body: WorkspacePut) -> dict:
        """사용자가 정하는 부분 (지금 스냅숏, 단계 표시). 스냅숏은 이 프로젝트의 것이어야 한다."""
        project_of(project_id)
        ws = workspace_body(project_id)
        if body.current_snapshot_id is not None:
            require_owned(st.get_snapshot(body.current_snapshot_id), project_id, "스냅숏")
            ws["current_snapshot_id"] = str(body.current_snapshot_id)
        steps = dict(ws.get("steps") or {})
        for k, mark in body.steps.items():
            steps[k] = {"done": mark.done, "snapshot_id": ws.get("current_snapshot_id"),
                        "at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")} if mark.done else {"done": False}
        ws["steps"] = dict(sorted(steps.items()))
        save_workspace(project_id, ws)
        return workspace_view(project_id)

    # ---- T-40: 전체 보고서, 계획 재현 패키지 ---------------------------------
    def report_runs(project_id: uuid.UUID):
        doc, plan, changed, items = plan_items(project_id)
        if plan is None:
            raise ApiError(404, "not_found", "저장된 계획이 없음 (POST /plan 먼저)")
        runs = {}
        for i in items:
            run = i["_run"]
            entry = {"run_id": i["run_id"], "status": i["status"], "stale": i["stale"],
                     "stale_reasons": i["stale_reasons"], "_run": run}
            if run is not None and run.status == "done" and run.result is not None:
                entry.update(result=run_result(run), request=run.request["analysis"]["request"],
                             display_order=run_display_order(run))
            runs[i["id"]] = entry
        return doc, plan, runs

    def build_project_report(project_id: uuid.UUID, body: ReportRequest | None):
        _doc, plan, runs = report_runs(project_id)
        isettings = display_settings(project_id)
        hyp = latest_doc(project_id, "hypotheses")
        evaluation = None
        if hyp is not None:
            fresh = {aid: r["result"] for aid, r in runs.items() if "result" in r and not r["stale"]}
            ids = {aid: str(r["run_id"]) for aid, r in runs.items() if aid in fresh}
            try:
                evaluation = planner.evaluate(plan, hyp.body, fresh, run_ids=ids, alpha=isettings.alpha)
            except ValueError as exc:
                raise ApiError(422, "invalid_override", "저장된 수동 판정이 올바르지 않음", {"problem": str(exc)}) from None
        docs = current_docs(project_id)
        clean = {aid: {k: v for k, v in r.items() if k != "_run"} for aid, r in runs.items()}
        rep = interpret_report.build_report(
            plan.to_dict(), clean, evaluation=evaluation,
            hypotheses=None if hyp is None else hyp.body["hypotheses"],
            measurement=None if docs["measurement"] is None else docs["measurement"].body,
            settings=isettings, sections=None if body is None or body.sections is None else body.sections)
        return rep, runs

    @r.post("/projects/{project_id}/exports/report.docx", tags=["exports"], response_class=Response,
            responses={200: {"content": {DOCX_TYPE: {}}}})
    def export_report_docx(project_id: uuid.UUID, body: ReportRequest | None = None) -> Response:
        """논문형 전체 보고서 (표본 특성 → 측정도구 → 기술통계·상관 → 가설 검증 → 요약표). 끝나고 낡지 않은
        실행만 넣고, 빠진·낡은 실행은 첫 쪽 안내에 적는다. 머리글 X-Report-Missing 에 빠진 분석 수."""
        rep, _runs = build_project_report(project_id, body)
        buf = io.BytesIO()
        export_report.report_to_docx(rep, buf, chapter=None if body is None else body.chapter)
        resp = _download(buf.getvalue(), DOCX_TYPE, f"analysis03-report-{_stamp()}.docx")
        resp.headers["X-Report-Missing"] = str(len(rep.missing))
        return resp

    @r.post("/projects/{project_id}/exports/report.xlsx", tags=["exports"], response_class=Response,
            responses={200: {"content": {XLSX_TYPE: {}}}})
    def export_report_xlsx(project_id: uuid.UUID, body: ReportRequest | None = None) -> Response:
        rep, _runs = build_project_report(project_id, body)
        buf = io.BytesIO()
        export_report.report_to_xlsx(rep, buf, chapter=None if body is None else body.chapter)
        resp = _download(buf.getvalue(), XLSX_TYPE, f"analysis03-report-{_stamp()}.xlsx")
        resp.headers["X-Report-Missing"] = str(len(rep.missing))
        return resp

    @r.post("/projects/{project_id}/exports/plan-repro.zip", tags=["exports"], response_class=Response,
            responses={200: {"content": {ZIP_TYPE: {}}}})
    def export_plan_repro(project_id: uuid.UUID) -> Response:
        """저장된 계획의 끝나고 낡지 않은 실행 전부의 재현 패키지. 빠진·낡은 분석은 README 에 적는다."""
        _doc, plan, runs = report_runs(project_id)
        done, notice = [], []
        for a in plan.analyses:
            r_ = runs[a["id"]]
            if r_["status"] == "done" and not r_["stale"] and r_["_run"] is not None:
                done.append(r_["_run"])
            else:
                why = "재실행 필요 (" + ", ".join(r_["stale_reasons"]) + ")" if r_["stale"] else r_["status"]
                notice.append(f"{a['id']} ({a['purpose']}): {why}")
        if not done:
            raise ApiError(409, "no_finished_runs", "끝난 실행이 없음", {"missing": notice})
        uniq = list({run.id: run for run in done}.values())
        resp = _download(repro_package(uniq, notice), ZIP_TYPE, f"analysis03-plan-repro-{_stamp()}.zip")
        resp.headers["X-Report-Missing"] = str(len(notice))
        return resp

    return r


def _walk_items(items, parent=None):
    for item in items:
        yield item, parent
        yield from _walk_items(item.children, item)


def _check_criteria(hl, criteria: dict) -> None:
    """설정한 id 가 목록에 있고, method 는 매개 가설(또는 매개 자식을 가진 항목)에만 있는지."""
    known = {item.id: item for item, _p in _walk_items(hl.items)}
    for hid, c in criteria.items():
        item = known.get(hid)
        if item is None:
            raise ApiError(404, "not_found", "가설 id 를 찾을 수 없음", {"id": hid})
        if c.get("method") is not None and item.kind != "mediation":
            raise ApiError(422, "invalid_criterion", "method 는 매개 가설에만 정함", {"id": hid})
    for item, parent in _walk_items(hl.items):
        try:
            interpret_hypotheses.criteria_for(item.to_dict(), criteria, None if parent is None else parent.to_dict())
        except ValueError as exc:
            raise ApiError(422, "invalid_criterion", "판정 설정이 올바르지 않음", {"problem": str(exc)}) from None


def _check_overrides(hl, overrides: dict) -> None:
    from interpret.verdict import LEAF_STATUSES, PARENT_STATUSES

    for hid, o in overrides.items():
        try:
            item = hl.find(hid)
        except KeyError:
            raise ApiError(404, "not_found", "가설 id 를 찾을 수 없음", {"id": hid}) from None
        allowed = PARENT_STATUSES if item.children else LEAF_STATUSES
        if o.get("status") not in allowed:
            raise ApiError(422, "invalid_override", "수동 판정 status 가 올바르지 않음",
                           {"id": hid, "allowed": list(allowed)})


__all__ = ["DOC_KINDS", "ENGINE_VERSION", "NonLocalBind", "create_app"]
