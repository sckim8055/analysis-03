"""T-34 runner 전체 경로 골든 테스트: .sav 파일 → dataprep → 분석 표본 → 요청 → runner.execute → SPSS/PROCESS.

케이스마다 같은 요청 dict 하나로
1. 숫자: ``execute`` 결과를 expected_spss.json / expected_process.json 과 대조한다. mapping, 제외 목록,
   비교 셀 수, 승인된 예외(Games-Howell p·CI 1e-5, PROCESS LLCI/ULCI 넷째 자리 ±1)는 기존 엔진
   테스트의 것을 그대로 가져다 쓴다 (허용 오차를 넓히지 않음). 부분으로 나뉜 결과(표 id 앞 ``p<i>_``)는
   ``part_view`` 로 접두어를 떼어 같은 mapping 함수에 넘긴다.
2. 신택스: ``repro.analysis_commands(request, aliases)`` (별칭 = 골든 이름) 가 골든 .sps 의 명령과
   같은지 확인한다 (repro_fixtures.normalize 정규화). 예외는 tests/test_repro_syntax.py 와 같다:
   - S1 P24: 옵션 순서만 다름 → 옵션 집합으로 대조
   - S2 CORRELATIONS: 골든에 /MISSING 이 없음 (기본값 PAIRWISE) → /MISSING=PAIRWISE 를 빼고 대조
   - 조절 회귀: 골든은 두 조절 회귀의 평균을 AGGREGATE 하나로 구함 → 생성한 AGGREGATE 의 각
     ``/m=MEAN(v)`` 가 골든 AGGREGATE 에 있는지, 나머지 명령은 그대로 있는지 확인
   - 집단별 실행(P25): 분석 명령 + ``SELECT IF (gender = 1).`` 이 골든에 있는지 확인
"""

from __future__ import annotations

import importlib

import numpy as np
import pytest

from golden_data_explore import category_label, variables
from golden_data_factor import FACTOR_RUNS
from golden_data_group import INDEPENDENT, ONEWAY, PAIRED, group_data
from golden_data_process import BOOT_COLS, block_targets, compare_run, runs
from golden_runner import assert_golden, assert_valid_result, load_expected, uncovered_expected
from repro.syntax import analysis_commands
from repro_fixtures import normalize
from runner import execute
from runner_fixtures import SCORES, aliases, golden_sample, golden_syntax, part_view
from test_crosstabs import COMPARED as CT_COMPARED
from test_crosstabs import CPS_TABLE as CT_CPS_TABLE
from test_crosstabs import RUNS as CT_RUNS
from test_crosstabs import _cps_excluded as ct_cps_excluded
from test_crosstabs import _mapping as ct_mapping
from test_descriptives import (
    CORR_COMPARED,
    CORR_TABLE,
    DESC_COMPARED,
    DESC_EXCLUDED,
    DESC_TABLE,
    FREQ_COMPARED,
    FREQ_EXCLUDED,
    FREQ_STATS_TABLE,
    FREQ_VARS,
    _corr_mapping,
    _desc_mapping,
    _freq_mapping,
)
from test_factor import FACTOR_COMPARED, FACTOR_SUBTYPES, SINGLE_FACTOR_ABSENT, _factor_mapping, _row_order, _sort_order
from test_group_tests import (
    GH_REL_TOL,
    GROUP_STAT_COLS,
    IND_COMPARED,
    ONEWAY_COMPARED,
    ONEWAY_NOT_TARGETED_REASON,
    PAIRED_COMPARED,
    PAIRED_TEST_COLS,
    _independent_mapping,
    _oneway_mapping,
    _table_ids,
)
from test_normality import COMPARED as EXAMINE_COMPARED
from test_normality import RUNS as EXAMINE_RUNS
from test_normality import _cps_excluded as explore_cps_excluded
from test_normality import _mapping as explore_mapping
from test_process import CI_PM1
from test_process import COMPARED as PROCESS_COMPARED
from test_process import EXCLUDED as PROCESS_EXCLUDED
from test_regression import COMPARED as REG_COMPARED
from test_regression import EXCLUDED as REG_EXCLUDED
from test_regression import NOT_TARGETED as REG_NOT_TARGETED
from test_regression import RUNS as REG_RUNS
from test_regression import TARGET_TABLES as REG_TARGET_TABLES
from test_regression import _reg_mapping, _without_excluded
from test_reliability import REL_COMPARED
from test_reliability import RUNS as REL_RUNS
from test_reliability import _mapping as rel_mapping

