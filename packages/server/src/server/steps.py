"""단계 상태 규칙 (T-41 (11)): 변경 기록 작업을 단계별로 나눈다 (통계·SQL 없음).

- 인구통계 처리(3단계) 작업: ``set_value_labels`` (값 레이블), ``recode_to_new_column`` (병합·재코딩 → ``_r`` 새 변수),
  ``set_label`` (변수 레이블), F8 의 ``redefine_derived_column``·``drop_derived_column`` (병합 다시 정의·풀기), ``set_role`` 로 role 을 ``demographic`` 으로 정하는 것.
- 그 밖의 작업은 클린징(2단계) 작업 (값 수정·일괄 치환·행 제외/복원·다른 역할·척도·역문항 표시).
- ``undo`` 는 되돌린 작업의 분류를 따른다.

2단계 "끝남" 표시는 표시할 때의 스냅숏에 묶이지만, 낡음은 클린징 작업 목록이 달라졌을 때만이다 (같은 원자료
계통에서 표시 때와 지금의 클린징 작업 서명이 같으면 인구통계 작업이 더해져도 낡지 않음). 원자료가 다르면 낡음.
"""

from __future__ import annotations

import json

DEMOGRAPHIC_OPS = frozenset({"set_value_labels", "recode_to_new_column", "set_label",
                             "redefine_derived_column", "drop_derived_column"})  # F8: 병합 다시 정의·풀기


def step_of(entry: dict, by_seq: dict[int, dict]) -> str:
    op = entry.get("op")
    if op == "undo":
        target = by_seq.get((entry.get("params") or {}).get("target"))
        return "cleansing" if target is None else step_of(target, by_seq)
    if op in DEMOGRAPHIC_OPS:
        return "demographic"
    if op == "set_role" and (entry.get("params") or {}).get("role") == "demographic":
        return "demographic"
    return "cleansing"


def cleansing_signature(entries: list[dict]) -> list[str]:
    """클린징 작업만의 (작업, 인자) 목록 (정규 JSON 문자열)."""
    by_seq = {e.get("seq"): e for e in entries}
    return [json.dumps({"op": e.get("op"), "params": e.get("params")}, sort_keys=True, ensure_ascii=False)
            for e in entries if step_of(e, by_seq) == "cleansing"]


def cleansing_changed(marked_state, current_state) -> bool:
    """표시 때 스냅숏과 지금 스냅숏 사이에 클린징 작업이 달라졌는가 (원자료가 다르면 True)."""
    if marked_state.base_id != current_state.base_id:
        return True
    return cleansing_signature(list(marked_state.entries)) != cleansing_signature(list(current_state.entries))


__all__ = ["DEMOGRAPHIC_OPS", "cleansing_changed", "cleansing_signature", "step_of"]
