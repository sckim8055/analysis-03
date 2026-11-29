"""T-04 리더 테스트: CSV·XLSX·SAV, 머리글 오류, 수식, 한도 (작은 파일은 모두 tmp_path 에 만든다)."""

from __future__ import annotations

import datetime
import hashlib
import io
import re
import time
import zipfile

import openpyxl
import pytest

from dataprep import DataprepError, limits, read_csv, read_csv_bytes, read_sav, read_xlsx, read_xlsx_bytes
from dataprep_fixtures import write_sav
from golden_runner import SYN

SYN_A = SYN / "s1" / "syn_a.sav"
SYN_A_COLUMNS = (
    ["id"]
    + [f"xa{i}" for i in range(1, 5)]
    + [f"xb{i}" for i in range(1, 5)]
    + [f"xc{i}" for i in range(1, 4)]
    + [f"m{i}" for i in range(1, 6)]
    + [f"w{i}" for i in range(1, 5)]
    + [f"y{i}" for i in range(1, 6)]
    + ["gender", "agegrp", "region", "nrm1", "nrm2", "nrm3"]
)


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


def test_csv_utf8_types_and_missing(tmp_path):
    p = tmp_path / "a.csv"
    p.write_bytes("a01,성별,메모,점수\n3,남,\"안녕, 하세요\",1.5\n, 여 ,x,2\n5,,,  \n".encode("utf-8"))
    raw, ds = read_csv(p)
    assert raw.kind == "csv" and raw.encoding == "utf-8" and raw.file_name == "a.csv"
    assert raw.data == p.read_bytes()
    assert re.fullmatch(r"[0-9a-f]{64}", raw.sha256)
    assert ds.names == ["a01", "성별", "메모", "점수"]
    assert ds.row_ids == [1, 2, 3]
    assert ds.column("a01") == [3.0, None, 5.0]
    assert ds.column("성별") == ["남", " 여 ", None]  # 문자열은 원문 그대로, 빈 칸은 None
    assert ds.column("메모") == ["안녕, 하세요", "x", None]
    assert ds.column("점수") == [1.5, 2.0, None]


def test_csv_strict_numeric_parsing():
    data = "a,b,c,d,e\n1,1,1,1,1\n2,nan,1e3,\"1,000\",inf\n".encode()
    _, ds = read_csv_bytes(data)
    assert ds.column("a") == [1.0, 2.0]
    assert ds.column("b") == ["1", "nan"]  # nan 은 숫자가 아니므로 열 전체가 문자열
    assert ds.column("c") == [1.0, 1000.0]
    assert ds.column("d") == ["1", "1,000"]
    assert ds.column("e") == ["1", "inf"]


def test_csv_bom_and_cp949_detection():
    text = "번호,성별,만족도\n1,남자,4\n2,여자,5\n"
    raw, ds = read_csv_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
    assert raw.encoding == "utf-8-sig"
    assert ds.names == ["번호", "성별", "만족도"]  # BOM 이 첫 이름에 남지 않음

    cp = text.encode("cp949")
    with pytest.raises(UnicodeDecodeError):
        cp.decode("utf-8")  # 정말 UTF-8 이 아닌 바이트인지 확인
    raw, ds = read_csv_bytes(cp, "korean.csv")
    assert raw.encoding == "cp949"
    assert ds.names == ["번호", "성별", "만족도"]
    assert ds.column("성별") == ["남자", "여자"]
    assert ds.column("만족도") == [4.0, 5.0]


def test_csv_encoding_override():
    text = "이름,값\n가,1\n"
    _, ds = read_csv_bytes(text.encode("euc-kr"), encoding="euc-kr")
    assert ds.names == ["이름", "값"]
    raw, ds = read_csv_bytes(b"\xef\xbb\xbf" + text.encode(), encoding="utf-8")
    assert raw.encoding == "utf-8-sig" and ds.names == ["이름", "값"]
    with pytest.raises(DataprepError) as e:
        read_csv_bytes(text.encode("cp949"), encoding="utf-8")
    assert e.value.code == "decode_failed"
    with pytest.raises(DataprepError) as e:
        read_csv_bytes(text.encode(), encoding="latin-1")
    assert e.value.code == "unsupported_encoding"


def test_csv_undetectable_encoding():
    with pytest.raises(DataprepError) as e:
        read_csv_bytes(b"a,b\n\xff\xfe\xff,1\n")
    assert e.value.code == "encoding_undetected"


