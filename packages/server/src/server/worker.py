"""분석 워커 (별도 프로세스): ``python -m server.worker`` (DSN 은 환경 변수 ANALYSIS03_DSN, 키 저장소는
ANALYSIS03_KEYSTORE — 서버와 같은 키 저장소를 써야 한다; T-32).

작업 종류 ``analysis`` 의 처리기
1. payload ``{"run_id"}`` 의 분석 실행을 읽는다. 이미 끝난 실행이면 다시 계산하지 않는다.
2. 실행 요청에 기록된 표본 스냅숏을 읽고 (해시 검증; 변경 기록을 다시 적용해 해시 대조)
   분석 표본을 확정한다. 표본 해시가 실행의 sample_sha256 과 다르면 예외 (작업 실패).
3. runner.execute 를 표본, 점수, 분석, engine_options {"engine_version", "progress"} 로 부른다.
   progress 는 store 의 heartbeat 로 이어지며, 취소되면 JobCancelled 가 올라가 store.Worker 가
   취소를 기록한다.
4. 결과의 정규 바이트(statcore.serialize.to_bytes)를 ``store.finish_run`` 으로 기록한다. 정규 직렬화는
   셀을 정렬하므로, 엔진이 낸 표·행·열 순서(reporting.catalog.display_order)를 작업 결과(job.result)에
   함께 남긴다 (표 렌더링에만 쓰고 수는 언제나 저장된 결과에서 읽는다).
   엔진의 오류 결과(status "error")도 결과이므로 끝난 실행으로 저장한다 (작업 실패가 아님).
   예상하지 못한 예외는 store.Worker 가 작업 실패로 기록한다 (형식과 메시지만).
``run_worker`` 는 주기적으로 ``requeue_stale`` 도 부른다.

작업 종류 ``ingest`` 의 처리기 (T-43: 업로드 읽기는 API 프로세스가 아니라 워커에서)
- payload ``{"upload_id"}`` 의 암호화된 원본을 읽어 (server.data.ingest_upload) dataprep 리더로 원자료 스냅숏을
  만든다. 셀 예산·압축 해제 한도는 dataprep 이 검사한다. 작업 결과(암호화) = {upload_id, snapshot_id,
  snapshot_created, encoding, sheet}. dataprep 오류는 작업 실패로, error = {type, code, message, detail}
  (API 가 GET uploads/{id} 와 POST 의 기다림 응답에서 422 로 옮긴다).

실패 경로 (T-43): 예상하지 못한 예외는 메시지 없이 {type, message: "내부 오류 (사고 번호 …)", incident_id} 로
기록하고, 로그에는 형식과 사고 번호만 쓴다 (server.incident). ``main`` 의 로깅은 모든 레코드에서 예외 정보를 지운다.

콘솔 출력 (F8): 시작하면 ``STARTED_MESSAGE``, 작업마다 시작·끝 한 줄 (``JobConsole``: 작업 종류 + 작업 id 앞 8자 +
걸린 시간; 자료 값·변수 이름·파일 이름은 쓰지 않음). Ctrl+C 를 누르면 처리 중인 작업이 끝난 뒤 (작업 중이면 그렇다고
한 줄 알리고, 한 번 더 누르면 바로) traceback 없이 ``STOPPED_MESSAGE`` 한 줄로 끝난다 (종료 코드 0). 바로 끝내 기록되지
않은 작업은 다른 워커가 ``requeue_stale`` 로 다시 맡는다.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
import uuid

import runner
import store as store_pkg
from dataprep import DataprepError
from reporting.catalog import display_order
from statcore import serialize

from server.data import INGEST_JOB, confirmed_sample, ingest_upload, load_snapshot
from server.errors import ApiError
from server.incident import internal_message, log_incident

log = logging.getLogger("server.worker")

JOB_KIND = "analysis"
KINDS = (JOB_KIND, INGEST_JOB)
DEFAULT_STALE_TIMEOUT_S = 120.0
DEFAULT_REQUEUE_EVERY_S = 30.0
STARTED_MESSAGE = "분석 워커가 시작되었습니다. 이 창은 닫지 마세요."
STOPPED_MESSAGE = "분석 워커를 끝냈습니다."
STOP_PENDING_MESSAGE = "지금 작업이 끝나면 워커를 끝냅니다 (바로 끝내려면 Ctrl+C 를 한 번 더 누르세요)."
KIND_NAMES = {JOB_KIND: "분석", INGEST_JOB: "업로드 읽기"}
STATUS_NAMES = {"done": "끝남", "failed": "실패", "cancelled": "취소됨"}


class JobConsole:
    """작업 시작·끝을 한 줄씩 출력한다 (종류, 작업 id 앞 8자, 걸린 시간; 자료 값 없음)."""

    def __init__(self, out=None, clock=time.monotonic) -> None:
        self.out = out
        self.clock = clock
        self.current: tuple[str, str, float] | None = None  # (짧은 id, 종류 이름, 시작 시각)

    def _print(self, text: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        try:
            print(f"{stamp} {text}", file=self.out or sys.stdout, flush=True)
        except (OSError, ValueError):  # 출력 창이 닫힘: 작업은 계속
            pass

    def started(self, job) -> None:
        short = str(job.id)[:8]
        kind = KIND_NAMES.get(job.kind, "작업")
        self.current = (short, kind, self.clock())
        self._print(f"작업 시작: {kind} {short}")

    def finished(self, job) -> None:
        if self.current is None:
            return
        short, kind, t0 = self.current
        self.current = None
        seconds = max(0.0, self.clock() - t0)
        if job is None:
            self._print(f"작업 중단: {kind} {short} ({seconds:.1f}초, 결과를 기록하지 않음)")
            return
        status = STATUS_NAMES.get(job.status, job.status)
        self._print(f"작업 {status}: {kind} {short} ({seconds:.1f}초)")


class _ClaimReporter:
    """store 를 감싸 claim 한 작업을 JobConsole 에 알린다 (그 밖의 호출은 그대로 store 로)."""

    def __init__(self, st, console: JobConsole) -> None:
        self._st = st
        self._console = console

    def __getattr__(self, name):
        return getattr(self._st, name)

    def claim(self, *args, **kwargs):
        job = self._st.claim(*args, **kwargs)
        if job is not None:
            self._console.started(job)
        return job


class SampleMismatch(RuntimeError):
    """실행에 기록된 표본 해시와 스냅숏에서 다시 확정한 표본 해시가 다름."""


def make_handler(st):
    def handle_analysis(payload, progress_cb) -> dict:
        run_id = uuid.UUID(str(payload["run_id"]))
        run = st.get_run(run_id)
        if run.status != "pending":
            return {"run_id": str(run.id), "status": run.status, "skipped": True}
        req = run.request
        state = load_snapshot(st, run.project_id, uuid.UUID(req["sample_snapshot_id"]))
        sample = confirmed_sample(state)
        if sample.sample_hash != run.sample_sha256:
            raise SampleMismatch("표본 해시가 실행 기록과 다름")
        progress_cb(0, None)

        def progress(done: int, total: int) -> None:
            progress_cb(int(done), int(total))

        result = runner.execute(sample, req["scores"], req["analysis"],
                                engine_options={"engine_version": run.engine_version, "progress": progress})
        finished = st.finish_run(run.id, serialize.to_bytes(result))
        return {"run_id": str(finished.id), "status": finished.status, "result_status": result["status"],
                "display_order": display_order(result)}

    return handle_analysis


def make_ingest_handler(st):
    def handle_ingest(payload, progress_cb) -> dict:
        progress_cb(0, None)
        return ingest_upload(st, uuid.UUID(str(payload["upload_id"])))

    return handle_ingest


def error_formatter(exc: BaseException) -> dict:
    """작업 실패 기록 (T-43). 사용자에게 보이려고 만든 오류(dataprep·API)는 코드·메시지·상세를, 그 밖은 사고 번호만."""
    if isinstance(exc, DataprepError):
        return {"type": "DataprepError", "code": exc.code, "message": exc.message, "detail": exc.details}
    if isinstance(exc, ApiError):
        return {"type": "ApiError", "code": exc.code, "message": exc.message, "detail": exc.detail,
                "status": exc.status}
    incident = log_incident(exc, "worker")
    return {"type": type(exc).__name__, "message": internal_message(incident), "incident_id": incident}


def make_worker(st, *, poll_interval: float = 0.5, worker_id: str | None = None,
                kinds: tuple[str, ...] | None = None, console: JobConsole | None = None) -> store_pkg.Worker:
    """kinds 를 주면 그 종류의 작업만 처리한다 (예: ``("ingest",)``). console 을 주면 작업 시작을 알린다 (F8)."""
    handlers = {JOB_KIND: make_handler(st), INGEST_JOB: make_ingest_handler(st)}
    if kinds is not None:
        handlers = {k: v for k, v in handlers.items() if k in kinds}
    queue = st if console is None else _ClaimReporter(st, console)
    return store_pkg.Worker(queue, handlers, poll_interval=poll_interval, worker_id=worker_id,
                            error_formatter=error_formatter, kinds=kinds)


def run_worker(st, stop_event: threading.Event, *, poll_interval: float = 0.5,
               stale_timeout_s: float = DEFAULT_STALE_TIMEOUT_S,
               requeue_every_s: float = DEFAULT_REQUEUE_EVERY_S, kinds: tuple[str, ...] | None = None,
               console: JobConsole | None = None) -> None:
    """stop_event 가 켜질 때까지 작업을 처리하고, requeue_every_s 마다 오래된 작업을 되돌린다.
    console 을 주면 작업마다 시작·끝 한 줄을 출력한다 (F8)."""
    worker = make_worker(st, poll_interval=poll_interval, kinds=kinds, console=console)
    last_requeue = 0.0
    while not stop_event.is_set():
        now = time.monotonic()
        if now - last_requeue >= requeue_every_s:
            last_requeue = now
            try:
                moved = st.requeue_stale(stale_timeout_s)
                if moved:
                    log.info("오래된 작업 %d 개를 되돌림", len(moved))
            except store_pkg.StoreError as exc:
                log.warning("requeue_stale 오류: %s", type(exc).__name__)
        try:
            job = worker.run_once()
        except Exception as exc:  # 저장소 일시 오류 등: 형식만 기록하고 잠시 뒤 다시
            log.warning("워커 오류: %s", type(exc).__name__)
            if console is not None:
                console.finished(None)
            stop_event.wait(poll_interval)
            continue
        if console is not None:
            console.finished(job)
        if job is None:
            stop_event.wait(poll_interval)


def main() -> None:  # pragma: no cover - 프로세스 진입점
    """Ctrl+C 는 traceback 없이 한 줄 안내와 종료 코드 0 (시작 도중이나 두 번째 Ctrl+C 의 KeyboardInterrupt 도)."""
    try:
        _main()
    except KeyboardInterrupt:
        _say(STOPPED_MESSAGE)
        raise SystemExit(0) from None


def _say(text: str) -> None:
    try:
        print(text, flush=True)
    except (OSError, ValueError):
        pass


def _main() -> None:  # pragma: no cover - 프로세스 진입점
    import signal

    from server.incident import install_worker_logging

    install_worker_logging()  # T-43: 예외 정보(traceback)를 로그에 쓰지 않음
    from store.envfile import load_env_file

    load_env_file()  # 저장소 폴더의 .env (있을 때만; 셸에서 준 값이 우선)
    import os

    from server.__main__ import STARTUP_FAILED
    from server.settings import SettingsError, open_keystore
    from store.keystore import KEYSTORE_ENV, default_keystore_setting
    from store.setup import migrate_from_env

    try:  # 키 저장소를 쓸 수 없으면 시작하지 않는다 (T-32)
        keystore = open_keystore((os.environ.get(KEYSTORE_ENV) or "").strip() or default_keystore_setting())
    except SettingsError as exc:
        print(f"analysis-03 워커를 시작하지 않음: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(STARTUP_FAILED) from None
    try:
        migrate_from_env(keystore=keystore)
        st = store_pkg.Store.from_env(keystore=keystore)
    except (store_pkg.StoreConnectionError, store_pkg.StoreConfigError) as exc:
        print(f"analysis-03 워커를 시작하지 않음: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(STARTUP_FAILED) from None
    stop = threading.Event()
    console = JobConsole()

    def on_signal(signum, _frame):
        if stop.is_set() and signum == signal.SIGINT:
            raise KeyboardInterrupt  # 두 번째 Ctrl+C: 바로 끝냄 (main 이 한 줄로)
        stop.set()
        if console.current is not None:
            _say(STOP_PENDING_MESSAGE)

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, on_signal)
    _say(STARTED_MESSAGE)
    try:
        run_worker(st, stop, console=console)
    finally:
        st.close()
    _say(STOPPED_MESSAGE)


if __name__ == "__main__":  # pragma: no cover
    main()
