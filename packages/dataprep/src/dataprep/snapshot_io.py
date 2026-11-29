"""정규 직렬화 바이트 ↔ Dataset, 행 쪽 읽기 (T-16b 서버가 쓰는 덧붙인 도우미).

- ``dataset_from_bytes(data)``: ``dataset_canonical_bytes`` 가 만든 바이트를 Dataset 으로 되돌린다.
  형식 표시(``format``)가 다르거나, 되돌린 자료를 다시 직렬화한 바이트가 입력과 다르면
  ``snapshot_decode_error`` 오류 (조용히 다른 자료를 만들지 않음).
- ``rows_page(dataset, offset, limit)``: 행 순서대로 한 쪽 (제외 행 포함, 사유 칸으로 구분).
- ``codebook_dict(dataset)``: {열: ColumnMeta.to_dict()} (열 순서).
"""

from __future__ import annotations

import json

from dataprep.canonical import SNAPSHOT_FORMAT, dataset_canonical_bytes
from dataprep.errors import DataprepError
from dataprep.model import Dataset

MAX_PAGE_ROWS = 500


def _reject_constant(name: str):
    raise ValueError(f"허용하지 않는 수 표기: {name}")


def dataset_from_bytes(data: bytes) -> Dataset:
    """정규 직렬화 바이트 → Dataset (왕복 검사)."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("data 는 bytes 여야 함")
    raw = bytes(data)
    try:
        obj = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError):
        raise DataprepError("snapshot_decode_error", "스냅숏 바이트를 JSON 으로 읽을 수 없음", {}) from None
    if not isinstance(obj, dict) or obj.get("format") != SNAPSHOT_FORMAT:
        raise DataprepError("snapshot_decode_error", "스냅숏 형식 표시가 다름", {"expected": SNAPSHOT_FORMAT})
    body = {k: v for k, v in obj.items() if k != "format"}
    try:
        dataset = Dataset.from_dict(body)
    except (KeyError, TypeError, ValueError, DataprepError):
        raise DataprepError("snapshot_decode_error", "스냅숏 구조가 올바르지 않음", {}) from None
    if dataset_canonical_bytes(dataset) != raw:
        raise DataprepError("snapshot_decode_error", "되돌린 자료의 직렬화가 원래 바이트와 다름", {})
    return dataset


def rows_page(dataset: Dataset, offset: int, limit: int) -> dict:
    """{"total", "offset", "limit", "columns", "rows": [{"row_id", "excluded", "values"}]}.

    limit 은 1~500, offset 은 0 이상. 범위를 벗어나면 invalid_page 오류.
    """
    for name, value, lo, hi in (("offset", offset, 0, None), ("limit", limit, 1, MAX_PAGE_ROWS)):
        if isinstance(value, bool) or not isinstance(value, int) or value < lo or (hi is not None and value > hi):
            raise DataprepError("invalid_page", f"{name} 가 범위를 벗어남", {name: value, "max_limit": MAX_PAGE_ROWS})
    names = dataset.names
    ids = dataset.row_ids
    excluded = dataset.excluded
    columns = [dataset.column(n) for n in names]
    rows = []
    for i in range(offset, min(offset + limit, len(ids))):
        rid = ids[i]
        rows.append({"row_id": rid, "excluded": excluded.get(rid), "values": [col[i] for col in columns]})
    return {"total": len(ids), "offset": offset, "limit": limit, "columns": names, "rows": rows}


def codebook_dict(dataset: Dataset) -> dict[str, dict]:
    return {name: meta.to_dict() for name, meta in dataset.codebook.items()}
