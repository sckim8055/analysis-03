"""T-19 신택스 생성기 ↔ 골든 신택스 (golden_s1.sps, golden_s2.sps) 대조.

별칭 지도는 골든의 변수 이름과 같게 직접 지정한다. 비교는 정규화(공백 접기, 줄바꿈 무시,
따옴표 밖 대소문자 무시) 후 문자열이 같아야 한다.

마지막 테스트는 골든 두 파일의 모든 명령이 생성 명령 중 하나와 같은지(또는 아래 예외 목록에
이유와 함께 있는지) 확인한다. 예외
- CD: 생성하지 않는다 (티켓: 사용자가 직접 입력해 실행).
- S1 P24 process (/boot=0 /normal=1 /total=1): 옵션 순서만 다르다. 생성기는 골든 나머지 명령과
  같은 순서(total, normal, boot)로 쓰므로 순서를 무시한 옵션 집합으로 대조한다.
- S2 CORRELATIONS (/MISSING 없음): 티켓 형식대로 항상 /MISSING=PAIRWISE 를 쓴다.
  CORRELATIONS 의 기본값이 PAIRWISE 이므로 같은 결과다. /MISSING=PAIRWISE 를 뺀 문자열로 대조한다.
"""

from __future__ import annotations

import pytest

from repro.aliases import AliasMap
from repro.errors import ReproError
from repro.syntax import (
    INSERT_PROCESS,
    analysis_commands,
    group_block,
    moderation_plan,
    moderation_prep,
    normalize_request,
    open_data,
    recode_into,
    reverse_compute,
    score_compute,
)
from repro_fixtures import GOLDEN_S1, GOLDEN_S2, golden_commands, normalize

S1_COLUMNS = (
    [f"xa{i}" for i in range(1, 5)] + [f"xb{i}" for i in range(1, 5)] + [f"xc{i}" for i in range(1, 4)]
    + [f"m{i}" for i in range(1, 6)] + [f"w{i}" for i in range(1, 5)] + [f"y{i}" for i in range(1, 6)]
    + ["gender", "agegrp", "region", "nrm1", "nrm2", "nrm3"]
)
S1_SCORES = ["xa", "xb", "xc", "med", "wv", "yv", "xall"]
S1 = AliasMap({c: c for c in S1_COLUMNS}, {"xa3": "xa3r", "m4": "m4r"}, {s: s for s in S1_SCORES})
S2_COLUMNS = [f"p{i}" for i in range(1, 5)] + [f"q{i}" for i in range(1, 5)] + ["yb1", "yb2", "yb3", "grp", "g3", "g2"]
S2 = AliasMap({c: c for c in S2_COLUMNS}, {}, {s: s for s in ["pv", "qv", "ybv"]})

ITEMS_ALL = S1_COLUMNS[:25]
ITEMS_X = S1_COLUMNS[:11]
SEED = 20261129

# (골든 세트, 요청)
S1_CASES = [
    # A. 요인분석
    {"type": "factor", "items": ITEMS_ALL, "reverse": ["xa3", "m4"], "mineigen": 1},
    {"type": "factor", "items": ITEMS_X, "reverse": ["xa3"]},
    {"type": "factor", "items": ITEMS_X},
    {"type": "factor", "items": ITEMS_X, "reverse": ["xa3"], "factors": 2},
    {"type": "factor", "items": ITEMS_X, "reverse": ["xa3"], "factors": 4},
    {"type": "factor", "items": ITEMS_ALL, "reverse": ["xa3", "m4"], "mineigen": 0.5},
    {"type": "factor", "items": ["m1", "m2", "m3", "m4", "m5"], "reverse": ["m4"]},
    # B. 신뢰도
    {"type": "reliability", "items": ["xa1", "xa2", "xa3", "xa4"], "reverse": ["xa3"], "scale_name": "xa"},
    {"type": "reliability", "items": ["xa1", "xa2", "xa3", "xa4"], "scale_name": "xa_raw"},
    {"type": "reliability", "items": ["xc1", "xc2", "xc3"], "scale_name": "xc"},
    {"type": "reliability", "items": ["m1", "m2", "m3", "m4", "m5"], "reverse": ["m4"], "scale_name": "med"},
    # C.
    {"type": "frequencies", "variables": ["gender", "agegrp", "region", "xa1"]},
    {"type": "descriptives", "variables": ["xa", "xb", "xc", "med", "wv", "yv"]},
    {"type": "correlations", "variables": ["xa", "xb", "xc", "med", "wv", "yv"]},
    {"type": "examine", "variables": ["nrm1", "nrm2", "nrm3", "xa"]},
    {"type": "examine", "variables": ["nrm1", "nrm2"], "by": "region"},
    # D.
    {"type": "ttest_independent", "group": "gender", "values": [1, 2], "variables": ["xa", "med", "yv"]},
    {"type": "oneway", "variables": ["xa", "med", "yv"], "factor": "region"},
    {"type": "oneway", "variables": ["xa", "med", "yv"], "factor": "agegrp"},
    {"type": "crosstabs", "rows": ["gender"], "columns": ["region", "agegrp"]},
    # E.
    {"type": "regression", "dv": "yv", "blocks": [["xa", "xb", "xc"], ["med"]]},
]


