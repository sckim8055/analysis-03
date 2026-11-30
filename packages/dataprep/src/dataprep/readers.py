"""파일 리더: CSV, XLSX, SAV → (RawUpload, Dataset).

공통 규칙
- 첫 행은 변수 이름이다. 이름이 비었거나(공백만 포함) 겹치면 ``invalid_header`` 오류로
  모두 나열한다. 이름을 자동으로 바꾸지 않는다. 이름과 문자열 셀은 NFC 로 정규화한다.
- 빈 셀(빈 문자열 또는 공백만)은 None. 파일 끝의 완전히 빈 행은 버린다(중간의 빈 행은
  모든 셀이 결측인 행으로 남는다). row_id 는 자료 행 번호(머리글 다음 행이 1)다.
- CSV·XLSX 의 열 타입: 비어 있지 않은 셀이 모두 숫자(엄격한 숫자 문자열 포함)이면 숫자 열
  (float), 하나라도 아니면 문자열 열(숫자 셀은 정수면 '3', 아니면 repr 로 적음).
  SAV 는 파일에 적힌 타입(숫자/문자열)을 그대로 쓴다.
- 한도(limits 모듈)는 모든 리더가 검사한다: 파일 크기, 행 수, 열 수, 셀 예산(행 × 열), xlsx 압축 해제 크기.
- 이 함수들은 호출자가 넘긴 경로 하나만 연다. 수식은 계산하지 않는다.
- T-43: 열 이름에 제어 문자(유니코드 Cc 범주: U+0000–U+001F, U+007F–U+009F; 탭·줄바꿈 포함)가 있으면
  ``invalid_header`` (``control_characters`` 에 열 위치) 로 거부한다 (이름을 자동으로 바꾸지 않음).

메모리 (T-43, 보안 검토: 희소 xlsx 264 kB → 2.4 GB, zsav 191 kB → 3.1 GB, 50 MB CSV → 3.5 GB)
- 셀 예산은 형식이 허락하는 가장 이른 때에 검사한다. CSV 는 행을 읽어 가며 (행 수 × 지금까지의 최대 열 수가
  예산을 넘는 순간 멈춤), XLSX 는 값을 만들기 전에 시트 XML 을 흘려 읽어 (행·칸 수를 셈), SAV 는 메타데이터만
  먼저 읽어 (행 × 열, 행 × 저장 폭) 거부한다.
- XLSX: zip 항목마다 실제로 푼 바이트를 세는 리더로 끝까지 읽어 항목 하나 ``MAX_XLSX_MEMBER_BYTES``, 합계
  ``MAX_XLSX_UNCOMPRESSED_BYTES`` 를 넘으면 거부한다 (적힌 크기를 믿지 않음). XML 항목에 DOCTYPE 이 있으면 거부한다.
  행마다 마지막 칸까지의 칸 수(빈 칸 포함) 합이 ``MAX_XLSX_DENSE_CELLS`` 를 넘는 희소 시트는 값을 만들기 전에
  거부하고, 저장하는 행은 값이 있는 열 폭으로 자른다.
- SAV: zsav(zlib 압축) 는 메타데이터에 행 수가 적혀 있어야 하고 (행 × 변수 저장 폭) 이 ``MAX_SAV_DATA_BYTES`` 를
  넘지 않아야 읽는다. 행 수가 적히지 않은 일반 sav 는 ``row_limit`` 으로 예산까지만 읽는다.
- 같은 문자열·숫자 문자열 셀은 하나의 객체를 함께 쓴다 (열마다 캐시) — 설문 자료처럼 값이 반복되면 셀마다
  포인터 하나(8 바이트) 남짓이다.
- 상한 (측정, tests/test_t43_ingest.py): 예산을 꽉 채운 파일을 읽을 때 최대 메모리 ≈ 파일 바이트 + 셀당 약
  ``PEAK_BYTES_PER_CELL`` 바이트 (+ 인터프리터·라이브러리). 기본 예산 500만 셀이면 약 0.6 GB 이하.
"""

from __future__ import annotations

import codecs
import csv
import datetime as _dt
import io
import os
import re
import unicodedata
import zipfile
from pathlib import Path
from xml.parsers import expat

