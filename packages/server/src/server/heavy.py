"""무거운 동기 끝점을 하위 프로세스 묶음에서 실행한다 (T-53; 계정 모드).

왜: T-52 는 무거운 끝점(server.middleware.HEAVY_ROUTES)에 응답 시간 한도를 두었지만, 스레드에서 도는 계산은 강제로 끝낼
수 없어 시간을 넘긴 계산이 자리를 계속 차지했다 (두 계정이 모두를 굶길 수 있었음). 이제 그 계산은 미리 띄운 하위
프로세스(``HeavyPool``; 크기 = HEAVY_GLOBAL) 가운데 하나에서 돈다. 시간 한도(HEAVY_TIMEOUT_S)를 넘으면 그 프로세스를
**죽여** 자리를 바로 돌려주고 새 프로세스를 띄운다.

- 워커(server.worker.IsolatedWorker)와 같은 방식: ``multiprocessing`` spawn (Windows 와 같음), 하위 프로세스는 자기
  저장소 연결을 연다 (``store_factory``; 실제 실행은 server.worker.env_store_factory = 같은 DSN·키 저장소 환경 변수).
- 하위 프로세스는 프로젝트 API 라우터만 가진 FastAPI 앱(server.app.build_heavy_app; 보안 미들웨어 없음)을 만들고, 부모가
  보낸 요청 (메서드, 경로, 쿼리, 머리글, 다 읽은 본문, 로그인 정보 Principal, 클라이언트 주소) 을 그 앱에 넣어 응답
  (상태, 머리글, 본문) 을 돌려준다. 로그인·소유자 검사(project_guard)는 하위 프로세스에서도 같은 코드가 한다.
- 메모리: POSIX 에서는 하위 프로세스에 ``RLIMIT_AS`` = HEAVY_MEMORY_MB (기본 3072 MiB; 가상 주소 공간이므로 실제
  메모리보다 크게 잡는다 — 라이브러리를 읽은 뒤 약 0.35 GiB). 넘으면 그 요청은 MemoryError → 500 (사고 번호) 이고 다음
  요청은 같은 프로세스가 받는다. Windows 에는 이 상한을 걸지 않는다 (Job Object 는 쓰지 않음 — docs/accounts.md).
  BLAS 스레드는 하나 (OPENBLAS_NUM_THREADS 등 = 1).
- 하위 프로세스가 죽으면 (메모리 부족 등) 그 요청은 503 ``heavy_crashed`` 이고 새 프로세스를 띄운다.
- 시험은 ``app_factory`` (모듈 수준 함수 — spawn 이 이름으로 불러옴) 로 느린 끝점 등을 넣는다.
"""

from __future__ import annotations

import asyncio
import logging
import multiprocessing
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

log = logging.getLogger("server.heavy")

SPAWN_READY_S = 120.0  # 새 하위 프로세스가 준비될 때까지 기다리는 최대 시간
RESPAWN_MAX_S = 60.0  # T-54 (N10): 띄우기가 잇달아 실패하면 2, 4, 8 … 초 뒤 다시 (최대 이만큼)
# 하위 프로세스 환경: BLAS 스레드 1, glibc malloc 영역 2 (스레드마다 64 MiB 가상 영역을 만들지 않게 — RLIMIT_AS 와 함께)
_CHILD_ENV = {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1",
              "MALLOC_ARENA_MAX": "2"}
MIN_HEADROOM_MB = 256  # 상한은 적어도 (시작 뒤 가상 크기 + 이만큼)


@dataclass(frozen=True)
class HeavyRequest:
    method: str
    path: str
    raw_path: bytes
    query_string: bytes
    headers: list = field(repr=False)
    body: bytes = field(repr=False)
    principal: object = field(repr=False)
    client_ip: str | None = field(repr=False)
    scheme: str = "http"
    server: tuple | None = None
    http_version: str = "1.1"


@dataclass(frozen=True)
class HeavyResponse:
    status: int
    headers: list
    body: bytes = field(repr=False)


