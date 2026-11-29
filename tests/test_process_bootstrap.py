"""T-15 PROCESS 부트스트랩 테스트.

골든: expected_process.json 의 부트스트랩 블록(S1 18개 실행, S2 2개 실행)의 BootSE, BootLLCI, BootULCI.
PROCESS 는 다른 난수 생성기를 쓰므로 같은 값이 나올 수 없다. 검토자가 정한 몬테카를로 한계로 비교한다:
    |우리 BootSE − PROCESS| ≤ 0.08·SE_P + 0.00006,  |우리 LLCI(ULCI) − PROCESS| ≤ 0.25·SE_P + 0.00006
(seed = 20261129, boot = 명령의 값 5000). 한계를 넘는 행은 넓히지 않고 보고한다.
비율(차이/한계)의 실행별 최댓값은 ``-s`` 로 실행하면 출력된다.
"""

from __future__ import annotations

import sys
import time

import numpy as np
import pytest

from golden_data_process import (
    BOOT_COLMAP,
    boot_targets,
    parse_boot,
    parse_command,
    run_data,
    runs,
)
from golden_runner import assert_valid_result
from statcore.context import make_context
from statcore.process import bootstrap as pb
from statcore.process import derive_seed, estimate, prepare, process_model
from statcore.result import get_cell
from statcore.serialize import result_hash, to_bytes
from test_process import _toy

GOLDEN_SEED = 20261129
SE_REL, CI_REL, ABS = 0.08, 0.25, 0.00006
BOOT_TABLES = ("indirect_boot", "index_modmed_boot", "contrasts_boot", "standardized_boot")
POINT_TABLE = {"indirect_boot": "indirect", "index_modmed_boot": "index_modmed",
               "contrasts_boot": "contrasts", "standardized_boot": "standardized"}

BOOT_RUNS = [
    (s, r["index"]) for s in ("s1", "s2") for r in runs(s) if any(b.get("bootstrap") for b in r["blocks"])
]
# 실행별 부트스트랩 비교 토큰 수 (BootSE·LLCI·ULCI) — 비교 범위가 줄지 않았는지 확인
BOOT_TOKENS = {
    ("s1", 1): 6, ("s1", 2): 12, ("s1", 7): 12, ("s1", 8): 12, ("s1", 9): 12, ("s1", 10): 9,
    ("s1", 11): 9, ("s1", 12): 9, ("s1", 13): 9, ("s1", 14): 9, ("s1", 15): 3, ("s1", 16): 21,
    ("s1", 17): 27, ("s1", 18): 27, ("s1", 19): 15, ("s1", 20): 15, ("s1", 23): 3, ("s1", 25): 12,
    ("s2", 1): 3, ("s2", 4): 9,
}

# 부트스트랩이 없는 결과의 해시 (T-15 이전 main 의 코드로 계산해 고정) — boot=0 이면 바이트가 같아야 함
BOOT0_HASHES = {
    "toy_model4": "sha256:f43aedf77d898e7e9c19694aec51ada2ac5101cd1820b124bba0107f15e27acb",
    "toy_model92": "sha256:6273e84c8a06d536bc7afff73834ba717d75bdd9d543e5790e67d9f39e8e8081",
    "s1_run1": "sha256:f8f09b4da46bbd45dc0663f2f02262024bd20fab76885e38b26f38c4850cfb33",
    "s1_run18": "sha256:dfc61025c7ef25a52e7b74ff590cdcb2ac7b4fc5d961cee5ac7fd2fce70e1e30",
}


def _run(set_name: str, index: int) -> dict:
    return next(r for r in runs(set_name) if r["index"] == index)


def _golden_call(set_name: str, index: int, seed: int | None = GOLDEN_SEED, **extra) -> dict:
    run = _run(set_name, index)
    kwargs = parse_command(run["command"])
    boot, _process_seed = parse_boot(run["command"])
    data, group = run_data(set_name, index)
    n = next(iter(data.values())).shape[0]
    kw = {**kwargs, **extra}
    if seed is not None:
        kw.update(boot=boot, seed=seed)
    return process_model(make_context(n, group=group), data, **kw)


def _ok(res: dict) -> dict:
    assert_valid_result(res)
    assert res["status"] == "ok", res["messages"]
    return res


def _err(res: dict) -> str:
    assert_valid_result(res)
    assert res["status"] == "error"
    return res["messages"][-1]["code"]


def _codes(res: dict) -> list[str]:
    return [m["code"] for m in res["messages"]]