from dataprep import limits
from dataprep.errors import DataprepError
from dataprep.model import ColumnMeta, Dataset, RawUpload, normalize_value_labels
from dataprep.values import format_number, nfc, parse_number

CSV_ENCODINGS = ("utf-8", "utf-8-sig", "cp949", "euc_kr")
PEAK_BYTES_PER_CELL = 120  # 예산을 꽉 채운 파일의 셀당 최대 메모리 상한 (문서·시험용; 실측보다 넉넉히)
_CHUNK = 1024 * 1024
_EMPTY_ROW: list = []  # 중간의 빈 행 (모든 행이 같은 객체를 쓴다; 읽기만 함)


# ---------------------------------------------------------------------------
# 공통
# ---------------------------------------------------------------------------


def _check_file_size(size: int) -> None:
    if size > limits.MAX_FILE_BYTES:
        raise DataprepError(
            "file_too_large",
            "파일이 너무 큼",
            {"bytes": size, "max_bytes": limits.MAX_FILE_BYTES},
        )


def _read_path(path: str | os.PathLike) -> tuple[bytes, str]:
    p = Path(path)
    _check_file_size(p.stat().st_size)
    with p.open("rb") as fh:
        data = fh.read(limits.MAX_FILE_BYTES + 1)
    _check_file_size(len(data))
    return data, p.name


def _too_many_rows(n: int) -> DataprepError:
    return DataprepError("too_many_rows", "행이 너무 많음", {"rows": n, "max_rows": limits.MAX_ROWS})


def _too_many_columns(n: int) -> DataprepError:
    return DataprepError(
        "too_many_columns", "열이 너무 많음", {"columns": n, "max_columns": limits.MAX_COLUMNS}
    )


_INTERN_MAX = 65536  # 셀 문자열 캐시 크기 (값이 모두 다른 파일에서 캐시가 메모리를 늘리지 않게)


def _intern(cache: dict, value: str) -> str:
    got = cache.get(value)
    if got is not None:
        return got
    if len(cache) < _INTERN_MAX:
        cache[value] = value
    return value


def _too_many_cells(rows: int, cols: int) -> DataprepError:
    return DataprepError(
        "too_many_cells", "셀이 너무 많음 (행 × 열이 셀 예산을 넘음)",
        {"rows": rows, "columns": cols, "cells": rows * cols, "max_cells": limits.MAX_CELLS},
    )


def _check_budget(rows: int, cols: int) -> None:
    if cols > limits.MAX_COLUMNS:
        raise _too_many_columns(cols)
    if rows * cols > limits.MAX_CELLS:
        raise _too_many_cells(rows, cols)


def _has_control(name: str) -> bool:
    return any(unicodedata.category(ch) == "Cc" for ch in name)


def _clean_text(text: str) -> str | None:
    if text.strip() == "":
        return None
    return nfc(text)


def _trimmed_len(row: list) -> int:
    n = len(row)
    while n and row[n - 1] is None:
        n -= 1
    return n


def _column_label(position: int, kind: str) -> str:
    """오류 메시지용 열 위치 표기 (xlsx 는 A, B, …; 그 밖은 1부터 번호)."""
    if kind == "xlsx":
        from openpyxl.utils import get_column_letter

        return get_column_letter(position)
    return str(position)


