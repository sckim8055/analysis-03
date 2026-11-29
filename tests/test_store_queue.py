"""작업 큐와 워커: claim 순서·배타성, heartbeat, 상태 전이 가드, 오래된 작업 되돌리기,
취소, 워커 두 개 + 작업 50개 정확히 한 번 실행, 핸들러 예외 후에도 워커 생존."""

from __future__ import annotations

import threading
import time
import uuid

import pytest
from store_fixtures import migrated_schema, pg_dsn, pg_schema, raw_conn, store  # noqa: F401

from store import IllegalTransition, InvalidArgument, JobCancelled, NotFound, Worker


def _wait_until(pred, timeout: float = 60.0, step: float = 0.02) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return
        time.sleep(step)
    raise AssertionError("시간 안에 조건이 만족되지 않음")


def test_enqueue_and_claim_oldest_first(store):
    p = store.create_project("p")
    jobs = [store.enqueue(p.id, "analysis", {"i": i}) for i in range(3)]
    assert all(j.status == "queued" and j.attempts == 0 and j.max_attempts == 2 for j in jobs)
    claimed = [store.claim("w1") for _ in range(3)]
    assert [c.id for c in claimed] == [j.id for j in jobs]
    assert all(c.status == "running" and c.locked_by == "w1" and c.heartbeat_at is not None for c in claimed)
    assert store.claim("w1") is None
    with pytest.raises(InvalidArgument):
        store.enqueue(p.id, "Bad Kind", {})
    with pytest.raises(NotFound):
        store.enqueue(uuid.uuid4(), "analysis", {})


def test_concurrent_claim_never_returns_same_job(store):
    p = store.create_project("p")
    n_jobs = 40
    for i in range(n_jobs):
        store.enqueue(p.id, "analysis", {"i": i})
    barrier = threading.Barrier(8)
    got: list[list[uuid.UUID]] = [[] for _ in range(8)]
    errors: list[BaseException] = []

    def claimer(k: int) -> None:
        try:
            barrier.wait()
            while True:
                job = store.claim(f"w{k}")
                if job is None:
                    return
                got[k].append(job.id)
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=claimer, args=(k,)) for k in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert errors == []
    all_ids = [j for ids in got for j in ids]
    assert len(all_ids) == n_jobs and len(set(all_ids)) == n_jobs
    assert all(j.status == "running" for j in store.list_jobs(p.id))


def test_heartbeat_and_guarded_transitions(store):
    p = store.create_project("p")
    job = store.enqueue(p.id, "analysis", {})
    # queued 작업은 finish/fail/heartbeat/ack_cancel 불가
    with pytest.raises(IllegalTransition):
        store.finish(job.id, "w1", {"r": 1})
    with pytest.raises(IllegalTransition):
        store.fail(job.id, "w1", {"type": "E", "message": "m"})
    with pytest.raises(IllegalTransition):
        store.ack_cancel(job.id, "w1")
    assert store.heartbeat(job.id, "w1", 0) is False

    claimed = store.claim("w1")
    assert store.heartbeat(job.id, "w1", 3, 10) is True
    j = store.get_job(job.id)
    assert (j.progress, j.total) == (3, 10)
    # 다른 워커는 소유자가 아님
    assert store.heartbeat(job.id, "w2", 4, 10) is False
    with pytest.raises(IllegalTransition):
        store.finish(claimed.id, "w2", {"r": 1})
    with pytest.raises(IllegalTransition):
        store.fail(claimed.id, "w2", {"type": "E", "message": "m"})
    done = store.finish(claimed.id, "w1", {"r": 1})
    assert done.status == "done" and done.result == {"r": 1} and done.finished_at is not None
    # 끝난 작업은 다시 바꿀 수 없음
    with pytest.raises(IllegalTransition):
        store.finish(claimed.id, "w1", {"r": 2})
    with pytest.raises(IllegalTransition):
        store.fail(claimed.id, "w1", {"type": "E", "message": "m"})
    with pytest.raises(IllegalTransition):
        store.request_cancel(claimed.id)
    assert store.heartbeat(claimed.id, "w1", 5) is False
    assert store.get_job(claimed.id).result == {"r": 1}
    with pytest.raises(NotFound):
        store.finish(uuid.uuid4(), "w1")