def _boot_rows(res: dict) -> dict[tuple, dict[str, float]]:
    out: dict[tuple, dict[str, float]] = {}
    for t in res["tables"]:
        if t["id"] in BOOT_TABLES:
            for c in t["cells"]:
                out.setdefault((t["id"], tuple(c["row"])), {})[c["col"]] = c["value"]
    return out


# ---------------------------------------------------------------------------
# 골든 (몬테카를로 한계)
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def golden_boot():
    return {key: (_run(*key), _golden_call(*key)) for key in BOOT_RUNS}


def _golden_rows(res: dict, run: dict) -> list[tuple]:
    """(블록 제목, 행 번호, 우리 표, 우리 행, 열 이름, 우리 값, PROCESS 값, 행의 PROCESS BootSE)."""
    out = []
    for block in run["blocks"]:
        if not block.get("bootstrap"):
            continue
        for i, table, row, colmap in boot_targets(res, block):
            values = block["rows"][i]["values"]
            se_p = values[block["header"].index("BootSE")]
            for col, ours_col in colmap.items():
                out.append((block["heading"], i, table, tuple(row), col,
                            get_cell(res, table, row, ours_col), values[block["header"].index(col)], se_p))
    return out


def _ratio(col: str, ours: float, theirs: float, se_p: float) -> float:
    bound = (SE_REL if col == "BootSE" else CI_REL) * se_p + ABS
    return abs(ours - theirs) / bound


def test_boot_runs_list():
    assert set(BOOT_RUNS) == set(BOOT_TOKENS)
    for key in BOOT_RUNS:
        assert parse_boot(_run(*key)["command"]) == (5000, GOLDEN_SEED)


@pytest.mark.parametrize("key", BOOT_RUNS, ids=[f"{s}_run{i}" for s, i in BOOT_RUNS])
def test_golden_bootstrap(golden_boot, key):
    run, res = golden_boot[key]
    _ok(res)
    assert res["inputs"]["seed"] == GOLDEN_SEED
    assert res["options"]["boot"] == 5000 and res["options"]["redraws"] == 0
    rows = _golden_rows(res, run)
    assert len(rows) == BOOT_TOKENS[key]
    # 모든 PROCESS 부트스트랩 토큰이 비교됨
    tokens = sum(1 for b in run["blocks"] if b.get("bootstrap") for _r in b["rows"]
                 for c in b["header"] if c in BOOT_COLMAP)
    assert len(rows) == tokens
    # 우리 부트스트랩 행이 모두 PROCESS 출력에 있음 (대조 안 된 우리 행 없음)
    assert {(r[2], r[3]) for r in rows} == set(_boot_rows(res))
    over = [r for r in rows if _ratio(r[4], r[5], r[6], r[7]) > 1.0]
    assert over == [], "\n".join(map(str, over))


def test_golden_ratio_report(golden_boot):
    """실행별 최대 비율 (차이/한계) 출력 — 보고용 (-s)."""
    print("\n실행        모형  비교  max(SE비율)  max(LLCI비율)  max(ULCI비율)  최대 행")
    for key in BOOT_RUNS:
        run, res = golden_boot[key]
        rows = _golden_rows(res, run)
        best = {}
        for r in rows:
            q = _ratio(r[4], r[5], r[6], r[7])
            if q >= best.get(r[4], (-1.0,))[0]:
                best[r[4]] = (q, r)
        worst = max(best.values(), key=lambda t: t[0])
        print(f"{key[0]}_run{key[1]:<3d}  {run['model']:>4d}  {len(rows):>4d}  "
              f"{best['BootSE'][0]:11.3f}  {best['BootLLCI'][0]:13.3f}  {best['BootULCI'][0]:13.3f}  "
              f"{worst[1][2]}{list(worst[1][3])} {worst[1][4]} 우리 {worst[1][5]:.5f} / PROCESS {worst[1][6]:.4f}")


def test_near_zero_warning_rule(golden_boot):
    """bootstrap_ci_near_zero 경고 ⇔ min(|LLCI|, |ULCI|) ≤ 0.10·BootSE (효과마다 하나)."""
    flagged_total = 0
    for _key, (_run_, res) in golden_boot.items():
        warned = {(m["detail"]["table"], tuple(m["detail"]["row"])) for m in res["messages"]
                  if m["code"] == "bootstrap_ci_near_zero"}
        expect = {k for k, v in _boot_rows(res).items()
                  if min(abs(v["boot_llci"]), abs(v["boot_ulci"])) <= 0.10 * v["boot_se"]}
        assert warned == expect
        flagged_total += len(warned)
        assert "bootstrap_percentile_definition_unverified" in _codes(res)
        assert "boot_below_5000" not in _codes(res)
    assert flagged_total > 0  # 골든 자료에 경계 사례가 있음 (예: S1 실행 18)


