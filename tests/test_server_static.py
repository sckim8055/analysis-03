"""T-16b 서버: DB 없이 도는 검사.

- OpenAPI 스키마 파일(packages/server/openapi.json)이 앱과 같은지 (낡으면 실패;
  다시 만들기: ``uv run python -m server.openapi``)
- 서버 패키지에 통계·SQL 이 없는지 (numpy/scipy import, ``execute(`` — 워커의 ``runner.execute(`` 하나만
  허용 — SQL 키워드)
- 127.0.0.1 이 아닌 주소 거부, 설정 검사, CORS (기본 없음; 설정한 개발 출처만, ``*``·자격 증명 없음)
- 본문을 흘려 받는 도중에 한도를 넘으면 더 읽지 않고 413 (ASGI 를 직접 불러 읽은 조각 수를 센다)
- 덧붙인 패키지 도우미: runner.seed, dataprep.snapshot_io, reporting.catalog 의 표시 순서
"""

from __future__ import annotations

import asyncio
import re
import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from server_fixtures import API, BASE, S1_SAV

from dataprep import DataprepError, read_sav
from dataprep.canonical import dataset_canonical_bytes
from dataprep.snapshot_io import dataset_from_bytes, rows_page
from reporting.catalog import apply_display_order, display_order
from runner.seed import PROCESS_SEED_MAX, needs_seed, request_seed
from server.app import NonLocalBind, create_app
from server.middleware import SecurityMiddleware
from server.openapi import SCHEMA_PATH, schema_text
from server.settings import Settings, SettingsError
from statcore.process import derive_seed

SERVER_SRC = Path(__file__).resolve().parents[1] / "packages" / "server" / "src" / "server"


def _settings(**kw) -> Settings:
    return Settings(token=secrets.token_urlsafe(32), port=8765, **kw)


# ---------------------------------------------------------------------------
# OpenAPI, 소스 검사
# ---------------------------------------------------------------------------
def test_openapi_schema_is_fresh():
    committed = SCHEMA_PATH.read_text(encoding="utf-8")
    assert committed == schema_text(), "openapi.json 이 낡음: uv run python -m server.openapi"
    paths = __import__("json").loads(committed)["paths"]
    assert len(paths) >= 20 and all(p.startswith(API) for p in paths)


SQL_RE = re.compile(r"\b(SELECT\s.+\sFROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|CREATE\s+(TABLE|INDEX|SCHEMA)|"
                    r"DROP\s+(TABLE|SCHEMA)|ALTER\s+TABLE|TRUNCATE\s|psycopg|cursor\()", re.IGNORECASE)


def test_server_package_has_no_statistics_and_no_sql():
    files = sorted(SERVER_SRC.rglob("*.py"))
    assert len(files) >= 8
    execute_calls = []
    for f in files:
        text = f.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(import|from)\s+(numpy|scipy|pandas)\b", text, re.M), f.name
        assert "np." not in text, f.name
        for m in re.finditer(r"[\w.]*execute\(", text):
            execute_calls.append((f.name, m.group(0)))
        assert not SQL_RE.search(text), (f.name, SQL_RE.search(text).group(0))
    # 분석 실행은 워커의 runner.execute 한 곳뿐 (SQL 실행 호출은 없음)
    assert execute_calls == [("worker.py", "runner.execute(")]


# ---------------------------------------------------------------------------
# 바인딩, 설정, CORS
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("host", ["0.0.0.0", "::", "localhost", "192.168.0.10", "::1", ""])
def test_non_local_bind_refused(host):
    with pytest.raises(NonLocalBind):
        create_app(_settings(host=host), store=None)


