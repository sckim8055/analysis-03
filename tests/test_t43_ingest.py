"""T-43 (2), (7 일부): 업로드 읽기의 메모리 증폭 막기, 읽기를 워커로 옮기기, 스냅숏 캐시, 업로드를 디스크에 평문으로
쓰지 않기, 재현 패키지의 임시 .sav.

보안 검토의 실험을 작은 규모로 되풀이한다: 희소 xlsx (2000 열 머리글 + 행마다 마지막 열 한 칸), zsav 폭탄
(행 × 열이 큼), 예산을 넘는 CSV. 최대 메모리는 하위 프로세스에서 tracemalloc / 주소 공간 제한(RLIMIT_AS)으로 잰다.
"""

from __future__ import annotations

import io
import json
import os
import struct
import subprocess
import sys
import textwrap
import zipfile
from pathlib import Path

import pytest

import dataprep
from dataprep import DataprepError, limits, read_csv_bytes, read_sav_bytes, read_xlsx_bytes

ROOT = Path(__file__).resolve().parents[1]
SYN_A = ROOT / "golden" / "synthetic" / "s1" / "syn_a.sav"


# ---------------------------------------------------------------------------
# 하위 프로세스 측정 도구
# ---------------------------------------------------------------------------

_MEASURE = textwrap.dedent("""
    import json, sys, tracemalloc
    import dataprep
    from dataprep import limits
    kind, path, overrides = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
    for k, v in overrides.items():
        setattr(limits, k, v)
    data = open(path, "rb").read()
    reader = {"csv": dataprep.read_csv_bytes, "xlsx": dataprep.read_xlsx_bytes, "sav": dataprep.read_sav_bytes}[kind]
    tracemalloc.start()
    out = {}
    try:
        _raw, ds = reader(data)
        out = {"ok": True, "rows": ds.n_rows, "cols": len(ds.names)}
    except dataprep.DataprepError as exc:
        out = {"ok": False, "code": exc.code}
    out["peak"] = tracemalloc.get_traced_memory()[1]
    print(json.dumps(out))
""")


def _measure(kind: str, path: Path, **overrides) -> dict:
    proc = subprocess.run([sys.executable, "-I", "-c", _MEASURE, kind, str(path), json.dumps(overrides)],
                          capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _sparse_xlsx(path: Path, cols: int, rows: int) -> Path:
    """보안 검토 mk_sparse_xlsx.py: 머리글 cols 칸 + 행마다 마지막 열(cols)에만 값 하나."""
    from openpyxl.utils import get_column_letter

    ct = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
          'content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
          'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/'
          'workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
          '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-'
          'officedocument.spreadsheetml.worksheet+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/'
            '2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    wb = ('<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
          '2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
          '<sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>')
    wbrels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/'
              '2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/'
              '2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
    last = get_column_letter(cols)
    head = '<row r="1">' + "".join(f'<c r="{get_column_letter(i)}1" t="inlineStr"><is><t>c{i}</t></is></c>'
                                   for i in range(1, cols + 1)) + "</row>"
    body = "".join(f'<row r="{r}"><c r="{last}{r}"><v>1</v></c></row>' for r in range(2, rows + 2))
    sheet = ('<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/'
             f'spreadsheetml/2006/main"><sheetData>{head}{body}</sheetData></worksheet>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", wbrels)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return path


# ---------------------------------------------------------------------------
# XLSX
# ---------------------------------------------------------------------------


def test_reviewer_sparse_xlsx_2000_columns_refused_at_first_row(tmp_path):
    p = _sparse_xlsx(tmp_path / "sparse.xlsx", 2000, 20_000)  # 보안 검토 sparse20k (264 kB → 2.4 GB 였음)
    out = _measure("xlsx", p)
    assert out == {"ok": False, "code": "too_many_columns", "peak": out["peak"]}
    assert out["peak"] < 64 * 1024 * 1024, out


def test_sparse_xlsx_within_columns_but_over_cell_budget_refused_before_values(tmp_path):
    p = _sparse_xlsx(tmp_path / "sparse.xlsx", 1000, 6000)  # 1000 열 × 6000 행 = 600 만 셀 > 500 만
    out = _measure("xlsx", p)
    assert out["ok"] is False and out["code"] == "too_many_cells", out
    assert out["peak"] < 64 * 1024 * 1024, out
    # 같은 모양이 예산 안이면 읽고, 저장하는 셀 수는 예산 안이다
    small = _sparse_xlsx(tmp_path / "small.xlsx", 50, 400)
    _raw, ds = read_xlsx_bytes(small.read_bytes())
    assert ds.n_rows == 400 and len(ds.names) == 50 and ds.column("c50") == [1.0] * 400


def test_xlsx_dense_padding_limit(monkeypatch, tmp_path):
    """값이 없는(서식만 있는) 칸이 멀리 있어도 행마다 그 칸까지 빈 칸을 만들기 전에 거부한다."""
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["a", "b"])
    for i in range(50):
        ws.append([i, i])
        ws.cell(row=i + 2, column=900).number_format = "0.00"  # 값 없는 서식 칸
    buf = io.BytesIO()
    wb.save(buf)
    _raw, ds = read_xlsx_bytes(buf.getvalue())
    assert ds.names == ["a", "b"] and ds.n_rows == 50  # 서식 칸은 열이 되지 않음
    monkeypatch.setattr(limits, "MAX_XLSX_DENSE_CELLS", 10_000)
    with pytest.raises(DataprepError) as e:
        read_xlsx_bytes(buf.getvalue())
    assert e.value.code == "too_many_cells" and e.value.details["max_dense_cells"] == 10_000


