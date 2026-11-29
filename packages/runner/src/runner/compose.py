"""statcore 결과를 runner 결과로 다시 만든다 (ResultBuilder 로 만들고, 수치는 그대로 옮김).

- ``single``: statcore 호출 하나. 표 id 를 바꾸지 않는다.
- ``merge``: 변수마다 따로 호출한 결과를 한 결과로 합친다. 표 id 는 그대로이고 셀 주소가
  겹치면 안 된다 (예: DESCRIPTIVES 의 변수별 N — 행이 변수 이름이라 겹치지 않음).
- ``parts``: 변수(쌍·집단)마다 따로 호출한 결과. 표 id 앞에 ``p<번호>_`` 를 붙인다
  (번호는 1부터, 요청의 변수 순서). 메시지 detail 은 ``{"part": 번호, "detail": 원래 detail}``.
  options 는 ``{"parts": [{"part", "label", "n", "options"}, …]}``. 판정(decisions)의 근거 셀 주소에도
  같은 접두어를 붙인다.

부분 결과 하나라도 오류이면 전체가 오류다 (그 오류 코드, detail 에 부분 번호와 라벨).
SPSS 가 출력하지 않는 셀(요청의 collin=False, durbin=False)은 ``drop`` 으로 뺀다.

검증 표시 (T-39)
- statcore 결과의 ``verification`` 은 통째로 옮긴다 (부분이 하나이면 그 dict 그대로 — basis·reason 포함).
- 부분이 여럿이면 모든 부분이 verified 일 때만 verified: golden 은 부분들의 golden 을 순서대로
  중복 없이 이은 목록, basis 는 부분들의 basis 를 중복 없이 ``"; "`` 로 이은 문자열 (형식 v1 의 basis 는
  문자열 하나). 하나라도 unverified 이면 unverified 이고 reason 에 미검증 부분과 그 부분의 reason 을 적는다.
- 표·셀 단위 ``verification`` 표시(와 그 밖에 표·셀에 더해진 키)는 그대로 옮긴다. parts 에서는 표 id 에
  접두어가 붙은 표에 붙는다. 결과 형식 v1 은 결과 전체가 verified 일 때만 표·셀 표시를 허용하므로
  (statcore.validate), 결과가 unverified 이면 표·셀 표시는 옮기지 않는다 — 그때는 모든 셀이 미검증이고
  미검증 부분의 이유는 결과의 reason 에 있다.
- runner 가 직접 계산하거나 바꾼 것(``Plan.unverified``: 결측 사례 빼기, 두 집단 밖 사례 빼기, 결측 문항이
  있는 척도 점수, 골든에 없는 중심화·셀 빼기 조합 등)은 해당 부분(또는 전체)을 unverified 로 만들고
  이유를 남긴다. 골든으로 확인된 runner 처리(``Plan.basis``)는 verified 결과의 basis 에 근거를 덧붙인다.
- statcore 결과의 ``engine`` 에 더해진 키(계산 환경 ``environment`` 등)는 그대로 옮긴다
  (``environment`` 는 내용 해시에 들어가지 않는다 — statcore.serialize).
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from dataclasses import dataclass, field

from statcore.result import ResultBuilder
from statcore.validate import cell_key, validate

# ResultBuilder 가 직접 만드는 키 (그 밖의 키는 statcore 결과에서 그대로 옮긴다)
_BUILT_ENGINE_KEYS = frozenset({"version", "lock_hash"})
_BUILT_TABLE_KEYS = frozenset({"id", "spss_table", "cells"})
_BUILT_CELL_KEYS = frozenset({"row", "col", "value", "kind", "p_ref", "reason"})
# 결과가 verified 일 때만 둘 수 있는 키 (표·셀 단위 미검증 표시)
_VERIFIED_ONLY_KEYS = frozenset({"verification"})


@dataclass
class Part:
    result: dict
    label: dict = field(default_factory=dict)
    equations: bool = True  # 이 부분의 식을 결과에 넣을지


@dataclass
class Plan:
    mode: str  # "single" | "merge" | "parts"
    parts: list[Part]
    options: dict | None = None  # None 이면 mode 에 따른 기본값
    drop: Callable[[str, list, str], bool] | None = None  # (표 id, 행, 열) → 뺄 셀이면 True
    messages: list[dict] = field(default_factory=list)  # runner 가 덧붙이는 메시지
    analysis: str | None = None
    # runner 가 계산하거나 바꾼 것 중 골든으로 확인되지 않은 것: (부분 번호 또는 None=전체, 이유)
    unverified: list[tuple[int | None, str]] = field(default_factory=list)
    # runner 가 계산하거나 바꾼 것 중 골든으로 확인된 것의 근거 (verified 결과의 basis 에 덧붙임)
    basis: list[str] = field(default_factory=list)


def _first_error(result: dict) -> dict:
    for m in result["messages"]:
        if m["level"] == "error":
            return m
    return {"code": "error", "detail": {}}


def _dedup(items) -> list:
    out: list = []
    for item in items:
        if item not in out:
            out.append(item)
    return out


def _basis_of(v: dict) -> str:
    return v.get("basis") or "; ".join(v["golden"])


def _unverified(reason: str) -> dict:
    return {"level": "unverified", "golden": [], "status": "unverified", "reason": reason}


def _part_verification(v: dict, runner_reasons: list[str]) -> dict:
    """부분 하나의 verification (statcore 판정 + 그 부분에만 해당하는 runner 처리)."""
    if not runner_reasons:
        if v["level"] == "verified":
            return {**copy.deepcopy(v), "status": "verified", "basis": _basis_of(v)}
        if "reason" in v:
            return copy.deepcopy(v)
        return _unverified("엔진 결과에 미검증 이유가 없음 (T-36 이전 형식)")
    engine = (f"엔진 판정은 verified — {_basis_of(v)}" if v["level"] == "verified"
              else f"엔진 판정도 unverified — {v.get('reason', '이유 없음')}")
    return _unverified("runner 처리가 골든과 대조되지 않음: " + " / ".join(runner_reasons) + f" ({engine})")


def _part_name(mode: str, i: int, label: dict) -> str:
    head = f"p{i}" if mode == "parts" else f"호출 {i}"
    if label:
        head += " " + json.dumps(label, ensure_ascii=False, sort_keys=True)
    return head


def _verification(plan: Plan) -> dict:
    """결과 전체의 verification."""
    everywhere = [reason for part, reason in plan.unverified if part is None]
    per_part = [_part_verification(p.result["verification"],
                                   [reason for part, reason in plan.unverified if part == i])
                for i, p in enumerate(plan.parts, start=1)]
    if len(per_part) == 1:
        v = per_part[0]
    elif all(v["level"] == "verified" for v in per_part):
        v = {"level": "verified", "status": "verified",
             "golden": _dedup(g for v in per_part for g in v["golden"]),
             "basis": "; ".join(_dedup(_basis_of(v) for v in per_part))}
    else:
        listed = [f"{_part_name(plan.mode, i, p.label)}: {v['reason']}"
                  for i, (p, v) in enumerate(zip(plan.parts, per_part), start=1) if v["level"] != "verified"]
        v = _unverified(f"부분 결과 {len(listed)}/{len(per_part)}개가 미검증 — " + "; ".join(listed))
    if everywhere:
        engine = (f"엔진 판정은 verified — {_basis_of(v)}" if v["level"] == "verified"
                  else f"엔진 판정도 unverified — {v['reason']}")
        return _unverified("runner 처리가 골든과 대조되지 않음: " + " / ".join(everywhere) + f" ({engine})")
    if v["level"] == "verified" and plan.basis:
        v = {**v, "basis": "; ".join(_dedup([_basis_of(v), *plan.basis]))}
    return v


def _extra(d: dict, built: frozenset, verified: bool) -> dict:
    """ResultBuilder 가 만들지 않는 키 (verified 가 아니면 표·셀 단위 미검증 표시는 뺀다)."""
    return {k: copy.deepcopy(v) for k, v in d.items()
            if k not in built and (verified or k not in _VERIFIED_ONLY_KEYS)}


def _engine_extra(parts: list[Part]) -> dict:
    extras = [{k: v for k, v in p.result["engine"].items() if k not in _BUILT_ENGINE_KEYS} for p in parts]
    for e in extras[1:]:
        if e != extras[0]:
            raise AssertionError(f"부분 결과의 engine 추가 키가 서로 다름: {extras[0]!r} != {e!r}")
    return copy.deepcopy(extras[0])


def _finish(result: dict, engine_extra: dict) -> dict:
    result["engine"] = {**result["engine"], **engine_extra}
    problems = validate(result)
    if problems:
        raise ValueError("결과 형식 검증 실패:\n" + "\n".join(problems))
    return result


def _prefix_address(address: str, prefix: str) -> str:
    return prefix + address if prefix else address


def build(plan: Plan, engine: dict, inputs: dict, runner_message: dict) -> dict:
    parts = plan.parts
    analysis = plan.analysis or parts[0].result["analysis"]
    if plan.options is not None:
        options = plan.options
    elif plan.mode == "parts":
        options = {
            "parts": [
                {"part": i, "label": p.label, "n": p.result["inputs"]["n"], "options": p.result["options"]}
                for i, p in enumerate(parts, start=1)
            ]
        }
    else:
        options = parts[0].result["options"]
    b = ResultBuilder(analysis, engine, inputs, options)
    b.add_message("info", "runner", runner_message)
    for m in plan.messages:
        b.add_message(m["level"], m["code"], m.get("detail"))

    for i, p in enumerate(parts, start=1):
        res = p.result
        if res["status"] == "error":
            err = _first_error(res)
            if plan.mode == "single":
                for m in res["messages"]:
                    if m is not err:
                        b.add_message(m["level"], m["code"], m["detail"])
                b.fail(err["code"], err["detail"])
            else:
                b.fail(err["code"], {"part": i, "label": p.label, "detail": err["detail"]})
            return _finish(b.build(), _engine_extra([p]))

    verification = _verification(plan)
    verified = verification["level"] == "verified"
    seen: set = set()
    # 표 id → [(그 부분 표의 추가 키, 그 부분이 넣은 셀 키 목록)] (merge 에서는 한 표에 부분이 여럿)
    contributions: dict[str, list[tuple[dict, list]]] = {}
    cell_extras: dict[tuple, dict] = {}  # (표 id, 셀 키) → 셀 추가 키
    for i, p in enumerate(parts, start=1):
        res = p.result
        prefix = f"p{i}_" if plan.mode == "parts" else ""
        for m in res["messages"]:
            detail = {"part": i, "detail": m["detail"]} if plan.mode == "parts" else m["detail"]
            b.add_message(m["level"], m["code"], detail)
        if p.equations:
            for eq in res["equations"]:
                b.add_equation(eq)
        for d in res["decisions"]:
            b.add_decision(d["hypothesis"], d["criterion"], d["result"],
                           [_prefix_address(a, prefix) for a in d["basis"]])
        for table in res["tables"]:
            tid = prefix + table["id"]
            kept = [c for c in table["cells"]
                    if plan.drop is None or not plan.drop(table["id"], c["row"], c["col"])]
            if not kept and table["cells"]:
                continue  # 표 전체를 뺌
            b.set_spss_table(tid, table["spss_table"])
            keys: list = []
            contributions.setdefault(tid, []).append((_extra(table, _BUILT_TABLE_KEYS, verified), keys))
            for c in kept:
                key = (tid, cell_key(c["row"], c["col"]))
                if key in seen:
                    raise AssertionError(f"합친 결과에 같은 셀이 둘: {tid} {c['row']} {c['col']}")
                seen.add(key)
                keys.append(key)
                b.add_cell(tid, c["row"], c["col"], c["value"], c["kind"], c.get("p_ref"), c.get("reason"))
                extra = _extra(c, _BUILT_CELL_KEYS, verified)
                if extra:
                    cell_extras[key] = extra
    # 표·셀 단위 표시는 build() 뒤에 옮긴다 (ResultBuilder 는 등록부 패턴으로만 표시를 만들기 때문)
    b.set_verification("verified" if verified else "unverified", verification["golden"],
                       basis=verification.get("basis"), reason=verification.get("reason"))
    result = b.build()
    result["verification"] = copy.deepcopy(verification)
    for table in result["tables"]:
        tid = table["id"]
        contrib = contributions.get(tid, [])
        table_extras = [e for e, _keys in contrib]
        if table_extras and all(e == table_extras[0] for e in table_extras):
            table.update(table_extras[0])
        else:
            # merge 에서 부분마다 표 추가 키가 다름: 표 단위 표시는 그 부분이 넣은 셀에 내려 붙이고,
            # 그 밖의 추가 키는 모든 부분에서 같은 것만 표에 둔다.
            for e, keys in contrib:
                if "verification" in e:
                    for key in keys:
                        cell_extras.setdefault(key, {}).setdefault("verification", copy.deepcopy(e["verification"]))
            common = {k: v for k, v in table_extras[0].items() if k != "verification"
                      and all(e.get(k) == v for e in table_extras)}
            table.update(common)
        for c in table["cells"]:
            c.update(cell_extras.get((tid, cell_key(c["row"], c["col"])), {}))
    return _finish(result, _engine_extra(parts))


def error_result(analysis: str, engine: dict, inputs: dict, runner_message: dict, code: str,
                 detail: dict | None, options: dict | None = None) -> dict:
    b = ResultBuilder(analysis, engine, inputs, options or {})
    b.add_message("info", "runner", runner_message)
    b.fail(code, detail or {})
    return b.build()