def _p(**kw):
    return {"type": "process", **kw}


S1_PROCESS = [
    _p(y="yv", x="xa", m=["med"], cov=["xb", "xc"], model=4, total=True, normal=True, stand=True, boot=5000, seed=SEED),
    _p(y="yv", x="xa", m=["med", "wv"], cov=["xb", "xc"], model=6, total=True, boot=5000, seed=SEED),
    _p(y="yv", x="med", w="wv", cov=["xa", "xb"], model=1, moments=True, jn=True),
    _p(y="yv", x="med", w="wv", model=1, center=1, jn=True),
    _p(y="yv", x="med", w="wv", model=1, center=2, moments=True),
    _p(y="med", x="xa", w="gender", model=1, center=2),
    _p(y="yv", x="xa", m=["med"], w="wv", cov=["xb", "xc"], model=7, center=1, moments=True, boot=5000, seed=SEED),
    _p(y="yv", x="xa", m=["med"], w="wv", model=7, center=1, boot=5000, seed=SEED),
    _p(y="yv", x="xa", m=["med"], w="wv", cov=["xb", "xc"], model=14, center=1, moments=True, boot=5000, seed=SEED),
    _p(y="yv", x="xa", m=["med"], w="gender", model=8, boot=5000, seed=SEED),
    _p(y="yv", x="xa", m=["med"], w="gender", model=14, boot=5000, seed=SEED),
    _p(y="yv", x="xa", m=["med"], w="gender", model=15, boot=5000, seed=SEED),
    _p(y="yv", x="xa", m=["med"], w="gender", model=58, boot=5000, seed=SEED),
    _p(y="yv", x="xa", m=["med"], w="gender", cov=["xb", "xc"], model=59, boot=5000, seed=SEED),
    _p(y="yv", x="xa", m=["med"], w="gender", model=5, boot=5000, seed=SEED),
    _p(y="yv", x="xa", m=["med", "wv"], w="gender", model=83, boot=5000, seed=SEED),
    _p(y="yv", x="xa", m=["med", "wv"], w="gender", model=85, boot=5000, seed=SEED),
    _p(y="yv", x="xa", m=["med", "wv"], w="gender", model=92, boot=5000, seed=SEED),
    _p(y="yv", x="xa", m=["med"], w="agegrp", mcw=1, model=8, boot=5000, seed=SEED),
    _p(y="yv", x="xa", m=["med"], w="agegrp", mcw=1, model=14, boot=5000, seed=SEED),
    _p(y="yv", x="med", w="gender", z="wv", model=3, center=2, moments=True),
    _p(y="yv", x="med", w="wv", z="gender", cov=["xa"], model=2, center=2, moments=True),
    _p(y="yv", x="xa", m=["med"], model=4, conf=90, boot=5000, seed=SEED),
]
P24 = _p(y="yv", x="xa", m=["med"], model=4, boot=0, normal=True, total=True)
P25 = [
    _p(y="yv", x="xa", m=["med"], w="wv", model=7, center=1, moments=True, boot=5000, seed=SEED),
    _p(y="yv", x="med", w="wv", model=1, center=1, moments=True),
]
MOD1 = {"type": "moderated_regression", "dv": "yv", "x": "med", "w": "wv", "collin": True, "durbin": False}
MOD1_NAMES = {"break": "one", "mean_x": "mmed", "mean_w": "mwv", "x": "cmed", "w": "cwv", "product": "cmedwv"}
MOD2 = {"type": "moderated_regression", "dv": "med", "x": "xa", "w": "gender", "w_transform": {"subtract": 1},
        "collin": False, "durbin": False}
MOD2_NAMES = {"break": "one", "mean_x": "mxa", "mean_w": "mgend", "x": "cxa", "w": "gdum", "product": "cxag"}

