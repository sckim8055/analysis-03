"""T-43 (3)–(7): 제어 문자와 내보내기, 처리하지 못한 예외, 시작 흐름(일회용 실행 코드), 평문 메타데이터, 수식 주입·
boot 상한·scrypt·Windows 키 저장 범위.
"""

from __future__ import annotations

import io
import json
import logging
import os
import socket
import subprocess
import sys
import textwrap
import time
import uuid
import zipfile
from pathlib import Path

import openpyxl
import psycopg
import pytest
from docx import Document

from exporting import step_data_to_xlsx, tables_to_docx, tables_to_xlsx
from exporting.mapping_export import mapping_to_xlsx
from exporting.textsafe import REPLACEMENT, sanitize_table, xml_safe
from reporting.table import Cell, Column, Row, Table, formula_like, sanitize_spreadsheet, to_rows
from server_fixtures import (  # noqa: F401
    API,
    BASE,
    S1_SAV,
    api,
    fake_opener,
    make_settings,
    migrated_schema,
    pg_dsn,
    pg_schema,
    store,
    upload_file,
)
from store_fixtures import connect_raw

ROOT = Path(__file__).resolve().parents[1]
CTRL = "a\x00b\x01c\x0bd\x0ce\x1bf"  # 보안 검토 hostile.py 의 ctrl (제어 문자 5 개)


# ---------------------------------------------------------------------------
# (3) 제어 문자: 모든 xlsx·docx 작성기가 같은 정리기를 쓴다
# ---------------------------------------------------------------------------


def _table(text: str) -> Table:
    return Table(f"제목{text}", [Column("변수"), Column(f"값{text}")],
                 [Row((Cell(text), Cell("1.000", "t/r/c", 1.0, 3)))], [f"각주{text}"])


def test_xml_safe_replaces_each_illegal_character():
    out, n = xml_safe(CTRL + "\t\n\r" + "￾")
    assert n == 6 and out == "a" + "�b�c�d�e�f" + "\t\n\r" + REPLACEMENT


def test_tables_xlsx_and_docx_with_control_characters():
    table = _table(CTRL)
    buf = io.BytesIO()
    tables_to_xlsx([table], buf)  # 예전에는 IllegalCharacterError → 500
    ws = openpyxl.load_workbook(io.BytesIO(buf.getvalue())).worksheets[0]
    texts = [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str)]
    assert any(REPLACEMENT in t for t in texts)
    assert texts[-1] == "문서에 쓸 수 없는 제어 문자 20개를 '�'(U+FFFD)로 바꿈"  # 5 × (제목·머리글·칸·각주)
    buf = io.BytesIO()
    tables_to_docx([table], buf, interpretations=[CTRL])
    doc = Document(io.BytesIO(buf.getvalue()))
    paras = [p.text for p in doc.paragraphs]
    assert any(p == "문서에 쓸 수 없는 제어 문자 25개를 '�'(U+FFFD)로 바꿈" for p in paras)  # + 해석 문단 5
    assert any(REPLACEMENT in c.text for c in doc.tables[0]._cells)


def test_step_xlsx_and_mapping_xlsx_with_control_characters():
    step = {"data": [["row_id", "제외 사유", "v"], [1, None, CTRL]], "codebook": [["변수"]], "changelog": [["순번"]],
            "meta": [["항목", "값"], ["rows", 1]]}
    buf = io.BytesIO()
    step_data_to_xlsx(step, buf)
    wb = openpyxl.load_workbook(io.BytesIO(buf.getvalue()))
    assert wb["data"].cell(2, 3).value == xml_safe(CTRL)[0]
    meta = {r[0].value: r[1].value for r in wb["meta"].iter_rows(min_row=2)}
    assert meta["sanitized_characters"] == 5 and "5개" in meta["note"]
    mapping = {"variables": [{"name": "x", "type": "X", "label": CTRL,
                              "sub_factors": [{"name": "x", "items": [{"name": "x1", "reverse": False}]}]}]}
    buf = io.BytesIO()
    mapping_to_xlsx(mapping, buf)
    ws = openpyxl.load_workbook(io.BytesIO(buf.getvalue())).worksheets[0]
    assert ws.cell(2, 5).value == xml_safe(CTRL)[0] and "5개" in ws.cell(4, 1).value


