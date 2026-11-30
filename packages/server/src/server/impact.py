"""F8: 변경 작업을 적용하기 전에 무엇이 낡는지 알려 주는 영향 목록 (dry-run; 아무것도 저장하지 않음).

``POST /projects/{id}/snapshots/{sid}/changes/impact`` 가 쓴다. 본문은 ``…/changes`` 와 같다. 통계·SQL 없음.

- 열 비교: 작업 전·후 자료에서 값이나 속성이 달라진 열, 새로 생긴 열, 없어진 열. 범주 코드는 제외되지 않은 행의
  서로 다른 값(결측 제외)이며, 없어지는 코드(``removed_codes``)를 적는다.
- 표본: 확정한 표본이 있고 작업 뒤 자료가 확정한 스냅숏과 다르면 표본이 바뀐다 (``sample_changes``). 그러면 서버의
  기존 낡음 규칙(작업 상태: 3단계 snapshot_changed → 뒤 단계 earlier_step_3, 표본을 다시 확정하면 mapping·실행의
  sample_changed)으로 3단계와 지금 끝난 뒤 단계가 "재실행 필요"가 된다 (``stale_steps``).
- 쓰임 (``usages``): 바뀌는 열을 쓰는 저장된 문서·실행 — mapping 의 열 변수, 연구모형 노드, 계획의 비교 집단·
  비교 코드·다범주 조절변수 설정, 끝난 실행 (요청이나 집단에 그 열 이름이 있는 것). 문서가 가리키는 코드가
  없어지면 ``removed_codes`` 에, 다범주 조절변수의 기준 집단 코드가 없어지면 ``reference_code_removed`` 에 적는다.
"""

from __future__ import annotations

import math

import dataprep
from dataprep.values import cells_equal

USAGE_KINDS = ("mapping_column", "model_node", "comparison_group", "multicategorical", "run")


def _code_key(v) -> tuple:
    if isinstance(v, bool):
        return ("b", v)
    if isinstance(v, (int, float)):
        return ("n", float(v))
    return ("s", str(v))


def _plain(v):
    """코드 표시용: 정수인 수는 int (JSON 에서 1.0 대신 1)."""
    if isinstance(v, float) and math.isfinite(v) and v.is_integer():
        return int(v)
    return v


def column_codes(ds: dataprep.Dataset, name: str) -> dict[tuple, object]:
    """제외되지 않은 행의 서로 다른 값 (결측 제외; 키 → 값)."""
    if not ds.has_column(name):
        return {}
    excluded = ds.excluded
    out: dict[tuple, object] = {}
    for rid, v in zip(ds.row_ids, ds.column(name)):
        if v is None or rid in excluded:
            continue
        out.setdefault(_code_key(v), v)
    return out


def _sorted_codes(codes: dict[tuple, object]) -> list:
    return [_plain(codes[k]) for k in sorted(codes)]


def changed_columns(before: dataprep.Dataset, after: dataprep.Dataset) -> list[dict]:
    """값·속성이 달라진 열 [{column, change: added|removed|changed, removed_codes, added_codes}] (열 순서)."""
    out = []
    names = list(before.names) + [n for n in after.names if not before.has_column(n)]
    for n in names:
        if not after.has_column(n):
            change = "removed"
        elif not before.has_column(n):
            change = "added"
        else:
            same = (before.meta(n).to_dict() == after.meta(n).to_dict()
                    and len(before.column(n)) == len(after.column(n))
                    and all(cells_equal(a, b) for a, b in zip(before.column(n), after.column(n))))
            if same:
                continue
            change = "changed"
        old, new = column_codes(before, n), column_codes(after, n)
        out.append({
            "column": n, "change": change,
            "removed_codes": _sorted_codes({k: v for k, v in old.items() if k not in new}),
            "added_codes": _sorted_codes({k: v for k, v in new.items() if k not in old}),
        })
    return out


def _mentions(obj, names: set[str]) -> set[str]:
    """JSON 값 안에 문자열로 나오는 열 이름들."""
    found: set[str] = set()
    stack = [obj]
    while stack:
        x = stack.pop()
        if isinstance(x, str):
            if x in names:
                found.add(x)
        elif isinstance(x, dict):
            stack.extend(x.keys())
            stack.extend(x.values())
        elif isinstance(x, (list, tuple)):
            stack.extend(x)
    return found


def _usage(kind: str, column: str, **kw) -> dict:
    base = {"kind": kind, "column": column, "doc_kind": None, "doc_version": None, "ref": None, "role": None,
            "run_id": None, "run_status": None, "removed_codes": [], "reference_code_removed": False}
    base.update(kw)
    return base


def usages(columns: list[dict], *, mapping=None, model=None, plan=None, runs=()) -> list[dict]:
    """바뀌는 열을 쓰는 문서·실행. mapping·model·plan 은 store.Doc 또는 None, runs 는 (분석 id 또는 None, 실행)."""
    by_name = {c["column"]: c for c in columns}
    names = set(by_name)
    removed = {n: {_code_key(v) for v in c["removed_codes"]} for n, c in by_name.items()}
    out: list[dict] = []
    if mapping is not None:
        for col in mapping.body.get("columns") or []:
            n = col.get("name")
            if n not in names:
                continue
            derived = col.get("derived") or {}
            gone = [c for c in derived.get("codes") or [] if _code_key(c) in removed[n]]
            ref = derived.get("reference_code")
            out.append(_usage("mapping_column", n, doc_kind="mapping", doc_version=mapping.version,
                              ref=col.get("type"), removed_codes=gone,
                              reference_code_removed=ref is not None and _code_key(ref) in removed[n]))
    if model is not None:
        for node in model.body.get("nodes") or []:
            n = node.get("variable")
            if n in names:
                out.append(_usage("model_node", n, doc_kind="model", doc_version=model.version,
                                  ref=node.get("id"), role=node.get("role")))
    if plan is not None:
        s = plan.body.get("settings") or {}
        g = s.get("comparison_group")
        if g in names:
            gone = [c for c in s.get("comparison_codes") or [] if _code_key(c) in removed[g]]
            out.append(_usage("comparison_group", g, doc_kind="plan", doc_version=plan.version, removed_codes=gone))
        for n, coding in sorted((s.get("multicategorical") or {}).items()):
            if n in names:
                out.append(_usage("multicategorical", n, doc_kind="plan", doc_version=plan.version, ref=str(coding)))
    seen = set()
    for analysis_id, run in runs:
        if run.id in seen:
            continue
        seen.add(run.id)
        a = (run.request or {}).get("analysis") or {}
        for n in sorted(_mentions({"request": a.get("request"), "group": a.get("group")}, names)):
            out.append(_usage("run", n, ref=analysis_id or a.get("id"), run_id=run.id, run_status=run.status))
    return out


def stale_steps(view_steps: list[dict], sample_changes: bool) -> list[dict]:
    """표본이 바뀌면 "재실행 필요"가 되는 단계: 3단계와 지금 끝난 뒤 단계 (이미 재실행 필요인 단계도 already 로)."""
    if not sample_changes:
        return []
    out = []
    for s in view_steps:
        if s["step"] < 3:
            continue
        if s["step"] == 3 or s["state"] in ("done", "stale"):
            out.append({"step": s["step"], "name": s["name"], "already": s["state"] == "stale"})
    return out


__all__ = ["USAGE_KINDS", "changed_columns", "column_codes", "stale_steps", "usages"]
