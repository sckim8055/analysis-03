"""T-29 결과 형식 v1 테스트 (빌더, 정규 직렬화, 해시, 검증기)."""

from __future__ import annotations

import copy
import math
import random
import unicodedata

import numpy as np
import pytest

from statcore.result import ResultBuilder, get_cell
from statcore.serialize import from_bytes, result_hash, to_bytes
from statcore.validate import validate

# 티켓의 예시 결과 ("sha256:…" 부분만 고정 문자열로 채움)
EXAMPLE = {
    "schema_version": "1.0",
    "analysis": "regression.hierarchical",
    "engine": {"version": "0.1.0", "lock_hash": "sha256:" + "0" * 64},
    "inputs": {
        "sample_hash": "sha256:" + "1" * 64,
        "measurement_hash": None,
        "model_hash": None,
        "n": 508,
        "group": None,
        "seed": None,
    },
    "options": {},
    "status": "ok",
    "messages": [],
    "verification": {"level": "unverified", "golden": []},
    "equations": [],
    "tables": [
        {
            "id": "coefficients",
            "spss_table": "계수",
            "cells": [
                {"row": ["block1", "trust"], "col": "B", "value": 0.68, "kind": "estimate"},
                {
                    "row": ["block1", "trust"],
                    "col": "t",
                    "value": 20.5,
                    "kind": "statistic",
                    "p_ref": "p",
                },
                {"row": ["block1", "trust"], "col": "p", "value": 1e-60, "kind": "p"},
            ],
        }
    ],
    "decisions": [],
}

# 예시 결과의 고정 해시. Windows/Linux CI 에서 같은 바이트가 나오는지 확인한다.
EXAMPLE_HASH = "sha256:6fda9316d5b46a26eeaa15f14ca75106d9faf13c7019b7c8afbde8da820a5bbf"


def example() -> dict:
    return copy.deepcopy(EXAMPLE)


def _shuffle_dict_keys(value, rng: random.Random):
    """dict 키 삽입 순서를 재귀적으로 섞는다 (list 순서는 유지)."""
    if isinstance(value, dict):
        items = list(value.items())
        rng.shuffle(items)
        return {k: _shuffle_dict_keys(v, rng) for k, v in items}
    if isinstance(value, list):
        return [_shuffle_dict_keys(v, rng) for v in value]
    return value


def _two_table_result() -> dict:
    r = example()
    r["tables"].append(
        {
            "id": "anova",
            "spss_table": "ANOVA",
            "cells": [
                {"row": ["model1", "regression"], "col": "F", "value": 420.25, "kind": "statistic"},
                {"row": ["model1", "regression"], "col": "df", "value": 1, "kind": "df"},
                {"row": ["model1", "residual"], "col": "df", "value": 506, "kind": "df"},
                {"row": ["model1", "total"], "col": "df", "value": 507, "kind": "df"},
            ],
        }
    )
    r["decisions"].append(
        {
            "hypothesis": "H1",
            "criterion": "p < .05",
            "result": "supported",
            "basis": ["coefficients/block1.trust/p", "anova/model1.regression/F"],
        }
    )
    r["messages"] = [
        {"level": "info", "code": "a", "detail": {"x": 1, "y": [1, 2]}},
        {"level": "warning", "code": "b", "detail": {}},
    ]
    r["equations"] = ["y = b0 + b1 x", "R^2"]
    return r


# 1 ---------------------------------------------------------------------------


def test_example_is_valid():
    assert validate(example()) == []


# 2 ---------------------------------------------------------------------------


def test_serialization_is_deterministic():
    assert to_bytes(example()) == to_bytes(example())


def test_input_order_does_not_change_bytes():
    base = _two_table_result()
    assert validate(base) == []
    expected = to_bytes(base)
    rng = random.Random(29)
    for _ in range(20):
        r = copy.deepcopy(base)
        rng.shuffle(r["tables"])
        for table in r["tables"]:
            rng.shuffle(table["cells"])
        r = _shuffle_dict_keys(r, rng)
        assert to_bytes(r) == expected


