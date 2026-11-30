"""로컬 서버 실행기: ``python -m server`` (DSN 은 ANALYSIS03_DSN, 토큰은 ANALYSIS03_TOKEN 또는 새로 만듦).

127.0.0.1 에만 묶는다. 시작할 때 접속 주소 ``http://127.0.0.1:<포트>/#token=…`` 을 한 번만 출력한다
(토큰은 URL 조각에 있으므로 서버 요청·접근 로그에 실리지 않는다). 분석은 별도 프로세스
``python -m server.worker`` 가 실행한다.

저장 암호화 (T-32): ``ANALYSIS03_KEYSTORE`` 의 키 저장소를 먼저 연다. 쓸 수 없으면 한국어 이유를 출력하고
종료 코드 2 로 끝난다 (다른 저장소로 넘어가지 않음). 이어서 마이그레이션과 평문 행 암호화 단계를 돌린다.
"""

from __future__ import annotations

import sys

STARTUP_FAILED = 2


def startup_keystore(settings):
    """설정의 키 저장소를 연다. 못 쓰면 이유를 stderr 에 쓰고 SystemExit(2)."""
    from server.settings import SettingsError, open_keystore

    try:
        return open_keystore(settings.keystore)
    except SettingsError as exc:
        print(f"analysis-03 를 시작하지 않음: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(STARTUP_FAILED) from None


def main() -> None:  # pragma: no cover - 프로세스 진입점
    import uvicorn

    import store
    from server.app import create_app
    from server.settings import Settings, SettingsError

    from store.setup import migrate_from_env

    try:
        settings = Settings.from_env()
    except SettingsError as exc:
        print(f"analysis-03 를 시작하지 않음: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(STARTUP_FAILED) from None
    keystore = startup_keystore(settings)
    migrate_from_env(keystore=keystore)
    st = store.Store.from_env(keystore=keystore)
    app = create_app(settings, st)
    print(f"analysis-03: {settings.launch_url}", flush=True)
    try:
        uvicorn.run(app, host=settings.host, port=settings.port, log_level="info", proxy_headers=False,
                    server_header=False)
    finally:
        st.close()


if __name__ == "__main__":  # pragma: no cover
    main()
