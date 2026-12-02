"""F9: 서비스 관리 프로그램에서 실행 — 한 명령(``python -m server --with-worker``), 로컬 접속 방식, 마이그레이션만.

- 로컬 접속 방식(``ANALYSIS03_ACCESS=local``)의 ``POST /session {"mode": "local"}``: 받는 조건과 거부 조건 하나하나
  (위조한 Origin, 교차 사이트 Sec-Fetch-Site, 틀린 Host, launch 방식), 예전 실행 코드 흐름은 그대로.
- ``/health`` 의 worker, ``/meta`` 의 access, 시작 출력 (local: 경고 한 줄 + 평범한 주소).
- 워커 감독(server.supervisor): 가짜 프로세스로 다시 시작·대기·포기(10분 안 5번)·멈춤.
- 실제 하위 프로세스: ``python -m server --with-worker`` 로 분석 작업 하나를 API 로 끝까지 돌리고, 서버를 SIGKILL 로
  죽인 뒤 워커 하위 프로세스도 사라졌는지 본다 (POSIX; Windows 의 PID 트리 종료·숨긴 시작·``.venv\\Scripts`` 경로는
  이 환경에서 시험하지 못함). ``python -m server.migrate`` 의 한 줄·종료 코드.
DB 는 ``ANALYSIS03_TEST_DSN`` 의 서버에 테스트마다 새 스키마 (없으면 건너뜀). 키 저장소는 tmp_path 의 file: 저장소.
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
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from store_fixtures import migrated_schema, pg_dsn, pg_schema, raw_conn, store  # noqa: F401

from server.app import create_app
from server.settings import Settings, SettingsError

ROOT = Path(__file__).resolve().parents[1]
S1_SAV = ROOT / "golden" / "synthetic" / "s1" / "syn_a.sav"
API = "/api/v1"
PORT = 8765
OWN = f"http://127.0.0.1:{PORT}"
LOCAL = {"mode": "local"}
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="SIGKILL·프로세스 확인은 POSIX 에서만")


def _client(access: str = "launch", st=None, **kw) -> TestClient:
    settings = Settings(token="t" * 40, port=PORT, web_dist=None, access=access)
    return TestClient(create_app(settings, st, **kw), base_url=OWN, raise_server_exceptions=False)


def _code(r) -> str:
    return r.json()["error"]["code"]


# ---- 설정 ----------------------------------------------------------------------------------------
def test_access_setting_default_env_and_invalid(monkeypatch):
    monkeypatch.delenv("ANALYSIS03_ACCESS", raising=False)
    monkeypatch.delenv("ANALYSIS03_TOKEN", raising=False)
    monkeypatch.delenv("ANALYSIS03_DEV", raising=False)
    assert Settings.from_env(keystore="file:/x").access == "launch"
    monkeypatch.setenv("ANALYSIS03_ACCESS", " Local ")
    assert Settings.from_env(keystore="file:/x").access == "local"
    monkeypatch.setenv("ANALYSIS03_ACCESS", "open")
    with pytest.raises(SettingsError, match="launch, local, accounts"):  # T-50: accounts 추가
        Settings.from_env(keystore="file:/x")
    with pytest.raises(SettingsError):
        Settings(token="t" * 40, access="LOCAL")


def test_env_file_access_alias_only_from_file(tmp_path, monkeypatch):
    from server.settings import load_env

    for name in ("ANALYSIS03_ACCESS", "ACCESS"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / ".env").write_text("# 설명\nACCESS=local\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text("[tool.uv.workspace]\nmembers=[]\n", encoding="utf-8")  # T-52: 루트만
    assert "ANALYSIS03_ACCESS" in load_env(tmp_path)
    assert os.environ["ANALYSIS03_ACCESS"] == "local"
    # 셸·관리 프로그램이 준 값이 우선
    monkeypatch.setenv("ANALYSIS03_ACCESS", "launch")
    assert "ANALYSIS03_ACCESS" not in load_env(tmp_path)
    assert os.environ["ANALYSIS03_ACCESS"] == "launch"
    # 컴퓨터 전체의 ACCESS 는 주워 쓰지 않는다 (파일에 적힌 값만)
    monkeypatch.delenv("ANALYSIS03_ACCESS")
    monkeypatch.setenv("ACCESS", "local")
    empty = tmp_path / "other"
    empty.mkdir()
    (empty / ".env").write_text("PORT=8765\n", encoding="utf-8")
    (empty / "pyproject.toml").write_text("[tool.uv.workspace]\nmembers=[]\n", encoding="utf-8")
    load_env(empty)
    assert "ANALYSIS03_ACCESS" not in os.environ


# ---- 로컬 접속: 받는 조건 ------------------------------------------------------------------------
@pytest.mark.parametrize("headers", [
    {"Origin": OWN},
    {"Origin": OWN, "Sec-Fetch-Site": "same-origin"},
    {"Origin": f"http://localhost:{PORT}", "Host": f"localhost:{PORT}"},
    {"Sec-Fetch-Site": "same-origin"},
    {"Sec-Fetch-Site": "none"},
])
def test_local_session_accepted(headers):
    with _client("local") as c:
        r = c.post(f"{API}/session", json=LOCAL, headers=headers)
        assert r.status_code == 200, r.text
        assert r.json() == {"token": "t" * 40, "token_type": "Bearer"}
        token = r.json()["token"]
        assert c.get(f"{API}/nope").status_code == 401
        assert c.get(f"{API}/nope", headers={"Authorization": f"Bearer {token}"}).status_code == 404


# ---- 로컬 접속: 거부 조건 ------------------------------------------------------------------------
@pytest.mark.parametrize("headers", [
    {"Origin": "http://evil.example"},  # 다른 사이트
    {"Origin": "http://127.0.0.1:9999"},  # 같은 PC 의 다른 포트 (다른 출처)
    {"Origin": f"https://127.0.0.1:{PORT}"},  # 다른 scheme
    {"Origin": "null"},  # 샌드박스·파일
    {"Origin": f"http://localhost:{PORT}"},  # Host 와 다른 출처 (Host 는 127.0.0.1)
    {"Origin": f"{OWN}.evil.example"},
    {"Origin": OWN, "Sec-Fetch-Site": "cross-site"},  # 위조한 Origin + 브라우저의 진짜 표시
    {"Origin": OWN, "Sec-Fetch-Site": "same-site"},
    {"Origin": OWN, "Sec-Fetch-Site": "none"},
    {"Sec-Fetch-Site": "cross-site"},
    {"Sec-Fetch-Site": "same-site"},
    {},  # Origin 도 Sec-Fetch-Site 도 없음
])
def test_local_session_rejected_403(headers):
    with _client("local") as c:
        r = c.post(f"{API}/session", json=LOCAL, headers=headers)
        assert r.status_code == 403 and _code(r) == "local_access_denied", (headers, r.text)
        assert "t" * 40 not in r.text


def test_local_session_wrong_host_and_content_type():
    with _client("local") as c:
        for host in ("evil.example", f"evil.example:{PORT}", f"127.0.0.1.nip.io:{PORT}", "127.0.0.1:9999"):
            r = c.post(f"{API}/session", json=LOCAL, headers={"Host": host, "Origin": f"http://{host}"})
            assert r.status_code == 400 and _code(r) == "invalid_host", host  # 재바인딩: Host 검사 (예전 그대로)
        r = c.post(f"{API}/session", data={"mode": "local"}, headers={"Origin": OWN})
        assert r.status_code == 415  # 양식 POST
        r = c.post(f"{API}/session", content=b'{"mode":"local"}',
                   headers={"Origin": OWN, "Content-Type": "multipart/form-data; boundary=x"})
        assert r.status_code in (403, 422) and "t" * 40 not in r.text
        r = c.post(f"{API}/session", content=b'{"mode":"local"}',
                   headers={"Origin": OWN, "Content-Type": "text/plain"})
        assert r.status_code == 415


def test_local_body_shape():
    with _client("local") as c:
        for body in ({"mode": "remote"}, {"mode": "local", "code": "x" * 43}, {}, {"mode": None},
                     {"mode": "local", "extra": 1}):
            r = c.post(f"{API}/session", json=body, headers={"Origin": OWN})
            assert r.status_code == 422, body


def test_launch_mode_rejects_local_body():
    with _client("launch") as c:
        for headers in ({"Origin": OWN}, {"Origin": OWN, "Sec-Fetch-Site": "same-origin"}, {}):
            r = c.post(f"{API}/session", json=LOCAL, headers=headers)
            assert r.status_code == 403 and _code(r) == "local_access_off"
            assert "t" * 40 not in r.text


@pytest.mark.parametrize("access", ["launch", "local"])
def test_launch_code_flow_unchanged(access):
    settings = Settings(token="t" * 40, port=PORT, web_dist=None, access=access)
    app = create_app(settings, None)
    code = app.state.launch_codes.issue()
    with TestClient(app, base_url=OWN) as c:
        assert c.get(f"{API}/nope").status_code == 401
        r = c.post(f"{API}/session", json={"code": code})
        assert r.status_code == 200 and r.json() == {"token": settings.token, "token_type": "Bearer"}
        again = c.post(f"{API}/session", json={"code": code})
        assert again.status_code == 401 and _code(again) == "invalid_launch_code"
        assert c.post(f"{API}/session", data={"code": code}).status_code == 415


# ---- health·meta·시작 출력 -----------------------------------------------------------------------
def test_health_worker_field():
    with _client() as c:
        assert c.get(f"{API}/health").json() == {"status": "ok", "version": c.get(f"{API}/health").json()["version"],
                                                 "worker": "external", "worker_seen_s": None}
    state = {"v": "up"}
    with _client(worker_status=lambda: state["v"]) as c:
        assert c.get(f"{API}/health").json()["worker"] == "up"
        state["v"] = "down"
        h = c.get(f"{API}/health")
        assert h.status_code == 200 and h.json()["worker"] == "down"  # 토큰 없이


@pytest.mark.parametrize("access", ["launch", "local"])
def test_meta_reports_access(store, access):  # noqa: F811
    settings = Settings(token="t" * 40, port=PORT, web_dist=None, access=access)
    with TestClient(create_app(settings, store), base_url=OWN) as c:
        r = c.get(f"{API}/meta", headers={"Authorization": f"Bearer {settings.token}"})
        assert r.status_code == 200 and r.json()["access"] == access


class _Out(io.StringIO):
    pass


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_serve_local_prints_warning_and_plain_url():
    from server.__main__ import LOCAL_WARNING, serve

    port = _free_port()
    settings = Settings(token="t" * 40, port=port, web_dist=None, access="local")
    app = create_app(settings, None)
    out, err = _Out(), _Out()
    assert serve(settings, app, run=lambda *a: None, out=out, err=err) == 0
    assert out.getvalue().splitlines() == [f"analysis-03: http://127.0.0.1:{port}/"]
    assert err.getvalue().splitlines() == [LOCAL_WARNING]
    assert "#launch=" not in out.getvalue() and app.state.launch_codes.pending() == 0
    assert settings.token not in out.getvalue() + err.getvalue()
    assert "다른 Windows 사용자" in LOCAL_WARNING and "혼자 쓰는 PC" in LOCAL_WARNING


def test_serve_starts_and_always_stops_supervisor():
    from server.__main__ import serve

    calls = []

    class Sup:
        def start(self):
            calls.append("start")

        def stop(self):
            calls.append("stop")

    port = _free_port()
    settings = Settings(token="t" * 40, port=port, web_dist=None)
    app = create_app(settings, None)

    def boom(*_a):
        calls.append("run")
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        serve(settings, app, run=boom, out=_Out(), err=_Out(), supervisor=Sup())
    assert calls == ["start", "run", "stop"]
    calls.clear()
    with socket.socket() as busy:  # 포트를 못 쓰면 워커를 띄우지 않는다
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        taken = Settings(token="t" * 40, port=busy.getsockname()[1], web_dist=None)
        assert serve(taken, create_app(taken, None), run=boom, out=_Out(), err=_Out(), supervisor=Sup()) == 2
    assert calls == []


def test_cli_args():
    from server.__main__ import parse_args
    from server.worker import parse_args as worker_args

    a = parse_args(["--with-worker", "--port", "8123", "--log-level", "warning"])
    assert (a.with_worker, a.port, a.log_level, a.migrate_only) == (True, 8123, "warning", False)
    a = parse_args([])
    assert (a.with_worker, a.port, a.log_level, a.migrate_only) == (False, None, "info", False)
    assert parse_args(["--migrate-only"]).migrate_only
    with pytest.raises(SystemExit):
        parse_args(["--log-level", "trace"])
    w = worker_args(["--supervised", "--log-level", "debug"])
    assert (w.supervised, w.log_level) == (True, "debug")
    assert worker_args([]).supervised is False


def test_port_flag_overrides_env(monkeypatch):
    monkeypatch.setenv("ANALYSIS03_PORT", "8111")
    assert Settings.from_env(keystore="file:/x", port=8222).port == 8222


# ---- 워커 감독 (가짜 프로세스) -------------------------------------------------------------------
class FakeProc:
    def __init__(self, n: int) -> None:
        self.pid = 1000 + n
        self.returncode = None
        self.stdin = io.BytesIO()
        self.terminated = False

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        end = time.monotonic() + (timeout or 0)
        while self.returncode is None:
            if time.monotonic() > end:
                raise subprocess.TimeoutExpired("w", timeout)
            time.sleep(0.01)
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def kill(self):
        self.returncode = -9


class FakePopen:
    def __init__(self, exit_on_stdin_close: bool = True) -> None:
        self.procs: list[FakeProc] = []
        self.exit_on_stdin_close = exit_on_stdin_close

    def __call__(self, cmd, **kw):
        assert kw == {"stdin": subprocess.PIPE}
        p = FakeProc(len(self.procs))
        if self.exit_on_stdin_close:
            orig = p.stdin.close

            def close():
                orig()
                p.returncode = 0

            p.stdin.close = close
        self.procs.append(p)
        return p


def _until(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def _sup(popen, **kw):
    from server.supervisor import WorkerSupervisor, worker_command

    cmd = worker_command("warning", python="py")
    assert cmd == ["py", "-m", "server.worker", "--supervised", "--log-level", "warning"]
    opts = dict(backoff_start_s=0.01, backoff_max_s=0.04, stop_grace_s=0.5, popen_kwargs={"stdin": subprocess.PIPE})
    opts.update(kw)
    return WorkerSupervisor(cmd, popen=popen, **opts)


def test_supervisor_restarts_dead_worker_and_stops_cleanly():
    popen = FakePopen()
    sup = _sup(popen)
    sup.start()
    assert sup.status() == "up" and len(popen.procs) == 1
    popen.procs[0].returncode = 1  # 워커가 죽음
    assert _until(lambda: len(popen.procs) == 2 and sup.status() == "up")
    sup.stop()
    assert popen.procs[1].stdin.closed and popen.procs[1].returncode == 0 and not popen.procs[1].terminated
    assert sup.status() == "down"
    time.sleep(0.1)
    assert len(popen.procs) == 2  # 멈춘 뒤에는 다시 띄우지 않음


def test_supervisor_gives_up_after_five_restarts_in_window(caplog):
    caplog.set_level(logging.WARNING, logger="server.supervisor")
    popen = FakePopen()
    sup = _sup(popen)
    sup.start()
    for i in range(6):
        assert _until(lambda i=i: len(popen.procs) == i + 1)
        popen.procs[i].returncode = 1
    assert _until(lambda: sup.gave_up)
    time.sleep(0.1)
    assert len(popen.procs) == 6  # 처음 + 다시 시작 5번
    assert sup.status() == "down"
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1 and "다시 시작하지 않음" in errors[0].getMessage()
    sup.stop()
    with TestClient(create_app(Settings(token="t" * 40, port=PORT, web_dist=None), None, worker_status=sup.status),
                    base_url=OWN) as c:
        assert c.get(f"{API}/health").json()["worker"] == "down"


def test_supervisor_window_forgets_old_restarts():
    from server.supervisor import WorkerSupervisor

    now = {"t": 0.0}
    popen = FakePopen()
    sup = WorkerSupervisor(["w"], popen=popen, clock=lambda: now["t"], backoff_start_s=0.01, backoff_max_s=0.01,
                           stop_grace_s=0.5, popen_kwargs={"stdin": subprocess.PIPE})
    sup.start()
    for i in range(12):  # 크래시 사이마다 3분 → 10분 창 안에는 언제나 5번 미만
        assert _until(lambda i=i: len(popen.procs) == i + 1)
        now["t"] += 180.0
        popen.procs[i].returncode = 1
    assert _until(lambda: len(popen.procs) == 13)
    assert not sup.gave_up
    sup.stop()


def test_supervisor_backoff_grows_and_resets():
    from server.supervisor import WorkerSupervisor

    waits = []
    popen = FakePopen()
    sup = WorkerSupervisor(["w"], popen=popen, backoff_start_s=1.0, backoff_max_s=4.0, max_restarts=100,
                           stable_s=1e9, popen_kwargs={"stdin": subprocess.PIPE})

    class Ev(threading.Event):
        def wait(self, timeout=None):
            if timeout is not None and timeout >= 1.0:
                waits.append(timeout)
                return self.is_set()
            return super().wait(min(timeout or 0.01, 0.01))

    sup._stop = Ev()
    sup.start()
    for i in range(5):
        assert _until(lambda i=i: len(popen.procs) == i + 1)
        popen.procs[i].returncode = 1
    assert _until(lambda: len(popen.procs) == 6)
    assert waits[:5] == [1.0, 2.0, 4.0, 4.0, 4.0]
    sup.stop()


def test_supervisor_terminates_worker_that_ignores_stdin_close():
    popen = FakePopen(exit_on_stdin_close=False)
    sup = _sup(popen, stop_grace_s=0.05)
    sup.start()
    sup.stop()
    assert popen.procs[0].terminated and popen.procs[0].returncode == -15


def test_watch_parent_stops_on_eof_and_exits_when_busy():
    from server.worker import watch_parent

    r, w = os.pipe()
    stop = threading.Event()
    exited = []
    t = watch_parent(os.fdopen(r, "rb"), stop, grace_s=0.2, exit_fn=exited.append, busy=lambda: True)
    time.sleep(0.05)
    assert not stop.is_set()
    os.close(w)  # 부모가 사라짐
    t.join(timeout=5)
    assert stop.is_set() and exited == [0]
    r2, w2 = os.pipe()
    stop2 = threading.Event()
    exited2 = []
    t2 = watch_parent(os.fdopen(r2, "rb"), stop2, grace_s=0.2, exit_fn=exited2.append, busy=lambda: False)
    os.close(w2)
    t2.join(timeout=5)
    assert stop2.is_set() and exited2 == []  # 할 일이 없으면 보통 종료 경로로


# ---- 실제 하위 프로세스 --------------------------------------------------------------------------
def _env(dsn: str, schema: str, keys, **extra) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANALYSIS03_")}
    env.update({"ANALYSIS03_DSN": f"{dsn} options='-c search_path={schema}'", "ANALYSIS03_KEYSTORE": f"file:{keys}",
                "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8", **extra})
    return env


def _keys(tmp_path):
    keys = tmp_path / "keys"
    keys.mkdir()
    keys.chmod(0o700)
    return keys


class _Proc:
    def __init__(self, args, env, cwd) -> None:
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=cwd,
                                     text=True, encoding="utf-8")
        self.lines: list[str] = []
        self._t = threading.Thread(target=self._pump, daemon=True)
        self._t.start()

    def _pump(self) -> None:
        for line in self.proc.stdout:
            self.lines.append(line)

    def text(self) -> str:
        return "".join(self.lines)

    def wait_for(self, text: str, timeout: float = 90.0) -> None:
        if not _until(lambda: any(text in ln for ln in self.lines) or self.proc.poll() is not None, timeout) \
                or not any(text in ln for ln in self.lines):
            raise AssertionError(f"{text!r} 가 나오지 않음: {self.text()[-3000:]}")

    def kill(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=10)
        self._t.join(timeout=5)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:  # 좀비(부모가 거두지 않음)는 끝난 것으로 본다
        with open(f"/proc/{pid}/stat", encoding="ascii") as fh:
            return fh.read().split(")", 1)[1].split()[0] != "Z"
    except OSError:
        return True


def _children(pid: int) -> list[int]:
    out = subprocess.run(["ps", "-o", "pid=", "--ppid", str(pid)], capture_output=True, text=True).stdout
    return [int(x) for x in out.split()]


def _one_analysis(c) -> str:
    """프로젝트 → syn_a.sav 업로드(워커의 ingest 작업) → 표본 확정 → 빈도분석 하나 → 끝날 때까지. 작업 id."""
    pid = c.post(f"{API}/projects", json={"name": "F9 합성"}).json()["id"]
    with S1_SAV.open("rb") as fh:  # 업로드 읽기(ingest)도 워커 작업
        up = c.post(f"{API}/projects/{pid}/uploads", params={"wait": 60},
                    files={"file": ("syn_a.sav", fh, "application/octet-stream")})
    assert up.status_code == 201, up.text
    sid = up.json()["snapshot"]["id"]
    conf = c.post(f"{API}/projects/{pid}/snapshots/{sid}/confirm-sample", json={})
    assert conf.status_code == 200, conf.text
    sub = c.post(f"{API}/projects/{pid}/analyses", json={
        "sample_snapshot_id": sid,
        "analysis": {"id": "f1", "request": {"type": "frequencies", "variables": ["xa1"]}}})  # 합성 5점 문항
    assert sub.status_code == 202, sub.text
    job_id = sub.json()["job_id"]
    assert _until(lambda: c.get(f"{API}/projects/{pid}/jobs/{job_id}").json()["status"]
                  in ("done", "failed", "cancelled"), 120)
    assert c.get(f"{API}/projects/{pid}/jobs/{job_id}").json()["status"] == "done"
    run = c.get(f"{API}/projects/{pid}/runs/{sub.json()['run_id']}").json()
    assert run["run"]["status"] == "done" and run["result"]["status"] == "ok"
    return job_id


@posix_only
def test_with_worker_runs_job_end_to_end_and_worker_dies_with_server(pg_dsn, migrated_schema, tmp_path):  # noqa: F811
    import httpx

    port = _free_port()
    env = _env(pg_dsn, migrated_schema, _keys(tmp_path), ANALYSIS03_ACCESS="local")
    p = _Proc([sys.executable, "-m", "server", "--with-worker", "--port", str(port)], env, tmp_path)
    base = f"http://127.0.0.1:{port}"
    try:
        p.wait_for("분석 워커가 시작되었습니다 (서버가 함께 관리).")
        p.wait_for("서버가 시작되었습니다.")
        server_pid = p.proc.pid
        workers = _children(server_pid)
        assert len(workers) == 1, p.text()
        worker_pid = workers[0]
        with httpx.Client(base_url=base, timeout=30) as c:
            assert c.get(f"{API}/health").json()["worker"] == "up"
            r = c.post(f"{API}/session", json=LOCAL, headers={"Origin": base})
            assert r.status_code == 200, r.text
            c.headers["Authorization"] = f"Bearer {r.json()['token']}"
            assert c.get(f"{API}/meta").json()["access"] == "local"
            job_id = _one_analysis(c)
        assert _alive(worker_pid)
        os.kill(server_pid, signal.SIGKILL)  # 관리 프로그램의 강제 종료 (POSIX 에서는 하위 트리를 죽이지 않음)
        p.proc.wait(timeout=10)
        assert _until(lambda: not _alive(worker_pid), 20), "서버가 죽은 뒤에도 워커가 살아 있음"
    finally:
        p.kill()
    text = p.text()
    assert "Traceback" not in text, text
    assert f"작업 끝남: 분석 {job_id[:8]}" in text, text
    with pytest.raises(OSError):  # 포트도 비었음 (워커가 소켓을 물려받지 않음)
        socket.create_connection(("127.0.0.1", port), timeout=1).close()


@posix_only
def test_with_worker_sigterm_and_restart(pg_dsn, migrated_schema, tmp_path):  # noqa: F811
    import httpx

    port = _free_port()
    p = _Proc([sys.executable, "-m", "server", "--with-worker", "--port", str(port), "--log-level", "info"],
              _env(pg_dsn, migrated_schema, _keys(tmp_path)), tmp_path)
    try:
        p.wait_for("분석 워커가 시작되었습니다 (서버가 함께 관리).")
        p.wait_for("서버가 시작되었습니다.")
        assert "#launch=" in p.text()  # launch 방식 (기본)
        first = _children(p.proc.pid)
        assert len(first) == 1
        os.kill(first[0], signal.SIGKILL)  # 워커만 죽음 → 서버가 다시 띄움
        seen: list[list[int]] = []

        def restarted() -> bool:
            kids = [k for k in _children(p.proc.pid) if _alive(k)]
            seen.append(kids)
            return len(kids) == 1 and kids != first

        assert _until(restarted, 30), p.text()
        second = seen[-1][0]
        assert _until(lambda: httpx.get(f"http://127.0.0.1:{port}{API}/health").json()["worker"] == "up", 30)
        p.proc.send_signal(signal.SIGTERM)  # 정상 종료: 워커도 함께
        assert p.proc.wait(timeout=60) == 0
        assert _until(lambda: not _alive(second), 20)
    finally:
        p.kill()
    text = p.text()
    assert "분석 워커를 다시 시작함" in text and "Traceback" not in text, text
    lines = [ln.strip() for ln in p.lines if ln.strip()]
    assert lines[-1] == "서버를 끝냈습니다." and "분석 워커를 끝냈습니다." in lines, lines


@posix_only
def test_log_level_warning_hides_info_lines(pg_dsn, migrated_schema, tmp_path):  # noqa: F811
    import httpx

    port = _free_port()
    p = _Proc([sys.executable, "-m", "server", "--with-worker", "--port", str(port), "--log-level", "warning"],
              _env(pg_dsn, migrated_schema, _keys(tmp_path)), tmp_path)
    try:
        p.wait_for("분석 워커가 시작되었습니다 (서버가 함께 관리).")
        p.wait_for("서버가 시작되었습니다.")
        assert httpx.get(f"http://127.0.0.1:{port}{API}/health").status_code == 200
        p.proc.send_signal(signal.SIGINT)  # Ctrl+C
        assert p.proc.wait(timeout=60) == 0
    finally:
        p.kill()
    text = p.text()
    assert "uvicorn.access" not in text and " INFO " not in text, text  # 접근 로그(정보) 없음
    assert "Traceback" not in text and "KeyboardInterrupt" not in text, text


@posix_only
def test_migrate_only_one_line(pg_dsn, pg_schema, tmp_path):  # noqa: F811
    env = _env(pg_dsn, pg_schema, _keys(tmp_path))
    for args in (["-m", "server.migrate"], ["-m", "server", "--migrate-only"]):
        r = subprocess.run([sys.executable, *args], env=env, cwd=tmp_path, capture_output=True, text=True,
                           encoding="utf-8", timeout=120)
        assert r.returncode == 0, r.stdout + r.stderr
        assert len(r.stdout.splitlines()) == 1 and r.stdout.startswith("analysis-03 마이그레이션 완료:")
        assert r.stderr == ""
    assert "이미 최신" in r.stdout
    bad = _env("host=127.0.0.1 port=1 user=x dbname=y connect_timeout=2", pg_schema, tmp_path / "keys")
    r = subprocess.run([sys.executable, "-m", "server.migrate"], env=bad, cwd=tmp_path, capture_output=True,
                       text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 2 and r.stdout == ""
    assert len(r.stderr.splitlines()) == 1 and r.stderr.startswith("analysis-03 마이그레이션 실패:")
    assert "port=1" not in r.stderr and "Traceback" not in r.stderr


# ---- 워커 생존 기록 (F9 보완: 서버와 워커를 따로 등록하는 배치) --------------------------------------
def test_store_worker_heartbeat(store, raw_conn):  # noqa: F811
    assert store.worker_seen_s() is None
    store.touch_worker()
    seen = store.worker_seen_s()
    assert seen is not None and 0.0 <= seen < 5.0
    store.touch_worker()  # 행 하나를 덮어씀
    assert raw_conn.execute("SELECT count(*) FROM worker_heartbeat").fetchone()[0] == 1
    raw_conn.execute("UPDATE worker_heartbeat SET seen_at = now() - interval '30 seconds'")
    assert 29.0 < store.worker_seen_s() < 40.0


def test_health_reports_worker_seen(store, raw_conn):  # noqa: F811
    with TestClient(create_app(Settings(token="t" * 40, port=PORT, web_dist=None), store), base_url=OWN) as c:
        h = c.get(f"{API}/health").json()
        assert h["worker"] == "external" and h["worker_seen_s"] is None
        store.touch_worker()
        h = c.get(f"{API}/health").json()  # 토큰 없이
        assert h["worker"] == "external" and 0.0 <= h["worker_seen_s"] < 5.0
        raw_conn.execute("UPDATE worker_heartbeat SET seen_at = now() - interval '20 seconds'")
        assert c.get(f"{API}/health").json()["worker_seen_s"] >= 20.0


def test_health_worker_seen_survives_store_error():
    import store as store_pkg

    class Broken:
        def worker_seen_s(self):
            raise store_pkg.StoreConnectionError("x")

        def set_storage_policy(self, policy):  # T-55: 시작할 때 저장 정책을 적는다 (여기서는 하는 일 없음)
            pass

    with TestClient(create_app(Settings(token="t" * 40, port=PORT, web_dist=None), Broken()), base_url=OWN) as c:
        h = c.get(f"{API}/health")
        assert h.status_code == 200 and h.json()["worker_seen_s"] is None


def test_heartbeat_thread_touches_until_stopped_and_survives_errors(caplog):
    from server.worker import start_heartbeat

    calls = []

    class St:
        def touch_worker(self):
            calls.append(1)
            if len(calls) == 2:
                raise RuntimeError("db hiccup")

    stop = threading.Event()
    t = start_heartbeat(St(), stop, every_s=0.02)
    assert _until(lambda: len(calls) >= 4)
    stop.set()
    t.join(timeout=5)
    assert not t.is_alive()
    n = len(calls)
    time.sleep(0.1)
    assert len(calls) == n
    assert any("워커 생존 기록 오류: RuntimeError" in r.getMessage() for r in caplog.records)


@posix_only
def test_separate_worker_service_survives_server_restart(pg_dsn, migrated_schema, tmp_path):  # noqa: F811
    """배치 A: 서버(``python -m server --port``)와 워커(``python -m server.worker``)를 따로. 서버를 죽이고 다시 띄워도
    워커는 계속 돌고, 서버는 워커가 있든 없든 동작한다 (health: external + worker_seen_s)."""
    import httpx

    keys = _keys(tmp_path)
    env = _env(pg_dsn, migrated_schema, keys, ANALYSIS03_ACCESS="local")
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    srv_args = [sys.executable, "-m", "server", "--port", str(port)]
    srv = _Proc(srv_args, env, tmp_path)
    wrk = None
    try:
        srv.wait_for("서버가 시작되었습니다.")
        assert _children(srv.proc.pid) == []  # 워커를 띄우지 않음
        h = httpx.get(f"{base}{API}/health").json()
        assert h["worker"] == "external" and h["worker_seen_s"] is None  # 워커 없이도 서버는 동작
        wrk = _Proc([sys.executable, "-m", "server.worker", "--log-level", "info"], env, tmp_path)
        wrk.wait_for("분석 워커가 시작되었습니다.")
        assert _until(lambda: (httpx.get(f"{base}{API}/health").json()["worker_seen_s"] or 99) < 10, 30)
        srv.proc.kill()  # 서버만 다시 시작
        srv.proc.wait(timeout=10)
        srv.kill()
        srv = _Proc(srv_args, env, tmp_path)
        srv.wait_for("서버가 시작되었습니다.")
        assert wrk.proc.poll() is None
        with httpx.Client(base_url=base, timeout=30) as c:
            r = c.post(f"{API}/session", json=LOCAL, headers={"Origin": base})
            c.headers["Authorization"] = f"Bearer {r.json()['token']}"
            job_id = _one_analysis(c)
            assert c.get(f"{API}/health").json()["worker_seen_s"] < 10
        wrk.proc.send_signal(signal.SIGTERM)  # 관리 프로그램의 정상 종료 요청
        assert wrk.proc.wait(timeout=30) == 0
        time.sleep(1.5)
        assert httpx.get(f"{base}{API}/health").json()["worker_seen_s"] >= 1.0  # 더는 기록하지 않음
    finally:
        srv.kill()
        if wrk is not None:
            wrk.kill()
    out = wrk.text()
    lines = [ln.strip() for ln in wrk.lines if ln.strip()]
    assert lines[0] == "분석 워커가 시작되었습니다. 이 창은 닫지 마세요." and lines[-1] == "분석 워커를 끝냈습니다."
    assert any(f"작업 시작: 분석 {job_id[:8]}" in ln for ln in lines), out
    assert any(f"작업 끝남: 분석 {job_id[:8]}" in ln for ln in lines), out
    assert "Traceback" not in out + srv.text()
