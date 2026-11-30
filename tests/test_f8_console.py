"""F8 (b): 서버·워커 콘솔 출력이 오류처럼 보이지 않는지 — 실제 하위 프로세스(``python -m server``,
``python -m server.worker``)의 stdout·stderr 를 모아 시작 → SIGINT(Ctrl+C) 로 끝낸다.

- 깨끗한 시작·끝에는 "error"(대소문자 무시)도 "Traceback" 도 없고, 한국어 시작·끝 안내가 있으며 종료 코드 0.
- 워커는 작업마다 시작·끝 한 줄 (종류 + 짧은 id + 걸린 시간; 자료 값 없음).
- 로그 형식 단위 시험: uvicorn 정보 줄은 숨기고 경고는 "uvicorn" 이름으로 보인다.
DB 는 ``ANALYSIS03_TEST_DSN`` 의 서버에 테스트마다 새 스키마 (없으면 건너뜀). 키 저장소는 tmp_path 의 file: 저장소.
SIGINT 를 보내므로 POSIX 에서만 돈다 (Windows CI 에서는 건너뜀).
"""

from __future__ import annotations

import io
import logging
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
from types import SimpleNamespace

import pytest
from store_fixtures import migrated_schema, pg_dsn, pg_schema  # noqa: F401

from server.incident import uvicorn_log_config

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="SIGINT 로 끝내는 시험은 POSIX 에서만")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _env(dsn: str, schema: str, keystore_dir, port: int | None = None) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANALYSIS03_")}
    env.update({
        "ANALYSIS03_DSN": f"{dsn} options='-c search_path={schema}'",
        "ANALYSIS03_KEYSTORE": f"file:{keystore_dir}",
        "PYTHONUNBUFFERED": "1",
        "PYTHONIOENCODING": "utf-8",
    })
    if port is not None:
        env["ANALYSIS03_PORT"] = str(port)
    return env


class _Proc:
    """하위 프로세스 하나: stdout·stderr 를 스레드로 모은다. ignore_sigint 이면 SIGINT 를 무시한 채 시작한다
    (셸의 백그라운드 작업처럼)."""

    def __init__(self, args: list[str], env: dict, cwd, ignore_sigint: bool = False) -> None:
        pre = (lambda: signal.signal(signal.SIGINT, signal.SIG_IGN)) if ignore_sigint else None
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=cwd,
                                     text=True, encoding="utf-8", preexec_fn=pre)
        self.out: list[str] = []
        self.err: list[str] = []
        self._threads = [threading.Thread(target=self._pump, args=(self.proc.stdout, self.out), daemon=True),
                         threading.Thread(target=self._pump, args=(self.proc.stderr, self.err), daemon=True)]
        for t in self._threads:
            t.start()

    @staticmethod
    def _pump(stream, sink) -> None:
        for line in stream:
            sink.append(line)

    def wait_for(self, text: str, timeout: float = 60.0) -> None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if any(text in line for line in self.out):
                return
            if self.proc.poll() is not None:
                break
            time.sleep(0.05)
        raise AssertionError(f"{text!r} 가 나오지 않음: {self.text()[-3000:]}")

    def interrupt(self, timeout: float = 60.0) -> int:
        self.proc.send_signal(signal.SIGINT)
        code = self.proc.wait(timeout=timeout)
        for t in self._threads:
            t.join(timeout=5)
        return code

    def kill(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=10)

    def text(self) -> str:
        return "".join(self.out) + "".join(self.err)


def _assert_calm(text: str) -> None:
    assert "error" not in text.lower(), text
    assert "Traceback" not in text and "KeyboardInterrupt" not in text, text


@posix_only
def test_server_start_and_ctrl_c_output(pg_dsn, migrated_schema, tmp_path):  # noqa: F811
    port = _free_port()
    keys = tmp_path / "keys"
    keys.mkdir()
    keys.chmod(0o700)
    p = _Proc([sys.executable, "-m", "server"], _env(pg_dsn, migrated_schema, keys, port), tmp_path)
    try:
        p.wait_for("서버가 시작되었습니다. 이 창은 닫지 마세요 (끝내려면 Ctrl+C).")
        import httpx

        for _ in range(100):  # 실제로 요청을 받는지 (접근 로그 한 줄도 "error" 없이)
            try:
                r = httpx.get(f"http://127.0.0.1:{port}/api/v1/health", headers={"Host": f"127.0.0.1:{port}"},
                              timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.1)
        assert r.status_code == 200
        code = p.interrupt()
    finally:
        p.kill()
    text = p.text()
    assert code == 0, text
    lines = [ln.strip() for ln in p.out if ln.strip()]
    i = next(k for k, ln in enumerate(lines) if ln.startswith("analysis-03: http://127.0.0.1:"))
    assert lines[i + 2] == "서버가 시작되었습니다. 이 창은 닫지 마세요 (끝내려면 Ctrl+C)."  # 주소 줄·안내 다음
    assert lines[-1] == "서버를 끝냈습니다."
    _assert_calm(text)
    for quiet in ("Started server process", "Waiting for application", "Uvicorn running", "Shutting down",
                  "Finished server process"):
        assert quiet not in text, text


