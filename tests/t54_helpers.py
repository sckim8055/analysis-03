"""T-54 시험용 도구.

- ``upload_and_wait``: 계정 모드의 업로드는 언제나 202 (light 경로 — 읽기를 기다리지 않음) 이므로, 올린 뒤
  ``GET …/uploads/{id}`` 로 읽기가 끝날 때까지 기다려 그 본문(예전 201 본문과 같은 필드)을 돌려준다.
- ``LightGuard``: 저수준 자료 풀기(저장소의 스냅숏·업로드 내용 읽기, 스냅숏 바이트 해석, 변경 기록 재적용, 표본 확정)를
  감싸서, 계정 모드의 light 경로 요청 안(server.data.in_light_request)에서 불리면 기록하고 예외를 낸다.
"""

from __future__ import annotations

import time

API = "/api/v1"


def upload_and_wait(client, pid: str, name: str, content, ctype: str = "application/octet-stream",
                    timeout_s: float = 60.0, query: str = ""):
    r = client.post(f"{API}/projects/{pid}/uploads{query}", files={"file": (name, content, ctype)})
    if r.status_code not in (201, 202):
        return r
    if r.status_code == 201:
        return r
    uid = r.json()["upload"]["id"]
    deadline = time.monotonic() + timeout_s
    while True:
        g = client.get(f"{API}/projects/{pid}/uploads/{uid}")
        if g.status_code != 200 or g.json()["status"] not in ("queued", "running") or time.monotonic() > deadline:
            return g
        time.sleep(0.05)


class LightGuard:
    """monkeypatch 로 저수준 함수를 감싼다. ``hits`` = light 요청 안에서 불린 (이름) 목록."""

    def __init__(self, monkeypatch) -> None:
        import dataprep
        import server.data as data_mod
        import store as store_pkg
        from server.data import in_light_request

        self.hits: list[str] = []
        self.calls: dict[str, int] = {}

        def wrap(owner, attr: str, label: str):
            original = getattr(owner, attr)

            def guarded(*a, **kw):
                self.calls[label] = self.calls.get(label, 0) + 1
                if in_light_request():
                    self.hits.append(label)
                    raise AssertionError(f"light 경로에서 {label} 를 부름")
                return original(*a, **kw)

            monkeypatch.setattr(owner, attr, guarded)

        wrap(store_pkg.Store, "get_snapshot", "Store.get_snapshot")
        wrap(store_pkg.Store, "get_upload", "Store.get_upload")
        wrap(data_mod, "dataset_from_bytes", "dataset_from_bytes")
        wrap(data_mod.dataprep, "apply", "dataprep.apply")
        wrap(dataprep.AnalysisSample, "confirm", "AnalysisSample.confirm")
