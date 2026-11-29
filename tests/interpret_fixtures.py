"""T-33 interpret 테스트용 결과 (golden/synthetic 자료로 실제 엔진을 실행해 만든다).

- 척도 점수·집단 변수·요인분석 문항은 tests/golden_data*.py 도우미를 그대로 쓴다.
- PROCESS: expected_process.json 의 모든 실행 명령. 부트스트랩 블록이 있는 실행은
  boot = 명령의 값 (5000), seed = 20261129 (티켓).
- 이름표는 테스트용 한국어 표시 이름이다 (수가 들어 있지 않게 지었다).
"""

from __future__ import annotations

from functools import cache

from golden_data import SCORES, raw, scores
from golden_data_explore import variables
from golden_data_factor import factor_items
from golden_data_group import group_data
from golden_data_process import parse_boot, parse_command, run_data, runs
from golden_data_regression import s1_moderation_variables
from statcore.context import make_context
from statcore.crosstabs import crosstab
from statcore.descriptives import correlations, descriptives
from statcore.factor import efa, harman_single_factor
from statcore.group_tests import independent_t, oneway_anova, paired_t
from statcore.mediation_regression import baron_kenny, sobel_from_data
from statcore.process import process_model
from statcore.regression import hierarchical_regression
from statcore.reliability import cronbach_alpha

GOLDEN_SEED = 20261129

LABELS = {
    # S1 척도
    "xa": "직무요구", "xb": "직무자원", "xc": "조직지원", "med": "직무열의", "wv": "자기효능감",
    "yv": "직무성과",
    # S1 집단
    "gender": "성별", "gender=1": "남성", "gender=2": "여성",
    "region": "지역", "region=1": "서울", "region=2": "경기", "region=3": "충청", "region=4": "영남",
    "agegrp": "연령대", "agegrp=1": "이십대", "agegrp=2": "삼십대", "agegrp=3": "사십대 이상",
    # S1 조절 회귀 변수
    "cxa": "직무요구(중심화)", "cwv": "자기효능감(중심화)", "cmed": "직무열의(중심화)",
    "cmedwv": "직무열의×자기효능감", "gdum": "성별 더미", "cxag": "직무요구×성별",
    # S2
    "pv": "사전 태도", "qv": "사후 태도", "ybv": "참여 의도",
    "grp": "처치 집단", "grp=1": "통제집단", "grp=2": "실험집단",
    "g3": "학년", "g3=1": "저학년", "g3=2": "중학년", "g3=3": "고학년",
    "g2": "학년 구분", "g2=1": "저학년", "g2=2": "그 밖의 학년",
}

# 문항 이름표 (숫자 대신 한글 순서)
_ORD = {"1": "가", "2": "나", "3": "다", "4": "라", "5": "마"}


def item_label(name: str) -> str:
    base = name.rstrip("0123456789r")
    num = name[len(base):].rstrip("r")
    return f"{base.upper()}-{_ORD.get(num, num)}" + ("(역)" if name.endswith("r") else "")


ITEM_LABELS = {
    name: item_label(name)
    for name in (
        "xa1 xa2 xa3 xa3r xa4 xb1 xb2 xb3 xb4 xc1 xc2 xc3 m1 m2 m3 m4 m4r m5 w1 w2 w3 w4 "
        "y1 y2 y3 y4 y5 p1 p2 p3 p4 q1 q2 q3 q4 yb1 yb2 yb3"
    ).split()
}
ALL_LABELS = {**LABELS, **ITEM_LABELS}


def _ctx(n: int, group=None, seed=None):
    return make_context(n, group=group, seed=seed)


@cache
def reliability(set_name: str) -> dict[str, dict]:
    data = raw(set_name)
    out = {}
    for name, (items, reverse, lo, hi) in SCORES[set_name].items():
        n = len(data[items[0]])
        out[name] = cronbach_alpha(_ctx(n), {i: data[i] for i in items}, reverse=reverse,
                                   scale_min=lo, scale_max=hi)
    return out


@cache
def efa_result(set_name: str, index: int) -> dict:
    items, kwargs, _k = factor_items(set_name, index)
    n = len(next(iter(items.values())))
    return efa(_ctx(n), items, **kwargs)


@cache
def harman_result(set_name: str, index: int = 1) -> dict:
    items, _kwargs, _k = factor_items(set_name, index)
    n = len(next(iter(items.values())))
    return harman_single_factor(_ctx(n), items)


