"""로컬 서버 실행기: ``python -m server`` (DSN 은 ANALYSIS03_DSN, 토큰은 ANALYSIS03_TOKEN 또는 새로 만듦).

127.0.0.1 에만 묶는다. 시작할 때 접속 주소 ``http://127.0.0.1:<포트>/#token=…`` 을 한 번만 출력한다
(토큰은 URL 조각에 있으므로 서버 요청·접근 로그에 실리지 않는다). 분석은 별도 프로세스
``python -m server.worker`` 가 실행한다.
"""

from __future__ import annotations


def main() -> None:  # pragma: no cover - 프로세스 진입점
    import uvicorn

    import store
    from server.app import create_app
    from server.settings import Settings

    from store.setup import migrate_from_env

    settings = Settings.from_env()
    migrate_from_env()
    st = store.Store.from_env()
    app = create_app(settings, st)
    print(f"analysis-03: {settings.launch_url}", flush=True)
    try:
        uvicorn.run(app, host=settings.host, port=settings.port, log_level="info", proxy_headers=False,
                    server_header=False)
    finally:
        st.close()


if __name__ == "__main__":  # pragma: no cover
    main()
