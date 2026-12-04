"""로컬 웹 API (FastAPI). ``create_app(settings, store)``.

이 모듈에는 통계 계산, 수 표시 형식, SQL 이 없다. 입력을 검사하고 패키지(store, dataprep, runner,
repro, modelspec, planner, interpret, reporting, exporting)를 부르고, 그 결과·오류를 HTTP 로 옮길 뿐이다.
가설 ↔ 분석 결과의 연결은 planner 의 계획(links) 하나로 한다 (판정·표의 verdict_inputs 모두).
``web_dist`` 폴더가 있으면 정적 UI 를 ``/`` 에서 낸다 (server.static).
분석은 API 프로세스에서 실행하지 않는다 (작업 큐에 넣고 ``python -m server.worker`` 가 실행한다).
T-43: 업로드 파일도 API 프로세스에서 읽지(파싱하지) 않는다. 원본을 암호화해 저장하고 작업 ``ingest`` 를 넣는다
(아래 "업로드 흐름"). 스냅숏은 요청마다 한 번만 풀고 작은 메모리 캐시(server.data.SnapshotCache)에 둔다.
범주 수 한도(statcore.limits)는 분석을 큐에 넣기 전에 검사한다 (runner.limits.check_request).
``create_app`` 은 가장 바깥에 server.incident.ErrorShield 를 두른 앱을 돌려준다 (처리하지 못한 예외 → 500 + 사고 번호).

업로드 흐름 (T-43)
1. ``POST /projects/{id}/uploads`` (multipart ``file`` [+ ``sheet``, ``encoding``] 또는 JSON ``google_sheet_url``):
   본문은 메모리에만 받는다 (크기 한도 안; 디스크에 평문을 쓰지 않음). 원본·파일 이름·요청 옵션을 암호화해 저장하고
   작업 ``ingest`` 를 넣는다. 구글 시트는 API 가 CSV 를 내려받기만 하고 읽기는 워커가 한다.
2. 쿼리 ``wait`` (초, 0~60) 동안 작업이 끝나기를 기다린다. 주지 않으면 작은 파일(``SMALL_UPLOAD_BYTES`` 이하)은
   ``DEFAULT_UPLOAD_WAIT_S`` 초, 큰 파일은 0 초. 그 안에 끝나면 예전과 같은 ``201`` 본문 (upload, snapshot,
   snapshot_created, encoding, structure + status, job_id), 읽기 오류면 예전과 같은 ``422`` (dataprep 오류 코드).
3. 시간 안에 끝나지 않으면 ``202`` {upload, job_id, status, status_url}. 클라이언트는 ``GET /projects/{id}/uploads/{upload_id}``
   (또는 ``GET /projects/{id}/jobs/{job_id}``) 로 상태를 본다: status ∈ queued | running | done | failed | cancelled.
   done 이면 201 과 같은 필드, failed 이면 ``error`` {code, message, detail}.

T-50 계정 모드 (``ACCESS=accounts``; server.accounts, docs/accounts.md): 로그인 세션은 SecurityMiddleware 가 확인하고,
프로젝트에 딸린 모든 경로의 소유자 검사는 **한 곳** — 이 라우터 전체에 건 의존성 ``project_guard`` — 에서 한다
(경로에 ``project_id`` 가 있으면 그 프로젝트의 소유자가 로그인한 사용자여야 하고, 아니면 없는 프로젝트와 같은 404).
새 경로를 이 라우터에 더하면 저절로 검사를 받는다 (tests/test_t50_routes_authz.py 가 앱의 모든 경로를 훑어 확인).
목록은 자기 것만, 한도(프로젝트 수·업로드·저장 용량·작업 수·부트스트랩·내보내기)는 서버에서 검사한다.

T-41: 다중 X·Y 모형, 열 변수(인구통계), 수동 판정·판정 기준은 문서 종류 ``verdicts`` (실행을 낡게 하지 않음),
낡음은 계획한 요청 해시로 판단 (server.planning), 가설 표시 순서·번호(display_number), 실행 기록·비교, 선택 분석만
실행, 프로젝트 설정 문서를 쓰는 곳 (표시·α·소수 집단 기준·요인분석 제안 기준값·Harman 기준·보고서 글꼴·
부트스트랩·신뢰수준), SPSS 배치 표시 문자열·엑셀, 비교 집단 표 배치, 매핑표 엑셀·매핑 자동 제안, 측정 모형 작업
문서(measurement_draft), 단계 상태의 변경 기록 분류 (server.steps).
"""

from __future__ import annotations

import asyncio
import io
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from pydantic import ValidationError
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

import dataprep
import exporting
import exporting.report as export_report
import modelspec
import planner
import repro
import statcore
import logging

import store as store_pkg
from dataprep.snapshot_io import codebook_dict, rows_page
from interpret import catalog as interpret_catalog
from interpret import hypotheses as interpret_hypotheses
from interpret import report as interpret_report
from interpret.sentences import InterpretSettings
from reporting.catalog import apply_display_order, table_specs
from reporting import screens as report_screens
from reporting.numfmt import DisplaySettings, fmt_stat
from reporting.table import render
from reporting import groups as report_groups
from runner import request_hash
from runner.limits import check_request as check_category_limits
from runner.seed import needs_seed, request_seed
from statcore import serialize

from server import __version__
from server import impact
from server import planning
from server import responses as R
from server import static as static_ui
from server import steps as step_rules
from server.data import (
    INGEST_JOB,
    SnapshotCache,
    SnapshotState,
    apply_changes,
    check_mapping,
    confirm,
    confirmed_sample,
    load_snapshot,
    mapping_labels,
    mapping_scores,
    mapping_sub_factors_for,
    missing_model_variables,
    require_owned,
)
from server.data import save_workspace as _save_workspace
from server.data import workspace_body as _workspace_body
from server.incident import ErrorShield
from server.errors import ApiError, install as install_errors, not_found
from server.middleware import SECURITY_HEADERS, ResponseCap, SecurityMiddleware
from server.schemas import (
    DOC_KINDS,
    MAX_DOC_BYTES,
    REPORT_SECTIONS as REPORT_SECTION_KEYS,
    AnalysisSubmit,
    ChangeRequest,
    CriterionRequest,
    MappingSuggestRequest,
    MeasurementDraftDoc,
    VerdictsDoc,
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
    SessionRequest,
    SettingsDoc,
)
from server.accounts import context as account_context
from server.accounts import legal as legal_texts
from server.session import LOCAL_ACCESS_OFF, LaunchCodes, local_session_check
from server.settings import LOCAL_HOST, MULTIPART_OVERHEAD_BYTES, Settings

log = logging.getLogger("server")

API_PREFIX = "/api/v1"
MEASUREMENT_DOC = "measurement"
WORKSPACE_DOC = "workspace"
SMALL_UPLOAD_BYTES = 5 * 1024 * 1024  # 이 크기 이하 업로드는 기본으로 읽기가 끝나기를 기다린다 (T-43)
DEFAULT_UPLOAD_WAIT_S = 20.0
MAX_UPLOAD_WAIT_S = 60.0
UPLOAD_POLL_S = 0.1
UPLOAD_STATUSES = ("queued", "running", "done", "failed", "cancelled", "missing")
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
    """sha256 은 복호화한 평문 내용 해시 (재현성 확인용; 저장소에는 HMAC 만 평문으로 남음 — T-43)."""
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


class ShieldedApp(ErrorShield):
    """create_app 이 돌려주는 ASGI 앱: FastAPI 앱 + 가장 바깥의 ErrorShield (속성은 FastAPI 앱의 것)."""

    @property
    def fastapi(self) -> FastAPI:
        return self.app


_PROCESS_POOL = object()  # create_app 의 heavy_pool 기본값: 계정 모드면 하위 프로세스 묶음 (server.heavy)