# runner 패키지의 execute 는 함수 이름과 모듈 이름이 같아 모듈은 importlib 로 가져온다
runner_execute = importlib.import_module("runner.execute")
SEED = 20261129
REV = {"xa3": "xa3r", "m4": "m4r"}  # 우리 결과의 문항 이름(원래 이름) → 골든 이름 (뒤집은 경우만)


# ---------------------------------------------------------------------------
# 숫자 대조 (기존 엔진 테스트의 mapping·제외 목록·비교 수)
# ---------------------------------------------------------------------------
def _ours(mapping, index: int | None = None, rename: dict | None = None) -> set:
    """mapping 의 우리 쪽 주소를 runner 결과의 주소로 (접두어 ``p<i>_`` 붙이고 행 이름 바꾸기를 되돌림)."""
    inverse = {v: k for k, v in (rename or {}).items()}
    prefix = "" if index is None else f"p{index}_"
    return {(prefix + o[0], tuple(inverse.get(x, x) for x in o[1]), o[2]) for o, _t in mapping}


def _coverage(expected, tables, mapping, excluded=()) -> None:
    uncovered = uncovered_expected(expected, tables, mapping)
    assert [c for c in uncovered if c not in excluded] == []
    assert sorted(uncovered) == sorted(excluded)  # 제외 목록이 낡지 않았는지


def check_frequencies(result, expected, set_name):
    titles = {t["id"]: t["title"] for t in expected["tables"]}
    all_mapping, tables, compared = [], [FREQ_STATS_TABLE], set()
    for i, name in enumerate(FREQ_VARS[set_name], start=1):
        table_id = f"frequencies#1/frequencies#{i}"
        assert titles[table_id] == name
        view = part_view(result, i)
        mapping = _freq_mapping(view, i, name)
        assert_golden(view, mapping, expected)
        all_mapping += mapping
        compared |= _ours(mapping, i)
        tables.append(table_id)
    _coverage(expected, tables, all_mapping, FREQ_EXCLUDED[set_name])
    assert len(all_mapping) == FREQ_COMPARED[set_name]
    return compared


def check_descriptives(result, expected, set_name):
    names = [s["name"] for s in SCORES[set_name] if s["name"] != "xall"]
    mapping = _desc_mapping(names)
    assert_golden(part_view(result), mapping, expected)
    _coverage(expected, [DESC_TABLE], mapping, DESC_EXCLUDED)
    assert len(mapping) == DESC_COMPARED[set_name]
    return _ours(mapping)


def check_correlations(result, expected, set_name):
    names = [s["name"] for s in SCORES[set_name] if s["name"] != "xall"]
    mapping = _corr_mapping(names)
    assert_golden(result, mapping, expected)
    _coverage(expected, [CORR_TABLE], mapping)
    assert len(mapping) == CORR_COMPARED[set_name]
    return _ours(mapping)


def check_reliability(index):
    def check(result, expected, set_name):
        spec = REL_RUNS[set_name][index - 1][0]
        rename = REV if result["options"]["reverse"] else {}
        view = part_view(result, rename=rename)
        mapping = rel_mapping(index, spec)
        assert_golden(view, mapping, expected)
        _coverage(expected, [f"reliability#{index}/reliability_statistics#1",
                             f"reliability#{index}/item_total_statistics#1"], mapping)
        assert len(mapping) == REL_COMPARED[set_name][index - 1]
        return _ours(mapping, rename=rename)
    return check


def check_factor(index):
    def check(result, expected, set_name):
        names, _kwargs, k = FACTOR_RUNS[set_name][index - 1]
        rename = REV if result["options"].get("reverse") else {}
        view = part_view(result, rename=rename)
        mapping = _factor_mapping(index, list(names), len(names), k)
        assert_golden(view, mapping, expected)
        pre = f"factor_analysis#{index}"
        present = {t["id"].split("/")[1].removesuffix("#1") for t in expected["tables"] if t["id"].startswith(pre + "/")}
        assert present == (set(FACTOR_SUBTYPES) - set(SINGLE_FACTOR_ABSENT) if k == 1 else set(FACTOR_SUBTYPES))
        _coverage(expected, [f"{pre}/{s}#1" for s in FACTOR_SUBTYPES if s in present], mapping)
        assert len(mapping) == FACTOR_COMPARED[set_name][index - 1]
        order_table = f"{pre}/rotated_factor_matrix#1" if k > 1 else f"{pre}/factor_matrix#1"
        assert _sort_order(view, names) == _row_order(expected, order_table)  # /FORMAT SORT
        # 행 순서(sort_order)는 기대 표의 행 순서와 대조했으므로 대조 셀로 센다 (tests/golden_cases.py 와 같음)
        sort_cells = [(("sort_order", [name], "position"), None) for name in names]
        return _ours(mapping, rename=rename) | _ours(sort_cells, rename=rename)
    return check


