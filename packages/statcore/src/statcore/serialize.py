"""결과 형식 v1 정규(canonical) 직렬화와 해시.

같은 결과는 운영체제, 입력 순서, 유니코드 정규화 형태와 관계없이 같은 바이트가 된다.

- 키 정렬, 구분자 (",", ":"), ensure_ascii=False, allow_nan=False, UTF-8
- 수는 Python 기본 repr (최단 왕복 표현). 반올림하지 않는다.
- -0.0 은 0.0 으로 쓴다. numpy 스칼라는 Python float/int/bool 로 바꾼다.
- 정수는 정수, 실수는 실수로 유지한다 (508 과 508.0 은 다른 바이트).
- 모든 문자열(키 포함)은 NFC 로 정규화한다.
- tables 는 id 순, 각 표의 cells 는 (row, col) 순으로 정렬한다.
  순서에 의미가 있는 목록(messages, equations, decisions, row, basis, golden)은 그대로 둔다.
- 시간, 기계에 따라 달라지는 값은 넣지 않는다. 예외: ``engine.environment`` (T-36) 는
  결과를 계산한 환경(Python·numpy·scipy 버전, 운영체제·기계)을 기록하려고 to_bytes 에는 들어가지만
  **result_hash 에는 들어가지 않는다** (``hash_payload`` 가 빼고 해시한다). 그래서 내용 해시는
  입력·옵션·결과만의 함수이고, 같은 결과를 다른 기계에서 계산해 환경만 다르면 해시가 같다.
  (선형대수 루틴 때문에 마지막 비트가 다르면 결과 값이 다르므로 해시도 다르다.)
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import numpy as np

from statcore.validate import is_bool, is_int, nfc, validate


def to_python_scalar(value: Any) -> Any:
    """numpy 스칼라를 Python 기본형으로 바꾼다. 그 밖의 값은 그대로 반환한다.

    int, float, str 의 하위 클래스도 기본형으로 바꾼다 (json 출력이 하위 클래스의
    __repr__ 에 영향받지 않도록).
    """
    if is_bool(value):
        return bool(value)
    if is_int(value):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return float(value)
    if isinstance(value, str):
        return str(value)
    return value


def _canonical(value: Any) -> Any:
    """직렬화 직전의 정규 형태로 재귀 변환한다 (원본은 바꾸지 않는다)."""
    value = to_python_scalar(value)
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        # -0.0 == 0.0 이므로 0 이면 모두 +0.0 으로 쓴다.
        return 0.0 if value == 0.0 else value
    if isinstance(value, str):
        return nfc(value)
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(f"키는 문자열이어야 함: {key!r}")
            nkey = nfc(key)
            if nkey in out:
                raise ValueError(f"NFC 정규화 후 키가 중복됨: {nkey!r}")
            out[nkey] = _canonical(item)
        return out
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    raise TypeError(f"직렬화할 수 없는 값: {type(value).__name__}")


def _cell_sort_key(cell: Any) -> tuple:
    if isinstance(cell, dict):
        row = cell.get("row")
        col = cell.get("col")
        if isinstance(row, list) and all(isinstance(p, str) for p in row) and isinstance(col, str):
            return (0, row, col)
    # 형식이 잘못된 셀은 정렬 순서를 정할 수 없으므로 입력 순서대로 뒤에 둔다.
    return (1, [], "")


def _table_sort_key(table: Any) -> tuple:
    if isinstance(table, dict) and isinstance(table.get("id"), str):
        return (0, table["id"])
    return (1, "")


def canonicalize(result: dict) -> dict:
    """정규 형태의 결과 dict 를 반환한다 (NFC, -0.0 처리, numpy 변환, 표/셀 정렬)."""
    data = _canonical(result)
    tables = data.get("tables") if isinstance(data, dict) else None
    if isinstance(tables, list):
        for table in tables:
            if isinstance(table, dict) and isinstance(table.get("cells"), list):
                table["cells"].sort(key=_cell_sort_key)
        tables.sort(key=_table_sort_key)
    return data


def to_bytes(result: dict) -> bytes:
    """결과를 정규 바이트로 직렬화한다.

    검증은 하지 않는다 (from_bytes 와 ResultBuilder.build 가 검증한다).
    NaN, 무한대는 allow_nan=False 에 의해 ValueError 가 된다.
    """
    text = json.dumps(
        canonicalize(result),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return text.encode("utf-8")


# 내용 해시에서 빼는 engine 키 (계산 환경 기록; 결과 내용이 아님)
HASH_EXCLUDED_ENGINE_KEYS = ("environment",)


def hash_payload(result: dict) -> dict:
    """result_hash 가 해시하는 dict: engine 에서 HASH_EXCLUDED_ENGINE_KEYS 를 뺀 얕은 복사본."""
    engine = result.get("engine") if isinstance(result, dict) else None
    if not isinstance(engine, dict) or not any(k in engine for k in HASH_EXCLUDED_ENGINE_KEYS):
        return result
    out = dict(result)
    out["engine"] = {k: v for k, v in engine.items() if k not in HASH_EXCLUDED_ENGINE_KEYS}
    return out


def result_hash(result: dict) -> str:
    """'sha256:' + to_bytes(hash_payload(result)) 의 SHA-256 16진수.

    engine.environment 는 해시하지 않는다 (모듈 설명 참고).
    """
    return "sha256:" + hashlib.sha256(to_bytes(hash_payload(result))).hexdigest()


def _reject_constant(name: str) -> Any:
    raise ValueError(f"JSON 에 {name} 은 허용되지 않음")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"JSON 객체에 키가 중복됨: {key!r}")
        out[key] = value
    return out


def from_bytes(data: bytes) -> dict:
    """바이트를 파싱하고 검증한다. 문제가 있으면 문제 목록을 담은 ValueError."""
    text = data.decode("utf-8")  # 잘못된 UTF-8 이면 UnicodeDecodeError (ValueError 하위)
    result = json.loads(
        text,
        parse_constant=_reject_constant,
        object_pairs_hook=_reject_duplicate_keys,
    )
    problems = validate(result)
    if problems:
        raise ValueError("결과 형식 검증 실패:\n" + "\n".join(problems))
    return result
