"""분석 워커 감독 (F9): ``python -m server --with-worker`` 가 워커를 이 서버의 하위 프로세스로 띄우고 지킨다.

서비스 관리 프로그램은 서비스마다 시작 명령 하나만 두고, 그 프로세스(와 하위 트리)를 숨긴 채 띄웠다가 PID 트리째
끝낸다. 그래서 서버 하나가 워커를 맡는다.

- 시작: ``<지금 파이썬> -m server.worker --supervised --log-level <수준>`` — 같은 환경 변수(``.env`` 에서 읽은 값
  포함), 같은 작업 폴더. stdout·stderr 는 서버의 것을 물려받는다 (관리 프로그램이 한 로그로 모음). 서버가 묶은
  소켓은 물려주지 않는다 (``close_fds``; 서버가 죽은 뒤 워커가 포트를 쥐고 있으면 관리 프로그램이 "실행 중" 으로 봄).
- 부모가 사라지면 워커도 끝난다: 워커의 stdin 은 서버가 쥔 파이프다. 서버가 어떻게 끝나든 (정상 종료, Ctrl+C,
  강제 종료 SIGKILL, Windows ``taskkill /T``) 파이프가 닫히고, 워커(``--supervised``)는 stdin 의 EOF 를 보고 끝난다
  (server.worker). 정상 종료 때는 서버가 먼저 파이프를 닫고 ``STOP_GRACE_S`` 초 기다린 뒤 terminate → kill.
- Ctrl+C: 감독받는 워커는 SIGINT 를 무시한다 (서버만 Ctrl+C 를 받아 워커를 끝낸다; 워커가 먼저 끝나 다시 띄우는 일이
  없게). Windows 에서는 새 프로세스 그룹으로 띄워 콘솔 Ctrl+C 가 워커에 가지 않게 하고, 서버에 콘솔이 없으면
  (숨긴 시작) 워커에도 창을 만들지 않는다 (``CREATE_NO_WINDOW``).
- 다시 시작: 워커가 끝나면 (감독을 멈추는 중이 아니면) 1, 2, 4, 8, 16 … 초 (최대 60초) 뒤 다시 띄운다. 10분 안에
  다시 시작이 5번을 넘으면 더 하지 않고 오류 한 줄을 로그에 쓰며, 상태는 ``"down"`` 이 된다 (``GET /health`` 의
  ``worker``). 워커가 오래(``STABLE_S``) 살아 있었으면 대기 시간을 처음으로 되돌린다.
- 상태: ``"up"`` = 워커 프로세스가 살아 있음, ``"down"`` = 아님 (다시 띄우기를 기다리는 중이거나 포기함).
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable

log = logging.getLogger("server.supervisor")

MAX_RESTARTS = 5
RESTART_WINDOW_S = 600.0
BACKOFF_START_S = 1.0
BACKOFF_MAX_S = 60.0
STABLE_S = 60.0
STOP_GRACE_S = 10.0
KILL_GRACE_S = 5.0
GAVE_UP_MESSAGE = ("분석 워커가 10분 안에 %d번 넘게 멈춰 더 다시 시작하지 않음 — 분석이 실행되지 않습니다. "
                   "서버를 다시 시작하세요 (DB·키 저장소 설정과 위 로그를 확인)")


def worker_command(log_level: str, python: str | None = None) -> list[str]:
    return [python or sys.executable, "-m", "server.worker", "--supervised", "--log-level", log_level]


def _popen_kwargs() -> dict:
    kwargs: dict = {"stdin": subprocess.PIPE, "close_fds": True, "cwd": os.getcwd(), "env": dict(os.environ)}
    if sys.platform == "win32":  # pragma: no cover - Windows 전용 (이 환경에서 시험하지 못함)
        flags = subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            import ctypes

            if not ctypes.windll.kernel32.GetConsoleWindow():  # 숨긴 시작: 워커에도 창을 만들지 않는다
                flags |= subprocess.CREATE_NO_WINDOW
        except (AttributeError, OSError):
            flags |= subprocess.CREATE_NO_WINDOW
        kwargs["creationflags"] = flags
    return kwargs


class WorkerSupervisor:
    """워커 하위 프로세스 하나를 띄우고, 죽으면 (제한 안에서) 다시 띄우고, 멈출 때 끝낸다."""

    def __init__(self, command: list[str], *, popen: Callable = subprocess.Popen,
                 clock: Callable[[], float] = time.monotonic, max_restarts: int = MAX_RESTARTS,
                 window_s: float = RESTART_WINDOW_S, backoff_start_s: float = BACKOFF_START_S,
                 backoff_max_s: float = BACKOFF_MAX_S, stable_s: float = STABLE_S,
                 stop_grace_s: float = STOP_GRACE_S, popen_kwargs: dict | None = None) -> None:
        self.command = list(command)
        self._popen = popen
        self._clock = clock
        self.max_restarts = max_restarts
        self.window_s = window_s
        self.backoff_start_s = backoff_start_s
        self.backoff_max_s = backoff_max_s
        self.stable_s = stable_s
        self.stop_grace_s = stop_grace_s
        self._popen_kwargs = popen_kwargs
        self._proc = None
        self._restarts: deque[float] = deque()
        self._gave_up = False
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    # ---- 상태 ----
    def status(self) -> str:
        """"up" | "down" (GET /health 의 worker)."""
        with self._lock:
            proc = self._proc
        return "up" if proc is not None and proc.poll() is None and not self._gave_up else "down"

    @property
    def gave_up(self) -> bool:
        return self._gave_up

    @property
    def pid(self) -> int | None:
        with self._lock:
            return None if self._proc is None else self._proc.pid

    # ---- 시작·감시 ----
    def start(self) -> None:
        self._spawn()
        self._thread = threading.Thread(target=self._watch, name="worker-supervisor", daemon=True)
        self._thread.start()

    def _spawn(self) -> None:
        kwargs = self._popen_kwargs if self._popen_kwargs is not None else _popen_kwargs()
        try:
            proc = self._popen(self.command, **kwargs)
        except OSError as exc:
            log.error("분석 워커를 시작하지 못함 (%s)", type(exc).__name__)
            proc = None
        with self._lock:
            self._proc = proc
        self._started_at = self._clock()

    def _watch(self) -> None:
        backoff = self.backoff_start_s
        while not self._stop.is_set():
            with self._lock:
                proc = self._proc
            if proc is not None:
                while proc.poll() is None:
                    if self._stop.wait(0.2):
                        return
                code = proc.returncode
                if self._stop.is_set():
                    return
                lived = self._clock() - self._started_at
                if lived >= self.stable_s:
                    backoff = self.backoff_start_s
                log.warning("분석 워커가 끝남 (종료 코드 %s)", code)
            if self._stop.is_set():
                return
            now = self._clock()
            while self._restarts and now - self._restarts[0] > self.window_s:
                self._restarts.popleft()
            if len(self._restarts) >= self.max_restarts:
                self._gave_up = True
                log.error(GAVE_UP_MESSAGE, self.max_restarts)
                return
            if self._stop.wait(backoff):
                return
            backoff = min(backoff * 2, self.backoff_max_s)
            self._restarts.append(self._clock())
            log.warning("분석 워커를 다시 시작함 (10분 안에 %d번째)", len(self._restarts))
            self._spawn()

    # ---- 멈춤 ----
    def stop(self) -> None:
        """감시를 멈추고 워커를 끝낸다: stdin 을 닫아 (워커가 지금 작업 뒤 끝남) stop_grace_s 기다리고, 그래도 살아
        있으면 terminate, 다시 KILL_GRACE_S 뒤 kill."""
        self._stop.set()
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                if proc.stdin is not None:
                    proc.stdin.close()
            except OSError:
                pass
            if not _wait(proc, self.stop_grace_s):
                try:
                    proc.terminate()
                except OSError:
                    pass
                if not _wait(proc, KILL_GRACE_S):
                    try:
                        proc.kill()
                    except OSError:
                        pass
                    _wait(proc, KILL_GRACE_S)
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=5)


def kill_now(sup) -> None:
    """T-54 (N10): 강제 종료 직전에 워커를 바로 죽인다 (고아 프로세스를 남기지 않게)."""
    sup._stop.set()
    with sup._lock:
        proc = sup._proc
    if proc is not None and proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass
        _wait(proc, 2.0)


def _wait(proc, timeout: float) -> bool:
    try:
        proc.wait(timeout=timeout)
        return True
    except subprocess.TimeoutExpired:
        return False