def test_sanitize_table_keeps_sources_and_numbers():
    t = sanitize_table(_table("ok"))
    assert t == _table("ok")  # 바꿀 것이 없으면 같은 표 (각주도 더하지 않음)
    cell = sanitize_table(_table(CTRL)).rows[0].cells[1]
    assert cell.source == "t/r/c" and cell.value == 1.0 and cell.decimals == 3


def test_control_characters_in_names_rejected_at_upload_and_recode():
    import dataprep
    from dataprep import DataprepError

    for header in (b"a,b\x01c\n1,2\n", b'a,"b\nc"\n1,2\n', b"a,\tb\n1,2\n"):
        with pytest.raises(DataprepError) as e:
            dataprep.read_csv_bytes(header)
        assert e.value.code == "invalid_header" and e.value.details["control_characters"] == ["2"]
    _raw, ds = dataprep.read_csv_bytes(b"a,b\n" + CTRL.replace("\x00", "").encode() + b",2\n")
    assert ds.column("a") == [CTRL.replace("\x00", "")]  # 값의 제어 문자는 받는다 (내보내기에서 바꿈)
    log = dataprep.ChangeLog(base=ds)
    with pytest.raises(DataprepError):
        log.recode_to_new_column("b", "new\x07", {2.0: 1.0})


def test_server_exports_with_control_characters_in_values(api):
    """보안 검토 mk_csv3.py / ctrl.csv: 셀 값·값 레이블의 제어 문자로 tables.xlsx / tables.docx / step.xlsx 가 500 이었다."""
    pid = api.post(f"{API}/projects", json={"name": "ctrl"}).json()["id"]
    rows = "".join(f"{1 + i % 2},{'메모' + chr(1) + str(i)}\n" for i in range(40))
    up = api.post(f"{API}/projects/{pid}/uploads", files={"file": ("c.csv", ("g,note\n" + rows).encode(), "text/csv")})
    assert up.status_code == 201, up.text
    sid = up.json()["snapshot"]["id"]
    ops = [{"op": "set_role", "params": {"column": "g", "role": "demographic"}},
           {"op": "set_value_labels", "params": {"column": "g", "labels": {"1": "남\x0b자", "2": "여\x1b자"}}}]
    sid = api.post(f"{API}/projects/{pid}/snapshots/{sid}/changes", json={"operations": ops}).json()["snapshot_id"]
    assert api.post(f"{API}/projects/{pid}/snapshots/{sid}/confirm-sample", json={}).json()["confirmed"]
    step = api.get(f"{API}/projects/{pid}/snapshots/{sid}/export.xlsx")
    assert step.status_code == 200
    sub = api.post(f"{API}/projects/{pid}/analyses", json={"sample_snapshot_id": sid, "analysis": {
        "id": "f", "request": {"type": "frequencies", "variables": ["g"]}}}).json()
    from server.worker import make_worker

    w = make_worker(api.store, worker_id="w-ctrl", kinds=("analysis",))
    while w.run_once() is not None:
        pass
    for name in ("tables.xlsx", "tables.docx"):
        r = api.post(f"{API}/projects/{pid}/exports/{name}", json={"run_ids": [sub["run_id"]]})
        assert r.status_code == 200, (name, r.text[:300])
        assert zipfile.ZipFile(io.BytesIO(r.content)).testzip() is None


# ---------------------------------------------------------------------------
# (7) 수식 주입: 앞 공백·제어 문자, 전각 기호, quotePrefix / CSV 의 작은따옴표
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("text,risky", [
    ("=1+1", True), ("\t=1+1", True), ("  @SUM(1)", True), ("\x01+cmd", True), ("​-1+2", True),
    ("＝HYPERLINK(1)", True), ("＋1", True), ("－2", True), ("＠x", True), ("  ＝x", True),
    ("-3.21", False), ("+1.5", False), ("-3.210***", True), ("변수", False), ("", False), ("a=1", False),
])
def test_formula_like(text, risky):
    assert formula_like(text) is risky
    assert sanitize_spreadsheet(text) == ("'" + text if risky else text)


