"""server 테스트 공용 도구 (T-16b).

- DB 가 필요한 테스트는 store 테스트와 같은 방식으로 ``ANALYSIS03_TEST_DSN`` 을 쓴다
  (tests/store_fixtures.py 의 픽스처; 설정되지 않으면 이유와 함께 건너뜀). DSN 은 저장소에 적지 않는다.
- ``api``: 테스트용 설정(무작위 토큰, 포트 8765)과 store 로 만든 앱의 TestClient.
  기본 머리글에 토큰과 ``Host: 127.0.0.1:8765`` 를 넣는다. 응답은 모두 ``api.responses`` 에 모아
  오류 본문 검사(경로·SQL·DSN 이 없음)에 쓴다.
- ``fake_opener``: 구글 시트 내려받기 대신 부르는 가짜 opener (불린 URL 을 기록).
- T-32: ``store`` 는 MemoryKeyStore 로 연다 (store_fixtures). ``api`` 는 끝날 때 모든 응답에 데이터 키가 없는지도 본다.
- T-43: 업로드 읽기는 워커의 작업 ``ingest`` 다. ``api`` 는 업로드 읽기만 하는 워커 스레드(``ingest_worker``)를 함께
  돌린다 (분석 작업은 건드리지 않음 — 테스트가 run_once 로 직접 돌린다). 그래서 작은 파일의 POST uploads 는 예전처럼
  201 을 받는다.
"""

from __future__ import annotations

import contextlib
import secrets
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from store_fixtures import all_keys, key_forms, migrated_schema, pg_dsn, pg_schema, store  # noqa: F401

from server.app import create_app
from server.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
S1_SAV = ROOT / "golden" / "synthetic" / "s1" / "syn_a.sav"
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
API = "/api/v1"
JSON = {"Content-Type": "application/json"}


class RecordingClient(TestClient):
    """보낸 요청의 응답을 모두 모은다 (오류 본문 검사용)."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.responses: list = []

    def request(self, *args, **kwargs):  # type: ignore[override]
        resp = super().request(*args, **kwargs)
        self.responses.append(resp)
        return resp


class FakeOpener:
    def __init__(self, body: bytes = b"a,b\n1,2\n") -> None:
        self.calls: list[str] = []
        self.body = body

    def __call__(self, url: str, timeout: float):
        self.calls.append(url)
        body = self.body

        class _Resp:
            status = 200
            headers = {"Content-Type": "text/csv", "Content-Length": str(len(body))}

            def __init__(self):
                self._data = body

            def read(self, n=-1):
                out, self._data = (self._data, b"") if n < 0 else (self._data[:n], self._data[n:])
                return out

        return _Resp()


def make_settings(**kw) -> Settings:
    return Settings(token=secrets.token_urlsafe(32), port=PORT, **kw)


def make_client(st, settings: Settings | None = None, opener=None) -> RecordingClient:
    settings = settings or make_settings()
    app = create_app(settings, st, gsheet_opener=opener)
    client = RecordingClient(app, base_url=BASE, raise_server_exceptions=False)
    client.headers.update({"Authorization": f"Bearer {settings.token}"})
    client.settings = settings
    return client


@pytest.fixture
def fake_opener() -> FakeOpener:
    return FakeOpener()


# 오류 응답에 나오면 안 되는 것 (stack trace, 파일 경로, SQL, DSN·드라이버 정보)
# (경로·DSN 의 실제 값은 실행할 때 더한다: 저장소 위치, 홈 폴더, DSN 과 그 각 항목, 스키마 이름)
LEAK_MARKERS = ("Traceback", 'File "', "site-packages", ".py", "SELECT ", "INSERT ", "UPDATE ", "DELETE FROM",
                "psycopg", "SQLSTATE", "dbname", "host=", "port=", "user=", "a03_test_", "postgres",
                str(ROOT), str(Path.home()))
REQUIRED_HEADERS = {"x-content-type-options": "nosniff", "cache-control": "no-store"}


def assert_clean_responses(responses, secrets_: tuple[str, ...] = (), error_markers: tuple[str, ...] = ()) -> int:
    """모든 응답에 보안 머리글이 있고 secrets_ (DSN 전체, 스키마, 토큰) 가 없으며, 모든 오류 응답이 한 가지
    형식이고 새는 정보(LEAK_MARKERS + error_markers: DSN 항목 값 등)가 없는지. 오류 응답 수를 돌려준다."""
    errors = 0
    for resp in responses:
        for k, v in REQUIRED_HEADERS.items():
            assert resp.headers.get(k) == v, (resp.request.url, k)
        assert "default-src 'none'" in resp.headers.get("content-security-policy", "")
        text = resp.text if resp.headers.get("content-type", "").startswith("application/json") else ""
        for s in secrets_:
            assert s not in text, resp.request.url
        if resp.status_code < 400:
            continue
        errors += 1
        body = resp.json()
        assert set(body) == {"error"} and set(body["error"]) == {"code", "message", "detail"}, body
        assert isinstance(body["error"]["code"], str) and body["error"]["code"]
        for marker in LEAK_MARKERS + tuple(error_markers):
            assert marker not in text, (resp.request.url, marker, text[:500])
    return errors


@contextlib.contextmanager
def ingest_worker(st, poll_interval: float = 0.02):
    """업로드 읽기(ingest) 작업만 처리하는 워커 스레드 (T-43)."""
    from server.worker import INGEST_JOB, make_worker

    worker = make_worker(st, worker_id="test-ingest-worker", kinds=(INGEST_JOB,))
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                job = worker.run_once()
            except Exception:  # noqa: BLE001 — 저장소가 닫히는 중 등
                job = None
            if job is None:
                stop.wait(poll_interval)

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    try:
        yield worker
    finally:
        stop.set()
        thread.join(5)


@pytest.fixture
def api(store, fake_opener, pg_dsn, migrated_schema):  # noqa: F811
    client = make_client(store, opener=fake_opener)
    client.store = store
    with client, ingest_worker(store):
        yield client
    # T-32: 데이터 키 (16진수·base64 모양) 도 어떤 응답에도 나오면 안 된다
    key_texts = tuple(f for k in all_keys(store.keystore) for f in key_forms(k) if isinstance(f, str))
    assert_clean_responses(client.responses, (pg_dsn, migrated_schema, client.settings.token, *key_texts),
                           dsn_secrets(pg_dsn))


def dsn_secrets(dsn: str) -> tuple[str, ...]:
    """DSN 문자열과 그 항목 값들 (오류 본문에 나오면 안 됨)."""
    parts = [p.split("=", 1)[1] for p in dsn.split() if "=" in p]
    return (dsn, *[p for p in parts if len(p) >= 4])


def post_json(client, path: str, body) -> object:
    return client.post(API + path, json=body)


def upload_file(client, project_id: str, path: Path, name: str | None = None):
    with path.open("rb") as fh:
        return client.post(f"{API}/projects/{project_id}/uploads",
                           files={"file": (name or path.name, fh, "application/octet-stream")})
