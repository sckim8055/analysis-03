"""분석용 .sav 쓰기 (pandas 는 이 모듈에서만 import 한다).

pyreadstat.write_sav 가 데이터프레임만 받기 때문에 pandas 를 쓴다. 값은 float64 그대로 쓴다
(반올림 없음). 머리글의 생성 날짜·시각(ReadStat 가 현재 시각을 씀)은 고정값으로 덮어써
같은 입력이면 같은 바이트가 되게 한다. 임시 폴더 경로는 파일 안에 들어가지 않는다.

임시 파일 (T-43): pyreadstat.write_sav 는 경로에만 쓸 수 있어 평문 .sav 가 잠깐 파일로 생긴다. 그래서
- 메모리 파일 시스템이 있으면 (Linux 의 ``/dev/shm``) 그 안에, 없으면 시스템 임시 폴더에 이 사용자만 읽을 수 있는
  새 폴더(``tempfile.mkdtemp``: 0700)를 만들어 쓴다.
- 읽은 뒤 ``finally`` 에서 파일을 같은 크기의 0 바이트로 덮어쓰고(fsync) 지운 다음 폴더를 지운다 (예외가 나도).
- 덮어쓰기는 저널링·SSD 의 웨어 레벨링 때문에 디스크에서 내용을 완전히 없앤다고 보장하지 못한다. Windows 에서는
  메모리 파일 시스템이 없으므로 임시 폴더가 암호화된 디스크(BitLocker 등)에 있는 것이 좋다 (docs/backup.md).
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


MEMORY_TMP_DIRS = ("/dev/shm",)


def private_temp_dir() -> str:
    """이 사용자만 쓸 수 있는 새 임시 폴더 (메모리 파일 시스템이 있으면 그 안)."""
    for base in MEMORY_TMP_DIRS:
        if os.path.isdir(base) and os.access(base, os.W_OK | os.X_OK):
            try:
                return tempfile.mkdtemp(prefix="a03-", dir=base)
            except OSError:
                continue
    return tempfile.mkdtemp(prefix="a03-")


def shred_and_remove(folder: str) -> None:
    """폴더 안의 파일을 0 으로 덮어쓰고 지운 뒤 폴더를 지운다 (오류가 나도 남은 것을 계속 지운다)."""
    try:
        names = os.listdir(folder)
    except OSError:
        names = []
    for name in names:
        p = os.path.join(folder, name)
        try:
            if os.path.isfile(p) and not os.path.islink(p):
                size = os.path.getsize(p)
                with open(p, "r+b") as fh:
                    remaining = size
                    block = b"\x00" * min(size, 1024 * 1024) if size else b""
                    while remaining > 0:
                        n = min(remaining, len(block))
                        fh.write(block[:n])
                        remaining -= n
                    fh.flush()
                    os.fsync(fh.fileno())
        except OSError:
            pass
        try:
            os.remove(p)
        except OSError:
            pass
    try:
        os.rmdir(folder)
    except OSError:
        pass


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
    tmp = private_temp_dir()
    path = os.path.join(tmp, "data.sav")
    try:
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
    finally:
        shred_and_remove(tmp)
    if raw[:4] != b"$FL2":
        raise ReproError("sav_header", "예상한 .sav 머리글이 아님")
    raw[_DATE_OFFSET:_DATE_OFFSET + 9] = FIXED_DATE
    raw[_DATE_OFFSET + 9:_DATE_OFFSET + 17] = FIXED_TIME
    return bytes(raw)
