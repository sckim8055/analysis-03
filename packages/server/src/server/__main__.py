"""로컬 서버 실행기: ``python -m server`` (DSN 은 ANALYSIS03_DSN).

127.0.0.1 에만 묶는다. T-43 시작 흐름 (server.session 문서)
1. 소켓을 먼저 묶는다. 포트를 쓸 수 없으면 (이미 다른 프로그램이 씀 등) 한국어 이유를 출력하고 종료 코드 2 —
   접속 주소는 출력하지 않는다.
2. 묶은 뒤에만 접속 주소 ``http://127.0.0.1:<포트>/#launch=<일회용 실행 코드>`` 를 한 번 출력한다. UI 는 그 코드를
   ``POST /api/v1/session`` 으로 이번 시작의 세션 토큰과 바꾼다 (코드는 한 번만, 5분 안에만). 토큰은 시작할 때마다
   새로 만든다. 개발 모드(``ANALYSIS03_DEV=1``)에서만 고정 토큰 ``ANALYSIS03_TOKEN`` 을 쓸 수 있고 주소에 예전 UI 용
   ``#token=`` 도 붙는다 (경고 출력).
3. uvicorn 로깅은 server.incident.uvicorn_log_config: 응용 예외의 traceback·메시지를 쓰지 않고, 접근 로그의 쿼리
   문자열을 뺀다. 분석과 업로드 읽기는 별도 프로세스 ``python -m server.worker`` 가 한다.

F8 콘솔 출력: 주소 줄 다음에 (uvicorn 이 요청을 받을 준비를 마치면) ``STARTED_MESSAGE``
("서버가 시작되었습니다. 이 창은 닫지 마세요 (끝내려면 Ctrl+C).") 를 출력하고, uvicorn 자신의 정보 줄은 내보내지
않는다 (server.incident). Ctrl+C 로 끝내면 traceback 없이 ``STOPPED_MESSAGE`` ("서버를 끝냈습니다.") 를 출력하고 종료 코드 0 (uvicorn 은 정상 종료 뒤 받은 SIGINT 를 다시 올리므로
KeyboardInterrupt 를 여기서 받는다; 시작 도중의 Ctrl+C 도 같음. SIGINT 를 무시하도록 시작된 프로세스에서는 uvicorn 이
그냥 돌아오므로 그때도 같은 한 줄).

저장 암호화 (T-32): ``ANALYSIS03_KEYSTORE`` 의 키 저장소를 먼저 연다. 쓸 수 없으면 한국어 이유를 출력하고
종료 코드 2 로 끝난다 (다른 저장소로 넘어가지 않음). 이어서 마이그레이션과 평문 행 암호화 단계를 돌린다.
"""

from __future__ import annotations

import socket
import sys

STARTUP_FAILED = 2
STARTED_MESSAGE = "서버가 시작되었습니다. 이 창은 닫지 마세요 (끝내려면 Ctrl+C)."
STOPPED_MESSAGE = "서버를 끝냈습니다."
DEV_WARNING = ("경고: 개발 모드 (ANALYSIS03_DEV=1) — 고정 토큰을 쓸 수 있고 접속 주소에 토큰(#token=)이 들어감. "
               "실제 자료로 쓰지 마세요.")