S2_CASES = [
    {"type": "factor", "items": S2_COLUMNS[:8]},
    {"type": "factor", "items": S2_COLUMNS[:8], "factors": 2},
    {"type": "factor", "items": S2_COLUMNS[:11], "factors": 3},
    {"type": "reliability", "items": ["p1", "p2", "p3", "p4"], "scale_name": "pv"},
    {"type": "reliability", "items": ["yb1", "yb2", "yb3"], "scale_name": "ybv"},
    {"type": "frequencies", "variables": ["grp", "g3"]},
    {"type": "descriptives", "variables": ["pv", "qv", "ybv"]},
    {"type": "examine", "variables": ["pv", "qv", "ybv"]},
    {"type": "examine", "variables": ["ybv"], "by": "g3"},
    {"type": "ttest_independent", "group": "grp", "values": [1, 2], "variables": ["pv", "qv", "ybv"], "ci": 0.95},
    {"type": "ttest_paired", "pairs": [["pv", "qv"]]},
    {"type": "oneway", "variables": ["pv", "qv", "ybv"], "factor": "g3", "alpha": 0.05},
    {"type": "crosstabs", "rows": ["grp"], "columns": ["g3", "g2"]},
    {"type": "regression", "dv": "ybv", "blocks": [["pv"], ["qv"]], "collin": True, "durbin": True},
    _p(y="ybv", x="pv", m=["qv"], model=4, total=True, normal=True, boot=5000, seed=SEED),
    _p(y="ybv", x="pv", w="qv", model=1, center=1, moments=True, jn=True),
    _p(y="ybv", x="pv", w="g3", mcw=1, model=1),
    _p(y="ybv", x="pv", m=["qv"], w="grp", model=7, boot=5000, seed=SEED),
]
S2_CORRELATIONS = {"type": "correlations", "variables": ["pv", "qv", "ybv"]}


def _gold(path):
    return [normalize(c) for c in golden_commands(path)]


def _one(request, aliases):
    cmds = analysis_commands(request, aliases)
    assert len(cmds) == 1
    return normalize(cmds[0])


def _options(cmd: str) -> tuple[str, frozenset]:
    head, *opts = cmd.rstrip(".").split(" /")
    return head, frozenset(opts)


def _s1_generated() -> list[str]:
    """S1 의 모든 생성 명령 (정규화)."""
    out = [normalize(c) for c in open_data("syn_a.sav", "syna") + [INSERT_PROCESS]]
    out += [normalize(reverse_compute("xa3r", "xa3", 1, 7)), normalize(reverse_compute("m4r", "m4", 1, 7))]
    scores = {
        "xa": ["xa1", "xa2", "xa3r", "xa4"], "xb": ["xb1", "xb2", "xb3", "xb4"], "xc": ["xc1", "xc2", "xc3"],
        "med": ["m1", "m2", "m3", "m4r", "m5"], "wv": ["w1", "w2", "w3", "w4"], "yv": ["y1", "y2", "y3", "y4", "y5"],
        "xall": ["xa1", "xa2", "xa3r", "xa4", "xb1", "xb2", "xb3", "xb4", "xc1", "xc2", "xc3"],
    }
    out += [normalize(score_compute(k, v)) for k, v in scores.items()] + ["EXECUTE."]
    out += [_one(r, S1) for r in S1_CASES + S1_PROCESS]
    specs1, reg1 = moderation_plan(normalize_request(MOD1), S1, MOD1_NAMES)
    specs2, reg2 = moderation_plan(normalize_request(MOD2), S1, MOD2_NAMES)
    out += [normalize(c) for c in moderation_prep([specs2[0], specs1[1], specs1[0], specs1[2], specs2[1], specs2[2]])]
    out += [normalize(reg1), normalize(reg2)]
    inner = [analysis_commands(r, S1)[0] for r in P25]
    out += [normalize(c) for c in group_block("gender", 1, "synag1", "syna", inner)]
    return out


def _s2_generated() -> list[str]:
    out = [normalize(c) for c in open_data("syn_b.sav", "synb", show=False) + [INSERT_PROCESS]]
    out += [normalize(score_compute("pv", ["p1", "p2", "p3", "p4"])),
            normalize(score_compute("qv", ["q1", "q2", "q3", "q4"])),
            normalize(score_compute("ybv", ["yb1", "yb2", "yb3"])),
            normalize(recode_into("g3", [(1, 1)], 2, "g2")), "EXECUTE."]
    out += [_one(r, S2) for r in S2_CASES]
    return out


@pytest.mark.parametrize("request_", S1_CASES + S1_PROCESS, ids=lambda r: r["type"])
def test_s1_single_commands_match_golden(request_):
    assert _one(request_, S1) in _gold(GOLDEN_S1)


@pytest.mark.parametrize("request_", S2_CASES, ids=lambda r: r["type"])
def test_s2_single_commands_match_golden(request_):
    assert _one(request_, S2) in _gold(GOLDEN_S2)


