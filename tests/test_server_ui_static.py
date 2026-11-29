"""T-38 정적 UI 내보내기 (DB 없이): 임시 dist 폴더로 / 와 SPA 대체, 보안 머리글, 경로 조작 차단."""

from __future__ import annotations

import json
import os
import secrets

import pytest
from fastapi.testclient import TestClient
from server_fixtures import BASE

from server.app import create_app
from server.openapi import schema
from server.settings import Settings
from server.static import STATIC_CSP

INDEX = b"<!doctype html><title>analysis-03</title><script type=module src=/assets/app.js></script>"
SECRET = b"outside-secret-content"


@pytest.fixture
def dist(tmp_path):
    root = tmp_path / "dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_bytes(INDEX)
    (root / "assets" / "app.js").write_bytes(b"console.log('ui');")
    (root / "assets" / "style.css").write_bytes(b"body{}")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_bytes(SECRET)
    (tmp_path / "secret.txt").write_bytes(SECRET)
    os.symlink(outside / "secret.txt", root / "link.txt")
    os.symlink(outside, root / "linkdir")
    return root


def _client(web_dist):
    settings = Settings(token=secrets.token_urlsafe(32), port=8765, web_dist=web_dist)
    client = TestClient(create_app(settings, store=None), base_url=BASE, raise_server_exceptions=False)
    return client, settings


def _is_index(resp) -> bool:
    return resp.status_code == 200 and resp.content == INDEX


def test_serves_index_assets_and_spa_fallback_without_token(dist):
    client, _ = _client(dist)
    root = client.get("/")
    assert _is_index(root) and root.headers["content-type"].startswith("text/html")
    assert root.headers["content-security-policy"] == STATIC_CSP
    assert root.headers["x-content-type-options"] == "nosniff"
    assert root.headers["referrer-policy"] == "no-referrer"
    js = client.get("/assets/app.js")
    assert js.status_code == 200 and js.content == b"console.log('ui');"
    assert "javascript" in js.headers["content-type"]
    assert client.get("/assets/style.css").headers["content-type"].startswith("text/css")
    for path in ("/projects/1/analysis", "/deep/nested/route/", "/index.html"):
        assert _is_index(client.get(path)), path
    head = client.head("/assets/app.js")
    assert head.status_code == 200 and head.content == b""
    assert client.post("/", json={}).status_code in (404, 405)


def test_api_paths_keep_token_and_json_errors(dist):
    client, settings = _client(dist)
    assert client.get("/api/v1/projects").status_code == 401  # 정적 대체로 새지 않음
    health = client.get("/api/v1/health")
    assert health.status_code == 200 and "default-src 'none'" in health.headers["content-security-policy"]
    auth = {"Authorization": f"Bearer {settings.token}"}
    for path in ("/api/v1/nope", "/api", "/api/"):
        r = client.get(path, headers=auth)
        assert r.status_code in (401, 404) and r.content != INDEX, path
        assert r.json()["error"]["code"] in ("not_found", "unauthorized")


@pytest.mark.parametrize("path", [
    "/..%2fsecret.txt", "/..%2F..%2Fsecret.txt", "/%2e%2e/secret.txt", "/assets/%2e%2e/%2e%2e/secret.txt",
    "/C:/Windows/win.ini", "/..%5csecret.txt", "/assets/%00app.js",
])
def test_path_traversal_refused(dist, path):
    client, _ = _client(dist)
    r = client.get(path)
    assert r.status_code == 404 and SECRET not in r.content, (path, r.status_code)
    assert r.json()["error"]["code"] == "not_found"
    assert r.headers["x-content-type-options"] == "nosniff"


def _asgi_get(app, path: str, raw: bytes) -> tuple[int, bytes]:
    """클라이언트의 URL 정규화 없이 ASGI 앱을 직접 부른다 (절대 경로·이중 빗금 그대로)."""
    import asyncio

    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http",
             "path": path, "raw_path": raw, "query_string": b"", "root_path": "",
             "headers": [(b"host", b"127.0.0.1:8765")], "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8765)}
    asyncio.run(app(scope, receive, send))
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return status, body


@pytest.mark.parametrize("path, raw", [
    ("//etc/passwd", b"//etc/passwd"),
    ("/../secret.txt", b"/../secret.txt"),
    ("/assets/../../secret.txt", b"/assets/../../secret.txt"),
    ("/ok", b"/..%2fsecret.txt"),  # 서버가 푼 경로와 원래 바이트가 달라도 원래 바이트로 막는다
])
def test_absolute_and_dot_paths_refused_at_asgi_level(dist, path, raw):
    settings = Settings(token=secrets.token_urlsafe(32), port=8765, web_dist=dist)
    status, body = _asgi_get(create_app(settings, store=None), path, raw)
    assert status == 404 and SECRET not in body


def test_symlinks_are_ignored(dist):
    client, _ = _client(dist)
    for path in ("/link.txt", "/linkdir/secret.txt"):
        r = client.get(path)
        assert SECRET not in r.content and _is_index(r), path  # 없는 파일로 보고 index.html


def test_host_check_still_applies(dist):
    client, _ = _client(dist)
    r = client.get("/", headers={"Host": "evil.example:8765"})
    assert r.status_code == 400 and INDEX not in r.content


def test_absent_dist_means_api_only(tmp_path):
    client, _ = _client(tmp_path / "missing")
    assert client.get("/").status_code == 404
    assert client.get("/api/v1/health").status_code == 200
    client2, _ = _client(None)
    assert client2.get("/index.html").status_code == 404
    file_not_dir = tmp_path / "file"
    file_not_dir.write_bytes(b"x")
    client3, _ = _client(file_not_dir)
    assert client3.get("/").status_code == 404


def test_static_routes_not_in_openapi(dist, monkeypatch):
    paths = json.loads(json.dumps(schema()))["paths"]
    assert all(p.startswith("/api/") for p in paths)


def test_index_symlink_is_not_followed(tmp_path):
    root = tmp_path / "dist"
    root.mkdir()
    (tmp_path / "real.html").write_bytes(SECRET)
    os.symlink(tmp_path / "real.html", root / "index.html")
    client, _ = _client(root)
    r = client.get("/")
    assert r.status_code == 404 and SECRET not in r.content