def test_fail_records_error(store):
    p = store.create_project("p")
    store.enqueue(p.id, "analysis", {})
    j = store.claim("w1")
    f = store.fail(j.id, "w1", {"type": "ValueError", "message": "x"})
    assert f.status == "failed" and f.error == {"message": "x", "type": "ValueError"}


def test_crash_requeued_once_then_failed(store):
    p = store.create_project("p")
    job = store.enqueue(p.id, "analysis", {}, max_attempts=2)
    first = store.claim("crashy")
    assert first.id == job.id
    time.sleep(0.05)
    assert store.requeue_stale(60) == []  # 아직 오래되지 않음
    changed = store.requeue_stale(0.01)
    assert [(c.id, c.status, c.attempts, c.locked_by) for c in changed] == [(job.id, "queued", 1, None)]
    # 소유권을 잃은 첫 워커는 기록할 수 없음
    assert store.heartbeat(job.id, "crashy", 1) is False
    with pytest.raises(IllegalTransition):
        store.finish(job.id, "crashy", {"late": True})
    second = store.claim("crashy2")
    assert second.id == job.id and second.attempts == 1
    time.sleep(0.05)
    changed = store.requeue_stale(0.01)
    assert [(c.status, c.attempts) for c in changed] == [("failed", 2)]
    final = store.get_job(job.id)
    assert final.status == "failed" and final.error["type"] == "StaleHeartbeat"
    assert final.finished_at is not None
    assert store.claim("w") is None
    assert store.requeue_stale(0) == []


def test_requeue_stale_does_not_touch_fresh_heartbeats(store):
    p = store.create_project("p")
    store.enqueue(p.id, "analysis", {})
    j = store.claim("w")
    time.sleep(0.05)
    assert store.heartbeat(j.id, "w", 1)
    assert store.requeue_stale(30) == []
    assert store.get_job(j.id).status == "running"


def test_cancel_queued_job(store):
    p = store.create_project("p")
    job = store.enqueue(p.id, "analysis", {})
    c = store.request_cancel(job.id)
    assert c.status == "cancelled" and c.cancel_requested and c.finished_at is not None
    assert store.claim("w") is None
    with pytest.raises(IllegalTransition):
        store.request_cancel(job.id)


def test_cancel_running_job_heartbeat_false(store):
    p = store.create_project("p")
    store.enqueue(p.id, "analysis", {})
    j = store.claim("w")
    r = store.request_cancel(j.id)
    assert r.status == "running" and r.cancel_requested
    assert store.heartbeat(j.id, "w", 1) is False
    with pytest.raises(IllegalTransition):
        store.ack_cancel(j.id, "other")
    a = store.ack_cancel(j.id, "w")
    assert a.status == "cancelled"


# -- 워커 ------------------------------------------------------------------------


def test_two_workers_fifty_jobs_each_runs_exactly_once(store):
    p = store.create_project("p")
    n = 50
    job_ids = [store.enqueue(p.id, "count", {"i": i}).id for i in range(n)]
    seen: list[int] = []
    lock = threading.Lock()

    def handler(payload, progress_cb):
        progress_cb(0, 1)
        time.sleep(0.002)
        with lock:
            seen.append(payload["i"])
        progress_cb(1, 1)
        return {"i": payload["i"]}

    stop = threading.Event()
    workers = [Worker(store, {"count": handler}, poll_interval=0.01, worker_id=f"w{k}") for k in range(2)]
    threads = [threading.Thread(target=w.run_forever, args=(stop,)) for w in workers]
    for t in threads:
        t.start()
    try:
        _wait_until(lambda: all(j.status == "done" for j in store.list_jobs(p.id)))
    finally:
        stop.set()
        for t in threads:
            t.join(30)
    assert sorted(seen) == list(range(n))
    jobs = {j.id: j for j in store.list_jobs(p.id)}
    assert set(jobs) == set(job_ids)
    for j in jobs.values():
        assert j.status == "done" and j.result == {"i": j.payload["i"]} and j.progress == 1 and j.total == 1
    owners = {j.locked_by for j in jobs.values()}
    assert owners <= {"w0", "w1"}