def test_xlsx_member_size_counted_not_declared(monkeypatch, tmp_path):
    p = _sparse_xlsx(tmp_path / "s.xlsx", 10, 2000)
    data = p.read_bytes()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        sheet_size = zf.getinfo("xl/worksheets/sheet1.xml").file_size
    monkeypatch.setattr(limits, "MAX_XLSX_MEMBER_BYTES", sheet_size - 1)
    with pytest.raises(DataprepError) as e:
        read_xlsx_bytes(data)
    assert e.value.code == "xlsx_too_large_uncompressed"
    assert e.value.details["member"] == "xl/worksheets/sheet1.xml" and e.value.details["bytes_read"] >= sheet_size
    # 적힌 크기를 줄여 속인 zip (중앙 디렉터리·지역 머리글의 uncompressed size) 도 거부된다
    monkeypatch.setattr(limits, "MAX_XLSX_MEMBER_BYTES", 256 * 1024 * 1024)
    lied = bytearray(data)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        off = zf.getinfo("xl/worksheets/sheet1.xml").header_offset
    lied[off + 22:off + 26] = struct.pack("<I", 10)  # 지역 머리글
    pos = 0
    while (pos := bytes(lied).find(b"PK\x01\x02", pos)) >= 0:  # 중앙 디렉터리
        name_len = struct.unpack("<H", lied[pos + 28:pos + 30])[0]
        if bytes(lied[pos + 46:pos + 46 + name_len]) == b"xl/worksheets/sheet1.xml":
            lied[pos + 24:pos + 28] = struct.pack("<I", 10)
        pos += 4
    with pytest.raises(DataprepError) as e:
        read_xlsx_bytes(bytes(lied))
    assert e.value.code in ("not_xlsx", "xlsx_parse_error", "formula_without_value", "xlsx_too_large_uncompressed")


def test_xlsx_doctype_refused():
    """XML 엔티티 폭탄(billion laughs)·외부 엔티티: DOCTYPE 이 있는 항목은 읽지 않는다."""
    import openpyxl

    wb = openpyxl.Workbook()
    wb.active.append(["a"])
    buf = io.BytesIO()
    wb.save(buf)
    src = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            body = src.read(info.filename)
            if info.filename == "xl/worksheets/sheet1.xml":
                i = body.index(b"<worksheet")
                body = body[:i] + b'<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;">]>' + body[i:]
            dst.writestr(info.filename, body)
    with pytest.raises(DataprepError) as e:
        read_xlsx_bytes(out.getvalue())
    assert e.value.code == "xlsx_parse_error" and "DOCTYPE" in e.value.message


