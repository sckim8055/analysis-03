"""T-50 하위 프로세스 워커 시험용 (spawn 한 하위 프로세스가 이름으로 불러오므로 모듈 수준 함수만)."""

from __future__ import annotations

import os
import time

import store as store_pkg
from store.keystore import FileKeyStore


def open_store(dsn: str, schema: str, keydir: str):
    return store_pkg.Store(dsn, keystore=FileKeyStore(keydir), schema=schema, min_size=1, max_size=2)


def _slow(payload, progress_cb):
    progress_cb(1, 10)
    time.sleep(float(payload.get("sleep", 60)))
    return {"slept": True}


def _crash(payload, progress_cb):
    os._exit(3)  # 결과 없이 죽음 (메모리 부족으로 죽는 것과 같은 모양)


def _boom(payload, progress_cb):
    raise ValueError("민감한 값 secret-cell-value")  # 메시지는 기록되지 않아야 함 (사고 번호만)


def _quick(payload, progress_cb):
    progress_cb(5, 5)
    return {"pid": os.getpid()}


def handlers_for_tests(st):
    return {"analysis": _slow, "ingest": _quick, "crash": _crash, "boom": _boom}