def build_heavy_app(settings: Settings, st, *, legal_dir=None) -> ShieldedApp:
    """T-53: 무거운 계산 하위 프로세스(server.heavy)의 앱 — 프로젝트 API 라우터만 (보안 미들웨어·인증 라우터 없음; 로그인
    정보는 부모가 넘긴 Principal). 한도 계산(quotas_of·job_limits)에 쓰는 AuthService 는 메일·Turnstile 없이 만든다."""
    app = FastAPI(title="analysis-03 heavy", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.store = st
    cache = SnapshotCache()
    app.state.snapshot_cache = cache
    install_errors(app)
    service = None
    if settings.accounts_mode:
        from server.accounts.service import AuthService

        service = AuthService(settings, st, None, turnstile=None, legal=legal_texts.load(legal_dir))
    app.state.auth_service = service
    app.add_middleware(ResponseCap)  # T-55 (F2): JSON 응답 8 MiB
    app.include_router(_router(settings, st, None, cache, LaunchCodes(), lambda: "external", lambda: service,
                               legal_dir))
    return ShieldedApp(app, extra_headers=SECURITY_HEADERS)


def create_app(settings: Settings, store, *, gsheet_opener=None, snapshot_cache: SnapshotCache | None = None,
               worker_status=None, mailer=None, outbox=None, turnstile=None, legal_dir=None, auth_service=None,
               heavy_pool=_PROCESS_POOL):
    """앱을 만든다. settings.host 가 127.0.0.1 이 아니면 만들지 않는다 (0.0.0.0 전환 없음).

    T-43: 가장 바깥에 ErrorShield 를 두른 앱(ShieldedApp)을 돌려준다. ``app.state``, ``app.routes`` 등은 안쪽
    FastAPI 앱의 것이다.

    F9: ``worker_status`` 는 ``"up"`` | ``"down"`` 를 돌려주는 함수 (``python -m server --with-worker`` 의 워커 감독;
    server.supervisor). 주지 않으면 워커는 이 프로세스가 관리하지 않음 → ``GET /health`` 의 worker 는 ``"external"``.

    T-53: 계정 모드의 무거운 끝점은 ``heavy_pool`` (기본: server.heavy.HeavyPool — 하위 프로세스 HEAVY_GLOBAL 개, 첫
    무거운 요청 때 띄움; 저장소는 환경 변수 ANALYSIS03_DSN·ANALYSIS03_KEYSTORE 로 연다) 에서 돈다. ``None`` 을 주면 이
    프로세스의 스레드에서 (시간 한도를 넘은 계산을 끝낼 수 없음 — 시험·launch·local 용).
    """
    if not isinstance(settings, Settings):
        raise TypeError("settings 는 server.settings.Settings 여야 함")
    if settings.host != LOCAL_HOST:
        raise NonLocalBind("서버는 127.0.0.1 에만 묶는다 (다른 주소는 거부)")

    app = FastAPI(title="analysis-03 local API", version=__version__, docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.state.settings = settings
    app.state.store = store
    cache = snapshot_cache if snapshot_cache is not None else SnapshotCache()
    app.state.snapshot_cache = cache
    app.state.launch_codes = LaunchCodes()  # T-43: 일회용 실행 코드 (server.session)
    app.state.worker_status = worker_status if worker_status is not None else (lambda: "external")  # F9
    install_errors(app)
    if store is not None:
        apply_storage_policy(settings, store)  # T-55 (F1)
    # T-50: 계정 모드의 인증 서비스 (아니면 None — 계정 경로는 403 accounts_off)
    service = auth_service
    if settings.accounts_mode and service is None:
        service = make_auth_service(settings, store, mailer=mailer, outbox=outbox, turnstile=turnstile,
                                    legal_dir=legal_dir)
    app.state.auth_service = service
    if settings.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_credentials=False,
                           allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                           allow_headers=["Authorization", "Content-Type"])
    pool = None
    if settings.accounts_mode and heavy_pool is _PROCESS_POOL:
        from server.heavy import HeavyPool
        from server.worker import env_store_factory

        pool = HeavyPool(settings, env_store_factory, size=settings.accounts.heavy_global,
                         memory_mb=settings.accounts.heavy_memory_mb, legal_dir=legal_dir)
    elif settings.accounts_mode and heavy_pool is not None:
        pool = heavy_pool
    app.state.heavy_pool = pool
    app.add_middleware(ResponseCap)  # T-55 (F2): JSON 응답 8 MiB (모든 모드; 보안 미들웨어 안쪽)
    app.add_middleware(SecurityMiddleware, settings=settings, auth_service=service, heavy_pool=pool)
    app.include_router(_router(settings, store, gsheet_opener, cache, app.state.launch_codes,
                               app.state.worker_status, lambda: app.state.auth_service, legal_dir))
    from server.accounts.routes import build_router as build_account_routers

    auth_router, admin_router = build_account_routers(settings, store, lambda: app.state.auth_service)
    app.include_router(auth_router)
    app.include_router(admin_router)
    if settings.accounts_mode:
        @app.get("/robots.txt", include_in_schema=False)
        def robots() -> PlainTextResponse:
            return PlainTextResponse("User-agent: *\nDisallow: /\n")
    # API 경로 뒤 (폴더가 없으면 API 만). F10: Turnstile 이 설정된 계정 모드에서만 CSP 에 그 출처를 더한다.
    static_ui.install(app, settings.web_dist,
                      turnstile=settings.accounts_mode and settings.accounts is not None
                      and settings.accounts.turnstile_enabled)
    return ShieldedApp(app, extra_headers=SECURITY_HEADERS)


def apply_storage_policy(settings: Settings, st) -> None:
    """T-55 (F1): 저장 용량 정책을 데이터베이스(사이트 설정 storage_policy)에 적는다 — 이 서버와 같은 DB 를 쓰는 모든
    프로세스(무거운 계산 하위 프로세스, 워커와 그 작업 하위 프로세스)가 같은 규칙으로 센다 (store.storage). 계정 모드가
    아니면 지운다 (launch·local 은 한도 없음; 길이 한도는 그대로)."""
    if not settings.accounts_mode:
        st.set_storage_policy(None)
        return
    cfg = settings.accounts
    volume = cfg.site_db_volume or st.db_data_directory()
    if volume is None:
        log.warning("DB 볼륨의 여유 공간을 잴 수 없음 — SITE_DB_VOLUME 에 PostgreSQL 데이터 폴더를 적으세요 "
                    "(docs/accounts.md); 사이트 전체 저장 한도(SITE_MAX_STORED_GB)만 봅니다")
    st.set_storage_policy(store_pkg.StoragePolicy(cfg.quotas.stored_bytes, cfg.site_storage_bytes,
                                                  cfg.site_min_free_bytes, volume,
                                                  cfg.new_stored_bytes, cfg.new_storage_s))  # T-56 (N5)


def make_auth_service(settings: Settings, st, *, mailer=None, outbox=None, turnstile=None, legal_dir=None):
    """계정 모드의 AuthService (T-50). mailer 를 주지 않으면 설정의 MAIL_BACKEND (resend | log)."""
    from server.accounts.mailer import DbOutbox, LogMailer, Outbox, ResendMailer
    from server.accounts.service import AuthService
    from server.accounts.turnstile import TurnstileVerifier

    cfg = settings.accounts
    # T-52: 메일은 데이터베이스 대기열(DbOutbox)을 거친다. 예전 Outbox 를 주면 (시험) 그 mailer 와 sync 를 그대로 쓴다.
    sync = False
    if isinstance(outbox, Outbox):
        mailer, sync = outbox.mailer, outbox.sync
    elif outbox is not None:
        raise TypeError("outbox 는 server.accounts.mailer.Outbox 여야 함")
    if mailer is None:
        if cfg.mail_backend == "none":
            from server.accounts.mailer import NullMailer

            mailer = NullMailer()
        else:
            mailer = LogMailer() if cfg.mail_backend == "log" else ResendMailer(cfg.resend_api_key, cfg.mail_from)
    db_outbox = DbOutbox(st, mailer, sync=sync)
    if turnstile is None and cfg.turnstile_enabled:
        turnstile = TurnstileVerifier(cfg.turnstile_secret)
    service = AuthService(settings, st, db_outbox, turnstile=turnstile, legal=legal_texts.load(legal_dir))
    db_outbox.on_tick = service.maybe_purge  # 배경 작업: 메일 보내기 + 한 시간에 한 번 정리
    if not sync:
        db_outbox.start()
    return service


EXPORT_SUFFIXES = (".xlsx", ".docx", ".zip")
MAX_CHANGE_OPERATIONS = 200  # T-53: 변경·영향 요청 하나의 작업 수
COLUMN_MAKING_OPS = frozenset({"recode_to_new_column", "redefine_derived_column"})  # 열 하나(행 수만큼)를 새로 만듦
# T-54 (N1(3)): 스냅숏 하나의 누적 변경 기록 길이 (원자료부터 다시 적용하는 시간이 기록 길이에 비례하므로).
# 전체 작업 수와, 그 가운데 열 전체를 훑는 작업 수 (값 바꾸기·새 열·정의 바꾸기·취소 — 작업마다 행 수에 비례).
# 역할·척도·레이블 같은 메타 작업은 거의 공짜이므로 (열 1,000개의 역할+척도만 2,000) 전체는 5,000.
MAX_LOG_OPERATIONS = 5000
MAX_LOG_ROW_OPERATIONS = 300
# T-54 (N2): 계정 모드에서 분석 요청 하나에 든 서로 다른 변수 이름 수 (2 코어 측정: 기술통계 변수 300 개의 표 0.8초,
# docx 2.9초; 1,000 개면 9.2초·24.6초 — 표 그리기가 변수 수의 제곱에 가깝게 늚)
MAX_REQUEST_VARIABLES = 300


def _request_names(obj) -> set[str]:
    """정규화한 요청 안의 목록에 든 문자열(변수·문항 이름) 모음."""
    out: set[str] = set()
    if isinstance(obj, dict):
        for v in obj.values():
            out |= _request_names(v)
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, str):
                out.add(v)
            else:
                out |= _request_names(v)
    return out


ROW_SCAN_OPS = frozenset({"replace_values", "recode_to_new_column", "redefine_derived_column", "undo"})