def test_csv_header_errors_listed_not_renamed():
    with pytest.raises(DataprepError) as e:
        read_csv_bytes("a,b,a,,c, ,b\n1,2,3,4,5,6,7\n".encode())
    assert e.value.code == "invalid_header"
    assert e.value.details["duplicates"] == {"a": ["1", "3"], "b": ["2", "7"]}
    assert e.value.details["empty"] == ["4", "6"]


def test_csv_duplicate_after_nfc():
    nfd = "가"  # '가' 의 NFD
    with pytest.raises(DataprepError) as e:
        read_csv_bytes(f"가,{nfd}\n1,2\n".encode())
    assert e.value.details["duplicates"] == {"가": ["1", "2"]}


def test_csv_row_longer_than_header_is_error():
    with pytest.raises(DataprepError) as e:
        read_csv_bytes(b"a,b\n1,2,3\n")
    assert e.value.code == "invalid_header" and e.value.details["empty"] == ["3"]


def test_csv_trailing_blank_rows_dropped_middle_kept():
    _, ds = read_csv_bytes(b"a,b\n1,2\n,\n3,4\n\n,\n")
    assert ds.row_ids == [1, 2, 3]
    assert ds.column("a") == [1.0, None, 3.0]


def test_csv_bad_quoting_and_empty():
    with pytest.raises(DataprepError) as e:
        read_csv_bytes(b'a,b\n"1"x,2\n')
    assert e.value.code == "csv_parse_error"
    with pytest.raises(DataprepError) as e:
        read_csv_bytes(b"")
    assert e.value.code == "empty_file"


# ---------------------------------------------------------------------------
# 한도 (작게 바꿔서 시험)
# ---------------------------------------------------------------------------


def test_limits_file_size(monkeypatch, tmp_path):
    monkeypatch.setattr(limits, "MAX_FILE_BYTES", 10)
    for call in (
        lambda: read_csv_bytes(b"a,b\n1,2\n3,4\n"),
        lambda: read_xlsx_bytes(b"x" * 11),
    ):
        with pytest.raises(DataprepError) as e:
            call()
        assert e.value.code == "file_too_large"
    p = tmp_path / "big.csv"
    p.write_bytes(b"a\n" + b"1\n" * 10)
    with pytest.raises(DataprepError) as e:
        read_csv(p)
    assert e.value.code == "file_too_large"
    with pytest.raises(DataprepError) as e:
        read_sav(SYN_A)
    assert e.value.code == "file_too_large"


def test_limits_rows_and_columns_csv(monkeypatch):
    monkeypatch.setattr(limits, "MAX_ROWS", 3)
    monkeypatch.setattr(limits, "MAX_COLUMNS", 3)
    _, ds = read_csv_bytes(b"a,b,c\n1,2,3\n1,2,3\n1,2,3\n\n\n")
    assert ds.n_rows == 3
    with pytest.raises(DataprepError) as e:
        read_csv_bytes(b"a,b,c\n1,2,3\n1,2,3\n1,2,3\n1,2,3\n")
    assert e.value.code == "too_many_rows"
    with pytest.raises(DataprepError) as e:
        read_csv_bytes(b"a,b,c,d\n1,2,3,4\n")
    assert e.value.code == "too_many_columns"


def test_limits_rows_and_columns_sav(monkeypatch):
    monkeypatch.setattr(limits, "MAX_ROWS", 319)
    with pytest.raises(DataprepError) as e:
        read_sav(SYN_A)
    assert e.value.code == "too_many_rows"
    monkeypatch.setattr(limits, "MAX_ROWS", 320)
    monkeypatch.setattr(limits, "MAX_COLUMNS", 31)
    with pytest.raises(DataprepError) as e:
        read_sav(SYN_A)
    assert e.value.code == "too_many_columns"


def _xlsx_bytes(rows, sheet_title="Sheet1") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_title
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_limits_rows_and_columns_xlsx(monkeypatch):
    monkeypatch.setattr(limits, "MAX_ROWS", 2)
    monkeypatch.setattr(limits, "MAX_COLUMNS", 2)
    _, ds = read_xlsx_bytes(_xlsx_bytes([["a", "b"], [1, 2], [3, 4]]))
    assert ds.n_rows == 2
    with pytest.raises(DataprepError) as e:
        read_xlsx_bytes(_xlsx_bytes([["a", "b"], [1, 2], [3, 4], [5, 6]]))
    assert e.value.code == "too_many_rows"
    with pytest.raises(DataprepError) as e:
        read_xlsx_bytes(_xlsx_bytes([["a", "b", "c"], [1, 2, 3]]))
    assert e.value.code == "too_many_columns"


