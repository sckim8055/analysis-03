"""분석용 .sav 쓰기 (pandas 는 이 모듈에서만 import 한다).

pyreadstat.write_sav 가 데이터프레임만 받기 때문에 pandas 를 쓴다. 값은 float64 그대로 쓴다
(반올림 없음). 머리글의 생성 날짜·시각(ReadStat 가 현재 시각을 씀)은 고정값으로 덮어써
같은 입력이면 같은 바이트가 되게 한다. 임시 폴더 경로는 파일 안에 들어가지 않는다.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
import pyreadstat

from repro.aliases import check_alias
from repro.errors import ReproError

# 머리글: rec_type(4) prod_name(60) layout(4) nominal(4) compression(4) weight(4) ncases(4) bias(8)
_DATE_OFFSET = 92
FIXED_DATE = b"01 Jan 00"
FIXED_TIME = b"00:00:00"


@dataclass(frozen=True)
class SavColumn:
    alias: str
    values: np.ndarray
    label: str
    value_labels: dict[float, str]
    measure: str  # "scale" | "nominal" | "ordinal"
    format: str  # 예: "F8.0"


def write_sav_bytes(columns: Sequence[SavColumn]) -> bytes:
    """열 목록을 .sav 바이트로 (비압축)."""
    if not columns:
        raise ReproError("no_columns", ".sav 에 쓸 열이 없음")
    data = {}
    for col in columns:
        check_alias(col.alias)
        arr = np.array(col.values, dtype=np.float64, copy=True)
        if arr.ndim != 1 or not np.isfinite(arr).all():
            raise ReproError("invalid_values", "열 값은 유한한 1차원 float64 여야 함", {"alias": col.alias})
        data[col.alias] = arr
    lengths = {len(v) for v in data.values()}
    if len(lengths) != 1:
        raise ReproError("length_mismatch", "열 길이가 다름")
    df = pd.DataFrame(data)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "data.sav")
        pyreadstat.write_sav(
            df,
            path,
            column_labels={c.alias: c.label for c in columns},
            variable_value_labels={c.alias: dict(c.value_labels) for c in columns if c.value_labels},
            variable_measure={c.alias: c.measure for c in columns},
            variable_format={c.alias: c.format for c in columns},
        )
        with open(path, "rb") as fh:
            raw = bytearray(fh.read())
    if raw[:4] != b"$FL2":
        raise ReproError("sav_header", "예상한 .sav 머리글이 아님")
    raw[_DATE_OFFSET:_DATE_OFFSET + 9] = FIXED_DATE
    raw[_DATE_OFFSET + 9:_DATE_OFFSET + 17] = FIXED_TIME
    return bytes(raw)
