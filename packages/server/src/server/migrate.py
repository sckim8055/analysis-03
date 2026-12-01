"""DB 마이그레이션만 하고 끝내기 (F9): ``python -m server.migrate`` (= ``python -m server --migrate-only``).

서비스 관리 프로그램의 ``preStart`` 단계로 쓸 수 있다. 서버와 같이 ``.env`` 를 읽고 (셸·관리 프로그램이 준 값이 우선),
키 저장소(``ANALYSIS03_KEYSTORE``)를 연 뒤 SQL 마이그레이션과 평문 행 암호화 단계(store.setup.migrate_from_env)를
돌린다. 결과는 한국어 한 줄 (성공: stdout, 종료 코드 0 / 실패: stderr, 종료 코드 2). DSN·경로·traceback 은 쓰지 않는다.
보통 시작(``python -m server``)도 지금처럼 시작할 때 마이그레이션을 한다 (이 단계는 없어도 됨).
"""

from __future__ import annotations

import sys

FAILED = 2


def run_migrations(out=None, err=None) -> int:
    """마이그레이션을 하고 한 줄을 출력한다. 종료 코드 (0 성공, 2 실패)를 돌려준다."""
    import os

    import store
    from store.envfile import EnvFileError
    from store.keystore import KEYSTORE_ENV, default_keystore_setting
    from store.setup import migrate_from_env

    from server.settings import SettingsError, load_env, open_keystore

    out = out or sys.stdout
    err = err or sys.stderr

    def fail(text: str) -> int:
        print(f"analysis-03 마이그레이션 실패: {text}", file=err, flush=True)
        return FAILED

    try:
        load_env()
    except EnvFileError as exc:
        return fail(str(exc))
    try:
        keystore = open_keystore((os.environ.get(KEYSTORE_ENV) or "").strip() or default_keystore_setting())
    except SettingsError as exc:
        return fail(str(exc))
    try:
        applied = migrate_from_env(keystore=keystore)
    except (store.StoreConnectionError, store.StoreConfigError) as exc:
        return fail(str(exc))
    except store.StoreError as exc:
        return fail(f"{type(exc).__name__}: {exc}")
    except Exception as exc:  # noqa: BLE001 — DB 드라이버 오류 등: 메시지에 값이 들어갈 수 있어 형식만
        return fail(f"예상하지 못한 오류 ({type(exc).__name__})")
    count = len(applied or [])
    text = f"새로 적용한 마이그레이션 {count}개" if count else "이미 최신"
    print(f"analysis-03 마이그레이션 완료: {text}", file=out, flush=True)
    return 0


def main() -> None:  # pragma: no cover - 프로세스 진입점
    try:
        code = run_migrations()
    except KeyboardInterrupt:
        code = FAILED
    raise SystemExit(code)


if __name__ == "__main__":  # pragma: no cover
    main()
