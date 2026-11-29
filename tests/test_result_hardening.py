"""T-36 결과 형식 강화: 검증기 새 규칙, verification 확장, engine.environment 와 내용 해시,
SPSS 공차 안내가 붙은 singular_design 오류."""

from __future__ import annotations

import copy
import math

import numpy as np
import pytest

from golden_runner import assert_valid_result
from statcore.context import make_context
from statcore.environment import environment
from statcore.regression import SPSS_SINGULAR_NOTE, hierarchical_regression
from statcore.result import ResultBuilder
from statcore.serialize import from_bytes, result_hash, to_bytes
from statcore.validate import validate
from test_result_schema import example

# ---------------------------------------------------------------------------
# 검증기: 거부
# ---------------------------------------------------------------------------


def _verified(r):
    r["verification"] = {"level": "verified", "golden": ["S1 X"], "status": "verified", "basis": "S1 X"}


def _m_ok_with_error_message(r):
    r["messages"] = [{"level": "error", "code": "boom", "detail": {}}]


def _m_error_numeric_tables(r):
    r["status"] = "error"
    r["messages"] = [{"level": "error", "code": "boom", "detail": {}}]


def _m_empty_reason(r):
    r["tables"][0]["cells"][0].update(value=None, reason="")


def _m_blank_reason(r):
    r["tables"][0]["cells"][0].update(value=None, reason="  ")


def _m_value_and_reason(r):
    r["tables"][0]["cells"][0]["reason"] = "x"


def _m_nan_option(r):
    r["options"] = {"conf": math.nan}


def _m_inf_detail(r):
    r["messages"] = [{"level": "info", "code": "x", "detail": {"v": [1.0, math.inf]}}]


def _m_nan_group(r):
    r["inputs"]["group"] = {"var": "g", "value": math.nan}


def _m_dup_cell(r):
    r["tables"][0]["cells"].append(copy.deepcopy(r["tables"][0]["cells"][0]))


def _m_dup_table(r):
    r["tables"].append(copy.deepcopy(r["tables"][0]))


def _m_p_ref(r):
    r["tables"][0]["cells"][1]["p_ref"] = "p_missing"


def _m_status_level_mismatch(r):
    r["verification"] = {"level": "unverified", "golden": [], "status": "verified", "basis": "x"}


def _m_verified_without_basis(r):
    r["verification"] = {"level": "verified", "golden": ["S1 X"], "status": "verified"}


def _m_unverified_without_reason(r):
    r["verification"] = {"level": "unverified", "golden": [], "status": "unverified"}


def _m_unverified_with_basis(r):
    r["verification"] = {"level": "unverified", "golden": [], "status": "unverified", "reason": "r",
                         "basis": "b"}


def _m_basis_without_status(r):
    r["verification"] = {"level": "unverified", "golden": [], "reason": "r"}


def _m_cell_mark_on_unverified(r):
    r["tables"][0]["cells"][0]["verification"] = {"status": "unverified", "reason": "r"}


def _m_table_mark_verified_status(r):
    _verified(r)
    r["tables"][0]["verification"] = {"status": "verified", "reason": "r"}


def _m_cell_mark_empty_reason(r):
    _verified(r)
    r["tables"][0]["cells"][0]["verification"] = {"status": "unverified", "reason": ""}


def _m_error_verified(r):
    _verified(r)
    r["status"] = "error"
    r["tables"] = []
    r["messages"] = [{"level": "error", "code": "boom", "detail": {}}]


def _m_environment_missing_key(r):
    r["engine"]["environment"] = {"python": "3.14", "numpy": "2", "scipy": "1"}


def _m_environment_not_str(r):
    r["engine"]["environment"] = {"python": 3.14, "numpy": "2", "scipy": "1", "platform": "Linux x86_64"}