def check_examine(run):
    def check(result, expected, set_name):
        prefix, vars_, by = EXAMINE_RUNS[set_name][run]
        data = variables(set_name)
        exp_rows = [[v] for v in vars_] if by is None else [
            [v, category_label(float(g))] for v in vars_ for g in np.unique(data[by])]
        all_mapping, compared = [], set()
        for i, exp_row in enumerate(exp_rows, start=1):
            view = part_view(result, i)
            mapping = explore_mapping(prefix, exp_row[0], exp_row)
            assert_golden(view, mapping, expected)
            all_mapping += mapping
            compared |= _ours(mapping, i)
        assert len(result["options"]["parts"]) == len(exp_rows)
        tables = [f"{prefix}/descriptives#1", f"{prefix}/tests_of_normality#1", f"{prefix}/case_processing_summary#1"]
        _coverage(expected, tables, all_mapping, explore_cps_excluded(prefix, exp_rows))
        assert len(all_mapping) == EXAMINE_COMPARED[(set_name, prefix)]
        return compared
    return check


def check_ttest_independent(result, expected, set_name):
    spec = INDEPENDENT[set_name]
    prefix = spec["table"]
    targeted = [f"{prefix}/group_statistics#1", f"{prefix}/independent_samples_test#1"]
    assert _table_ids(expected, prefix) == set(targeted)
    all_mapping, compared = [], set()
    for i, var in enumerate(spec["vars"], start=1):
        view = part_view(result, i)
        mapping = _independent_mapping(prefix, var, spec["codes"])
        assert_golden(view, mapping, expected)
        all_mapping += mapping
        compared |= _ours(mapping, i)
    _coverage(expected, targeted, all_mapping)
    assert len(all_mapping) == IND_COMPARED[set_name]
    return compared


def check_ttest_paired(result, expected, set_name):
    spec = PAIRED[set_name]
    prefix, a, b = spec["table"], spec["a"], spec["b"]
    ps, pc, pt = (f"{prefix}/{t}#1" for t in ("paired_samples_statistics", "paired_samples_correlations",
                                              "paired_samples_test"))
    assert _table_ids(expected, prefix) == {ps, pc, pt}
    mapping = []
    for ours, name in (("a", a), ("b", b)):
        for col, exp_col in GROUP_STAT_COLS.items():
            mapping.append((("paired_statistics", [ours], col), (ps, ["쌍 1", name], exp_col)))
    corr_row = ["쌍 1", f"{a} & {b}"]
    mapping += [
        (("paired_correlation", ["a", "b"], "n"), (pc, corr_row, ["N"])),
        (("paired_correlation", ["a", "b"], "r"), (pc, corr_row, ["상관"])),
        (("paired_correlation", ["a", "b"], "p"), (pc, corr_row, ["유의수준"])),
    ]
    for col, exp_col in PAIRED_TEST_COLS.items():
        mapping.append((("paired_test", ["difference"], col), (pt, ["쌍 1", f"{a} - {b}"], exp_col)))
    assert_golden(part_view(result, 1), mapping, expected)
    _coverage(expected, [ps, pc, pt], mapping)
    assert len(mapping) == PAIRED_COMPARED
    return _ours(mapping, 1)


def check_oneway(index):
    def check(result, expected, set_name):
        spec = ONEWAY[set_name][index]
        prefix = spec["table"]
        targeted = [f"{prefix}/{t}#1" for t in ("descriptives", "test_of_homogeneity_of_variances", "anova",
                                               "robust_tests_of_equality_of_means", "multiple_comparisons")]
        not_targeted = {f"{prefix}/homogeneous_subsets#{i}": ONEWAY_NOT_TARGETED_REASON
                        for i in range(1, len(spec["vars"]) + 1)}
        assert _table_ids(expected, prefix) == set(targeted) | set(not_targeted)
        labels = [str(int(c)) for c in np.unique(group_data(set_name)[spec["group"]])]
        strict_all, loose_all, compared = [], [], set()
        for i, var in enumerate(spec["vars"], start=1):
            view = part_view(result, i)
            strict, loose = _oneway_mapping(prefix, var, labels)
            assert_golden(view, strict, expected)
            assert_golden(view, loose, expected, rel_tol=GH_REL_TOL)  # 승인된 예외 (test_group_tests 와 같음)
            strict_all += strict
            loose_all += loose
            compared |= _ours(strict + loose, i)
        _coverage(expected, targeted, strict_all + loose_all)
        assert (len(strict_all), len(loose_all)) == ONEWAY_COMPARED[(set_name, prefix)]
        return compared
    return check