def test_boot_tables_have_point_rows():
    """*_boot 표의 행 키 = 점추정 표의 행 키 (대비·표준화 포함)."""
    d = _toy()
    res = _ok(process_model(make_context(80), d, model=4, y="y", x="x", m=["m1", "m2"], cov=["c1"],
                            contrast=1, stand=1, total=1, boot=1000, seed=5))
    for bt in BOOT_TABLES:
        point = {tuple(c["row"]) for t in res["tables"] if t["id"] == POINT_TABLE[bt] for c in t["cells"]
                 if c["col"] == "effect" and (bt != "standardized_boot" or c["row"][0] == "indirect")}
        boot = {k[1] for k in _boot_rows(res) if k[0] == bt}
        if bt == "index_modmed_boot":
            assert point == boot == set()
        else:
            assert point == boot and boot, bt
    cells = {(t["id"], c["col"]): c["kind"] for t in res["tables"] if t["id"] in BOOT_TABLES for c in t["cells"]}
    assert set(cells.values()) == {"se", "ci_low", "ci_high"}
    assert all(cells[(t, "boot_se")] == "se" and cells[(t, "boot_llci")] == "ci_low"
               and cells[(t, "boot_ulci")] == "ci_high" for t, _c in cells)
    assert get_cell(res, "bootstrap", ["resamples"], "boot") == 1000
    assert get_cell(res, "bootstrap", ["resamples"], "redraws") == 0
    assert res["options"]["contrasts"] == {"c1": ["ind1", "ind2"]}
    assert "boot_below_5000" in _codes(res)


# ---------------------------------------------------------------------------
# 정의
# ---------------------------------------------------------------------------


def test_percentile_ranks():
    assert pb.percentile_ranks(5000, 95) == (125, 4876)
    assert pb.percentile_ranks(5000, 95.0) == (125, 4876)
    assert pb.percentile_ranks(5000, 90.0) == (250, 4751)  # 0.1 의 이진 오차로 249 가 되지 않음
    assert pb.percentile_ranks(1000, 99) == (5, 996)
    assert pb.percentile_ranks(1000, 99.9) == (1, 1000)  # ⌊0.5⌋ = 0 → 1, ⌊999.5⌋ + 1 = 1000
    assert pb.percentile_ranks(2000, 80) == (200, 1801)


def test_summarize_definition():
    v = np.arange(5000, 0, -1, dtype=float)  # 순서 뒤집힘
    se, lo, hi = pb.summarize(v, 125, 4876)
    assert (lo, hi) == (125.0, 4876.0)
    assert se == float(np.std(v, ddof=1))


def test_batched_equals_pure_estimate():
    """일괄 정규방정식 경로 = 순수 estimate(matrix[idx]) (같은 난수열의 재표본)."""
    d = _toy()
    roles = {"Y": "y", "X": "x", "M1": "m1", "M2": "m2", "W": "w"}
    matrix, spec, _c = prepare(92, roles, d, ("c1",), center=1, mcw=0, moments=1, total=0)
    out = pb.run_bootstrap(matrix, spec, boot=1000, seed=11, stand=False, contrast_pairs=[])
    assert out.redraws == 0 and out.estimates.shape == (1000, len(out.quantities))
    rng = np.random.Generator(np.random.PCG64(11))
    for k in range(1000):
        idx = rng.integers(0, 80, size=80)
        if k not in (0, 1, 2, 500, 999):
            continue
        est = estimate(matrix[idx], spec)
        for j, q in enumerate(out.quantities):
            src = est["indirect"] if q.table == "indirect_boot" else est["index"]
            assert np.isclose(out.estimates[k, j], src[q.row], rtol=1e-9, atol=1e-12), (k, q)


