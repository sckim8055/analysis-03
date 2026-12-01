"""처리하지 못한 예외 → 한 가지 500 응답 + 사고 번호 (T-43).

보안 검토: uvicorn 은 처리하지 못한 예외의 전체 traceback 을 stderr 에 찍었다 (셀 값·변수 이름이 예외 메시지와
지역 변수 표시에 들어감). 이제

- ``ErrorShield``: 가장 바깥의 순수 ASGI 감싸개. 안쪽 앱이 예외를 올리면 응답이 아직 시작되지 않았으면 한 가지
  형식의 500 본문 ``{"error": {"code": "internal_error", "message": "내부 오류 (사고 번호 …)", "detail":
  {"incident_id": …}}}`` 을 보내고, 로그에는 예외 **형식**과 사고 번호만 쓴다. 예외를 다시 올리지 않으므로 uvicorn
  은 traceback 을 찍지 않는다. FastAPI 의 Exception 처리기(server.errors)가 이미 500 을 보냈으면 그 처리기가 만든
  사고 번호를 예외에 붙여 두므로 같은 번호로 한 번만 기록한다.
- ``new_incident_id()``: 무작위 사고 번호 (16진수 12자; 자료와 무관).
- ``log_incident(exc, where)``: 형식과 사고 번호만 기록하고 번호를 돌려준다 (메시지·traceback 없음).
- ``uvicorn_log_config()``: uvicorn 로깅 설정. 모든 로그 레코드에서 예외 정보(exc_info·stack_info)를 지우고,
  uvicorn 의 "Exception in ASGI application" 같은 응용 예외 메시지를 형식만 남긴 문구로 바꾸며, 접근 로그의 경로에서
  쿼리 문자열(변수 이름 등이 들어갈 수 있음)을 뺀다.
- 워커의 실패 경로는 server.worker 의 ``error_formatter`` 가 같은 규칙을 쓴다.
- F8 시작 출력: uvicorn 의 기본 로거 이름이 "uvicorn.error" 여서 "Started server process" 같은 정보(INFO) 줄을 오류로
  오해했다. uvicorn 자신의 정보 줄(시작·종료 안내)은 내보내지 않고 (``_QuietUvicorn``; 경고·오류는 그대로), 줄에 쓰는
  로거 이름은 "uvicorn.error" 대신 "uvicorn" 으로 쓴다 (``_NameFormatter``). 시작·종료 안내는 server.__main__ 이
  한국어로 출력한다.
"""

from __future__ import annotations

import json
import logging
import secrets

log = logging.getLogger("server.incident")

_ATTR = "_analysis03_incident"
INTERNAL_CODE = "internal_error"


def new_incident_id() -> str:
    return secrets.token_hex(6)


def incident_of(exc: BaseException) -> str | None:
    return getattr(exc, _ATTR, None)


def log_incident(exc: BaseException, where: str = "api") -> str:
    """예외 형식과 사고 번호만 기록한다 (이미 기록한 예외면 그 번호를 돌려준다)."""
    existing = incident_of(exc)
    if existing is not None:
        return existing
    incident = new_incident_id()
    try:
        setattr(exc, _ATTR, incident)
    except Exception:  # noqa: BLE001 — 속성을 붙일 수 없는 예외 객체
        pass
    log.error("처리하지 못한 예외 (%s): %s, 사고 번호 %s", where, type(exc).__name__, incident)
    return incident


def internal_message(incident: str) -> str:
    return f"내부 오류 (사고 번호 {incident})"


def internal_body(incident: str) -> dict:
    return {"error": {"code": INTERNAL_CODE, "message": internal_message(incident),
                      "detail": {"incident_id": incident}}}


class ErrorShield:
    """가장 바깥의 ASGI 감싸개: 처리하지 못한 예외를 500 + 사고 번호로 바꾸고 다시 올리지 않는다."""

    def __init__(self, app, extra_headers=()) -> None:
        self.app = app
        self.extra_headers = list(extra_headers)

    def __getattr__(self, name):  # app.state 등은 안쪽 앱의 것
        return getattr(self.app, name)

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        started = False

        async def tracking_send(message):
            nonlocal started
            if message.get("type") == "http.response.start":
                started = True
                if self.extra_headers:  # 안쪽 처리기의 500 에도 보안 머리글
                    names = {k.lower() for k, _ in message.get("headers", [])}
                    extra = [(k, v) for k, v in self.extra_headers if k not in names]
                    if extra:
                        message = {**message, "headers": list(message.get("headers", [])) + extra}
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception as exc:  # noqa: BLE001 — 여기서 모든 응용 예외를 멈춘다
            incident = log_incident(exc)
            if started or scope["type"] != "http":
                return
            body = json.dumps(internal_body(incident), ensure_ascii=False).encode("utf-8")
            headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
            await send({"type": "http.response.start", "status": 500, "headers": headers + self.extra_headers})
            await send({"type": "http.response.body", "body": body})