@posix_only
def test_server_started_with_sigint_ignored_still_says_stopped(pg_dsn, migrated_schema, tmp_path):  # noqa: F811
    """셸 백그라운드처럼 SIGINT 를 무시한 채 시작해도 (uvicorn 이 KeyboardInterrupt 없이 돌아옴) 끝 안내 한 줄."""
    port = _free_port()
    keys = tmp_path / "keys"
    keys.mkdir()
    keys.chmod(0o700)
    p = _Proc([sys.executable, "-m", "server"], _env(pg_dsn, migrated_schema, keys, port), tmp_path,
              ignore_sigint=True)
    try:
        p.wait_for("서버가 시작되었습니다.")
        code = p.interrupt()
    finally:
        p.kill()
    text = p.text()
    assert code == 0, text
    assert [ln.strip() for ln in p.out if ln.strip()][-1] == "서버를 끝냈습니다."
    _assert_calm(text)


@posix_only
def test_worker_start_jobs_and_ctrl_c_output(pg_dsn, migrated_schema, tmp_path):  # noqa: F811
    keys = tmp_path / "keys"
    keys.mkdir()
    keys.chmod(0o700)
    env = _env(pg_dsn, migrated_schema, keys)
    p = _Proc([sys.executable, "-m", "server.worker"], env, tmp_path)
    try:
        p.wait_for("분석 워커가 시작되었습니다. 이 창은 닫지 마세요.")
        # 작업 하나: 처리기 없는 종류는 바로 실패로 기록되므로 자료 없이 시작·끝 줄을 볼 수 있다 → 대신 ingest 를
        # 없는 업로드로 넣으면 실패 (작업 실패 = "실패", 오류 낱말 없음)
        import store
        from store.keystore import keystore_from_setting

        st = store.Store(pg_dsn, keystore=keystore_from_setting(f"file:{keys}"), schema=migrated_schema)
        try:
            pid = st.create_project("F8 콘솔").id
            job = st.enqueue(pid, "ingest", {"upload_id": str(uuid.uuid4())})
            p.wait_for(f"작업 시작: 업로드 읽기 {str(job.id)[:8]}")
            p.wait_for(f": 업로드 읽기 {str(job.id)[:8]} (")
            assert st.get_job(job.id).status == "failed"
        finally:
            st.close()
        code = p.interrupt()
    finally:
        p.kill()
    text = p.text()
    assert code == 0, text
    lines = [ln.strip() for ln in p.out if ln.strip()]
    assert lines[0] == "분석 워커가 시작되었습니다. 이 창은 닫지 마세요."
    assert lines[-1] == "분석 워커를 끝냈습니다."
    done = [ln for ln in lines if f"업로드 읽기 {str(job.id)[:8]} (" in ln]
    assert len(done) == 1 and "작업 실패:" in done[0] and "초)" in done[0], lines
    assert "Traceback" not in text and "KeyboardInterrupt" not in text, text


@posix_only
def test_worker_idle_ctrl_c_is_one_clean_line(pg_dsn, migrated_schema, tmp_path):  # noqa: F811
    keys = tmp_path / "keys"
    keys.mkdir()
    keys.chmod(0o700)
    p = _Proc([sys.executable, "-m", "server.worker"], _env(pg_dsn, migrated_schema, keys), tmp_path)
    try:
        p.wait_for("분석 워커가 시작되었습니다. 이 창은 닫지 마세요.")
        code = p.interrupt()
    finally:
        p.kill()
    text = p.text()
    assert code == 0, text
    assert [ln.strip() for ln in p.out if ln.strip()] == ["분석 워커가 시작되었습니다. 이 창은 닫지 마세요.",
                                                         "분석 워커를 끝냈습니다."]
    _assert_calm(text)


def test_log_format_hides_uvicorn_info_and_renames_logger():
    import logging.config

    stream = io.StringIO()
    cfg = uvicorn_log_config()
    cfg["handlers"]["default"]["stream"] = stream
    cfg["handlers"]["default"].pop("class")
    cfg["handlers"]["default"]["()"] = lambda stream: logging.StreamHandler(stream)
    saved = {n: (logging.getLogger(n).handlers[:], logging.getLogger(n).level, logging.getLogger(n).propagate)
             for n in ("uvicorn", "uvicorn.error", "uvicorn.access", "server", "store", "")}
    try:
        logging.config.dictConfig(cfg)
        logging.getLogger("uvicorn.error").info("Started server process [%d]", 1)
        logging.getLogger("uvicorn.error").warning("Invalid HTTP request received.")
        logging.getLogger("server").error("처리하지 못한 예외 (api): ValueError, 사고 번호 abc")
    finally:
        for n, (handlers, level, propagate) in saved.items():
            lg = logging.getLogger(n)
            lg.handlers[:] = handlers
            lg.setLevel(level)
            lg.propagate = propagate
    text = stream.getvalue()
    assert "Started server process" not in text
    assert " WARNING uvicorn Invalid HTTP request received." in text and "uvicorn.error" not in text
    assert " ERROR server 처리하지 못한 예외" in text  # 진짜 오류는 그대로 보인다


def test_job_console_lines_have_kind_short_id_and_duration():
    from server.worker import JobConsole

    out = io.StringIO()
    clock = iter([10.0, 12.5, 20.0, 20.25])
    c = JobConsole(out=out, clock=lambda: next(clock))
    job = SimpleNamespace(id=uuid.UUID("12345678-0000-0000-0000-000000000000"), kind="analysis", status="done")
    c.started(job)
    c.finished(job)
    c.started(SimpleNamespace(id=job.id, kind="ingest"))
    c.finished(None)
    lines = [ln.split(" ", 1)[1] for ln in out.getvalue().splitlines()]
    assert lines == ["작업 시작: 분석 12345678", "작업 끝남: 분석 12345678 (2.5초)",
                     "작업 시작: 업로드 읽기 12345678", "작업 중단: 업로드 읽기 12345678 (0.2초, 결과를 기록하지 않음)"]
    logging.getLogger(__name__).debug("ok")