def test_standardized_uses_resample_sds():
    d = _toy()
    roles = {"Y": "y", "X": "x", "M1": "m1"}
    matrix, spec, _c = prepare(4, roles, d, (), center=0, mcw=0, moments=0, total=0)
    out = pb.run_bootstrap(matrix, spec, boot=1000, seed=3, stand=True, contrast_pairs=[])
    rng = np.random.Generator(np.random.PCG64(3))
    for k in range(3):
        idx = rng.integers(0, 80, size=80)
        ind = estimate(matrix[idx], spec)["indirect"][("ind1",)]
        sx, sy = np.std(d["x"][idx], ddof=1), np.std(d["y"][idx], ddof=1)
        assert np.isclose(out.estimates[k, 1], ind * sx / sy, rtol=1e-9)
    assert [q.table for q in out.quantities] == ["indirect_boot", "standardized_boot"]


# ---------------------------------------------------------------------------
# 결정성
# ---------------------------------------------------------------------------


def _kw92():
    return dict(model=92, y="y", x="x", m=["m1", "m2"], w="w", center=1, moments=1, boot=1000)


def test_same_seed_same_bytes_different_seed_different_ci():
    a = _ok(process_model(make_context(80), _toy(), seed=42, **_kw92()))
    b = _ok(process_model(make_context(80), _toy(), seed=42, **_kw92()))
    c = _ok(process_model(make_context(80), _toy(), seed=43, **_kw92()))
    assert to_bytes(a) == to_bytes(b)
    ra, rc = _boot_rows(a), _boot_rows(c)
    assert set(ra) == set(rc)
    assert all(ra[k]["boot_llci"] != rc[k]["boot_llci"] and ra[k]["boot_se"] != rc[k]["boot_se"] for k in ra)
    assert a["inputs"]["seed"] == 42 and c["inputs"]["seed"] == 43
    assert a["options"]["boot"] == 1000 and a["options"]["conf"] == 95.0 and a["options"]["redraws"] == 0
    assert a["options"]["bootstrap"] is True


def test_boot0_byte_identical_to_before():
    d = _toy()
    r4 = process_model(make_context(80), d, model=4, y="y", x="x", m=["m1", "m2"], cov=["c1"], total=1, contrast=1)
    r4b = process_model(make_context(80), _toy(), model=4, y="y", x="x", m=["m1", "m2"], cov=["c1"], total=1,
                        contrast=1, boot=0, progress=None)
    assert result_hash(r4) == result_hash(r4b)
    r92 = process_model(make_context(80), _toy(), model=92, y="y", x="x", m=["m1", "m2"], w="w", center=1, boot=0)
    # 결과 해시는 실행 환경(운영체제·선형대수 라이브러리)에 묶인다: 마지막 비트가 환경마다 다를 수 있어
    # 고정 해시 대조는 값을 계산해 둔 환경(리눅스)에서만 한다. 다른 환경의 수치 일치는 골든 대조가 본다.
    if sys.platform == "linux":
        assert result_hash(r4) == BOOT0_HASHES["toy_model4"]
        assert result_hash(r92) == BOOT0_HASHES["toy_model92"]
        assert result_hash(_golden_call("s1", 1, seed=None)) == BOOT0_HASHES["s1_run1"]
        assert result_hash(_golden_call("s1", 18, seed=None)) == BOOT0_HASHES["s1_run18"]
    assert not any(t["id"].endswith("_boot") for t in r92["tables"])


@pytest.mark.parametrize("batch", [1, 7, 5000])
def test_batch_size_does_not_change_results(monkeypatch, batch):
    d = _toy()
    kw4 = dict(model=4, y="y", x="x", m=["m1", "m2"], cov=["c1"], contrast=1, stand=1, boot=1000, seed=9)
    small = _tiny_group_data()
    kw8 = dict(model=8, y="y", x="x", m=["m"], w="g", mcw=1, boot=1000, seed=21)
    base4 = to_bytes(_ok(process_model(make_context(80), d, **kw4)))
    base92 = to_bytes(_ok(process_model(make_context(80), _toy(), seed=42, **_kw92())))
    base8 = to_bytes(_ok(process_model(make_context(100), small, **kw8)))
    hopeless = _hopeless_data()
    kwh = dict(model=8, y="y", x="x", m=["m"], w="g", mcw=1, boot=1000, seed=21)
    base_h = to_bytes(process_model(make_context(60), hopeless, **kwh))
    monkeypatch.setattr(pb, "_BATCH", batch)
    assert to_bytes(process_model(make_context(80), d, **kw4)) == base4
    assert to_bytes(process_model(make_context(80), _toy(), seed=42, **_kw92())) == base92
    assert to_bytes(process_model(make_context(100), small, **kw8)) == base8
    assert to_bytes(process_model(make_context(60), hopeless, **kwh)) == base_h


