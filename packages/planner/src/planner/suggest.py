"""변수 매핑 자동 제안 (T-41; 문항 이름만 봄, 순수 함수, 적용하지 않음 — 계획서 4.4).

``suggest_mapping(items) -> dict``
- 문항 이름을 ``<접두어><번호>`` 또는 ``<접두어><번호>_<번호>`` (구분자 ``_ . -``) 로 읽는다. 접두어는 숫자가
  아닌 앞부분 (끝의 구분자는 뺌), 대소문자는 그대로 비교한다.
- 접두어가 같은 문항 → 변수 후보 하나 (이름 = 접두어, 처음 나온 순서).
- 하위요인 후보: 번호가 두 단계면 첫 번호마다 하나 (``a1_1, a1_2, a2_1`` → ``a1``, ``a2``). 한 단계면 번호를
  정렬해 연속 번호 덩어리마다 하나 (``a1..a4, a7..a9`` → ``a_1``, ``a_2``); 덩어리가 하나면 하위요인도 하나
  (이름 = 접두어).
- 규칙에 맞지 않는 이름은 ``unmatched`` 에 그대로 (조용히 버리지 않음). 같은 이름이 두 번 나오면
  ``duplicates`` 에 적고 한 번만 쓴다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

SUGGEST_FORMAT = "planner.mapping_suggestion.v1"
_NAME = re.compile(r"^(?P<prefix>.*?[^\d_.\-])[_.\-]?(?P<n1>\d+)(?:[_.\-](?P<n2>\d+))?$")


def _parse(name: str):
    m = _NAME.match(name)
    if m is None:
        return None
    return m.group("prefix"), int(m.group("n1")), None if m.group("n2") is None else int(m.group("n2"))


def suggest_mapping(items: Sequence[str]) -> dict:
    seen: list[str] = []
    duplicates: list[str] = []
    for name in items:
        if not isinstance(name, str) or not name:
            raise ValueError("items: 비어 있지 않은 문자열 목록")
        if name in seen:
            if name not in duplicates:
                duplicates.append(name)
            continue
        seen.append(name)
    groups: dict[str, list[tuple[str, int, int | None]]] = {}
    unmatched: list[str] = []
    for name in seen:
        p = _parse(name)
        if p is None:
            unmatched.append(name)
            continue
        groups.setdefault(p[0], []).append((name, p[1], p[2]))
    variables = []
    for prefix, members in groups.items():
        two_level = all(n2 is not None for _n, _a, n2 in members)
        subs: list[dict] = []
        if two_level:
            by_first: dict[int, list[str]] = {}
            for name, n1, _n2 in sorted(members, key=lambda t: (t[1], t[2])):
                by_first.setdefault(n1, []).append(name)
            subs = [{"name": f"{prefix}{k}", "items": v, "basis": "two_level_number"} for k, v in by_first.items()]
        else:
            ordered = sorted(members, key=lambda t: (t[1], t[2] or 0, t[0]))
            runs: list[list[tuple]] = []
            for m in ordered:
                if runs and m[1] in (runs[-1][-1][1], runs[-1][-1][1] + 1):
                    runs[-1].append(m)
                else:
                    runs.append([m])
            if len(runs) == 1:
                subs = [{"name": prefix, "items": [m[0] for m in runs[0]], "basis": "single_run"}]
            else:
                subs = [{"name": f"{prefix}_{i}", "items": [m[0] for m in r], "basis": "number_run"}
                        for i, r in enumerate(runs, start=1)]
        variables.append({"name": prefix, "items": [m[0] for m in members], "sub_factors": subs})
    return {"format": SUGGEST_FORMAT, "variables": variables, "unmatched": unmatched, "duplicates": duplicates,
            "applied": False}


__all__ = ["SUGGEST_FORMAT", "suggest_mapping"]
