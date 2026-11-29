"""결과 형식 v1 검증기.

모든 계산 엔진 함수가 반환하는 결과 dict 가 형식 v1 을 따르는지 검사한다.
첫 문제에서 멈추지 않고 모든 문제를 모아 반환한다. 빈 목록이면 유효하다.
각 문제 문자열은 위치를 포함한다. 예: ``tables[0].cells[3].value: NaN은 허용되지 않음``

T-36 에서 더한 규칙 (형식은 더하기만 했으므로 schema_version 은 "1.0" 그대로; 이전에 저장된 결과도 유효)
- status 가 ok 인데 level 이 error 인 메시지가 있으면 거부. status 가 error 이면 표가 없어야 하고
  (수치가 있든 없든) verification 이 verified 일 수 없다.
- 셀의 reason 은 비어 있지 않은 문자열이어야 한다 (value 가 null 일 때만 있음).
- 유한하지 않은 수는 어디에도 둘 수 없다 (셀 값, options, 메시지 detail, inputs.group.value;
  그 밖의 자리는 문자열·정수만 허용).
- verification 의 선택 키 status·basis·reason: status 는 level 과 같고, verified 이면 basis,
  unverified 이면 reason 이 필요하다.
- 표·셀의 선택 키 verification = {"status": "unverified", "reason": …}: 결과가 verified 일 때만.
- engine 의 선택 키 environment = {"python", "numpy", "scipy", "platform"} (문자열).
"""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Any

import numpy as np

SCHEMA_VERSION = "1.0"

CELL_KINDS = frozenset(
    {
        "estimate",
        "se",
        "statistic",
        "p",
        "df",
        "ci_low",
        "ci_high",
        "n",
        "count",
        "percent",
        "other",
    }
)
STATUSES = frozenset({"ok", "error"})
MESSAGE_LEVELS = frozenset({"info", "warning", "error"})
VERIFICATION_LEVELS = frozenset({"verified", "unverified"})
DECISION_RESULTS = frozenset({"supported", "rejected", "partial", "user"})

_ANALYSIS_RE = re.compile(r"[a-z0-9_.]+")
_TABLE_ID_RE = re.compile(r"[a-z0-9_]+")

# (필수 키, 선택 키)
_TOP_KEYS = (
    (
        "schema_version",
        "analysis",
        "engine",
        "inputs",
        "options",
        "status",
        "messages",
        "verification",
        "equations",
        "tables",
        "decisions",
    ),
    (),
)
_ENGINE_KEYS = (("version", "lock_hash"), ("environment",))
# engine.environment: 결과를 계산한 환경 (T-36). 내용 해시에는 들어가지 않는다 (serialize.py).
_ENVIRONMENT_KEYS = (("python", "numpy", "scipy", "platform"), ())
_INPUTS_KEYS = (
    ("sample_hash", "measurement_hash", "model_hash", "n", "group", "seed"),
    (),
)
_GROUP_KEYS = (("var", "value"), ())
_MESSAGE_KEYS = (("level", "code", "detail"), ())
# verification 의 status·basis·reason 은 T-36 에서 더한 선택 키다 (이전에 저장된 결과도 유효하도록).
# status 가 있으면 level 과 같아야 하고, verified 이면 basis, unverified 이면 reason 이 필요하다.
_VERIFICATION_KEYS = (("level", "golden"), ("status", "basis", "reason"))
# 표·셀 단위 미검증 표시 (T-36, 선택 키): {"status": "unverified", "reason": …}
_PART_VERIFICATION_KEYS = (("status", "reason"), ())
_TABLE_KEYS = (("id", "spss_table", "cells"), ("verification",))
_CELL_KEYS = (("row", "col", "value", "kind"), ("p_ref", "reason", "verification"))
_DECISION_KEYS = (("hypothesis", "criterion", "result", "basis"), ())


# ---------------------------------------------------------------------------
# 값 판정 도우미 (serialize.py, result.py 에서도 사용)
# ---------------------------------------------------------------------------


def is_bool(value: Any) -> bool:
    """Python bool 또는 numpy bool 이면 True."""
    return isinstance(value, (bool, np.bool_))


