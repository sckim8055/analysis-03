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
"""

from __future__ import annotations

import logging
import sys
import threading
import time
import uuid

import runner
import store as store_pkg
from reporting.catalog import display_order
from statcore import serialize

from server.data import confirmed_sample, load_snapshot

log = logging.getLogger("server.worker")

JOB_KIND = "analysis"
DEFAULT_STALE_TIMEOUT_S = 120.0
DEFAULT_REQUEUE_EVERY_S = 30.0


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


def make_worker(st, *, poll_interval: float = 0.5, worker_id: str | None = None) -> store_pkg.Worker:
    return store_pkg.Worker(st, {JOB_KIND: make_handler(st)}, poll_interval=poll_interval, worker_id=worker_id)


def run_worker(st, stop_event: threading.Event, *, poll_interval: float = 0.5,
               stale_timeout_s: float = DEFAULT_STALE_TIMEOUT_S,
               requeue_every_s: float = DEFAULT_REQUEUE_EVERY_S) -> None:
    """stop_event 가 켜질 때까지 작업을 처리하고, requeue_every_s 마다 오래된 작업을 되돌린다."""
    worker = make_worker(st, poll_interval=poll_interval)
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
            stop_event.wait(poll_interval)
            continue
        if job is None:
            stop_event.wait(poll_interval)


def main() -> None:  # pragma: no cover - 프로세스 진입점
    import signal

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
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
    migrate_from_env(keystore=keystore)
    st = store_pkg.Store.from_env(keystore=keystore)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    try:
        run_worker(st, stop)
    finally:
        st.close()


if __name__ == "__main__":  # pragma: no cover
    main()
