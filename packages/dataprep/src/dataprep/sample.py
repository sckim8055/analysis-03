"""분석 표본 확정 (AnalysisSample.confirm) 과 statcore 로 넘길 배열.

``AnalysisSample.confirm(snapshot)``
- 제외되지 않은 행에서 role 이 item 또는 demographic 인 열에 결측(missing), 숫자가 아닌 값
  (non_numeric), 척도 밖 문항 값(out_of_range)이 있거나, 척도가 정해지지 않은 문항
  (item_without_scale), 남은 행이 없음(empty_sample) 이면 거부한다:
  ``SampleRefusal(offenses=…)`` 를 돌려준다 (열 순서, 그 안에서 행 순서).
- 문제가 없으면 고정된 ``AnalysisSample``: 포함 row_ids, n, sample_hash.
  sample_hash = SHA-256(정규 직렬화 {format, snapshot_hash, row_ids}).
- 숫자 값은 float 셀 그대로, 숫자 문자열은 엄격한 해석으로 float 로 바꾼다.

``sample.item_matrix(names)`` 는 문항 배열과 함께 reverse 속성을 메타데이터로만 넘긴다
(자료에 적용하지 않음 — statcore 의 reverse 인자로 넘긴다).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from dataprep.canonical import SAMPLE_FORMAT, canonical_bytes, sha256_hex
from dataprep.changelog import Snapshot
from dataprep.errors import DataprepError
from dataprep.model import ColumnMeta
from dataprep.values import numeric_value


@dataclass(frozen=True)
class SampleRefusal:
    """확정 거부. offenses 의 각 항목: {"problem", "column", "row_id", "value"}."""

    offenses: tuple[dict, ...]
    ok: bool = False


@dataclass(frozen=True)
class ItemMatrix:
    """문항 배열 (n × k, 읽기 전용)과 문항 속성. reverse 는 적용하지 않은 메타데이터."""

    names: tuple[str, ...]
    values: np.ndarray
    reverse: tuple[str, ...]
    scale_min: tuple[float, ...]
    scale_max: tuple[float, ...]

    def as_dict(self) -> dict[str, np.ndarray]:
        """{문항: float64 1차원 복사본} (statcore 함수의 items 인자)."""
        return {name: self.values[:, j].copy() for j, name in enumerate(self.names)}

    def common_scale(self) -> tuple[float, float]:
        """모든 문항의 척도가 같으면 (최소, 최대), 다르면 mixed_scales 오류."""
        pairs = set(zip(self.scale_min, self.scale_max))
        if len(pairs) != 1:
            raise DataprepError(
                "mixed_scales", "문항의 척도가 서로 다름",
                {"scales": {n: [lo, hi] for n, lo, hi in zip(self.names, self.scale_min, self.scale_max)}},
            )
        return pairs.pop()


def _readonly(arr: np.ndarray) -> np.ndarray:
    arr.setflags(write=False)
    return arr


class AnalysisSample:
    """확정된 분석 표본 (고정; 배열은 복사본으로 돌려줌)."""

    ok = True

    def __init__(self, *, snapshot_hash: str, row_ids: tuple[int, ...], columns: dict,
                 codebook: dict[str, ColumnMeta], numeric: dict[str, np.ndarray]) -> None:
        self._snapshot_hash = snapshot_hash
        self._row_ids = row_ids
        self._columns = columns  # 이름 → 포함 행의 원래 셀 (튜플)
        self._codebook = codebook
        self._numeric = numeric  # item·demographic 열의 float64 배열 (읽기 전용)
        self._hash = sha256_hex(
            canonical_bytes({"format": SAMPLE_FORMAT, "snapshot_hash": snapshot_hash, "row_ids": list(row_ids)})
        )

    # ---- 확정 ----
    @classmethod
    def confirm(cls, snapshot: Snapshot) -> AnalysisSample | SampleRefusal:
        ds = snapshot.dataset
        included = ds.included_row_ids
        pos = {rid: i for i, rid in enumerate(ds.row_ids)}
        idx = [pos[rid] for rid in included]
        offenses: list[dict] = []
        if not included:
            offenses.append({"problem": "empty_sample", "column": None, "row_id": None, "value": None})
        numeric: dict[str, np.ndarray] = {}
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
            numeric[name] = _readonly(out)
        if offenses:
            return SampleRefusal(tuple(offenses))
        # T-54 (N1): 열은 한 번만 꺼낸다 (예전에는 생성식 안에서 행마다 ds.column(n) 으로 열 전체를 복사 — O(행²×열))
        columns = {}
        for n in ds.names:
            values = ds.column(n)
            columns[n] = tuple(values[i] for i in idx)
        return cls(
            snapshot_hash=snapshot.snapshot_hash,
            row_ids=tuple(included),
            columns=columns,
            codebook=ds.codebook,
            numeric=numeric,
        )

    # ---- 읽기 ----
    @property
    def row_ids(self) -> tuple[int, ...]:
        return self._row_ids

    @property
    def n(self) -> int:
        return len(self._row_ids)

    @property
    def sample_hash(self) -> str:
        return self._hash

    @property
    def snapshot_hash(self) -> str:
        return self._snapshot_hash

    @property
    def names(self) -> list[str]:
        return list(self._columns)

    def meta(self, name: str) -> ColumnMeta:
        self._require(name)
        return self._codebook[name].copy()

    def _require(self, name: str) -> None:
        if name not in self._columns:
            raise DataprepError("unknown_column", f"없는 열: {name!r}", {"column": name})

    def column(self, name: str) -> np.ndarray:
        """열의 float64 배열 (복사본). item·demographic 열은 확정 때 검사됨.

        role 이 other 인 열은 여기서 검사해, 결측이나 숫자가 아닌 값이 있으면
        ``column_not_numeric`` 오류 (문제 셀 목록).
        """
        self._require(name)
        if name in self._numeric:
            return self._numeric[name].copy()
        bad, out = [], np.empty(self.n, dtype=np.float64)
        for j, (rid, v) in enumerate(zip(self._row_ids, self._columns[name])):
            x = numeric_value(v)
            if x is None:
                bad.append({"row_id": rid, "value": v})
            else:
                out[j] = x
        if bad:
            raise DataprepError("column_not_numeric", f"숫자로 쓸 수 없는 열: {name!r}", {"column": name, "cells": bad})
        return out

    def item_matrix(self, names: Sequence[str]) -> ItemMatrix:
        """문항 배열 (n × k). 모두 role == 'item' 이어야 한다 (아니면 not_item)."""
        names = list(names)
        if not names:
            raise DataprepError("no_items", "문항이 없음", {})
        if len(set(names)) != len(names):
            raise DataprepError("duplicate_items", "문항 이름이 겹침", {"items": names})
        for n in names:
            self._require(n)
        not_items = [n for n in names if self._codebook[n].role != "item"]
        if not_items:
            raise DataprepError("not_item", "role 이 item 이 아닌 열", {"columns": not_items})
        values = np.column_stack([self._numeric[n] for n in names]) if self.n else np.empty((0, len(names)))
        metas = [self._codebook[n] for n in names]
        return ItemMatrix(
            names=tuple(names),
            values=_readonly(np.array(values, dtype=np.float64)),
            reverse=tuple(n for n, m in zip(names, metas) if m.reverse),
            scale_min=tuple(m.scale_min for m in metas),
            scale_max=tuple(m.scale_max for m in metas),
        )
