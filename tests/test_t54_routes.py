"""T-54 N1(2)(3): 모든 경로의 light·heavy 분류, light 경로는 자료를 풀지 않음, 누적 변경 기록 한도.

1. 앱(계정 모드·로컬 모드·무거운 계산 하위 프로세스 앱)의 모든 경로·메서드가 server.routeclass.ROUTE_CLASSES 에 있다
   (새 경로를 분류하지 않으면 실패). 표에 앱에 없는 항목도 없다 (정적 화면 경로만 예외 — 화면 폴더가 있을 때만 생김).
   heavy 경로는 모두 하위 프로세스 앱에 있다 (아니면 하위 프로세스가 404).
2. 계정 모드에서 모든 light 경로를 실제로 불러, 저수준 자료 풀기(LightGuard)가 light 요청 안에서 한 번도 불리지 않음을
   본다. 같은 흐름에서 heavy 경로는 자료를 푼다 (감시가 실제로 작동함). 실행 중 막음: light 요청 표시 아래에서
   load_snapshot 을 부르면 ``heavy_in_light_route``.
3. 계정 모드의 업로드는 작은 파일도 202 (구조를 계산하지 않음).
4. 누적 변경 기록 한도: 전체 작업 수·열을 훑는 작업 수를 넘으면 422 ``change_history_full`` (계산 전에 저장하지 않음).
"""

from __future__ import annotations

import re
import uuid

import pytest
from accounts_fixtures import API, build_env
from fastapi.routing import APIRoute, iter_route_contexts
from server import routeclass
from server.errors import ApiError
from server_fixtures import S1_SAV, ingest_worker
from store_fixtures import migrated_schema, pg_dsn, pg_schema, store  # noqa: F401
from t54_helpers import LightGuard, upload_and_wait

STATIC_ONLY = {("GET", "/"), ("GET", "/{path:path}")}  # 화면 폴더(web/dist)가 있을 때만 생기는 경로


def _app_routes(app) -> set[tuple[str, str]]:
    out = set()
    for ctx in iter_route_contexts(app.fastapi.routes if hasattr(app, "fastapi") else app.routes):
        if not isinstance(ctx.route, APIRoute):
            continue
        for m in (ctx.methods or set()) - {"HEAD", "OPTIONS"}:
            out.add((m, ctx.path))
    assert out
    return out


def test_every_route_is_classified(store, tmp_path):  # noqa: F811
    from accounts_fixtures import make_settings
    from server.app import build_heavy_app, create_app
    from server.settings import Settings

    web = tmp_path / "dist"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>t</title>", encoding="utf-8")
    import dataclasses

    acc = create_app(dataclasses.replace(make_settings(), web_dist=web), store, heavy_pool=None)
    import secrets

    local = create_app(Settings(token=secrets.token_urlsafe(32), port=8765, web_dist=web), store)
    routes = _app_routes(acc) | _app_routes(local)
    missing = sorted(r for r in routes if r not in routeclass.ROUTE_CLASSES)
    assert not missing, f"분류하지 않은 경로 (server/routeclass.py 에 light·heavy 로 적으세요): {missing}"
    stale = sorted(set(routeclass.ROUTE_CLASSES) - routes - STATIC_ONLY)
    assert not stale, f"앱에 없는 분류 항목: {stale}"
    # 모든 경로가 이 분류대로 판정된다 (예: 정적 화면의 잡이 경로가 heavy 경로를 가리지 않음)
    for (m, path), cls in routeclass.ROUTE_CLASSES.items():
        sample = re.sub(r"\{[^}:]+\}", "x1", path).replace("{path:path}", "a/b")
        assert routeclass.classify(m, sample) == cls, (m, path)
    # heavy 경로는 모두 하위 프로세스 앱에 있다
    heavy_app = build_heavy_app(make_settings(), store)
    in_child = _app_routes(heavy_app)
    heavy = {k for k, v in routeclass.ROUTE_CLASSES.items() if v == routeclass.HEAVY}
    assert heavy <= in_child, sorted(heavy - in_child)
    # 표에 없는 경로는 heavy (안전한 쪽)
    assert routeclass.classify("POST", "/api/v1/projects/x/new-thing") == routeclass.HEAVY
    assert routeclass.classify("HEAD", "/api/v1/projects/x/snapshots/y/rows") == routeclass.HEAVY
    # 리뷰가 짚은 경로: 분석 제출·문서 저장·업로드 상세는 heavy
    for m, p in (("POST", "/api/v1/projects/p/analyses"), ("PUT", "/api/v1/projects/p/docs/mapping"),
                 ("GET", "/api/v1/projects/p/uploads/u"), ("GET", "/api/v1/projects/p/workspace")):
        assert routeclass.is_heavy(m, p), (m, p)


def test_light_guard_refuses_at_runtime():
    from server.data import load_snapshot, mark_light_request, reset_light_request

    token = mark_light_request()
    try:
        with pytest.raises(ApiError) as exc:
            load_snapshot(None, uuid.uuid4(), uuid.uuid4())
        assert exc.value.code == "heavy_in_light_route"
    finally:
        reset_light_request(token)


@pytest.fixture
def env(store):  # noqa: F811
    e = build_env(store)
    yield e
    e.close()


PARAMS = {"kind": "mapping", "hypothesis_id": "H1", "analysis_id": "a1"}