def _build_dataset(header: list, rows: list[list], kind: str, typed: bool) -> Dataset:
    """머리글과 셀 행 목록으로 Dataset 을 만든다. typed=True 면 열 타입을 추론한다.

    CSV·XLSX 는 끝의 완전히 빈 행을 버린다. SAV 는 모든 케이스를 그대로 둔다.
    """
    while kind != "sav" and rows and _trimmed_len(rows[-1]) == 0:
        rows.pop()
    if len(rows) > limits.MAX_ROWS:
        raise _too_many_rows(len(rows))
    width = _trimmed_len(header)
    for row in rows:
        width = max(width, _trimmed_len(row))
    _check_budget(len(rows), width)

    names: list[str | None] = []
    for i in range(width):
        h = header[i] if i < len(header) else None
        names.append(None if h is None else nfc(h))
    empty = [_column_label(i + 1, kind) for i, n in enumerate(names) if n is None or n.strip() == ""]
    positions: dict[str, list[str]] = {}
    for i, n in enumerate(names):
        if n is not None and n.strip() != "":
            positions.setdefault(n, []).append(_column_label(i + 1, kind))
    duplicates = {n: pos for n, pos in positions.items() if len(pos) > 1}
    control = [_column_label(i + 1, kind) for i, n in enumerate(names) if n is not None and _has_control(n)]
    if empty or duplicates or control:
        detail = {"empty": empty, "duplicates": duplicates}
        message = "열 이름이 비었거나 겹침 (자동으로 바꾸지 않음)"
        if control:  # T-43
            detail["control_characters"] = control
            message = "열 이름이 비었거나 겹치거나 제어 문자(탭·줄바꿈 등)를 포함함 (자동으로 바꾸지 않음)"
        raise DataprepError("invalid_header", message, detail)

    columns: dict[str, list] = {}
    for i, name in enumerate(names):
        cells = [row[i] if i < len(row) else None for row in rows]
        if typed:
            cells = _type_column(cells)
        columns[name] = cells
    return Dataset(columns, range(1, len(rows) + 1))


def _type_column(cells: list) -> list:
    parsed: list[float | None] = []
    numeric = True
    cache: dict[str, float] = {}  # 같은 숫자 문자열은 같은 float 객체 (T-43: 메모리)
    for c in cells:
        if c is None:
            parsed.append(None)
        elif isinstance(c, float):
            parsed.append(c)
        else:
            v = cache.get(c)
            if v is None:
                v = parse_number(c)
                if v is None:
                    numeric = False
                    break
                if len(cache) < _INTERN_MAX:
                    cache[c] = v
            parsed.append(v)
    if numeric:
        return parsed
    return [format_number(c) if isinstance(c, float) else c for c in cells]


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


_LINE_END = re.compile(r"\r\n|\r|\n")


def _lines(text: str):
    """줄 끝(\\r\\n, \\r, \\n)을 남긴 줄을 하나씩 (io.StringIO(newline="") 의 줄 나누기와 같음; 사본 없음)."""
    pos = 0
    for m in _LINE_END.finditer(text):
        yield text[pos:m.end()]
        pos = m.end()
    if pos < len(text):
        yield text[pos:]


def _decode_csv(data: bytes, encoding: str | None) -> tuple[str, str]:
    if encoding is not None:
        try:
            name = codecs.lookup(encoding).name
        except LookupError:
            raise DataprepError(
                "unsupported_encoding", f"지원하지 않는 인코딩: {encoding!r}",
                {"encoding": encoding, "supported": list(CSV_ENCODINGS)},
            ) from None
        if name not in CSV_ENCODINGS:
            raise DataprepError(
                "unsupported_encoding", f"지원하지 않는 인코딩: {encoding!r}",
                {"encoding": encoding, "supported": list(CSV_ENCODINGS)},
            )
        if name in ("utf-8", "utf-8-sig"):
            # UTF-8 지정 시 BOM 은 있어도 없어도 된다 (BOM 을 이름에 남기지 않음).
            name = "utf-8-sig" if data.startswith(codecs.BOM_UTF8) else "utf-8"
        try:
            return data.decode(name), name
        except UnicodeDecodeError as exc:
            raise DataprepError(
                "decode_failed", f"{name} 로 읽을 수 없음",
                {"encoding": name, "byte_offset": exc.start},
            ) from None
    if data.startswith(codecs.BOM_UTF8):
        try:
            return data.decode("utf-8-sig"), "utf-8-sig"
        except UnicodeDecodeError as exc:
            raise DataprepError(
                "decode_failed", "UTF-8 BOM 이 있지만 UTF-8 로 읽을 수 없음",
                {"encoding": "utf-8-sig", "byte_offset": exc.start},
            ) from None
    for name in ("utf-8", "cp949"):
        try:
            return data.decode(name), name
        except UnicodeDecodeError:
            continue
    raise DataprepError(
        "encoding_undetected", "UTF-8 도 CP949 도 아님 (encoding 을 지정하세요)",
        {"tried": ["utf-8-sig", "utf-8", "cp949"]},
    )