def test_meaningful_list_order_is_kept():
    base = _two_table_result()
    r = copy.deepcopy(base)
    r["equations"].reverse()
    assert to_bytes(r) != to_bytes(base)
    r = copy.deepcopy(base)
    r["messages"].reverse()
    assert to_bytes(r) != to_bytes(base)
    r = copy.deepcopy(base)
    r["decisions"][0]["basis"].reverse()
    assert to_bytes(r) != to_bytes(base)


# 3 ---------------------------------------------------------------------------


def test_round_trip_is_identical():
    r = _two_table_result()
    data = to_bytes(r)
    assert to_bytes(from_bytes(data)) == data


def test_float_preserved_to_last_digit():
    r = example()
    value = 0.1 + 0.2  # 0.30000000000000004
    r["tables"][0]["cells"][0]["value"] = value
    data = to_bytes(r)
    assert b"0.30000000000000004" in data
    back = from_bytes(data)
    assert get_cell(back, "coefficients", ["block1", "trust"], "B") == value
    assert to_bytes(back) == data


def test_int_and_float_are_different_bytes():
    a = example()
    b = example()
    b["tables"][0]["cells"][0]["value"] = 508
    a["tables"][0]["cells"][0]["value"] = 508.0
    assert to_bytes(a) != to_bytes(b)
    assert isinstance(from_bytes(to_bytes(b))["tables"][0]["cells"][0]["value"], int)
    assert isinstance(from_bytes(to_bytes(a))["tables"][0]["cells"][0]["value"], float)


def test_from_bytes_rejects_invalid():
    r = example()
    r["inputs"]["n"] = -1
    with pytest.raises(ValueError, match="inputs.n"):
        from_bytes(to_bytes(r))
    with pytest.raises(ValueError):
        from_bytes(to_bytes(example()).replace(b"20.5", b"NaN"))


# 4 ---------------------------------------------------------------------------


def test_numpy_scalars_serialize_like_python():
    py = example()
    py["tables"][0]["cells"][0]["value"] = 0.1 + 0.2
    py["tables"][0]["cells"][1]["value"] = 20
    py["inputs"]["n"] = 508

    npr = example()
    npr["tables"][0]["cells"][0]["value"] = np.float64(0.1) + np.float64(0.2)
    npr["tables"][0]["cells"][1]["value"] = np.int64(20)
    npr["inputs"]["n"] = np.int64(508)

    assert validate(npr) == []
    assert to_bytes(npr) == to_bytes(py)


def test_builder_converts_numpy_scalars():
    b = ResultBuilder("t", {"version": "0", "lock_hash": "x"}, _inputs())
    b.add_cell("t1", ["r"], "a", np.float64(1.5), "estimate")
    b.add_cell("t1", ["r"], "b", np.int64(3), "n")
    r = b.build()
    assert type(get_cell(r, "t1", ["r"], "a")) is float
    assert type(get_cell(r, "t1", ["r"], "b")) is int


# 5 ---------------------------------------------------------------------------


def test_nfd_and_nfc_give_same_bytes():
    nfc_text = unicodedata.normalize("NFC", "신뢰")
    nfd_text = unicodedata.normalize("NFD", "신뢰")
    assert nfc_text != nfd_text

    a = example()
    b = example()
    a["tables"][0]["spss_table"] = nfc_text
    b["tables"][0]["spss_table"] = nfd_text
    for r, text in ((a, nfc_text), (b, nfd_text)):
        r["equations"] = [text]
        r["options"] = {text: text}
        for cell in r["tables"][0]["cells"]:
            cell["row"] = ["block1", text]
    assert validate(a) == [] and validate(b) == []
    assert to_bytes(a) == to_bytes(b)


# 6 ---------------------------------------------------------------------------


def _cell(r, i=0):
    return r["tables"][0]["cells"][i]


def _m_nan(r):
    _cell(r)["value"] = math.nan


