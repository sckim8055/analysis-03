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

F9 (서비스 관리 프로그램에서 실행; docs/service-manager.md) 인자
- ``--with-worker``: 분석 워커를 이 서버의 하위 프로세스로 띄우고 지킨다 (server.supervisor: 죽으면 다시 띄우고, 서버가
  끝나면 — Ctrl+C, 강제 종료, PID 트리 종료 모두 — 함께 끝남). 없으면 예전과 같다 (워커는 따로; health 의 worker 는
  "external").
- ``--port N``: 포트 (``PORT``/``ANALYSIS03_PORT`` 보다 우선). ``--log-level {debug,info,warning,error}``: 서버와 워커의
  콘솔 로그 수준 (기본 info). 출력은 모두 stdout·stderr (traceback·자료 값 없음, 예전 형식).
- ``--migrate-only``: DB 마이그레이션만 하고 한 줄 출력 뒤 끝냄 (= ``python -m server.migrate``).
- 접속 방식 ``ANALYSIS03_ACCESS=local`` (server.settings, server.session): 실행 코드 주소 대신 평범한 주소
  ``http://127.0.0.1:<포트>/`` 와 경고 한 줄을 출력한다.
T-50 계정 모드 (``ACCESS=accounts``; docs/accounts.md): 실행 코드 대신 공개 주소(PUBLIC_ORIGIN)와 로컬 주소를 출력한다.
시작할 때 서버 키(이메일 암호화·조회용)를 확인하고, 확인하지 않은 오래된 가입을 지운다. uvicorn 시간 제한을 명시한다
(``UVICORN_LIMITS``).
T-52: 소유자 없는 기존 프로젝트를 시작할 때 넘기지 않는다 (``python -m server.admin assign-orphans <email>``; 남아 있으면
수만 알림). ADMIN_EMAILS 에서 빠진 주소의 (ADMIN_EMAILS 로 된) 관리자 권한은 시작할 때 해제한다 (로그·감사 기록).
요청 머리글 읽기 시간 한도 (server.httpproto). ``--check-config``: 설정만 검사하고 OK 또는 문제를 출력한 뒤 끝냄 (서버를
띄우지 않음; 데이터베이스에 접속하지 않음).
가상 환경의 파이썬으로 바로 실행할 수 있다 (uv 가 PATH 에 없어도): ``.venv\\Scripts\\python.exe -m server --with-worker
--port 8765`` (작업 폴더 = 저장소 루트; ``.env`` 는 지금처럼 읽음).
"""

from __future__ import annotations

import socket
import sys

STARTUP_FAILED = 2
STARTED_MESSAGE = "서버가 시작되었습니다. 이 창은 닫지 마세요 (끝내려면 Ctrl+C)."
STOPPED_MESSAGE = "서버를 끝냈습니다."
LOCAL_WARNING = ("경고: 로컬 접속 모드 (ANALYSIS03_ACCESS=local) — 이 PC 에서 127.0.0.1 에 접속할 수 있는 모든 프로그램과 "
                 "다른 Windows 사용자 계정이 실행 코드 없이 세션을 얻을 수 있습니다. 혼자 쓰는 PC 에서만 쓰세요.")
ACCOUNTS_IP_WARNING = ("경고: 계정 모드인데 TRUSTED_IP_HEADER 가 없습니다 (PUBLIC_ORIGIN 이 로컬 주소라 허용) — 공개 주소로 "
                       "바꾸면 TRUSTED_IP_HEADER 와 Turnstile 키 없이 시작하지 않습니다.")
# 느린 요청 방어 (T-50): 연결 유지 5초, 대기 연결 64, 요청 머리글 h11 최대 크기 64 KiB.
# T-53: limit_concurrency (동시 연결 + 처리 중 작업 수; 넘으면 uvicorn 이 503) 100 → 400. 이것은 마지막 안전망이다 —
# 미들웨어가 클라이언트(/64)마다 처리 중 16 개 (인증 4 개), 사용자마다 8 개로 먼저 끊고 (본문 전체 시간 한도 5초·10초~),
# 머리글은 10초 (server.httpproto), 연결 유지는 5초에 닫으므로 한 클라이언트가 이 수에 닿을 수 없다 (25 개가 넘는 서로 다른
# /64 가 동시에 한도까지 채워야 함 — 그 규모는 Cloudflare WAF 의 몫). 연결 하나는 수 KiB 라 400 개도 메모리 부담이 작다.
UVICORN_LIMITS = {"timeout_keep_alive": 5, "limit_concurrency": 400, "backlog": 128,
                  "h11_max_incomplete_event_size": 64 * 1024, "timeout_graceful_shutdown": 6}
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


def accounts_startup(st, settings) -> None:
    """T-50 계정 모드 시작 단계: 약관 파일, 서버 키, 오래된 대기 가입 정리.
    T-52: ADMIN_EMAILS 에서 빠진 주소의 env 관리자 해제 (로그·감사), 소유자 없는 프로젝트는 넘기지 않고 수만 알림."""
    import logging

    from server.accounts import legal

    logger = logging.getLogger("server")
    legal.load()
    st.check_server_key()
    keep = set(settings.accounts.admin_emails)
    demoted = 0
    for user in st.env_admins():
        if user.email not in keep:
            demoted += int(st.set_user_role(user.id, "user", source=None, action="accounts.admin_emails_demote"))
    if demoted:
        logger.warning("ADMIN_EMAILS 에서 빠진 관리자 %d 명의 관리자 권한을 해제함", demoted)
    if not any(u.role == "admin" and u.status == "active" for u in st.env_admins()) and not keep:
        logger.info("ADMIN_EMAILS 가 비어 있음: 관리자는 python -m server.admin promote <email> 로 정합니다")
    orphans = st.count_orphan_projects()
    if orphans:
        logger.warning("소유자 없는 기존 프로젝트 %d 개가 있음 (자동으로 넘기지 않음): "
                       "python -m server.admin assign-orphans <관리자 email>", orphans)
    st.purge_unverified(settings.accounts.unverified_purge_s)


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


def serve(settings, app, *, run=None, out=None, err=None, supervisor=None, log_level: str = "info",
          on_exit=None) -> int:
    """소켓을 묶고 (실패하면 주소 없이 2), 실행 코드를 만들어 주소를 출력한 뒤 run(app, sock) 으로 서버를 돌린다.

    F9: local 접속 방식이면 경고 한 줄과 평범한 주소를 출력한다. supervisor (server.supervisor.WorkerSupervisor) 를
    주면 소켓을 묶은 뒤 워커를 띄우고, 서버가 어떻게 끝나든 (예외·Ctrl+C 포함) 워커를 끝낸다.
    """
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
        if settings.accounts_mode:
            if not settings.accounts.trusted_ip_header:
                print(ACCOUNTS_IP_WARNING, file=err, flush=True)
            if not settings.accounts.turnstile_enabled and settings.accounts.allow_no_turnstile:
                print("경고: Turnstile 없이 시작 (ALLOW_NO_TURNSTILE=1, 초대 방식) — 사람 확인이 없어 로그인 코드·재설정 메일의 "
                      "하루 몫을 누구나 비울 수 있고, 남의 주소로 틀린 비밀번호를 보내 그 계정 로그인을 한동안 막을 수 "
                      "있습니다. 시험 기간에만 쓰고 Turnstile 키를 넣은 뒤 이 설정을 지우세요.", file=err, flush=True)
            print(f"analysis-03 (계정 모드): {settings.accounts.public_origin}/ (로컬 {settings.plain_url})", file=out,
                  flush=True)
        elif settings.local_access:
            print(LOCAL_WARNING, file=err, flush=True)
            print(f"analysis-03: {settings.plain_url}", file=out, flush=True)
        else:
            code = app.state.launch_codes.issue()
            print(f"analysis-03: {settings.launch_url(code)}", file=out, flush=True)
            print("이 주소는 한 번만, 5분 안에만 열 수 있습니다 (다시 열려면 서버를 다시 시작).", file=out, flush=True)
        if supervisor is not None:
            supervisor.start()
        if run is None:
            _run_uvicorn(app, sock, settings, log_level=log_level, on_exit=on_exit)
        else:
            run(app, sock, settings)
    finally:
        try:
            if supervisor is not None:
                supervisor.stop()
        finally:
            sock.close()
    return 0


SHUTDOWN_GRACE_S = 8.0  # T-54 (N10): 종료 신호 뒤 이만큼 지나도 끝나지 않으면 강제로 끝냄 (합쳐 10초 안)


def shutdown_watchdog(cleanups, grace_s: float = SHUTDOWN_GRACE_S, exit_fn=None, hard=()):
    """T-54 (N10): 종료 신호(SIGINT·SIGTERM·Windows CTRL_BREAK)를 받으면 부르는 함수를 돌려준다. 처음 불릴 때 정리
    (무거운 계산 하위 프로세스 죽이기, 워커 끝내기)를 곧바로 (함께) 시작하고, 신호부터 grace_s 뒤에도 프로세스가 살아
    있으면 (바쁜 스레드가 끝나지 않음) ``hard`` (워커를 바로 죽이기)를 하고 강제 종료한다. 두 번째부터는 아무것도 하지 않는다.
    정상으로 끝나면 ``trigger.done.set()``."""
    import os
    import threading

    exit_fn = exit_fn or (lambda: os._exit(0))
    done = threading.Event()
    started = threading.Event()

    def safe(fn) -> None:
        try:
            fn()
        except Exception:  # noqa: BLE001 — 종료 중
            pass

    def run() -> None:
        for fn in cleanups:
            threading.Thread(target=safe, args=(fn,), name="shutdown-cleanup", daemon=True).start()
        if not done.wait(grace_s):
            for fn in hard:
                safe(fn)
            try:
                print("analysis-03: 정해진 시간 안에 끝나지 않아 강제로 끝냅니다", flush=True)
            except (OSError, ValueError):
                pass
            exit_fn()

    def trigger() -> None:
        if started.is_set():
            return
        started.set()
        threading.Thread(target=run, name="shutdown-watchdog", daemon=True).start()

    trigger.done = done
    return trigger


def _run_uvicorn(app, sock, settings, log_level: str = "info", on_exit=None) -> None:  # pragma: no cover - 진입점
    import uvicorn

    from server.incident import uvicorn_log_config

    class _Server(uvicorn.Server):
        """F8: uvicorn 이 요청을 받을 준비를 마친 뒤 (신호 처리기도 설치된 뒤) 시작 안내 한 줄."""

        async def startup(self, sockets=None) -> None:
            await super().startup(sockets=sockets)
            if self.started and not self.should_exit:
                print(STARTED_MESSAGE, flush=True)

        def handle_exit(self, sig, frame) -> None:  # T-54 (N10): 바쁜 스레드·하위 프로세스가 있어도 10초 안에 끝냄
            super().handle_exit(sig, frame)
            if on_exit is not None:
                on_exit()

    extra = {}
    if settings.accounts_mode:  # T-50: 계정 모드에서만 (예전 모드는 그대로). T-52: 머리글 읽기 시간 한도
        from server.httpproto import HeaderTimeoutH11Protocol

        extra = {**UVICORN_LIMITS, "http": HeaderTimeoutH11Protocol}
    config = uvicorn.Config(app, log_config=uvicorn_log_config(log_level.upper()), log_level=log_level,
                            proxy_headers=False, server_header=False, host=settings.host, port=settings.port, **extra)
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


def parse_args(argv=None):
    """F9: 서비스 관리 프로그램이 넣을 수 있는 인자."""
    import argparse

    from server.settings import LOG_LEVELS

    parser = argparse.ArgumentParser(prog="python -m server", description="analysis-03 로컬 서버 (127.0.0.1 전용)")
    parser.add_argument("--with-worker", action="store_true",
                        help="분석 워커를 이 서버의 하위 프로세스로 함께 실행 (죽으면 다시 시작, 서버와 함께 끝남)")
    parser.add_argument("--port", type=int, default=None, help="포트 (PORT·ANALYSIS03_PORT 보다 우선)")
    parser.add_argument("--log-level", choices=LOG_LEVELS, default="info", help="서버·워커 로그 수준 (기본 info)")
    parser.add_argument("--migrate-only", action="store_true", help="DB 마이그레이션만 하고 끝냄")
    parser.add_argument("--check-config", action="store_true",
                        help="설정(.env, 계정 모드 설정, 키 저장소)만 검사하고 OK 또는 문제를 출력한 뒤 끝냄")
    return parser.parse_args(argv)


def check_config(out=None, err=None) -> int:
    """T-52: ``python -m server --check-config``. .env 를 읽고 설정을 검사한다 (서버를 띄우지 않고 DB 에 접속하지 않음).
    값(비밀)은 출력하지 않는다. 문제가 없으면 'OK' 로 시작하는 줄과 요약, 종료 코드 0. 있으면 '문제:' 줄과 2."""
    from server.settings import Settings, SettingsError, is_loopback_host, load_env, open_keystore
    from store.envfile import EnvFileError

    out = out or sys.stdout
    err = err or sys.stderr
    try:
        load_env()
        settings = Settings.from_env()
        open_keystore(settings.keystore)
    except (SettingsError, EnvFileError) as exc:
        print(f"문제: {exc}", file=err, flush=True)
        return STARTUP_FAILED
    lines = [f"OK: 접속 방식 {settings.access}, 포트 {settings.port}"]
    acct = settings.accounts
    if acct is not None:
        public = not is_loopback_host(acct.public_host)
        lines.append(f"  공개 주소 {acct.public_origin} ({'공개' if public else '로컬 시험'}), "
                     f"TRUSTED_IP_HEADER {'있음' if acct.trusted_ip_header else '없음'}, "
                     f"Turnstile {'있음' if acct.turnstile_enabled else '없음'}, 메일 {acct.mail_backend}")
        lines.append(f"  ADMIN_EMAILS {len(acct.admin_emails)}개, 사용자 한도 {acct.max_users} (확인한 계정), "
                     f"확인 대기 한도 {acct.max_pending}, 메일 하루 가입 {acct.mail_signup_day}·인증 {acct.mail_auth_day} "
                     f"(관리자 몫 {acct.mail_admin_reserve}; 메일 서비스 하루 {acct.mail_provider_day or '-'}·달 "
                     f"{acct.mail_provider_month or '-'}), 가입 방식 {acct.signup_mode}")
        lines.append(f"  TRUSTED_IP_HEADER {acct.trusted_ip_header or '-'}, 처리 중 한도 클라이언트 {acct.client_inflight}·"
                     f"사용자 {acct.user_inflight}·인증 {acct.auth_client_inflight}/{acct.auth_inflight}, 무거운 계산 "
                     f"프로세스 {acct.heavy_global}개 (사용자마다 {acct.heavy_per_user}, {acct.heavy_timeout_s:g}초, "
                     f"{acct.heavy_memory_mb} MiB)")
    for line in lines:
        print(line, file=out, flush=True)
    return 0


def _main() -> None:  # pragma: no cover - 프로세스 진입점
    args = parse_args()
    if args.check_config:
        raise SystemExit(check_config())
    if args.migrate_only:
        from server.migrate import run_migrations

        raise SystemExit(run_migrations())

    import store
    from server.app import create_app
    from server.incident import install_worker_logging, log_level_number
    from server.settings import Settings, SettingsError, load_env

    from store.setup import migrate_from_env

    from store.envfile import EnvFileError

    try:
        load_env()  # 저장소 폴더의 .env (있을 때만; 셸에서 준 값이 우선)
    except EnvFileError as exc:
        print(f"analysis-03: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    # uvicorn 이 로깅을 설정하기 전 (마이그레이션·워커 감독) 의 로그도 같은 형식·수준으로 (traceback 없음)
    install_worker_logging(log_level_number(args.log_level))

    try:
        overrides = {} if args.port is None else {"port": args.port}
        settings = Settings.from_env(**overrides)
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
    if settings.accounts_mode:
        try:
            accounts_startup(st, settings)
        except Exception as exc:  # noqa: BLE001 — 한국어 이유만
            st.close()
            print(f"analysis-03 를 시작하지 않음 (계정 모드): {exc}", file=sys.stderr, flush=True)
            raise SystemExit(STARTUP_FAILED) from None
    supervisor = None
    if args.with_worker:
        from server.supervisor import WorkerSupervisor, worker_command

        supervisor = WorkerSupervisor(worker_command(args.log_level))
        # uvicorn 은 정상 종료 뒤 받은 신호를 다시 올린다. SIGTERM 의 기본 처리는 프로세스를 바로 끝내 finally(워커
        # 끝내기)가 돌지 않으므로, Ctrl+C 와 같은 길(KeyboardInterrupt → 워커를 끝내고 한 줄 안내, 종료 코드 0)로 보낸다.
        import signal

        def _on_sigterm(_signum, _frame):
            raise KeyboardInterrupt

        signal.signal(signal.SIGTERM, _on_sigterm)
    app = None
    try:
        app = create_app(settings, st, worker_status=None if supervisor is None else supervisor.status)
        pool = getattr(app.state, "heavy_pool", None)
        if pool is not None:  # T-53: 무거운 계산 하위 프로세스를 미리 띄운다
            pool.start()
        cleanups = [c for c in (None if pool is None else pool.close,
                                None if supervisor is None else supervisor.stop) if c is not None]
        from server.supervisor import kill_now

        watchdog = shutdown_watchdog(cleanups, hard=() if supervisor is None else (lambda: kill_now(supervisor),))
        code = serve(settings, app, supervisor=supervisor, log_level=args.log_level, on_exit=watchdog)
        watchdog.done.set()
    finally:
        pool = None if app is None else getattr(app.state, "heavy_pool", None)
        if pool is not None:
            pool.close()
        st.close()
    if code:
        raise SystemExit(code)
    # uvicorn 이 신호를 받아 정상으로 끝남 (SIGINT 를 무시하도록 시작된 경우 등 KeyboardInterrupt 가 오지 않을 때)
    print(STOPPED_MESSAGE, flush=True)


if __name__ == "__main__":  # pragma: no cover
    main()