def read_csv_bytes(
    data: bytes, file_name: str = "upload.csv", *, encoding: str | None = None
) -> tuple[RawUpload, Dataset]:
    """CSV 바이트를 읽는다. 인코딩은 UTF-8(BOM 유무)·CP949 자동 감지, encoding 으로 지정할 수 있다.

    구분자는 쉼표, 따옴표 규칙은 엄격(csv strict). 자료 행이 머리글보다 길면 빈 이름 열이
    생기므로 ``invalid_header`` 오류가 난다. 행을 읽어 가며 셀 예산을 검사하고 넘는 순간 멈춘다 (T-43).
    """
    _check_file_size(len(data))
    text, used = _decode_csv(data, encoding)
    reader = csv.reader(_lines(text), strict=True)
    del text  # _lines 가 참조를 가진다 (사본을 만들지 않음)
    header: list | None = None
    rows: list[list] = []
    width = 0
    pending_blank = 0  # 끝의 빈 행은 버리므로 예산에 세지 않는다
    intern: dict[str, str] = {}
    try:
        for record in reader:
            cells = []
            for c in record:
                v = _clean_text(c)
                if v is not None:
                    v = _intern(intern, v)
                cells.append(v)
            n = _trimmed_len(cells)
            if header is None:
                header = cells
                width = n
                if width > limits.MAX_COLUMNS:
                    raise _too_many_columns(width)
                continue
            if n > limits.MAX_COLUMNS:
                raise _too_many_columns(n)
            if n == 0:  # 빈 행: 뒤에 자료 행이 오면 중간의 빈 행(모두 결측)으로 남긴다
                pending_blank += 1
                continue
            total = len(rows) + pending_blank + 1
            if total > limits.MAX_ROWS:
                raise _too_many_rows(total)
            width = max(width, n)
            _check_budget(total, width)
            rows.extend([_EMPTY_ROW] * pending_blank)  # 같은 빈 목록 하나를 함께 쓴다 (바꾸지 않음)
            pending_blank = 0
            del cells[n:]  # 끝의 빈 칸은 저장하지 않는다 (없는 칸 = None)
            rows.append(cells)
    except csv.Error as exc:
        raise DataprepError(
            "csv_parse_error", f"CSV 형식 오류: {exc}", {"line": reader.line_num}
        ) from None
    if header is None:
        raise DataprepError("empty_file", "머리글 행이 없음", {})
    del intern
    dataset = _build_dataset(header, rows, "csv", typed=True)
    return RawUpload(data, file_name, "csv", used), dataset


def read_csv(path: str | os.PathLike, *, encoding: str | None = None) -> tuple[RawUpload, Dataset]:
    data, name = _read_path(path)
    return read_csv_bytes(data, name, encoding=encoding)


# ---------------------------------------------------------------------------
# XLSX
# ---------------------------------------------------------------------------


def _xlsx_cell(value: object) -> float | str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        v = float(value)
        if v != v or v in (float("inf"), float("-inf")):
            return str(value)
        return v
    if isinstance(value, (_dt.datetime, _dt.date, _dt.time)):
        return value.isoformat()
    if isinstance(value, str):
        return _clean_text(value)
    return _clean_text(str(value))


class _XlsxScan:
    """시트 XML 을 흘려 읽어 센 값 (값을 만들지 않음)."""

    __slots__ = ("cells_in_row", "dense", "formula_missing", "last_col", "max_value_col", "max_value_row",
                 "rows", "_cell_col", "_cell_formula", "_cell_value", "_in_v", "_row", "_row_last")

    def __init__(self) -> None:
        self.rows = 0  # <row> 요소 수
        self.dense = 0  # 행마다 마지막 <c> 의 열 번호 합 (openpyxl 이 행 하나를 만들 때의 칸 수)
        self.max_value_col = 0  # 값(또는 수식)이 있는 칸의 가장 큰 열 번호
        self.max_value_row = 0  # 값이 있는 칸의 가장 큰 행 번호
        self.formula_missing: list[str] = []  # 계산값이 저장되지 않은 수식 칸 주소
        self._row = 0
        self._row_last = 0
        self._cell_col = 0
        self._cell_formula = False
        self._cell_value = False
        self._in_v = False


def _col_number(ref: str) -> int:
    n = 0
    for ch in ref:
        o = ord(ch)
        if 65 <= o <= 90:
            n = n * 26 + (o - 64)
        elif 97 <= o <= 122:
            n = n * 26 + (o - 96)
        else:
            break
    return n


