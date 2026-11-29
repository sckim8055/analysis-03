"""골든 비교 실행기: 엔진 결과 셀과 SPSS 22 기대값(expected_spss.json) 셀을 대조한다.

- 주소
  - 우리 셀: ``(표 id, 행, 열)`` — 행은 문자열 목록(또는 튜플), 열은 문자열 (결과 형식 v1).
  - 기대 셀: ``(표 id, 행, 열)`` — 행·열 모두 문자열 목록 (tools/golden/README.md 의 형식).
    층(layer)은 S1·S2 에 없으므로 빈 층만 찾는다.
- mapping: ``[((우리 표, 우리 행, 우리 열), (기대 표, 기대 행, 기대 열)), ...]``.
  우리 셀 하나가 기대 셀 여러 개에 대응할 수 있다 (예: 퍼센트 = 올바른 퍼센트).
- 허용 오차: ``|a−e| <= 1e-9`` 또는 ``|a−e| <= 1e-7·|e|``. 부호를 그대로 비교한다
  (절댓값 비교는 어디에도 없다).
"""

from __future__ import annotations

import difflib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from statcore.result import get_cell

ROOT = Path(__file__).resolve().parents[1]
SYN = ROOT / "golden" / "synthetic"

ABS_TOL = 1e-9
REL_TOL = 1e-7


def load_expected(set_name: str) -> dict:
    """golden/synthetic/<set_name>/expected_spss.json 을 읽는다."""
    path = SYN / set_name / "expected_spss.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _addr_text(table_id: str, row, col) -> str:
    return f"{table_id} | {list(row)!r} | {list(col) if not isinstance(col, str) else col!r}"


def _find_expected(expected: dict, table_id: str, row, col, layer=()) -> dict | None:
    row, col, layer = list(row), list(col), list(layer)
    for table in expected["tables"]:
        if table["id"] != table_id:
            continue
        for cell in table["cells"]:
            if cell["row"] == row and cell["col"] == col and cell.get("layer", []) == layer:
                return cell
    return None


def expected_cell(expected: dict, table_id: str, row, col, layer=()) -> float:
    """기대 셀의 값. 없으면 비슷한 주소를 나열한 KeyError."""
    cell = _find_expected(expected, table_id, row, col, layer)
    if cell is not None:
        return cell["value"]
    table_ids = [t["id"] for t in expected["tables"]]
    if table_id not in table_ids:
        near = difflib.get_close_matches(table_id, table_ids, n=5, cutoff=0.3)
        raise KeyError(f"기대 표가 없음: {table_id!r}. 비슷한 표 id: {near}")
    table = next(t for t in expected["tables"] if t["id"] == table_id)
    addresses = [_addr_text(table_id, c["row"], c["col"]) for c in table["cells"]]
    near = difflib.get_close_matches(
        _addr_text(table_id, row, col), addresses, n=5, cutoff=0.3
    )
    raise KeyError(
        f"기대 셀이 없음: {_addr_text(table_id, row, col)}. 비슷한 셀: {near}"
    )


def close(actual: float, expected: float, rel_tol: float = REL_TOL) -> bool:
    """|a−e| <= 1e-9 또는 |a−e| <= rel_tol·|e| 이면 True. NaN 이 있으면 False.

    rel_tol 기본값(1e-7)보다 느슨한 값은 Fable 이 승인한 예외에만 쓴다
    (예: 스튜던트화 범위 분포의 꼬리 확률은 SPSS 와 수치적분 정밀도가 달라 1e-5).
    """
    if actual is None or expected is None:
        return False
    a, e = float(actual), float(expected)
    if math.isnan(a) or math.isnan(e):
        return False
    diff = abs(a - e)
    return diff <= ABS_TOL or diff <= rel_tol * abs(e)


@dataclass(frozen=True)
class Mismatch:
    ours: tuple
    theirs: tuple
    actual: Any  # 우리 셀이 없거나 null 이면 None
    expected: float
    rel_error: float | None  # |a−e| / |e| (e == 0 이면 inf, actual 이 None 이면 None)
    note: str = ""

    def __str__(self) -> str:
        rel = "-" if self.rel_error is None else f"{self.rel_error:.3e}"
        text = (
            f"우리 {_addr_text(*self.ours)} = {self.actual!r} / "
            f"기대 {_addr_text(*self.theirs)} = {self.expected!r} / 상대오차 {rel}"
        )
        return text + (f" ({self.note})" if self.note else "")


def _rel_error(actual: float, expected: float) -> float:
    diff = abs(float(actual) - float(expected))
    if expected == 0:
        return 0.0 if diff == 0 else math.inf
    return diff / abs(float(expected))


def compare(result: dict, mapping: list, expected: dict, rel_tol: float = REL_TOL) -> list[Mismatch]:
    """mapping 의 모든 쌍을 비교해 틀린 것을 모두 반환한다 (첫 불일치에서 멈추지 않음).

    기대 셀이 없으면 mapping 잘못이므로 KeyError (expected_cell 의 메시지).
    우리 셀이 없거나 null 이면 actual=None 인 Mismatch.
    """
    mismatches: list[Mismatch] = []
    for ours, theirs in mapping:
        e = expected_cell(expected, *theirs)
        ours_t = (ours[0], tuple(ours[1]), ours[2])
        theirs_t = (theirs[0], tuple(theirs[1]), tuple(theirs[2]))
        try:
            a = get_cell(result, ours[0], list(ours[1]), ours[2])
        except KeyError:
            mismatches.append(Mismatch(ours_t, theirs_t, None, e, None, "우리 셀이 없음"))
            continue
        if a is None:
            mismatches.append(Mismatch(ours_t, theirs_t, None, e, None, "우리 셀이 null"))
            continue
        if not close(a, e, rel_tol):
            mismatches.append(Mismatch(ours_t, theirs_t, a, e, _rel_error(a, e)))
    return mismatches


def assert_golden(result: dict, mapping: list, expected: dict, rel_tol: float = REL_TOL) -> None:
    """불일치가 하나라도 있으면 전부 나열한 AssertionError."""
    mismatches = compare(result, mapping, expected, rel_tol)
    if mismatches:
        lines = "\n".join(f"  {m}" for m in mismatches)
        raise AssertionError(
            f"골든 불일치 {len(mismatches)}개 / 비교 {len(mapping)}개:\n{lines}"
        )


def uncovered_expected(expected: dict, table_ids, mapping: list) -> list:
    """주어진 기대 표들의 수치 셀 중 mapping 이 가리키지 않는 셀 주소 목록.

    주소는 ``(표 id, 행 튜플, 열 튜플)``. 없는 표 id 를 주면 KeyError.
    """
    covered = {(th[0], tuple(th[1]), tuple(th[2])) for _, th in mapping}
    known = {t["id"] for t in expected["tables"]}
    missing = [t for t in table_ids if t not in known]
    if missing:
        raise KeyError(f"기대 표가 없음: {missing}")
    out = []
    for table in expected["tables"]:
        if table["id"] not in table_ids:
            continue
        for cell in table["cells"]:
            value = cell.get("value")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            addr = (table["id"], tuple(cell["row"]), tuple(cell["col"]))
            if addr not in covered:
                out.append(addr)
    return out


def assert_valid_result(result: dict) -> None:
    """결과가 형식 v1 검증을 통과하고, 두 번 직렬화해도 같은 바이트인지 확인한다."""
    from statcore.serialize import from_bytes, to_bytes
    from statcore.validate import validate

    problems = validate(result)
    assert problems == [], problems
    first = to_bytes(result)
    assert first == to_bytes(result)
    assert to_bytes(from_bytes(first)) == first