def test_s1_process_lines_in_order():
    """S1 PROCESS P01~P23 은 골든과 같은 순서로 하나씩 같다 (10줄 이상 요구 → 23줄)."""
    gold = [c for c in _gold(GOLDEN_S1) if c.startswith("PROCESS ")]
    gen = [_one(r, S1) for r in S1_PROCESS]
    assert len(gen) == 23
    assert gen == gold[:23]


def test_s1_p24_same_options_other_order():
    gold = [c for c in _gold(GOLDEN_S1) if c.startswith("PROCESS ")][23]
    gen = _one(P24, S1)
    assert gen == normalize("process y=yv /x=xa /m=med /model=4 /total=1 /normal=1 /boot=0.")
    assert _options(gen) == _options(gold)


def test_s1_header_sequence():
    gold = _gold(GOLDEN_S1)
    start = gold.index(normalize("GET FILE='syn_a.sav'."))
    gen = [normalize(c) for c in open_data("syn_a.sav", "syna") + [INSERT_PROCESS]]
    assert gold[start:start + len(gen)] == gen


def test_s1_moderation_block_sequence():
    gold = _gold(GOLDEN_S1)
    start = gold.index("COMPUTE ONE = 1.")
    specs1, reg1 = moderation_plan(normalize_request(MOD1), S1, MOD1_NAMES)
    specs2, reg2 = moderation_plan(normalize_request(MOD2), S1, MOD2_NAMES)
    gen = [normalize(c) for c in moderation_prep([specs2[0], specs1[1], specs1[0], specs1[2], specs2[1], specs2[2]])]
    gen += [normalize(reg1), normalize(reg2)]
    assert gold[start:start + len(gen)] == gen


def test_moderated_regression_single_analysis():
    """패키지에서 쓰는 꼴: 분석 하나의 준비 블록 + 회귀."""
    cmds = [normalize(c) for c in analysis_commands(MOD1, S1, MOD1_NAMES)]
    assert cmds == [
        "COMPUTE ONE = 1.",
        "AGGREGATE /OUTFILE=* MODE=ADDVARIABLES /BREAK=ONE /MMED=MEAN(MED) /MWV=MEAN(WV).",
        "COMPUTE CMED = MED - MMED.",
        "COMPUTE CWV = WV - MWV.",
        "COMPUTE CMEDWV = CMED * CWV.",
        "EXECUTE.",
        "REGRESSION /MISSING LISTWISE /STATISTICS COEFF OUTS R ANOVA COLLIN TOL CHANGE /DEPENDENT YV "
        "/METHOD=ENTER CMED /METHOD=ENTER CWV /METHOD=ENTER CMEDWV.",
    ]


def test_s1_group_block_sequence():
    gold = _gold(GOLDEN_S1)
    start = gold.index("DATASET COPY SYNAG1.")
    inner = [analysis_commands(r, S1)[0] for r in P25]
    gen = [normalize(c) for c in group_block("gender", 1, "synag1", "syna", inner)]
    assert gold[start:] == gen


def test_s2_correlations_only_missing_differs():
    gold = _gold(GOLDEN_S2)
    gen = _one(S2_CORRELATIONS, S2)
    assert gen.endswith(" /MISSING=PAIRWISE.")
    assert gen.replace(" /MISSING=PAIRWISE", "") in gold


def test_every_golden_command_is_generated():
    """골든 두 파일의 모든 명령이 생성 명령과 같다 (모듈 머리의 예외만 빼고)."""
    for path, generated, exceptions in (
        (GOLDEN_S1, _s1_generated(), {"P24"}),
        (GOLDEN_S2, _s2_generated(), {"CORRELATIONS"}),
    ):
        missing = []
        for cmd in _gold(path):
            if cmd.startswith("CD "):
                continue  # 생성하지 않음 (사용자가 직접 입력)
            if cmd in generated:
                continue
            if "P24" in exceptions and cmd == normalize("process y=yv /x=xa /m=med /model=4 /boot=0 /normal=1 /total=1."):
                continue
            if "CORRELATIONS" in exceptions and cmd.startswith("CORRELATIONS "):
                continue
            missing.append(cmd)
        assert missing == [], missing


def test_harman_form():
    cmd = _one({"type": "harman", "items": ["xa1", "xa2", "xa3"], "reverse": ["xa3"]}, S1)
    assert cmd == normalize(
        "FACTOR /VARIABLES xa1 xa2 xa3r /MISSING LISTWISE /PRINT INITIAL KMO EXTRACTION ROTATION "
        "/FORMAT SORT /CRITERIA FACTORS(1) ITERATE(25) /EXTRACTION PC /CRITERIA ITERATE(25) "
        "/ROTATION NOROTATE /METHOD=CORRELATION."
    )