def check_crosstabs(result, expected, set_name):
    row_var, col_vars = CT_RUNS[set_name]
    data = variables(set_name)
    all_mapping, tables, compared = [], [CT_CPS_TABLE], set()
    for index, col_var in enumerate(col_vars, start=1):
        view = part_view(result, index)
        mapping = ct_mapping(view, index, row_var, col_var, data)
        assert_golden(view, mapping, expected)
        all_mapping += mapping
        compared |= _ours(mapping, index)
        tables += [f"crosstabs#1/{t}#{index}" for t in ("crosstabulation", "chi_square_tests", "symmetric_measures")]
    _coverage(expected, tables, all_mapping, ct_cps_excluded(row_var, col_vars))
    assert len(all_mapping) == CT_COMPARED[set_name]
    return compared


MOD_RENAME = {
    "s1_r2": {"c_med": "cmed", "c_wv": "cwv", "c_med×c_wv": "cmedwv"},
    "s1_r3": {"c_xa": "cxa", "d_gender": "gdum", "c_xa×d_gender": "cxag"},
}


def check_regression(key):
    def check(result, expected, set_name):
        _set, prefix, _dep, _blocks, tol, collin, durbin = REG_RUNS[key]
        rename = MOD_RENAME.get(key, {})
        view = part_view(result, rename=rename)
        mapping = _reg_mapping(view, prefix, tol=tol, collin=collin, durbin=durbin)
        mapping = _without_excluded(mapping, REG_EXCLUDED[key])
        assert_golden(view, mapping, expected)
        table_ids = [f"{prefix}/{t}" for t in REG_TARGET_TABLES[key]]
        _coverage(expected, table_ids, mapping, REG_EXCLUDED[key])
        all_reg = {t["id"] for t in expected["tables"] if t["id"].startswith(prefix + "/")}
        assert all_reg == set(table_ids) | {f"{prefix}/{t}" for t in REG_NOT_TARGETED[key]}
        assert len(mapping) == REG_COMPARED[key]
        return _ours(mapping, rename=rename)
    return check


def check_process(index):
    def check(result, _expected, set_name):
        key = (set_name, index)
        run = next(r for r in runs(set_name) if r["index"] == index)
        assert result["analysis"] == f"process.model{run['model']}"
        assert result["inputs"]["n"] == run["n"]
        stats = compare_run(result, run)
        unmapped = {(set_name,) + u[:4]: u[4] for u in stats.unmapped}
        assert set(unmapped) == {k for k in PROCESS_EXCLUDED if k[:2] == key}, unmapped
        assert stats.mismatches == [], "\n".join(map(str, stats.mismatches))
        assert len(stats.ci_pm1) == CI_PM1.get(key, 0), stats.ci_pm1  # 승인된 예외 (test_process 와 같음)
        assert stats.exact + len(stats.ci_pm1) == stats.compared
        assert stats.compared == PROCESS_COMPARED[key]
        total = sum(len(r["text"]) for b in run["blocks"] for r in b["rows"])
        boot = sum(1 for b in run["blocks"] for r in b["rows"] for c in b["header"] if c in BOOT_COLS)
        assert stats.boot_skipped == boot and stats.compared + boot == total
        # 대조한 주소: 부트스트랩 열을 뺀 모든 출력 토큰 (tests/golden_cases.py 의 PROCESS 와 같은 규칙)
        compared = set()
        for block in run["blocks"]:
            for _i, table, row, colmap in block_targets(result, block):
                compared |= {(table, tuple(row), colmap[c]) for c in block["header"] if c not in BOOT_COLS}
        return compared
    return check


# ---------------------------------------------------------------------------
# 케이스 (요청은 여기에 직접 적는다)
# ---------------------------------------------------------------------------
S1_ALL = ["xa1", "xa2", "xa3", "xa4", "xb1", "xb2", "xb3", "xb4", "xc1", "xc2", "xc3",
          "m1", "m2", "m3", "m4", "m5", "w1", "w2", "w3", "w4", "y1", "y2", "y3", "y4", "y5"]
S1_IV = S1_ALL[:11]
S2_PQ = ["p1", "p2", "p3", "p4", "q1", "q2", "q3", "q4"]


def _case(cid, set_name, request, check, group=None, syntax="exact", names=None):
    return pytest.param({"set": set_name, "request": request, "group": group, "check": check,
                         "syntax": syntax, "names": names}, id=cid)


def _p(**kw):
    return {"type": "process", **kw}