REJECT_CASES = [
    # (a) status ok + error 메시지
    ("ok_with_error_message", _m_ok_with_error_message, "messages[0].level: status 가 ok"),
    # (b) status error + 수치가 있는 표 (이전부터: 표가 있으면 거부)
    ("error_with_numeric_tables", _m_error_numeric_tables, "tables: status 가 error"),
    # (c) null + 빈 reason, 수치 + reason
    ("empty_reason", _m_empty_reason, "tables[0].cells[0].reason: 비어 있을 수 없음"),
    ("blank_reason", _m_blank_reason, "tables[0].cells[0].reason: 비어 있을 수 없음"),
    ("value_and_reason", _m_value_and_reason, "tables[0].cells[0].reason: value 가 null"),
    # (d) 어디에 있든 유한하지 않은 수
    ("nan_option", _m_nan_option, "options.conf: NaN"),
    ("inf_detail", _m_inf_detail, "messages[0].detail.v[1]: 무한대"),
    ("nan_group_value", _m_nan_group, "inputs.group.value: NaN"),
    # (e) 셀 주소·표 id 중복
    ("duplicate_cell", _m_dup_cell, "tables[0].cells[3]: 셀 주소"),
    ("duplicate_table", _m_dup_table, "tables[1].id: 표 id 가 중복"),
    # (f) p_ref 가 없는 셀
    ("p_ref_unresolved", _m_p_ref, "tables[0].cells[1].p_ref: 같은 행에"),
    # verification 확장
    ("status_level_mismatch", _m_status_level_mismatch, "verification.status: level 과 같아야"),
    ("verified_without_basis", _m_verified_without_basis, "verification.basis: status 가 verified"),
    ("unverified_without_reason", _m_unverified_without_reason, "verification.reason: status 가"),
    ("unverified_with_basis", _m_unverified_with_basis, "verification.basis: status 가 unverified"),
    ("basis_without_status", _m_basis_without_status, "verification.reason: status 가 없으면"),
    ("cell_mark_on_unverified", _m_cell_mark_on_unverified, "tables[0].cells[0].verification: 결과의"),
    ("table_mark_verified_status", _m_table_mark_verified_status, "tables[0].verification.status:"),
    ("cell_mark_empty_reason", _m_cell_mark_empty_reason, "tables[0].cells[0].verification.reason:"),
    ("error_verified", _m_error_verified, "verification.level: status 가 error"),
    ("environment_missing_key", _m_environment_missing_key, "engine.environment.platform: 필수"),
    ("environment_not_str", _m_environment_not_str, "engine.environment.python: 문자열"),
]


@pytest.mark.parametrize(("mutate", "expected"), [pytest.param(m, e, id=n) for n, m, e in REJECT_CASES])
def test_rejected(mutate, expected):
    r = example()
    mutate(r)
    problems = validate(r)
    assert len(problems) == 1, problems
    assert problems[0].startswith(expected), problems


def test_accepted_extended_forms():
    r = example()
    _verified(r)
    r["engine"]["environment"] = environment()
    r["tables"][0]["verification"] = {"status": "unverified", "reason": "부트스트랩"}
    r["tables"][0]["cells"][0]["verification"] = {"status": "unverified", "reason": "각주"}
    assert validate(r) == []
    assert to_bytes(from_bytes(to_bytes(r))) == to_bytes(r)
    legacy = example()  # T-36 이전 형식 (status 없음) 도 유효
    assert validate(legacy) == []


# ---------------------------------------------------------------------------
# 빌더: verification, 표시, 환경
# ---------------------------------------------------------------------------


def _builder(analysis="descriptives") -> ResultBuilder:
    ctx = make_context(3)
    return ResultBuilder(analysis, ctx["engine"], ctx["inputs"])


