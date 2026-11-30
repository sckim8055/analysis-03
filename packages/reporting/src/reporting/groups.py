"""비교 집단 표 배치 (T-41, 계획서 4.8 "표 배치"; 계산 없음).

같은 분석의 전체 | 집단 A | 집단 B … 실행을 렌더링한 표(reporting.table.Table)를 받아
- 나란히(side_by_side): 이름표 열(모든 행에서 출처가 없는 앞쪽 열)의 머리글과 행 키(이름표 칸 문자열)가 모든 표에서
  같고, 이름표 열 수 + 블록별 데이터 열 수의 합이 ``max_columns`` (기본 12) 이하이면 이름표 열 다음에 블록마다
  데이터 열을 이어 붙인다 (열 머리글은 ``<블록 이름> <원래 머리글>``).
- 그렇지 않으면 차례로 쌓는다(stacked). 이유 코드: ``single_block``, ``label_columns_differ``, ``row_keys_differ``,
  ``too_wide``, 또는 요청한 배치가 stacked 이면 ``requested``.
칸은 원래 문자열·출처 주소를 그대로 갖고, 블록의 실행 id 를 덧붙인다 (``arrange`` 의 dict). 주석은 블록 순서대로
겹치지 않게 모은다. ``combined_table`` 은 나란히 배치를 Table 하나로 (보고서 내보내기용; 실행 id 는 없음).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from reporting.table import Cell, Column, Row, Table

MAX_COLUMNS = 12
LAYOUTS = ("side_by_side", "stacked")


@dataclass(frozen=True)
class Block:
    label: str  # 예: "전체", "gender = 1"
    table: Table
    run_id: str | None = None


def label_column_count(table: Table) -> int:
    n = 0
    for j in range(len(table.columns)):
        if table.rows and all(len(r.cells) > j and r.cells[j].source is None for r in table.rows):
            n += 1
        else:
            break
    return n


def _row_keys(table: Table, n: int) -> list[tuple[str, ...]]:
    return [tuple(c.text for c in r.cells[:n]) for r in table.rows]


def _notes(blocks: Sequence[Block]) -> list[str]:
    out: list[str] = []
    for b in blocks:
        for note in b.table.notes:
            if note not in out:
                out.append(note)
    return out


def decide(blocks: Sequence[Block], layout: str = "side_by_side", max_columns: int = MAX_COLUMNS) -> tuple[str, str | None]:
    """(실제 배치, 쌓은 이유 코드 또는 None)."""
    if layout not in LAYOUTS:
        raise ValueError(f"layout: {LAYOUTS} 중 하나 ({layout!r})")
    if layout == "stacked":
        return "stacked", "requested"
    if len(blocks) < 2:
        return "stacked", "single_block"
    n = label_column_count(blocks[0].table)
    heads = [c.header for c in blocks[0].table.columns[:n]]
    for b in blocks[1:]:
        if label_column_count(b.table) != n or [c.header for c in b.table.columns[:n]] != heads:
            return "stacked", "label_columns_differ"
    keys = _row_keys(blocks[0].table, n)
    if any(_row_keys(b.table, n) != keys for b in blocks[1:]):
        return "stacked", "row_keys_differ"
    width = n + sum(len(b.table.columns) - n for b in blocks)
    if width > max_columns:
        return "stacked", "too_wide"
    return "side_by_side", None


def _cell(c: Cell, run_id, block: int) -> dict:
    return {"text": c.text, "source": c.source, "run_id": run_id, "block": block}


def arrange(blocks: Sequence[Block], layout: str = "side_by_side", max_columns: int = MAX_COLUMNS) -> dict:
    """배치 dict (모듈 문서). 표들의 제목은 첫 블록의 것."""
    if not blocks:
        raise ValueError("blocks: 하나 이상")
    actual, reason = decide(blocks, layout, max_columns)
    title = blocks[0].table.title
    if actual == "stacked":
        return {"layout": "stacked", "reason": reason, "title": title, "max_columns": max_columns,
                "tables": [{"block": b.label, "run_id": b.run_id, "title": b.table.title,
                            "columns": [c.header for c in b.table.columns],
                            "rows": [[_cell(c, b.run_id, i) for c in r.cells] for r in b.table.rows],
                            "notes": list(b.table.notes)} for i, b in enumerate(blocks)]}
    n = label_column_count(blocks[0].table)
    rows = []
    for k, first in enumerate(blocks[0].table.rows):
        cells = [_cell(c, None, None) for c in first.cells[:n]]
        for i, b in enumerate(blocks):
            cells += [_cell(c, b.run_id, i) for c in b.table.rows[k].cells[n:]]
        rows.append(cells)
    return {"layout": "side_by_side", "reason": None, "title": title, "max_columns": max_columns,
            "label_headers": [c.header for c in blocks[0].table.columns[:n]],
            "blocks": [{"label": b.label, "run_id": b.run_id, "columns": [c.header for c in b.table.columns[n:]]}
                       for b in blocks],
            "rows": rows, "notes": _notes(blocks)}


def combined_table(blocks: Sequence[Block], max_columns: int = MAX_COLUMNS) -> Table | None:
    """나란히 놓을 수 있으면 Table 하나, 아니면 None (쌓아서 각 표를 그대로 쓴다)."""
    actual, _reason = decide(blocks, "side_by_side", max_columns)
    if actual != "side_by_side":
        return None
    n = label_column_count(blocks[0].table)
    cols = list(blocks[0].table.columns[:n])
    for b in blocks:
        cols += [Column(f"{b.label} {c.header}") for c in b.table.columns[n:]]
    rows = []
    for k, first in enumerate(blocks[0].table.rows):
        cells = list(first.cells[:n])
        for b in blocks:
            cells += list(b.table.rows[k].cells[n:])
        rows.append(Row(tuple(cells)))
    return Table(title=blocks[0].table.title, columns=cols, rows=rows, notes=_notes(blocks))


__all__ = ["Block", "LAYOUTS", "MAX_COLUMNS", "arrange", "combined_table", "decide", "label_column_count"]