def test_process_project_rules():
    # 부트스트랩 끔 → /boot=0, seed 없음
    assert _one(_p(y="yv", x="xa", m=["med"], model=4, boot=0), S1).endswith("/MODEL=4 /BOOT=0.")
    # 부트스트랩 → /boot 와 /seed 항상
    assert _one(_p(y="yv", x="xa", m=["med"], model=4, boot=5000, seed=7), S1).endswith("/BOOT=5000 /SEED=7.")
    # 평균±SD 조건값 → /moments=1
    assert "/MOMENTS=1" in _one(_p(y="yv", x="med", w="wv", model=1, moments=True), S1)
    # 기본값이 아닌 옵션
    cmd = _one(_p(y="yv", x="xa", m=["med"], model=4, boot=1000, seed=3, contrast=1, conf=99, stand=True), S1)
    assert cmd == normalize("process y=yv /x=xa /m=med /model=4 /stand=1 /contrast=1 /conf=99 /boot=1000 /seed=3.")
    for bad in (
        _p(y="yv", x="xa", m=["med"], model=4),  # boot 없음
        _p(y="yv", x="xa", m=["med"], model=4, boot=100),  # seed 없음
        _p(y="yv", x="xa", m=["med"], model=4, boot=0, seed=1),
        _p(y="yv", x="med", w="wv", model=1, boot=5000, seed=1),
        _p(y="yv", x="xa", model=4, boot=0),  # 매개변수 없음
        _p(y="yv", x="yv", model=1, w="wv"),  # 역할 겹침
        _p(y="yv", x="xa", m=["med"], model=4, boot=0, bogus=1),
    ):
        with pytest.raises(ReproError):
            analysis_commands(bad, S1)


def test_other_forms():
    assert _one({"type": "ttest_paired", "pairs": [["pv", "qv"], ["p1", "q1"]], "ci": 0.9}, S2) == normalize(
        "T-TEST PAIRS=pv p1 WITH qv q1 (PAIRED) /CRITERIA=CI(.9)."
    )
    assert normalize(reverse_compute("r0001", "v0001", 0, 10)) == "COMPUTE R0001 = 10 - V0001."
    cmds = [normalize(c) for c in analysis_commands(
        {"type": "moderated_regression", "dv": "yv", "x": "xa", "w": "gender",
         "x_transform": "none", "w_transform": {"subtract": -1}}, S1)]
    assert cmds == [
        "COMPUTE CW0001 = GENDER + 1.",
        "COMPUTE XW0001 = XA * CW0001.",
        "EXECUTE.",
        "REGRESSION /MISSING LISTWISE /STATISTICS COEFF OUTS R ANOVA COLLIN TOL CHANGE /DEPENDENT YV "
        "/METHOD=ENTER XA /METHOD=ENTER CW0001 /METHOD=ENTER XW0001.",
    ]


def test_long_variable_lists_wrap():
    aliases = AliasMap({f"x{i}": f"v{i:04d}" for i in range(1, 61)})
    cmd = analysis_commands({"type": "factor", "items": [f"x{i}" for i in range(1, 61)]}, aliases)[0]
    lines = cmd.split("\n")
    assert len(lines) > 1
    assert all(len(line.encode()) <= 100 for line in lines)
    assert all(line.startswith("  ") for line in lines[1:])


@pytest.mark.parametrize("bad", [
    {"type": "nope"},
    {"type": "frequencies"},
    {"type": "frequencies", "variables": "xa1"},
    {"type": "frequencies", "variables": ["xa1", "xa1"]},
    {"type": "correlations", "variables": ["xa"]},
    {"type": "reliability", "items": ["xa1", "xa2"], "reverse": ["xb1"], "scale_name": "x"},
    {"type": "factor", "items": ["xa1", "xa2"], "mineigen": 1, "factors": 1},
    {"type": "factor", "items": ["xa1", "xa2"], "factors": 3},
    {"type": "ttest_independent", "group": "gender", "values": [1, 1], "variables": ["xa"]},
    {"type": "ttest_independent", "group": "gender", "values": [1, float("nan")], "variables": ["xa"]},
    {"type": "oneway", "variables": ["xa"], "factor": "region", "alpha": 1.5},
    {"type": "regression", "dv": "yv", "blocks": [["yv"]]},
    {"type": "frequencies", "variables": ["없는변수"]},
])
def test_invalid_requests(bad):
    with pytest.raises(ReproError):
        analysis_commands(bad, S1)
