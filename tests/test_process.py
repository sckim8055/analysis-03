"""T-12·T-13·T-14 PROCESS 모형 엔진 (부트스트랩 제외) 테스트.

골든: golden/synthetic/s{1,2}/expected_process.json 의 모든 실행(S1 26개, S2 4개).
- 비부트스트랩 블록의 모든 토큰 + 부트스트랩 블록의 점추정 열(Effect/Index)·조절변수 값 열을
  PROCESS 식 4자리 표시 토큰으로 비교한다 (golden_data_process.compare_run).
- 검토자 승인 예외: LLCI/ULCI 는 넷째 자리 1 단위 차이 허용. 허용한 개수를 실행별로 고정해 둔다.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from golden_data_process import (
    BOOT_COLS,
    centered_from_notes,
    compare_run,
    parse_command,
    process_token,
    run_data,
    run_result,
    runs,
)
from golden_data_regression import process_fmt
from golden_runner import assert_valid_result
from statcore.context import make_context
from statcore.process import estimate, prepare, process_model
from statcore.regression import ols_fit
from statcore.result import get_cell

RUNS = [(s, r["index"]) for s in ("s1", "s2") for r in runs(s)]

# 실행별 비교 토큰 수 (부트스트랩 열 제외) — 비교 범위가 줄어들지 않았는지 확인
COMPARED = {
    ("s1", 1): 129, ("s1", 2): 158, ("s1", 3): 226, ("s1", 4): 214, ("s1", 5): 57, ("s1", 6): 36,
    ("s1", 7): 98, ("s1", 8): 74, ("s1", 9): 119, ("s1", 10): 97, ("s1", 11): 72, ("s1", 12): 91,
    ("s1", 13): 89, ("s1", 14): 132, ("s1", 15): 76, ("s1", 16): 109, ("s1", 17): 155,
    ("s1", 18): 188, ("s1", 19): 140, ("s1", 20): 96, ("s1", 21): 60, ("s1", 22): 112,
    ("s1", 23): 51, ("s1", 24): 80, ("s1", 25): 74, ("s1", 26): 57,
    ("s2", 1): 80, ("s2", 2): 36, ("s2", 3): 57, ("s2", 4): 86,
}

# LLCI/ULCI 넷째 자리 1 단위 차이 (승인 예외) 개수. n = 60 (S2) 에서만 나온다:
# S2 실행 1·4 의 ybv 식 상수 LLCI, S2 실행 3 의 W1 ULCI.
CI_PM1 = {("s2", 1): 1, ("s2", 3): 1, ("s2", 4): 1}

# 대응 규칙이 없는 비부트스트랩 블록: (세트, 실행, 구역, 제목, 순번) → 이유. 현재 없음.
EXCLUDED: dict[tuple, str] = {}


def _get(set_name: str, index: int):
    run = next(r for r in runs(set_name) if r["index"] == index)
    return run, run_result(set_name, run)


@pytest.fixture(scope="module")
def golden_results():
    return {key: _get(*key) for key in RUNS}


# ---------------------------------------------------------------------------
# 도우미
# ---------------------------------------------------------------------------


def test_process_token():
    assert process_token(0.02524) == ".0252"
    assert process_token(-0.06604) == "-.0660"
    assert process_token(3.96431) == "3.9643"
    assert process_token(316.0) == "316.0000"
    assert process_token(-0.00004) == ".0000"  # PROCESS 는 -.0000 대신 .0000
    assert process_token(-1e-12) == ".0000"
    assert process_token(-0.00006) == "-.0001"
    assert process_token(1.0, 3) == "1.000"
    assert process_token(0.0, 3) == ".000"
    for x in (0.1234, -2.5, 109.639, 0.00001):
        assert process_token(x) == process_fmt(x)


def test_parse_command_all_runs():
    for set_name, index in RUNS:
        run = next(r for r in runs(set_name) if r["index"] == index)
        kwargs = parse_command(run["command"])
        assert kwargs["model"] == run["model"]
        assert kwargs["y"] == run["info"]["Y"] and kwargs["x"] == run["info"]["X"]


def test_subgroup_runs_select_cases():
    data, group = run_data("s1", 25)
    assert group == {"var": "gender", "value": 1.0}
    assert data["gender"].shape[0] == next(r for r in runs("s1") if r["index"] == 25)["n"]
    assert np.all(data["gender"] == 1.0)


# ---------------------------------------------------------------------------
# 골든
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("key", RUNS, ids=[f"{s}_run{i}" for s, i in RUNS])
def test_golden_run(golden_results, key):
    run, res = golden_results[key]
    assert res["status"] == "ok", res["messages"]
    assert_valid_result(res)
    assert res["analysis"] == f"process.model{run['model']}"
    assert res["inputs"]["n"] == run["n"]
    stats = compare_run(res, run)

    # 모든 비부트스트랩 블록에 대응 규칙이 있어야 함 (없으면 EXCLUDED 에 이유)
    unmapped = {(key[0],) + u[:4]: u[4] for u in stats.unmapped}
    expected_excluded = {k: v for k, v in EXCLUDED.items() if k[:2] == key}
    assert set(unmapped) == set(expected_excluded), unmapped
    for (_s, _i, *_rest), _why in unmapped.items():
        block = next(b for b in run["blocks"] if (b["section"], b["heading"], b["occurrence"]) == tuple(_rest[:3]))
        assert block.get("bootstrap") is not True

    assert stats.mismatches == [], "\n".join(map(str, stats.mismatches))
    assert len(stats.ci_pm1) == CI_PM1.get(key, 0), stats.ci_pm1
    assert stats.exact + len(stats.ci_pm1) == stats.compared
    assert stats.compared == COMPARED[key]

    # 출력의 모든 토큰이 비교되었거나(=compared) 부트스트랩 열로 건너뛴 것
    total_tokens = sum(len(r["text"]) for b in run["blocks"] for r in b["rows"])
    boot_tokens = sum(
        1 for b in run["blocks"] for r in b["rows"] for c in b["header"] if c in BOOT_COLS
    )
    assert stats.boot_skipped == boot_tokens
    assert stats.compared + stats.boot_skipped == total_tokens


@pytest.mark.parametrize("key", RUNS, ids=[f"{s}_run{i}" for s, i in RUNS])
def test_golden_centered_variables(golden_results, key):
    run, res = golden_results[key]
    assert res["options"]["centered"] == centered_from_notes(run)


@pytest.mark.parametrize("key", RUNS, ids=[f"{s}_run{i}" for s, i in RUNS])
def test_golden_product_terms(golden_results, key):
    run, res = golden_results[key]
    ours = []
    for eq, terms in res["options"]["product_terms"].items():
        name = res["options"]["y"] if eq == "y" else res["options"]["m"][int(eq[1:]) - 1]
        for term, names in terms.items():
            ours.append({"section": f"OUTCOME VARIABLE: {name}", "term": term, "definition": " x ".join(names)})
    key_ = lambda d: (d["section"], d["term"])  # noqa: E731
    assert sorted(ours, key=key_) == sorted(run["product_terms"], key=key_)


@pytest.mark.parametrize("key", RUNS, ids=[f"{s}_run{i}" for s, i in RUNS])
def test_golden_moderator_values(golden_results, key):
    """조건부 효과 표의 첫 열(조절변수 값) = 우리 w_value/z_value (허용 오차 없음)."""
    run, res = golden_results[key]
    from golden_data_process import block_targets

    checked = 0
    for block in run["blocks"]:
        mods = [c for c in block["header"] if c in (res["options"]["w"], res["options"]["z"])]
        if not mods or block["heading"].startswith("Coding of categorical"):
            continue
        for i, table, row, colmap in block_targets(res, block):
            for col in mods:
                ours = get_cell(res, table, row, colmap[col])
                assert process_token(ours) == block["rows"][i]["text"][block["header"].index(col)]
                checked += 1
    if res["options"]["w"] is not None and any(
        b["heading"].startswith(("Conditional", "INDIRECT EFFECT")) and b["header"][0] == res["options"]["w"]
        for b in run["blocks"]
    ):
        assert checked > 0


def test_percentile_warning_and_moments(golden_results):
    _run, res = golden_results[("s1", 4)]  # 기본 백분위수
    assert any(m["code"] == "percentile_definition_unverified" for m in res["messages"])
    _run, res = golden_results[("s1", 3)]  # moments=1
    assert not any(m["code"] == "percentile_definition_unverified" for m in res["messages"])


# ---------------------------------------------------------------------------
# 입력 오류
# ---------------------------------------------------------------------------


def _toy(n=80, seed=7):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    w = rng.normal(size=n)
    zz = rng.normal(size=n)
    m1 = 0.5 * x + rng.normal(size=n)
    m2 = 0.3 * x + 0.4 * m1 + rng.normal(size=n)
    y = 0.3 * x + 0.4 * m1 + 0.2 * m2 + 0.2 * x * w + rng.normal(size=n)
    g = (rng.random(n) < 0.5).astype(float) + 1.0
    g3 = rng.integers(1, 4, size=n).astype(float)
    c1 = rng.normal(size=n)
    return {"x": x, "w": w, "z": zz, "m1": m1, "m2": m2, "y": y, "g": g, "g3": g3, "c1": c1}


def _err(res) -> str:
    assert_valid_result(res)
    assert res["status"] == "error"
    return res["messages"][-1]["code"]


@pytest.mark.parametrize(
    "kwargs, code",
    [
        (dict(model=9, y="y", x="x", m=["m1"], w="w"), "unsupported_model"),
        (dict(model=True, y="y", x="x", w="w"), "unsupported_model"),
        (dict(model=1, y="y", x="x", w="w", z="z"), "unexpected_role"),
        (dict(model=7, y="y", x="x", m=["m1"], w="w", z="z"), "unexpected_role"),
        (dict(model=7, y="y", x="x", m=["m1"]), "missing_role"),
        (dict(model=2, y="y", x="x", w="w"), "missing_role"),
        (dict(model=4, y="y", x="x"), "missing_role"),
        (dict(model=1, y="y", x=None, w="w"), "missing_role"),
        (dict(model=1, y="y", x="x", m=["m1"], w="w"), "unexpected_role"),
        (dict(model=4, y="y", x="x", m=["m1"], w="w"), "unexpected_role"),
        (dict(model=6, y="y", x="x", m=["m1"]), "wrong_mediator_count"),
        (dict(model=7, y="y", x="x", m=["m1", "m2"], w="w"), "wrong_mediator_count"),
        (dict(model=92, y="y", x="x", m=["m1"], w="w"), "wrong_mediator_count"),
        (dict(model=1, y="y", x="x", w="x"), "duplicate_role"),
        (dict(model=4, y="y", x="x", m=["m1"], cov=["m1"]), "duplicate_role"),
        (dict(model=1, y="y", x="x", w="nope"), "missing_variable"),
        (dict(model=1, y="y", x="x", w="w", center=3), "invalid_option"),
        (dict(model=1, y="y", x="x", w="w", conf=100), "invalid_option"),
        (dict(model=1, y="y", x="x", w="w", moments=2), "invalid_option"),
        (dict(model=1, y="y", x="x", w="w", total=1), "unsupported_option"),
        (dict(model=7, y="y", x="x", m=["m1"], w="w", jn=1), "unsupported_option"),
        (dict(model=6, y="y", x="x", m=["m1", "m2"], normal=1), "unsupported_option"),
        (dict(model=3, y="y", x="x", w="g3", z="z", mcw=1), "unsupported_option"),
        (dict(model=1, y="y", x="x", w="w", mcw=2), "invalid_option"),
        (dict(model=4, y="y", x="x", m=["m1"], cov=["c1", "dup"]), "singular_design"),
        (dict(model=7, y="y", x="x", m=["m1"], w="const"), "zero_variance"),
        (dict(model=1, y="y", x="x", w="constant"), "invalid_name"),
        (dict(model=1, y="y", x="x", w="w", cov=["Int_1"]), "invalid_name"),
    ],
)
def test_input_errors(kwargs, code):
    data = _toy()
    data["dup"] = 2.0 * data["c1"] + 1.0
    data["const"] = np.full(80, 3.0)
    data["constant"] = data["w"]
    data["Int_1"] = data["c1"]
    assert _err(process_model(make_context(80), data, **kwargs)) == code


def test_nan_and_small_n():
    data = _toy()
    data["w"][3] = np.nan
    assert _err(process_model(make_context(80), data, model=1, y="y", x="x", w="w")) == "missing_values"
    small = {k: v[:4] for k, v in _toy().items()}
    assert _err(process_model(make_context(4), small, model=1, y="y", x="x", w="w")) == "too_few_cases"
    assert _err(process_model(make_context(81), _toy(), model=1, y="y", x="x", w="w")) == "n_mismatch"


def test_perfect_fit():
    data = _toy()
    data["y"] = 1.0 + 2.0 * data["x"] - data["w"]
    assert _err(process_model(make_context(80), data, model=1, y="y", x="x", w="w")) == "perfect_fit"


def test_model7_constant_w_rejected():
    data = _toy()
    data["w"] = np.ones(80)
    res = process_model(make_context(80), data, model=7, y="y", x="x", m=["m1"], w="w")
    assert _err(res) == "zero_variance"
    assert res["messages"][-1]["detail"]["role"] == "W"


# ---------------------------------------------------------------------------
# 성질
# ---------------------------------------------------------------------------


def _ok(res):
    assert_valid_result(res)
    assert res["status"] == "ok", res["messages"]
    return res


def _close(a, b, tol=1e-9):
    return math.isclose(a, b, rel_tol=tol, abs_tol=1e-12)


@pytest.mark.parametrize(
    "kwargs, eq, term, table, head",
    [
        (dict(model=1, y="y", x="x", w="w"), "y", "Int_1", "conditional_x_on_y", []),
        (dict(model=3, y="y", x="x", w="w", z="z"), "y", "Int_4", "conditional_x_on_y", []),
        (dict(model=59, y="y", x="x", m=["m1"], w="w", cov=["c1"]), "y", "Int_2", "conditional_m_on_y", ["m1"]),
        (dict(model=92, y="y", x="x", m=["m1", "m2"], w="w"), "y", "Int_3", "conditional_direct", []),
    ],
)
def test_centering_invariance(kwargs, eq, term, table, head):
    data = _toy()
    base = _ok(process_model(make_context(80), data, moments=1, **kwargs))
    cen = _ok(process_model(make_context(80), data, moments=1, center=1, **kwargs))
    assert cen["options"]["centered"] and not base["options"]["centered"]
    for col in ("coeff", "se", "t", "p"):
        assert _close(get_cell(base, f"eq_{eq}_coefficients", [term], col),
                      get_cell(cen, f"eq_{eq}_coefficients", [term], col))
    for col in ("r2", "f", "mse"):
        assert _close(get_cell(base, f"eq_{eq}_summary", ["model"], col),
                      get_cell(cen, f"eq_{eq}_summary", ["model"], col))
    inter = next(t for t in base["tables"] if t["id"] == f"eq_{eq}_interactions")
    for cell in inter["cells"]:
        assert _close(cell["value"], get_cell(cen, inter["id"], cell["row"], cell["col"]))
    # 같은 행 이름(mean ± SD) = 중심화 전후 같은 위치의 조절변수 값
    cond = next(t for t in base["tables"] if t["id"] == table)
    n_cells = 0
    for cell in cond["cells"]:
        if cell["row"][: len(head)] != head:
            continue
        other = get_cell(cen, table, cell["row"], cell["col"])
        if cell["col"] in ("w_value", "z_value"):
            mean = float(np.mean(data[kwargs[cell["col"][0]]]))
            assert _close(cell["value"] - mean, other) or _close(cell["value"], other)
        else:
            assert _close(cell["value"], other)
            n_cells += 1
    assert n_cells > 0


@pytest.mark.parametrize("meds, cov", [(["m1"], []), (["m1"], ["c1"]), (["m1", "m2"], ["c1"])])
def test_model4_total_equals_direct_plus_indirect(meds, cov):
    res = _ok(process_model(make_context(80), _toy(), model=4, y="y", x="x", m=meds, cov=cov, total=1))
    tot = get_cell(res, "effects", ["total"], "effect")
    direct = get_cell(res, "effects", ["direct"], "effect")
    ind = get_cell(res, "indirect", ["total"] if len(meds) > 1 else ["ind1"], "effect")
    assert _close(tot, direct + ind, 1e-12)


def test_model4_cov_equals_manual_ols():
    d = _toy()
    res = _ok(process_model(make_context(80), d, model=4, y="y", x="x", m=["m1", "m2"], cov=["c1"]))
    checks = [
        ("eq_m1", d["m1"], ["x", "c1"]),
        ("eq_m2", d["m2"], ["x", "c1"]),
        ("eq_y", d["y"], ["x", "m1", "m2", "c1"]),
    ]
    for prefix, yv, names in checks:
        fit = ols_fit(yv, [d[nm] for nm in names], names)
        for j, term in enumerate(["constant"] + names):
            assert _close(get_cell(res, f"{prefix}_coefficients", [term], "coeff"), float(fit.coef[j]), 1e-12)
            assert _close(get_cell(res, f"{prefix}_coefficients", [term], "se"), float(fit.se[j]), 1e-12)
        assert _close(get_cell(res, f"{prefix}_summary", ["model"], "r2"), fit.r2, 1e-12)
    assert res["equations"] == ["m1 ~ x + c1", "m2 ~ x + c1", "y ~ x + m1 + m2 + c1"]


def test_model4_contrast_and_normal():
    res = _ok(process_model(make_context(80), _toy(), model=4, y="y", x="x", m=["m1", "m2"], contrast=1, normal=1))
    i1 = get_cell(res, "indirect", ["ind1"], "effect")
    i2 = get_cell(res, "indirect", ["ind2"], "effect")
    assert _close(get_cell(res, "contrasts", ["c1"], "effect"), i1 - i2, 1e-12)
    assert res["options"]["contrasts"] == {"c1": ["ind1", "ind2"]}
    assert _close(get_cell(res, "normal_theory", ["ind2"], "effect"), i2, 1e-12)
    one = _ok(process_model(make_context(80), _toy(), model=4, y="y", x="x", m=["m1"], contrast=1))
    assert any(m["code"] == "contrast_not_applicable" for m in one["messages"])


def test_jn_not_applicable_for_dichotomous_w():
    res = _ok(process_model(make_context(80), _toy(), model=1, y="y", x="x", w="g", jn=1))
    assert any(m["code"] == "jn_not_applicable" for m in res["messages"])
    assert not any(t["id"].startswith("jn_") for t in res["tables"])


def test_dichotomous_index_equals_difference():
    res = _ok(process_model(make_context(80), _toy(), model=58, y="y", x="x", m=["m1"], w="g"))
    hi = get_cell(res, "indirect", ["ind1", "w=2"], "effect")
    lo = get_cell(res, "indirect", ["ind1", "w=1"], "effect")
    assert _close(get_cell(res, "index_modmed", ["ind1"], "index"), hi - lo, 1e-12)
    cont = _ok(process_model(make_context(80), _toy(), model=58, y="y", x="x", m=["m1"], w="w"))
    assert not any(t["id"] == "index_modmed" for t in cont["tables"])  # 비선형: 지수 없음


def test_estimate_matches_engine_and_resamples():
    d = _toy()
    kw = dict(center=1, mcw=0, moments=1, total=0)
    roles = {"Y": "y", "X": "x", "M1": "m1", "M2": "m2", "W": "w"}
    matrix, spec, centered = prepare(92, roles, d, ("c1",), **kw)
    assert centered == ["w", "m1", "m2", "x"]
    est = estimate(matrix, spec)
    res = _ok(process_model(make_context(80), d, model=92, y="y", x="x", m=["m1", "m2"], w="w", cov=["c1"], center=1, moments=1))
    for key, value in est["indirect"].items():
        assert _close(get_cell(res, "indirect", list(key), "effect"), value, 1e-10)
    rng = np.random.default_rng(1)
    boot = estimate(matrix[rng.integers(0, 80, 80)], spec)
    assert set(boot["indirect"]) == set(est["indirect"])
    assert all(math.isfinite(v) for v in boot["indirect"].values())


def test_deterministic():
    a = process_model(make_context(80), _toy(), model=8, y="y", x="x", m=["m1"], w="g3", mcw=1)
    b = process_model(make_context(80), _toy(), model=8, y="y", x="x", m=["m1"], w="g3", mcw=1)
    assert a == b
    _ok(a)
    assert a["options"]["centered"] == []
    assert get_cell(a, "w_coding", ["g=3"], "W2") == 1.0