def startup_keystore(settings):
    """설정의 키 저장소를 연다. 못 쓰면 이유를 stderr 에 쓰고 SystemExit(2)."""
    from server.settings import SettingsError, open_keystore

    try:
        return open_keystore(settings.keystore)
    except SettingsError as exc:
        print(f"analysis-03 를 시작하지 않음: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(STARTUP_FAILED) from None


def bind_socket(host: str, port: int) -> socket.socket:
    """127.0.0.1:<포트> 에 묶고 listen 한 소켓 (실패하면 OSError)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":  # 다른 프로그램이 같은 포트를 함께 묶지 못하게
            sock.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", socket.SO_REUSEADDR), 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        sock.listen(128)
    except OSError:
        sock.close()
        raise
    sock.set_inheritable(True)
    return sock


def serve(settings, app, *, run=None, out=None, err=None) -> int:
    """소켓을 묶고 (실패하면 주소 없이 2), 실행 코드를 만들어 주소를 출력한 뒤 run(app, sock) 으로 서버를 돌린다."""
    out = out or sys.stdout
    err = err or sys.stderr
    try:
        sock = bind_socket(settings.host, settings.port)
    except OSError as exc:
        print(f"analysis-03 를 시작하지 않음: 127.0.0.1:{settings.port} 포트를 쓸 수 없음 "
              f"({type(exc).__name__}; 이미 실행 중인 서버나 다른 프로그램이 쓰고 있는지 확인하거나 "
              f"ANALYSIS03_PORT 로 다른 포트를 고르세요)", file=err, flush=True)
        return STARTUP_FAILED
    try:
        if settings.dev:
            print(DEV_WARNING, file=err, flush=True)
        code = app.state.launch_codes.issue()
        print(f"analysis-03: {settings.launch_url(code)}", file=out, flush=True)
        print("이 주소는 한 번만, 5분 안에만 열 수 있습니다 (다시 열려면 서버를 다시 시작).", file=out, flush=True)
        (run or _run_uvicorn)(app, sock, settings)
    finally:
        sock.close()
    return 0


def _run_uvicorn(app, sock, settings) -> None:  # pragma: no cover - 프로세스 진입점
    import uvicorn

    from server.incident import uvicorn_log_config

    class _Server(uvicorn.Server):
        """F8: uvicorn 이 요청을 받을 준비를 마친 뒤 (신호 처리기도 설치된 뒤) 시작 안내 한 줄."""

        async def startup(self, sockets=None) -> None:
            await super().startup(sockets=sockets)
            if self.started and not self.should_exit:
                print(STARTED_MESSAGE, flush=True)

    config = uvicorn.Config(app, log_config=uvicorn_log_config(), proxy_headers=False, server_header=False,
                            host=settings.host, port=settings.port)
    _Server(config).run(sockets=[sock])


def main() -> None:  # pragma: no cover - 프로세스 진입점
    """Ctrl+C (KeyboardInterrupt) 는 traceback 없이 한 줄 안내와 종료 코드 0."""
    try:
        _main()
    except KeyboardInterrupt:
        try:
            print(STOPPED_MESSAGE, flush=True)
        except (OSError, ValueError):  # 출력 창이 이미 닫힘
            pass
        raise SystemExit(0) from None


def _main() -> None:  # pragma: no cover - 프로세스 진입점
    import store
    from server.app import create_app
    from server.settings import Settings, SettingsError

    from store.setup import migrate_from_env

    from store.envfile import EnvFileError, load_env_file

    try:
        load_env_file()  # 저장소 폴더의 .env (있을 때만; 셸에서 준 값이 우선)
    except EnvFileError as exc:
        print(f"analysis-03: {exc}", file=sys.stderr)
        raise SystemExit(2) from None

    try:
        settings = Settings.from_env()
    except SettingsError as exc:
        print(f"analysis-03 를 시작하지 않음: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(STARTUP_FAILED) from None
    keystore = startup_keystore(settings)
    try:
        migrate_from_env(keystore=keystore)
        st = store.Store.from_env(keystore=keystore)
    except (store.StoreConnectionError, store.StoreConfigError) as exc:
        print(f"analysis-03 를 시작하지 않음: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(STARTUP_FAILED) from None
    try:
        app = create_app(settings, st)
        code = serve(settings, app)
    finally:
        st.close()
    if code:
        raise SystemExit(code)
    # uvicorn 이 신호를 받아 정상으로 끝남 (SIGINT 를 무시하도록 시작된 경우 등 KeyboardInterrupt 가 오지 않을 때)
    print(STOPPED_MESSAGE, flush=True)


if __name__ == "__main__":  # pragma: no cover
    main()
