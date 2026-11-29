"""T-09 탐색적 요인분석(주성분 + 베리맥스), T-28 Harman 단일요인 검정 테스트.

SPSS 22 FACTOR 골든 대조 (S1 7개, S2 3개 실행), 성질 (고정 시드), 오류.
"""

from __future__ import annotations

import numpy as np
import pytest

from golden_data_factor import FACTOR_RUNS, factor_items, item_data
from golden_runner import (
    assert_golden,
    assert_valid_result,
    load_expected,
    uncovered_expected,
)
from statcore.context import make_context
from statcore.factor import efa, harman_single_factor
from statcore.result import get_cell

# ---------------------------------------------------------------------------
# 골든 대조
# ---------------------------------------------------------------------------

KMO_ROW = "Kaiser-Meyer-Olkin 표본 적합도."
BARTLETT = "Bartlett의 단위행렬 검정"
VARIANCE_GROUPS = {
    "initial": "초기 고유값",
    "extraction": "추출 제곱합 로딩",
    "rotation": "회전 제곱합 로딩",
}
VARIANCE_COLS = {
    "total": "총계",
    "percent": "분산의 %",
    "cumulative_percent": "누적률(%)",
}
COMPONENT = "구성요소"

# 실행별 비교 셀 수: KMO·Bartlett 4 + 공통성 2p + 총 분산 3p + 3k (+ 회전 3k)
#   + 성분 행렬 pk (+ 회전 성분 행렬 pk + 변환 행렬 k²)
FACTOR_COMPARED = {
    "s1": [501, 152, 152, 119, 187, 641, 37],
    "s2": [55, 92, 152],
}

# 기대 JSON 에 있는 FACTOR 표 (subtype 이름) 전체. 아래 테스트가 이 목록 밖의 표가 없음을 확인한다.
FACTOR_SUBTYPES = (
    "kmo_and_bartlett_test",
    "communalities",
    "total_variance_explained",
    "factor_matrix",
    "rotated_factor_matrix",
    "factor_transformation_matrix",
)
# 대조하지 않는 표: 요인이 1개인 실행 (S1 A7, S2 #1).
# - 회전 성분 행렬: SPSS 가 '성분이 하나만 추출되었습니다. 해를 회전할 수 없습니다.' 만 출력하고
#   수치 셀이 없다 (기대 표 cells = []). 엔진도 회전 표를 만들지 않는다 (single_factor_no_rotation).
# - 성분 변환 행렬: SPSS 가 표 자체를 출력하지 않는다 (기대 JSON 에 표가 없음).
SINGLE_FACTOR_ABSENT = ("factor_transformation_matrix",)


def _prefix(index: int) -> str:
    return f"factor_analysis#{index}"


def _factor_mapping(index: int, names: list[str], p: int, k: int) -> list:
    pre = _prefix(index)
    kmo = f"{pre}/kmo_and_bartlett_test#1"
    mapping = [
        (("kmo_bartlett", ["kmo"], "kmo"), (kmo, [KMO_ROW], [])),
        (("kmo_bartlett", ["bartlett"], "chi_square"), (kmo, [BARTLETT, "근사 카이제곱"], [])),
        (("kmo_bartlett", ["bartlett"], "df"), (kmo, [BARTLETT, "df"], [])),
        (("kmo_bartlett", ["bartlett"], "p"), (kmo, [BARTLETT, "유의수준"], [])),
    ]
    comm = f"{pre}/communalities#1"
    for name in names:
        mapping.append((("communalities", [name], "initial"), (comm, [name], ["초기"])))
        mapping.append((("communalities", [name], "extraction"), (comm, [name], ["추출"])))
    tv = f"{pre}/total_variance_explained#1"
    for group, exp_group in VARIANCE_GROUPS.items():
        if group == "rotation" and k == 1:
            continue
        rows = p if group == "initial" else k
        for c in range(1, rows + 1):
            for col, exp_col in VARIANCE_COLS.items():
                mapping.append(
                    (("total_variance", [str(c)], f"{group}_{col}"), (tv, [str(c)], [exp_group, exp_col]))
                )
    fm = f"{pre}/factor_matrix#1"
    for name in names:
        for f in range(1, k + 1):
            mapping.append((("component_matrix", [name], str(f)), (fm, [name], [COMPONENT, str(f)])))
    if k > 1:
        rm = f"{pre}/rotated_factor_matrix#1"
        for name in names:
            for f in range(1, k + 1):
                mapping.append(
                    (("rotated_component_matrix", [name], str(f)), (rm, [name], [COMPONENT, str(f)]))
                )
        tm = f"{pre}/factor_transformation_matrix#1"
        for a in range(1, k + 1):
            for b in range(1, k + 1):
                mapping.append((("transformation_matrix", [str(a)], str(b)), (tm, [str(a)], [str(b)])))
    return mapping