def is_int(value: Any) -> bool:
    """정수(int, numpy 정수)이면 True. bool 은 정수로 보지 않는다."""
    return not is_bool(value) and isinstance(value, (int, np.integer))


def is_number(value: Any) -> bool:
    """수(int, float, numpy 정수/실수)이면 True. bool 은 수로 보지 않는다."""
    return not is_bool(value) and isinstance(
        value, (int, float, np.integer, np.floating)
    )


def is_finite_number(value: Any) -> bool:
    """유한한 수이면 True."""
    if not is_number(value):
        return False
    if is_int(value):
        return True  # 정수는 항상 유한하다 (매우 큰 int 의 float 변환 overflow 회피)
    return math.isfinite(float(value))


def nfc(text: str) -> str:
    """유니코드 NFC 정규화."""
    return unicodedata.normalize("NFC", text)


def cell_key(row: Any, col: Any) -> tuple[tuple[str, ...], str] | None:
    """(row, col) 비교용 키. 직렬화 결과와 같도록 NFC 로 정규화한다.

    row 가 문자열 list 가 아니거나 col 이 문자열이 아니면 None.
    """
    if not isinstance(row, list) or not all(isinstance(p, str) for p in row):
        return None
    if not isinstance(col, str):
        return None
    return tuple(nfc(p) for p in row), nfc(col)


# ---------------------------------------------------------------------------
# 내부 검사 함수
# ---------------------------------------------------------------------------