def test_xlsx_sheet_name_reported_by_reader():
    import openpyxl

    wb = openpyxl.Workbook()
    wb.active.title = "첫 시트"
    wb.active.append(["a"])
    wb.active.append([1])
    wb.create_sheet("둘째").append(["b"])
    buf = io.BytesIO()
    wb.save(buf)
    raw, _ds = read_xlsx_bytes(buf.getvalue())
    assert raw.sheet == "첫 시트"
    raw, ds = read_xlsx_bytes(buf.getvalue(), sheet="둘째")
    assert raw.sheet == "둘째" and ds.names == ["b"]


# ---------------------------------------------------------------------------
# SAV / ZSAV
# ---------------------------------------------------------------------------


def _zsav(tmp_path: Path, rows: int, cols: int) -> bytes:
    import numpy as np
    import pandas as pd
    import pyreadstat

    df = pd.DataFrame({f"v{i}": np.zeros(rows) for i in range(cols)})
    p = tmp_path / "z.zsav"
    pyreadstat.write_sav(df, str(p), compress=True)
    data = p.read_bytes()
    assert data[:4] == b"$FL3"
    return data


def test_zsav_rejected_by_metadata_before_values(monkeypatch, tmp_path):
    import pyreadstat

    data = _zsav(tmp_path, 2000, 20)  # 4 만 셀 (zlib 로 아주 작음)
    real = pyreadstat.read_sav

    def guarded(*a, **k):
        if not k.get("metadataonly"):
            raise AssertionError("값을 읽기 전에 거부해야 함")
        return real(*a, **k)

    monkeypatch.setattr(pyreadstat, "read_sav", guarded)
    monkeypatch.setattr(limits, "MAX_CELLS", 39_999)
    with pytest.raises(DataprepError) as e:
        read_sav_bytes(data)
    assert e.value.code == "too_many_cells" and e.value.details["cells"] == 40_000
    monkeypatch.setattr(limits, "MAX_CELLS", 5_000_000)
    monkeypatch.setattr(limits, "MAX_SAV_DATA_BYTES", 2000 * 20 * 8 - 1)  # 압축을 푼 자료 크기
    with pytest.raises(DataprepError) as e:
        read_sav_bytes(data)
    assert e.value.code == "sav_too_large"


def test_zsav_without_row_count_refused(tmp_path):
    data = bytearray(_zsav(tmp_path, 100, 3))
    data[80:84] = struct.pack("<i", -1)  # 머리글의 ncases = -1 (알 수 없음)
    with pytest.raises(DataprepError) as e:
        read_sav_bytes(bytes(data))
    assert e.value.code == "sav_unbounded"


def test_sav_bomb_shape_refused_cheaply(tmp_path):
    """보안 검토 bomb.sav 모양 (2만 행 × 2000 열 zsav; 191 kB → 3.1 GB 였음) 을 작게: 열 수로 먼저 거부."""
    data = _zsav(tmp_path, 50, 1001)
    out_path = tmp_path / "bomb.zsav"
    out_path.write_bytes(data)
    out = _measure("sav", out_path)
    assert out["ok"] is False and out["code"] == "too_many_columns" and out["peak"] < 32 * 1024 * 1024


def test_sav_still_reads_golden_file():
    _raw, ds = read_sav_bytes(SYN_A.read_bytes())
    assert ds.n_rows == 320


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


def test_csv_stops_at_budget_with_small_peak(tmp_path):
    """예산을 넘는 CSV 는 예산을 넘는 순간 멈춘다 (최대 메모리는 파일 크기가 아니라 예산을 따른다)."""
    p = tmp_path / "big.csv"
    with p.open("w") as fh:
        fh.write(",".join(f"c{j}" for j in range(100)) + "\n")
        for i in range(20_000):  # 200 만 셀 (약 8 MB)
            fh.write(",".join(str(1_000_000 + i * 100 + j) for j in range(100)) + "\n")
    out = _measure("csv", p, MAX_CELLS=50_000)
    assert out["ok"] is False and out["code"] == "too_many_cells", out
    full = _measure("csv", p)  # 기본 예산 안이면 읽는다
    assert full["ok"] is True and full["rows"] == 20_000
    assert out["peak"] < full["peak"] / 4, (out, full)


