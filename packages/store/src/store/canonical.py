"""정규 JSON 과 해시.

JSON 열(jsonb)에 넣는 값은 모두 여기서 정규 텍스트로 만든다 (키 정렬, 공백 없음,
ensure_ascii=False, NaN·무한대 금지, UTF-8). 같은 값은 항상 같은 바이트와 해시가 된다.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    """정규 JSON 텍스트. 직렬화할 수 없는 값(NaN, 무한대, 집합 등)은 ValueError/TypeError."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def canonical_json_bytes(value: Any) -> bytes:
    return canonical_json(value).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
