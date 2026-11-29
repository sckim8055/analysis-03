"""결과 형식 v1 빌더.

계산 엔진 함수는 ResultBuilder 로 결과를 만들고 build() 로 검증된 dict 를 반환한다.
표시용 반올림, 유의성 별표, 표 렌더링은 여기서 하지 않는다.

검증 표시 (T-36): 엔진은 성공 경로 끝에서 ``classify(갈래 값)`` 을 부른다 (statcore.verified 등록부).
부르지 않은 결과와 오류 결과는 unverified 다. build() 는 engine 에 계산 환경 ``environment`` 를 넣는다.
"""

from __future__ import annotations

import copy
from typing import Any

from statcore import verified as _verified
from statcore.environment import environment
from statcore.serialize import to_python_scalar
from statcore.validate import SCHEMA_VERSION, cell_key, validate


class ResultBuilder:
    """결과 형식 v1 dict 를 단계적으로 만든다."""

    def __init__(
        self,
        analysis: str,
        engine: dict,
        inputs: dict,
        options: dict | None = None,
    ) -> None:
        self._analysis = analysis
        self._engine = copy.deepcopy(engine)
        self._inputs = copy.deepcopy(inputs)
        self._options = copy.deepcopy(options) if options is not None else {}
        self._status = "ok"
        self._messages: list[dict] = []
        self._verification: dict = {
            "level": "unverified",
            "golden": [],
            "status": "unverified",
            "reason": _verified.REASON_NOT_CLASSIFIED,
        }
        # 검증된 결과 안의 미검증 표시: (주소 패턴, 이유) 와 (표 id, 행, 열, 이유)
        self._unverified_patterns: list[tuple[str, str]] = []
        self._unverified_cells: list[tuple[str, list[str], str, str]] = []
        self._equations: list[str] = []
        # 표 id -> 표 dict (추가된 순서 유지; 직렬화 시에는 id 순으로 정렬된다)
        self._tables: dict[str, dict] = {}
        self._decisions: list[dict] = []

    def _table(self, table_id: str) -> dict:
        if table_id not in self._tables:
            self._tables[table_id] = {"id": table_id, "spss_table": None, "cells": []}
        return self._tables[table_id]

    def add_cell(
        self,
        table_id: str,
        row: list[str] | tuple[str, ...],
        col: str,
        value: Any,
        kind: str,
        p_ref: str | None = None,
        reason: str | None = None,
    ) -> None:
        """셀을 추가한다. 표가 없으면 새로 만든다. numpy 스칼라는 Python 수로 바꾼다."""
        cell: dict[str, Any] = {
            "row": list(row) if isinstance(row, (list, tuple)) else row,
            "col": col,
            "value": to_python_scalar(value),
            "kind": kind,
        }
        if p_ref is not None:
            cell["p_ref"] = p_ref
        if reason is not None:
            cell["reason"] = reason
        self._table(table_id)["cells"].append(cell)

    def set_spss_table(self, table_id: str, name: str | None) -> None:
        """표에 대응하는 SPSS 출력 표 이름을 지정한다. 표가 없으면 새로 만든다."""
        self._table(table_id)["spss_table"] = name

    def add_message(self, level: str, code: str, detail: dict | None = None) -> None:
        self._messages.append(
            {
                "level": level,
                "code": code,
                "detail": copy.deepcopy(detail) if detail is not None else {},
            }
        )

    def add_equation(self, text: str) -> None:
        self._equations.append(text)

    def add_decision(
        self, hypothesis: str, criterion: str, result: str, basis: list[str]
    ) -> None:
        self._decisions.append(
            {
                "hypothesis": hypothesis,
                "criterion": criterion,
                "result": result,
                "basis": list(basis),
            }
        )

    def set_verification(
        self,
        level: str,
        golden: list[str],
        *,
        basis: str | None = None,
        reason: str | None = None,
    ) -> None:
        """verification 을 직접 지정한다 (표·셀 단위 표시는 지우지 않는다).

        basis 를 주지 않은 verified 는 golden 을 이은 문자열을 basis 로 쓰고,
        reason 을 주지 않은 unverified 는 '근거를 지정하지 않음' 을 reason 으로 쓴다.
        """
        self._verification = {"level": level, "golden": list(golden), "status": level}
        if level == "verified":
            self._verification["basis"] = basis if basis is not None else "; ".join(golden)
        else:
            self._verification["reason"] = (
                reason if reason is not None else "검증 근거를 지정하지 않음 (set_verification)"
            )

    def classify(self, features: dict) -> _verified.Verdict:
        """등록부(statcore.verified)로 이 분석의 검증 여부를 정한다. 판정을 반환한다.

        verified 이면 등록부의 미검증 표·셀 패턴이 build() 때 표에 붙는다.
        """
        verdict = _verified.classify(self._analysis, features)
        if verdict.status == "verified":
            self.set_verification("verified", list(verdict.golden), basis=verdict.basis)
            self._unverified_patterns = list(verdict.unverified)
        else:
            self.set_verification("unverified", [], reason=verdict.reason)
            self._unverified_patterns = []
        return verdict

    def mark_unverified(
        self, table_id: str, row: list[str] | tuple[str, ...], col: str, reason: str
    ) -> None:
        """자료에 따라 정해지는 셀 단위 미검증 표시 (결과가 verified 일 때만 붙는다)."""
        self._unverified_cells.append((table_id, list(row), col, reason))

    def fail(self, code: str, detail: dict | None = None) -> None:
        """status 를 error 로 바꾸고 표와 판정을 비운 뒤 error 메시지를 추가한다."""
        self._status = "error"
        self._tables.clear()
        self._decisions.clear()
        self.add_message("error", code, detail)

    def _verification_parts(self, tables: list[dict]) -> dict:
        """verification 을 확정하고 표·셀 단위 미검증 표시를 tables 에 붙인다 (복사본에)."""
        if self._status == "error":
            return {
                "level": "unverified",
                "golden": [],
                "status": "unverified",
                "reason": _verified.REASON_ERROR,
            }
        if self._verification.get("level") != "verified":
            return self._verification
        for table in tables:
            tid = table["id"]
            for pattern, reason in self._unverified_patterns:
                if _verified.table_pattern(pattern) == tid:
                    table.setdefault("verification", {"status": "unverified", "reason": reason})
            if "verification" in table:
                continue
            for cell in table["cells"]:
                if not isinstance(cell.get("row"), list) or not isinstance(cell.get("col"), str):
                    continue  # 형식 오류는 validate 가 보고한다
                for pattern, reason in self._unverified_patterns:
                    if _verified.match_address(pattern, tid, cell["row"], cell["col"]):
                        cell.setdefault("verification", {"status": "unverified", "reason": reason})
        for tid, row, col, reason in self._unverified_cells:
            key = cell_key(row, col)
            for table in tables:
                if table["id"] != tid or "verification" in table:
                    continue
                for cell in table["cells"]:
                    if cell_key(cell.get("row"), cell.get("col")) == key:
                        cell.setdefault("verification", {"status": "unverified", "reason": reason})
        return self._verification

    def build(self) -> dict:
        """검증된 결과 dict 를 반환한다. 문제가 있으면 문제 목록을 담은 ValueError.

        engine 에는 계산 환경 ``environment`` 를 넣는다 (내용 해시에는 들어가지 않음).
        """
        tables = copy.deepcopy(list(self._tables.values()))
        verification = self._verification_parts(tables)
        result = {
            "schema_version": SCHEMA_VERSION,
            "analysis": self._analysis,
            "engine": {**self._engine, "environment": environment()},
            "inputs": self._inputs,
            "options": self._options,
            "status": self._status,
            "messages": self._messages,
            "verification": verification,
            "equations": self._equations,
            "tables": tables,
            "decisions": self._decisions,
        }
        result = copy.deepcopy(result)
        problems = validate(result)
        if problems:
            raise ValueError("결과 형식 검증 실패:\n" + "\n".join(problems))
        return result


def get_cell(result: dict, table_id: str, row: list[str] | tuple[str, ...], col: str) -> Any:
    """결과에서 셀 값을 찾아 반환한다. 없으면 KeyError.

    row, col 비교는 직렬화와 같게 NFC 정규화 후 한다.
    """
    key = cell_key(list(row), col)
    if key is not None:
        for table in result.get("tables", []):
            if table.get("id") != table_id:
                continue
            for cell in table.get("cells", []):
                if cell_key(cell.get("row"), cell.get("col")) == key:
                    return cell["value"]
    raise KeyError(f"셀이 없음: {table_id}/{'.'.join(map(str, row))}/{col}")