def test_xlsx_uses_quote_prefix_not_apostrophe():
    evil = ["\t=1+1", "＝SUM(1)", " @x", "-3.210***"]
    t = Table("t", [Column("a")], [Row((Cell(e),)) for e in evil], [])
    buf = io.BytesIO()
    tables_to_xlsx([t], buf)
    ws = openpyxl.load_workbook(io.BytesIO(buf.getvalue())).worksheets[0]
    for i, e in enumerate(evil, start=3):
        c = ws.cell(i, 1)
        assert c.value == e and c.quotePrefix and c.data_type == "s"
    assert to_rows(t)[2:] == [["'" + e] for e in evil]  # 글자 목록(CSV)은 작은따옴표를 그대로 붙인다


def test_boot_upper_bound_in_request_normalization():
    from repro import normalize_request
    from repro.errors import ReproError

    base = {"type": "process", "model": 4, "y": "y", "x": "x", "m": ["m"], "seed": 1}
    assert normalize_request({**base, "boot": 100_000})["boot"] == 100_000
    for boot in (100_001, 10_000_000):
        with pytest.raises(ReproError):
            normalize_request({**base, "boot": boot})


def test_scrypt_n_for_new_bundles_and_v1_still_readable(monkeypatch):
    import store.keybundle as kb

    keys = {uuid.uuid4(): os.urandom(32)}
    data = kb.wrap_keys(keys, "correct horse battery", dump_sha256=None)
    header = kb.read_header(data)
    assert header["format"] == "analysis-03.key-bundle.v2" and header["kdf"]["n"] == 2**17
    assert kb.unwrap_keys(data, "correct horse battery") == keys
    with pytest.raises(kb.KeyBundleError):
        kb.wrap_keys(keys, "correct horse battery", dump_sha256=None, scrypt_n=2**15)
    # T-32 형식(v1, n = 2**15) 의 묶음도 풀 수 있다
    with monkeypatch.context() as m:
        m.setattr(kb, "BUNDLE_FORMAT", kb.BUNDLE_FORMAT_V1)
        m.setattr(kb, "MIN_SCRYPT_N", 2**10)
        old = kb.wrap_keys(keys, "correct horse battery", dump_sha256=None, scrypt_n=2**15)
    assert kb.read_header(old)["format"] == "analysis-03.key-bundle.v1"
    assert kb.unwrap_keys(old, "correct horse battery") == keys


def test_windows_keystore_persists_local_machine_only():
    from store.keystore import WindowsCredentialKeyStore

    class Fake:
        persist = "enterprise"

        def __init__(self):
            self.d = {}

        def get_password(self, s, u):
            return self.d.get((s, u))

        def set_password(self, s, u, p):
            self.d[(s, u)] = p

        def delete_password(self, s, u):
            self.d.pop((s, u), None)

    fake = Fake()
    WindowsCredentialKeyStore(backend=fake)
    assert fake.persist == "local machine"


# ---------------------------------------------------------------------------
# (4) 처리하지 못한 예외: 한 가지 500 + 사고 번호, 로그에는 형식과 번호만
# ---------------------------------------------------------------------------
MARKER = "SECRET-CELL-VALUE-7f3a"


def test_error_shield_hides_message_and_traceback(caplog, capsys):
    from fastapi.testclient import TestClient

    from server.app import create_app

    settings = make_settings(web_dist=None)
    app = create_app(settings, store=None)

    def boom():
        raise RuntimeError(f"값 {MARKER} 때문에 실패")

    app.fastapi.add_api_route("/api/v1/boom", boom, methods=["GET"])
    caplog.set_level(logging.DEBUG)
    with TestClient(app, base_url=BASE, raise_server_exceptions=True) as c:  # 예외가 밖으로 나오지 않아야 함
        r = c.get(f"{API}/boom", headers={"Authorization": f"Bearer {settings.token}"})
    assert r.status_code == 500
    body = r.json()
    incident = body["error"]["detail"]["incident_id"]
    assert body == {"error": {"code": "internal_error", "message": f"내부 오류 (사고 번호 {incident})",
                              "detail": {"incident_id": incident}}}
    assert r.headers["x-content-type-options"] == "nosniff"
    logs = caplog.text + capsys.readouterr().err
    assert MARKER not in logs and "Traceback" not in logs
    assert "RuntimeError" in logs and incident in logs
    assert sum(1 for rec in caplog.records if incident in rec.getMessage()) == 1  # 한 번만 기록