def test_progress_calls():
    calls = []
    res = _ok(process_model(make_context(80), _toy(), seed=1, progress=lambda d, t: calls.append((d, t)),
                            **{**_kw92(), "boot": 5000}))
    assert 1 <= len(calls) <= 100
    assert calls[-1] == (5000, 5000)
    assert all(t == 5000 for _d, t in calls)
    assert [d for d, _t in calls] == sorted({d for d, _t in calls})
    assert "boot_below_5000" not in _codes(res)


# ---------------------------------------------------------------------------
# 다시 뽑기 (추정할 수 없는 재표본)
# ---------------------------------------------------------------------------


def _tiny_group_data(n=100, small=6, seed=5):
    """세 집단 중 하나가 small 명 — 재표본에서 그 집단의 서로 다른 사례가 1개 이하이면 특이."""
    rng = np.random.default_rng(seed)
    g = np.concatenate([np.full(small, 3.0), rng.integers(1, 3, size=n - small).astype(float)])
    x = rng.normal(size=n)
    m = 0.5 * x + rng.normal(size=n)
    y = 0.4 * m + 0.2 * x + rng.normal(size=n)
    return {"x": x, "m": m, "y": y, "g": g}


def _hopeless_data():
    return _tiny_group_data(n=60, small=3, seed=8)


def test_redraws_counted_and_deterministic():
    kw = dict(model=8, y="y", x="x", m=["m"], w="g", mcw=1, boot=1000, seed=21)
    a = _ok(process_model(make_context(100), _tiny_group_data(), **kw))
    b = _ok(process_model(make_context(100), _tiny_group_data(), **kw))
    assert to_bytes(a) == to_bytes(b)
    r = a["options"]["redraws"]
    assert 0 < r <= 100
    assert get_cell(a, "bootstrap", ["resamples"], "redraws") == r
    # 다시 뽑은 재표본 수 = 난수열에서 버려진 재표본 수 (직접 셈)
    rng = np.random.Generator(np.random.PCG64(21))
    g = _tiny_group_data()["g"]
    small = np.flatnonzero(g == 3.0)
    accepted = rejected = 0
    while accepted < 1000:
        idx = rng.integers(0, 100, size=100)
        if np.unique(idx[np.isin(idx, small)]).shape[0] <= 1:
            rejected += 1
        else:
            accepted += 1
    assert r == rejected


def test_bootstrap_unstable():
    kw = dict(model=8, y="y", x="x", m=["m"], w="g", mcw=1, boot=1000, seed=21)
    point = _ok(process_model(make_context(60), _hopeless_data(), **{**kw, "boot": 0, "seed": None}))
    assert point["status"] == "ok"
    res = process_model(make_context(60), _hopeless_data(), **kw)
    assert _err(res) == "bootstrap_unstable"
    detail = res["messages"][-1]["detail"]
    assert detail["boot"] == 1000 and detail["max_redraws"] == 100
    assert detail["at_draw"] == detail["accepted_before"] + 101
    assert res["tables"] == []


# ---------------------------------------------------------------------------
# 입력 오류와 경고
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "extra, code",
    [
        (dict(boot=1000), "seed_required"),
        (dict(boot=999, seed=1), "boot_too_small"),
        (dict(boot=1, seed=1), "boot_too_small"),
        (dict(boot=-5, seed=1), "invalid_option"),
        (dict(boot=1000.0, seed=1), "invalid_option"),
        (dict(boot=True, seed=1), "invalid_option"),
        (dict(boot=1000, seed=-1), "invalid_option"),
        (dict(boot=1000, seed=1.5), "invalid_option"),
        (dict(boot=1000, seed=True), "invalid_option"),
        (dict(boot=1000, seed=1, progress=5), "invalid_option"),
    ],
)
def test_boot_input_errors(extra, code):
    res = process_model(make_context(80), _toy(), model=4, y="y", x="x", m=["m1"], **extra)
    assert _err(res) == code


def test_boot_unsupported_for_moderation_models():
    res = process_model(make_context(80), _toy(), model=1, y="y", x="x", w="w", boot=1000, seed=1)
    assert _err(res) == "unsupported_option"


def test_ctx_seed_mismatch_and_seed_ignored():
    ctx = make_context(80, seed=7)
    assert _err(process_model(ctx, _toy(), model=4, y="y", x="x", m=["m1"], boot=1000, seed=8)) == "invalid_option"
    ok = _ok(process_model(ctx, _toy(), model=4, y="y", x="x", m=["m1"], boot=1000, seed=7))
    assert ok["inputs"]["seed"] == 7
    ign = _ok(process_model(make_context(80), _toy(), model=4, y="y", x="x", m=["m1"], seed=3))
    assert "seed_ignored" in _codes(ign)
    assert not any(t["id"].endswith("_boot") for t in ign["tables"])


