"""작업 큐 워커 (프로세스 안에서 핸들러 실행).

- 핸들러: ``handler(payload, progress_cb) -> dict``. ``progress_cb(progress, total=None)``
  는 heartbeat 를 보내고, 작업이 취소되었거나 소유권을 잃었으면 JobCancelled 를 던진다.
- 핸들러가 dict 를 돌려주면 작업을 done 으로 바꾸고 그 dict 를 job.result 에 넣는다.
  dict 에 "run_id" 키가 있으면 job.run_id 에도 넣는다.
- 핸들러 예외 → fail({"type": 예외 형식 이름, "message": 메시지}). traceback 은 넣지 않는다.
  워커는 계속 돈다. T-43: ``error_formatter(exc) -> dict`` 를 주면 그 dict 를 기록한다 (서버는 예상하지 못한
  예외의 메시지 대신 사고 번호만 남긴다). 로그에는 예외 형식만 쓴다.
- ``kinds`` (T-43): 주면 그 종류의 작업만 가져온다.
- ``python -m store.worker`` 진입점은 이 티켓 범위가 아니다 (핸들러는 뒤에 붙는다).
"""

from __future__ import annotations

import logging
import os
import threading
import uuid
from collections.abc import Callable
from typing import Any

from store.errors import IllegalTransition, JobCancelled, NotFound, StoreError
from store.models import Job
from store.repository import Store

log = logging.getLogger("store.worker")

ProgressCb = Callable[..., None]
Handler = Callable[[Any, ProgressCb], dict]

_MAX_MESSAGE_LEN = 2000


def _error_of(exc: BaseException) -> dict[str, str]:
    """예외 형식과 메시지만 (traceback 없음). 메시지는 길이를 자른다."""
    message = str(exc)
    if len(message) > _MAX_MESSAGE_LEN:
        message = message[:_MAX_MESSAGE_LEN] + "…"
    return {"type": type(exc).__name__, "message": message}


class Worker:
    def __init__(
        self,
        store: Store,
        handlers: dict[str, Handler],
        poll_interval: float = 0.5,
        worker_id: str | None = None,
        *,
        error_formatter: Callable[[BaseException], dict] | None = None,
        kinds: tuple[str, ...] | None = None,
    ) -> None:
        if not isinstance(handlers, dict):
            raise TypeError("handlers 는 dict[kind, callable] 이어야 함")
        self.store = store
        self.handlers = dict(handlers)
        self.poll_interval = poll_interval
        self.worker_id = worker_id or f"worker-{os.getpid()}-{uuid.uuid4().hex[:12]}"
        self.error_formatter = error_formatter or _error_of
        self.kinds = None if kinds is None else tuple(kinds)

    def _progress_cb(self, job: Job) -> ProgressCb:
        def progress_cb(progress: int, total: int | None = None) -> None:
            if not self.store.heartbeat(job.id, self.worker_id, progress, total):
                raise JobCancelled(f"작업 {job.id} 취소 또는 소유권 잃음")

        return progress_cb

    def run_once(self) -> Job | None:
        """작업 하나를 가져와 실행하고 마지막 상태를 반환한다. 대기 작업이 없으면 None."""
        job = self.store.claim(self.worker_id) if self.kinds is None else self.store.claim(self.worker_id, self.kinds)
        if job is None:
            return None
        handler = self.handlers.get(job.kind)
        try:
            if handler is None:
                return self.store.fail(
                    job.id, self.worker_id,
                    {"type": "UnknownJobKind", "message": f"핸들러 없는 작업 종류: {job.kind}"},
                )
            try:
                outcome = handler(job.payload, self._progress_cb(job))
            except JobCancelled:
                return self._cancelled(job)
            except Exception as exc:  # 핸들러 오류: 형식(과 formatter 가 허락한 것)만 기록하고 계속
                error = self.error_formatter(exc)
                log.info("작업 %s 실패: %s", job.id, type(exc).__name__)
                return self.store.fail(job.id, self.worker_id, error)
            if not isinstance(outcome, dict):
                return self.store.fail(
                    job.id, self.worker_id,
                    {"type": "InvalidHandlerResult", "message": "핸들러가 dict 를 반환하지 않음"},
                )
            run_id = outcome.get("run_id")
            try:
                return self.store.finish(job.id, self.worker_id, result=outcome, run_id=run_id)
            except StoreError as exc:
                if isinstance(exc, (IllegalTransition, NotFound)):
                    raise
                # 결과를 저장할 수 없음 (크기 초과, 직렬화 불가 등) → 실패로 기록
                return self.store.fail(job.id, self.worker_id, _error_of(exc))
        except (IllegalTransition, NotFound):
            # 실행 도중 소유권을 잃음 (requeue_stale, 프로젝트 삭제 등). 결과는 버린다.
            log.warning("작업 %s: 소유권을 잃어 결과를 기록하지 않음", job.id)
            return None

    def _cancelled(self, job: Job) -> Job | None:
        try:
            return self.store.ack_cancel(job.id, self.worker_id)
        except (IllegalTransition, NotFound):
            log.warning("작업 %s: 소유권을 잃음 (취소 확인 기록 안 함)", job.id)
            return None

    def run_forever(self, stop_event: threading.Event) -> None:
        """stop_event 가 켜질 때까지 작업을 처리한다. 저장소 오류가 나도 멈추지 않는다."""
        while not stop_event.is_set():
            try:
                job = self.run_once()
            except Exception as exc:  # DB 일시 오류 등: 형식만 기록하고 잠시 뒤 다시
                log.warning("워커 %s 오류: %s", self.worker_id, type(exc).__name__)
                stop_event.wait(self.poll_interval)
                continue
            if job is None:
                stop_event.wait(self.poll_interval)