def _row_order(expected: dict, table_id: str) -> list[str]:
    table = next(t for t in expected["tables"] if t["id"] == table_id)
    order: list[str] = []
    for cell in table["cells"]:
        if cell["row"][0] not in order:
            order.append(cell["row"][0])
    return order


def _sort_order(result: dict, names) -> list[str]:
    return sorted(names, key=lambda name: get_cell(result, "sort_order", [name], "position"))


def _run(set_name: str, index: int) -> tuple[dict, list[str], int]:
    items, kwargs, k = factor_items(set_name, index)
    n = len(next(iter(items.values())))
    return efa(make_context(n), items, **kwargs), list(items), k


def _cases(set_name):
    return [(set_name, i) for i in range(1, len(FACTOR_RUNS[set_name]) + 1)]


ALL_CASES = _cases("s1") + _cases("s2")


@pytest.mark.parametrize("set_name, index", ALL_CASES)
def test_efa_golden(set_name, index):
    expected = load_expected(set_name)
    result, names, k = _run(set_name, index)
    assert_valid_result(result)
    assert result["status"] == "ok", result["messages"]
    p = len(names)
    mapping = _factor_mapping(index, names, p, k)
    assert_golden(result, mapping, expected)

    pre = _prefix(index)
    present = {
        t["id"].split("/")[1].removesuffix("#1")
        for t in expected["tables"]
        if t["id"].startswith(pre + "/")
    }
    targeted = [s for s in FACTOR_SUBTYPES if s in present]
    if k == 1:
        assert present == set(FACTOR_SUBTYPES) - set(SINGLE_FACTOR_ABSENT)
    else:
        assert present == set(FACTOR_SUBTYPES)
    tables = [f"{pre}/{s}#1" for s in targeted]
    assert uncovered_expected(expected, tables, mapping) == []
    assert len(mapping) == FACTOR_COMPARED[set_name][index - 1]

    # /FORMAT SORT: 회전 성분 행렬(요인 1개이면 성분 행렬)의 기대 행 순서와 같아야 한다.
    if k > 1:
        exp_order = _row_order(expected, f"{pre}/rotated_factor_matrix#1")
        assert "single_factor_no_rotation" not in [m["code"] for m in result["messages"]]
        sweeps = get_cell(result, "rotation", ["varimax"], "sweeps")
        assert get_cell(result, "rotation", ["varimax"], "iterations_reported") == sweeps + 1
    else:
        exp_order = _row_order(expected, f"{pre}/factor_matrix#1")
        assert [m["code"] for m in result["messages"]] == ["single_factor_no_rotation"]
        ids = {t["id"] for t in result["tables"]}
        assert not ids & {"rotated_component_matrix", "transformation_matrix", "rotation"}
    assert _sort_order(result, names) == exp_order
    # 기대 JSON 에는 'n 반복계산에서 회전이 수렴되었습니다' 각주 본문이 없다
    # (각주 표시 'a' 만 title_footnotes 에 있음). 그래서 iterations_reported 는 골든 대조하지 않는다.


@pytest.mark.parametrize("set_name, index", ALL_CASES)
def test_harman_equals_first_total_variance_row(set_name, index):
    items, _kwargs, _k = factor_items(set_name, index)
    n = len(next(iter(items.values())))
    ef = efa(make_context(n), items)
    ha = harman_single_factor(make_context(n), items)
    assert_valid_result(ha)
    assert ha["status"] == "ok"
    row = ["first_factor"]
    assert get_cell(ha, "harman", row, "eigenvalue") == get_cell(
        ef, "total_variance", ["1"], "initial_total"
    )
    assert get_cell(ha, "harman", row, "percent_of_variance") == get_cell(
        ef, "total_variance", ["1"], "initial_percent"
    )
    above = sum(
        1
        for c in range(1, len(items) + 1)
        if get_cell(ef, "total_variance", [str(c)], "initial_total") > 1.0
    )
    assert get_cell(ha, "harman", row, "n_eigenvalue_above_1") == above
    pct = get_cell(ha, "harman", row, "percent_of_variance")
    assert get_cell(ha, "harman", row, "threshold") == 50.0
    assert get_cell(ha, "harman", row, "below_threshold") == (1 if pct < 50.0 else 0)


