"""statcore 결과를 runner 결과로 다시 만든다 (ResultBuilder 로만 만든다; 수치는 그대로 옮김).

- ``single``: statcore 호출 하나. 표 id 를 바꾸지 않는다.
- ``merge``: 변수마다 따로 호출한 결과를 한 결과로 합친다. 표 id 는 그대로이고 셀 주소가
  겹치면 안 된다 (예: DESCRIPTIVES 의 변수별 N — 행이 변수 이름이라 겹치지 않음).
- ``parts``: 변수(쌍·집단)마다 따로 호출한 결과. 표 id 앞에 ``p<번호>_`` 를 붙인다
  (번호는 1부터, 요청의 변수 순서). 메시지 detail 은 ``{"part": 번호, "detail": 원래 detail}``.
  options 는 ``{"parts": [{"part", "label", "n", "options"}, …]}``.

부분 결과 하나라도 오류이면 전체가 오류다 (그 오류 코드, detail 에 부분 번호와 라벨).
SPSS 가 출력하지 않는 셀(요청의 collin=False, durbin=False)은 ``drop`` 으로 뺀다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from statcore.result import ResultBuilder
from statcore.validate import cell_key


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


def _first_error(result: dict) -> dict:
    for m in result["messages"]:
        if m["level"] == "error":
            return m
    return {"code": "error", "detail": {}}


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
            return b.build()

    seen: set = set()
    verification = {(p.result["verification"]["level"], tuple(p.result["verification"]["golden"])) for p in parts}
    if len(verification) == 1:
        level, golden = verification.pop()
        b.set_verification(level, list(golden))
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
            b.add_decision(d["hypothesis"], d["criterion"], d["result"], d["basis"])
        for table in res["tables"]:
            tid = prefix + table["id"]
            kept = [c for c in table["cells"]
                    if plan.drop is None or not plan.drop(table["id"], c["row"], c["col"])]
            if not kept and table["cells"]:
                continue  # 표 전체를 뺌
            b.set_spss_table(tid, table["spss_table"])
            for c in kept:
                key = (tid, cell_key(c["row"], c["col"]))
                if key in seen:
                    raise AssertionError(f"합친 결과에 같은 셀이 둘: {tid} {c['row']} {c['col']}")
                seen.add(key)
                b.add_cell(tid, c["row"], c["col"], c["value"], c["kind"], c.get("p_ref"), c.get("reason"))
    return b.build()


def error_result(analysis: str, engine: dict, inputs: dict, runner_message: dict, code: str,
                 detail: dict | None, options: dict | None = None) -> dict:
    b = ResultBuilder(analysis, engine, inputs, options or {})
    b.add_message("info", "runner", runner_message)
    b.fail(code, detail or {})
    return b.build()
