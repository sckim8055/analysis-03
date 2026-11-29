"""결과 형식 v1 빌더.

계산 엔진 함수는 ResultBuilder 로 결과를 만들고 build() 로 검증된 dict 를 반환한다.
표시용 반올림, 유의성 별표, 표 렌더링은 여기서 하지 않는다.
"""

from __future__ import annotations

import copy
from typing import Any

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
        self._verification: dict = {"level": "unverified", "golden": []}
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

    def set_verification(self, level: str, golden: list[str]) -> None:
        self._verification = {"level": level, "golden": list(golden)}

    def fail(self, code: str, detail: dict | None = None) -> None:
        """status 를 error 로 바꾸고 표와 판정을 비운 뒤 error 메시지를 추가한다."""
        self._status = "error"
        self._tables.clear()
        self._decisions.clear()
        self.add_message("error", code, detail)

    def build(self) -> dict:
        """검증된 결과 dict 를 반환한다. 문제가 있으면 문제 목록을 담은 ValueError."""
        result = {
            "schema_version": SCHEMA_VERSION,
            "analysis": self._analysis,
            "engine": self._engine,
            "inputs": self._inputs,
            "options": self._options,
            "status": self._status,
            "messages": self._messages,
            "verification": self._verification,
            "equations": self._equations,
            "tables": list(self._tables.values()),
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