def test_harman_golden_value_s1_a2():
    # S1 A2 (독립변수 11문항) 첫 성분: 설명된 총 분산 1행 (초기 고유값)
    expected = load_expected("s1")
    items, _kwargs, _k = factor_items("s1", 2)
    ha = harman_single_factor(make_context(320), items)
    tv = "factor_analysis#2/total_variance_explained#1"
    mapping = [
        (("harman", ["first_factor"], "eigenvalue"), (tv, ["1"], ["초기 고유값", "총계"])),
        (("harman", ["first_factor"], "percent_of_variance"), (tv, ["1"], ["초기 고유값", "분산의 %"])),
    ]
    assert_golden(ha, mapping, expected)
    assert get_cell(ha, "harman", ["first_factor"], "below_threshold") == 1


def test_reverse_parameter_equals_caller_reversed():
    data = item_data("s1")
    pre = {name: data[name] for name in FACTOR_RUNS["s1"][1][0]}  # xa3r = 8 − xa3
    rawi = dict(pre)
    rawi["xa3r"] = data["xa3"].copy()
    a = efa(make_context(320), pre)
    b = efa(make_context(320), rawi, reverse=["xa3r"], scale_min=1, scale_max=7)
    assert a["tables"] == b["tables"]
    assert b["options"]["reverse"] == ["xa3r"]
    np.testing.assert_array_equal(rawi["xa3r"], data["xa3"])
    h = harman_single_factor(make_context(320), rawi, reverse=["xa3r"], scale_min=1, scale_max=7)
    assert get_cell(h, "harman", ["first_factor"], "eigenvalue") == get_cell(
        a, "total_variance", ["1"], "initial_total"
    )


def test_raw_reverse_item_negative_loading_sign():
    # S1 A3: 역문항 원값 xa3 는 비회전 1성분 적재값이 음수 (부호 유지)
    result, _names, _k = _run("s1", 3)
    assert get_cell(result, "component_matrix", ["xa3"], "1") < 0


# ---------------------------------------------------------------------------
# 성질 (무작위 자료, 고정 시드)
# ---------------------------------------------------------------------------

SEED = 20261129


def _matrix(result: dict, table: str, names, k: int) -> np.ndarray:
    return np.array([[get_cell(result, table, [nm], str(f + 1)) for f in range(k)] for nm in names])


def _random_items(rng, n: int, p: int, k: int) -> dict:
    z = rng.normal(size=(n, k))
    w = rng.uniform(-1, 1.5, size=(k, p))
    x = z @ w + rng.normal(size=(n, p))
    return {f"v{j}": x[:, j] for j in range(p)}


def _random_cases():
    rng = np.random.default_rng(SEED)
    cases = []
    for _ in range(12):
        n = int(rng.integers(60, 300))
        p = int(rng.integers(4, 12))
        k = int(rng.integers(2, min(p, 5) + 1))
        cases.append((n, p, k, _random_items(rng, n, p, k)))
    return cases


RANDOM_CASES = _random_cases()


def test_rotation_properties_random():
    checked = 0
    for n, _p, k, items in RANDOM_CASES:
        res = efa(make_context(n), items, n_factors=k, max_iter=200)
        assert_valid_result(res)
        assert res["status"] == "ok", res["messages"]
        names = list(items)
        lo = _matrix(res, "component_matrix", names, k)
        ro = _matrix(res, "rotated_component_matrix", names, k)
        t = np.array(
            [[get_cell(res, "transformation_matrix", [str(a + 1)], str(b + 1)) for b in range(k)] for a in range(k)]
        )
        # 공통성은 회전으로 변하지 않는다
        comm = np.array([get_cell(res, "communalities", [nm], "extraction") for nm in names])
        np.testing.assert_allclose(np.sum(ro**2, axis=1), comm, rtol=1e-12, atol=1e-13)
        np.testing.assert_allclose(np.sum(lo**2, axis=1), comm, rtol=1e-12, atol=1e-13)
        # Σ 회전 제곱합 = Σ 추출 제곱합
        rot_ss = [get_cell(res, "total_variance", [str(f + 1)], "rotation_total") for f in range(k)]
        ext_ss = [get_cell(res, "total_variance", [str(f + 1)], "extraction_total") for f in range(k)]
        assert sum(rot_ss) == pytest.approx(sum(ext_ss), rel=1e-12)
        assert rot_ss == sorted(rot_ss, reverse=True)
        # 회전 = 비회전·T, T 는 직교
        np.testing.assert_allclose(lo @ t, ro, atol=1e-12)
        np.testing.assert_allclose(t.T @ t, np.eye(k), atol=1e-12)
        # 부호 규칙: 열 합 양수
        assert np.all(lo.sum(axis=0) > 0)
        assert np.all(ro.sum(axis=0) > 0)
        checked += 1
    assert checked == len(RANDOM_CASES)


