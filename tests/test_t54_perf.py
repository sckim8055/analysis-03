"""T-54 N1(1): 분석 표본 확정(AnalysisSample.confirm)의 O(행²×열) 복사를 없앤 수정.

- 예전 구현(열 전체를 행마다 복사)을 이 파일의 ``_old_confirm`` 에 그대로 두고, 무작위 자료(결측·숫자 문자열·숫자가 아닌
  문자열·척도 밖 값·제외 행·역할 섞임)에서 새 구현과 결과가 **비트 단위로 같은지** 본다 (row_ids, sample_hash, 원래 셀,
  float64 배열의 바이트, 거부 목록).
- 성능: 50,000 행 × 20 열 확정이 3 초 안 (2 코어 CI 기준 목표; 수정 전 141.9 초, 수정 뒤 약 0.35 초 — 보고서).
"""

from __future__ import annotations

import random
import time

import numpy as np
import pytest

from dataprep import AnalysisSample, ChangeLog, Dataset, SampleRefusal, apply
from dataprep.canonical import SAMPLE_FORMAT, canonical_bytes, sha256_hex
from dataprep.model import ColumnMeta
from dataprep.values import numeric_value

PERF_ROWS, PERF_COLS, PERF_BOUND_S = 50_000, 20, 3.0


def _old_confirm(snapshot):
    """T-54 이전의 AnalysisSample.confirm (비교 기준; 결과 값만 dict 로)."""
    ds = snapshot.dataset
    included = ds.included_row_ids
    pos = {rid: i for i, rid in enumerate(ds.row_ids)}
    idx = [pos[rid] for rid in included]
    offenses: list[dict] = []
    if not included:
        offenses.append({"problem": "empty_sample", "column": None, "row_id": None, "value": None})
    numeric = {}
    for name in ds.names:
        meta = ds.meta(name)
        if meta.role not in ("item", "demographic"):
            continue
        is_item = meta.role == "item"
        if is_item and (meta.scale_min is None or meta.scale_max is None):
            offenses.append({"problem": "item_without_scale", "column": name, "row_id": None, "value": None})
        values = ds.column(name)
        out = np.empty(len(idx), dtype=np.float64)
        for j, (rid, i) in enumerate(zip(included, idx)):
            v = values[i]
            if v is None:
                offenses.append({"problem": "missing", "column": name, "row_id": rid, "value": None})
                continue
            x = numeric_value(v)
            if x is None:
                offenses.append({"problem": "non_numeric", "column": name, "row_id": rid, "value": v})
                continue
            if is_item and meta.scale_min is not None and meta.scale_max is not None and not (
                meta.scale_min <= x <= meta.scale_max
            ):
                offenses.append({"problem": "out_of_range", "column": name, "row_id": rid, "value": x})
                continue
            out[j] = x
        numeric[name] = out
    if offenses:
        return {"refusal": tuple(offenses)}
    columns = {n: tuple(ds.column(n)[i] for i in idx) for n in ds.names}
    return {"row_ids": tuple(included), "columns": columns, "numeric": numeric,
            "hash": sha256_hex(canonical_bytes({"format": SAMPLE_FORMAT, "snapshot_hash": snapshot.snapshot_hash,
                                                "row_ids": list(included)}))}


def _random_snapshot(rnd: random.Random, n: int, k: int, *, dirty: bool):
    cols, book = {}, {}
    for j in range(k):
        name = f"c{j}"
        kind = rnd.choice(["item", "item", "demographic", "other"])
        vals = []
        for _ in range(n):
            r = rnd.random()
            if dirty and r < 0.03:
                vals.append(None)
            elif dirty and r < 0.05:
                vals.append(rnd.choice(["x", "모름", " "]))
            elif dirty and r < 0.07:
                vals.append(float(rnd.choice([0, 6, 99])))
            elif r < 0.2:
                vals.append(str(rnd.randint(1, 5)))  # 숫자 문자열
            else:
                vals.append(float(rnd.randint(1, 5)) + (0.5 if kind == "other" and r > 0.9 else 0.0))
        cols[name] = vals
        if kind == "item":
            book[name] = ColumnMeta(role="item", scale_min=1, scale_max=5, reverse=rnd.random() < 0.3)
        elif kind == "demographic":
            book[name] = ColumnMeta(role="demographic")
        else:
            book[name] = ColumnMeta(role="other")
    raw = Dataset(cols, codebook=book)
    log = ChangeLog(raw, operator="t")
    for rid in rnd.sample(range(1, n + 1), k=max(1, n // 10)):
        log.exclude_row(rid, reason="제외")
    return apply(raw, log)


def _assert_same(old: dict, new) -> None:
    if "refusal" in old:
        assert isinstance(new, SampleRefusal)
        assert new.offenses == old["refusal"]
        return
    assert isinstance(new, AnalysisSample)
    assert new.row_ids == old["row_ids"]
    assert new.sample_hash == old["hash"]
    assert new.names == list(old["columns"])
    assert new._columns == old["columns"]
    for n in new.names:
        assert all(type(a) is type(b) for a, b in zip(new._columns[n], old["columns"][n]))
    assert set(new._numeric) == set(old["numeric"])
    for n, arr in old["numeric"].items():
        got = new._numeric[n]
        assert got.dtype == np.float64 and got.tobytes() == arr.tobytes()  # 비트 단위로 같음


@pytest.mark.parametrize("seed", range(12))
def test_confirm_equals_previous_implementation(seed: int) -> None:
    rnd = random.Random(seed)
    snap = _random_snapshot(rnd, rnd.randint(1, 300), rnd.randint(1, 12), dirty=seed % 2 == 0)
    _assert_same(_old_confirm(snap), AnalysisSample.confirm(snap))


def test_confirm_equals_previous_implementation_clean_sample() -> None:
    """거부 없이 확정되는 경우 (숫자 문자열 섞임, 제외 행, other 열)."""
    for seed in range(5):
        snap = _random_snapshot(random.Random(100 + seed), 250, 9, dirty=False)
        new = AnalysisSample.confirm(snap)
        assert new.ok
        _assert_same(_old_confirm(snap), new)


def test_confirm_50k_by_20_is_fast() -> None:
    rnd = random.Random(1)
    cols = {f"q{j}": [float(rnd.randint(1, 5)) for _ in range(PERF_ROWS)] for j in range(PERF_COLS)}
    book = {n: ColumnMeta(role="item", scale_min=1, scale_max=5) for n in cols}
    snap = apply(Dataset(cols, codebook=book), [])
    t0 = time.perf_counter()
    sample = AnalysisSample.confirm(snap)
    elapsed = time.perf_counter() - t0
    assert sample.ok and sample.n == PERF_ROWS
    assert elapsed < PERF_BOUND_S, f"50k×20 확정 {elapsed:.2f}초 (한도 {PERF_BOUND_S}초)"