# ---------------------------------------------------------------------------
# 시드 파생
# ---------------------------------------------------------------------------


def test_derive_seed_literals():
    assert derive_seed(20261129, "analysis-1", "H1", 2) == 1219501051567349213
    assert derive_seed(1, "a") == 5378989621844268957


def test_derive_seed_properties():
    a = derive_seed(20261129, "analysis-1", "H1", 2)
    assert derive_seed(20261129, "analysis-1", "H1", "2") != a  # 정수 2 와 문자열 '2' 는 다른 키
    assert derive_seed(20261129, "H1", "analysis-1", 2) != a
    assert derive_seed(20261130, "analysis-1", "H1", 2) != a
    for s in (a, derive_seed(0), derive_seed(2**70, "x")):
        assert 0 <= s < 2**63
    for bad in (-1, True, 1.0, "1"):
        with pytest.raises(ValueError):
            derive_seed(bad, "a")
    with pytest.raises(TypeError):
        derive_seed(1, 1.5)
    with pytest.raises(TypeError):
        derive_seed(1, False)


# ---------------------------------------------------------------------------
# 시간 (단언하지 않음, 보고용 -s)
# ---------------------------------------------------------------------------


def test_timing_report():
    print("\n부트스트랩 시간 (n = 320, boot = 5000, 한 스레드)")
    for key, label in ((("s1", 1), "모형 4"), (("s1", 7), "모형 7"), (("s1", 14), "모형 59"), (("s1", 18), "모형 92")):
        t0 = time.perf_counter()
        point = _golden_call(*key, seed=None)
        t1 = time.perf_counter()
        res = _ok(_golden_call(*key))
        t2 = time.perf_counter()
        assert point["status"] == "ok"
        print(f"  {label:6s} (S1 실행 {key[1]:2d}): 점추정만 {t1 - t0:.3f}s, 부트스트랩 포함 {t2 - t1:.3f}s, "
              f"수량 {len(_boot_rows(res))}개")


# ---------------------------------------------------------------------------
# 느린 테스트: 시드 40개로 PROCESS 값의 z
# ---------------------------------------------------------------------------

Z_RUNS = [("s1", 1), ("s1", 2), ("s1", 10), ("s1", 11), ("s1", 13)]
Z_SEEDS = 40


@pytest.mark.slow
def test_slow_z_against_process():
    """z = (PROCESS 값 − 우리 40개 시드 평균) / 우리 표준편차 (ddof=1). 모두 |z| < 4."""
    seeds = [derive_seed(GOLDEN_SEED, "t15-z", k) for k in range(Z_SEEDS)]
    lines = ["실행       표                    행                 z(BootSE)  z(LLCI)  z(ULCI)"]
    all_z = []
    for key in Z_RUNS:
        run = _run(*key)
        sims: dict[tuple, list[list[float]]] = {}
        targets = None
        for s in seeds:
            res = _ok(_golden_call(*key, seed=s))
            if targets is None:
                targets = _golden_rows(res, run)
            for r in _golden_rows(res, run):
                sims.setdefault((r[2], r[3], r[4]), []).append(r[5])
        assert targets is not None
        by_row: dict[tuple, dict[str, float]] = {}
        for r in targets:
            vals = np.array(sims[(r[2], r[3], r[4])])
            z = (r[6] - vals.mean()) / vals.std(ddof=1)
            by_row.setdefault((r[2], r[3]), {})[r[4]] = z
            all_z.append(z)
        for (table, row), zs in by_row.items():
            lines.append(f"{key[0]}_run{key[1]:<3d} {table:20s} {str(list(row)):18s} "
                         f"{zs['BootSE']:+9.2f} {zs['BootLLCI']:+8.2f} {zs['BootULCI']:+8.2f}")
    zs = np.array(all_z)
    lines.append(f"z 개수 {zs.size}, 평균 {zs.mean():+.2f}, 표준편차 {zs.std(ddof=1):.2f}, "
                 f"|z|>2.6: {int((np.abs(zs) > 2.6).sum())}, max|z| {np.abs(zs).max():.2f}")
    print("\n" + "\n".join(lines))
    assert np.all(np.abs(zs) < 4), lines
