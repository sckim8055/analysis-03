"""파일 리더: CSV, XLSX, SAV → (RawUpload, Dataset).

공통 규칙
- 첫 행은 변수 이름이다. 이름이 비었거나(공백만 포함) 겹치면 ``invalid_header`` 오류로
  모두 나열한다. 이름을 자동으로 바꾸지 않는다. 이름과 문자열 셀은 NFC 로 정규화한다.
- 빈 셀(빈 문자열 또는 공백만)은 None. 파일 끝의 완전히 빈 행은 버린다(중간의 빈 행은
  모든 셀이 결측인 행으로 남는다). row_id 는 자료 행 번호(머리글 다음 행이 1)다.
- CSV·XLSX 의 열 타입: 비어 있지 않은 셀이 모두 숫자(엄격한 숫자 문자열 포함)이면 숫자 열
  (float), 하나라도 아니면 문자열 열(숫자 셀은 정수면 '3', 아니면 repr 로 적음).
  SAV 는 파일에 적힌 타입(숫자/문자열)을 그대로 쓴다.
- 한도(limits 모듈)는 모든 리더가 검사한다: 파일 크기, 행 수, 열 수, xlsx 압축 해제 크기.
- 이 함수들은 호출자가 넘긴 경로 하나만 연다. 수식은 계산하지 않는다.
"""

from __future__ import annotations

import codecs
import csv
import datetime as _dt
import io
import os
import zipfile
from pathlib import Path

from dataprep import limits
from dataprep.errors import DataprepError
from dataprep.model import ColumnMeta, Dataset, RawUpload, normalize_value_labels
from dataprep.values import format_number, nfc, parse_number

CSV_ENCODINGS = ("utf-8", "utf-8-sig", "cp949", "euc_kr")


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
    if width > limits.MAX_COLUMNS:
        raise _too_many_columns(width)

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
    if empty or duplicates:
        raise DataprepError(
            "invalid_header",
            "열 이름이 비었거나 겹침 (자동으로 바꾸지 않음)",
            {"empty": empty, "duplicates": duplicates},
        )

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
    for c in cells:
        if c is None:
            parsed.append(None)
        elif isinstance(c, float):
            parsed.append(c)
        else:
            v = parse_number(c)
            if v is None:
                numeric = False
                break
            parsed.append(v)
    if numeric:
        return parsed
    return [format_number(c) if isinstance(c, float) else c for c in cells]


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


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
    """CSV 바이트를 읽는다. 인코딩은 UTF-8(BOM 유무)·CP949 자동 감지, encoding 으로 지정 가능.

    구분자는 쉼표, 따옴표 규칙은 엄격(csv strict). 자료 행이 머리글보다 길면 빈 이름 열이
    생기므로 ``invalid_header`` 오류가 난다.
    """
    _check_file_size(len(data))
    text, used = _decode_csv(data, encoding)
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    header: list | None = None
    rows: list[list] = []
    try:
        for record in reader:
            cells = [_clean_text(c) for c in record]
            if header is None:
                header = cells
                continue
            if len(rows) >= limits.MAX_ROWS and _trimmed_len(cells):
                raise _too_many_rows(len(rows) + 1)
            if _trimmed_len(cells) > limits.MAX_COLUMNS:
                raise _too_many_columns(_trimmed_len(cells))
            rows.append(cells)
    except csv.Error as exc:
        raise DataprepError(
            "csv_parse_error", f"CSV 형식 오류: {exc}", {"line": reader.line_num}
        ) from None
    if header is None:
        raise DataprepError("empty_file", "머리글 행이 없음", {})
    if _trimmed_len(header) > limits.MAX_COLUMNS:
        raise _too_many_columns(_trimmed_len(header))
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