P_BOOT = {"boot": 5000, "seed": SEED}
S1_PROCESS = [
    _p(y="yv", x="xa", m=["med"], cov=["xb", "xc"], model=4, total=True, normal=True, stand=True, **P_BOOT),
    _p(y="yv", x="xa", m=["med", "wv"], cov=["xb", "xc"], model=6, total=True, **P_BOOT),
    _p(y="yv", x="med", w="wv", cov=["xa", "xb"], model=1, moments=True, jn=True),
    _p(y="yv", x="med", w="wv", model=1, center=1, jn=True),
    _p(y="yv", x="med", w="wv", model=1, center=2, moments=True),
    _p(y="med", x="xa", w="gender", model=1, center=2),
    _p(y="yv", x="xa", m=["med"], w="wv", cov=["xb", "xc"], model=7, center=1, moments=True, **P_BOOT),
    _p(y="yv", x="xa", m=["med"], w="wv", model=7, center=1, **P_BOOT),
    _p(y="yv", x="xa", m=["med"], w="wv", cov=["xb", "xc"], model=14, center=1, moments=True, **P_BOOT),
    _p(y="yv", x="xa", m=["med"], w="gender", model=8, **P_BOOT),
    _p(y="yv", x="xa", m=["med"], w="gender", model=14, **P_BOOT),
    _p(y="yv", x="xa", m=["med"], w="gender", model=15, **P_BOOT),
    _p(y="yv", x="xa", m=["med"], w="gender", model=58, **P_BOOT),
    _p(y="yv", x="xa", m=["med"], w="gender", cov=["xb", "xc"], model=59, **P_BOOT),
    _p(y="yv", x="xa", m=["med"], w="gender", model=5, **P_BOOT),
    _p(y="yv", x="xa", m=["med", "wv"], w="gender", model=83, **P_BOOT),
    _p(y="yv", x="xa", m=["med", "wv"], w="gender", model=85, **P_BOOT),
    _p(y="yv", x="xa", m=["med", "wv"], w="gender", model=92, **P_BOOT),
    _p(y="yv", x="xa", m=["med"], w="agegrp", mcw=1, model=8, **P_BOOT),
    _p(y="yv", x="xa", m=["med"], w="agegrp", mcw=1, model=14, **P_BOOT),
    _p(y="yv", x="med", w="gender", z="wv", model=3, center=2, moments=True),
    _p(y="yv", x="med", w="wv", z="gender", cov=["xa"], model=2, center=2, moments=True),
    _p(y="yv", x="xa", m=["med"], model=4, conf=90, **P_BOOT),
    _p(y="yv", x="xa", m=["med"], model=4, boot=0, normal=True, total=True),  # P24
    _p(y="yv", x="xa", m=["med"], w="wv", model=7, center=1, moments=True, **P_BOOT),  # P25 (gender = 1)
    _p(y="yv", x="med", w="wv", model=1, center=1, moments=True),  # P25 (gender = 1)
]
S2_PROCESS = [
    _p(y="ybv", x="pv", m=["qv"], model=4, total=True, normal=True, **P_BOOT),
    _p(y="ybv", x="pv", w="qv", model=1, center=1, moments=True, jn=True),
    _p(y="ybv", x="pv", w="g3", mcw=1, model=1),
    _p(y="ybv", x="pv", m=["qv"], w="grp", model=7, **P_BOOT),
]
GENDER1 = {"variable": "gender", "value": 1}