def test_builder_marks_only_when_verified():
    b = _builder()
    b.add_cell("descriptives", ["x"], "mean", 1.0, "estimate")
    b.mark_unverified("descriptives", ["x"], "mean", "자료 조건")
    b.classify({})
    r = b.build()
    assert r["verification"]["status"] == "verified"
    assert r["tables"][0]["cells"][0]["verification"] == {"status": "unverified", "reason": "자료 조건"}

    b = _builder()
    b.add_cell("descriptives", ["x"], "mean", 1.0, "estimate")
    b.mark_unverified("descriptives", ["x"], "mean", "자료 조건")
    b.classify({"bogus": 1})
    r = b.build()
    assert r["verification"]["status"] == "unverified"
    assert "bogus=1 (골든: None)" in r["verification"]["reason"]
    assert "verification" not in r["tables"][0]["cells"][0]


def test_builder_fail_forces_unverified():
    b = _builder()
    b.classify({})
    b.fail("boom", {})
    r = b.build()
    assert r["verification"] == {"level": "unverified", "golden": [], "status": "unverified",
                                 "reason": "오류 결과 (status = error) 는 검증 대상이 아님"}


def test_legacy_set_verification_fills_status():
    b = _builder("toy")
    b.set_verification("verified", ["s1"])
    assert b.build()["verification"] == {"level": "verified", "golden": ["s1"], "status": "verified",
                                         "basis": "s1"}


def test_environment_recorded_but_not_hashed():
    sc = {"x": [1.0, 2.0, 4.0, 8.0], "y": [2.0, 1.0, 5.0, 3.0]}
    from statcore.descriptives import descriptives

    r = descriptives(make_context(4), sc)
    env = r["engine"]["environment"]
    assert set(env) == {"python", "numpy", "scipy", "platform"}
    assert env["numpy"] == np.__version__
    other = copy.deepcopy(r)
    other["engine"]["environment"] = {"python": "3.14.0", "numpy": "9.9", "scipy": "9.9",
                                      "platform": "Windows AMD64"}
    assert validate(other) == []
    assert to_bytes(other) != to_bytes(r)  # 저장 바이트에는 들어간다
    assert result_hash(other) == result_hash(r)  # 내용 해시에는 들어가지 않는다
    without = copy.deepcopy(r)
    del without["engine"]["environment"]
    assert result_hash(without) == result_hash(r)
    changed = copy.deepcopy(r)
    changed["engine"]["version"] = "0.0.0"
    assert result_hash(changed) != result_hash(r)  # engine 의 나머지는 해시된다


# ---------------------------------------------------------------------------
# SPSS 공차 안내
# ---------------------------------------------------------------------------


def test_singular_design_names_all_offending_variables_and_spss_behaviour():
    rng = np.random.default_rng(11)
    n = 40
    a, b = rng.normal(size=n), rng.normal(size=n)
    y = a + rng.normal(size=n)
    c = 2.0 * a - b  # a, b 의 선형결합
    d = a + b  # c 를 뺀 뒤에도 a, b 의 선형결합
    e = rng.normal(size=n)
    res = hierarchical_regression(make_context(n), y, "y", [{"a": a, "b": b}, {"c": c, "e": e, "d": d}])
    assert_valid_result(res)
    assert res["status"] == "error"
    msg = next(m for m in res["messages"] if m["level"] == "error")
    assert msg["code"] == "singular_design"
    assert msg["detail"]["variable"] == "c"
    assert msg["detail"]["variables"] == ["c", "d"]
    assert len(msg["detail"]["tolerances"]) == 2 and all(t < 1e-10 for t in msg["detail"]["tolerances"])
    assert msg["detail"]["spss_behavior"] == SPSS_SINGULAR_NOTE
    assert ".0001" in SPSS_SINGULAR_NOTE and "빼고" in SPSS_SINGULAR_NOTE
    # 상수 예측변수도 이름이 나온다
    res2 = hierarchical_regression(make_context(n), y, "y", [{"a": a, "k": [3.0] * n}])
    detail = next(m for m in res2["messages"] if m["level"] == "error")["detail"]
    assert detail["variables"] == ["k"] and detail["tolerances"] == [0.0]
