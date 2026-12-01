"""T-53 시험용 (spawn 한 하위 프로세스가 이름으로 불러오므로 모듈 수준 함수만).

- ``open_store``: 하위 프로세스와 부모가 같은 파일 키 저장소·같은 시험 스키마를 쓰는 Store.
- ``heavy_app_factory``: 무거운 계산 하위 프로세스(server.heavy)의 앱 — server.app.load_snapshot 을 감싸서, 로그인한
  사용자의 이메일이 ``attacker`` 로 시작하면 오래 잠들고 (끝나지 않는 계산 흉내), ``hog`` 로 시작하면 큰 메모리를 잡으려
  한다 (RLIMIT_AS 아래에서는 바로 MemoryError — 실제로 메모리를 쓰지 않음). 그 밖의 사용자는 원래 그대로.
"""

from __future__ import annotations

import time

import store as store_pkg
from store.keystore import FileKeyStore

ATTACKER_SLEEP_S = 60.0
HOG_BYTES = 900 * 1024 * 1024  # 시험의 RLIMIT_AS (600 MiB) 보다 큼 — 할당 자체가 거절된다


def open_store(dsn: str, schema: str, keydir: str, max_size: int = 4):
    return store_pkg.Store(dsn, keystore=FileKeyStore(keydir), schema=schema, min_size=1, max_size=max_size)


def heavy_app_factory(settings, st, legal_dir):
    import server.app as app_module
    from server.accounts.context import principal

    original = app_module.load_snapshot

    def patched(st_, project_id, snapshot_id, cache=None, *a, **kw):
        p = principal()
        email = "" if p is None else p.user.email
        if email.startswith("attacker"):
            time.sleep(ATTACKER_SLEEP_S)
        if email.startswith("hog"):
            blob = bytearray(HOG_BYTES)
            del blob
        return original(st_, project_id, snapshot_id, cache, *a, **kw)

    app_module.load_snapshot = patched
    return app_module.build_heavy_app(settings, st, legal_dir=legal_dir)
