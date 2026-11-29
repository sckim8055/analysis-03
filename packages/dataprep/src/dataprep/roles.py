"""역할 제안 (제안만 돌려주고 적용하지 않음).

규칙 (열마다, 결측은 빼고 본다)
1. 이름이 구글 설문지 타임스탬프 열('타임스탬프', 'Timestamp'; 대소문자 무시) → "other".
2. 모든 값이 정수(숫자 문자열 포함)이고 서로 다른 값이 11개 이하, 최솟값 ≥ 0, 이름이
   '영문자+숫자' 꼴(예: a01, xb3) → "item". 척도는 관측 최솟값·최댓값이며, 그럴듯하면
   흔한 척도로 넓힌다: 최솟값 ≥ 1 이고 최댓값이 3~5 → 1–5, 6~7 → 1–7.
3. 그 밖에 서로 다른 값이 12개 이하 → "demographic", 아니면 "other".
"""

from __future__ import annotations

import re

from dataprep.model import Dataset
from dataprep.values import numeric_value

_ITEM_NAME_RE = re.compile(r"[A-Za-z]+[0-9]+")
TIMESTAMP_NAMES = ("타임스탬프", "timestamp")
ITEM_MAX_DISTINCT = 11
DEMOGRAPHIC_MAX_DISTINCT = 12


def _widen(lo: float, hi: float) -> tuple[float, float]:
    if lo >= 1 and 3 <= hi <= 5:
        return 1.0, 5.0
    if lo >= 1 and 6 <= hi <= 7:
        return 1.0, 7.0
    return lo, hi


def suggest_role(name: str, values: list) -> dict:
    present = [v for v in values if v is not None]
    if name.strip().casefold() in TIMESTAMP_NAMES:
        return {"role": "other", "scale_min": None, "scale_max": None, "rule": "timestamp"}
    numbers = [numeric_value(v) for v in present]
    if (
        present
        and all(x is not None and x.is_integer() for x in numbers)
        and _ITEM_NAME_RE.fullmatch(name)
    ):
        distinct = set(numbers)
        if len(distinct) <= ITEM_MAX_DISTINCT and min(distinct) >= 0:
            lo, hi = _widen(min(distinct), max(distinct))
            return {"role": "item", "scale_min": lo, "scale_max": hi, "rule": "item"}
    keys = {("n", x) if x is not None else ("s", v) for x, v in zip(numbers, present)}
    if len(keys) <= DEMOGRAPHIC_MAX_DISTINCT:
        return {"role": "demographic", "scale_min": None, "scale_max": None, "rule": "few_values"}
    return {"role": "other", "scale_min": None, "scale_max": None, "rule": "many_values"}


def suggest_roles(dataset: Dataset) -> dict[str, dict]:
    """{열 이름: {"role", "scale_min", "scale_max", "rule"}} (열 순서). 자료를 바꾸지 않는다."""
    return {name: suggest_role(name, dataset.column(name)) for name in dataset.names}
