"""변수 프로파일·범주 빈도·문자 범주 코드 제안 (T-40 추가; 자료를 바꾸지 않음).

모든 함수는 제외되지 않은 행만 본다 (detect 와 같음).

- ``column_profile(dataset, name)``: 값별 빈도(처음 나온 순서, 숫자 값은 수로 묶음), 결측 수, 숫자 셀의
  최소·최대, 문자 값 여부와 문자 값 수, 척도(scale_min~scale_max) 밖 값 목록 (``{"row_id", "value"}``,
  척도가 있는 열만).
- ``category_frequencies(dataset, name, threshold=30)``: 범주마다 빈도·값 라벨과 ``small`` (빈도 < threshold).
- ``suggest_codes(dataset, name)``: 문자로 들어온 범주에 숫자 코드 1, 2, … 를 제안한다 (적용하지 않음 — 사용자가
  확인한 뒤 변경 작업으로 바꾼다). 순서: 모든 범주에 숫자가 들어 있고 첫 숫자가 서로 다르면 그 숫자 순
  (``"20대" < "30대"``, ``"1학년" < "2학년"``; basis ``natural``), 아니면 처음 나온 순서 (basis ``first_appearance``).
  숫자 셀은 이미 코드이므로 제안하지 않는다 (``numeric_values`` 에 개수).
"""

from __future__ import annotations

import re

from dataprep.detect import SMALL_GROUP_THRESHOLD
from dataprep.errors import DataprepError
from dataprep.model import Dataset
from dataprep.values import format_code, numeric_value

_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _included(dataset: Dataset, name: str) -> list[tuple[int, object]]:
    if name not in dataset.names:
        raise DataprepError("unknown_column", f"열이 없음: {name}", {"column": name})
    pos = {rid: i for i, rid in enumerate(dataset.row_ids)}
    values = dataset.column(name)
    return [(rid, values[pos[rid]]) for rid in dataset.included_row_ids]


def _counts(cells: list[tuple[int, object]]) -> list[tuple[object, int, bool]]:
    """[(값, 빈도, 숫자인지)] 처음 나온 순서 (숫자 값은 수로 묶는다)."""
    out: dict[tuple, list] = {}
    for _rid, v in cells:
        if v is None:
            continue
        x = numeric_value(v)
        key = ("n", x) if x is not None else ("s", v)
        if key not in out:
            out[key] = [x if x is not None else v, 0, x is not None]
        out[key][1] += 1
    return [tuple(v) for v in out.values()]


def _label(dataset: Dataset, name: str, value, numeric: bool) -> str | None:
    code = format_code(value) if numeric else value
    return dataset.meta(name).value_labels.get(code)


def column_profile(dataset: Dataset, name: str) -> dict:
    cells = _included(dataset, name)
    meta = dataset.meta(name)
    counts = _counts(cells)
    nums = [numeric_value(v) for _r, v in cells if v is not None and numeric_value(v) is not None]
    texts = [v for _r, v in cells if v is not None and numeric_value(v) is None]
    out_of_range = []
    if meta.scale_min is not None and meta.scale_max is not None:
        for rid, v in cells:
            x = None if v is None else numeric_value(v)
            if x is not None and not meta.scale_min <= x <= meta.scale_max:
                out_of_range.append({"row_id": rid, "value": x})
    return {
        "column": name, "role": meta.role, "label": meta.label,
        "scale_min": meta.scale_min, "scale_max": meta.scale_max, "reverse": meta.reverse,
        "n": len(cells), "missing": sum(1 for _r, v in cells if v is None),
        "numeric_count": len(nums), "text_count": len(texts), "has_text": bool(texts),
        "min": min(nums) if nums else None, "max": max(nums) if nums else None,
        "frequencies": [{"value": v, "count": c, "numeric": isnum, "label": _label(dataset, name, v, isnum),
                         "out_of_range": bool(isnum and meta.scale_min is not None and meta.scale_max is not None
                                              and not meta.scale_min <= v <= meta.scale_max)}
                        for v, c, isnum in counts],
        "out_of_range": out_of_range,
    }


def category_frequencies(dataset: Dataset, name: str, threshold: int = SMALL_GROUP_THRESHOLD) -> dict:
    cells = _included(dataset, name)
    rows = [{"value": v, "count": c, "numeric": isnum, "label": _label(dataset, name, v, isnum),
             "small": c < threshold} for v, c, isnum in _counts(cells)]
    return {"column": name, "threshold": threshold, "n": len(cells),
            "missing": sum(1 for _r, v in cells if v is None), "categories": rows}


def suggest_codes(dataset: Dataset, name: str) -> dict:
    counts = _counts(_included(dataset, name))
    texts = [(v, c) for v, c, isnum in counts if not isnum]
    numeric = sum(1 for _v, _c, isnum in counts if isnum)
    firsts = []
    for v, _c in texts:
        m = _NUMBER.search(str(v))
        firsts.append(None if m is None else float(m.group()))
    natural = bool(texts) and all(f is not None for f in firsts) and len(set(firsts)) == len(firsts)
    order = list(range(len(texts)))
    if natural:
        order.sort(key=lambda i: firsts[i])
    suggestion = [{"value": texts[i][0], "count": texts[i][1], "code": k}
                  for k, i in enumerate(order, start=1)]
    return {"column": name, "basis": "natural" if natural else "first_appearance", "suggestion": suggestion,
            "numeric_values": numeric, "applied": False}


__all__ = ["category_frequencies", "column_profile", "suggest_codes"]