def test_handler_exception_fails_job_and_worker_survives(store):
    p = store.create_project("p")
    bad = store.enqueue(p.id, "boom", {"v": "RESPONDENT-VALUE"})
    good = store.enqueue(p.id, "ok", {})

    def boom(payload, cb):
        raise ValueError("계산 실패")

    w = Worker(store, {"boom": boom, "ok": lambda payload, cb: {"fine": True}})
    r1 = w.run_once()
    assert r1.id == bad.id and r1.status == "failed"
    assert r1.error == {"type": "ValueError", "message": "계산 실패"}
    assert "Traceback" not in str(r1.error)
    r2 = w.run_once()
    assert r2.id == good.id and r2.status == "done" and r2.result == {"fine": True}
    assert w.run_once() is None


def test_unknown_kind_and_non_dict_result(store):
    p = store.create_project("p")
    store.enqueue(p.id, "nohandler", {})
    store.enqueue(p.id, "weird", {})
    w = Worker(store, {"weird": lambda payload, cb: [1, 2]})
    assert w.run_once().error["type"] == "UnknownJobKind"
    assert w.run_once().error["type"] == "InvalidHandlerResult"


def test_handler_result_with_run_id_links_run(store):
    p = store.create_project("p")
    run, _ = store.get_or_create_run(p.id, "a" * 64, {"a": 1}, "0.1.0")
    store.enqueue(p.id, "analysis", {"run_id": str(run.id)})
    w = Worker(store, {"analysis": lambda payload, cb: {"run_id": payload["run_id"]}})
    done = w.run_once()
    assert done.status == "done" and done.run_id == run.id


def test_cancel_during_run(store):
    p = store.create_project("p")
    job = store.enqueue(p.id, "long", {})
    started = threading.Event()
    steps: list[int] = []

    def long_handler(payload, progress_cb):
        for i in range(2000):
            progress_cb(i, 2000)
            steps.append(i)
            started.set()
            time.sleep(0.005)
        return {"finished": True}

    w = Worker(store, {"long": long_handler})
    out: list = []
    t = threading.Thread(target=lambda: out.append(w.run_once()))
    t.start()
    assert started.wait(30)
    store.request_cancel(job.id)
    t.join(30)
    assert not t.is_alive()
    final = store.get_job(job.id)
    assert final.status == "cancelled" and final.result is None
    assert out[0].status == "cancelled"
    assert len(steps) < 2000


def test_progress_cb_raises_job_cancelled_when_ownership_lost(store):
    p = store.create_project("p")
    job = store.enqueue(p.id, "x", {})
    raised: list[bool] = []

    def handler(payload, progress_cb):
        # 다른 프로세스가 이 작업을 오래된 것으로 보고 되돌린 상황
        time.sleep(0.05)
        store.requeue_stale(0.01)
        try:
            progress_cb(1)
        except JobCancelled:
            raised.append(True)
            raise
        return {}

    w = Worker(store, {"x": handler})
    assert w.run_once() is None  # 소유권을 잃었으므로 기록하지 않음
    assert raised == [True]
    j = store.get_job(job.id)
    assert j.status == "queued" and j.attempts == 1


def test_run_forever_survives_store_errors(store):
    calls: list[int] = []

    class Flaky:
        def __init__(self, real):
            self.real = real

        def claim(self, worker_id):
            calls.append(1)
            if len(calls) < 3:
                raise RuntimeError("일시 오류")
            return None

    stop = threading.Event()
    w = Worker(Flaky(store), {}, poll_interval=0.01)
    t = threading.Thread(target=w.run_forever, args=(stop,))
    t.start()
    _wait_until(lambda: len(calls) >= 5, timeout=10)
    stop.set()
    t.join(10)
    assert not t.is_alive()