class HeavyTimeout(Exception):
    """시간 한도를 넘어 하위 프로세스를 죽임."""


class HeavyCrashed(Exception):
    """하위 프로세스가 응답 없이 끝남."""


class HeavyUnavailable(Exception):
    """쓸 수 있는 하위 프로세스가 기다리는 시간 안에 없음."""


def _vm_mb() -> int | None:
    try:
        with open("/proc/self/status", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("VmSize:"):
                    return int(line.split()[1]) // 1024
    except OSError:
        return None
    return None


def _limit_memory(memory_mb: int | None) -> int | None:
    """RLIMIT_AS 를 건다 (POSIX). 건 상한(MiB)을 돌려준다 (못 걸면 None). 시작 뒤 가상 크기 + MIN_HEADROOM_MB 보다 작게
    설정했으면 그만큼으로 올린다 (경고)."""
    if not memory_mb:
        return None
    try:
        import resource
    except ImportError:  # Windows: 상한 없음 (모듈 설명)
        return None
    cap = int(memory_mb)
    base = _vm_mb()
    if base is not None and cap < base + MIN_HEADROOM_MB:
        log.warning("HEAVY_MEMORY_MB 가 시작 뒤 크기보다 너무 작아 %d MiB 로 올림", base + MIN_HEADROOM_MB)
        cap = base + MIN_HEADROOM_MB
    limit = cap * 1024 * 1024
    try:
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    except (ValueError, OSError):  # pragma: no cover - 플랫폼이 거부
        log.warning("무거운 계산 프로세스에 메모리 상한을 걸지 못함")
        return None
    return cap


def _child_main(conn, settings, store_factory, app_factory, legal_dir, memory_mb) -> None:  # pragma: no cover - 하위 프로세스
    import signal

    try:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    except (ValueError, OSError):
        pass
    from server.incident import install_worker_logging

    install_worker_logging(logging.WARNING)
    st = None
    try:
        st = store_factory()
        if app_factory is None:
            from server.app import build_heavy_app

            app = build_heavy_app(settings, st, legal_dir=legal_dir)
        else:
            app = app_factory(settings, st, legal_dir)
        loop = asyncio.new_event_loop()
        import anyio.to_thread  # noqa: F401 — 스레드 풀을 상한 전에 준비

        cap = _limit_memory(memory_mb)
        conn.send(("ready", os.getpid(), cap, _vm_mb()))
        while True:
            try:
                msg = conn.recv()
            except (EOFError, OSError):
                return
            if msg is None:
                return
            try:
                resp = loop.run_until_complete(_call(app, msg))
                conn.send(("ok", resp))
            except Exception as exc:  # noqa: BLE001 — 형식만 (ErrorShield 가 앱 안의 오류를 이미 응답으로 바꿈)
                conn.send(("error", type(exc).__name__))
    finally:
        try:
            if st is not None:
                st.close()
        finally:
            conn.close()


async def _call(app, req: HeavyRequest) -> HeavyResponse:
    from server.accounts import context as account_context

    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": req.http_version,
             "method": req.method, "scheme": req.scheme, "path": req.path, "raw_path": req.raw_path,
             "query_string": req.query_string, "root_path": "", "headers": list(req.headers),
             "server": req.server, "client": ("127.0.0.1", 0), "state": {}}
    sent = False
    status = 500
    headers: list = []
    chunks: list[bytes] = []

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": req.body, "more_body": False}
        await asyncio.sleep(3600)
        return {"type": "http.disconnect"}

    async def send(message):
        nonlocal status, headers
        if message["type"] == "http.response.start":
            status = int(message["status"])
            headers = [(bytes(k), bytes(v)) for k, v in message.get("headers", [])]
        elif message["type"] == "http.response.body":
            chunks.append(bytes(message.get("body", b"")))

    p_token = account_context.set_principal(req.principal)
    ip_token = account_context.set_client_ip(req.client_ip)
    try:
        await app(scope, receive, send)
    finally:
        account_context.reset_principal(p_token)
        account_context.reset_client_ip(ip_token)
    return HeavyResponse(status, headers, b"".join(chunks))


