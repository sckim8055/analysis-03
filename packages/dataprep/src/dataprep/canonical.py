"""정규 직렬화와 해시 (Windows·Linux 에서 같은 바이트).

규칙
- 출력은 공백 없는 JSON, UTF-8 바이트. dict 키는 코드 포인트 순으로 정렬한다.
- 문자열은 NFC 로 정규화한 뒤 ``json.dumps(ensure_ascii=False)`` 로 적는다.
- 숫자: 정수인 float 와 int 는 정수로(``3.0`` → ``3``), 그 밖의 float 는 ``repr``
  (가장 짧은 왕복 표기). NaN·무한대는 ValueError. None 은 null, bool 은 true/false.
- 리스트·튜플은 순서를 그대로 둔다 (열 순서, row_ids 순서).

스냅숏 해시는 자료 상태(열 순서, row_ids, 값, 코드북, 제외 행)만 덮는다. 변경 기록의
역사(작업자, 사유, 순서)는 덮지 않는다. 그래서
- 같은 원자료 + 같은 변경 기록 → 항상 같은 해시.
- 서로 독립인 작업의 순서를 바꾸면 결과 상태가 같을 때는 해시도 같지만, 상태가 달라지면
  (예: recode_to_new_column 두 개의 순서를 바꾸면 새 열의 순서가 달라짐) 해시가 다르다.
"""

from __future__ import annotations

import hashlib
import json
import math

from dataprep.values import format_number, nfc

SNAPSHOT_FORMAT = "dataprep.snapshot.v1"
SAMPLE_FORMAT = "dataprep.sample.v1"


def _encode(obj, out: list[str]) -> None:
    if obj is None:
        out.append("null")
    elif obj is True:
        out.append("true")
    elif obj is False:
        out.append("false")
    elif isinstance(obj, int):
        out.append(str(obj))
    elif isinstance(obj, float):
        if not math.isfinite(obj):
            raise ValueError(f"정규 직렬화에 쓸 수 없는 숫자: {obj!r}")
        out.append(format_number(obj))
    elif isinstance(obj, str):
        out.append(json.dumps(nfc(obj), ensure_ascii=False))
    elif isinstance(obj, (list, tuple)):
        out.append("[")
        for i, item in enumerate(obj):
            if i:
                out.append(",")
            _encode(item, out)
        out.append("]")
    elif isinstance(obj, dict):
        keys = []
        for k in obj:
            if not isinstance(k, str):
                raise ValueError(f"dict 키는 문자열이어야 함: {k!r}")
            keys.append((nfc(k), k))
        keys.sort()
        if len({k for k, _ in keys}) != len(keys):
            raise ValueError("NFC 정규화 후 dict 키가 겹침")
        out.append("{")
        for i, (nk, k) in enumerate(keys):
            if i:
                out.append(",")
            out.append(json.dumps(nk, ensure_ascii=False))
            out.append(":")
            _encode(obj[k], out)
        out.append("}")
    else:
        raise ValueError(f"정규 직렬화에 쓸 수 없는 타입: {type(obj).__name__}")


def canonical_bytes(obj) -> bytes:
    out: list[str] = []
    _encode(obj, out)
    return "".join(out).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dataset_canonical_bytes(dataset) -> bytes:
    """Dataset 상태의 정규 직렬화."""
    return canonical_bytes({"format": SNAPSHOT_FORMAT, **dataset.to_dict()})


def snapshot_hash(dataset) -> str:
    return sha256_hex(dataset_canonical_bytes(dataset))
