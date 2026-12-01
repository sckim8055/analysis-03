"""``execute``: 분석 요청 하나 → statcore 결과.

순서
1. 요청을 ``repro.normalize_request`` 로 정규화한다 (형식·기본값은 repro 하나만 정의한다).
2. 참조한 이름마다 숫자 열을 찾는다: 원자료 열, 뒤집은 문항(요청·점수의 reverse; 코드북 척도로
   min+max−값), 척도 점수(SPSS MEAN). 모르는 이름, 열 이름과 같은 점수 이름, 숫자가 아닌 열은
   오류 결과다.
3. 집단 선택 (``group``: variable == value 인 행; 결과가 비면 오류).
4. 분석 종류에 맞는 statcore 함수를 요청의 옵션으로 부른다. 결측(NaN)은 repro 가 내보내는 SPSS
   명령의 결측 규칙을 따른다 (아래 표). 엔진에 없는 옵션 값은 ``unsupported_option`` 오류 결과.
5. 결과의 ``inputs`` 를 채운다 (아래).
범주로 쓰는 변수의 서로 다른 값 수가 한도(statcore.limits)를 넘으면 엔진을 부르기 전에 오류 결과
(``too_many_categories`` / ``too_many_cells`` / ``too_many_groups``; runner.limits).

결과 ``inputs`` (결과 형식 v1 은 inputs 에 정해진 키만 허용하므로 그 키에 담는다)
- ``sample_hash``: 분석 표본 해시 (dataprep.AnalysisSample.sample_hash)
- ``model_hash``: 요청 해시 ``sha256:…`` (정규화한 요청 + group 의 정규 직렬화; 키 순서와 무관)
- ``measurement_hash``: 이 요청이 쓴 점수 정의와 뒤집은 문항 척도의 해시 (없으면 null)
- ``seed``: PROCESS 요청의 seed (그 밖에는 null)
- ``group``: ``{"var", "value"}`` 또는 null, ``n``: 분석에 들어간 사례 수 (단일 호출) 또는 집단 선택
  뒤의 행 수 (변수별로 따로 부른 결과)
- 분석 id 는 들어갈 inputs 키가 없어 첫 메시지 ``info``/``runner`` 의 detail 에 둔다
  (detail: analysis_id, request_hash, measurement_hash, type, n_sample, n_selected).

분석 종류 → statcore (결측 규칙; 표 id 규칙은 runner.compose)
- frequencies → descriptives.frequencies, 변수마다 (parts; 변수별 유효 사례)
- descriptives → descriptives.descriptives, 변수마다 부르고 합침 (merge; DESCRIPTIVES 의 변수별 결측)
- correlations → descriptives.correlations (결측이 없으면 한 번; 있으면 쌍마다 — /MISSING=PAIRWISE)
- reliability → reliability.cronbach_alpha (목록별)
- examine → normality.explore, 변수마다 (BY 이면 집단마다) (parts; /MISSING LISTWISE)
- ttest_independent → group_tests.independent_t, 변수마다 (parts; 분석별 결측.
  GROUPS=g(a b) 처럼 두 코드 밖의 사례는 빼고 warning 메시지 ``cases_outside_groups``)
- ttest_paired → group_tests.paired_t, 쌍마다 (parts; 쌍별 결측)
- oneway → group_tests.oneway_anova, 변수마다 (parts; 분석별 결측)
- crosstabs → crosstabs.crosstab, 행×열 변수 쌍마다 (parts; 표별 결측)
- regression → regression.hierarchical_regression (/MISSING LISTWISE)
- moderated_regression → 같은 함수. X, W 를 AGGREGATE 처럼 (집단 선택 뒤) 결측이 아닌 값의 평균으로
  중심화하거나 상수를 빼고, 곱항을 만든 뒤 세 블록 (목록별). 항 이름: 중심화 ``c_<x>``,
  상수 빼기 ``d_<x>``, 그대로 ``<x>``, 곱항 ``<항1>×<항2>``.
- factor → factor.efa (주성분, 베리맥스, ITERATE(25); 목록별)
- harman → factor.harman_single_factor (목록별; 기준 50% 는 엔진 기본값 — 요청에 필드 없음)
- process → process.process_model (boot·seed 그대로; 목록별 — PROCESS 와 같음)
- baron_kenny → mediation_regression.baron_kenny + sobel_from_data (merge). SPSS 의 REGRESSION
  세 개는 각자 목록별 결측이므로, 세 회귀의 사례가 결측 때문에 서로 달라지면 ``unsupported_missing``.
regression·moderated_regression 의 collin=False 이면 SPSS 가 내지 않는 공선성 진단 표와 공차·VIF 셀,
durbin=False 이면 Durbin–Watson 셀을 결과에서 뺀다 (엔진은 항상 계산하지만 신택스가 요청하지 않음).

검증 표시 (T-39; 합치는 규칙은 runner.compose)
statcore 결과의 verification 과 표·셀 표시는 그대로 옮긴다. runner 가 직접 계산하거나 바꾼 것은
골든 runner 케이스(tests/test_runner_golden.py)가 그 경로를 대조했을 때만 verified 로 남기고 근거를
basis 에 덧붙이며, 그 밖에는 해당 부분(또는 전체)을 unverified 로 하고 이유를 적는다.
- 결측 사례 빼기 (모든 결측 규칙), 두 집단 코드 밖 사례 빼기, 결측 문항이 있는 척도 점수(SPSS MEAN),
  쌍별 결측 상관 행렬: 골든 자료에 결측·코드 밖 값이 없으므로 unverified.
- 셀 빼기 (collin, durbin): (True, False) 는 S1 REGRESSION 2, (False, False) 는 S1 REGRESSION 3 으로 확인.
  (False, True) 는 unverified.
- 조절 항: (x center, w center) 는 S1 REGRESSION 2, (x center, w subtract) 는 S1 REGRESSION 3 으로 확인
  (상수 값은 같은 계산이라 갈래로 나누지 않음). 집단 선택 뒤의 중심화는 (x center, w center) 만 검증 묶음 3
  (S3 C10·C11: 집단 안 평균으로 중심화) 으로 확인. 그 밖의 조합은 unverified.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping

import numpy as np

import statcore
from dataprep.canonical import canonical_bytes, sha256_hex
from repro.errors import ReproError
from repro.syntax import ANALYSIS_TYPES, normalize_request, referenced_variables, reversed_items
from runner.compose import Part, Plan, build, error_result
from runner.limits import check_categories
from runner.resolve import Data, RunnerError, normalize_scores
from statcore.context import make_context
from statcore.crosstabs import crosstab
from statcore.descriptives import correlations, descriptives, frequencies
from statcore.factor import efa, harman_single_factor
from statcore.group_tests import independent_t, oneway_anova, paired_t
from statcore.mediation_regression import baron_kenny, sobel_from_data
from statcore.normality import explore
from statcore.process import process_model
from statcore.regression import hierarchical_regression
from statcore.reliability import cronbach_alpha
from statcore.result import ResultBuilder

RESULT_TYPES = ANALYSIS_TYPES
REQUEST_FORMAT = "runner.request.v1"
MEASUREMENT_FORMAT = "runner.measurement.v1"
ENGINE_OPTION_KEYS = frozenset({"engine_version", "lock_hash", "progress"})
_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,32}")

# 엔진에 옵션이 없어 고정된 값 (요청이 다른 값을 쓰면 unsupported_option)
FIXED_CI = 0.95  # group_tests: t 검정 신뢰구간
FIXED_ONEWAY_ALPHA = 0.05  # group_tests.oneway_anova: 사후검정 ALPHA

# /STATISTICS 에 COLLIN TOL 이 없으면 SPSS 가 내지 않는 셀 (제외된 변수의 허용 오차는 항상 나옴)
TOL_ONLY = frozenset({("coefficients", "tolerance"), ("coefficients", "vif"),
                      ("excluded_variables", "vif"), ("excluded_variables", "min_tolerance")})

# ---------------------------------------------------------------------------
# 검증 표시 (T-39): runner 가 직접 계산하거나 바꾼 것 (runner.compose 가 결과의 verification 에 반영)
# 골든 근거는 tests/test_runner_golden.py 의 케이스뿐이다 (.sav → runner.execute → SPSS 기대값).
# ---------------------------------------------------------------------------
R_MISSING = ("결측 사례를 runner 가 뺌 (규칙 {rule}, 변수 {variables}, {excluded}사례) — 골든 자료에 결측이 "
             "없어 이 결측 규칙 경로는 SPSS 와 대조되지 않음")
R_OUTSIDE = ("두 집단 코드 밖의 사례 {excluded}개를 runner 가 뺌 (T-TEST GROUPS={group}({a} {b})) — 골든 자료의 "
             "집단 변수에는 두 코드 밖의 값이 없어 이 경로는 대조되지 않음")
R_SCORE_MISSING = ("척도 점수 {name} 을 결측 문항이 있는 행 {rows}개에서 runner 가 SPSS MEAN(결측이 아닌 문항의 "
                   "평균)으로 계산함 — 골든 자료에 결측 문항이 없어 이 경로는 대조되지 않음 (결측 문항이 없으면 "
                   "Σ/k 로 골든 COMPUTE MEAN 과 같은 값)")
R_PAIRWISE = ("runner 가 쌍마다 따로 계산해 합친 상관 행렬 (/MISSING=PAIRWISE, 대각선 N 은 변수별 유효 사례 수) — "
              "골든 CORRELATIONS 는 결측이 없는 자료라 이 경로는 대조되지 않음")
R_OMITTED = ("runner 가 뺀 셀 조합 collin={collin}, durbin={durbin} 은 골든 REGRESSION 에 없음 (골든: "
             "collin·durbin 모두 켬, collin=True·durbin=False, 둘 다 끔) — 빠진 셀이 SPSS 출력과 같은지 대조되지 않음")
# (collin, durbin) → 근거. 셀을 뺀 runner 결과가 SPSS 출력의 수치 셀을 모두 덮고 그 밖의 셀이 없음을 확인한 케이스.
OMITTED_VERIFIED = {
    (True, False): ("runner 가 Durbin–Watson 셀을 뺌 (/RESIDUALS DURBIN 없음): 골든 S1 REGRESSION 2 의 SPSS 출력과 "
                    "같은 셀 구성임을 확인 (tests/test_runner_golden.py s1_moderated_med_wv)"),
    (False, False): ("runner 가 공선성 진단·공차·VIF 와 Durbin–Watson 셀을 뺌 (COLLIN TOL·DURBIN 없음): 골든 "
                     "S1 REGRESSION 3 의 SPSS 출력과 같은 셀 구성임을 확인 (tests/test_runner_golden.py "
                     "s1_moderated_xa_gender)"),
}
# 조절 회귀에서 runner 가 만드는 항 (x 변환, w 변환) → 근거. 집단 선택·결측이 없는 실행만 골든에 있다.
MODERATION_VERIFIED = {
    ("center", "center"): ("runner 의 평균중심화(AGGREGATE MEAN)·곱항: 골든 S1 REGRESSION 2 "
                           "(cmed, cwv, cmedwv; tests/test_runner_golden.py s1_moderated_med_wv)"),
    ("center", "subtract"): ("runner 의 평균중심화(AGGREGATE MEAN)·상수 빼기·곱항: 골든 S1 REGRESSION 3 "
                             "(cxa, gdum = gender − 1, cxag; tests/test_runner_golden.py s1_moderated_xa_gender)"),
}
R_MODERATION = ("runner 가 만든 조절 항 (x {x}, w {w}) 은 골든 조절 회귀에 없는 조합 (골든: x center·w center, "
                "x center·w subtract) — 대조되지 않음")
R_MODERATION_GROUP = ("집단 선택 뒤에 runner 가 만든 조절 항 (x {x}, w {w}) — 골든의 집단 선택 조절 회귀는 "
                      "x center·w center 뿐이라 이 경로는 대조되지 않음")
# 집단 선택(SELECT IF) 뒤의 조절 항 (x 변환, w 변환) → 근거. AGGREGATE 평균이 고른 집단 안의 평균인지 확인한 케이스.
MODERATION_GROUP_VERIFIED = {
    ("center", "center"): ("집단 선택 뒤 runner 의 집단 안 평균중심화(DATASET COPY·SELECT IF 뒤 AGGREGATE MEAN)·곱항: "
                           "골든 S3 C10 (gender = 1), C11 (gender = 2) (tests/test_golden_bundles.py)"),
}


# ---------------------------------------------------------------------------
# 해시
# ---------------------------------------------------------------------------
def _normalize_group(group: object) -> dict | None:
    if group is None:
        return None
    if not isinstance(group, Mapping) or set(group) != {"variable", "value"}:
        raise RunnerError("invalid_group", {"problem": "group 은 {variable, value}"})
    var, value = group["variable"], group["value"]
    if not isinstance(var, str) or var == "":
        raise RunnerError("invalid_group", {"problem": "group.variable 은 열 이름"})
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise RunnerError("invalid_group", {"problem": "group.value 는 유한한 숫자 코드"})
    return {"variable": var, "value": float(value)}


def _hash(obj) -> str:
    return "sha256:" + sha256_hex(canonical_bytes(obj))


def request_hash(request: Mapping, group: Mapping | None = None) -> str:
    """정규화한 요청과 group 의 해시 (키 순서·int/float 표기와 무관). 잘못된 요청은 ReproError."""
    return _hash({"format": REQUEST_FORMAT, "request": normalize_request(request), "group": _normalize_group(group)})


# ---------------------------------------------------------------------------
# 결측
# ---------------------------------------------------------------------------
def _complete(arrays: Mapping[str, np.ndarray]) -> np.ndarray:
    n = len(next(iter(arrays.values())))
    keep = np.ones(n, dtype=bool)
    for arr in arrays.values():
        keep &= ~np.isnan(arr)
    return keep


def _listwise(arrays: dict[str, np.ndarray], plan: Plan, rule: str, part: int | None = None,
              mark: int | None = None) -> tuple[dict[str, np.ndarray], int]:
    """결측(NaN) 사례를 뺀다. 뺀 사례가 있으면 경고 메시지와 미검증 표시 (부분 mark 또는 part; 없으면 전체)."""
    keep = _complete(arrays)
    excluded = int((~keep).sum())
    if excluded:
        detail = {"rule": rule, "variables": list(arrays), "excluded": excluded}
        if part is not None:
            detail["part"] = part
        plan.messages.append({"level": "warning", "code": "missing_cases_excluded", "detail": detail})
        plan.unverified.append((mark if mark is not None else part,
                                R_MISSING.format(rule=rule, excluded=excluded, variables=", ".join(arrays))))
        arrays = {k: v[keep] for k, v in arrays.items()}
    return arrays, int(keep.sum())


def _unsupported(option: str, value, supported) -> RunnerError:
    return RunnerError("unsupported_option", {"option": option, "value": value, "supported": supported})


def _code(value: float):
    return int(value) if float(value).is_integer() else float(value)


# ---------------------------------------------------------------------------
# 분석 종류별 처리 (요청, 자료, ctx 만들기) → Plan
# ---------------------------------------------------------------------------
Ctx = Callable[..., dict]


def _frequencies(r, data: Data, ctx: Ctx, opts) -> Plan:
    plan = Plan("parts", [])
    for i, name in enumerate(r["variables"], start=1):
        arrays, n = _listwise({name: data.var(name)}, plan, "variable", i)
        plan.parts.append(Part(frequencies(ctx(n), name, arrays[name]), {"variable": name}))
    return plan


def _descriptives(r, data: Data, ctx: Ctx, opts) -> Plan:
    plan = Plan("merge", [])
    for i, name in enumerate(r["variables"], start=1):
        arrays, n = _listwise({name: data.var(name)}, plan, "variable", mark=i)
        plan.parts.append(Part(descriptives(ctx(n), arrays), {"variable": name}))
    return plan


def _correlations(r, data: Data, ctx: Ctx, opts) -> Plan:
    names = r["variables"]
    arrays = {name: data.var(name) for name in names}
    if bool(_complete(arrays).all()):
        return Plan("single", [Part(correlations(ctx(data.n), arrays))])
    # /MISSING=PAIRWISE: 쌍마다 두 변수가 모두 있는 사례로 계산, 대각선 N 은 그 변수의 유효 사례 수.
    plan = Plan("single", [])
    pair_results = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            sub, n = _listwise({a: arrays[a], b: arrays[b]}, plan, "pairwise")
            res = correlations(ctx(n), sub)
            if res["status"] == "error":
                plan.parts.append(Part(res, {"pair": [a, b]}))
                return plan
            pair_results[(a, b)] = res
    first = next(iter(pair_results.values()))
    builder = ResultBuilder(first["analysis"], first["engine"], ctx(data.n)["inputs"],
                            {**first["options"], "missing": "pairwise"})
    table = first["tables"][0]
    builder.set_spss_table(table["id"], table["spss_table"])
    for (a, b), res in pair_results.items():
        for cell in res["tables"][0]["cells"]:
            if cell["row"] in ([a, b], [b, a]):
                builder.add_cell(table["id"], cell["row"], cell["col"], cell["value"], cell["kind"],
                                 cell.get("p_ref"), cell.get("reason"))
    for a in names:
        diag = next(c for c in first["tables"][0]["cells"] if c["row"][0] == c["row"][1] and c["col"] == "p")
        builder.add_cell(table["id"], [a, a], "r", 1.0, "statistic", p_ref="p")
        builder.add_cell(table["id"], [a, a], "p", None, "p", reason=diag["reason"])
        builder.add_cell(table["id"], [a, a], "n", int((~np.isnan(arrays[a])).sum()), "n")
    builder.set_verification("unverified", [], reason=R_PAIRWISE)
    plan.parts.append(Part(builder.build()))
    return plan


def _item_scale(r, data: Data) -> tuple[float, float]:
    """statcore 의 reverse 인자와 함께 넘길 척도 (statcore 는 척도 하나만 받는다).

    뒤집는 문항이 있으면 그 문항들의 코드북 척도 (서로 다르면 unsupported_option).
    없으면 문항들의 공통 척도 (서로 다르면 statcore 기본값 1–5; 뒤집지 않으므로 계산에 쓰이지 않음).
    """
    names = r["reverse"] or r["items"]
    scales = {data.scale(n) for n in names}
    if len(scales) == 1:
        return scales.pop()
    if r["reverse"]:
        raise _unsupported("reverse", list(r["reverse"]), "척도가 같은 문항만 함께 뒤집을 수 있음")
    return 1.0, 5.0


def _items(r, data: Data, plan: Plan) -> tuple[dict[str, np.ndarray], int, tuple[float, float]]:
    """문항 분석의 문항 (원값; 뒤집기는 statcore 의 reverse 로) — 목록별 결측."""
    arrays = {name: data.item(name, ()) for name in r["items"]}
    lo, hi = _item_scale(r, data)
    arrays, n = _listwise(arrays, plan, "listwise")
    return arrays, n, (lo, hi)


def _reliability(r, data: Data, ctx: Ctx, opts) -> Plan:
    plan = Plan("single", [])
    items, n, (lo, hi) = _items(r, data, plan)
    plan.parts.append(Part(cronbach_alpha(ctx(n), items, reverse=list(r["reverse"]), scale_min=lo, scale_max=hi),
                           {"scale_name": r["scale_name"]}))
    return plan


def _factor(r, data: Data, ctx: Ctx, opts) -> Plan:
    plan = Plan("single", [])
    items, n, (lo, hi) = _items(r, data, plan)
    if r["factors"] is not None:
        kw = {"n_factors": r["factors"]}
    else:
        kw = {"min_eigenvalue": r["mineigen"]}
    plan.parts.append(Part(efa(ctx(n), items, rotation="varimax", max_iter=25, reverse=list(r["reverse"]),
                               scale_min=lo, scale_max=hi, **kw)))
    return plan


def _harman(r, data: Data, ctx: Ctx, opts) -> Plan:
    plan = Plan("single", [])
    items, n, (lo, hi) = _items(r, data, plan)
    plan.parts.append(Part(harman_single_factor(ctx(n), items, reverse=list(r["reverse"]), scale_min=lo, scale_max=hi)))
    return plan


def _examine(r, data: Data, ctx: Ctx, opts) -> Plan:
    plan = Plan("parts", [])
    names = list(r["variables"]) + ([r["by"]] if r["by"] is not None else [])
    arrays, _n = _listwise({name: data.var(name) for name in names}, plan, "listwise")
    for var in r["variables"]:
        x = arrays[var]
        if r["by"] is None:
            plan.parts.append(Part(explore(ctx(len(x)), x, var), {"variable": var}))
            continue
        g = arrays[r["by"]]
        for value in np.unique(g):
            sub = x[g == value]
            group = {"var": r["by"], "value": float(value)}
            plan.parts.append(Part(explore(ctx(len(sub), group=group), sub, var),
                                   {"variable": var, "by": r["by"], "value": float(value)}))
    return plan


def _ttest_independent(r, data: Data, ctx: Ctx, opts) -> Plan:
    if r["ci"] != FIXED_CI:
        raise _unsupported("ci", r["ci"], [FIXED_CI])
    plan = Plan("parts", [])
    a, b = r["values"]
    g_all = data.var(r["group"])
    for i, var in enumerate(r["variables"], start=1):
        arrays, _n = _listwise({var: data.var(var), r["group"]: g_all}, plan, "analysis", i)
        y, g = arrays[var], arrays[r["group"]]
        inside = (g == a) | (g == b)
        outside = int((~inside).sum())
        if outside:
            plan.messages.append({"level": "warning", "code": "cases_outside_groups",
                                  "detail": {"part": i, "group": r["group"], "values": [a, b], "excluded": outside}})
            plan.unverified.append((i, R_OUTSIDE.format(excluded=outside, group=r["group"], a=_code(a), b=_code(b))))
            y, g = y[inside], g[inside]
        plan.parts.append(Part(independent_t(ctx(len(y)), y, g, _code(a), _code(b)), {"variable": var}))
    return plan


def _ttest_paired(r, data: Data, ctx: Ctx, opts) -> Plan:
    if r["ci"] != FIXED_CI:
        raise _unsupported("ci", r["ci"], [FIXED_CI])
    plan = Plan("parts", [])
    for i, (a, b) in enumerate(r["pairs"], start=1):
        arrays, n = _listwise({"a": data.var(a), "b": data.var(b)}, plan, "analysis", i)
        plan.parts.append(Part(paired_t(ctx(n), arrays["a"], arrays["b"]), {"pair": [a, b]}))
    return plan


def _oneway(r, data: Data, ctx: Ctx, opts) -> Plan:
    if r["alpha"] != FIXED_ONEWAY_ALPHA:
        raise _unsupported("alpha", r["alpha"], [FIXED_ONEWAY_ALPHA])
    plan = Plan("parts", [])
    g_all = data.var(r["factor"])
    for i, var in enumerate(r["variables"], start=1):
        arrays, n = _listwise({var: data.var(var), r["factor"]: g_all}, plan, "analysis", i)
        plan.parts.append(Part(oneway_anova(ctx(n), arrays[var], arrays[r["factor"]]),
                               {"variable": var, "factor": r["factor"]}))
    return plan


def _crosstabs(r, data: Data, ctx: Ctx, opts) -> Plan:
    plan = Plan("parts", [])
    i = 0
    for row in r["rows"]:
        for col in r["columns"]:
            i += 1
            if row == col:
                raise RunnerError("invalid_request", {"field": "columns", "problem": "행 변수와 열 변수가 같음",
                                                      "name": row})
            arrays, n = _listwise({row: data.var(row), col: data.var(col)}, plan, "table", i)
            plan.parts.append(Part(crosstab(ctx(n), arrays[row], arrays[col], row, col), {"row": row, "column": col}))
    return plan


def _display_drop(collin: bool, durbin: bool):
    def drop(tid: str, row: list, col: str) -> bool:
        if not collin and (tid == "collinearity_diagnostics" or (tid, col) in TOL_ONLY):
            return True
        return not durbin and tid == "model_summary" and col == "durbin_watson"
    return None if collin and durbin else drop


def _omitted_message(collin: bool, durbin: bool) -> list[dict]:
    if collin and durbin:
        return []
    return [{"level": "info", "code": "omitted_cells",
             "detail": {"collin": collin, "durbin": durbin,
                        "reason": "신택스가 요청하지 않는 SPSS 출력 (COLLIN TOL / DURBIN) 의 셀을 뺌"}}]


def _display_plan(r) -> Plan:
    """회귀 Plan: 신택스가 요청하지 않는 셀 빼기와 그 검증 표시."""
    collin, durbin = r["collin"], r["durbin"]
    plan = Plan("single", [], drop=_display_drop(collin, durbin), messages=_omitted_message(collin, durbin))
    if not (collin and durbin):
        if (collin, durbin) in OMITTED_VERIFIED:
            plan.basis.append(OMITTED_VERIFIED[(collin, durbin)])
        else:
            plan.unverified.append((None, R_OMITTED.format(collin=collin, durbin=durbin)))
    return plan


def _regression(r, data: Data, ctx: Ctx, opts) -> Plan:
    plan = _display_plan(r)
    names = [r["dv"], *(v for blk in r["blocks"] for v in blk)]
    arrays, n = _listwise({name: data.var(name) for name in names}, plan, "listwise")
    blocks = [{name: arrays[name] for name in blk} for blk in r["blocks"]]
    plan.parts.append(Part(hierarchical_regression(ctx(n), arrays[r["dv"]], r["dv"], blocks)))
    return plan


def _transform_kind(tr) -> str:
    return tr if isinstance(tr, str) else "subtract"


def _moderated(r, data: Data, ctx: Ctx, opts) -> Plan:
    plan = _display_plan(r)
    path = (_transform_kind(r["x_transform"]), _transform_kind(r["w_transform"]))
    if path in MODERATION_VERIFIED:
        plan.basis.append(MODERATION_VERIFIED[path])
    else:
        plan.unverified.append((None, R_MODERATION.format(x=path[0], w=path[1])))
    if "center" in path and ctx(data.n)["inputs"]["group"] is not None:
        if path in MODERATION_GROUP_VERIFIED:
            plan.basis.append(MODERATION_GROUP_VERIFIED[path])
        else:
            plan.unverified.append((None, R_MODERATION_GROUP.format(x=path[0], w=path[1])))
    terms: dict[str, tuple[str, np.ndarray]] = {}
    info: dict[str, dict] = {}
    for role in ("x", "w"):
        src = r[role]
        values = data.var(src)  # 집단 선택 뒤의 행 (AGGREGATE 는 SELECT IF 뒤에 실행됨)
        tr = r[f"{role}_transform"]
        if tr == "none":
            terms[role] = (src, values)
            info[role] = {"source": src, "transform": "none", "term": src}
        elif tr == "center":
            valid = values[~np.isnan(values)]
            if valid.size == 0:
                raise RunnerError("all_missing", {"variable": src})
            mean = valid.sum() / valid.shape[0]  # AGGREGATE MEAN: 결측이 아닌 값의 평균
            terms[role] = (f"c_{src}", values - mean)
            info[role] = {"source": src, "transform": "center", "mean": float(mean), "term": f"c_{src}"}
        else:
            c = tr["subtract"]
            terms[role] = (f"d_{src}", values - c)
            info[role] = {"source": src, "transform": "subtract", "constant": c, "term": f"d_{src}"}
    (xn, xv), (wn, wv) = terms["x"], terms["w"]
    pn = f"{xn}×{wn}"
    info["product"] = {"term": pn, "factors": [xn, wn]}
    plan.messages.append({"level": "info", "code": "moderation_terms", "detail": info})
    arrays, n = _listwise({r["dv"]: data.var(r["dv"]), xn: xv, wn: wv, pn: xv * wv}, plan, "listwise")
    blocks = [{xn: arrays[xn]}, {wn: arrays[wn]}, {pn: arrays[pn]}]
    plan.parts.append(Part(hierarchical_regression(ctx(n), arrays[r["dv"]], r["dv"], blocks)))
    return plan


def _process(r, data: Data, ctx: Ctx, opts) -> Plan:
    plan = Plan("single", [])
    arrays, n = _listwise({name: data.var(name) for name in referenced_variables(r)}, plan, "listwise")
    res = process_model(
        ctx(n), arrays, model=r["model"], y=r["y"], x=r["x"], m=list(r["m"]), w=r["w"], z=r["z"],
        cov=list(r["cov"]), center=r["center"], mcw=r["mcw"], moments=int(r["moments"]), conf=r["conf"],
        total=int(r["total"]), normal=int(r["normal"]), stand=int(r["stand"]), jn=int(r["jn"]),
        contrast=r["contrast"], boot=r["boot"] or 0, seed=r["seed"], progress=opts.get("progress"),
    )
    plan.parts.append(Part(res))
    return plan


def _baron_kenny(r, data: Data, ctx: Ctx, opts) -> Plan:
    plan = Plan("merge", [])
    x, m, y, cov = r["x"], r["m"], r["y"], list(r["cov"])
    full = {name: data.var(name) for name in [x, m, y, *cov]}
    # SPSS 의 세 REGRESSION 은 각자 목록별 결측: 사례 집합이 같을 때만 한 표본으로 계산할 수 있다.
    sets = [_complete({k: full[k] for k in names}) for names in ([m, x, *cov], [y, x, *cov], [y, x, m, *cov])]
    if not (np.array_equal(sets[0], sets[1]) and np.array_equal(sets[1], sets[2])):
        raise RunnerError("unsupported_missing", {
            "problem": "세 회귀(M~X, Y~X, Y~X+M)의 목록별 사례가 결측 때문에 서로 다름",
            "n_by_regression": [int(s.sum()) for s in sets]})
    arrays, n = _listwise(full, plan, "listwise")
    covs = {c: arrays[c] for c in cov}
    bk = baron_kenny(ctx(n), arrays[x], arrays[m], arrays[y], (x, m, y), covariates=covs,
                     compare=r["compare"], alpha=r["alpha"])
    sobel = sobel_from_data(ctx(n), arrays[x], arrays[m], arrays[y], covariates=covs, order=r["sobel_order"])
    plan.parts = [Part(bk, {"part": "baron_kenny"}), Part(sobel, {"part": "sobel"}, equations=False)]
    if bk["status"] == "ok" and sobel["status"] == "ok":
        plan.options = {"baron_kenny": bk["options"], "sobel": sobel["options"]}
    return plan


HANDLERS: dict[str, Callable[..., Plan]] = {
    "frequencies": _frequencies,
    "descriptives": _descriptives,
    "correlations": _correlations,
    "reliability": _reliability,
    "examine": _examine,
    "ttest_independent": _ttest_independent,
    "ttest_paired": _ttest_paired,
    "oneway": _oneway,
    "crosstabs": _crosstabs,
    "regression": _regression,
    "moderated_regression": _moderated,
    "factor": _factor,
    "harman": _harman,
    "process": _process,
    "baron_kenny": _baron_kenny,
}
assert set(HANDLERS) == set(ANALYSIS_TYPES), "repro.syntax.ANALYSIS_TYPES 의 모든 종류를 처리해야 함"


# ---------------------------------------------------------------------------
# 진입점
# ---------------------------------------------------------------------------
def _engine_options(engine_options: Mapping | None) -> dict:
    """호출자(프로그램) 설정. 잘못되면 예외 (사용자 입력 문제가 아님)."""
    opts = dict(engine_options or {})
    unknown = sorted(set(opts) - ENGINE_OPTION_KEYS)
    if unknown:
        raise ValueError(f"알 수 없는 engine_options: {unknown}")
    opts.setdefault("engine_version", statcore.__version__)
    opts.setdefault("lock_hash", "")
    if not isinstance(opts["engine_version"], str) or not isinstance(opts["lock_hash"], str):
        raise TypeError("engine_version, lock_hash 는 문자열")
    if opts.get("progress") is not None and not callable(opts["progress"]):
        raise TypeError("progress 는 호출할 수 있는 객체")
    return opts


def _measurement(r: dict, data: Data, score_defs: list[dict]) -> str | None:
    names = referenced_variables(r)
    used = [s for s in score_defs if s["name"] in names]
    reverse = sorted({*reversed_items(r), *(i for s in used for i in s["reverse"])})
    if not used and not reverse:
        return None
    scales = {name: list(data.scale(name)) for name in reverse}
    return _hash({"format": MEASUREMENT_FORMAT, "scores": used, "reverse_scales": scales})


def execute(sample, scores, analysis: Mapping, *, engine_options: Mapping | None = None) -> dict:
    """분석 요청 하나를 실행해 결과 형식 v1 dict 를 돌려준다 (사용자 문제는 status "error" 결과).

    sample: dataprep.AnalysisSample. scores: [{"name", "items", "reverse"}] (repro 와 같은 목록).
    analysis: {"id", "request", "group"?: {"variable", "value"}}.
    engine_options: {"engine_version", "lock_hash", "progress"} (모두 선택; progress 는 PROCESS 부트스트랩).
    """
    opts = _engine_options(engine_options)
    engine = {"version": opts["engine_version"], "lock_hash": opts["lock_hash"]}
    inputs = {"sample_hash": sample.sample_hash, "measurement_hash": None, "model_hash": None,
              "n": sample.n, "group": None, "seed": None}
    message: dict = {"analysis_id": None, "request_hash": None, "measurement_hash": None, "type": None,
                     "n_sample": sample.n, "n_selected": None}

    # ---- 분석 항목 ----
    if not isinstance(analysis, Mapping):
        return error_result("runner", engine, inputs, message, "invalid_analysis", {"problem": "분석 항목은 dict"})
    extra = sorted(set(analysis) - {"id", "request", "group"})
    if extra:
        return error_result("runner", engine, inputs, message, "invalid_analysis", {"fields": extra})
    aid = analysis.get("id")
    if not isinstance(aid, str) or not _ID_RE.fullmatch(aid):
        return error_result("runner", engine, inputs, message, "invalid_analysis_id",
                            {"problem": "분석 id 는 영문·숫자·_·- 1~32자"})
    message["analysis_id"] = aid
    try:
        r = normalize_request(analysis.get("request"))
    except ReproError as exc:
        return error_result("runner", engine, inputs, message, exc.code, {"message": exc.message, **exc.details})
    kind = r["type"]
    message["type"] = kind
    analysis_name = f"runner.{kind}"
    try:
        group = _normalize_group(analysis.get("group"))
    except RunnerError as exc:
        return error_result(analysis_name, engine, inputs, message, exc.code, exc.detail)
    rh = _hash({"format": REQUEST_FORMAT, "request": r, "group": group})
    seed = r["seed"] if kind == "process" else None
    inputs.update(model_hash=rh, seed=seed,
                  group=None if group is None else {"var": group["variable"], "value": group["value"]})
    message["request_hash"] = rh

    try:
        score_defs = normalize_scores(scores, sample)
        data = Data(sample, score_defs)
        names = referenced_variables(r)
        data.check_known(names + ([group["variable"]] if group else []))
        mh = _measurement(r, data, score_defs)
        inputs["measurement_hash"] = mh
        message["measurement_hash"] = mh
        if group is not None:
            data.select_group(group["variable"], group["value"])
        inputs["n"] = data.n
        message["n_selected"] = data.n
        check_categories(r, data)  # T-43: 범주 수 한도 (엔진을 부르기 전에)

        def ctx(n: int, group: dict | None = None) -> dict:
            return make_context(n, engine_version=engine["version"], lock_hash=engine["lock_hash"],
                                sample_hash=inputs["sample_hash"], measurement_hash=inputs["measurement_hash"],
                                model_hash=rh, group=group or inputs["group"], seed=seed)

        plan = HANDLERS[kind](r, data, ctx, opts)
        for name in names:
            rows = data.partial_missing(name) if data.is_score(name) else 0
            if rows:
                plan.unverified.append((None, R_SCORE_MISSING.format(name=name, rows=rows)))
    except RunnerError as exc:
        return error_result(analysis_name, engine, inputs, message, exc.code, exc.detail)

    if plan.mode == "single":
        inputs = dict(plan.parts[0].result["inputs"])
    return build(plan, engine, inputs, message)