@cache
def descriptives_result(set_name: str) -> dict:
    sc = scores(set_name)
    return descriptives(_ctx(len(next(iter(sc.values())))), sc)


@cache
def correlations_result(set_name: str) -> dict:
    sc = scores(set_name)
    return correlations(_ctx(len(next(iter(sc.values())))), sc)


INDEPENDENT = {"s1": ("gender", 1, 2, ("xa", "med", "yv")), "s2": ("grp", 1, 2, ("pv", "qv", "ybv"))}
ANOVA = {"s1": (("region", ("xa", "med", "yv")), ("agegrp", ("xa", "med", "yv"))),
         "s2": (("g3", ("pv", "qv", "ybv")),)}


@cache
def independent_result(set_name: str, dv: str) -> dict:
    g = group_data(set_name)
    group, a, b, _ = INDEPENDENT[set_name]
    return independent_t(_ctx(len(g[dv])), g[dv], g[group], a, b)


@cache
def paired_result() -> dict:
    g = group_data("s2")
    return paired_t(_ctx(len(g["pv"])), g["pv"], g["qv"])


@cache
def anova_result(set_name: str, group: str, dv: str) -> dict:
    g = group_data(set_name)
    return oneway_anova(_ctx(len(g[dv])), g[dv], g[group])


CROSSTABS = {"s1": ("gender", ("region", "agegrp")), "s2": ("grp", ("g3", "g2"))}


@cache
def crosstab_result(set_name: str, col: str) -> dict:
    v = variables(set_name)
    row = CROSSTABS[set_name][0]
    return crosstab(_ctx(len(v[row])), v[row], v[col], row, col)


# tests/test_regression.py 의 RUNS 와 같은 실행 (세트, 종속변수, 블록)
REGRESSION = {
    "s1_r1": ("s1", "yv", [["xa", "xb", "xc"], ["med"]]),
    "s1_r2": ("s1", "yv", [["cmed"], ["cwv"], ["cmedwv"]]),
    "s1_r3": ("s1", "med", [["cxa"], ["gdum"], ["cxag"]]),
    "s2_r1": ("s2", "ybv", [["pv"], ["qv"]]),
}


@cache
def regression_result(key: str) -> dict:
    set_name, dep, block_names = REGRESSION[key]
    data = scores(set_name)
    if set_name == "s1":
        data.update(s1_moderation_variables())
    blocks = [{nm: data[nm] for nm in names} for names in block_names]
    return hierarchical_regression(_ctx(len(data[dep])), data[dep], dep, blocks)


# tests/test_mediation_regression.py 의 PROCESS_RUNS 와 같은 변수
BK = {"s1_run1": ("s1", "xa", "med", "yv", ("xb", "xc")), "s1_run24": ("s1", "xa", "med", "yv", ()),
      "s2_run1": ("s2", "pv", "qv", "ybv", ())}


@cache
def baron_kenny_result(key: str) -> tuple[dict, dict]:
    set_name, x, m, y, cov = BK[key]
    sc = scores(set_name)
    covariates = {c: sc[c] for c in cov} or None
    n = len(sc[y])
    bk = baron_kenny(_ctx(n), sc[x], sc[m], sc[y], (x, m, y), covariates=covariates)
    sob = sobel_from_data(_ctx(n), sc[x], sc[m], sc[y], covariates=covariates)
    return bk, sob


def process_runs() -> list[tuple[str, int]]:
    return [(s, r["index"]) for s in ("s1", "s2") for r in runs(s)]


@cache
def process_result(set_name: str, index: int, **extra) -> dict:
    """expected_process.json 의 실행 (부트스트랩 블록이 있으면 boot=5000, seed=20261129)."""
    run = next(r for r in runs(set_name) if r["index"] == index)
    kwargs = parse_command(run["command"])
    if any(b.get("bootstrap") for b in run["blocks"]):
        boot, _ = parse_boot(run["command"])
        kwargs.update(boot=boot, seed=GOLDEN_SEED)
    kwargs.update(extra)
    data, group = run_data(set_name, index)
    n = next(iter(data.values())).shape[0]
    return process_model(_ctx(n, group=group), data, **kwargs)


@cache
def process_custom(model: int, boot: int = 1000, **roles) -> dict:
    """골든 실행에 없는 조합 (예: 연속형 W 의 모형 58) — S1 자료."""
    data = raw("s1")
    data.update(scores("s1"))
    n = next(iter(data.values())).shape[0]
    return process_model(_ctx(n), data, model=model, boot=boot, seed=GOLDEN_SEED, **roles)