def test_settings_checks():
    for token in ("short", "x" * 31, "x" * 31 + " ", "가" * 40):
        with pytest.raises(SettingsError):
            Settings(token=token)
    for origin in ("*", "null", "http://evil.example.com", "https://localhost:5173", "http://localhost:5173/app"):
        with pytest.raises(SettingsError):
            _settings(cors_origins=(origin,))
    s = _settings(cors_origins=("http://localhost:5173",))
    assert s.allowed_hosts == {"127.0.0.1:8765", "localhost:8765"}
    # T-43: 접속 주소는 일회용 실행 코드만 (토큰 없음); 개발 모드에서만 예전 UI 용 #token= 도
    assert s.launch_url("CODE") == "http://127.0.0.1:8765/#launch=CODE" and s.token not in s.launch_url("CODE")
    dev = _settings(dev=True)
    assert dev.launch_url("CODE") == f"http://127.0.0.1:8765/#token={dev.token}&launch=CODE"
    assert s.token not in repr(s)


def test_cors_only_for_configured_dev_origin():
    s = _settings(cors_origins=("http://localhost:5173",))
    with TestClient(create_app(s, store=None), base_url=BASE) as c:
        r = c.options(f"{API}/health", headers={"Origin": "http://localhost:5173",
                                                 "Access-Control-Request-Method": "GET"})
        assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
        assert "access-control-allow-credentials" not in r.headers
        r = c.get(f"{API}/health", headers={"Origin": "http://localhost:5173"})
        assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
        r = c.get(f"{API}/health", headers={"Origin": "http://evil.example.com"})
        assert "access-control-allow-origin" not in r.headers
        r = c.options(f"{API}/projects", headers={"Origin": "http://evil.example.com",
                                                   "Access-Control-Request-Method": "GET"})
        assert r.headers.get("access-control-allow-origin") != "*"
        assert c.get(f"{API}/projects", headers={"Origin": "http://localhost:5173"}).status_code == 401


# ---------------------------------------------------------------------------
# 흘려 받는 본문의 크기 한도
# ---------------------------------------------------------------------------
def test_streamed_body_stops_reading_at_limit():
    s = _settings(max_upload_bytes=100_000)
    app = create_app(s, store=None)
    mw = SecurityMiddleware(app, s)  # 앱 안의 것과 같은 설정 (직접 불러 읽은 조각을 센다)
    limit = mw.limit_for("/api/v1/projects/x/uploads")
    chunk = b"x" * 8192
    total_chunks = 1000  # 8 MB — 한도의 수십 배
    pulled = 0

    async def receive():
        nonlocal pulled
        pulled += 1
        return {"type": "http.request", "body": chunk, "more_body": pulled < total_chunks}

    sent = []

    async def send(message):
        sent.append(message)

    pid = "00000000-0000-4000-8000-000000000000"
    scope = {"type": "http", "method": "POST", "path": f"/api/v1/projects/{pid}/uploads", "raw_path": b"",
             "query_string": b"", "root_path": "", "scheme": "http", "server": ("127.0.0.1", 8765),
             "headers": [(b"host", b"127.0.0.1:8765"), (b"authorization", f"Bearer {s.token}".encode()),
                         (b"content-type", b"multipart/form-data; boundary=zz")]}

    async def run():
        # 프로젝트 확인 전에 본문을 읽는 경로를 쓰려고, 본문을 바로 읽는 작은 ASGI 앱으로 감싼다
        async def reader(scope, receive, send):
            while True:
                m = await receive()
                if not m.get("more_body"):
                    break
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"read all"})

        await SecurityMiddleware(reader, s)(scope, receive, send)

    asyncio.run(run())
    assert sent[0]["status"] == 413
    assert pulled == limit // len(chunk) + 1 < total_chunks  # 한도를 넘는 조각에서 멈춤
    assert b"read all" not in b"".join(m.get("body", b"") for m in sent)
    headers = dict(sent[0]["headers"])
    assert headers[b"x-content-type-options"] == b"nosniff" and headers[b"cache-control"] == b"no-store"


