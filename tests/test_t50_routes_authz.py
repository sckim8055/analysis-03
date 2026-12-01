"""T-50 §3: 프로젝트 권한 — 앱의 라우터에서 경로를 **모두** 꺼내 확인한다 (손으로 적은 경로 목록 없음).

1. ``project_id`` 가 든 모든 경로·메서드를 다른 사용자로 부르면 404 이고, 본문이 없는 프로젝트의 404 와 같다
   (다른 사람의 프로젝트가 있는지 알 수 없음). 피해자의 프로젝트·자료는 그대로다.
2. 그 경로들은 모두 한 곳의 소유자 검사 ``project_guard`` 의존성을 거친다 (다른 라우터에 경로를 더하면 실패).
3. 공개 경로(아래 PUBLIC — 예외 목록)를 뺀 모든 ``/api`` 경로는 로그인 없이 401 ``login_required``.
4. 목록은 자기 것만.
새 경로를 더하면 이 시험이 저절로 그 경로도 부른다.
"""

from __future__ import annotations

import re
import uuid

import pytest
from accounts_fixtures import API, build_env
from t54_helpers import upload_and_wait
from fastapi.routing import APIRoute
from server_fixtures import S1_SAV
from store_fixtures import migrated_schema, pg_dsn, pg_schema, store  # noqa: F401

# 로그인 없이 받는 경로 (예외 목록). 그 밖의 모든 /api 경로는 401 이어야 한다.
PUBLIC = {
    ("GET", "/api/v1/health"), ("GET", "/api/v1/legal"), ("POST", "/api/v1/session"),
    ("GET", "/api/v1/auth/config"), ("POST", "/api/v1/auth/signup"), ("POST", "/api/v1/auth/verify"),
    ("POST", "/api/v1/auth/resend-verification"), ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/code/request"), ("POST", "/api/v1/auth/code/login"),
    ("POST", "/api/v1/auth/password/reset-request"), ("POST", "/api/v1/auth/password/reset"),
    ("POST", "/api/v1/auth/verify/peek"), ("POST", "/api/v1/auth/password/reset/peek"),  # T-53
}
PARAM_VALUES = {"kind": "mapping", "hypothesis_id": "h1", "analysis_id": "a1"}


def _routes(app):
    """앱의 모든 API 경로 (포함한 라우터를 펼침; FastAPI 의 iter_route_contexts)."""
    from fastapi.routing import iter_route_contexts

    out = []
    for ctx in iter_route_contexts(app.fastapi.routes):
        route = ctx.route
        if not isinstance(route, APIRoute):
            continue
        for method in sorted((ctx.methods or set()) - {"HEAD", "OPTIONS"}):
            out.append((method, ctx.path, route))
    assert out, "경로를 하나도 찾지 못함 (FastAPI 구조가 바뀜?)"
    return out


def _fill(path: str, project_id: str) -> str:
    def one(m):
        name = m.group(1).split(":")[0]
        if name == "project_id":
            return project_id
        return PARAM_VALUES.get(name, str(uuid.uuid4()))

    return re.sub(r"\{([^}]+)\}", one, path)


def _call(client, method: str, url: str):
    if method in ("POST", "PUT", "PATCH", "DELETE"):
        return client.request(method, url, json={})
    return client.request(method, url)


@pytest.fixture
def env(store):  # noqa: F811
    e = build_env(store)
    yield e
    e.close()


def test_every_project_route_is_owner_only(env, migrated_schema):  # noqa: F811
    from server_fixtures import ingest_worker

    owner = env.register("owner@example.org")
    attacker = env.register("attacker@example.org")
    pid = owner.post(API + "/projects", json={"name": "victim"}).json()["id"]
    with ingest_worker(env.store):
        up = upload_and_wait(owner, pid, "s1.sav", S1_SAV.read_bytes())  # T-54: 계정 모드 업로드는 202 → GET 로 기다림
    assert up.status_code == 200 and up.json()["status"] == "done", up.text
    before = owner.get(f"{API}/projects/{pid}/uploads").json()
    missing_pid = str(uuid.uuid4())

    routes = [r for r in _routes(env.app) if "{project_id}" in r[1]]
    assert len(routes) >= 40  # 지금 경로 수 (줄면 무언가 빠진 것)
    checked = 0
    for method, path, route in routes:
        # (2) 한 곳의 소유자 검사를 거치는지 (구조)
        calls = [d.call.__name__ for d in route.dependant.dependencies]
        assert "project_guard" in calls, f"{method} {path}: project_guard 를 거치지 않음"
        # (1) 다른 사용자 → 404, 없는 프로젝트와 같은 본문
        got = _call(attacker, method, _fill(path, pid))
        ref = _call(attacker, method, _fill(path, missing_pid))
        assert got.status_code == 404, (method, path, got.status_code, got.text[:200])
        assert got.json() == ref.json(), (method, path)
        checked += 1
    assert checked == len(routes)
    # 피해자의 것은 그대로
    assert owner.get(f"{API}/projects/{pid}").status_code == 200
    assert owner.get(f"{API}/projects/{pid}/uploads").json() == before
    # (4) 목록은 자기 것만
    assert attacker.get(API + "/projects").json() == {"projects": []}
    assert [p["id"] for p in owner.get(API + "/projects").json()["projects"]] == [pid]


def test_every_api_route_needs_login_except_public_list(env, migrated_schema):  # noqa: F811
    anon = env.client()
    seen_public = set()
    for method, path, _route in _routes(env.app):
        if not path.startswith("/api/"):
            continue
        r = _call(anon, method, _fill(path, str(uuid.uuid4())))
        if (method, path) in PUBLIC:
            seen_public.add((method, path))
            assert r.status_code != 401 or path == "/api/v1/auth/login", (method, path, r.status_code)
            continue
        assert r.status_code == 401, (method, path, r.status_code, r.text[:200])
        assert r.json()["error"]["code"] == "login_required"
    assert seen_public == PUBLIC  # 예외 목록에 없는 경로가 남아 있지 않음


def test_admin_routes_refuse_normal_users(env, migrated_schema):  # noqa: F811
    user = env.register("someone@example.org")
    admin_routes = [r for r in _routes(env.app) if r[1].startswith("/api/v1/admin/")]
    assert len(admin_routes) >= 7
    for method, path, _route in admin_routes:
        r = _call(user, method, _fill(path, str(uuid.uuid4())))
        assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden", (method, path, r.text)