def test_permuting_items_permutes_rows_only():
    rng = np.random.default_rng(SEED + 1)
    for n, p, k, items in RANDOM_CASES:
        names = list(items)
        perm = [names[i] for i in rng.permutation(p)]
        a = efa(make_context(n), items, n_factors=k, max_iter=200)
        b = efa(make_context(n), {nm: items[nm] for nm in perm}, n_factors=k, max_iter=200)
        for table in ("component_matrix", "rotated_component_matrix"):
            np.testing.assert_allclose(
                _matrix(a, table, names, k), _matrix(b, table, names, k), rtol=0, atol=1e-10
            )
        for nm in names:
            assert get_cell(a, "communalities", [nm], "extraction") == pytest.approx(
                get_cell(b, "communalities", [nm], "extraction"), abs=1e-10
            )
        assert _sort_order(a, names) == _sort_order(b, names)


def test_deterministic():
    items, kwargs, _k = factor_items("s1", 1)
    a = efa(make_context(320), items, **kwargs)
    b = efa(make_context(320), items, **kwargs)
    assert a == b


# ---------------------------------------------------------------------------
# 오류
# ---------------------------------------------------------------------------


def _error_code(result: dict) -> str:
    assert_valid_result(result)
    assert result["status"] == "error"
    assert result["tables"] == []
    return [m for m in result["messages"] if m["level"] == "error"][0]["code"]


def _base_items():
    rng = np.random.default_rng(SEED)
    return _random_items(rng, 50, 5, 2)


def test_error_missing_values():
    items = _base_items()
    items["v0"] = items["v0"].copy()
    items["v0"][3] = np.nan
    assert _error_code(efa(make_context(50), items)) == "missing_values"
    assert _error_code(harman_single_factor(make_context(50), items)) == "missing_values"


def test_error_length_mismatch():
    items = _base_items()
    items["v1"] = items["v1"][:-1]
    assert _error_code(efa(make_context(50), items)) == "length_mismatch"


def test_error_too_few_items():
    items = _base_items()
    assert _error_code(efa(make_context(50), {"v0": items["v0"]})) == "too_few_items"
    assert _error_code(efa(make_context(50), {})) == "too_few_variables"


def test_error_n_not_greater_than_p():
    rng = np.random.default_rng(SEED)
    items = {f"v{j}": rng.normal(size=5) for j in range(5)}
    res = efa(make_context(5), items)
    assert _error_code(res) == "too_few_cases"
    assert res["messages"][0]["detail"] == {"n": 5, "p": 5, "min_n": 6}


def test_error_zero_variance_names_item():
    items = _base_items()
    items["v2"] = np.full(50, 3.0)
    res = efa(make_context(50), items)
    assert _error_code(res) == "zero_variance"
    assert res["messages"][0]["detail"]["item"] == "v2"


def test_error_singular_correlation():
    items = _base_items()
    items["v4"] = items["v0"] + items["v1"]  # 선형 종속
    assert _error_code(efa(make_context(50), items)) == "singular_correlation"
    assert _error_code(harman_single_factor(make_context(50), items)) == "singular_correlation"


@pytest.mark.parametrize("k", [0, -1, 6, 2.0, True])
def test_error_invalid_n_factors(k):
    assert _error_code(efa(make_context(50), _base_items(), n_factors=k)) == "invalid_n_factors"


def test_error_no_eigenvalue_above_threshold():
    res = efa(make_context(50), _base_items(), min_eigenvalue=100.0)
    assert _error_code(res) == "no_factors_extracted"


def test_error_rotation_not_converged():
    # S1 A2 는 sweep 4회에 수렴 → max_iter=1 이면 수렴하지 않음
    items, kwargs, _k = factor_items("s1", 2)
    res = efa(make_context(320), items, max_iter=1, **kwargs)
    assert _error_code(res) == "rotation_not_converged"
    levels = [(m["level"], m["code"]) for m in res["messages"]]
    assert ("warning", "rotation_not_converged") in levels


def test_error_options():
    items = _base_items()
    assert _error_code(efa(make_context(50), items, rotation="promax")) == "unsupported_rotation"
    assert _error_code(efa(make_context(50), items, max_iter=0)) == "invalid_max_iter"
    assert _error_code(efa(make_context(50), items, min_eigenvalue=float("nan"))) == "invalid_min_eigenvalue"
    assert _error_code(efa(make_context(50), items, reverse=["zz"])) == "unknown_reverse_item"
    assert _error_code(harman_single_factor(make_context(50), items, threshold=0)) == "invalid_threshold"


def test_error_reverse_out_of_range():
    items = {"a": np.array([1.0, 2, 3, 9, 4, 5]), "b": np.array([2.0, 1, 4, 3, 5, 5]), "c": np.array([5.0, 4, 1, 2, 2, 3])}
    res = efa(make_context(6), items, reverse=["a"], scale_min=1, scale_max=7)
    assert _error_code(res) == "out_of_range"
