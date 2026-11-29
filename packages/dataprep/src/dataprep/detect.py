"""자료 점검 (발견 사항만 돌려주고 아무것도 바꾸지 않음).

모든 점검은 제외되지 않은 행만 본다. 문항 = role "item", 인구학 변수 = role "demographic".

- out_of_range: 문항의 숫자 값이 척도(scale_min~scale_max) 밖 (척도가 없는 문항은 건너뜀)
- non_numeric: 문항 열의 비어 있지 않은, 숫자로 해석되지 않는 셀
- missing: 문항·인구학 변수 열의 결측 셀
- straight_lining: 문항이 5개 이상일 때 모든 문항 값이 있고 모두 같은 행의 row_id
- duplicates: 문항 + 인구학 변수 값이 완전히 같은 행 묶음 (row_id 목록, 2행 이상)
- reverse_candidates: 문항마다 '나머지 문항 평균' 과의 Pearson 상관이 음수인 문항
  (모든 문항 값이 숫자인 행만 사용; 문항 2개 이상, 행 3개 이상 필요).
  저장된 원값으로 계산한다 (reverse 속성은 적용하지 않고 already_reverse 로 알려 줌).
"""

from __future__ import annotations

import numpy as np

from dataprep.model import Dataset
from dataprep.values import format_code, numeric_value

STRAIGHT_LINING_MIN_ITEMS = 5
SMALL_GROUP_THRESHOLD = 30


def _cell_key(v):
    if v is None:
        return None
    x = numeric_value(v)
    return ("n", x) if x is not None else ("s", v)


def detect_issues(dataset: Dataset) -> dict:
    items = dataset.columns_with_role("item")
    demos = dataset.columns_with_role("demographic")
    included = dataset.included_row_ids
    pos = {rid: i for i, rid in enumerate(dataset.row_ids)}
    idx = [pos[rid] for rid in included]
    cols = {n: dataset.column(n) for n in items + demos}
    notes: list[str] = []

    out_of_range, non_numeric, missing = [], [], []
    for name in items + demos:
        meta = dataset.meta(name)
        values = cols[name]
        for rid, i in zip(included, idx):
            v = values[i]
            if v is None:
                missing.append({"row_id": rid, "column": name})
                continue
            if meta.role != "item":
                continue
            x = numeric_value(v)
            if x is None:
                non_numeric.append({"row_id": rid, "column": name, "value": v})
            elif meta.scale_min is not None and meta.scale_max is not None and not (
                meta.scale_min <= x <= meta.scale_max
            ):
                out_of_range.append(
                    {"row_id": rid, "column": name, "value": x,
                     "scale_min": meta.scale_min, "scale_max": meta.scale_max}
                )
        if meta.role == "item" and (meta.scale_min is None or meta.scale_max is None):
            notes.append(f"척도가 없는 문항은 범위 점검을 건너뜀: {name}")

    # 문항 숫자 행렬 (모든 문항이 숫자인 행만)
    complete_rows: list[int] = []
    matrix: list[list[float]] = []
    for rid, i in zip(included, idx):
        row = [numeric_value(cols[n][i]) for n in items]
        if items and all(x is not None for x in row):
            complete_rows.append(rid)
            matrix.append(row)

    straight = []
    if len(items) >= STRAIGHT_LINING_MIN_ITEMS:
        for rid, row in zip(complete_rows, matrix):
            if all(x == row[0] for x in row):
                straight.append(rid)
    else:
        notes.append(f"문항이 {STRAIGHT_LINING_MIN_ITEMS}개 미만이라 일자 응답 점검을 건너뜀")

    groups: dict[tuple, list[int]] = {}
    keyed = items + demos
    if keyed:
        for rid, i in zip(included, idx):
            key = tuple(_cell_key(cols[n][i]) for n in keyed)
            groups.setdefault(key, []).append(rid)
    duplicates = [g for g in groups.values() if len(g) > 1]
    duplicates.sort(key=lambda g: pos[g[0]])

    reverse = []
    if len(items) >= 2 and len(matrix) >= 3:
        X = np.asarray(matrix, dtype=np.float64)
        k = X.shape[1]
        total = X.sum(axis=1)
        for j, name in enumerate(items):
            x = X[:, j]
            other = (total - x) / (k - 1)
            dx, do = x - x.mean(), other - other.mean()
            denom = float(np.sqrt(np.dot(dx, dx) * np.dot(do, do)))
            if denom == 0.0:
                notes.append(f"분산이 0 이라 상관을 계산하지 않음: {name}")
                continue
            r = float(np.dot(dx, do)) / denom
            if r < 0:
                reverse.append(
                    {"item": name, "r": r, "n": len(matrix),
                     "already_reverse": dataset.meta(name).reverse}
                )
    else:
        notes.append("역문항 후보 점검에는 문항 2개 이상, 완전한 행 3개 이상이 필요함")

    return {
        "out_of_range": out_of_range,
        "non_numeric": non_numeric,
        "missing": missing,
        "straight_lining": straight,
        "duplicates": duplicates,
        "reverse_candidates": reverse,
        "notes": notes,
    }


def small_groups(dataset: Dataset, threshold: int = SMALL_GROUP_THRESHOLD) -> dict[str, list[dict]]:
    """인구학 변수마다 빈도가 threshold 미만인 범주 (제외되지 않은 행, 결측은 세지 않음).

    {열: [{"value": 값, "count": 빈도, "label": 값 라벨 또는 None}, ...]} — 작은 집단이 있는
    열만 담고, 범주는 처음 나온 순서.
    """
    out: dict[str, list[dict]] = {}
    pos = {rid: i for i, rid in enumerate(dataset.row_ids)}
    included = [pos[rid] for rid in dataset.included_row_ids]
    for name in dataset.columns_with_role("demographic"):
        values = dataset.column(name)
        labels = dataset.meta(name).value_labels
        counts: dict[tuple, list] = {}
        for i in included:
            v = values[i]
            if v is None:
                continue
            key = _cell_key(v)
            if key not in counts:
                counts[key] = [v, 0]
            counts[key][1] += 1
        small = []
        for key, (value, count) in counts.items():
            if count < threshold:
                code = format_code(key[1]) if key[0] == "n" else value
                small.append({"value": value, "count": count, "label": labels.get(code)})
        if small:
            out[name] = small
    return out
