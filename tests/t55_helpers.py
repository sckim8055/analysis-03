"""T-55 시험용 (spawn 한 하위 프로세스가 이름으로 불러오므로 모듈 수준 함수만).

- ``big_rows_app_factory``: 무거운 계산 하위 프로세스의 앱 — ``GET …/rows`` 가 약 7 MiB JSON 을 돌려준다 (8 MiB 한도
  아래의 큰 응답; 읽지 않는 연결 시험용). 자료·저장소는 건드리지 않는다.
"""

from __future__ import annotations

BIG_JSON_BYTES = 7 * 1024 * 1024


def big_rows_app_factory(settings, st, legal_dir):
    import server.app as app_module

    def big_rows(dataset, offset, limit):  # noqa: ARG001 — 자료와 무관한 큰 응답
        n = BIG_JSON_BYTES // 1000
        return {"offset": 0, "limit": n, "total": n, "columns": ["c"], "rows": [{"row_id": i, "values": ["x" * 980]}
                                                                              for i in range(n)]}

    app_module.rows_page = big_rows
    return app_module.build_heavy_app(settings, st, legal_dir=legal_dir)


HOG_BYTES = 900 * 1024 * 1024  # 시험의 상한(600 MiB → 시작 크기 + 256)보다 큼 — 할당 자체가 거절된다 (실제로 쓰지 않음)


def _rlimit(payload, progress_cb):
    import resource

    soft, _hard = resource.getrlimit(resource.RLIMIT_AS)
    return {"rlimit_as": soft}


def _hog(payload, progress_cb):
    blob = bytearray(HOG_BYTES)
    return {"allocated": len(blob)}


def _slow(payload, progress_cb):
    import time

    progress_cb(1, 10)
    time.sleep(float(payload.get("sleep", 60)))
    return {"slept": True}


def job_handlers_t55(st):
    return {"analysis": _rlimit, "ingest": _hog, "slow": _slow}