def test_declared_length_refused_without_reading():
    s = _settings(max_upload_bytes=1000)
    pulled = 0

    async def receive():
        nonlocal pulled
        pulled += 1
        return {"type": "http.request", "body": b"", "more_body": False}

    sent = []

    async def send(m):
        sent.append(m)

    async def app(scope, receive, send):  # pragma: no cover - 불리면 안 됨
        raise AssertionError("앱까지 오면 안 됨")

    scope = {"type": "http", "method": "POST", "path": "/api/v1/projects/x/uploads", "query_string": b"",
             "headers": [(b"host", b"localhost:8765"), (b"authorization", f"Bearer {s.token}".encode()),
                         (b"content-type", b"multipart/form-data; boundary=zz"),
                         (b"content-length", b"999999999")]}
    asyncio.run(SecurityMiddleware(app, s)(scope, receive, send))
    assert sent[0]["status"] == 413 and pulled == 0


# ---------------------------------------------------------------------------
# 덧붙인 패키지 도우미
# ---------------------------------------------------------------------------
def test_request_seed_range_and_determinism():
    assert request_seed(20261129, "p4") == 1 + derive_seed(20261129, "p4") % PROCESS_SEED_MAX
    g = {"variable": "gender", "value": 1.0}
    assert request_seed(5, "a", g) == request_seed(5, "a", {"variable": "gender", "value": 1})
    assert request_seed(5, "a", g) == 1 + derive_seed(5, "a", "gender", 1) % PROCESS_SEED_MAX
    assert request_seed(5, "a", {"variable": "gender", "value": 1.5}) == 1 + derive_seed(5, "a", "gender", "1.5") % PROCESS_SEED_MAX
    seeds = {request_seed(2**63 - 1, f"a{i}") for i in range(200)}
    assert len(seeds) == 200 and all(1 <= x <= 2**31 - 1 for x in seeds)
    assert needs_seed({"type": "process", "model": 4, "boot": 1000})
    assert not needs_seed({"type": "process", "model": 4, "boot": 1000, "seed": 3})
    assert not needs_seed({"type": "process", "model": 4, "boot": 0})
    assert not needs_seed({"type": "process", "model": 1})
    assert not needs_seed({"type": "correlations", "boot": 1000})


def test_snapshot_bytes_round_trip():
    _up, ds = read_sav(S1_SAV)
    data = dataset_canonical_bytes(ds)
    back = dataset_from_bytes(data)
    assert back == ds and dataset_canonical_bytes(back) == data
    for bad in (b"", b"not json", b'{"format": "other"}', data.replace(b'"row_ids":[1,', b'"row_ids":[7,', 1),
                b'{"format":"dataprep.snapshot.v1","columns":[],"row_ids":[], "codebook":[],"excluded":[]}'):
        with pytest.raises(DataprepError) as e:
            dataset_from_bytes(bad)
        assert e.value.code == "snapshot_decode_error"
    page = rows_page(ds, 318, 500)
    assert page["total"] == 320 and [r["row_id"] for r in page["rows"]] == [319, 320]
    with pytest.raises(DataprepError):
        rows_page(ds, 0, 501)


def test_display_order_survives_canonical_sort():
    from statcore import serialize

    result = {"tables": [{"id": "b", "cells": [{"row": ["z"], "col": "2", "value": 1}, {"row": ["a"], "col": "2", "value": 3},
                                               {"row": ["a"], "col": "10", "value": 2}]},
                         {"id": "a", "cells": [{"row": ["x"], "col": "c", "value": 4}]}]}
    order = display_order(result)
    shuffled = {"tables": [{"id": "a", "cells": result["tables"][1]["cells"]},
                           {"id": "b", "cells": sorted(result["tables"][0]["cells"], key=lambda c: (c["row"], c["col"]))}]}
    assert apply_display_order(shuffled, order) == result
    assert apply_display_order(shuffled, None) is shuffled
    assert serialize  # 실제 결과의 정규 직렬화 경로는 test_server_e2e 가 확인한다