class _NoTraceback(logging.Filter):
    """레코드의 예외 정보를 지우고, uvicorn 의 응용 예외 메시지는 형식만 남긴다."""

    _APP_MESSAGES = ("Exception in ASGI application", "Exception in callback", "Error in ASGI Framework")

    def filter(self, record: logging.LogRecord) -> bool:
        exc_type = None
        if record.exc_info and record.exc_info[0] is not None:
            exc_type = record.exc_info[0].__name__
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        msg = str(record.msg)
        if any(m in msg for m in self._APP_MESSAGES):
            record.msg = "응용 예외: %s"
            record.args = (exc_type or "알 수 없음",)
        return True


class _QuietUvicorn(logging.Filter):
    """F8: uvicorn 자신의 정보 줄(Started server process, Uvicorn running on, Shutting down 등)은 내보내지 않는다.
    경고·오류(WARNING 이상)는 그대로 둔다."""

    def filter(self, record: logging.LogRecord) -> bool:
        return not (record.name in ("uvicorn", "uvicorn.error") and record.levelno < logging.WARNING)


DISPLAY_NAMES = {"uvicorn.error": "uvicorn"}  # F8: INFO 줄에도 "error" 라는 낱말이 보이지 않게


class _NameFormatter(logging.Formatter):
    """줄에 쓰는 로거 이름을 DISPLAY_NAMES 로 바꾼다 (레코드는 바꾸지 않음)."""

    def format(self, record: logging.LogRecord) -> str:
        shown = DISPLAY_NAMES.get(record.name)
        if shown is None:
            return super().format(record)
        copy = logging.makeLogRecord(record.__dict__)
        copy.name = shown
        return super().format(copy)


LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


class _AccessNoQuery(logging.Filter):
    """uvicorn 접근 로그: (client, method, path, http_version, status) 의 path 에서 쿼리 문자열을 뺀다."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            record.args = (args[0], args[1], args[2].split("?", 1)[0], *args[3:])
        return _NoTraceback().filter(record)


def uvicorn_log_config(level: str = "INFO") -> dict:
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "filters": {
            "no_traceback": {"()": "server.incident._NoTraceback"},
            "access_no_query": {"()": "server.incident._AccessNoQuery"},
            "quiet_uvicorn": {"()": "server.incident._QuietUvicorn"},
        },
        "formatters": {
            "default": {"()": "server.incident._NameFormatter", "fmt": LOG_FORMAT},
        },
        "handlers": {
            "default": {"class": "logging.StreamHandler", "formatter": "default", "stream": "ext://sys.stderr",
                        "filters": ["no_traceback", "quiet_uvicorn"]},
            "access": {"class": "logging.StreamHandler", "formatter": "default", "stream": "ext://sys.stdout",
                       "filters": ["access_no_query"]},
        },
        "loggers": {
            "uvicorn": {"handlers": ["default"], "level": level, "propagate": False},
            "uvicorn.error": {"handlers": ["default"], "level": level, "propagate": False},
            "uvicorn.access": {"handlers": ["access"], "level": level, "propagate": False},
            "server": {"handlers": ["default"], "level": level, "propagate": False},
            "store": {"handlers": ["default"], "level": level, "propagate": False},
        },
        "root": {"handlers": ["default"], "level": "WARNING"},
    }


def log_level_number(name: str) -> int:
    """F9: --log-level 의 이름 (debug, info, warning, error) → logging 수준."""
    return {"debug": logging.DEBUG, "info": logging.INFO, "warning": logging.WARNING,
            "error": logging.ERROR}[name]


def install_worker_logging(level: int = logging.INFO) -> None:
    """워커 프로세스 로깅: stderr 하나, 모든 레코드에서 예외 정보를 지운다."""
    handler = logging.StreamHandler()
    handler.setFormatter(_NameFormatter(LOG_FORMAT))
    handler.addFilter(_NoTraceback())
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    root.addHandler(handler)
    root.setLevel(level)
