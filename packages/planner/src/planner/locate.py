"""판정 근거의 위치 (evidence locator): 결과의 어느 표·행·열을 읽는지.

locator = ``{"reader": <이름>, "args": {...}, "cells": [{"table", "row", "col"}, …]}``
- ``reader``: 판정에 쓸 interpret.evidence 의 읽기 함수 이름 (아래 READERS). 판정은 언제나 이 함수 하나로
  읽는다 (연결 방식은 이것 하나).
- ``cells``: 그 읽기 함수가 읽을 셀을 엔진의 실제 표 id·행 키·열 이름으로 적은 것 (UI 의 근거 표시,
  테스트의 대조용). 행 키 원소가 ``"w=*"`` / ``"g=*"`` 처럼 ``=*`` 로 끝나면 그 접두어의 모든 행이다
  (조절변수 값마다 한 행: ``w=-1sd``, ``w=1``, ``g=2`` …).

행 키 규칙 (엔진 결과에서 확인한 것; tests/test_planner.py 가 실제 결과로 검사한다)
- PROCESS 계수: ``eq_<식>_coefficients`` / [변수 이름], 식 id 는 결과 역할 소문자 (m1, m2, y)
- 곱항 계수: ``Int_<k>`` (식마다 1 부터, 엔진 식 표의 곱항 순서). 다범주 조절변수(mcw)가 있으면 곱항이
  더미마다 생기므로 계수 셀은 적지 않고 R² 변화량 검정(``eq_<식>_interactions``)만 적는다.
- 상호작용 행 이름: 엔진 항 문자열, 단 매개변수가 하나인 모형은 ``M1`` 을 ``M`` 으로 (``M*W``).
  모형 3 은 가장 높은 차수의 ``X*W*Z`` 행만 있다 (2원 곱항은 계수만).
- 간접효과: ``indirect`` / [ind<k>] (조절된 경로는 [ind<k>, w=…] 또는 [ind<k>, g=…])
- 조절된 매개지수: ``index_modmed`` / [ind<k>] (다범주 조절변수: [ind<k>, g=<코드>])
- 위계적 회귀: ``coefficients`` / [마지막 단계 번호, 변수 이름]
- Baron–Kenny: ``judgment`` / [judgment] / outcome, ``sobel`` / [indirect]
"""

from __future__ import annotations

from collections.abc import Mapping

from interpret import evidence as E

READERS = {
    "process_coefficient": lambda r, a: E.process_coefficient(r, a["eq"], a["term"]),
    "regression_coefficient": lambda r, a: E.regression_coefficient(r, a["step"], a["term"]),
    "process_indirect": lambda r, a: E.process_indirect(r, a["row"], a["method"]),
    # runner 의 baron_kenny 결과는 단계 회귀와 Sobel 을 한 결과에 담는다 (sobel 표)
    "baron_kenny_mediation": lambda r, a: E.baron_kenny_mediation(r, r),
    "process_interaction": lambda r, a: E.process_interaction(r, a["eq"], a["label"]),
    "process_index": lambda r, a: E.process_index(r, a["path"]),
}


def read_evidence(locator: Mapping, result: dict):
    return READERS[locator["reader"]](result, locator["args"])


def _cell(table: str, row, col: str) -> dict:
    return {"table": table, "row": [str(x) for x in row], "col": col}


def eq_id(role: str) -> str:
    """결과 역할 (Y, M1, M2) → 엔진 식 id (y, m1, m2)."""
    return "m1" if role == "M" else role.lower()


def interaction_label(term: str, n_mediators: int) -> str:
    """modelspec 의 곱항 문자열 → 엔진 상호작용 행 이름 (매개변수 하나인 모형은 M1 → M)."""
    if n_mediators == 1:
        return "*".join("M" if f == "M1" else f for f in term.split("*"))
    return term


def product_name(terms, term: str) -> str:
    """식의 항 목록(엔진 순서)에서 곱항의 계수 행 이름 Int_<k>."""
    products = [t for t in terms if "*" in t]
    return f"Int_{products.index(term) + 1}"