def _m_inf(r):
    _cell(r)["value"] = math.inf


def _m_str(r):
    _cell(r)["value"] = "0.68"


def _m_bool(r):
    _cell(r)["value"] = True


def _m_null_no_reason(r):
    _cell(r)["value"] = None


def _m_dup_cell(r):
    r["tables"][0]["cells"].append(
        {"row": ["block1", "trust"], "col": "B", "value": 0.5, "kind": "estimate"}
    )


def _m_dup_table(r):
    r["tables"].append({"id": "coefficients", "spss_table": None, "cells": []})


def _m_p_ref_missing(r):
    _cell(r, 1)["p_ref"] = "Sig"


def _m_p_ref_not_p(r):
    _cell(r, 1)["p_ref"] = "B"


def _m_p_range(r):
    _cell(r, 2)["value"] = 1.2


def _m_kind(r):
    _cell(r)["kind"] = "beta"


def _m_top_key(r):
    r["created_at"] = "2026-11-29"


def _m_error_with_tables(r):
    r["status"] = "error"
    r["messages"] = [{"level": "error", "code": "singular", "detail": {}}]


def _m_error_without_message(r):
    r["status"] = "error"
    r["tables"] = []


def _m_verified_empty(r):
    r["verification"] = {"level": "verified", "golden": []}


def _m_basis_missing(r):
    r["decisions"] = [
        {
            "hypothesis": "H1",
            "criterion": "p < .05",
            "result": "supported",
            "basis": ["coefficients/block1.trust/beta"],
        }
    ]


def _m_negative_n(r):
    r["inputs"]["n"] = -1


REJECT_CASES = [
    ("nan_value", _m_nan, "tables[0].cells[0].value: NaN"),
    ("inf_value", _m_inf, "tables[0].cells[0].value: 무한대"),
    ("string_value", _m_str, "tables[0].cells[0].value: 문자열"),
    ("bool_value", _m_bool, "tables[0].cells[0].value: bool"),
    ("null_without_reason", _m_null_no_reason, "tables[0].cells[0].value: null"),
    ("duplicate_cell_address", _m_dup_cell, "tables[0].cells[3]: 셀 주소"),
    ("duplicate_table_id", _m_dup_table, "tables[1].id: 표 id 가 중복"),
    ("p_ref_missing_cell", _m_p_ref_missing, "tables[0].cells[1].p_ref: 같은 행에"),
    ("p_ref_not_p", _m_p_ref_not_p, "tables[0].cells[1].p_ref: 가리키는 셀의 kind"),
    ("p_value_1_2", _m_p_range, "tables[0].cells[2].value: p 값"),
    ("undefined_kind", _m_kind, "tables[0].cells[0].kind:"),
    ("undefined_top_level_key", _m_top_key, "created_at: 정의되지 않은 키"),
    ("error_with_tables", _m_error_with_tables, "tables: status 가 error"),
    ("error_without_error_message", _m_error_without_message, "messages: status 가 error"),
    ("verified_empty_golden", _m_verified_empty, "verification.golden:"),
    ("basis_missing_cell", _m_basis_missing, "decisions[0].basis[0]: 존재하지 않는 셀"),
    ("negative_n", _m_negative_n, "inputs.n: 0 이상"),
]


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [pytest.param(m, e, id=name) for name, m, e in REJECT_CASES],
)
def test_rejected(mutate, expected):
    r = example()
    mutate(r)
    problems = validate(r)
    # 의도한 문제 하나만 보고되어야 한다 (다른 이유로 거부되는 것이 아님을 확인)
    assert len(problems) == 1, problems
    assert problems[0].startswith(expected), problems


# 7 ---------------------------------------------------------------------------


def test_all_problems_are_collected():
    r = example()
    _cell(r, 0)["value"] = math.nan
    _cell(r, 2)["value"] = 1.2
    r["inputs"]["n"] = -1
    problems = validate(r)
    assert len(problems) == 3, problems
    assert any(p.startswith("tables[0].cells[0].value: NaN은 허용되지 않음") for p in problems)
    assert any(p.startswith("tables[0].cells[2].value:") for p in problems)
    assert any(p.startswith("inputs.n:") for p in problems)