def _router(settings: Settings, st, gsheet_opener, cache: SnapshotCache, launch_codes: LaunchCodes,
            worker_status=lambda: "external", service_of=lambda: None, legal_dir=None) -> APIRouter:

    def project_guard(request: Request) -> None:
        """T-50: 프로젝트 소유자 검사 — 이 라우터의 모든 경로가 거치는 한 곳. 계정 모드가 아니면 아무것도 하지 않는다.

        - 경로에 project_id 가 있으면: 로그인한 사용자가 그 프로젝트의 소유자여야 한다. 아니면 (다른 사람의 것이든
          없는 것이든 형식이 틀렸든) 같은 404 (store.NotFound → 같은 본문).
        - 내보내기 경로(.xlsx·.docx·.zip)는 사용자마다 한 시간 한도를 센다.
        """
        if not settings.accounts_mode:
            return
        p = account_context.principal()
        raw = request.path_params.get("project_id")
        path = request.url.path
        public = path in (f"{API_PREFIX}/health", f"{API_PREFIX}/legal", f"{API_PREFIX}/session")
        if p is None:
            if public:
                return
            raise ApiError(401, "login_required", "로그인이 필요합니다")
        if raw is not None:
            try:
                pid = uuid.UUID(str(raw))
            except ValueError:
                raise store_pkg.NotFound("프로젝트 없음") from None
            if st.project_owner(pid) != p.user.id:
                raise store_pkg.NotFound("프로젝트 없음")
        route = request.scope.get("route")
        template = getattr(route, "path", "") or ""
        if template.endswith(EXPORT_SUFFIXES):
            svc = service_of()
            limit = svc.quotas_of(p.user).exports_per_hour
            state = st.rate_add(f"exports:{p.user.id}", 3600)
            if state.current > limit:
                raise ApiError(429, "export_quota", "한 시간에 만들 수 있는 내보내기 수를 넘었습니다",
                               {"limit": limit}, headers={"Retry-After": "600"})

    r = APIRouter(prefix=API_PREFIX, responses={"default": {"model": R.ErrorResponse,
                                                            "description": "오류 (한 가지 형식)"}},
                  dependencies=[Depends(project_guard)])

    def owner():
        """T-50: 계정 모드면 로그인한 사용자, 아니면 None."""
        if not settings.accounts_mode:
            return None
        p = account_context.principal()
        if p is None:
            raise ApiError(401, "login_required", "로그인이 필요합니다")
        return p.user

    def quotas():
        user = owner()
        return None if user is None else service_of().quotas_of(user)

    def job_limits():
        user = owner()
        return None if user is None else service_of().job_limits(user)

    def project_of(project_id: uuid.UUID):
        return st.get_project(project_id)

    def load(project_id: uuid.UUID, snapshot_id: uuid.UUID) -> SnapshotState:
        """스냅숏 상태 (캐시; 요청 안에서 여러 번 불러도 한 번만 푼다)."""
        return load_snapshot(st, project_id, snapshot_id, cache)

    def snapshot_state(project_id: uuid.UUID, snapshot_id: uuid.UUID) -> SnapshotState:
        project_of(project_id)
        return load(project_id, snapshot_id)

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
        return _workspace_body(st, project_id)

    def save_workspace(project_id: uuid.UUID, body: dict):
        return _save_workspace(st, project_id, body)

    def project_settings(project_id: uuid.UUID) -> SettingsDoc:
        """T-41: 저장된 프로젝트 설정 (없으면 기본값). 요청이 값을 주지 않을 때 모든 소비자가 쓴다."""
        doc = latest_doc(project_id, "settings")
        return SettingsDoc() if doc is None else SettingsDoc.model_validate(doc.body)

    def display_settings(project_id: uuid.UUID) -> InterpretSettings:
        body = project_settings(project_id)
        return InterpretSettings(display=DisplaySettings(**body.display.model_dump()), alpha=body.alpha,
                                 harman_threshold=float(body.harman_threshold))

    def threshold_of(project_id: uuid.UUID, given: int | None) -> int:
        return small_group_threshold(project_id, given)

    def small_group_threshold(project_id: uuid.UUID, given: int | None) -> int:
        return project_settings(project_id).small_group_threshold if given is None else given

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
        tables = [render(result, spec, isettings.display)
                  for spec in table_specs(kind, result, harman_threshold=isettings.harman_threshold)]
        paras = interpret_catalog.paragraphs(kind, analysis["request"], result, settings=isettings)
        return result, kind, tables, paras

    # ---- 상태 ------------------------------------------------------------
    @r.get("/health", tags=["system"], responses={200: {"model": R.Health}})
    def health(request: Request) -> dict:
        """F9: worker = "up" | "down" (이 프로세스가 감독하는 워커; --with-worker) | "external" (관리하지 않음).
        worker_seen_s = 어느 워커든 마지막으로 생존을 기록한 뒤 지난 초 (null = 기록 없음). 워커를 따로 띄우는 배치에서
        화면이 "워커가 꺼져 있음" 을 알리는 데 쓴다. 토큰 없이, 자료 없음."""
        if settings.accounts_mode and request is not None and (request.headers.get("host") or "").lower() \
                in settings.accounts.public_hosts:
            return {"status": heavy_status(request)}  # T-50: 공개 호스트에는 버전·엔진 정보 없음
        return {"status": heavy_status(request), "version": __version__, "worker": worker_status(),
                "worker_seen_s": worker_seen()}

    def heavy_status(request) -> str:
        """T-54 (N10): 무거운 계산 하위 프로세스를 띄우지 못하고 있으면 "degraded" (그 밖은 "ok"). T-55 (F1): DB 볼륨
        여유 공간이 SITE_MIN_FREE_GB 아래이거나 사이트 저장이 SITE_MAX_STORED_GB 를 넘어도 "degraded"."""
        pool = None if request is None else getattr(request.app.state, "heavy_pool", None)
        if pool is not None and pool.status() == "degraded":
            return "degraded"
        if settings.accounts_mode and st is not None:
            try:
                if st.storage_state()["low"]:
                    return "degraded"
            except store_pkg.StoreError:
                return "degraded"
        return "ok"

    def worker_seen() -> float | None:
        """F9: 어느 워커든 마지막 생존 기록 뒤 지난 초 (store.worker_seen_s; 기록 없음·DB 오류 → None)."""
        if st is None:
            return None
        try:
            return st.worker_seen_s()
        except store_pkg.StoreError:
            return None

    @r.post("/session", tags=["system"], responses={200: {"model": R.SessionToken}})
    def session(body: SessionRequest, request: Request) -> dict:
        """T-43: 일회용 실행 코드 → 세션 토큰 (토큰 없이 부름; server.session). 코드는 한 번만, 5분 안에만 쓸 수 있다.
        F9: ``{"mode": "local"}`` 는 로컬 접속 방식(ANALYSIS03_ACCESS=local)에서 같은 출처의 화면에만 토큰을 준다
        (조건과 절충은 server.session; launch 방식이면 403 local_access_off)."""
        if body.mode is not None:
            refused = local_session_check(settings.access, request.headers)
            if refused == LOCAL_ACCESS_OFF:
                raise ApiError(403, LOCAL_ACCESS_OFF,
                               "로컬 접속 방식이 꺼져 있음 — 서버가 시작할 때 출력한 접속 주소(실행 코드가 붙은 주소)로 여세요")
            if refused is not None:
                raise ApiError(403, refused, "로컬 접속을 허용하지 않는 요청 (같은 출처의 화면에서만)")
            return {"token": settings.token, "token_type": "Bearer"}
        if not launch_codes.redeem(body.code):
            raise ApiError(401, "invalid_launch_code",
                           "실행 코드가 맞지 않거나 이미 썼거나 만료됨 — 서버를 다시 시작해 새 주소로 여세요")
        return {"token": settings.token, "token_type": "Bearer"}

    # ---- 프로젝트 --------------------------------------------------------
    @r.get("/projects", tags=["projects"], responses={200: {"model": R.ProjectList}})
    def list_projects() -> dict:
        user = owner()
        return {"projects": [_project(p) for p in (st.list_projects() if user is None
                                                   else st.list_projects(owner_id=user.id))]}

    @r.post("/projects", status_code=201, tags=["projects"], responses={201: {"model": R.Project}})
    def create_project(body: ProjectCreate) -> dict:
        user = owner()
        if user is None:
            return _project(st.create_project(body.name))
        return _project(st.create_project(body.name, owner_id=user.id, max_projects=quotas().projects))

    @r.get("/legal", tags=["system"])
    def legal() -> dict:
        """T-50: 이용 약관·개인정보 처리방침 (docs/legal/*.ko.md) 과 버전 id. 로그인 없이."""
        try:
            texts = legal_texts.load(legal_dir)
        except legal_texts.LegalMissing:
            raise not_found("약관") from None
        return {"version": texts.version, "terms": texts.terms, "privacy": texts.privacy}

    @r.get("/projects/{project_id}", tags=["projects"], responses={200: {"model": R.Project}})
    def get_project(project_id: uuid.UUID) -> dict:
        return _project(project_of(project_id))

    @r.patch("/projects/{project_id}", tags=["projects"], responses={200: {"model": R.Project}})
    def rename_project(project_id: uuid.UUID, body: ProjectRename) -> dict:
        return _project(st.update_project(project_id, name=body.name))

    @r.delete("/projects/{project_id}", tags=["projects"], responses={200: {"model": R.ProjectDeleted}})
    def delete_project(project_id: uuid.UUID) -> dict:
        try:
            return {"deleted": st.delete_project(project_id)}
        finally:
            cache.drop_project(project_id)  # T-43: 지운 프로젝트의 평문을 메모리에 남기지 않음

    # ---- 자료 단계 -------------------------------------------------------
    def _structure(dataset: dataprep.Dataset, threshold: int = SMALL_GROUP_DEFAULT) -> dict:
        return {"columns": dataset.names, "n_rows": dataset.n_rows,
                "suggested_roles": dataprep.suggest_roles(dataset),
                "issues": issues_of(dataset), "small_groups": dataprep.small_groups(dataset, threshold),
                "small_group_threshold": threshold,
                "codebook": codebook_dict(dataset)}

    async def read_multipart(request: Request):
        """multipart 본문을 메모리에만 받는다 (T-43: 디스크에 평문 임시 파일을 만들지 않음). 크기는 미들웨어가 막는다."""
        parser = MultiPartParser(request.headers, request.stream(), max_files=1, max_fields=len(UPLOAD_FIELDS))
        parser.spool_max_size = settings.max_upload_bytes + MULTIPART_OVERHEAD_BYTES + 1
        try:
            return await parser.parse()
        except MultiPartException:
            raise ApiError(400, "bad_request", "multipart 본문 형식이 올바르지 않음") from None

    def ingest_job_of(project_id: uuid.UUID, upload_id: uuid.UUID, jobs=None):
        found = None
        for j in jobs if jobs is not None else st.list_jobs(project_id):
            if j.kind == INGEST_JOB and isinstance(j.payload, dict) and j.payload.get("upload_id") == str(upload_id):
                found = j  # 나중 작업이 앞선다 (created_at 순 목록)
        return found

    def _upload_record(project_id: uuid.UUID, upload_id: uuid.UUID, audits=None) -> dict | None:
        """T-43 이전 업로드의 읽기 기록 (감사 기록 upload.ingest)."""
        for entry in audits if audits is not None else st.list_audit(project_id):
            d = entry.detail or {}
            if entry.action == "upload.ingest" and d.get("upload_id") == str(upload_id):
                return d
        return None

    def upload_state(project_id: uuid.UUID, u, jobs=None, audits=None) -> dict:
        """업로드의 읽기 상태 {status, job_id, error, snapshot_id, snapshot_created, encoding, sheet}."""
        meta = u.meta or {}
        job = ingest_job_of(project_id, u.id, jobs)
        out = {"status": "missing", "job_id": None, "error": None, "snapshot_id": None, "snapshot_created": None,
               "encoding": meta.get("encoding"), "sheet": meta.get("sheet")}
        if job is not None:
            out.update(status=job.status, job_id=job.id)
            if job.status == "done" and isinstance(job.result, dict):
                res = job.result
                out.update(snapshot_id=uuid.UUID(res["snapshot_id"]), snapshot_created=res.get("snapshot_created"),
                           encoding=res.get("encoding"), sheet=res.get("sheet"))
            elif job.status == "failed":
                e = job.error or {}
                if "code" in e:
                    out["error"] = {"code": e["code"], "message": e.get("message", ""), "detail": e.get("detail") or {}}
                else:
                    out["error"] = {"code": "internal_error", "message": e.get("message", "내부 오류"),
                                    "detail": {"incident_id": e["incident_id"]} if "incident_id" in e else {}}
            elif job.status == "cancelled":
                out["error"] = {"code": "cancelled", "message": "업로드 읽기가 취소됨", "detail": {}}
            return out
        d = _upload_record(project_id, u.id, audits)
        if d is not None:  # T-43 이전 업로드 (그때는 API 가 바로 읽었음)
            out.update(status="done", snapshot_id=None if d.get("snapshot_id") is None else uuid.UUID(d["snapshot_id"]),
                       encoding=d.get("encoding"))
        return out

    def _upload_view(project_id: uuid.UUID, u, state: dict | None = None) -> dict:
        """업로드 정보 + 읽기 상태·판별한 인코딩·시트·원자료 스냅숏 id."""
        state = state or upload_state(project_id, u)
        return {**_upload(u), "encoding": state["encoding"], "sheet": state["sheet"],
                "snapshot_id": state["snapshot_id"], "status": state["status"], "job_id": state["job_id"]}

    def upload_result(project_id: uuid.UUID, u, state: dict) -> dict:
        """읽기가 끝난 업로드의 본문 (예전 POST 201 과 같은 필드 + status, job_id, error)."""
        body = {"upload": _upload_view(project_id, u, state), "status": state["status"], "job_id": state["job_id"],
                "error": state["error"], "snapshot": None, "snapshot_created": state["snapshot_created"],
                "encoding": state["encoding"], "structure": None}
        if state["status"] == "done" and state["snapshot_id"] is not None:
            snap_state = load(project_id, state["snapshot_id"])
            body["snapshot"] = _snapshot(snap_state.info)
            body["structure"] = _structure(snap_state.snapshot.dataset, small_group_threshold(project_id, None))
        return body

    def store_upload(project_id: uuid.UUID, kind: str, original: str, data: bytes, meta: dict):
        payload = {"upload_id": None}
        limits = job_limits()
        q = quotas()
        if q is not None:  # T-50: 사용자 한도 (크기·작업 수) — 저장하기 전에
            if len(data) > q.upload_bytes:
                raise ApiError(413, "payload_too_large", "업로드 파일이 크기 한도를 넘음", {"max_bytes": q.upload_bytes})
            st.check_job_capacity(project_id, limits, 1, INGEST_JOB)
            payload["limits"] = {"max_cells": q.upload_cells, "max_rows": q.upload_rows}
        # T-53: 업로드 저장과 읽기 작업 넣기를 한 트랜잭션에서 — 작업 한도에 걸리면 업로드도 저장하지 않는다.
        # T-55: 저장 용량은 저장소의 회계 함수가 같은 트랜잭션·소유자 잠금 아래에서 센다 (store.storage).
        return st.add_upload(project_id, kind, original[:MAX_NAME_LEN] or "upload", data, meta,
                             job=(INGEST_JOB, payload, 1, limits))

    async def wait_for_job(job_id: uuid.UUID, seconds: float):
        loop_deadline = datetime.now(UTC).timestamp() + seconds
        job = await run_in_threadpool(st.get_job, job_id)
        while job.status in ("queued", "running") and datetime.now(UTC).timestamp() < loop_deadline:
            await asyncio.sleep(UPLOAD_POLL_S)
            job = await run_in_threadpool(st.get_job, job_id)
        return job

    @r.post(
        "/projects/{project_id}/uploads", status_code=201, tags=["data"],
        responses={201: {"model": R.UploadIngest}, 202: {"model": R.UploadAccepted}},
        openapi_extra={"requestBody": {"required": True, "content": {
            "multipart/form-data": {"schema": {"type": "object", "required": ["file"], "properties": {
                "file": {"type": "string", "format": "binary"}, "sheet": {"type": "string"},
                "encoding": {"type": "string"}}}},
            "application/json": {"schema": GoogleSheetUpload.model_json_schema()},
        }}},
    )
    async def upload(project_id: uuid.UUID, request: Request,
                     wait: float | None = Query(None, ge=0, le=MAX_UPLOAD_WAIT_S)):
        """업로드 (T-43: 읽기는 워커의 작업 ``ingest``). 모듈 문서의 "업로드 흐름" 참고."""
        await run_in_threadpool(project_of, project_id)
        ctype = (request.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
        if ctype == "multipart/form-data":
            form = await read_multipart(request)
            try:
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
                original = f.filename or ""
            finally:
                await form.close()
            if len(data) > settings.max_upload_bytes:
                raise ApiError(413, "payload_too_large", "업로드 파일이 크기 한도를 넘음",
                               {"max_bytes": settings.max_upload_bytes})
            ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
            if ext not in UPLOAD_KINDS:
                raise ApiError(415, "unsupported_file_type", "csv, xlsx, sav 파일만 받음", {"allowed": sorted(UPLOAD_KINDS)})
            kind = UPLOAD_KINDS[ext]
            if kind == "xlsx" and encoding:
                encoding = None  # xlsx 에는 인코딩이 없다
            meta = {"sheet": (sheet or None) if kind == "xlsx" else None, "encoding": encoding or None}
        else:
            try:
                payload = json.loads(await request.body())
                body = GoogleSheetUpload.model_validate(payload)
            except (ValueError, ValidationError) as exc:
                detail = [{"loc": [str(x) for x in e["loc"]], "type": e["type"], "msg": e["msg"]}
                          for e in exc.errors()] if isinstance(exc, ValidationError) else []
                raise ApiError(422, "invalid_request", "요청 형식이 올바르지 않음", detail) from None
            # 내려받기만 API 에서 한다 (읽기는 워커)
            data = await run_in_threadpool(dataprep.fetch_google_sheet, body.google_sheet_url, gsheet_opener)
            kind, original = "gsheet", dataprep.google_sheet_file_name(body.google_sheet_url)
            meta = {"sheet": None, "encoding": None}
        up, job = await run_in_threadpool(store_upload, project_id, kind, original, data, meta)
        size = len(data)
        del data
        seconds = (DEFAULT_UPLOAD_WAIT_S if size <= SMALL_UPLOAD_BYTES else 0.0) if wait is None else float(wait)
        if settings.accounts_mode:
            # T-54 (N1): 계정 모드의 업로드는 light 경로 — 읽기를 기다리지 않고 구조(스냅숏을 풀어 계산)를 만들지 않는다.
            # 언제나 202; 화면은 GET …/uploads/{id} (heavy) 로 상태와 구조를 받는다.
            seconds = 0.0
        job = await wait_for_job(job.id, seconds)
        state = await run_in_threadpool(upload_state, project_id, up, [job])
        if job.status == "done" and not settings.accounts_mode:
            return JSONResponse(jsonable(await run_in_threadpool(upload_result, project_id, up, state)),
                                status_code=201)
        if job.status == "failed" and state["error"] is not None and not settings.accounts_mode:
            e = state["error"]
            if e["code"] == "internal_error":
                raise ApiError(500, "internal_error", e["message"], e["detail"])
            status = (job.error or {}).get("status", 422)
            raise ApiError(status if isinstance(status, int) else 422, e["code"], e["message"], e["detail"])
        return JSONResponse(jsonable({"upload": _upload_view(project_id, up, state), "job_id": job.id,
                                      "status": job.status,
                                      "status_url": f"{API_PREFIX}/projects/{project_id}/uploads/{up.id}"}),
                            status_code=202)

    @r.get("/projects/{project_id}/snapshots", tags=["data"], responses={200: {"model": R.SnapshotList}})
    def list_snapshots(project_id: uuid.UUID) -> dict:
        project_of(project_id)
        return {"snapshots": [_snapshot(s) for s in st.list_snapshots(project_id)]}

    @r.get("/projects/{project_id}/snapshots/{snapshot_id}", tags=["data"],
           responses={200: {"model": R.SnapshotDetail}})
    def get_snapshot(project_id: uuid.UUID, snapshot_id: uuid.UUID,
                     small_group_threshold: int | None = Query(None, ge=1, le=SMALL_GROUP_MAX)) -> dict:
        """small_group_threshold 를 주지 않으면 프로젝트 설정 (T-41)."""
        state = snapshot_state(project_id, snapshot_id)
        small_group_threshold = threshold_of(project_id, small_group_threshold)
        ds = state.snapshot.dataset
        return {"snapshot": _snapshot(state.info), "base_snapshot_id": state.base_id,
                "hash": state.snapshot.snapshot_hash, "base_hash": state.snapshot.base_hash,
                "columns": ds.names, "codebook": codebook_dict(ds),
                "excluded": [{"row_id": k, "reason": v} for k, v in ds.excluded.items()],
                "changes": state.entries, "issues": issues_of(ds),
                "small_groups": dataprep.small_groups(ds, small_group_threshold),
                "small_group_threshold": small_group_threshold,
                "derived_columns": derived_columns(state.entries, ds.names),
                "derived_definitions": derived_definitions(state.snapshot.derived, ds.names)}

    @r.get("/projects/{project_id}/snapshots/{snapshot_id}/rows", tags=["data"], responses={200: {"model": R.RowsPage}})
    def get_rows(project_id: uuid.UUID, snapshot_id: uuid.UUID, offset: int = Query(0, ge=0),
                 limit: int = Query(100, ge=1, le=500)) -> dict:
        return rows_page(snapshot_state(project_id, snapshot_id).snapshot.dataset, offset, limit)

    def check_change_size(project_id: uuid.UUID, snapshot_id: uuid.UUID, body: ChangeRequest) -> None:
        """T-53: 계산하기 전에 크기를 본다 — 작업 수 ≤ MAX_CHANGE_OPERATIONS (200), 새로 만드는 열 수 × 행 수 ≤ 업로드 셀
        한도 (계정 모드는 사용자 한도 upload_cells, 아니면 dataprep 의 셀 예산). 넘으면 422 (계산·메모리를 쓰지 않음)."""
        n_ops = len(body.operations)
        if n_ops > MAX_CHANGE_OPERATIONS:
            raise ApiError(422, "too_many_operations",
                           f"한 번에 보낼 수 있는 변경 작업은 {MAX_CHANGE_OPERATIONS}개까지입니다 (나누어 보내세요)",
                           {"limit": MAX_CHANGE_OPERATIONS, "operations": n_ops})
        project_of(project_id)
        info = require_owned(st.get_snapshot_info(snapshot_id), project_id, "스냅숏")
        new_cols = sum(1 for o in body.operations if o.op in COLUMN_MAKING_OPS)
        q = quotas()
        cell_limit = q.upload_cells if q is not None else dataprep.limits.MAX_CELLS
        if new_cols * int(info.n_rows) > cell_limit:
            raise ApiError(422, "change_too_large",
                           f"새로 만드는 열 × 행 수가 한도({cell_limit:,}칸)를 넘습니다. 작업을 나누어 보내세요",
                           {"limit_cells": cell_limit, "new_columns": new_cols, "rows": int(info.n_rows)})

    def check_history(state: SnapshotState, body: ChangeRequest) -> None:
        """T-54 (N1(3)): 누적 변경 기록 길이 한도. 넘으면 422 ``change_history_full`` — 지금 자료를 확정하거나 내려받아
        새로 올리면 (원자료가 되어 기록이 0부터) 계속할 수 있다."""
        if quotas() is None:  # 계정 모드에서만 — 로컬(launch·local)은 한 사람이 자기 PC 에서 쓰므로 묶지 않는다
            return
        total = len(state.entries) + len(body.operations)
        rows = sum(1 for e in state.entries if e.get("op") in ROW_SCAN_OPS) + sum(
            1 for o in body.operations if o.op in ROW_SCAN_OPS)
        if total > MAX_LOG_OPERATIONS or rows > MAX_LOG_ROW_OPERATIONS:
            raise ApiError(422, "change_history_full",
                           f"이 자료의 변경 기록이 한도(전체 {MAX_LOG_OPERATIONS:,}개, 값 바꾸기·새 열·취소 "
                           f"{MAX_LOG_ROW_OPERATIONS}개)를 넘습니다. 지금 자료를 엑셀로 내려받아 새로 올리면 그 자료가 "
                           "원자료가 되어 기록이 처음부터 시작합니다",
                           {"limit": MAX_LOG_OPERATIONS, "limit_row_operations": MAX_LOG_ROW_OPERATIONS,
                            "operations": total, "row_operations": rows})

    @r.post("/projects/{project_id}/snapshots/{snapshot_id}/changes", status_code=201, tags=["data"], responses={201: {"model": R.ChangesResult}})
    def post_changes(project_id: uuid.UUID, snapshot_id: uuid.UUID, body: ChangeRequest) -> dict:
        check_change_size(project_id, snapshot_id, body)
        state = snapshot_state(project_id, snapshot_id)
        check_history(state, body)
        ops = [o.model_dump() for o in body.operations]
        info, created, change, snap = apply_changes(st, project_id, state, ops, body.operator)
        if not created:
            cache.drop_snapshot(project_id, info.id)  # F8: 합쳐진 스냅숏은 방금 기록(가장 나중)으로 다시 푼다
        ws = workspace_body(project_id)
        ws["current_snapshot_id"] = str(info.id)
        save_workspace(project_id, ws)
        return {"snapshot_id": info.id, "snapshot": _snapshot(info), "snapshot_created": created,
                "change_log_id": change.id, "n_operations": len(change.entries),
                "issues": issues_of(snap.dataset),
                "small_groups": dataprep.small_groups(snap.dataset, threshold_of(project_id, None))}

    @r.post("/projects/{project_id}/snapshots/{snapshot_id}/changes/impact", tags=["data"],
            responses={200: {"model": R.ChangeImpact}})
    def change_impact(project_id: uuid.UUID, snapshot_id: uuid.UUID, body: ChangeRequest) -> dict:
        """F8: 작업을 적용하면 무엇이 바뀌고 낡는지 (저장하지 않는 dry-run; 본문은 …/changes 와 같음).
        잘못된 작업은 …/changes 와 같은 422. 규칙은 server.impact 모듈 문서. T-53: 크기는 계산 전에 (check_change_size)."""
        check_change_size(project_id, snapshot_id, body)
        state = snapshot_state(project_id, snapshot_id)
        check_history(state, body)
        ops = [o.model_dump() for o in body.operations]
        start = len(state.entries)
        entries = list(state.entries) + [
            {"seq": start + i, "op": o["op"], "operator": body.operator, "reason": o.get("reason", ""),
             "params": o.get("params", {})} for i, o in enumerate(ops, start=1)]
        log = dataprep.ChangeLog.from_list(entries, base=state.raw, operator=body.operator)
        after = dataprep.apply(state.raw, log)
        columns = impact.changed_columns(state.snapshot.dataset, after.dataset)
        ws = workspace_body(project_id)
        conf = ws.get("confirmed_sample")
        sample_changes = False
        if conf is not None:
            confirmed = load(project_id, uuid.UUID(conf["snapshot_id"]))
            sample_changes = confirmed.snapshot.snapshot_hash != after.snapshot_hash
        view = workspace_view(project_id)
        run_pairs, finished_on_sample = [], 0
        record = latest_doc(project_id, planning.PLAN_RUN_DOC)
        ids = [(e.get("analysis_id"), e["run_id"]) for e in ([] if record is None else record.body.get("runs", []))]
        ids += [(None, str(j.run_id)) for j in st.list_jobs(project_id) if j.run_id is not None]
        seen = set()
        for aid, rid in ids:
            if rid in seen:
                continue
            seen.add(rid)
            run = st.get_run(uuid.UUID(rid))
            if run.project_id != project_id or run.status != "done":
                continue
            run_pairs.append((aid, run))
            if conf is not None and run.request.get("sample_snapshot_id") == conf["snapshot_id"]:
                finished_on_sample += 1
        uses = impact.usages(columns, mapping=latest_doc(project_id, "mapping"),
                             model=latest_doc(project_id, "model"), plan=latest_doc(project_id, planning.PLAN_DOC),
                             runs=run_pairs)
        return {"snapshot_id": snapshot_id, "changes_data": after.snapshot_hash != state.snapshot.snapshot_hash,
                "hash_after": after.snapshot_hash, "columns": columns, "sample_confirmed": conf is not None,
                "sample_changes": sample_changes,
                "stale_steps": impact.stale_steps(view["steps"], sample_changes),
                "usages": uses, "finished_runs_on_sample": finished_on_sample if sample_changes else 0}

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
    @r.get("/projects/{project_id}/uploads", tags=["data"], responses={200: {"model": R.UploadList}})
    def list_uploads(project_id: uuid.UUID) -> dict:
        project_of(project_id)
        ups = st.list_uploads(project_id)
        jobs, audits = st.list_jobs(project_id), st.list_audit(project_id)
        return {"uploads": [_upload_view(project_id, u, upload_state(project_id, u, jobs, audits)) for u in ups]}

    @r.get("/projects/{project_id}/uploads/{upload_id}", tags=["data"], responses={200: {"model": R.UploadDetail}})
    def get_upload(project_id: uuid.UUID, upload_id: uuid.UUID) -> dict:
        """업로드 정보와 읽기 상태 (T-43). 읽기가 끝났으면 업로드 때의 구조 (원자료 스냅숏에서 dataprep 으로 다시 계산;
        파생 자료는 저장하지 않음) — 예전 POST 201 본문과 같은 필드. 실패했으면 error {code, message, detail}."""
        project_of(project_id)
        up = require_owned(st.get_upload(upload_id), project_id, "업로드")
        return upload_result(project_id, up, upload_state(project_id, up))

    def _dataset(project_id: uuid.UUID, snapshot_id: uuid.UUID):
        return snapshot_state(project_id, snapshot_id).snapshot.dataset

    @r.get("/projects/{project_id}/snapshots/{snapshot_id}/profile", tags=["data"],
           responses={200: {"model": R.ProfilePage}})
    def snapshot_profile(project_id: uuid.UUID, snapshot_id: uuid.UUID, column: str | None = Query(None, min_length=1),
                         offset: int = Query(0, ge=0),
                         limit: int = Query(20, ge=1, le=PROFILE_MAX_COLUMNS)) -> dict:
        """변수 프로파일 (dataprep.column_profile). column 을 주면 그 열 하나, 아니면 열 순서로 쪽 나눔 (한 쪽 최대
        PROFILE_MAX_COLUMNS 열). T-55 (F2): 변수마다 빈도는 많은 순 상위 PROFILE_TOP_K (50) 개만 (``truncated``,
        ``distinct`` = 서로 다른 값 수), 척도 밖 셀은 앞 50 개 (``out_of_range_count`` = 전체 수) — 응답이 자료 크기에
        비례해 커지지 않게."""
        ds = _dataset(project_id, snapshot_id)
        names = [column] if column is not None else ds.names[offset:offset + limit]
        return {"snapshot_id": snapshot_id, "total_columns": len(ds.names), "offset": 0 if column else offset,
                "profiles": [profile_view(dataprep.column_profile(ds, n)) for n in names]}

    @r.get("/projects/{project_id}/snapshots/{snapshot_id}/categories", tags=["data"],
           responses={200: {"model": R.CategoryList}})
    def snapshot_categories(project_id: uuid.UUID, snapshot_id: uuid.UUID, column: str | None = Query(None, min_length=1),
                            threshold: int | None = Query(None, ge=1, le=SMALL_GROUP_MAX)) -> dict:
        """인구통계 변수(또는 column)의 범주 빈도와 소수 집단 표시 (dataprep.category_frequencies).
        threshold 를 주지 않으면 프로젝트 설정 (T-41)."""
        ds = _dataset(project_id, snapshot_id)
        threshold = threshold_of(project_id, threshold)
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
    def check_doc_size(clean) -> None:
        """T-55 (F1): 문서 본문(정규 JSON) ≤ MAX_DOC_BYTES (1 MiB) — 넘으면 413 doc_too_large (모든 모드)."""
        n = len(store_pkg.canonical_json(clean).encode("utf-8"))
        if n > MAX_DOC_BYTES:
            raise ApiError(413, "doc_too_large", f"문서가 너무 큽니다 ({MAX_DOC_BYTES // 1024} KiB 까지)",
                           {"max_bytes": MAX_DOC_BYTES, "bytes": n})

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
                try:
                    planner.efa.normalize_thresholds(doc.efa_thresholds.given())
                except planner.efa.EfaSuggestionError as exc:
                    raise ApiError(422, exc.code, "요인분석 제안 기준값이 올바르지 않음", exc.detail) from None
                return json.loads(doc.model_dump_json())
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
                numbers = {k: v.model_dump() for k, v in doc.numbers.items()}
                _check_order_numbers(hl, doc.order, numbers)
                out = {"hypotheses": hl.to_dict(), "criteria": criteria, "overrides": overrides}
                if doc.order is not None:
                    out["order"] = list(doc.order)
                if numbers:
                    out["numbers"] = numbers
                return out
            if kind == "verdicts":
                doc = VerdictsDoc.model_validate(body)
                return _validate_verdicts(project_id, {k: v.model_dump() for k, v in doc.overrides.items()},
                                          {k: v.model_dump() for k, v in doc.criteria.items()})
            if kind == "measurement_draft":
                return json.loads(MeasurementDraftDoc.model_validate(body).model_dump_json())
            if kind == MEASUREMENT_DOC:
                return _validate_measurement(project_id, MeasurementDoc.model_validate(body))
        except ValidationError as exc:
            detail = [{"loc": [str(x) for x in e["loc"]], "type": e["type"], "msg": e["msg"]} for e in exc.errors()]
            raise ApiError(422, "invalid_document", "문서 형식이 올바르지 않음", detail) from None
        except ValueError as exc:
            raise ApiError(422, "invalid_document", "문서 값이 올바르지 않음", {"problem": str(exc)}) from None
        graph, errors = modelspec.load_graph(body)
        if graph is not None:
            errors = modelspec.validate(graph, multi=True)
        if errors:
            raise ApiError(422, "invalid_model", "연구모형 그래프 검사 오류", {"errors": errors})
        exps = modelspec.expand(graph)
        if len(exps) > 1 and not modelspec.all_supported(exps):
            raise ApiError(422, "model_not_supported",
                           "X·Y 가 여럿인 모형: 나눈 그래프가 모두 지원 모형이나 회귀여야 함",
                           {"expansions": [{**e.summary(), "errors": [dict(x) for x in e.match.errors],
                                            "candidates": [dict(c) for c in e.match.candidates[:3]]}
                                           for e in exps]})
        return graph.to_dict()

    def _validate_verdicts(project_id: uuid.UUID, overrides: dict, criteria: dict) -> dict:
        hyp = latest_doc(project_id, "hypotheses")
        if hyp is None:
            raise ApiError(404, "not_found", "저장된 가설 문서가 없음 (verdicts 는 가설 문서에 딸림)")
        hl = modelspec.HypothesisList.from_dict(hyp.body["hypotheses"])
        _check_overrides(hl, overrides)
        _check_criteria(hl, {**(hyp.body.get("criteria") or {}), **criteria})
        return {"overrides": overrides, "criteria": criteria}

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
        # T-41: 주지 않은 기준값은 프로젝트 설정 (그다음 planner 기본값)
        plain["thresholds"] = {**project_settings(project_id).efa_thresholds.given(), **doc.thresholds.given()}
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
        check_doc_size(clean)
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
        """대응 결과. X·Y 가 여럿이면 ``expanded`` 에 나눈 그래프마다 대응 (others_as_cov 를 주지 않으면 그래프
        옵션, 없으면 True), ``supported`` 는 모형 문서로 저장할 수 있는지 (T-41)."""
        project_of(project_id)
        graph = _graph(body.graph.plain())
        result = modelspec.match(graph)
        exps = modelspec.expand(graph, body.others_as_cov)
        expanded = [e.to_dict() for e in exps] if len(exps) > 1 else []
        supported = (modelspec.all_supported(exps) and not modelspec.validate(graph, multi=True)) if expanded \
            else result.status in ("matched", "regression")
        mapping = latest_doc(project_id, "mapping")
        missing = missing_model_variables([n.variable for n in graph.nodes],
                                          None if mapping is None else mapping.body)
        return {"match": result.to_dict(), "expanded": expanded, "supported": supported,
                "missing_variables": missing}

    def _mapping_inputs(project_id: uuid.UUID, sub_factors, graph):
        """(sub_factors, labels, missing_variables). 요청에 sub_factors 가 없으면 mapping 에서 끌어오되 그래프가
        쓰지 않는 변수·빈 목록은 뺀다 (F11; 요청으로 보낸 것은 그대로 — modelspec 이 엄격하게 검사)."""
        mapping = latest_doc(project_id, "mapping")
        labels = {} if mapping is None else mapping_labels(mapping.body)
        variables = [n.variable for n in graph.nodes]
        if sub_factors is None and mapping is not None:
            sub_factors = mapping_sub_factors_for(mapping.body, variables)
        missing = missing_model_variables(variables, None if mapping is None else mapping.body)
        return sub_factors or {}, labels, missing

    @r.post("/projects/{project_id}/model/hypotheses", tags=["model"], responses={200: {"model": R.HypothesesResponse}})
    def model_hypotheses(project_id: uuid.UUID, body: HypothesesRequest) -> dict:
        """가설 목록 (저장된 가설 문서가 있으면 merge). T-41: X·Y 여럿 그래프는 나눈 그래프마다, 하위가설 문장은
        mapping 의 하위요인 레이블, ``order`` (사용자가 순서를 바꿨으면 이전 순서 + 새 항목, 아니면 None = 기본
        순서) 와 ``display_numbers``."""
        project_of(project_id)
        graph = _graph(body.graph.plain())
        match = modelspec.match(graph)
        sub_factors, labels, missing = _mapping_inputs(project_id, body.sub_factors, graph)
        new = modelspec.hypotheses(graph, match, sub_factors=sub_factors, labels=labels)
        stored = latest_doc(project_id, "hypotheses")
        merged_with, order, numbers = None, None, {}
        if stored is not None and new.status == "ok":
            old = modelspec.HypothesisList.from_dict(stored.body["hypotheses"])
            new = modelspec.merge(old, new)
            order = modelspec.merge_order(old, stored.body.get("order"), new)
            ids = {it["id"] for it in _walk_dicts(new.to_dict()["items"])}
            numbers = {k: v for k, v in (stored.body.get("numbers") or {}).items() if k in ids}
            merged_with = stored.version
        display = {}
        if new.status == "ok":
            display = _numbers_or_422(new, order, numbers)
        out = new.to_dict()
        _annotate_items(out["items"], display)
        return {"hypotheses": out, "merged_with_version": merged_with, "match": match.to_dict(),
                "order": order, "numbers": numbers, "display_numbers": display,
                "expansions": list(out.get("expansions") or []), "missing_variables": missing}

    # ---- 분석 ------------------------------------------------------------
    def submit(project, snapshot_id: uuid.UUID, sample, analysis_id: str, request: dict, group: dict | None,
               mapping, measurement=None) -> dict:
        """분석 하나를 실행으로 만들고 (같은 요청이면 같은 실행) 끝나지 않았으면 작업을 넣는다."""
        prepared = prepare_run(project, snapshot_id, sample, analysis_id, request, group, mapping, measurement)
        return finish_submit(project, prepared)

    def finish_submit(project, prepared: dict) -> dict:
        run = prepared.pop("run")
        job = None
        if run.status == "pending":
            active = [j for j in st.list_jobs(project.id) if j.run_id == run.id and j.status in ("queued", "running")]
            job = active[0] if active else st.enqueue(project.id, JOB_KIND, {"run_id": str(run.id)}, run_id=run.id,
                                                      limits=job_limits())
        return {"run_id": run.id, "job_id": None if job is None else job.id, "status": run.status, **prepared}

    def prepare_run(project, snapshot_id: uuid.UUID, sample, analysis_id: str, request: dict, group: dict | None,
                    mapping, measurement=None) -> dict:
        """실행 행을 찾거나 만든다 (작업은 넣지 않음). {run, created, seed, seed_derived}."""
        req = dict(request)
        seed_derived = needs_seed(req)
        if seed_derived:
            req["seed"] = request_seed(project.project_seed, analysis_id, group)
        normalized = repro.normalize_request(req)
        q = quotas()
        if q is not None and isinstance(normalized.get("boot"), int) and normalized["boot"] > q.bootstrap:
            raise ApiError(422, "bootstrap_quota", "부트스트랩 표본 수가 한도를 넘습니다",
                           {"limit": q.bootstrap, "boot": normalized["boot"], "analysis_id": analysis_id})
        request_hash(normalized, group)  # group 검사 (runner 규칙)
        if q is not None:  # T-54 (N2): 표 그리기·내보내기 시간이 요청의 변수 수에 따라 커지므로 계정 모드에서 묶는다
            names = _request_names(normalized)
            if len(names) > MAX_REQUEST_VARIABLES:
                raise ApiError(422, "too_many_variables",
                               f"분석 하나에 쓸 수 있는 변수는 {MAX_REQUEST_VARIABLES}개까지입니다 (나누어 실행하세요)",
                               {"limit": MAX_REQUEST_VARIABLES, "variables": len(names), "analysis_id": analysis_id})
        scores = [] if mapping is None else mapping_scores(effective_body(mapping, measurement))
        # T-43: 범주 수 한도 (큐에 넣기 전에; 엔진도 스스로 다시 검사한다)
        check_category_limits(sample, scores, {"request": normalized, "group": group})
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
        return {"run": run, "created": created, "seed": seed, "seed_derived": seed_derived}

    @r.post("/projects/{project_id}/analyses", status_code=202, tags=["analyses"], responses={202: {"model": R.SubmitResult}})
    def submit_analysis(project_id: uuid.UUID, body: AnalysisSubmit) -> dict:
        project = project_of(project_id)
        state = load(project_id, body.sample_snapshot_id)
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
    def get_run_tables(project_id: uuid.UUID, run_id: uuid.UUID,
                       compare_to: uuid.UUID | None = Query(None)) -> dict:
        """논문 표·문단·판정 근거. T-41: compare_to (같은 프로젝트의 끝난 실행) 를 주면 칸마다 ``changed`` —
        서버가 렌더링한 문자열이 그 실행의 같은 칸(같은 표 제목·차례, 같은 행 이름표, 같은 열 머리글)과 다르면 true
        (문자열 비교만; 비교 실행에 그 칸이 없어도 true)."""
        run = owned_run(project_id, run_id)
        isettings = display_settings(project_id)
        result, kind, tables, paras = render_run(run, isettings)
        inputs = []
        hyp_body, display = hypotheses_state(project_id)
        plan = None if hyp_body is None else hypotheses_plan(project_id)
        if plan is not None:
            a = run.request["analysis"]
            ids = list(planner.match_runs(plan, [{"run_id": str(run.id), "request": a["request"],
                                                  "group": a.get("group")}]))
            inputs = planner.verdict_inputs(plan, hyp_body, ids, result, isettings.alpha)
            for v in inputs:
                v["display_number"] = display.get(v["id"], v["id"])
        other = None
        if compare_to is not None:
            other_run = owned_run(project_id, compare_to)
            other = report_screens_text_index(render_run(other_run, isettings)[2])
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
        if other is not None:
            mine = report_screens_text_index(tables)
            for key, (ti, ri, ci, text) in mine.items():
                out_tables[ti]["rows"][ri][ci]["changed"] = other.get(key, (None, None, None, None))[3] != text
        return {"run_id": run.id, "analysis_type": kind, "result_status": result["status"],
                "compare_to": compare_to,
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

    @r.get("/projects/{project_id}/runs/{run_id}/spss-layout.xlsx", tags=["analyses"], response_class=Response,
           responses={200: {"content": {XLSX_TYPE: {}}}})
    def get_run_spss_layout_xlsx(project_id: uuid.UUID, run_id: uuid.UUID) -> Response:
        """T-41: SPSS 배치 엑셀 (exporting.spss_layout_to_xlsx: 배치 시트 + 대응 시트, 전체 정밀도 숫자 셀)."""
        run = owned_run(project_id, run_id)
        isettings = display_settings(project_id)
        result, kind, tables, _paras = render_run(run, isettings)
        layouts = exporting.layouts_for(kind, run.request["analysis"]["request"], result)
        if not layouts:
            raise ApiError(404, "no_spss_layout", "이 분석 종류(또는 결과)에는 SPSS 배치가 없음",
                           {"analysis_type": kind, "available_for": list(exporting.spss_layout.LAYOUT_TYPES)})
        buf = io.BytesIO()
        exporting.spss_layout_to_xlsx(result, layouts[0], buf, tables=tables)
        return _download(buf.getvalue(), XLSX_TYPE, f"analysis03-spss-{kind}-{_stamp()}.xlsx")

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

    def effective_hypotheses(hyp, ver) -> dict | None:
        """T-41: 가설 문서 + verdicts 문서 (verdicts 가 앞섬; 가설 문서 안의 예전 수동 판정·기준도 읽음).
        지금 목록에 없는 id 의 verdicts 항목은 무시한다."""
        if hyp is None:
            return None
        body = dict(hyp.body)
        if ver is not None:
            ids = {it["id"] for it in _walk_dicts(body["hypotheses"].get("items") or [])}
            body["criteria"] = {**(body.get("criteria") or {}),
                                **{k: v for k, v in (ver.body.get("criteria") or {}).items() if k in ids}}
            body["overrides"] = {**(body.get("overrides") or {}),
                                 **{k: v for k, v in (ver.body.get("overrides") or {}).items() if k in ids}}
        return body

    def hypotheses_state(project_id: uuid.UUID) -> tuple[dict | None, dict]:
        """(유효 가설 본문 또는 None, id → 표시 번호)."""
        hyp = latest_doc(project_id, "hypotheses")
        body = effective_hypotheses(hyp, latest_doc(project_id, "verdicts"))
        if body is None:
            return None, {}
        return body, display_numbers_of(body)

    def display_numbers_of(body: dict) -> dict:
        hl = modelspec.HypothesisList.from_dict(body["hypotheses"])
        try:
            return modelspec.display_numbers(hl, body.get("order"), body.get("numbers"))
        except modelspec.OrderError:
            return {it.id: it.id for it in hl.items}

    def ordered_results(results: list[dict], body: dict, display: dict) -> list[dict]:
        """판정 결과에 display_number 를 붙이고 표시 순서(order)로 정렬한다."""
        hl = modelspec.HypothesisList.from_dict(body["hypotheses"])
        rank = {hid: i for i, hid in enumerate(modelspec.resolve_order(hl, body.get("order")))}
        for h in results:
            h["display_number"] = display.get(h["id"], h["id"])
            for c in h.get("children") or []:
                c["display_number"] = display.get(c["id"], c["id"])
        return sorted(results, key=lambda h: rank.get(h["id"], len(rank)))

    @r.post("/projects/{project_id}/hypotheses/evaluate", tags=["hypotheses"], responses={200: {"model": R.Evaluation}})
    def evaluate(project_id: uuid.UUID, body: EvaluateRequest) -> dict:
        """가설 판정. 계획은 지금 문서(와 저장된 계획의 설정)로 만들고, 실행은 run_ids 를 주면 그 실행,
        주지 않으면 계획으로 제출한 실행 기록에서 찾아 계획의 분석에 대응시킨다 (planner.match_runs)."""
        project_of(project_id)
        doc = _hypotheses_doc(project_id)
        verdicts = latest_doc(project_id, "verdicts")
        hyp_body, display = hypotheses_state(project_id)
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
            out = planner.evaluate(plan, hyp_body, results, run_ids=run_ids, alpha=isettings.alpha)
        except ValueError as exc:
            raise ApiError(422, "invalid_override", "저장된 수동 판정이 올바르지 않음", {"problem": str(exc)}) from None
        stored = latest_doc(project_id, planning.PLAN_DOC)
        return {"hypotheses_version": doc.version, "verdicts_version": None if verdicts is None else verdicts.version,
                "plan_version": None if stored is None else stored.version,
                "plan_hash": plan.hash, "results": ordered_results(out, hyp_body, display)}

    # ---- 분석 계획 -------------------------------------------------------
    def current_docs(project_id: uuid.UUID) -> dict:
        docs = {kind: latest_doc(project_id, kind) for kind in planning.LINK_KINDS}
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
        ps = project_settings(project.id)
        base = {"boot": ps.boot, "conf": ps.conf}  # T-41: 프로젝트 설정 (요청·저장된 계획 설정이 앞섬)
        s = planning.settings_for({**base, **(settings_body or {})}, project.project_seed)
        try:
            planner.normalize_settings(s)
        except planner.PlanSettingsError as exc:
            raise ApiError(422, "invalid_plan_settings", "계획 설정이 올바르지 않음", {"problem": str(exc)}) from None
        standard = None
        if with_standard:
            sample = confirmed_sample(load(project.id, uuid.UUID(str(mapping.body["sample_snapshot_id"]))))
            g = s.get("comparison_group")
            if g is not None and g in sample.names and sample.meta(g).role == "demographic":
                if not s.get("comparison_codes"):
                    s["comparison_codes"] = planning.comparison_codes(sample, g)
                s["comparison_sizes"] = planning.comparison_sizes(sample, g, s["comparison_codes"])
            columns = [{"name": n, "role": sample.meta(n).role} for n in sample.names]
            standard = planner.standard_analyses(effective_body(mapping, docs.get("measurement")), columns, s)
        try:
            return planner.build_plan(model.body, effective_hypotheses(hyp, docs.get("verdicts")),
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

    @r.post("/projects/{project_id}/plan", tags=["plan"], responses={200: {"model": R.PlanDocPutResult}})
    def make_plan(project_id: uuid.UUID, body: PlanRequest | None = None) -> dict:
        """저장된 model·hypotheses·mapping 문서로 계획을 만들어 문서 종류 plan 으로 저장한다 (버전)."""
        project = project_of(project_id)
        settings_body = None if body is None or body.settings is None else body.settings.model_dump(exclude_unset=True)
        plan = plan_from_docs(project, current_docs(project_id), settings_body, with_standard=True)
        doc, created = st.put_doc(project_id, planning.PLAN_DOC, plan.to_dict())
        return {**_doc(doc), "created": created}

    @r.get("/projects/{project_id}/plan", tags=["plan"], responses={200: {"model": R.PlanDoc}})
    def get_plan(project_id: uuid.UUID, version: int | None = Query(None, ge=1)) -> dict:
        project_of(project_id)
        return _doc(st.get_doc(project_id, planning.PLAN_DOC, version))

    @r.post("/projects/{project_id}/plan/run", status_code=202, tags=["plan"], responses={202: {"model": R.PlanRunResult}})
    def run_plan(project_id: uuid.UUID, body: PlanRunRequest) -> dict:
        """계획한 분석을 모두 제출한다 (같은 요청은 같은 실행 — 다시 불러도 새 작업이 생기지 않음).
        T-41: analysis_ids 를 주면 그 분석만 (계획에 없는 id 는 422 unknown_analysis). 문서가 바뀌었어도 계획한
        요청이 그대로이면 실행한다 (요청이 달라졌을 때만 409 plan_stale)."""
        project = project_of(project_id)
        doc, plan = stored_plan(project_id)
        if plan is None:
            raise ApiError(404, "not_found", "저장된 계획이 없음 (POST /plan 먼저)")
        docs = current_docs(project_id)
        _changed, outdated, _fresh = plan_freshness(project, plan, docs)
        if outdated:
            raise ApiError(409, "plan_stale", "계획을 만든 뒤 분석 요청이 바뀜: 계획을 다시 만드세요",
                           {"changed": outdated})
        wanted = None
        if body.analysis_ids is not None:
            known = {a["id"] for a in plan.analyses}
            unknown = sorted(set(body.analysis_ids) - known)
            if unknown:
                raise ApiError(422, "unknown_analysis", "계획에 없는 분석 id", {"analysis_ids": unknown})
            wanted = set(body.analysis_ids)
        state = load(project_id, body.sample_snapshot_id)
        sample = confirmed_sample(state)
        mapping = docs["mapping"]
        measurement = docs["measurement"]
        if mapping is not None:
            check_mapping(effective_body(mapping, measurement), sample)
        sections = ("standard", "hypotheses") if body.which == "all" else (body.which,)
        out, entries = {}, []
        selected = [a for a in plan.analyses
                    if a["section"] in sections and (wanted is None or a["id"] in wanted)]
        prepared = [prepare_run(project, body.sample_snapshot_id, sample, a["id"], a["request"], a.get("group"),
                                mapping, measurement) for a in selected]
        # F10: 작업은 한 트랜잭션에서 모두 넣거나 하나도 넣지 않는다 (store.enqueue_many). 한도(사용자마다 대기 작업
        # 수, 오늘 작업 수, 사이트 대기열)는 새로 넣을 개수로 한 번에 검사하며, 넘으면 429 job_quota (detail: limit,
        # queued, requested) 등으로 답하고 아무 작업도 넣지 않는다. 이미 대기·실행 중인 실행은 그 작업을 그대로 쓴다.
        pending: dict[uuid.UUID, object] = {}
        for pr in prepared:
            if pr["run"].status == "pending":
                pending.setdefault(pr["run"].id, pr["run"])
        jobs = {} if not pending else st.enqueue_many(
            project.id, JOB_KIND, [({"run_id": str(rid)}, rid) for rid in pending], limits=job_limits())
        for a, pr in zip(selected, prepared):
            run = pr.pop("run")
            job = jobs.get(run.id) if run.status == "pending" else None
            sub = {"run_id": run.id, "job_id": None if job is None else job.id, "status": run.status, **pr}
            out[a["id"]] = {"run_id": sub["run_id"], "job_id": sub["job_id"], "status": sub["status"],
                            "created": sub["created"]}
            entries.append({"analysis_id": a["id"], "run_id": str(sub["run_id"]),
                            "job_id": None if sub["job_id"] is None else str(sub["job_id"]),
                            "request_hash": a["request_hash"], "sample_snapshot_id": str(body.sample_snapshot_id),
                            "plan_version": doc.version})
        previous = latest_doc(project_id, planning.PLAN_RUN_DOC)
        st.put_doc(project_id, planning.PLAN_RUN_DOC,
                   planning.record_runs(None if previous is None else previous.body, entries))
        return {"plan_version": doc.version, "plan_hash": plan.hash, "which": body.which,
                "analysis_ids": None if wanted is None else sorted(wanted), "analyses": out}

    @r.get("/projects/{project_id}/plan/status", tags=["plan"], responses={200: {"model": R.PlanStatus}})
    def plan_status(project_id: uuid.UUID) -> dict:
        """분석마다 실행 상태·진행률과 낡음 (planning 모듈 문서의 이유 코드)."""
        doc, plan, changed, items = plan_items(project_id)
        if plan is None:
            raise ApiError(404, "not_found", "저장된 계획이 없음 (POST /plan 먼저)")
        return {"plan_version": doc.version, "plan_hash": plan.hash, "plan_outdated": changed,
                "docs_changed": items[0]["_docs_changed"] if items else [],
                "analyses": [{k: v for k, v in i.items() if not k.startswith("_")} for i in items]}

    def plan_freshness(project, plan, docs) -> tuple[list[str], list[str], set[str]]:
        """(바뀐 문서 종류, 요청이 달라져 계획이 낡았으면 바뀐 문서 종류 아니면 [], 지금 문서로 계획한 요청 해시)."""
        changed = planning.outdated(plan.sources, docs)
        stored = planning.request_hashes(plan)
        fresh_hashes = stored
        if changed:
            fresh_hashes = set()
            if docs["model"] is not None and docs["mapping"] is not None:
                try:
                    fresh_hashes = planning.request_hashes(plan_from_docs(project, docs, plan.settings,
                                                                          with_standard=True))
                except ApiError:
                    fresh_hashes = set()
        return changed, (changed if fresh_hashes != stored else []), fresh_hashes

    def plan_items(project_id: uuid.UUID):
        """(계획 문서, 계획, 낡은 출처, 분석 항목들). 항목의 ``_run`` 은 실행 객체 (내부용). 계획이 없으면 None 들."""
        project = project_of(project_id)
        doc, plan = stored_plan(project_id)
        if plan is None:
            return None, None, [], []
        docs = current_docs(project_id)
        docs_changed, changed, fresh_hashes = plan_freshness(project, plan, docs)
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
            reasons = planning.stale_reasons(a, run, fresh_hashes, docs["mapping"], docs["measurement"])
            items.append({
                "id": a["id"], "section": a["section"], "purpose": a["purpose"], "group": a.get("group"),
                "status": "not_run" if run is None else run.status,
                "run_id": None if run is None else run.id,
                "job": None if job is None else {"id": job.id, "status": job.status, "progress": job.progress,
                                                 "total": job.total},
                "stale": run is not None and bool(reasons), "stale_reasons": reasons, "_run": run,
                "_docs_changed": docs_changed,
            })
        return doc, plan, changed, items

    @r.post("/projects/{project_id}/hypotheses/{hypothesis_id}/override", tags=["hypotheses"],
            responses={200: {"model": R.VerdictsDocPutResult}})
    def override(project_id: uuid.UUID, hypothesis_id: str, body: OverrideRequest) -> dict:
        """수동 판정. T-41: 문서 종류 verdicts 에 저장한다 (가설 문서 버전을 올리지 않음 → 실행이 낡지 않음)."""
        return put_verdict(project_id, hypothesis_id, override={"status": body.status, "reason": body.reason})

    @r.post("/projects/{project_id}/hypotheses/{hypothesis_id}/criterion", tags=["hypotheses"],
            responses={200: {"model": R.VerdictsDocPutResult}})
    def set_criterion(project_id: uuid.UUID, hypothesis_id: str, body: CriterionRequest) -> dict:
        """T-41: 가설 하나의 판정 기준 (verdicts 문서). 요청을 바꾸지 않는 기준(예: 모형 4 의 부트스트랩 ↔ Sobel)은
        실행을 낡게 하지 않고, 판정은 이미 있는 결과로 다시 한다. 요청을 바꾸는 기준(Baron & Kenny)은 계획 상태에
        request_changed 로 나타난다."""
        return put_verdict(project_id, hypothesis_id, criterion=body.model_dump())

    def put_verdict(project_id: uuid.UUID, hypothesis_id: str, *, override=None, criterion=None) -> dict:
        project_of(project_id)
        _hypotheses_doc(project_id)
        ver = latest_doc(project_id, "verdicts")
        overrides = dict((ver.body.get("overrides") if ver else None) or {})
        criteria = dict((ver.body.get("criteria") if ver else None) or {})
        if override is not None:
            overrides[hypothesis_id] = override
        if criterion is not None:
            criteria[hypothesis_id] = criterion
        clean = _validate_verdicts(project_id, overrides, criteria)
        check_doc_size(clean)
        new, created = st.put_doc(project_id, "verdicts", clean)
        return {**_doc(new), "created": created}

    # ---- T-41: 실행 기록, 비교 집단 표 배치, 매핑표·매핑 제안 -------------------
    @r.get("/projects/{project_id}/plan/runs", tags=["plan"], responses={200: {"model": R.PlanRunHistory}})
    def plan_run_history(project_id: uuid.UUID, analysis_id: str = Query(..., min_length=1, max_length=64)) -> dict:
        """그 분석 id 로 계획에서 제출한 끝난 실행들 (끝난 시각 최근 순)과 지금 계획의 요청과 다른 옵션 (diff).
        "이전 설정과 비교" 가 다시 불러와도 남도록 (비교는 GET runs/{id}/tables?compare_to=)."""
        project_of(project_id)
        _doc, plan = stored_plan(project_id)
        current = None
        if plan is not None:
            try:
                current = plan.analysis(analysis_id)
            except KeyError:
                current = None
        record = latest_doc(project_id, planning.PLAN_RUN_DOC)
        out, seen = [], set()
        for entry in [] if record is None else record.body.get("runs", []):
            if entry.get("analysis_id") != analysis_id or entry["run_id"] in seen:
                continue
            seen.add(entry["run_id"])
            run = st.get_run(uuid.UUID(entry["run_id"]))
            if run.project_id != project_id or run.status != "done":
                continue
            req = run.request["analysis"]["request"]
            out.append({"run_id": run.id, "finished_at": run.finished_at, "plan_version": entry.get("plan_version"),
                        "request": req, "group": run.request["analysis"].get("group"),
                        "is_current": current is not None and entry["request_hash"] == current["request_hash"],
                        "diff": planning.diff_requests(req, None if current is None else current["request"])})
        out.sort(key=lambda x: x["finished_at"] or datetime.min.replace(tzinfo=UTC), reverse=True)
        return {"analysis_id": analysis_id, "current_request": None if current is None else current["request"],
                "runs": out}

    @r.get("/projects/{project_id}/plan/analyses/{analysis_id}/tables", tags=["plan"],
           responses={200: {"model": R.GroupTables}})
    def plan_analysis_tables(project_id: uuid.UUID, analysis_id: str,
                             layout: str = Query("side_by_side", pattern="^(side_by_side|stacked)$")) -> dict:
        """전체 | 집단 A | 집단 B (계획의 집단별 분석) 표를 reporting.groups 규칙으로 나란히 또는 차례로.
        끝나고 낡지 않은 실행만 블록이 되고, 빠진 블록은 missing 에 적는다. 칸은 출처 주소와 실행 id 를 갖는다."""
        _doc, plan, runs = report_runs(project_id)
        try:
            base = plan.analysis(analysis_id)
        except KeyError:
            raise ApiError(404, "not_found", "계획에 없는 분석 id", {"analysis_id": analysis_id}) from None
        if base.get("base") is not None:
            base = plan.analysis(base["base"])
        members = [base] + [a for a in plan.analyses if a.get("base") == base["id"]]
        isettings = display_settings(project_id)
        rendered, missing = [], []
        for a in members:
            r_ = runs[a["id"]]
            if r_["status"] != "done" or r_["stale"] or r_["_run"] is None:
                missing.append({"analysis_id": a["id"], "status": r_["status"], "stale": r_["stale"],
                                "stale_reasons": r_["stale_reasons"]})
                continue
            _res, _kind, tables, _p = render_run(r_["_run"], isettings)
            g = a.get("group")
            label = "전체" if g is None else f"{g['variable']} = {_code_text(g['value'])}"
            rendered.append((a["id"], label, str(r_["_run"].id), tables))
        arranged = []
        if rendered:
            n = min(len(t) for *_x, t in rendered)
            for i in range(n):
                blocks = [report_groups.Block(label, tables[i], rid) for _aid, label, rid, tables in rendered]
                arranged.append(report_groups.arrange(blocks, layout))
        return {"analysis_id": base["id"], "requested_layout": layout,
                "blocks": [{"analysis_id": aid, "label": label, "run_id": rid} for aid, label, rid, _t in rendered],
                "missing": missing, "tables": arranged}

    @r.get("/projects/{project_id}/docs/mapping/export.xlsx", tags=["docs"], response_class=Response,
           responses={200: {"content": {XLSX_TYPE: {}}}})
    def export_mapping(project_id: uuid.UUID, version: int | None = Query(None, ge=1)) -> Response:
        """매핑표 엑셀 (exporting.mapping_to_xlsx): 변수 종류, 변수, 하위요인, 문항, 레이블, 역문항, 측정 모형 제외."""
        project_of(project_id)
        mapping = st.get_doc(project_id, "mapping", version)
        measurement = planning.effective_measurement(latest_doc(project_id, MEASUREMENT_DOC), mapping)
        buf = io.BytesIO()
        exporting.mapping_to_xlsx(mapping.body, buf, None if measurement is None else measurement.body)
        return _download(buf.getvalue(), XLSX_TYPE, f"analysis03-mapping-v{mapping.version}-{_stamp()}.xlsx")

    @r.post("/projects/{project_id}/mapping/suggest", tags=["docs"], responses={200: {"model": R.MappingSuggestion}})
    def mapping_suggest(project_id: uuid.UUID, body: MappingSuggestRequest) -> dict:
        """문항 이름만으로 변수·하위요인 후보 (planner.suggest_mapping; 적용하지 않음)."""
        project_of(project_id)
        try:
            return planner.suggest_mapping(body.items)
        except ValueError as exc:
            raise ApiError(422, "invalid_request", "문항 이름 목록이 올바르지 않음", {"problem": str(exc)}) from None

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
        state = load(runs[0].project_id, uuid.UUID(snapshots.pop()))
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
        from reporting.table import MAX_RENDER_CELLS as render_limit
        from statcore import limits as category_limits

        return {"app_version": __version__, "engine_version": ENGINE_VERSION,
                "access": settings.access,  # F9: "launch" | "local" (server.settings)
                "max_upload_bytes": settings.max_upload_bytes, "max_json_bytes": settings.max_json_bytes,
                "max_file_bytes": dp_limits.MAX_FILE_BYTES, "max_rows": dp_limits.MAX_ROWS,
                "max_columns": dp_limits.MAX_COLUMNS, "upload_kinds": sorted(UPLOAD_KINDS),
                "google_sheet": True, "doc_kinds": list(DOC_KINDS),
                "small_group_threshold": {"default": SMALL_GROUP_DEFAULT, "min": 1, "max": SMALL_GROUP_MAX},
                "efa_thresholds": {k: {"default": d, "min": lo, "max": hi}
                                   for k, (d, lo, hi) in planner.efa.THRESHOLDS.items()},
                "report_sections": list(REPORT_SECTION_KEYS),
                "settings_defaults": settings_defaults(),
                "encryption": st.encryption_info(),
                # T-43: 셀 예산과 범주·표 한도 (statcore.limits, reporting.table)
                "max_cells": dp_limits.MAX_CELLS,
                "limits": {**category_limits.as_dict(), "render_cells": render_limit},
                # F7: 고유값 기준 범위 (planner.measurement.EIGEN_RANGE; 기본 1)
                "efa_eigenvalue": {"default": 1.0, "min": planner.measurement.EIGEN_RANGE[0],
                                   "max": planner.measurement.EIGEN_RANGE[1]}}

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
        given = project_settings(project_id).efa_thresholds.given()  # T-41: 프로젝트 설정 위에 요청 값
        if body.thresholds is not None:
            given.update(body.thresholds.given())
        out = planner.efa_suggestion(result, mapping.body, given or None)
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
            base = str(load(project_id, uuid.UUID(cur)).base_id)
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
            # T-41: 표시 뒤의 인구통계 작업(값 레이블·병합·역할 demographic)은 2단계를 낡게 하지 않는다 (server.steps)
            changed2 = m2.get("snapshot_id") != cur
            if changed2 and m2.get("snapshot_id") and cur:
                try:
                    changed2 = step_rules.cleansing_changed(load(project_id, uuid.UUID(m2["snapshot_id"])),
                                                            load(project_id, uuid.UUID(cur)))
                except (ApiError, store_pkg.NotFound):
                    changed2 = True
            put("2", "stale" if changed2 else "done", ["cleansing_changed"] if changed2 else [])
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
            # T-54: 메타데이터만 (내용을 풀지 않음)
            require_owned(st.get_snapshot_info(body.current_snapshot_id), project_id, "스냅숏")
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
        hyp_body, display = hypotheses_state(project_id)
        evaluation = None
        if hyp_body is not None:
            # T-41: 판정 연결은 지금 문서(verdicts 포함)로 만든 계획에서, 결과는 요청 해시가 같은 저장된 계획의 실행
            hplan = hypotheses_plan(project_id) or plan
            by_hash = {a["request_hash"]: runs[a["id"]] for a in plan.analyses
                       if "result" in runs[a["id"]] and not runs[a["id"]]["stale"]}
            fresh = {a["id"]: by_hash[a["request_hash"]]["result"] for a in hplan.analyses if a["request_hash"] in by_hash}
            ids = {a["id"]: str(by_hash[a["request_hash"]]["run_id"]) for a in hplan.analyses
                   if a["request_hash"] in by_hash}
            try:
                evaluation = ordered_results(planner.evaluate(hplan, hyp_body, fresh, run_ids=ids,
                                                              alpha=isettings.alpha), hyp_body, display)
            except ValueError as exc:
                raise ApiError(422, "invalid_override", "저장된 수동 판정이 올바르지 않음", {"problem": str(exc)}) from None
        docs = current_docs(project_id)
        clean = {aid: {k: v for k, v in r.items() if k != "_run"} for aid, r in runs.items()}
        rep = interpret_report.build_report(
            plan.to_dict(), clean, evaluation=evaluation,
            hypotheses=None if hyp_body is None else hyp_body["hypotheses"],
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
        rs = project_settings(project_id).report
        export_report.report_to_docx(rep, buf, chapter=None if body is None else body.chapter,
                                     font_name=rs.font_name, font_size_pt=float(rs.font_size))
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


PROFILE_TOP_K = 50
PROFILE_MAX_COLUMNS = 50


def profile_view(p: dict) -> dict:
    """T-55 (F2): 변수 프로파일을 응답 크기로 묶는다 (값·빈도는 그대로; 고르기만). 빈도는 많은 순 상위 PROFILE_TOP_K 개
    (같으면 먼저 나온 것) 를 원래 순서로, 척도 밖 셀은 앞 PROFILE_TOP_K 개."""
    freqs = p["frequencies"]
    distinct = len(freqs)
    truncated = distinct > PROFILE_TOP_K
    if truncated:
        keep = sorted(sorted(range(distinct), key=lambda i: (-freqs[i]["count"], i))[:PROFILE_TOP_K])
        freqs = [freqs[i] for i in keep]
    oor = p["out_of_range"]
    return {**p, "frequencies": freqs, "distinct": distinct, "truncated": truncated,
            "out_of_range": oor[:PROFILE_TOP_K], "out_of_range_count": len(oor)}


def derived_columns(entries: list[dict], names: list[str]) -> list[dict]:
    """F7: 변경 기록에서 recode_to_new_column 으로 만든 열과 원래 열 (취소된 작업은 뺌; 지금 있는 열만).

    undo 는 대상 작업을 끄고, undo 를 다시 undo 하면 원래 작업을 되살린다 (dataprep.changelog 와 같은 규칙)."""
    by_seq = {e.get("seq"): e for e in entries}
    active = {e.get("seq"): True for e in entries}
    for e in entries:
        if e.get("op") != "undo":
            continue
        target = (e.get("params") or {}).get("target")
        if target not in by_seq:
            continue
        active[target] = False
        inner = by_seq[target]
        if inner.get("op") == "undo":
            active[(inner.get("params") or {}).get("target")] = True
    present = set(names)
    out: dict[str, dict] = {}
    for e in entries:
        p = e.get("params") or {}
        if e.get("op") == "recode_to_new_column" and active.get(e.get("seq")) and p.get("new_name") in present:
            out[p["new_name"]] = {"column": p["new_name"], "source": p["source"], "seq": e["seq"]}
    return [out[n] for n in names if n in out]


def derived_definitions(derived: dict, names: list[str]) -> list[dict]:
    """F7: 범주 병합(recode_to_new_column)으로 만든 열과 원래 열 (지금 있는 열만, 열 순서).
    F8: dataprep 재생기가 기록한 지금 정의 (다시 정의·병합 풀기·undo 를 반영; dataprep.Snapshot.derived)."""
    return [{"column": n, "source": derived[n]["source"], "seq": derived[n]["seq"],
             "mapping": derived[n]["mapping"], "definition": derived[n]["definition"]}
            for n in names if n in derived]


def jsonable(obj):
    """JSONResponse 용 (uuid·datetime → 문자열; FastAPI 의 기본 변환과 같음)."""
    from fastapi.encoders import jsonable_encoder

    return jsonable_encoder(obj)


def _code_text(v) -> str:
    v = float(v)
    return str(int(v)) if v.is_integer() else repr(v)


def settings_defaults() -> dict:
    """T-41: 프로젝트 설정 문서의 기본값 (요인분석 제안 기준값은 planner.efa 의 기본값으로 채움)."""
    out = json.loads(SettingsDoc().model_dump_json())
    out["efa_thresholds"] = {k: d for k, (d, _lo, _hi) in planner.efa.THRESHOLDS.items()}
    return out


def report_screens_text_index(tables) -> dict:
    """렌더링한 표들의 데이터 칸 → (표 번호, 행 번호, 열 번호, 문자열). 키 = (표 제목, 같은 제목 차례, 행 이름표
    문자열들, 열 머리글). 이름표 칸(출처 없음)은 넣지 않는다."""
    out: dict = {}
    seen: dict[str, int] = {}
    for ti, t in enumerate(tables):
        k = seen.get(t.title, 0)
        seen[t.title] = k + 1
        rows_seen: dict[tuple, int] = {}
        for ri, row in enumerate(t.rows):
            label = tuple(c.text for c in row.cells if c.source is None)
            occ = rows_seen.get(label, 0)
            rows_seen[label] = occ + 1
            for ci, c in enumerate(row.cells):
                if c.source is None:
                    continue
                out[(t.title, k, label, occ, t.columns[ci].header)] = (ti, ri, ci, c.text)
    return out


def _walk_dicts(items):
    for it in items:
        yield it
        yield from _walk_dicts(it.get("children") or [])


def _annotate_items(items: list, display: dict) -> None:
    """가설 항목 dict 에 display_number 를 붙인다 (자식까지)."""
    for it in _walk_dicts(items):
        it["display_number"] = display.get(it["id"], it["id"])


def _numbers_or_422(hl, order, numbers) -> dict:
    try:
        return modelspec.display_numbers(hl, order, numbers)
    except modelspec.OrderError as exc:
        raise ApiError(422, exc.code, "가설 순서·번호가 올바르지 않음", exc.detail) from None


def _check_order_numbers(hl, order, numbers) -> None:
    if order is not None:
        try:
            modelspec.check_order(hl, order)
        except modelspec.OrderError as exc:
            raise ApiError(422, exc.code, "가설 순서가 올바르지 않음", exc.detail) from None
    _numbers_or_422(hl, order, numbers)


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
