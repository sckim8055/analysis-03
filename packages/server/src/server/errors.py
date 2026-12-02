"""오류 → 한 가지 JSON 형식 ``{"error": {"code", "message", "detail"}}``.

응답과 로그에는 stack trace, SQL, 파일 경로, DSN, 키를 넣지 않는다. 패키지 오류는 코드와 (패키지가
사용자에게 보이려고 만든) 메시지·상세만 옮기고, 저장소·내부 오류는 고정 문구만 낸다.
T-43: 처리하지 못한 예외는 사고 번호(``detail.incident_id``)를 응답에 주고 로그에는 예외 형식과 그 번호만 쓴다
(server.incident). 렌더링 한도를 넘는 표는 422 ``table_too_large``.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

import store
from dataprep import DataprepError
from repro import ReproError
from reporting.table import TableTooLarge
from runner.resolve import RunnerError
from server.incident import internal_body, log_incident

log = logging.getLogger("server")


class BodyTooLarge(Exception):
    """요청 본문이 한도를 넘음 (미들웨어의 receive 가 던진다)."""


class BodyTimeout(Exception):
    """본문 조각을 너무 오래 기다림 (T-50 계정 모드; 미들웨어의 receive 가 던진다)."""


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, detail: Any = None,
                 headers: dict[str, str] | None = None) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.detail = {} if detail is None else detail
        self.headers = dict(headers or {})  # T-50: 예) 429 의 Retry-After


def error_body(code: str, message: str, detail: Any = None) -> dict:
    return {"error": {"code": code, "message": message, "detail": {} if detail is None else detail}}


def error_response(status: int, code: str, message: str, detail: Any = None,
                   headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(error_body(code, message, detail), status_code=status, headers=headers)


def not_found(what: str) -> ApiError:
    return ApiError(404, "not_found", f"{what} 을(를) 찾을 수 없음")


# T-50: 한도 코드 → (HTTP 상태, 문구)
QUOTA_STATUS = {
    "project_quota": (403, "프로젝트 수 한도에 닿았습니다. 쓰지 않는 프로젝트를 지우세요"),
    "job_quota": (429, "대기열에 넣어 둘 수 있는 분석 작업 수(사용자마다)를 넘습니다. 아무 작업도 넣지 않았습니다 — 앞 작업이 "
                       "끝난 뒤 다시 하거나 나누어 실행하세요"),
    "job_day_quota": (429, "오늘 넣을 수 있는 분석 작업 수를 넘었습니다"),
    # T-55 (F7): 하루(움직이는 24시간) 작업 실행 시간 예산
    "job_runtime_quota": (429, "오늘(지난 24시간) 쓸 수 있는 분석 계산 시간을 다 썼습니다. 새 작업을 넣지 않았습니다 — "
                               "내일 다시 하거나 운영자에게 한도를 늘려 달라고 하세요"),
    "queue_full": (503, "서버의 작업 대기열이 가득 찼습니다. 잠시 뒤 다시 하세요"),  # T-52 부터 쓰지 않음 (알림만)
    "site_user_cap": (403, "가입 정원이 찼습니다. 나중에 다시 하세요"),
    "storage_quota": (413, "저장 용량 한도를 넘습니다. 쓰지 않는 프로젝트를 지우세요"),
    # T-56 (N4): 하루(움직이는 24시간) 쓰기 예산 = 저장 한도 × 3 (지운 자료도 셈)
    "daily_write_quota": (413, "오늘(지난 24시간) 저장할 수 있는 양을 다 썼습니다 (올리고 지운 자료도 셈). "
                               "reset_at 뒤에 다시 하세요"),
    "site_storage_full": (507, "서버 저장 공간 한도에 닿았습니다. 운영자에게 알려 주세요"),
    # T-55 (F1): DB 볼륨 여유 공간이 SITE_MIN_FREE_GB 아래이거나 사이트 전체가 SITE_MAX_STORED_GB 를 넘음 — 모든 쓰기 거절
    "site_storage_low": (507, "서버 저장 공간이 부족해 지금은 저장할 수 없습니다. 운영자에게 알려 주세요"),
}


def busy_error(retry_after: int = 5, what: str = "요청") -> ApiError:
    """T-52: 서버가 바쁨 (동시 처리 한도) — 429 ``busy`` + Retry-After."""
    return ApiError(429, "busy", f"서버가 바쁩니다 ({what} 동시 처리 한도). 잠시 뒤 다시 하세요",
                    {"retry_after": retry_after}, headers={"Retry-After": str(retry_after)})

_HTTP_CODES = {
    400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found", 405: "method_not_allowed",
    406: "not_acceptable", 409: "conflict", 413: "payload_too_large", 415: "unsupported_media_type",
}


def _validation_detail(exc: RequestValidationError) -> list[dict]:
    out = []
    for e in exc.errors():
        out.append({"loc": [str(x) for x in e.get("loc", ())], "type": e.get("type"), "msg": e.get("msg")})
    return out


def _store_error(exc: store.StoreError) -> tuple[int, str, str]:
    if isinstance(exc, store.NotFound):
        return 404, "not_found", "요청한 대상을 찾을 수 없음"
    if isinstance(exc, store.InvalidArgument):
        return 422, "invalid_argument", "저장할 수 없는 값"
    if isinstance(exc, store.PayloadTooLarge):
        return 413, "payload_too_large", "저장 크기 한도를 넘음"
    if isinstance(exc, store.IntegrityError):
        return 500, "integrity_error", "저장된 자료의 해시 검증에 실패함"
    if isinstance(exc, (store.ImmutableError, store.IllegalTransition)):
        return 409, "conflict", "현재 상태에서는 할 수 없는 작업"
    if isinstance(exc, (store.StoreConnectionError, store.StoreConfigError)):
        return 503, "storage_unavailable", "저장소에 연결할 수 없음"
    return 500, "storage_error", "저장소 오류"


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(_req: Request, exc: ApiError):
        return error_response(exc.status, exc.code, exc.message, exc.detail, exc.headers or None)

    @app.exception_handler(BodyTooLarge)
    async def _too_large(_req: Request, _exc: BodyTooLarge):
        return error_response(413, "payload_too_large", "요청 본문이 크기 한도를 넘음")

    @app.exception_handler(BodyTimeout)
    async def _body_timeout(_req: Request, _exc: BodyTimeout):
        return error_response(408, "request_timeout", "요청 본문을 너무 오래 기다림")

    @app.exception_handler(DataprepError)
    async def _dataprep(_req: Request, exc: DataprepError):
        return error_response(422, exc.code, exc.message, exc.details)

    @app.exception_handler(ReproError)
    async def _repro(_req: Request, exc: ReproError):
        return error_response(422, exc.code, exc.message, getattr(exc, "details", {}))

    @app.exception_handler(RunnerError)
    async def _runner(_req: Request, exc: RunnerError):
        return error_response(422, exc.code, "분석 입력 오류", exc.detail)

    @app.exception_handler(store.QuotaExceeded)
    async def _quota(_req: Request, exc: store.QuotaExceeded):
        # T-50: 한도 (수만; 개인 정보 없음)
        status, message = QUOTA_STATUS.get(exc.code, (429, "한도를 넘음"))
        return error_response(status, exc.code, message, exc.detail)

    @app.exception_handler(store.KeyUnavailable)
    async def _key_unavailable(_req: Request, exc: store.KeyUnavailable):
        # 프로젝트 id 만 (키·키 저장소 경로 없음). 키 없이는 자료를 복구할 수 없다.
        log.warning("데이터 키 없음: 프로젝트 %s", exc.project_id)
        return error_response(
            503, "key_unavailable",
            "이 프로젝트의 암호 키를 키 저장소에서 찾을 수 없거나 맞지 않아 자료를 읽을 수 없음 "
            "(키가 없으면 자료를 되살릴 수 없음 — 백업한 키 묶음을 복원하거나 키 저장소 설정을 확인)",
            {"project_id": exc.project_id})

    @app.exception_handler(store.StoreError)
    async def _store(_req: Request, exc: store.StoreError):
        status, code, message = _store_error(exc)
        log.info("저장소 오류: %s", type(exc).__name__)
        return error_response(status, code, message)

    @app.exception_handler(RequestValidationError)
    async def _validation(_req: Request, exc: RequestValidationError):
        return error_response(422, "invalid_request", "요청 형식이 올바르지 않음", _validation_detail(exc))

    @app.exception_handler(StarletteHTTPException)
    async def _http(_req: Request, exc: StarletteHTTPException):
        code = _HTTP_CODES.get(exc.status_code, "http_error")
        return error_response(exc.status_code, code, "요청을 처리할 수 없음")

    @app.exception_handler(TableTooLarge)
    async def _table_too_large(_req: Request, exc: TableTooLarge):
        return error_response(422, exc.code, "표가 너무 커서 만들 수 없음", exc.detail)

    @app.exception_handler(Exception)
    async def _internal(_req: Request, exc: Exception):
        # T-43: 형식과 사고 번호만 기록 (메시지·traceback 없음). 같은 번호를 응답에 준다.
        incident = log_incident(exc, "api")
        body = internal_body(incident)["error"]
        return error_response(500, body["code"], body["message"], body["detail"])