CASES = [
    # S1 A. 요인분석 (7개)
    _case("s1_factor_a1", "s1", {"type": "factor", "items": S1_ALL, "reverse": ["xa3", "m4"], "mineigen": 1},
          check_factor(1)),
    _case("s1_factor_a2", "s1", {"type": "factor", "items": S1_IV, "reverse": ["xa3"]}, check_factor(2)),
    _case("s1_factor_a3", "s1", {"type": "factor", "items": S1_IV}, check_factor(3)),
    _case("s1_factor_a4", "s1", {"type": "factor", "items": S1_IV, "reverse": ["xa3"], "factors": 2},
          check_factor(4)),
    _case("s1_factor_a5", "s1", {"type": "factor", "items": S1_IV, "reverse": ["xa3"], "factors": 4},
          check_factor(5)),
    _case("s1_factor_a6", "s1", {"type": "factor", "items": S1_ALL, "reverse": ["xa3", "m4"], "mineigen": 0.5},
          check_factor(6)),
    _case("s1_factor_a7", "s1", {"type": "factor", "items": ["m1", "m2", "m3", "m4", "m5"], "reverse": ["m4"]},
          check_factor(7)),
    # S1 B. 신뢰도
    _case("s1_rel_xa", "s1", {"type": "reliability", "items": ["xa1", "xa2", "xa3", "xa4"], "reverse": ["xa3"],
                              "scale_name": "xa"}, check_reliability(1)),
    _case("s1_rel_xa_raw", "s1", {"type": "reliability", "items": ["xa1", "xa2", "xa3", "xa4"],
                                  "scale_name": "xa_raw"}, check_reliability(2)),
    _case("s1_rel_xc", "s1", {"type": "reliability", "items": ["xc1", "xc2", "xc3"], "scale_name": "xc"},
          check_reliability(3)),
    _case("s1_rel_med", "s1", {"type": "reliability", "items": ["m1", "m2", "m3", "m4", "m5"], "reverse": ["m4"],
                               "scale_name": "med"}, check_reliability(4)),
    # S1 C.
    _case("s1_freq", "s1", {"type": "frequencies", "variables": ["gender", "agegrp", "region", "xa1"]},
          check_frequencies),
    _case("s1_desc", "s1", {"type": "descriptives", "variables": ["xa", "xb", "xc", "med", "wv", "yv"]},
          check_descriptives),
    _case("s1_corr", "s1", {"type": "correlations", "variables": ["xa", "xb", "xc", "med", "wv", "yv"]},
          check_correlations),
    _case("s1_examine1", "s1", {"type": "examine", "variables": ["nrm1", "nrm2", "nrm3", "xa"]}, check_examine(0)),
    _case("s1_examine2", "s1", {"type": "examine", "variables": ["nrm1", "nrm2"], "by": "region"},
          check_examine(1)),
    # S1 D.
    _case("s1_ttest", "s1", {"type": "ttest_independent", "group": "gender", "values": [1, 2],
                             "variables": ["xa", "med", "yv"]}, check_ttest_independent),
    _case("s1_oneway_region", "s1", {"type": "oneway", "variables": ["xa", "med", "yv"], "factor": "region"},
          check_oneway(0)),
    _case("s1_oneway_agegrp", "s1", {"type": "oneway", "variables": ["xa", "med", "yv"], "factor": "agegrp"},
          check_oneway(1)),
    _case("s1_crosstabs", "s1", {"type": "crosstabs", "rows": ["gender"], "columns": ["region", "agegrp"]},
          check_crosstabs),
    # S1 E.
    _case("s1_regression", "s1", {"type": "regression", "dv": "yv", "blocks": [["xa", "xb", "xc"], ["med"]]},
          check_regression("s1_r1")),
    _case("s1_moderated_med_wv", "s1", {"type": "moderated_regression", "dv": "yv", "x": "med", "w": "wv"},
          check_regression("s1_r2"), syntax="moderation",
          names={"break": "one", "mean_x": "mmed", "mean_w": "mwv", "x": "cmed", "w": "cwv", "product": "cmedwv"}),
    _case("s1_moderated_xa_gender", "s1", {"type": "moderated_regression", "dv": "med", "x": "xa", "w": "gender",
                                           "w_transform": {"subtract": 1}, "collin": False},
          check_regression("s1_r3"), syntax="moderation",
          names={"break": "one", "mean_x": "mxa", "mean_w": "mgend", "x": "cxa", "w": "gdum", "product": "cxag"}),
    # S1 P. PROCESS (26개 실행)
    *[_case(f"s1_process_run{i}", "s1", req, check_process(i),
            group=GENDER1 if i >= 25 else None, syntax="p24" if i == 24 else "exact")
      for i, req in enumerate(S1_PROCESS, start=1)],
    # S2
    _case("s2_factor_1", "s2", {"type": "factor", "items": S2_PQ}, check_factor(1)),
    _case("s2_factor_2", "s2", {"type": "factor", "items": S2_PQ, "factors": 2}, check_factor(2)),
    _case("s2_factor_3", "s2", {"type": "factor", "items": S2_PQ + ["yb1", "yb2", "yb3"], "factors": 3},
          check_factor(3)),
    _case("s2_rel_pv", "s2", {"type": "reliability", "items": ["p1", "p2", "p3", "p4"], "scale_name": "pv"},
          check_reliability(1)),
    _case("s2_rel_ybv", "s2", {"type": "reliability", "items": ["yb1", "yb2", "yb3"], "scale_name": "ybv"},
          check_reliability(2)),
    _case("s2_freq", "s2", {"type": "frequencies", "variables": ["grp", "g3"]}, check_frequencies),
    _case("s2_desc", "s2", {"type": "descriptives", "variables": ["pv", "qv", "ybv"]}, check_descriptives),
    _case("s2_corr", "s2", {"type": "correlations", "variables": ["pv", "qv", "ybv"]}, check_correlations,
          syntax="no_missing_keyword"),
    _case("s2_examine1", "s2", {"type": "examine", "variables": ["pv", "qv", "ybv"]}, check_examine(0)),
    _case("s2_examine2", "s2", {"type": "examine", "variables": ["ybv"], "by": "g3"}, check_examine(1)),
    _case("s2_ttest", "s2", {"type": "ttest_independent", "group": "grp", "values": [1, 2],
                             "variables": ["pv", "qv", "ybv"]}, check_ttest_independent),
    _case("s2_paired", "s2", {"type": "ttest_paired", "pairs": [["pv", "qv"]]}, check_ttest_paired),
    _case("s2_oneway", "s2", {"type": "oneway", "variables": ["pv", "qv", "ybv"], "factor": "g3"}, check_oneway(0)),
    _case("s2_crosstabs", "s2", {"type": "crosstabs", "rows": ["grp"], "columns": ["g3", "g2"]}, check_crosstabs),
    _case("s2_regression", "s2", {"type": "regression", "dv": "ybv", "blocks": [["pv"], ["qv"]]},
          check_regression("s2_r1")),
    *[_case(f"s2_process_run{i}", "s2", req, check_process(i)) for i, req in enumerate(S2_PROCESS, start=1)],
]