def coefficient(eq: str, term: str) -> dict:
    t = f"eq_{eq}_coefficients"
    return {"reader": "process_coefficient", "args": {"eq": eq, "term": term},
            "cells": [_cell(t, [term], "coeff"), _cell(t, [term], "p")]}


def regression(step: int, term: str) -> dict:
    s = str(step)
    return {"reader": "regression_coefficient", "args": {"step": s, "term": term},
            "cells": [_cell("coefficients", [s, term], "b"), _cell("coefficients", [s, term], "p")]}


def indirect(key: str, criterion: str) -> dict:
    method = "sobel" if criterion == "sobel" else "bootstrap"
    if method == "sobel":
        cells = [_cell("normal_theory", [key], "effect"), _cell("normal_theory", [key], "p")]
    else:
        cells = [_cell("indirect", [key], "effect"), _cell("indirect_boot", [key], "boot_llci"),
                 _cell("indirect_boot", [key], "boot_ulci")]
    return {"reader": "process_indirect", "args": {"row": [key], "method": method}, "cells": cells}


def baron_kenny() -> dict:
    return {"reader": "baron_kenny_mediation", "args": {},
            "cells": [_cell("judgment", ["judgment"], "outcome"), _cell("sobel", ["indirect"], "effect"),
                      _cell("sobel", ["indirect"], "p")]}


def interaction(eq: str, label: str, product: str | None, change_row: bool = True) -> dict:
    """곱항 하나: 계수 (Int_k) 의 B·p. 다범주 조절변수 (product None): R² 변화량 검정의 p.

    change_row=False: 엔진이 그 곱항의 R² 변화량 행을 내지 않음 (모형 3 의 2원 곱항 — 가장 높은 차수의
    X*W*Z 만 검정한다). 판정은 곱항 계수로 한다.
    """
    t = f"eq_{eq}_interactions"
    cells = [_cell(t, [label], "df1"), _cell(t, [label], "p")] if change_row else []
    if product is not None:
        c = f"eq_{eq}_coefficients"
        cells += [_cell(c, [product], "coeff"), _cell(c, [product], "p")]
    return {"reader": "process_interaction", "args": {"eq": eq, "label": label}, "cells": cells}


def index(key: str, w_kind: str, has_index: bool) -> dict:
    """조절된 매개지수. 지수가 없는 모형·조절변수 (58·59·92 의 연속형 W) 는 조건부 간접효과 행을 적는다
    (판정은 no_index_for_model 로 보류 — 사용자 판정 자료)."""
    if not has_index:
        cells = [_cell("indirect", [key, "w=*"], "effect"), _cell("indirect_boot", [key, "w=*"], "boot_llci"),
                 _cell("indirect_boot", [key, "w=*"], "boot_ulci")]
    else:
        row = [key, "g=*"] if w_kind == "multicategorical" else [key]
        cells = [_cell("index_modmed", row, "index"), _cell("index_modmed_boot", row, "boot_llci"),
                 _cell("index_modmed_boot", row, "boot_ulci")]
    return {"reader": "process_index", "args": {"path": key}, "cells": cells}


def row_matches(pattern, row) -> bool:
    """행 키가 locator 의 행 패턴에 맞는가 (``x=*`` 는 접두어 ``x=`` 인 아무 원소)."""
    pattern, row = list(pattern), [str(r) for r in row]
    if len(pattern) != len(row):
        return False
    for p, r in zip(pattern, row):
        if p.endswith("=*"):
            if not r.startswith(p[:-1]):
                return False
        elif p != r:
            return False
    return True


def address_matches(locator: Mapping, address: str) -> bool:
    """판정 근거 주소 ``표/행/열`` 가 locator 의 셀 하나에 맞는가."""
    table, _, rest = address.partition("/")
    row_text, _, col = rest.rpartition("/")
    row = row_text.split(".")
    for c in locator["cells"]:
        if c["table"] == table and c["col"] == col and row_matches(c["row"], row):
            return True
    return False