def test_uvicorn_subprocess_prints_no_traceback(tmp_path):
    """실제 uvicorn (server.incident.uvicorn_log_config) 의 stderr·stdout 에 표지·traceback 이 없다."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    token = "t" * 40
    script = textwrap.dedent(f"""
        import uvicorn
        from server.app import create_app
        from server.incident import uvicorn_log_config
        from server.settings import Settings
        app = create_app(Settings(token={token!r}, port={port}, web_dist=None), store=None)
        def boom():
            raise ValueError({MARKER!r})
        async def aboom():
            raise KeyError({MARKER!r})
        app.fastapi.add_api_route("/api/v1/boom", boom, methods=["GET"])
        app.fastapi.add_api_route("/api/v1/aboom", aboom, methods=["GET"])
        uvicorn.run(app, host="127.0.0.1", port={port}, log_config=uvicorn_log_config())
    """)
    proc = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            env={**os.environ, "PYTHONUNBUFFERED": "1"})
    try:
        import httpx

        for _ in range(100):
            try:
                httpx.get(f"http://127.0.0.1:{port}/api/v1/health", headers={"Host": f"127.0.0.1:{port}"}, timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.1)
        hdr = {"Authorization": f"Bearer {token}", "Host": f"127.0.0.1:{port}"}
        for path in ("boom", "aboom"):
            r = httpx.get(f"http://127.0.0.1:{port}/api/v1/{path}?column={MARKER}", headers=hdr, timeout=5)
            assert r.status_code == 500 and MARKER not in r.text
    finally:
        proc.terminate()
        out, err = proc.communicate(timeout=20)
    text = out + err
    assert MARKER not in text, text[-3000:]
    assert "Traceback" not in text and "ValueError" in text and "KeyError" in text


def test_worker_failure_path_records_type_and_incident_only(caplog):
    from server.worker import error_formatter

    caplog.set_level(logging.DEBUG)
    err = error_formatter(ValueError(f"셀 {MARKER}"))
    assert set(err) == {"type", "message", "incident_id"} and MARKER not in json.dumps(err)
    assert MARKER not in caplog.text and err["incident_id"] in caplog.text
    from dataprep import DataprepError

    assert error_formatter(DataprepError("csv_parse_error", "CSV 형식 오류", {"line": 3})) == {
        "type": "DataprepError", "code": "csv_parse_error", "message": "CSV 형식 오류", "detail": {"line": 3}}


def test_worker_logging_drops_exc_info(capsys):
    from server.incident import install_worker_logging

    root = logging.getLogger()
    saved = (list(root.handlers), root.level)
    try:
        install_worker_logging()
        try:
            raise RuntimeError(MARKER)
        except RuntimeError:
            logging.getLogger("store.worker").exception("작업 실패")
        err = capsys.readouterr().err
    finally:
        for h in list(root.handlers):
            root.removeHandler(h)
        for h in saved[0]:
            root.addHandler(h)
        root.setLevel(saved[1])
    assert "작업 실패" in err and MARKER not in err and "Traceback" not in err


# ---------------------------------------------------------------------------
# (5) 시작 흐름: 소켓을 묶은 뒤에만 주소, 일회용 실행 코드 → 세션 토큰
# ---------------------------------------------------------------------------


class _Out(io.StringIO):
    pass


def test_no_url_when_port_is_taken():
    from server.__main__ import serve
    from server.app import create_app

    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        port = busy.getsockname()[1]
        settings = make_settings(web_dist=None).__class__(token="t" * 40, port=port, web_dist=None)
        app = create_app(settings, store=None)
        out, err = _Out(), _Out()
        ran = []
        code = serve(settings, app, run=lambda *a: ran.append(a), out=out, err=err)
    assert code == 2 and ran == []
    assert "http://" not in out.getvalue() + err.getvalue() and "포트를 쓸 수 없음" in err.getvalue()
    assert app.state.launch_codes.pending() == 0


def test_url_printed_after_bind_and_code_exchange():
    from fastapi.testclient import TestClient

    from server.__main__ import serve
    from server.app import create_app
    from server.settings import Settings

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    settings = Settings(token="t" * 40, port=port, web_dist=None)
    app = create_app(settings, store=None)
    out, err = _Out(), _Out()
    seen = {}

    def fake_run(app_, sock, settings_):
        seen["printed"] = out.getvalue()
        with socket.create_connection(("127.0.0.1", port), timeout=2):  # 이미 묶이고 listen 중
            seen["listening"] = True

    assert serve(settings, app, run=fake_run, out=out, err=err) == 0
    assert seen["listening"] and "/#launch=" in seen["printed"] and settings.token not in seen["printed"]
    code = seen["printed"].split("#launch=", 1)[1].split()[0]
    base = f"http://127.0.0.1:{port}"
    with TestClient(app, base_url=base) as c:
        assert c.get(f"{API}/projects").status_code == 401  # 코드만으로는 API 를 쓸 수 없음
        r = c.post(f"{API}/session", json={"code": code})
        assert r.status_code == 200 and r.json() == {"token": settings.token, "token_type": "Bearer"}
        again = c.post(f"{API}/session", json={"code": code})  # 두 번째는 거부
        assert again.status_code == 401 and again.json()["error"]["code"] == "invalid_launch_code"
        assert c.post(f"{API}/session", json={"code": "x" * 43}).status_code == 401
        assert c.post(f"{API}/session", data={"code": code}).status_code == 415  # 양식 POST (CSRF) 차단
        assert c.get(f"{API}/health", headers={"Authorization": f"Bearer {settings.token}"}).status_code == 200


def test_launch_code_expires_after_five_minutes():
    from server.session import LAUNCH_CODE_TTL_S, LaunchCodes

    now = [1000.0]
    codes = LaunchCodes(clock=lambda: now[0])
    assert LAUNCH_CODE_TTL_S == 300.0
    a, b = codes.issue(), codes.issue()
    now[0] += 299.0
    assert codes.redeem(a) is True and codes.redeem(a) is False
    now[0] += 2.0
    assert codes.redeem(b) is False  # 만료
    assert codes.redeem(None) is False and codes.redeem("") is False


def test_tokens_per_start_and_fixed_token_only_in_dev(monkeypatch):
    from server.settings import Settings, SettingsError

    monkeypatch.delenv("ANALYSIS03_TOKEN", raising=False)
    monkeypatch.delenv("ANALYSIS03_DEV", raising=False)
    monkeypatch.setenv("ANALYSIS03_KEYSTORE", "windows")
    a, b = Settings.from_env(), Settings.from_env()
    assert a.token != b.token and not a.dev
    monkeypatch.setenv("ANALYSIS03_TOKEN", "f" * 40)
    with pytest.raises(SettingsError, match="개발 모드"):
        Settings.from_env()
    monkeypatch.setenv("ANALYSIS03_DEV", "1")
    dev = Settings.from_env()
    assert dev.token == "f" * 40 and dev.dev and dev.fixed_token
    assert dev.launch_url("C").startswith(f"http://127.0.0.1:8765/#token={'f' * 40}&launch=C")
    with pytest.raises(SettingsError):
        Settings(token="f" * 40, fixed_token=True)


def test_dev_mode_prints_warning():
    from server.__main__ import serve
    from server.app import create_app
    from server.settings import Settings

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    settings = Settings(token="t" * 40, port=port, web_dist=None, dev=True)
    out, err = _Out(), _Out()
    assert serve(settings, create_app(settings, store=None), run=lambda *a: None, out=out, err=err) == 0
    assert "개발 모드" in err.getvalue() and f"#token={settings.token}&launch=" in out.getvalue()


# ---------------------------------------------------------------------------
# (6) 평문 메타데이터: 프로젝트·시트 이름 암호화, 해시는 HMAC, API 는 평문 해시
# ---------------------------------------------------------------------------
PROJECT_NAME = "기관명-프로젝트-9c1d"
SHEET = "응답자명단-시트-5e2b"


def _xlsx_bytes() -> bytes:
    wb = openpyxl.Workbook()
    wb.active.title = SHEET
    wb.active.append(["a", "b"])
    for i in range(5):
        wb.active.append([i, i % 2])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _all_raw_text(conn) -> str:
    from psycopg import sql

    tables = [r[0] for r in conn.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()").fetchall()]
    out = []
    for t in tables:
        out += [r[0] for r in conn.execute(sql.SQL("SELECT x::text FROM {} x").format(sql.Identifier(t))).fetchall()]
    return "\n".join(out)


def test_names_and_hashes_not_plaintext_at_rest(api, pg_dsn, migrated_schema):
    import hashlib

    pid = api.post(f"{API}/projects", json={"name": PROJECT_NAME}).json()["id"]
    data = _xlsx_bytes()
    up = api.post(f"{API}/projects/{pid}/uploads", files={"file": ("x.xlsx", data, "application/octet-stream")})
    assert up.status_code == 201, up.text
    body = up.json()
    plain = hashlib.sha256(data).hexdigest()
    assert body["upload"]["sha256"] == plain and body["upload"]["sheet"] == SHEET  # API 는 평문 해시·시트 이름
    sid = body["snapshot"]["id"]
    snap_sha = body["snapshot"]["sha256"]
    assert api.get(f"{API}/projects/{pid}/uploads").json()["uploads"][0]["sheet"] == SHEET
    assert api.get(f"{API}/projects").json()["projects"][0]["name"] == PROJECT_NAME
    ops = [{"op": "set_role", "params": {"column": "b", "role": "demographic"}}]
    sid2 = api.post(f"{API}/projects/{pid}/snapshots/{sid}/changes", json={"operations": ops}).json()["snapshot_id"]
    conf = api.post(f"{API}/projects/{pid}/snapshots/{sid2}/confirm-sample", json={}).json()
    run = api.post(f"{API}/projects/{pid}/analyses", json={"sample_snapshot_id": sid2, "analysis": {
        "id": "f", "request": {"type": "frequencies", "variables": ["b"]}}}).json()
    assert api.get(f"{API}/projects/{pid}/runs/{run['run_id']}").json()["run"]["sample_sha256"] == conf["sample_hash"]
    with connect_raw(pg_dsn, migrated_schema) as raw:
        text = _all_raw_text(raw)
        for secret in (PROJECT_NAME, SHEET, plain, snap_sha, conf["sample_hash"]):
            assert secret not in text, secret
            assert secret.encode().hex() not in text, secret
        details = [r[0] for r in raw.execute("SELECT detail FROM audit WHERE project_id = %s", (pid,)).fetchall()]
    assert not any("sheet" in d or "sha256" in d or "sample_hash" in d for d in details), details
    assert any("sha256_hmac" in d for d in details) and any("sample_hash_hmac" in d for d in details)


def test_migration_0003_converts_existing_rows(pg_dsn, pg_schema, tmp_path):
    """0002 까지의 자료 (평문 프로젝트 이름, 평문 해시, 감사 기록의 시트 이름) → 0003 + 데이터 단계."""
    import shutil

    from store import MemoryKeyStore, Store, encrypt_existing, migrate, sha256_hex, verify_store
    from store.migrate import load_migrations

    old_dir = tmp_path / "m"
    old_dir.mkdir()
    for m in load_migrations():
        if m.version <= 2:
            shutil.copy(Path(__import__("store").__file__).parent / "migrations" / m.name, old_dir / m.name)
    with psycopg.connect(pg_dsn) as conn:
        assert migrate(conn, pg_schema, migrations_dir=old_dir) == [1, 2]
    pid, uid, sid, rid = (uuid.uuid4() for _ in range(4))
    content = b"a\n1\n"
    payload = b"{}"
    sample = "5" * 64
    with connect_raw(pg_dsn, pg_schema) as raw:
        raw.execute("INSERT INTO project (id, name, settings, project_seed) VALUES (%s, %s, '{}'::jsonb, 1)",
                    (pid, PROJECT_NAME))
        raw.execute("INSERT INTO upload (id, project_id, kind, original_name, sha256, size_bytes, content) "
                    "VALUES (%s, %s, 'xlsx', %s, %s, %s, %s)", (uid, pid, b"x.xlsx", sha256_hex(content),
                                                                 len(content), content))
        import zlib

        raw.execute("INSERT INTO snapshot (id, project_id, step, sha256, payload, n_rows, n_cols) "
                    "VALUES (%s, %s, 0, %s, %s, 0, 0)", (sid, pid, sha256_hex(payload), zlib.compress(payload)))
        raw.execute("INSERT INTO analysis_run (id, project_id, sample_sha256, request, request_sha256, engine_version) "
                    "VALUES (%s, %s, %s, %s, %s, '0.1.0')", (rid, pid, sample, b"{}", "6" * 64))
        for action, detail in (("upload.add", {"upload_id": str(uid), "sha256": sha256_hex(content)}),
                               ("upload.ingest", {"upload_id": str(uid), "snapshot_id": str(sid), "sheet": SHEET,
                                                  "encoding": None, "kind": "xlsx"}),
                               ("snapshot.put", {"snapshot_id": str(sid), "sha256": sha256_hex(payload)}),
                               ("sample.confirm", {"snapshot_id": str(sid), "sample_hash": sample})):
            raw.execute("INSERT INTO audit (id, project_id, action, detail) VALUES (%s, %s, %s, %s::jsonb)",
                        (uuid.uuid4(), pid, action, json.dumps(detail)))
    ks = MemoryKeyStore()
    with psycopg.connect(pg_dsn) as conn:
        assert migrate(conn, pg_schema) == [3, 4, 5, 6, 7, 8]  # 0007 = T-54, 0006 = T-52, 0004 = 워커 생존 기록 (F9), 0005 = 계정 (T-50)
        report = encrypt_existing(conn, ks, pg_schema)
        assert report["hashes_protected"] == 3 and report["audit_rewritten"] == 4
        again = encrypt_existing(conn, ks, pg_schema)
        assert again["hashes_protected"] == 0 and again["audit_rewritten"] == 0 and again["values_encrypted"] == 0
    with connect_raw(pg_dsn, pg_schema) as raw:
        text = _all_raw_text(raw)
        for secret in (PROJECT_NAME, SHEET, sha256_hex(content), sha256_hex(payload), sample):
            assert secret not in text and secret.encode().hex() not in text, secret
    with Store(pg_dsn, schema=pg_schema, keystore=ks) as s:
        assert s.get_project(pid).name == PROJECT_NAME
        up = s.get_upload(uid)
        assert up.sha256 == sha256_hex(content) and up.meta == {"sheet": SHEET, "encoding": None}
        assert s.get_snapshot(sid).sha256 == sha256_hex(payload)
        assert s.get_snapshot_by_sha(pid, sha256_hex(payload)).id == sid
        assert s.get_run(rid).sample_sha256 == sample
        assert verify_store(s)["problems"] == []


def test_tampered_hmac_detected(store, raw_conn):  # noqa: F811
    from store import IntegrityError

    p = store.create_project("p")
    snap, _ = store.put_snapshot(p.id, b"payload", step=0, n_rows=1, n_cols=1)
    raw_conn.execute("UPDATE snapshot SET sha256 = %s WHERE id = %s", ("0" * 64, snap.id))
    with pytest.raises(IntegrityError, match="HMAC"):
        store.get_snapshot(snap.id)


@pytest.fixture
def raw_conn(pg_dsn, migrated_schema):  # noqa: F811
    with connect_raw(pg_dsn, migrated_schema) as conn:
        yield conn


def test_backup_doc_matches_reality():
    text = (ROOT / "docs" / "backup.md").read_text(encoding="utf-8")
    assert "`project.name`" in text and "HMAC" in text and "0003" in text
    assert "프로젝트 이름, 크기" not in text  # 예전 문구 (프로젝트 이름이 평문이라고 적었던 곳)