def _row_number(ref: str) -> int:
    digits = "".join(ch for ch in ref if ch.isdigit())
    return int(digits) if digits else 0


class _CountingReader:
    """zip 항목을 읽으며 실제로 푼 바이트를 센다 (한도를 넘는 순간 DataprepError)."""

    def __init__(self, fh, limit: int, what: str, total: list[int]) -> None:
        self._fh = fh
        self._limit = limit
        self._what = what
        self._total = total  # [지금까지의 합계] (항목들이 함께 쓴다)
        self.count = 0

    def read(self, n: int = -1) -> bytes:
        data = self._fh.read(_CHUNK if n is None or n < 0 else min(n, _CHUNK))
        self.count += len(data)
        self._total[0] += len(data)
        if self.count > self._limit:
            raise DataprepError(
                "xlsx_too_large_uncompressed", "압축을 푼 zip 항목이 너무 큼 (실제로 푼 크기)",
                {"member": self._what, "bytes_read": self.count, "max_member_bytes": self._limit},
            )
        if self._total[0] > limits.MAX_XLSX_UNCOMPRESSED_BYTES:
            raise DataprepError(
                "xlsx_too_large_uncompressed", "압축을 푼 크기 합계가 너무 큼 (실제로 푼 크기)",
                {"bytes_read": self._total[0], "max_bytes": limits.MAX_XLSX_UNCOMPRESSED_BYTES},
            )
        return data


def _xlsx_members_checked(zf: zipfile.ZipFile) -> None:
    """모든 zip 항목을 끝까지 풀어 (버림) 실제 크기를 센다. XML 항목의 DOCTYPE 은 거부한다."""
    total = [0]
    for info in zf.infolist():
        if info.is_dir():
            continue
        with zf.open(info) as fh:
            reader = _CountingReader(fh, limits.MAX_XLSX_MEMBER_BYTES, info.filename, total)
            head = b""
            while True:
                chunk = reader.read(_CHUNK)
                if not chunk:
                    break
                if len(head) < 65536:
                    head = (head + chunk)[:65536]
        lower = info.filename.lower()
        if (lower.endswith(".xml") or lower.endswith(".rels") or lower.endswith(".vml")) and b"<!DOCTYPE" in head:
            raise DataprepError("xlsx_parse_error", "xlsx 의 XML 에 DOCTYPE(엔티티 정의)이 있음 — 읽지 않음",
                                {"member": info.filename})


def _scan_sheet(zf: zipfile.ZipFile, path: str) -> _XlsxScan:
    """시트 XML 을 expat 으로 흘려 읽어 행·칸 수, 수식 칸의 계산값 여부를 센다 (값은 만들지 않음)."""
    scan = _XlsxScan()

    def local(name: str) -> str:
        return name.rsplit("}", 1)[-1].rsplit(":", 1)[-1]

    def start(name, attrs):
        tag = local(name)
        if tag == "c":
            ref = attrs.get("r")
            scan._cell_col = _col_number(ref) if ref else scan._row_last + 1
            scan._cell_formula = False
            scan._cell_value = False
        elif tag == "row":
            r = attrs.get("r")
            scan._row = int(r) if r and r.isdigit() else scan._row + 1
            scan._row_last = 0
            scan.rows += 1
        elif tag == "f":
            scan._cell_formula = True
        elif tag == "v":
            scan._in_v = True
        elif tag == "is":
            scan._cell_value = True

    def end(name):
        tag = local(name)
        if tag == "c":
            col = scan._cell_col
            scan._row_last = max(scan._row_last, col)
            if scan._cell_value or scan._cell_formula:
                scan.max_value_col = max(scan.max_value_col, col)
                scan.max_value_row = max(scan.max_value_row, scan._row)
            if scan._cell_formula and not scan._cell_value:
                from openpyxl.utils import get_column_letter

                scan.formula_missing.append(f"{get_column_letter(col)}{scan._row}")
        elif tag == "row":
            scan.dense += scan._row_last
            if scan.dense > limits.MAX_XLSX_DENSE_CELLS:
                raise DataprepError(
                    "too_many_cells", "시트의 칸이 너무 많음 (빈 칸을 포함한 희소 시트; 값을 만들기 전에 거부)",
                    {"dense_cells": scan.dense, "max_dense_cells": limits.MAX_XLSX_DENSE_CELLS},
                )
            if scan.max_value_col > limits.MAX_COLUMNS:
                raise _too_many_columns(scan.max_value_col)
            data_rows = max(scan.max_value_row - 1, 0)
            if data_rows > limits.MAX_ROWS:
                raise _too_many_rows(data_rows)
            _check_budget(data_rows, scan.max_value_col)
        elif tag == "v":
            scan._in_v = False

    def chars(text):
        if scan._in_v and text:
            scan._cell_value = True

    def doctype(*_a):
        raise DataprepError("xlsx_parse_error", "시트 XML 에 DOCTYPE 이 있음 — 읽지 않음", {})

    parser = expat.ParserCreate()
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = chars
    parser.StartDoctypeDeclHandler = doctype
    try:
        with zf.open(path) as fh:
            parser.ParseFile(_CountingReader(fh, limits.MAX_XLSX_MEMBER_BYTES, path, [0]))
    except expat.ExpatError:
        raise DataprepError("xlsx_parse_error", "xlsx 시트 XML 을 읽을 수 없음", {}) from None
    return scan