def test_csv_blank_rows_count_and_are_shared():
    with pytest.raises(DataprepError) as e:
        read_csv_bytes(b"a\n" + b"\n" * 300_000 + b"1\n")  # 중간 빈 행 30 만 개 → 행 한도
    assert e.value.code == "too_many_rows"
    _raw, ds = read_csv_bytes(b"a,b\n1,2\n\n\n3,4\n\n\n\n")
    assert ds.n_rows == 4 and ds.column("a") == [1.0, None, None, 3.0]


def test_peak_memory_bound_at_the_limit_under_address_space_limit(tmp_path):
    """예산을 꽉 채운 (값이 모두 다른) CSV 를 주소 공간 제한 아래에서 읽는다 (readers 모듈 문서의 상한).

    상한 = 64 MB + 파일 바이트 × 4 + 셀 × PEAK_BYTES_PER_CELL. 시험은 예산을 40 만 셀로 낮춰 같은 코드로 잰다
    (기본 예산 500 만 셀의 실측: 값이 모두 다른 최악 586 MB, 같은 값이 반복되는 설문 자료 195 MB — T-43 보고서).
    """
    if not sys.platform.startswith("linux"):
        pytest.skip("RLIMIT_AS 측정은 Linux 에서만")
    from dataprep.readers import PEAK_BYTES_PER_CELL

    cells = 400_000
    cols = 400
    p = tmp_path / "limit.csv"
    with p.open("w") as fh:
        fh.write(",".join(f"c{j}" for j in range(cols)) + "\n")
        for i in range(cells // cols):
            fh.write(",".join(str(1_000_000 + i * cols + j) for j in range(cols)) + "\n")
    script = textwrap.dedent(f"""
        import resource, sys
        import dataprep
        from dataprep import limits
        limits.MAX_CELLS = {cells}
        data = open({str(p)!r}, "rb").read()
        def vm():
            for line in open("/proc/self/status"):
                if line.startswith("VmSize:"):
                    return int(line.split()[1]) * 1024
        bound = 64 * 1024 * 1024 + len(data) * 4 + {cells} * {PEAK_BYTES_PER_CELL}
        resource.setrlimit(resource.RLIMIT_AS, (vm() + bound, vm() + bound))
        _raw, ds = dataprep.read_csv_bytes(data)
        assert ds.n_rows * len(ds.names) == {cells}
        from dataprep.canonical import dataset_canonical_bytes
        payload = dataset_canonical_bytes(ds)
        print("ok", len(payload))
    """)
    proc = subprocess.run([sys.executable, "-I", "-c", script], capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0 and proc.stdout.startswith("ok"), proc.stderr[-2000:]


# ---------------------------------------------------------------------------
# 서버: 읽기는 워커에서, 202 와 상태, 예전 201 계약, 캐시, 메모리 안에서만 받기
# ---------------------------------------------------------------------------
from server_fixtures import (  # noqa: E402,F401
    API,
    S1_SAV,
    api,
    fake_opener,
    ingest_worker,
    make_client,
    migrated_schema,
    pg_dsn,
    pg_schema,
    store,
    upload_file,
)


def _pid(client) -> str:
    return client.post(f"{API}/projects", json={"name": "업로드"}).json()["id"]


def test_upload_is_not_parsed_in_api_process(store, monkeypatch, fake_opener):  # noqa: F811
    import server.data as sdata

    calls = []

    def no_parse(*a, **k):
        calls.append(1)
        raise AssertionError("API 프로세스에서 업로드를 읽음")

    client = make_client(store, opener=fake_opener)  # 워커 없음
    with client:
        pid = _pid(client)
        with monkeypatch.context() as m:
            for name in ("read_csv_bytes", "read_xlsx_bytes", "read_sav_bytes", "read_google_sheet"):
                m.setattr(dataprep, name, no_parse)
            m.setattr(sdata, "read_upload_bytes", no_parse)
            r = client.post(f"{API}/projects/{pid}/uploads?wait=0", files={"file": ("a.csv", b"x,y\n1,2\n", "text/csv")})
            g = client.post(f"{API}/projects/{pid}/uploads?wait=0",
                            json={"google_sheet_url": "https://docs.google.com/spreadsheets/d/abcdefghijklmnopqrstuvwxyz0123456789ABCD/edit"})
        assert calls == []
        assert r.status_code == 202, r.text
        body = r.json()
        assert set(body) == {"upload", "job_id", "status", "status_url"} and body["status"] == "queued"
        assert body["status_url"] == f"{API}/projects/{pid}/uploads/{body['upload']['id']}"
        assert g.status_code == 202 and g.json()["upload"]["kind"] == "gsheet"
        st = client.get(body["status_url"]).json()
        assert st["status"] == "queued" and st["snapshot"] is None and st["structure"] is None
        job = store.get_job(body["job_id"])
        assert job.kind == "ingest" and job.payload == {"upload_id": body["upload"]["id"]}  # 평문 payload 는 id 만
        from server.worker import make_worker

        worker = make_worker(store, worker_id="w", kinds=("ingest",))
        while worker.run_once() is not None:
            pass
        done = client.get(body["status_url"]).json()
        assert done["status"] == "done" and done["error"] is None
        assert done["structure"]["columns"] == ["x", "y"] and done["snapshot"]["n_rows"] == 1
        assert {"upload", "snapshot", "snapshot_created", "encoding", "structure"} <= set(done)
        gs = client.get(f"{API}/projects/{pid}/uploads/{g.json()['upload']['id']}").json()
        assert gs["status"] == "done" and gs["structure"]["columns"] == ["a", "b"]


def test_small_upload_keeps_old_201_contract_and_422_errors(api):
    pid = _pid(api)
    r = upload_file(api, pid, S1_SAV)
    assert r.status_code == 201, r.text
    body = r.json()
    assert {"upload", "snapshot", "snapshot_created", "encoding", "structure"} <= set(body)
    assert body["status"] == "done" and body["upload"]["status"] == "done"
    import hashlib

    assert body["upload"]["sha256"] == hashlib.sha256(S1_SAV.read_bytes()).hexdigest()  # 평문 내용 해시 (T-43 6)
    bad = api.post(f"{API}/projects/{pid}/uploads", files={"file": ("bad.csv", b'a,b\n"x,1\n', "text/csv")})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "csv_parse_error"
    ups = api.get(f"{API}/projects/{pid}/uploads").json()["uploads"]
    failed = [u for u in ups if u["status"] == "failed"]
    assert len(failed) == 1
    detail = api.get(f"{API}/projects/{pid}/uploads/{failed[0]['id']}").json()
    assert detail["status"] == "failed" and detail["error"]["code"] == "csv_parse_error"
    ctrl = api.post(f"{API}/projects/{pid}/uploads", files={"file": ("c.csv", b"a,b\x01c\n1,2\n", "text/csv")})
    assert ctrl.status_code == 422 and ctrl.json()["error"]["code"] == "invalid_header"
    assert ctrl.json()["error"]["detail"]["control_characters"] == ["2"]


def test_upload_body_stays_in_memory(api, monkeypatch):
    """multipart 본문이 1 MB 를 넘어도 임시 파일(디스크)로 넘어가지 않는다 (T-43 7)."""
    import tempfile

    def no_disk(*a, **k):
        raise AssertionError("업로드가 디스크 임시 파일로 넘어감")

    monkeypatch.setattr(tempfile, "TemporaryFile", no_disk)
    monkeypatch.setattr(tempfile, "NamedTemporaryFile", no_disk)
    pid = _pid(api)
    big = b"a,b\n" + b"1234567,7654321\n" * 200_000  # 3.2 MB
    r = api.post(f"{API}/projects/{pid}/uploads", files={"file": ("big.csv", big, "text/csv")})
    assert r.status_code == 201, r.text[:500]
    assert r.json()["snapshot"]["n_rows"] == 200_000


def test_snapshot_cache_decodes_once_and_is_cleared_on_delete(api, monkeypatch):
    import server.data as sdata

    pid = _pid(api)
    sid = upload_file(api, pid, S1_SAV).json()["snapshot"]["id"]
    cache = api.app.state.snapshot_cache
    cache.clear()
    count = {"n": 0}
    real = sdata.dataset_from_bytes

    def counting(data):
        count["n"] += 1
        return real(data)

    monkeypatch.setattr(sdata, "dataset_from_bytes", counting)
    for _ in range(3):
        assert api.get(f"{API}/projects/{pid}/snapshots/{sid}").status_code == 200
        assert api.get(f"{API}/projects/{pid}/snapshots/{sid}/rows?limit=5").status_code == 200
        assert api.get(f"{API}/projects/{pid}/workspace").status_code == 200
    assert count["n"] == 1 and len(cache) == 1
    assert api.delete(f"{API}/projects/{pid}", headers={"Content-Type": "application/json"}).status_code == 200
    assert len(cache) == 0


def test_snapshot_cache_is_bounded():
    import uuid

    from server.data import SnapshotCache

    c = SnapshotCache(max_entries=2, max_bytes=100)
    pid = uuid.uuid4()
    c.put((pid, 1, "a"), "s1", 40)
    c.put((pid, 2, "b"), "s2", 40)
    c.put((pid, 3, "c"), "s3", 40)  # 항목 수 한도 → 가장 오래된 것 버림
    assert c.get((pid, 1, "a")) is None and c.get((pid, 3, "c")) == "s3" and len(c) == 2
    c.put((pid, 4, "d"), "s4", 90)  # 크기 한도
    assert c.size_bytes <= 100 and c.get((pid, 4, "d")) == "s4"
    c.put((pid, 5, "e"), "s5", 101)  # 한도보다 큰 항목은 두지 않음
    assert c.get((pid, 5, "e")) is None
    other = uuid.uuid4()
    c.put((other, 1, "x"), "o", 1)
    c.drop_project(pid)
    assert len(c) == 1 and c.get((other, 1, "x")) == "o"


def test_repro_temp_sav_is_private_and_removed(monkeypatch):
    import numpy as np
    import pyreadstat

    from repro import savfile

    seen = {}
    real = pyreadstat.write_sav

    def spy(df, path, **kw):
        seen["path"] = path
        seen["mode"] = os.stat(os.path.dirname(path)).st_mode & 0o777
        return real(df, path, **kw)

    monkeypatch.setattr(pyreadstat, "write_sav", spy)
    data = savfile.write_sav_bytes([savfile.SavColumn("v1", np.arange(5, dtype=float), "", {}, "scale", "F8.2")])
    assert data[:4] == b"$FL2"
    assert not os.path.exists(seen["path"]) and not os.path.exists(os.path.dirname(seen["path"]))
    if os.name != "nt":  # Windows 는 POSIX 권한 비트가 없다 (폴더 권한은 사용자 프로필의 ACL 을 따름)
        assert seen["mode"] == 0o700
    if os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK):
        assert seen["path"].startswith("/dev/shm/")  # 메모리 파일 시스템


def test_shred_overwrites_before_delete(tmp_path, monkeypatch):
    from repro.savfile import shred_and_remove

    d = tmp_path / "x"
    d.mkdir()
    f = d / "data.sav"
    f.write_bytes(b"SECRET" * 100)
    seen = []
    real_remove = os.remove

    def spy_remove(path):
        with open(path, "rb") as fh:
            seen.append(fh.read())
        real_remove(path)

    monkeypatch.setattr(os, "remove", spy_remove)
    shred_and_remove(str(d))
    assert not d.exists() and seen == [b"\x00" * 600]