def read_xlsx_bytes(
    data: bytes, file_name: str = "upload.xlsx", *, sheet: str | None = None
) -> tuple[RawUpload, Dataset]:
    """XLSX 바이트를 읽는다 (openpyxl read_only, data_only — 수식은 계산하지 않음).

    - sheet 를 주지 않으면 첫 시트.
    - 수식 셀은 저장된 계산값을 쓴다. 저장된 값이 없는 수식 셀이 있으면
      ``formula_without_value`` 오류로 셀 주소를 모두 나열한다 (수식 탐지를 위해
      data_only=False 로 한 번 더 읽는다).
    - 날짜·시각은 ISO 문자열, TRUE/FALSE 는 문자열.
    - 압축을 풀기 전에 zip 항목 크기 합계를 검사한다.
    """
    import openpyxl

    _check_file_size(len(data))
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            total = sum(info.file_size for info in zf.infolist())
    except zipfile.BadZipFile:
        raise DataprepError("not_xlsx", "xlsx(zip) 파일이 아님", {}) from None
    if total > limits.MAX_XLSX_UNCOMPRESSED_BYTES:
        raise DataprepError(
            "xlsx_too_large_uncompressed", "압축을 푼 크기가 너무 큼",
            {"bytes": total, "max_bytes": limits.MAX_XLSX_UNCOMPRESSED_BYTES},
        )

    def _open(data_only: bool):
        try:
            return openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=data_only)
        except Exception as exc:  # openpyxl 은 여러 종류의 예외를 던진다
            raise DataprepError(
                "xlsx_parse_error", f"xlsx 를 읽을 수 없음: {type(exc).__name__}", {}
            ) from None

    def _sheet(wb):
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
        # 파일에 적힌 크기(dimension)를 믿지 않는다: 'A1:XFD1048576' 같은 값으로 모든 행을
        # 빈 칸으로 채우게 만들 수 있으므로, 실제로 있는 셀까지만 읽는다.
        if hasattr(ws, "reset_dimensions"):
            ws.reset_dimensions()
        return ws

    # 1) 수식 셀 위치 (값이 아니라 수식 문자열을 보는 읽기; 계산하지 않음)
    wb_f = _open(False)
    try:
        ws_f = _sheet(wb_f)
        sheet_title = ws_f.title
        formula_cells: set[tuple[int, int]] = set()
        for r, row in enumerate(ws_f.iter_rows(min_row=1, min_col=1), start=1):
            for c, cell in enumerate(row, start=1):
                if getattr(cell, "data_type", None) == "f":
                    formula_cells.add((r, c))
    finally:
        wb_f.close()

    # 2) 값 읽기
    wb = _open(True)
    header: list | None = None
    rows: list[list] = []
    missing_values: list[str] = []
    try:
        ws = _sheet(wb)
        for r, values in enumerate(ws.iter_rows(min_row=1, min_col=1, values_only=True), start=1):
            cells = [_xlsx_cell(v) for v in values]
            for c, v in enumerate(values, start=1):
                if v is None and (r, c) in formula_cells:
                    missing_values.append(f"{_column_label(c, 'xlsx')}{r}")
            n = _trimmed_len(cells)
            if n > limits.MAX_COLUMNS:
                raise _too_many_columns(n)
            if header is None:
                header = cells
                continue
            if len(rows) >= limits.MAX_ROWS and n:
                raise _too_many_rows(len(rows) + 1)
            rows.append(cells)
    finally:
        wb.close()
    if missing_values:
        raise DataprepError(
            "formula_without_value",
            "계산값이 저장되지 않은 수식 셀이 있음 (Excel 에서 다시 저장하세요)",
            {"sheet": sheet_title, "cells": missing_values},
        )
    if header is None:
        raise DataprepError("empty_file", "머리글 행이 없음", {})
    header = [None if h is None else (h if isinstance(h, str) else format_number(h)) for h in header]
    dataset = _build_dataset(header, rows, "xlsx", typed=True)
    return RawUpload(data, file_name, "xlsx", None), dataset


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


def read_sav_bytes(
    data: bytes, file_name: str = "upload.sav", *, encoding: str | None = None
) -> tuple[RawUpload, Dataset]:
    """SAV 바이트를 읽는다 (pyreadstat, output_format="dict").

    - 변수 라벨과 값 라벨은 코드북으로 간다 (값 라벨 키는 정규 코드 문자열).
    - 파일 인코딩(EUC-KR/CP949, UTF-8)은 파일 정보로 판단하고, encoding 으로 지정할 수 있다.
    - 시스템 결측과 사용자 정의 결측은 모두 None 이 된다.
    - 메타데이터만 먼저 읽어 행·열 한도를 검사한 뒤 자료를 읽는다.
    """
    import pyreadstat

    _check_file_size(len(data))
    kwargs = {"encoding": encoding} if encoding is not None else {}
    try:
        _, meta = pyreadstat.read_sav(io.BytesIO(data), metadataonly=True, output_format="dict", **kwargs)
    except Exception as exc:  # pyreadstat 의 ReadstatError 등
        raise DataprepError("sav_parse_error", f"sav 를 읽을 수 없음: {exc}", {}) from None
    names = list(meta.column_names)
    if len(names) > limits.MAX_COLUMNS:
        raise _too_many_columns(len(names))
    if meta.number_rows is not None and meta.number_rows > limits.MAX_ROWS:
        raise _too_many_rows(meta.number_rows)
    try:
        values, meta = pyreadstat.read_sav(
            io.BytesIO(data), output_format="dict", row_limit=limits.MAX_ROWS + 1, **kwargs
        )
    except Exception as exc:
        raise DataprepError("sav_parse_error", f"sav 를 읽을 수 없음: {exc}", {}) from None

    header = [nfc(n) for n in meta.column_names]
    rows_by_col = [[_sav_cell(v) for v in values[n]] for n in meta.column_names]
    n_rows = len(rows_by_col[0]) if rows_by_col else 0
    if n_rows > limits.MAX_ROWS:
        raise _too_many_rows(n_rows)
    rows = [[col[i] for col in rows_by_col] for i in range(n_rows)]
    dataset = _build_dataset(header, rows, "sav", typed=False)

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
    dataset = Dataset(
        {n: dataset.column(n) for n in dataset.names}, dataset.row_ids, codebook
    )
    used = encoding if encoding is not None else meta.file_encoding
    return RawUpload(data, file_name, "sav", used), dataset


def read_sav(path: str | os.PathLike, *, encoding: str | None = None) -> tuple[RawUpload, Dataset]:
    data, name = _read_path(path)
    return read_sav_bytes(data, name, encoding=encoding)