def read_xlsx_bytes(
    data: bytes, file_name: str = "upload.xlsx", *, sheet: str | None = None
) -> tuple[RawUpload, Dataset]:
    """XLSX 바이트를 읽는다 (openpyxl read_only, data_only — 수식은 계산하지 않음).

    - sheet 를 주지 않으면 첫 시트. 읽은 시트 이름은 ``RawUpload.sheet``.
    - 수식 셀은 저장된 계산값을 쓴다. 저장된 값이 없는 수식 셀이 있으면
      ``formula_without_value`` 오류로 셀 주소를 모두 나열한다 (시트 XML 을 흘려 읽어 찾는다).
    - 날짜·시각은 ISO 문자열, TRUE/FALSE 는 문자열.
    - T-43 순서: (1) zip 항목에 적힌 크기 합계 (2) 모든 항목을 실제로 풀며 센 크기와 DOCTYPE (3) 시트 XML 을 흘려
      읽어 행·열·셀 예산과 희소 시트 (4) 그다음에야 값을 만든다 (행마다 값이 있는 열 폭으로 자름).
    """
    import openpyxl

    _check_file_size(len(data))
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise DataprepError("not_xlsx", "xlsx(zip) 파일이 아님", {}) from None
    with zf:
        total = sum(info.file_size for info in zf.infolist())
        if total > limits.MAX_XLSX_UNCOMPRESSED_BYTES:
            raise DataprepError(
                "xlsx_too_large_uncompressed", "압축을 푼 크기가 너무 큼",
                {"bytes": total, "max_bytes": limits.MAX_XLSX_UNCOMPRESSED_BYTES},
            )
        try:
            _xlsx_members_checked(zf)
        except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, OSError, NotImplementedError,
                RuntimeError):
            raise DataprepError("not_xlsx", "xlsx(zip) 항목을 풀 수 없음", {}) from None

        try:
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:  # openpyxl 은 여러 종류의 예외를 던진다
            raise DataprepError(
                "xlsx_parse_error", f"xlsx 를 읽을 수 없음: {type(exc).__name__}", {}
            ) from None
        try:
            if sheet is None:
                if not wb.worksheets:
                    raise DataprepError("sheet_not_found", "워크시트가 없음", {"sheets": []})
                ws = wb.worksheets[0]
            elif sheet not in wb.sheetnames:
                raise DataprepError(
                    "sheet_not_found", f"시트가 없음: {sheet!r}", {"sheet": sheet, "sheets": wb.sheetnames}
                )
            else:
                ws = wb[sheet]
            sheet_title = ws.title
            path = getattr(ws, "_worksheet_path", None)
            if not isinstance(path, str):
                raise DataprepError("xlsx_parse_error", "워크시트(차트 시트 등)가 아님", {"sheet": sheet_title})
            try:
                scan = _scan_sheet(zf, path.lstrip("/"))
            except KeyError:
                raise DataprepError("xlsx_parse_error", "시트 항목이 zip 에 없음", {}) from None
            if scan.formula_missing:
                raise DataprepError(
                    "formula_without_value",
                    "계산값이 저장되지 않은 수식 셀이 있음 (Excel 에서 다시 저장하세요)",
                    {"sheet": sheet_title, "cells": scan.formula_missing},
                )
            # 파일에 적힌 크기(dimension)를 믿지 않는다: 'A1:XFD1048576' 같은 값으로 모든 행을
            # 빈 칸으로 채우게 만들 수 있으므로, 실제로 있는 셀까지만 읽는다.
            if hasattr(ws, "reset_dimensions"):
                ws.reset_dimensions()
            keep = scan.max_value_col  # 값이 있는 열 폭 (그 뒤의 빈 칸은 저장하지 않음)
            header: list | None = None
            rows: list[list] = []
            pending_blank = 0
            intern: dict[str, str] = {}
            for values in ws.iter_rows(min_row=1, min_col=1, values_only=True):
                cells = []
                for v in values[:keep]:
                    c = _xlsx_cell(v)
                    if isinstance(c, str):
                        c = _intern(intern, c)
                    cells.append(c)
                n = _trimmed_len(cells)
                if n > limits.MAX_COLUMNS:
                    raise _too_many_columns(n)
                if header is None:
                    header = cells
                    continue
                if n == 0:
                    pending_blank += 1
                    continue
                total_rows = len(rows) + pending_blank + 1
                if total_rows > limits.MAX_ROWS:
                    raise _too_many_rows(total_rows)
                _check_budget(total_rows, keep)
                rows.extend([_EMPTY_ROW] * pending_blank)
                pending_blank = 0
                del cells[n:]
                rows.append(cells)
        finally:
            wb.close()
    if header is None:
        raise DataprepError("empty_file", "머리글 행이 없음", {})
    header = [None if h is None else (h if isinstance(h, str) else format_number(h)) for h in header]
    dataset = _build_dataset(header, rows, "xlsx", typed=True)
    return RawUpload(data, file_name, "xlsx", None, sheet=sheet_title), dataset