def _join(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def _check_keys(
    obj: dict,
    path: str,
    spec: tuple[tuple[str, ...], tuple[str, ...]],
    problems: list[str],
) -> None:
    """필수 키 누락과 정의되지 않은 키를 검사한다."""
    required, optional = spec
    allowed = set(required) | set(optional)
    for key in obj:
        if not isinstance(key, str):
            problems.append(f"{path or '(최상위)'}: 키는 문자열이어야 함 ({key!r})")
        elif key not in allowed:
            problems.append(f"{_join(path, key)}: 정의되지 않은 키")
    for key in required:
        if key not in obj:
            problems.append(f"{_join(path, key)}: 필수 키가 없음")


def _expect_dict(value: Any, path: str, problems: list[str]) -> bool:
    if isinstance(value, dict):
        return True
    problems.append(f"{path}: 객체(dict)여야 함")
    return False


def _expect_list(value: Any, path: str, problems: list[str]) -> bool:
    if isinstance(value, list):
        return True
    problems.append(f"{path}: 목록(list)이어야 함")
    return False


def _expect_str(value: Any, path: str, problems: list[str]) -> bool:
    if isinstance(value, str):
        return True
    problems.append(f"{path}: 문자열이어야 함")
    return False


def _expect_nonempty_str(value: Any, path: str, problems: list[str]) -> bool:
    """공백이 아닌 글자가 하나 이상 있는 문자열이어야 한다."""
    if not _expect_str(value, path, problems):
        return False
    if value.strip() == "":
        problems.append(f"{path}: 비어 있을 수 없음")
        return False
    return True


def _expect_str_or_null(value: Any, path: str, problems: list[str]) -> None:
    if value is not None and not isinstance(value, str):
        problems.append(f"{path}: 문자열 또는 null 이어야 함")


def _expect_enum(
    value: Any, allowed: frozenset[str], path: str, problems: list[str]
) -> bool:
    if isinstance(value, str) and value in allowed:
        return True
    choices = ", ".join(sorted(allowed))
    problems.append(f"{path}: 허용되지 않은 값 {value!r} (허용: {choices})")
    return False


def _non_finite_reason(value: Any) -> str:
    return "NaN은 허용되지 않음" if math.isnan(float(value)) else "무한대는 허용되지 않음"


def _check_json_value(value: Any, path: str, problems: list[str]) -> None:
    """options, messages[].detail 용: JSON 직렬화 가능하고 수는 유한해야 한다."""
    if value is None or isinstance(value, str) or is_bool(value):
        return
    if is_number(value):
        if not is_finite_number(value):
            problems.append(f"{path}: {_non_finite_reason(value)}")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                problems.append(f"{path}: 키는 문자열이어야 함 ({key!r})")
                continue
            _check_json_value(item, f"{path}.{key}", problems)
        return
    if isinstance(value, list):
        for i, item in enumerate(value):
            _check_json_value(item, f"{path}[{i}]", problems)
        return
    problems.append(
        f"{path}: JSON 으로 직렬화할 수 없는 값 ({type(value).__name__})"
    )


def _check_engine(engine: Any, problems: list[str]) -> None:
    if not _expect_dict(engine, "engine", problems):
        return
    _check_keys(engine, "engine", _ENGINE_KEYS, problems)
    for key in ("version", "lock_hash"):
        if key in engine:
            _expect_str(engine[key], f"engine.{key}", problems)
    if "environment" in engine:
        env = engine["environment"]
        if _expect_dict(env, "engine.environment", problems):
            _check_keys(env, "engine.environment", _ENVIRONMENT_KEYS, problems)
            for key in _ENVIRONMENT_KEYS[0]:
                if key in env:
                    _expect_nonempty_str(env[key], f"engine.environment.{key}", problems)


def _check_inputs(inputs: Any, problems: list[str]) -> None:
    if not _expect_dict(inputs, "inputs", problems):
        return
    _check_keys(inputs, "inputs", _INPUTS_KEYS, problems)
    for key in ("sample_hash", "measurement_hash", "model_hash"):
        if key in inputs:
            _expect_str_or_null(inputs[key], f"inputs.{key}", problems)
    if "n" in inputs:
        n = inputs["n"]
        if not is_int(n):
            problems.append("inputs.n: 정수여야 함 (bool 불가)")
        elif n < 0:
            problems.append("inputs.n: 0 이상이어야 함")
    if "seed" in inputs:
        seed = inputs["seed"]
        if seed is not None and not is_int(seed):
            problems.append("inputs.seed: 정수 또는 null 이어야 함 (bool 불가)")
    if "group" in inputs and inputs["group"] is not None:
        group = inputs["group"]
        if _expect_dict(group, "inputs.group", problems):
            _check_keys(group, "inputs.group", _GROUP_KEYS, problems)
            if "var" in group:
                _expect_str(group["var"], "inputs.group.var", problems)
            if "value" in group:
                value = group["value"]
                if isinstance(value, str):
                    pass
                elif is_number(value):
                    if not is_finite_number(value):
                        problems.append(
                            f"inputs.group.value: {_non_finite_reason(value)}"
                        )
                else:
                    problems.append("inputs.group.value: 수 또는 문자열이어야 함")


def _check_messages(messages: Any, problems: list[str]) -> bool:
    """messages 를 검사하고, level 이 error 인 메시지가 있으면 True 를 반환한다."""
    has_error = False
    if not _expect_list(messages, "messages", problems):
        return has_error
    for i, msg in enumerate(messages):
        path = f"messages[{i}]"
        if not _expect_dict(msg, path, problems):
            continue
        _check_keys(msg, path, _MESSAGE_KEYS, problems)
        if "level" in msg:
            if _expect_enum(msg["level"], MESSAGE_LEVELS, f"{path}.level", problems):
                has_error = has_error or msg["level"] == "error"
        if "code" in msg:
            _expect_str(msg["code"], f"{path}.code", problems)
        if "detail" in msg:
            if _expect_dict(msg["detail"], f"{path}.detail", problems):
                _check_json_value(msg["detail"], f"{path}.detail", problems)
    return has_error


def _check_verification(verification: Any, problems: list[str]) -> str | None:
    """verification 을 검사하고, 유효한 level 이면 그 값을 반환한다."""
    if not _expect_dict(verification, "verification", problems):
        return None
    _check_keys(verification, "verification", _VERIFICATION_KEYS, problems)
    level_ok = "level" in verification and _expect_enum(
        verification["level"], VERIFICATION_LEVELS, "verification.level", problems
    )
    if "golden" in verification:
        golden = verification["golden"]
        if _expect_list(golden, "verification.golden", problems):
            for i, item in enumerate(golden):
                _expect_str(item, f"verification.golden[{i}]", problems)
            if level_ok and verification["level"] == "verified" and not golden:
                problems.append(
                    "verification.golden: level 이 verified 이면 비어 있을 수 없음"
                )
    level = verification["level"] if level_ok else None

    if "status" not in verification:
        # T-36 이전 형식: basis, reason 없이 level, golden 만 있다.
        for key in ("basis", "reason"):
            if key in verification:
                problems.append(f"verification.{key}: status 가 없으면 둘 수 없음")
        return level
    status = verification["status"]
    if not _expect_enum(status, VERIFICATION_LEVELS, "verification.status", problems):
        return level
    if level is not None and status != level:
        problems.append(
            f"verification.status: level 과 같아야 함 (status {status!r}, level {level!r})"
        )
    need, forbid = ("basis", "reason") if status == "verified" else ("reason", "basis")
    if need in verification:
        _expect_nonempty_str(verification[need], f"verification.{need}", problems)
    else:
        problems.append(f"verification.{need}: status 가 {status} 이면 필요함")
    if forbid in verification:
        problems.append(f"verification.{forbid}: status 가 {status} 이면 둘 수 없음")
    return level


def _check_part_verification(value: Any, path: str, problems: list[str]) -> None:
    """표·셀 단위 verification: {"status": "unverified", "reason": 비어 있지 않은 문자열}."""
    if not _expect_dict(value, path, problems):
        return
    _check_keys(value, path, _PART_VERIFICATION_KEYS, problems)
    if "status" in value and value["status"] != "unverified":
        problems.append(
            f"{path}.status: 표·셀 단위로는 'unverified' 만 허용됨 ({value['status']!r})"
        )
    if "reason" in value:
        _expect_nonempty_str(value["reason"], f"{path}.reason", problems)


def _check_equations(equations: Any, problems: list[str]) -> None:
    if not _expect_list(equations, "equations", problems):
        return
    for i, item in enumerate(equations):
        _expect_str(item, f"equations[{i}]", problems)


def _check_cell(cell: dict, path: str, problems: list[str]) -> None:
    """셀 하나의 자체 규칙 (주소 중복, p_ref 는 표 단위에서 검사)."""
    _check_keys(cell, path, _CELL_KEYS, problems)

    if "row" in cell:
        row = cell["row"]
        if not isinstance(row, list):
            problems.append(f"{path}.row: 문자열 목록(list)이어야 함")
        elif len(row) < 1:
            problems.append(f"{path}.row: 길이가 1 이상이어야 함")
        else:
            for k, part in enumerate(row):
                ppath = f"{path}.row[{k}]"
                if not _expect_str(part, ppath, problems):
                    continue
                if "/" in part:
                    problems.append(f"{ppath}: '/' 를 포함할 수 없음")
                if "." in part:
                    problems.append(f"{ppath}: '.' 를 포함할 수 없음")

    if "col" in cell:
        col = cell["col"]
        if _expect_str(col, f"{path}.col", problems) and "/" in col:
            problems.append(f"{path}.col: '/' 를 포함할 수 없음")

    kind_ok = "kind" in cell and _expect_enum(
        cell["kind"], CELL_KINDS, f"{path}.kind", problems
    )

    if "value" in cell:
        value = cell["value"]
        vpath = f"{path}.value"
        if value is None:
            if "reason" not in cell:
                problems.append(f"{vpath}: null 이면 reason 이 필요함")
        elif is_bool(value):
            problems.append(f"{vpath}: bool은 허용되지 않음")
        elif isinstance(value, str):
            problems.append(f"{vpath}: 문자열은 허용되지 않음")
        elif not is_number(value):
            problems.append(
                f"{vpath}: 수 또는 null 이어야 함 ({type(value).__name__})"
            )
        elif not is_finite_number(value):
            problems.append(f"{vpath}: {_non_finite_reason(value)}")
        elif kind_ok and cell["kind"] == "p" and not (0 <= value <= 1):
            problems.append(f"{vpath}: p 값은 0 이상 1 이하여야 함 ({value!r})")

        if "reason" in cell:
            if value is not None:
                problems.append(f"{path}.reason: value 가 null 일 때만 허용됨")
            else:
                _expect_nonempty_str(cell["reason"], f"{path}.reason", problems)

    if "p_ref" in cell:
        _expect_str(cell["p_ref"], f"{path}.p_ref", problems)
    if "verification" in cell:
        _check_part_verification(cell["verification"], f"{path}.verification", problems)


def _check_tables(
    tables: Any, problems: list[str]
) -> dict[str, dict[tuple[tuple[str, ...], str], dict]]:
    """tables 를 검사하고 {표 id: {셀 키: 셀}} 색인을 반환한다 (decisions 검사용)."""
    index: dict[str, dict[tuple[tuple[str, ...], str], dict]] = {}
    if not _expect_list(tables, "tables", problems):
        return index
    for i, table in enumerate(tables):
        tpath = f"tables[{i}]"
        if not _expect_dict(table, tpath, problems):
            continue
        _check_keys(table, tpath, _TABLE_KEYS, problems)

        table_id = table.get("id")
        id_ok = False
        if "id" in table and _expect_str(table_id, f"{tpath}.id", problems):
            if not _TABLE_ID_RE.fullmatch(table_id):
                problems.append(
                    f"{tpath}.id: 소문자 ASCII 영문, 숫자, '_' 만 허용됨 ({table_id!r})"
                )
            elif table_id in index:
                problems.append(f"{tpath}.id: 표 id 가 중복됨 ({table_id!r})")
            else:
                id_ok = True

        if "spss_table" in table:
            _expect_str_or_null(table["spss_table"], f"{tpath}.spss_table", problems)
        if "verification" in table:
            _check_part_verification(table["verification"], f"{tpath}.verification", problems)

        cells_index: dict[tuple[tuple[str, ...], str], dict] = {}
        cells = table.get("cells")
        if "cells" in table and _expect_list(cells, f"{tpath}.cells", problems):
            # 1단계: 셀 자체 규칙과 주소 중복
            for j, cell in enumerate(cells):
                cpath = f"{tpath}.cells[{j}]"
                if not _expect_dict(cell, cpath, problems):
                    continue
                _check_cell(cell, cpath, problems)
                key = cell_key(cell.get("row"), cell.get("col"))
                if key is None:
                    continue
                if key in cells_index:
                    problems.append(
                        f"{cpath}: 셀 주소 (row, col) 가 중복됨 ({list(key[0])!r}, {key[1]!r})"
                    )
                else:
                    cells_index[key] = cell
            # 2단계: p_ref 는 같은 표, 같은 행의 kind=p 셀을 가리켜야 한다
            for j, cell in enumerate(cells):
                if not isinstance(cell, dict) or not isinstance(cell.get("p_ref"), str):
                    continue
                key = cell_key(cell.get("row"), cell.get("col"))
                if key is None:
                    continue
                cpath = f"{tpath}.cells[{j}].p_ref"
                target = cells_index.get((key[0], nfc(cell["p_ref"])))
                if target is None:
                    problems.append(
                        f"{cpath}: 같은 행에 col 이 {cell['p_ref']!r} 인 셀이 없음"
                    )
                elif target.get("kind") != "p":
                    problems.append(
                        f"{cpath}: 가리키는 셀의 kind 가 p 가 아님 ({target.get('kind')!r})"
                    )

        if id_ok:
            index[table_id] = cells_index
    return index


def _check_decisions(
    decisions: Any,
    index: dict[str, dict[tuple[tuple[str, ...], str], dict]],
    problems: list[str],
) -> None:
    if not _expect_list(decisions, "decisions", problems):
        return
    for i, decision in enumerate(decisions):
        path = f"decisions[{i}]"
        if not _expect_dict(decision, path, problems):
            continue
        _check_keys(decision, path, _DECISION_KEYS, problems)
        for key in ("hypothesis", "criterion"):
            if key in decision:
                _expect_str(decision[key], f"{path}.{key}", problems)
        if "result" in decision:
            _expect_enum(decision["result"], DECISION_RESULTS, f"{path}.result", problems)
        if "basis" in decision:
            basis = decision["basis"]
            if not _expect_list(basis, f"{path}.basis", problems):
                continue
            for k, address in enumerate(basis):
                bpath = f"{path}.basis[{k}]"
                if not _expect_str(address, bpath, problems):
                    continue
                parts = nfc(address).split("/")
                if len(parts) != 3:
                    problems.append(
                        f"{bpath}: 셀 주소 형식('<표 id>/<행>/<열>')이 아님 ({address!r})"
                    )
                    continue
                table_id, row_text, col = parts
                key = (tuple(row_text.split(".")), col)
                if table_id not in index or key not in index[table_id]:
                    problems.append(f"{bpath}: 존재하지 않는 셀을 가리킴 ({address!r})")


# ---------------------------------------------------------------------------
# 공개 함수
# ---------------------------------------------------------------------------


def validate(result: Any) -> list[str]:
    """결과 dict 의 모든 문제를 모아 반환한다. 빈 목록이면 유효하다."""
    problems: list[str] = []
    if not isinstance(result, dict):
        return ["(최상위): 객체(dict)여야 함"]
    _check_keys(result, "", _TOP_KEYS, problems)

    # 1.0(float) 등 문자열이 아닌 값도 "1.0" 과 같지 않으므로 여기서 걸린다.
    if "schema_version" in result and not (
        isinstance(result["schema_version"], str)
        and result["schema_version"] == SCHEMA_VERSION
    ):
        problems.append(
            f"schema_version: 문자열 {SCHEMA_VERSION!r} 이어야 함 ({result['schema_version']!r})"
        )

    if "analysis" in result:
        analysis = result["analysis"]
        if _expect_str(analysis, "analysis", problems) and not _ANALYSIS_RE.fullmatch(
            analysis
        ):
            problems.append(
                f"analysis: 비어 있지 않아야 하며 소문자 ASCII 영문, 숫자, '_', '.' 만 허용됨 ({analysis!r})"
            )

    if "engine" in result:
        _check_engine(result["engine"], problems)
    if "inputs" in result:
        _check_inputs(result["inputs"], problems)
    if "options" in result:
        if _expect_dict(result["options"], "options", problems):
            _check_json_value(result["options"], "options", problems)

    status_ok = "status" in result and _expect_enum(
        result["status"], STATUSES, "status", problems
    )
    has_error_message = False
    if "messages" in result:
        has_error_message = _check_messages(result["messages"], problems)
    level = None
    if "verification" in result:
        level = _check_verification(result["verification"], problems)
    if "equations" in result:
        _check_equations(result["equations"], problems)

    index: dict[str, dict[tuple[tuple[str, ...], str], dict]] = {}
    if "tables" in result:
        index = _check_tables(result["tables"], problems)
    if "decisions" in result:
        _check_decisions(result["decisions"], index, problems)

    if status_ok and result["status"] == "error":
        if not has_error_message:
            problems.append(
                "messages: status 가 error 이면 level 이 error 인 메시지가 하나 이상 필요함"
            )
        if isinstance(result.get("tables"), list) and result["tables"]:
            problems.append("tables: status 가 error 이면 비어 있어야 함")
        if isinstance(result.get("decisions"), list) and result["decisions"]:
            problems.append("decisions: status 가 error 이면 비어 있어야 함")
        if level == "verified":
            problems.append("verification.level: status 가 error 이면 verified 일 수 없음")

    if status_ok and result["status"] == "ok" and isinstance(result.get("messages"), list):
        for i, msg in enumerate(result["messages"]):
            if isinstance(msg, dict) and msg.get("level") == "error":
                problems.append(
                    f"messages[{i}].level: status 가 ok 이면 level 이 error 인 메시지를 둘 수 없음"
                )

    # 표·셀 단위 미검증 표시는 결과 전체가 verified 일 때만 뜻이 있다.
    if level is not None and level != "verified" and isinstance(result.get("tables"), list):
        for i, table in enumerate(result["tables"]):
            if not isinstance(table, dict):
                continue
            if "verification" in table:
                problems.append(
                    f"tables[{i}].verification: 결과의 verification.level 이 verified 일 때만 둘 수 있음"
                )
            cells = table.get("cells")
            if isinstance(cells, list):
                for j, cell in enumerate(cells):
                    if isinstance(cell, dict) and "verification" in cell:
                        problems.append(
                            f"tables[{i}].cells[{j}].verification: 결과의 verification.level 이 "
                            "verified 일 때만 둘 수 있음"
                        )

    return problems