# 8 ---------------------------------------------------------------------------


def test_negative_zero_serializes_as_zero():
    r = example()
    _cell(r)["value"] = -0.0
    data = to_bytes(r)
    assert b'"value":0.0' in data
    assert b"-0.0" not in data
    z = example()
    _cell(z)["value"] = 0.0
    assert data == to_bytes(z)
    n = example()
    _cell(n)["value"] = np.float64(-0.0)
    assert to_bytes(n) == data


# 9 ---------------------------------------------------------------------------


def _inputs() -> dict:
    return {
        "sample_hash": None,
        "measurement_hash": None,
        "model_hash": None,
        "n": 0,
        "group": None,
        "seed": None,
    }


def test_builder_fail_builds_valid_error_result():
    b = ResultBuilder("regression.hierarchical", {"version": "0.1.0", "lock_hash": "x"}, _inputs())
    b.add_cell("coefficients", ["block1", "trust"], "B", 0.68, "estimate")
    b.add_cell("coefficients", ["block1", "trust"], "p", 0.01, "p")
    b.add_decision("H1", "p < .05", "supported", ["coefficients/block1.trust/p"])
    b.fail("singular_matrix", {"block": 1})
    r = b.build()
    assert validate(r) == []
    assert r["status"] == "error"
    assert r["tables"] == [] and r["decisions"] == []
    assert r["messages"] == [
        {"level": "error", "code": "singular_matrix", "detail": {"block": 1}}
    ]
    assert to_bytes(from_bytes(to_bytes(r))) == to_bytes(r)


def test_builder_reproduces_example_and_get_cell():
    b = ResultBuilder("regression.hierarchical", EXAMPLE["engine"], EXAMPLE["inputs"])
    b.set_spss_table("coefficients", "계수")
    b.add_cell("coefficients", ("block1", "trust"), "B", 0.68, "estimate")
    b.add_cell("coefficients", ["block1", "trust"], "t", 20.5, "statistic", p_ref="p")
    b.add_cell("coefficients", ["block1", "trust"], "p", 1e-60, "p")
    r = b.build()
    # T-36: 빌더는 계산 환경(engine.environment)과 verification 의 status·reason 을 더한다.
    # 그 둘을 빼면 예시와 같고, 내용 해시는 예시의 고정 해시와 같다 (환경은 해시하지 않음).
    from statcore.environment import environment

    assert r["engine"]["environment"] == environment()
    assert r["verification"]["status"] == "unverified" and r["verification"]["reason"]
    legacy = copy.deepcopy(r)
    del legacy["engine"]["environment"]
    legacy["verification"] = {"level": "unverified", "golden": []}
    assert legacy == EXAMPLE
    assert result_hash(legacy) == result_hash({**legacy, "engine": r["engine"]}) == EXAMPLE_HASH
    assert get_cell(r, "coefficients", ["block1", "trust"], "t") == 20.5
    with pytest.raises(KeyError):
        get_cell(r, "coefficients", ["block1", "trust"], "beta")
    with pytest.raises(KeyError):
        get_cell(r, "anova", ["block1", "trust"], "B")


def test_builder_build_raises_with_problems():
    b = ResultBuilder("t", {"version": "0", "lock_hash": "x"}, _inputs())
    b.add_cell("t1", ["r"], "a", math.nan, "estimate")
    b.add_cell("t1", ["r"], "b", None, "estimate")
    with pytest.raises(ValueError) as info:
        b.build()
    assert "tables[0].cells[0].value: NaN" in str(info.value)
    assert "tables[0].cells[1].value: null" in str(info.value)


# 10 --------------------------------------------------------------------------


def test_example_hash_is_pinned():
    assert result_hash(example()) == EXAMPLE_HASH
