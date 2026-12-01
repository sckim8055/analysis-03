"""T-36 검증 표시 테스트용: 모든 골든 테스트 실행을 다시 만들고, 실행마다 골든과 대조한 우리 셀 주소를 모은다.

각 골든 테스트 모듈의 mapping 함수를 그대로 쓴다 (mapping 이 함수로 없는 Baron–Kenny·Sobel·대응표본 t 는
그 테스트와 같은 규칙으로 여기서 다시 만든다). 대조 셀 주소는 ``(표 id, 행 튜플, 열)``.

- 요인분석 sort_order: 값이 아니라 /FORMAT SORT 행 순서를 기대 표와 대조하므로 대조 셀로 센다.
- Harman: factor.pca 골든 셀(초기 고유값 1행)과 같은 값임을 확인하는 eigenvalue, percent_of_variance.
- PROCESS: 부트스트랩 열(BootSE·BootLLCI·BootULCI)을 뺀 모든 출력 토큰 (golden_data_process.block_targets).
- 검증 묶음 3·4 (S3·S4, T-51): tests/test_golden_bundles.py 의 엔진 직접 호출(engine_spss, engine_process)과
  mapping (Baron–Kenny 는 회귀 셀만 — Sobel 은 엔진에서 따로 계산되는 분석이라 S1 의 Sobel 케이스가 맡음).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

import numpy as np

import test_crosstabs as tc
import test_descriptives as td
import test_factor as tf
import test_group_tests as tg
import test_mediation_regression as tm
import test_normality as tn
import test_regression as tr
import test_reliability as trel
from golden_data import scores
from golden_data_explore import variables
from golden_data_group import INDEPENDENT, ONEWAY, PAIRED, group_data
from golden_data_factor import factor_items
from golden_data_process import BOOT_COLS, block_targets, run_result, runs
from golden_data_regression import process_block
from statcore.context import make_context
from statcore.crosstabs import crosstab
from statcore.descriptives import correlations, descriptives, frequencies
from statcore.factor import harman_single_factor
from statcore.group_tests import independent_t, oneway_anova, paired_t
from statcore.mediation_regression import baron_kenny, sobel_from_data, sobel_test
from statcore.regression import CONSTANT
from statcore.reliability import cronbach_alpha
from statcore.result import get_cell


@dataclass
class Case:
    case_id: str
    result: dict
    compared: frozenset  # {(표 id, 행 튜플, 열)}


def _ours(mapping) -> frozenset:
    return frozenset((o[0], tuple(o[1]), o[2]) for o, _t in mapping)


def _descriptives_cases() -> list[Case]:
    out = []
    for s in ("s1", "s2"):
        data = td.raw(s)
        for i, name in enumerate(td.FREQ_VARS[s], start=1):
            res = frequencies(make_context(len(data[name])), name, data[name])
            out.append(Case(f"{s} FREQUENCIES {name}", res, _ours(td._freq_mapping(res, i, name))))
        sc = scores(s)
        n = len(next(iter(sc.values())))
        out.append(Case(f"{s} DESCRIPTIVES", descriptives(make_context(n), sc), _ours(td._desc_mapping(sc))))
        out.append(Case(f"{s} CORRELATIONS", correlations(make_context(n), sc), _ours(td._corr_mapping(sc))))
    return out


def _explore_cases() -> list[Case]:
    out = []
    for s, specs in tn.RUNS.items():
        for prefix, vars_, by in specs:
            for res, exp_row in tn._run_cases(s, vars_, by):
                out.append(Case(f"{s} EXAMINE {prefix} {exp_row}", res,
                                _ours(tn._mapping(prefix, exp_row[0], exp_row))))
    return out


def _crosstabs_cases() -> list[Case]:
    out = []
    for s, (row_var, col_vars) in tc.RUNS.items():
        data = variables(s)
        for index, col_var in enumerate(col_vars, start=1):
            res = crosstab(make_context(len(data[row_var])), data[row_var], data[col_var], row_var, col_var)
            out.append(Case(f"{s} CROSSTABS {row_var}*{col_var}", res,
                            _ours(tc._mapping(res, index, row_var, col_var, data))))
    return out


def _group_cases() -> list[Case]:
    out = []
    for s, spec in INDEPENDENT.items():
        data = group_data(s)
        a, b = spec["codes"]
        for var in spec["vars"]:
            y, g = data[var], data[spec["group"]]
            res = independent_t(make_context(len(y)), y, g, a, b)
            out.append(Case(f"{s} T-TEST {var}", res, _ours(tg._independent_mapping(spec["table"], var, spec["codes"]))))
    # 대응표본: test_group_tests.test_paired_t_golden 과 같은 셀
    data = group_data("s2")
    a, b = PAIRED["s2"]["a"], PAIRED["s2"]["b"]
    res = paired_t(make_context(len(data[a])), data[a], data[b])
    compared = {("paired_statistics", (r,), c) for r in ("a", "b") for c in tg.GROUP_STAT_COLS}
    compared |= {("paired_correlation", ("a", "b"), c) for c in ("n", "r", "p")}
    compared |= {("paired_test", ("difference",), c) for c in tg.PAIRED_TEST_COLS}
    out.append(Case("s2 T-TEST PAIRS", res, frozenset(compared)))
    for s, specs in ONEWAY.items():
        data = group_data(s)
        for spec in specs:
            g = data[spec["group"]]
            labels = [str(int(c)) for c in np.unique(g)]
            for var in spec["vars"]:
                res = oneway_anova(make_context(len(data[var])), data[var], g)
                strict, loose = tg._oneway_mapping(spec["table"], var, labels)
                out.append(Case(f"{s} ONEWAY {var} BY {spec['group']}", res, _ours(strict + loose)))
    return out


def _reliability_cases() -> list[Case]:
    out = []
    for s, specs in trel.RUNS.items():
        for index, (spec, reverse, lo, hi) in enumerate(specs, start=1):
            items = trel._items(s, spec)
            res = cronbach_alpha(make_context(len(next(iter(items.values())))), items,
                                 reverse=reverse, scale_min=lo, scale_max=hi)
            out.append(Case(f"{s} RELIABILITY {index}", res, _ours(trel._mapping(index, spec))))
    return out


def _regression_cases() -> list[Case]:
    out = []
    for key, (_s, prefix, _dep, _blocks, tol, collin, durbin) in tr.RUNS.items():
        res = tr._run(key)
        mapping = tr._without_excluded(tr._reg_mapping(res, prefix, tol=tol, collin=collin, durbin=durbin),
                                       tr.EXCLUDED[key])
        out.append(Case(f"REGRESSION {key}", res, _ours(mapping)))
    return out


def _factor_cases() -> list[Case]:
    out = []
    for s, index in tf.ALL_CASES:
        res, names, k = tf._run(s, index)
        compared = set(_ours(tf._factor_mapping(index, names, len(names), k)))
        compared |= {("sort_order", (name,), "position") for name in names}  # 행 순서로 대조
        out.append(Case(f"{s} FACTOR {index}", res, frozenset(compared)))
        items, _kw, _k = factor_items(s, index)
        ha = harman_single_factor(make_context(len(next(iter(items.values())))), items)
        out.append(Case(f"{s} HARMAN {index}", ha, frozenset(
            {("harman", ("first_factor",), "eigenvalue"), ("harman", ("first_factor",), "percent_of_variance")})))
    return out


def _mediation_cases() -> list[Case]:
    """test_mediation_regression 의 Sobel·Baron–Kenny 골든과 같은 셀."""
    out = []
    for key in tm.PROCESS_RUNS:
        sc, run, x, m, y, cov = tm._inputs(key)
        n = len(sc[y])
        sob = sobel_from_data(make_context(n), sc[x], sc[m], sc[y], covariates=cov)
        sob_cells = {("sobel", ("indirect",), c) for c in ("effect", "se", "z", "p")}
        sob_cells |= {("paths", (p,), c) for p in ("a", "b") for c in ("estimate", "se")}
        out.append(Case(f"SOBEL {key}", sob, frozenset(sob_cells)))
        args = [get_cell(sob, "paths", [p], c) for p in ("a", "b") for c in ("estimate", "se")]
        out.append(Case(f"SOBEL summary {key}", sobel_test(make_context(n), *args), frozenset(sob_cells)))

        bk = baron_kenny(make_context(n), sc[x], sc[m], sc[y], (x, m, y), covariates=cov)
        cells = set()
        for step, section in tm._step_sections(m, y).items():
            for row in process_block(run, section, "Model")["rows"]:
                term = CONSTANT if row["label"] == "constant" else row["label"]
                cells |= {("coefficients", (step, term), c) for c in tm.COEF_COLS.values()}
            cells |= {("model_summary", (step,), c) for c in tm.SUMMARY_COLS.values()}
            for block in run["blocks"]:
                if block["section"] == section and block["heading"] == "Standardized coefficients":
                    cells |= {("coefficients", (step, r["label"]), "beta") for r in block["rows"]}
        out.append(Case(f"BARON-KENNY {key}", bk, frozenset(cells)))
    return out


def _process_cases() -> list[Case]:
    out = []
    for s in ("s1", "s2"):
        for run in runs(s):
            res = run_result(s, run)
            cells = set()
            for block in run["blocks"]:
                for _i, table, row, colmap in block_targets(res, block):
                    for col in block["header"]:
                        if col not in BOOT_COLS:
                            cells.add((table, tuple(row), colmap[col]))
            out.append(Case(f"{s} PROCESS {run['index']}", res, frozenset(cells)))
    return out


def _bundle_cases() -> list[Case]:
    import golden_data_bundles as gb
    import test_golden_bundles as tb

    out = []
    for s, aid in tb.SPSS_IDS:
        res = tb.engine_spss(s, aid)
        check = tb.spss_check(s, aid, res)
        out.append(Case(f"{s.upper()} {aid}", res, tb.ours_addresses(check)))
    for s, aid in tb.PROCESS_KEYS:
        res = tb.engine_process(s, aid)
        out.append(Case(f"{s.upper()} {aid}", res, tb.process_compared(res, gb.process_run(s, aid))))
    return out


@cache
def golden_cases() -> tuple[Case, ...]:
    """모든 골든 테스트 실행 (부트스트랩 없는 호출; 부트스트랩 표는 test_verified 가 따로 본다)."""
    return tuple(
        _descriptives_cases()
        + _explore_cases()
        + _crosstabs_cases()
        + _group_cases()
        + _reliability_cases()
        + _regression_cases()
        + _factor_cases()
        + _mediation_cases()
        + _process_cases()
        + _bundle_cases()
    )