# ---------------------------------------------------------------------------
# 신택스 대조
# ---------------------------------------------------------------------------
def _options(cmd: str) -> tuple[str, frozenset]:
    head, *opts = cmd.rstrip(".").split(" /")
    return head, frozenset(opts)


def check_syntax(case) -> None:
    gold = golden_syntax(case["set"])
    cmds = [normalize(c) for c in analysis_commands(case["request"], aliases(case["set"]), case["names"])]
    mode = case["syntax"]
    if mode == "exact":
        for cmd in cmds:
            assert cmd in gold, cmd
    elif mode == "p24":
        (cmd,) = cmds
        gold_p = [g for g in gold if g.startswith("PROCESS ")][23]
        assert cmd != gold_p and _options(cmd) == _options(gold_p)
    elif mode == "no_missing_keyword":
        (cmd,) = cmds
        assert cmd.endswith(" /MISSING=PAIRWISE.")
        assert cmd.replace(" /MISSING=PAIRWISE", "") in gold
    elif mode == "moderation":
        gold_agg = [g for g in gold if g.startswith("AGGREGATE ")]
        assert len(gold_agg) == 1
        _head, gold_parts = _options(gold_agg[0])
        for cmd in cmds:
            if cmd.startswith("AGGREGATE "):
                head, parts = _options(cmd)
                assert head == "AGGREGATE" and parts <= gold_parts, (parts, gold_parts)
            else:
                assert cmd in gold, cmd
        assert cmds[-1].startswith("REGRESSION ")
    else:
        raise AssertionError(mode)
    if case["group"] is not None:
        g = case["group"]
        assert normalize(f"SELECT IF ({g['variable']} = {g['value']}).") in gold


# ---------------------------------------------------------------------------
# 테스트
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# 검증 표시 (T-39): runner 를 지나도 statcore 의 표시가 남고, 표시 없는 수치 셀은 모두 골든 대조 셀
# ---------------------------------------------------------------------------
def marked_cells(result: dict) -> set:
    """표·셀 단위 미검증 표시가 붙은 셀 주소 (tests/test_verified.py 와 같은 규칙)."""
    return {(t["id"], tuple(c["row"]), c["col"]) for t in result["tables"] for c in t["cells"]
            if "verification" in t or "verification" in c}


def _dedup(items) -> list:
    out = []
    for item in items:
        if item not in out:
            out.append(item)
    return out


# 같은 갈래의 다른 골든 실행에서 출력·대조한 표 (이 실행에서는 PROCESS 가 출력하지 않음; T-51 등록부의 갈래 단위
# 합집합 규칙, tests/test_verified.py). 케이스 id → (표 id들, 그 표를 대조한 골든 실행)
COMPARED_ELSEWHERE = {
    "s2_process_run2": (("conditional_x_on_y", "jn_points", "jn_table"), ("s4", "D004")),
}