def _fill(path: str, ids: dict) -> str:
    return re.sub(r"\{([^}:]+)\}", lambda m: ids.get(m.group(1), PARAMS.get(m.group(1), str(uuid.uuid4()))), path)


def test_light_routes_never_decode_data(env, migrated_schema, monkeypatch):  # noqa: F811
    guard = LightGuard(monkeypatch)
    user = env.register("light@example.org")
    pid = user.post(API + "/projects", json={"name": "p"}).json()["id"]
    with ingest_worker(env.store):
        with S1_SAV.open("rb") as fh:
            first = user.post(f"{API}/projects/{pid}/uploads", files={"file": ("s1.sav", fh, "application/octet-stream")})
        assert first.status_code == 202, first.text  # (3) 계정 모드: 구조를 계산하지 않고 바로 202
        assert first.json()["status"] in ("queued", "running", "done")
        up = upload_and_wait(user, pid, "s1.sav", S1_SAV.read_bytes())
    assert up.status_code == 200 and up.json()["status"] == "done", up.text
    sid = up.json()["snapshot"]["id"]
    uid = up.json()["upload"]["id"]
    before_heavy = dict(guard.calls)
    assert guard.calls.get("Store.get_snapshot", 0) >= 1  # heavy 경로(GET uploads/{id})는 자료를 풂 — 감시가 작동함
    jobs = env.store.list_jobs(uuid.UUID(pid))
    ids = {"project_id": pid, "snapshot_id": sid, "upload_id": uid, "job_id": str(jobs[0].id),
           "user_id": str(uuid.uuid4()), "run_id": str(uuid.uuid4())}
    light = [(m, p) for (m, p), c in routeclass.ROUTE_CLASSES.items()
             if c == routeclass.LIGHT and (m, p) not in STATIC_ONLY]
    seen = 0
    for method, path in sorted(light):
        if (method, path) in {("DELETE", "/api/v1/projects/{project_id}"), ("DELETE", "/api/v1/auth/me"),
                              ("POST", "/api/v1/auth/logout"), ("POST", "/api/v1/auth/logout-all"),
                              ("POST", "/api/v1/projects/{project_id}/uploads")}:
            continue  # 아래에서 따로 (흐름을 끊는 경로) / 위에서 이미 부름
        url = _fill(path, ids)
        r = user.request(method, url, json={} if method in ("POST", "PUT", "PATCH", "DELETE") else None)
        assert r.status_code < 500, (method, path, r.status_code, r.text[:300])
        seen += 1
    assert seen >= 30
    assert guard.hits == [], guard.hits
    # 지우기도 light (DB CASCADE)
    r = user.request("DELETE", f"{API}/projects/{pid}", json={})
    assert r.status_code == 200
    assert guard.hits == []
    assert guard.calls != {} and before_heavy


def test_change_history_cap(env, migrated_schema, monkeypatch):  # noqa: F811
    import server.app as app_mod

    monkeypatch.setattr(app_mod, "MAX_LOG_OPERATIONS", 6)
    monkeypatch.setattr(app_mod, "MAX_LOG_ROW_OPERATIONS", 2)
    user = env.register("hist@example.org")
    pid = user.post(API + "/projects", json={"name": "p"}).json()["id"]
    with ingest_worker(env.store):
        up = upload_and_wait(user, pid, "d.csv", b"a,b\n1,2\n3,4\n5,6\n", "text/csv")
    sid = up.json()["snapshot"]["id"]
    P = f"{API}/projects/{pid}/snapshots"

    def ch(s, ops):
        return user.post(f"{P}/{s}/changes", json={"operator": "t", "operations": ops})

    meta = [{"op": "set_label", "params": {"column": "a", "label": f"L{i}"}, "reason": "r"} for i in range(4)]
    r = ch(sid, meta)
    assert r.status_code == 201, r.text
    sid = r.json()["snapshot_id"]
    row = [{"op": "replace_values", "params": {"column": "a", "mapping": [[1, 9]]}, "reason": "r"},
           {"op": "replace_values", "params": {"column": "b", "mapping": [[2, 8]]}, "reason": "r"}]
    r = ch(sid, row)
    assert r.status_code == 201, r.text
    sid = r.json()["snapshot_id"]
    n_snap = len(env.store.list_snapshots(uuid.UUID(pid)))
    # 전체 7 > 6
    r = ch(sid, meta[:1])
    assert r.status_code == 422 and r.json()["error"]["code"] == "change_history_full", r.text
    assert r.json()["error"]["detail"]["operations"] == 7
    # 열을 훑는 작업 3 > 2 (전체는 한도 안이 되도록 전체 한도를 늘림)
    monkeypatch.setattr(app_mod, "MAX_LOG_OPERATIONS", 100)
    r = ch(sid, row[:1])
    assert r.status_code == 422 and r.json()["error"]["detail"]["row_operations"] == 3
    # 영향 미리 보기도 같은 한도
    r = user.post(f"{P}/{sid}/changes/impact", json={"operator": "t", "operations": row[:1]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "change_history_full"
    assert len(env.store.list_snapshots(uuid.UUID(pid))) == n_snap  # 저장하지 않음
    # 메타 작업은 아직 됨
    assert ch(sid, meta[:1]).status_code == 201