def read_xlsx(path: str | os.PathLike, *, sheet: str | None = None) -> tuple[RawUpload, Dataset]:
    data, name = _read_path(path)
    return read_xlsx_bytes(data, name, sheet=sheet)


# ---------------------------------------------------------------------------
# SAV
# ---------------------------------------------------------------------------


def _sav_cell(value: object) -> float | str | None:
    if value is None:
        return None
    if isinstance(value, float):
        return None if value != value else value  # NaN(시스템·사용자 결측) → None
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, int):
        return float(value)
    if isinstance(value, (_dt.datetime, _dt.date, _dt.time)):
        return value.isoformat()
    if isinstance(value, str):
        return _clean_text(value)
    return _clean_text(str(value))


def _sav_compression(data: bytes) -> str:
    """'zsav' ($FL3, zlib), 'sav' ($FL2) 또는 'unknown'."""
    magic = data[:4]
    if magic == b"$FL3":
        return "zsav"
    if magic == b"$FL2":
        return "sav"
    return "unknown"


def read_sav_bytes(
    data: bytes, file_name: str = "upload.sav", *, encoding: str | None = None
) -> tuple[RawUpload, Dataset]:
    """SAV 바이트를 읽는다 (pyreadstat, output_format="dict").

    - 변수 라벨과 값 라벨은 코드북으로 간다 (값 라벨 키는 정규 코드 문자열).
    - 파일 인코딩(EUC-KR/CP949, UTF-8)은 파일 정보로 판단하고, encoding 으로 지정할 수 있다.
    - 시스템 결측과 사용자 정의 결측은 모두 None 이 된다.
    - 메타데이터만 먼저 읽어 행·열 한도, 셀 예산(행 × 열), 자료 크기(행 × 변수 저장 폭 ≤ MAX_SAV_DATA_BYTES)를
      검사한 뒤 자료를 읽는다 (T-43). zsav(zlib 압축)는 메타데이터에 행 수가 있어야 한다 (없으면 압축을 푼 크기를
      알 수 없으므로 거부). 행 수가 적히지 않은 일반 sav 는 예산까지만 읽는다 (row_limit).
    """
    import pyreadstat

    _check_file_size(len(data))
    kwargs = {"encoding": encoding} if encoding is not None else {}
    try:
        _, meta = pyreadstat.read_sav(io.BytesIO(data), metadataonly=True, output_format="dict", **kwargs)
    except Exception as exc:  # pyreadstat 의 ReadstatError 등
        raise DataprepError("sav_parse_error", f"sav 를 읽을 수 없음: {type(exc).__name__}", {}) from None
    names = list(meta.column_names)
    ncols = len(names)
    if ncols > limits.MAX_COLUMNS:
        raise _too_many_columns(ncols)
    nrows = meta.number_rows if isinstance(meta.number_rows, int) and meta.number_rows >= 0 else None
    widths = getattr(meta, "variable_storage_width", None) or {}
    row_bytes = sum(max(int(widths.get(n, 8) or 8), 8) for n in names)
    if nrows is None:
        if _sav_compression(data) == "zsav":
            raise DataprepError("sav_unbounded", "행 수가 적히지 않은 zsav(압축) 파일은 읽지 않음 "
                                "(압축을 푼 크기를 알 수 없음; SPSS 에서 비압축 또는 일반 압축 .sav 로 다시 저장)", {})
        row_limit = min(limits.MAX_ROWS, limits.MAX_CELLS // max(ncols, 1),
                        limits.MAX_SAV_DATA_BYTES // max(row_bytes, 1)) + 1
    else:
        if nrows > limits.MAX_ROWS:
            raise _too_many_rows(nrows)
        _check_budget(nrows, ncols)
        if nrows * row_bytes > limits.MAX_SAV_DATA_BYTES:
            raise DataprepError("sav_too_large", "sav 자료 부분(압축을 푼 크기)이 너무 큼",
                                {"rows": nrows, "row_bytes": row_bytes, "bytes": nrows * row_bytes,
                                 "max_bytes": limits.MAX_SAV_DATA_BYTES})
        row_limit = nrows + 1
    try:
        values, meta = pyreadstat.read_sav(
            io.BytesIO(data), output_format="dict", row_limit=row_limit, **kwargs
        )
    except Exception as exc:
        raise DataprepError("sav_parse_error", f"sav 를 읽을 수 없음: {type(exc).__name__}", {}) from None

    header = [nfc(n) for n in meta.column_names]
    n_rows = len(values[meta.column_names[0]]) if meta.column_names else 0
    if n_rows > limits.MAX_ROWS:
        raise _too_many_rows(n_rows)
    _check_budget(n_rows, len(header))
    if nrows is None and n_rows * row_bytes > limits.MAX_SAV_DATA_BYTES:
        raise DataprepError("sav_too_large", "sav 자료 부분(압축을 푼 크기)이 너무 큼",
                            {"rows": n_rows, "row_bytes": row_bytes, "max_bytes": limits.MAX_SAV_DATA_BYTES})
    rows_by_col = []
    for n in meta.column_names:
        rows_by_col.append([_sav_cell(v) for v in values[n]])
        values[n] = None  # 원래 배열은 바로 놓는다
    del values
    _build_dataset(header, [], "sav", typed=False)  # 이름 검사 (행 목록을 만들지 않음)

    labels = meta.column_names_to_labels or {}
    value_labels = meta.variable_value_labels or {}
    codebook = {}
    for raw_name, name in zip(meta.column_names, header):
        label = labels.get(raw_name)
        try:
            vl = normalize_value_labels(value_labels.get(raw_name, {}))
        except ValueError as exc:
            raise DataprepError(
                "invalid_value_labels", f"값 라벨을 읽을 수 없음: {raw_name}", {"error": str(exc)}
            ) from None
        codebook[name] = ColumnMeta(label=label or None, value_labels=vl)
    columns = dict(zip(header, rows_by_col))
    del rows_by_col
    dataset = Dataset(columns, range(1, n_rows + 1), codebook)
    del columns
    used = encoding if encoding is not None else meta.file_encoding
    return RawUpload(data, file_name, "sav", used), dataset


def read_sav(path: str | os.PathLike, *, encoding: str | None = None) -> tuple[RawUpload, Dataset]:
    data, name = _read_path(path)
    return read_sav_bytes(data, name, encoding=encoding)