def check_verification(result: dict, plan, compared: set, case_id: str | None = None) -> None:
    v = result["verification"]
    assert v["level"] == v["status"] == "verified", v
    cells = {(t["id"], tuple(c["row"]), c["col"]): c for t in result["tables"] for c in t["cells"]}
    # 대조한 셀은 모두 결과에 있는 수치 셀이고, 표시 없는 수치 셀은 모두 이 케이스에서 대조한 셀
    assert compared <= set(cells), sorted(compared - set(cells))[:5]
    marked = marked_cells(result)
    unmarked = {a for a, c in cells.items() if c["value"] is not None and a not in marked}
    elsewhere = COMPARED_ELSEWHERE.get(case_id, ((), None))[0]
    assert {a for a in unmarked if a[0] not in elsewhere} <= compared, sorted(unmarked - compared)[:10]
    assert not (marked & compared), sorted(marked & compared)[:5]
    # verification dict: 부분이 하나이면 그대로 (runner 근거만 basis 에 덧붙음), 여럿이면 합친 것
    pv = [p.result["verification"] for p in plan.parts]
    assert all(x["status"] == "verified" for x in pv)
    assert v["golden"] == _dedup(g for x in pv for g in x["golden"])
    for x in pv:
        assert x["basis"] in v["basis"]
    if len(pv) == 1:
        assert v["basis"].startswith(pv[0]["basis"])
        assert v["basis"] == "; ".join([pv[0]["basis"], *plan.basis])
    # statcore 의 표·셀 단위 표시가 모두 남음 (parts 는 표 id 앞에 p<i>_; 뺀 셀 제외)
    tables = {t["id"]: t for t in result["tables"]}
    n_marks = 0
    for i, p in enumerate(plan.parts, start=1):
        prefix = f"p{i}_" if plan.mode == "parts" else ""
        for t in p.result["tables"]:
            for c in t["cells"]:
                mark = c.get("verification", t.get("verification"))
                if mark is None:
                    continue
                if plan.drop is not None and plan.drop(t["id"], c["row"], c["col"]):
                    continue
                out_t = tables[prefix + t["id"]]
                out_c = cells[(prefix + t["id"], tuple(c["row"]), c["col"])]
                assert out_c.get("verification", out_t.get("verification")) == mark, (t["id"], c)
                n_marks += 1
            if "verification" in t and prefix + t["id"] in tables and plan.mode != "merge":
                assert tables[prefix + t["id"]]["verification"] == t["verification"]
    assert n_marks == len(marked)  # runner 가 새로 붙인 표시는 없음 (골든 케이스에서)


@pytest.mark.parametrize("case", CASES)
def test_full_chain_numbers_and_syntax(case, monkeypatch, request):
    """같은 요청 dict 하나로 (1) 엔진 결과 ↔ SPSS/PROCESS 기대값, (2) 재현 신택스 ↔ 골든 .sps,
    (3) 검증 표시: statcore 의 표시가 runner 를 지나도 남고 표시 없는 수치 셀은 모두 대조한 셀 (T-39)."""
    plans = []
    original = runner_execute.build

    def capture(plan, *args):
        plans.append(plan)
        return original(plan, *args)

    monkeypatch.setattr(runner_execute, "build", capture)
    set_name = case["set"]
    analysis = {"id": "golden", "request": case["request"]}
    if case["group"] is not None:
        analysis["group"] = case["group"]
    result = execute(golden_sample(set_name), SCORES[set_name], analysis)
    assert_valid_result(result)
    assert result["status"] == "ok", result["messages"]
    assert result["inputs"]["sample_hash"] == golden_sample(set_name).sample_hash
    compared = case["check"](result, load_expected(set_name), set_name)
    assert compared
    (plan,) = plans
    check_verification(result, plan, compared, request.node.callspec.id)
    check_syntax(case)


def test_case_list_covers_ticket_minimum():
    ids = [p.id for p in CASES]
    assert sum(i.startswith("s1_process_") for i in ids) == len(runs("s1")) == 26
    assert sum(i.startswith("s2_process_") for i in ids) == len(runs("s2")) == 4
    assert sum("_factor_" in i for i in ids) == 10
    assert sum("_rel_" in i for i in ids) == 6
    types = {p.values[0]["request"]["type"] for p in CASES}
    assert types == {"factor", "reliability", "frequencies", "descriptives", "correlations", "examine",
                     "ttest_independent", "ttest_paired", "oneway", "crosstabs", "regression",
                     "moderated_regression", "process"}


def test_golden_sample_from_file():
    s1, s2 = golden_sample("s1"), golden_sample("s2")
    assert (s1.n, s2.n) == (320, 60)
    assert (s1.meta("xa3").scale_min, s1.meta("xa3").scale_max) == (1.0, 7.0)  # 뒤집기 8 − x
    assert (s2.meta("p1").scale_min, s2.meta("p1").scale_max) == (1.0, 5.0)
    assert list(s2.column("g2")) == [1.0 if v == 1.0 else 2.0 for v in s2.column("g3")]