def test_limits_xlsx_uncompressed_size_checked_before_parsing(monkeypatch):
    data = _xlsx_bytes([["a"], [1]])
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        total = sum(i.file_size for i in zf.infolist())
    monkeypatch.setattr(limits, "MAX_XLSX_UNCOMPRESSED_BYTES", total - 1)

    def boom(*a, **k):
        raise AssertionError("압축 해제 크기 검사 전에 파싱함")

    monkeypatch.setattr(openpyxl, "load_workbook", boom)
    with pytest.raises(DataprepError) as e:
        read_xlsx_bytes(data)
    assert e.value.code == "xlsx_too_large_uncompressed"
    assert e.value.details["bytes"] == total


def test_xlsx_not_zip():
    with pytest.raises(DataprepError) as e:
        read_xlsx_bytes(b"not a zip file")
    assert e.value.code == "not_xlsx"


# ---------------------------------------------------------------------------
# XLSX
# ---------------------------------------------------------------------------


def test_xlsx_first_and_named_sheet(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "응답"
    ws.append(["타임스탬프", "a01", "성별", "메모", "참"])
    ws.append([datetime.datetime(2026, 11, 1, 9, 30), 3, "남", None, True])
    ws.append([datetime.date(2026, 11, 2), "4", "여", "x", False])
    ws.append([None, None, None, None, None])
    other = wb.create_sheet("둘째")
    other.append(["k"])
    other.append([7])
    p = tmp_path / "t.xlsx"
    wb.save(p)

    raw, ds = read_xlsx(p)
    assert raw.kind == "xlsx" and raw.encoding is None and raw.data == p.read_bytes()
    assert ds.names == ["타임스탬프", "a01", "성별", "메모", "참"]
    assert ds.column("타임스탬프") == ["2026-11-01T09:30:00", "2026-11-02T00:00:00"]
    assert ds.column("a01") == [3.0, 4.0]  # 숫자 문자열 '4' 도 엄격한 숫자 규칙으로 숫자
    assert ds.column("메모") == [None, "x"]
    assert ds.column("참") == ["TRUE", "FALSE"]

    _, ds2 = read_xlsx(p, sheet="둘째")
    assert ds2.names == ["k"] and ds2.column("k") == [7.0]
    with pytest.raises(DataprepError) as e:
        read_xlsx(p, sheet="없음")
    assert e.value.code == "sheet_not_found" and e.value.details["sheets"] == ["응답", "둘째"]


def test_xlsx_header_errors():
    with pytest.raises(DataprepError) as e:
        read_xlsx_bytes(_xlsx_bytes([["a", None, "a", "b"], [1, 2, 3, 4]]))
    assert e.value.code == "invalid_header"
    assert e.value.details == {"empty": ["B"], "duplicates": {"a": ["A", "C"]}}


def _formula_workbook(cached: str | None) -> bytes:
    """B2, C3 에 수식. cached 를 주면 B2 에만 저장된 계산값을 넣는다 (openpyxl 은 값을 쓰지 않음)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["a", "b", "c"])
    ws.append([1, "=A2*2", 5])
    ws.append([2, 9, "=A3+1"])
    buf = io.BytesIO()
    wb.save(buf)
    if cached is None:
        return buf.getvalue()
    src = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            body = src.read(info.filename)
            if info.filename == "xl/worksheets/sheet1.xml":
                text = body.decode()
                new = re.sub(r'(<c r="B2"[^>]*>)<f>A2\*2</f><v\s*/?>(</v>)?', rf"\1<f>A2*2</f><v>{cached}</v>", text)
                new = re.sub(r'(<c r="C3"[^>]*>)<f>A3\+1</f><v\s*/?>(</v>)?', r"\1<f>A3+1</f><v>3</v>", new)
                assert new != text
                body = new.encode()
            dst.writestr(info, body)
    return out.getvalue()


def test_xlsx_formula_without_cached_value_is_error():
    with pytest.raises(DataprepError) as e:
        read_xlsx_bytes(_formula_workbook(None))
    assert e.value.code == "formula_without_value"
    assert e.value.details == {"sheet": "Sheet", "cells": ["B2", "C3"]}


def test_xlsx_formula_cached_value_used_not_evaluated():
    # 저장된 계산값이 수식 결과(2)와 달라도 그대로 쓴다 = 수식을 계산하지 않는다.
    _, ds = read_xlsx_bytes(_formula_workbook("42"))
    assert ds.column("b") == [42.0, 9.0]
    assert ds.column("c") == [5.0, 3.0]


# ---------------------------------------------------------------------------
# SAV
# ---------------------------------------------------------------------------


def test_sav_syn_a():
    raw, ds = read_sav(SYN_A)
    assert raw.kind == "sav" and raw.file_name == "syn_a.sav"
    assert raw.data == SYN_A.read_bytes()
    assert ds.n_rows == 320 and ds.row_ids == list(range(1, 321))
    assert ds.names == SYN_A_COLUMNS
    assert ds.column("id") == [float(i) for i in range(1, 321)]
    assert all(isinstance(v, float) for v in ds.column("xa3"))


SAV_VARS = [
    {"name": "gender", "label": "성별", "value_labels": {1: "남자", 2: "여자"}},
    {"name": "a01", "label": "나는 수업이 즐겁다"},
    {"name": "memo", "type": "string", "label": "메모"},
]
SAV_ROWS = [[1, 3, "가나"], [2, None, ""], [1, 5, "abc"]]


@pytest.mark.parametrize("encoding", ["UTF-8", "CP949"])
def test_sav_labels_and_encodings(tmp_path, encoding):
    p = tmp_path / "t.sav"
    write_sav(p, SAV_VARS, SAV_ROWS, encoding=encoding)
    body = p.read_bytes()
    codec = "utf-8" if encoding == "UTF-8" else "cp949"
    assert "나는 수업이 즐겁다".encode(codec) in body  # 정말 그 인코딩으로 적힌 파일
    raw, ds = read_sav(p)
    assert raw.encoding.upper().replace("_", "-") == encoding
    assert ds.names == ["gender", "a01", "memo"]
    assert ds.column("gender") == [1.0, 2.0, 1.0]
    assert ds.column("a01") == [3.0, None, 5.0]  # 시스템 결측 → None
    assert ds.column("memo") == ["가나", None, "abc"]
    assert ds.meta("gender").label == "성별"
    assert ds.meta("gender").value_labels == {"1": "남자", "2": "여자"}
    assert ds.meta("a01").label == "나는 수업이 즐겁다"
    assert ds.meta("memo").label == "메모"


def test_sav_encoding_override(tmp_path):
    p = tmp_path / "t.sav"
    write_sav(p, SAV_VARS, SAV_ROWS, encoding="CP949")
    raw, ds = read_sav(p, encoding="CP949")
    assert raw.encoding == "CP949" and ds.meta("gender").value_labels["2"] == "여자"


def test_sav_garbage():
    from dataprep import read_sav_bytes

    with pytest.raises(DataprepError) as e:
        read_sav_bytes(b"$FL2 not really")
    assert e.value.code == "sav_parse_error"


def test_raw_upload_is_immutable():
    raw, _ = read_csv_bytes(b"a\n1\n")
    with pytest.raises(Exception):
        raw.data = b"x"  # type: ignore[misc]
    assert raw.sha256 == hashlib.sha256(b"a\n1\n").hexdigest()


def _rewrite_sheet_xml(data: bytes, transform) -> bytes:
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            body = src.read(info.filename)
            if info.filename == "xl/worksheets/sheet1.xml":
                text = body.decode()
                new = transform(text)
                assert new != text
                body = new.encode()
            dst.writestr(info, body)
    return out.getvalue()


def test_xlsx_ignores_declared_dimension():
    # 파일에 적힌 크기를 시트 전체로 부풀려도 실제 셀만 읽는다 (빈 칸 채우기로 멈추지 않음).
    data = _rewrite_sheet_xml(
        _xlsx_bytes([["a", "b"], [1, 2]]),
        lambda t: re.sub(r'<dimension ref="[^"]*"\s*/>', '<dimension ref="A1:XFD1048576"/>', t),
    )
    start = time.monotonic()
    _, ds = read_xlsx_bytes(data)
    assert time.monotonic() - start < 5
    assert ds.names == ["a", "b"] and ds.n_rows == 1