class _Child:
    def __init__(self, proc, conn) -> None:
        self.proc = proc
        self.conn = conn
        self.served = 0

    def kill(self) -> None:
        try:
            if self.proc.is_alive():
                self.proc.kill()
            self.proc.join(10)
        finally:
            try:
                self.conn.close()
            except OSError:
                pass


class HeavyPool:
    """미리 띄운 하위 프로세스 ``size`` 개. 이벤트 루프에 묶이지 않는다 (여러 루프·스레드에서 써도 됨)."""

    def __init__(self, settings, store_factory, *, size: int, memory_mb: int | None = None, app_factory=None,
                 legal_dir=None, mp_context=None, poll_s: float = 0.02) -> None:
        if size < 1:
            raise ValueError("size")
        self.settings = settings
        self.store_factory = store_factory
        self.size = int(size)
        self.memory_mb = memory_mb
        self.app_factory = app_factory
        self.legal_dir = legal_dir
        self.ctx = mp_context or multiprocessing.get_context("spawn")
        self.poll_s = poll_s
        self._lock = threading.Lock()
        self._idle: list[_Child] = []
        self._busy: set[_Child] = set()
        self._spawning = 0
        self._started = False
        self._closed = False
        self._ever_ready = threading.Event()
        self._io = ThreadPoolExecutor(max_workers=self.size, thread_name_prefix="heavy-io")
        self.fail_streak = 0  # T-54 (N10): 잇단 띄우기 실패 수 (성공하면 0)
        self.kills = 0  # 시험·감시용: 시간 한도로 죽인 수
        self.crashes = 0
        self.pids: set[int] = set()
        self.caps: list = []  # (건 상한 MiB, 시작 뒤 가상 크기 MiB) — 감시·시험용

    def __repr__(self) -> str:
        return f"<HeavyPool size={self.size}>"

    # -- 하위 프로세스 띄우기 -----------------------------------------------------
    def start(self) -> None:
        with self._lock:
            if self._started or self._closed:
                return
            self._started = True
            n = self.size - len(self._idle) - len(self._busy) - self._spawning
            self._spawning += max(0, n)
        for _ in range(max(0, n)):
            threading.Thread(target=self._spawn_one, name="heavy-spawn", daemon=True).start()

    def _spawn_one(self) -> None:
        child = None
        try:
            parent, child_conn = self.ctx.Pipe(duplex=True)
            env_backup = {k: os.environ.get(k) for k in _CHILD_ENV}
            with _SPAWN_ENV_LOCK:  # spawn 은 시작할 때의 환경을 물려준다
                os.environ.update(_CHILD_ENV)
                try:
                    proc = self.ctx.Process(target=_child_main, name="heavy", daemon=True,
                                            args=(child_conn, self.settings, self.store_factory, self.app_factory,
                                                  self.legal_dir, self.memory_mb))
                    proc.start()
                finally:
                    for k, v in env_backup.items():
                        if v is None:
                            os.environ.pop(k, None)
                        else:
                            os.environ[k] = v
            child_conn.close()
            child = _Child(proc, parent)
            if not parent.poll(SPAWN_READY_S):
                raise HeavyCrashed("준비되지 않음")
            msg = parent.recv()
            if not (isinstance(msg, tuple) and msg and msg[0] == "ready"):
                raise HeavyCrashed("준비 신호가 아님")
            self.pids.add(int(msg[1]))
            self.caps.append((msg[2], msg[3]))
        except Exception as exc:  # noqa: BLE001 — 형식만; 잠시 뒤 다시
            if not self._closed:
                log.warning("무거운 계산 프로세스를 띄우지 못함: %s", type(exc).__name__)
            if child is not None:
                child.kill()
            with self._lock:
                self._spawning -= 1
                closed = self._closed
                self.fail_streak += 1
                delay = min(RESPAWN_MAX_S, 2.0 ** self.fail_streak)
            if not closed:
                timer = threading.Timer(delay, self._respawn)
                timer.daemon = True
                timer.start()
            return
        with self._lock:
            self._spawning -= 1
            self.fail_streak = 0
            if self._closed:
                child.kill()
                return
            self._idle.append(child)
        self._ever_ready.set()

    def _respawn(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._spawning += 1
        threading.Thread(target=self._spawn_one, name="heavy-spawn", daemon=True).start()

    # -- 요청 하나 ---------------------------------------------------------------------
    async def _take(self, wait_s: float) -> _Child:
        self.start()
        loop = asyncio.get_running_loop()
        # 처음 띄우는 동안(아직 하나도 준비되지 않음)은 준비될 때까지 기다린다
        deadline = loop.time() + (wait_s if self._ever_ready.is_set() else max(wait_s, SPAWN_READY_S))
        while True:
            with self._lock:
                if self._idle:
                    child = self._idle.pop()
                    self._busy.add(child)
                    return child
            if loop.time() >= deadline:
                raise HeavyUnavailable()
            await asyncio.sleep(self.poll_s)

    def _give_back(self, child: _Child) -> None:
        with self._lock:
            self._busy.discard(child)
            if self._closed:
                child.kill()
                return
            self._idle.append(child)

    def _discard(self, child: _Child) -> None:
        with self._lock:
            self._busy.discard(child)
        child.kill()
        self._respawn()

    async def run(self, req: HeavyRequest, *, timeout_s: float, wait_s: float) -> HeavyResponse:
        """요청 하나를 하위 프로세스에서 실행한다. HeavyUnavailable | HeavyTimeout | HeavyCrashed."""
        child = await self._take(wait_s)
        loop = asyncio.get_running_loop()
        try:
            child.conn.send(req)
        except (OSError, ValueError, BrokenPipeError):
            self.crashes += 1
            self._discard(child)
            raise HeavyCrashed() from None
        t_end = time.monotonic() + timeout_s
        try:
            while True:
                remaining = t_end - time.monotonic()
                if remaining <= 0:
                    self.kills += 1
                    self._discard(child)  # 계산을 끝낸다 (자리를 바로 돌려줌)
                    raise HeavyTimeout()
                ready = await loop.run_in_executor(self._io, child.conn.poll, min(remaining, 0.5))
                if ready:
                    break
                if not child.proc.is_alive():
                    raise EOFError
            msg = child.conn.recv()
        except (EOFError, OSError):
            self.crashes += 1
            self._discard(child)
            raise HeavyCrashed() from None
        except asyncio.CancelledError:  # 요청이 끊김: 계산도 끝낸다
            self._discard(child)
            raise
        child.served += 1
        self._give_back(child)
        if msg[0] != "ok":
            raise HeavyCrashed()
        return msg[1]

    def close(self) -> None:
        with self._lock:
            self._closed = True
            children = list(self._idle) + list(self._busy)
            self._idle.clear()
            self._busy.clear()
        for c in children:
            try:
                c.conn.send(None)
            except (OSError, ValueError):
                pass
            c.kill()
        self._io.shutdown(wait=False, cancel_futures=True)

    def status(self) -> str:
        """T-54 (N10): "ok" | "degraded" (띄우기가 잇달아 실패했고 쓸 수 있는 하위 프로세스가 없음)."""
        with self._lock:
            live = len(self._idle) + len(self._busy)
            return "degraded" if self.fail_streak and live < self.size else "ok"

    def idle_count(self) -> int:
        with self._lock:
            return len(self._idle)


_SPAWN_ENV_LOCK = threading.Lock()


__all__ = ["HeavyCrashed", "HeavyPool", "HeavyRequest", "HeavyResponse", "HeavyTimeout", "HeavyUnavailable"]
