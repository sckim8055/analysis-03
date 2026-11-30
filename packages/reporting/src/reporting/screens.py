"""결과 화면용 도우미 (T-40; 통계 계산·수 표시 없음): 검증 표시 옮기기, 선택 출력 묶음.

- ``verification_index(result)``: 결과 셀 주소 → 그 셀의 미검증 표시 (결과 전체가 verified 일 때 표·셀 단위
  표시가 있는 셀만). 결과 전체가 unverified 이면 모든 셀이 미검증이므로 빈 dict 와 결과의 이유를 쓴다.
- ``rendered_verification(result, table, index)``: 렌더링한 논문 표(reporting.table.Table)의 표 단위 표시와
  칸마다 표시 (출처 주소가 표시된 셀일 때만). 표 상태: ``verified`` (결과 verified + 출처 셀에 표시 없음),
  ``partial`` (결과 verified 이나 출처 셀 일부에 표시), ``unverified`` (결과 unverified 또는 모든 출처 셀에 표시).
- ``result_marks(result)``: 결과 표마다 표 단위 표시와 표시된 셀 목록 (엔진 표 기준).
- ``output_blocks(analysis_type, result)``: PROCESS·회귀 계열 결과에 실제로 있는 선택 출력 묶음
  ``[{"block", "tables"}]`` (direct, indirect, total, sobel, conditional_effects, index, jn, contrasts,
  standardized, baron_kenny). UI 는 이것으로 다시 계산하지 않고 묶음을 켜고 끈다.
"""

from __future__ import annotations

from reporting.table import Table, address

BLOCKS = ("direct", "indirect", "total", "sobel", "conditional_effects", "index", "jn", "contrasts",
          "standardized", "baron_kenny")
BLOCK_TYPES = frozenset({"process", "regression", "moderated_regression", "baron_kenny"})


def _verified(result: dict) -> bool:
    return (result.get("verification") or {}).get("status") == "verified"


def verification_index(result: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not _verified(result):
        return out
    for t in result.get("tables", []):
        tmark = t.get("verification")
        for c in t["cells"]:
            mark = c.get("verification") or tmark
            if mark is not None:
                out[address(t["id"], c["row"], c["col"])] = dict(mark)
    return out


def result_marks(result: dict) -> list[dict]:
    out = []
    ok = _verified(result)
    for t in result.get("tables", []):
        cells = [{"row": list(c["row"]), "col": c["col"], **c["verification"]}
                 for c in t["cells"] if c.get("verification")]
        if not ok:
            mark = {"status": "unverified", "reason": (result.get("verification") or {}).get("reason")}
        elif t.get("verification"):
            mark = dict(t["verification"])
        else:
            mark = {"status": "partial" if cells else "verified"}
        out.append({"id": t["id"], "spss_table": t.get("spss_table"), "verification": mark,
                    "unverified_cells": cells})
    return out


def rendered_verification(result: dict, table: Table, index: dict[str, dict]) -> tuple[dict, list[list]]:
    """(표 표시, 칸 표시 [[mark|None]]). 칸 표시는 출처 셀이 표시된 칸에만."""
    rv = result.get("verification") or {}
    sources = [c.source for row in table.rows for c in row.cells if c.source]
    cells = [[(index.get(c.source) if c.source else None) for c in row.cells] for row in table.rows]
    if not _verified(result):
        return {"status": "unverified", "reason": rv.get("reason")}, cells
    marked = [s for s in sources if s in index]
    if not marked:
        return {"status": "verified", "basis": rv.get("basis")}, cells
    reasons = list(dict.fromkeys(index[s].get("reason") for s in marked))
    status = "unverified" if len(marked) == len(sources) else "partial"
    return {"status": status, "reasons": reasons, "n_unverified_cells": len(marked),
            "n_cells": len(sources)}, cells


def _ids(result: dict) -> list[str]:
    return [t["id"] for t in result.get("tables", [])]


def _has_cells(result: dict, table: str, col: str) -> bool:
    for t in result.get("tables", []):
        if t["id"] == table:
            return any(c["col"] == col and c.get("value") is not None for c in t["cells"])
    return False


def _rows_of(result: dict, table: str) -> set[str]:
    for t in result.get("tables", []):
        if t["id"] == table:
            return {c["row"][0] for c in t["cells"]}
    return set()


def output_blocks(analysis_type: str, result: dict) -> list[dict]:
    if analysis_type not in BLOCK_TYPES or result.get("status") != "ok":
        return []
    ids = _ids(result)
    found: dict[str, list[str]] = {}

    def add(block: str, tables):
        tables = [t for t in tables if t in ids]
        if tables:
            found.setdefault(block, []).extend(t for t in tables if t not in found.get(block, []))

    if analysis_type == "process":
        if "direct" in _rows_of(result, "effects"):
            add("direct", ["effects"])
        add("indirect", ["indirect", "indirect_boot"])
        add("total", ["total_effect_summary", "total_effect_coefficients"])
        if "total" in _rows_of(result, "effects"):
            add("total", ["effects"])
        add("sobel", ["normal_theory"])
        add("conditional_effects", [t for t in ids if t.startswith("conditional_")])
        add("index", ["index_modmed", "index_modmed_boot"])
        add("jn", ["jn_points", "jn_table"])
        add("contrasts", ["contrasts", "contrasts_boot"])
        add("standardized", ["standardized", "standardized_boot"])
    elif analysis_type == "baron_kenny":
        add("direct", ["paths"])
        add("baron_kenny", ["coefficients", "model_summary", "judgment"])
        add("sobel", ["sobel"])
        if _has_cells(result, "coefficients", "beta"):
            add("standardized", ["coefficients"])
    else:
        add("direct", ["coefficients"])
        if _has_cells(result, "coefficients", "beta"):
            add("standardized", ["coefficients"])
    return [{"block": b, "tables": found[b]} for b in BLOCKS if b in found]


def table_blocks(table: Table, blocks: list[dict]) -> list[str]:
    """렌더링한 표의 출처 셀이 속한 묶음."""
    tids = {c.source.split("/", 1)[0] for row in table.rows for c in row.cells if c.source}
    return [b["block"] for b in blocks if tids & set(b["tables"])]


__all__ = ["BLOCKS", "output_blocks", "rendered_verification", "result_marks", "table_blocks",
           "verification_index"]
