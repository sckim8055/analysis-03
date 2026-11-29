"""T-33 interpret: 해석 문단 테스트 (golden/synthetic 자료로 실제 엔진을 실행한 결과 사용).

모든 문단에 대해 확인한다.
- 본문의 모든 수는 근거(evidence) 범위 안에 있고, 그 범위의 문자열은 근거 셀의 정확한 값을
  reporting.numfmt 로 표시한 것과 같다 (본문에서 수를 다시 읽어 셀 값과 비교).
- 기울임 범위는 통계 기호와 정확히 같다 (기호가 아닌 것은 기울이지 않고, 기호는 빠짐없이 기울인다).
- 유의성을 말하는 문장(Statement)의 표현은 판정과 맞고, 판정은 셀 값에서 독립적으로 다시 계산한
  유의성과 같다. 모든 골든 PROCESS 실행 (부트스트랩: boot=5000, seed=20261129) 에서 확인한다.
"""

from __future__ import annotations

import copy
import re

import pytest

import interpret_fixtures as F
from golden_runner import assert_valid_result
from interpret import templates as T
from interpret.paragraph import SYMBOL_TEXTS, Paragraph
from interpret.sentences import (
    Hypothesis,
    InterpretSettings,
    anova_paragraph,
    baron_kenny_paragraph,
    chi_square_paragraph,
    correlation_paragraph,
    descriptives_paragraph,
    efa_paragraph,
    hypothesis_paragraph,
    hypothesis_verdicts,
    independent_t_paragraph,
    moderated_regression_paragraph,
    paired_t_paragraph,
    process_mediation_paragraph,
    process_paragraph,
    regression_paragraph,
    reliability_paragraph,
    separate_estimation_note,
)
from interpret.verdict import (
    ADOPTED,
    PENDING,
    REJECTED,
    SUPPORTED,
    UNDETERMINED,
    aggregate,
    override,
)
from reporting import numfmt
from reporting.numfmt import DisplaySettings
from reporting.table import cell_value

L = F.ALL_LABELS
SETTINGS = InterpretSettings()

# ---------------------------------------------------------------------------
# 확인 도우미
# ---------------------------------------------------------------------------

NUM = re.compile(r"\d+(?:\.\d+)?|\.\d+")
SYM_RE = re.compile(r"(?<![A-Za-z가-힣'’])(SD|df|R²|χ²|[tFprBβMNnzαV])(?=\s*[=<>(]| 검정)")
CRONBACH = "Cronbach's α"


def _mask(text: str, masks) -> str:
    for m in sorted(set(masks), key=len, reverse=True):
        if m:
            text = text.replace(m, "#" * len(m))
    return text


def _sources(results) -> dict:
    """결과 모음: dict (출처 → 결과) 또는 결과 목록 (출처 None 으로 첫 결과, 그 밖은 판정 확인용)."""
    if isinstance(results, dict) and "tables" not in results:
        return results
    if isinstance(results, dict):
        return {None: results}
    return {None if i == 0 else f"#{i}": r for i, r in enumerate(results)}


def _resolve(address: str, results, settings: InterpretSettings, source="any"):
    """근거 주소의 값 (결과 셀, options, 설정, 행 수, 상수). source 를 주면 그 결과에서만 찾는다."""
    srcs = _sources(results)
    results = list(srcs.values()) if source == "any" else [srcs[source]]
    head, _, rest = address.partition("/")
    if head == "options":
        values = [r["options"][rest] for r in results if rest in r.get("options", {})]
        assert values, address
        return values[0]
    if head == "settings":
        return getattr(settings, rest)
    if head == "const":
        return rest
    table, row, col = address.split("/")
    if row == "*":
        counts = []
        for r in results:
            for t in r.get("tables", []):
                if t["id"] == table:
                    counts.append(len({tuple(c["row"]) for c in t["cells"]
                                       if c["col"] == col and c["value"] is not None}))
        assert counts, address
        return counts[0]
    found = []
    for r in results:
        try:
            found.append(cell_value(r, table, row.split("."), col))
        except (KeyError, ValueError):
            continue
    assert found, f"근거 셀이 결과에 없음: {address}"
    return found[0]


def _expected_text(fmt: str, value, alpha: float):
    kind, _, arg = fmt.partition(":")
    if kind == "stat":
        return numfmt.fmt_stat(value, int(arg))
    if kind == "bstat":
        return numfmt.fmt_stat(value, int(arg), drop_leading_zero=True)
    if kind == "int":
        return numfmt.fmt_int(value)
    if kind == "df":
        return numfmt.fmt_df(value, int(arg))
    if kind == "pct":
        return numfmt.fmt_percent(value, int(arg))
    if kind == "ptext":
        return numfmt.fmt_p(value, arg, "text")
    if kind == "pext":
        return "p = " + numfmt.fmt_stat(value, int(arg), drop_leading_zero=True)
    if kind == "pcap":
        return ("p < " if value < alpha else "p > ") + numfmt.fmt_stat(alpha, int(arg), drop_leading_zero=True)
    if kind == "ci":
        return numfmt.fmt_stat(value, int(arg))
    if kind == "cisign":
        return ("-" if value < 0 else "+") + numfmt.fmt_stat(abs(value), int(arg))
    raise AssertionError(f"알 수 없는 fmt: {fmt}")


def _hypothesis_masks(par: Paragraph) -> list[str]:
    """가설 번호 (사용자가 정한 이름표이므로 결과 셀이 아님)."""
    out = []
    for st in par.statements:
        if st.role == "hypothesis":
            v = st.verdict
            out.append("가설 " + getattr(v, "claim_id", getattr(v, "id", "")))
            out.extend(getattr(v, "undetermined", ()))
    return out


def check_numbers(par: Paragraph, results, masks=(), settings: InterpretSettings = SETTINGS):
    """본문의 수 ↔ 근거 셀. 반환: 확인한 근거 수."""
    text = par.text
    masked = _mask(text, list(masks) + list(L.values()) + _hypothesis_masks(par))
    spans = [e.span for e in par.evidence if e.span is not None]
    for m in NUM.finditer(masked):
        assert any(s <= m.start() and m.end() <= e for s, e in spans), (
            f"근거 없는 수 {m.group()!r} @{m.start()}: {text}"
        )
    checked = 0
    for e in par.evidence:
        value = _resolve(e.address, results, settings, e.source)
        if e.value is not None and e.fmt not in ("label", "const", "count"):
            assert e.value == value, (e, value)
        if e.span is None:
            continue
        shown = text[e.span[0]:e.span[1]]
        if e.fmt == "label":
            row = e.address.split("/")[1].split(".")
            assert shown in row, (e, shown)
        elif e.fmt == "count":
            assert int(shown) == value, (e, shown)
        elif e.fmt == "const":
            assert e.address == f"const/{shown}"
        else:
            assert shown == _expected_text(e.fmt, value, settings.alpha), (e, shown, value)
            # 본문에서 수를 다시 읽어 정확한 값과 반 자리 이내인지
            digits = re.search(r"-?\d*\.?\d+", shown.replace("+", ""))
            if digits and e.fmt.split(":")[0] in ("stat", "bstat", "ci", "pext", "df", "pct"):
                d = len(digits.group().split(".")[1]) if "." in digits.group() else 0
                back = float(digits.group())
                if e.fmt.startswith("df") and float(value).is_integer():
                    d = 0
                assert abs(back - value) <= 0.5 * 10 ** -d + 1e-12, (e, shown, value)
        checked += 1
    return checked


def check_italic(par: Paragraph, masks=()):
    text = par.text
    ranges = set(par.italic)
    for s, e in ranges:
        assert text[s:e] in SYMBOL_TEXTS, (text[s:e], text)
    masked = _mask(text, list(masks) + list(L.values()))
    expected = {(m.start(1), m.end(1)) for m in SYM_RE.finditer(masked)}
    i = 0
    while (i := masked.find(CRONBACH, i)) >= 0:
        expected.add((i + len(CRONBACH) - 1, i + len(CRONBACH)))
        i += 1
    assert expected == ranges, (sorted(expected ^ ranges), text)


def _cell_at(results, address):
    return _resolve(address, results, SETTINGS)


def independent_significance(verdict, results, alpha=0.05):
    """판정에 쓴 셀에서 유의성을 다시 계산한다 (interpret.verdict 를 쓰지 않음)."""
    addrs = list(verdict.evidence)
    lows = [a for a in addrs if a.endswith("/boot_llci")]
    if lows:
        lo = _cell_at(results, lows[0])
        hi = _cell_at(results, lows[0].replace("boot_llci", "boot_ulci"))
        return (lo > 0 and hi > 0) or (lo < 0 and hi < 0)
    outcome = [a for a in addrs if a.endswith("judgment/judgment/outcome")]
    if outcome:
        return _cell_at(results, outcome[0]) in (1, 2)
    ps = [a for a in addrs if a.split("/")[-1] in ("p", "p_f_change") and not a.startswith("levene/")]
    assert len(ps) == 1, addrs
    if verdict.kind == "difference" and any(a.startswith("levene/") for a in addrs):
        lev = _cell_at(results, "levene/mean_based/p")
        assert ps[0].startswith(("t_test/equal_variances", "anova/between") if lev >= 0.05
                                else ("t_test/welch", "welch/welch")), addrs
    return _cell_at(results, ps[0]) < alpha


def check_statements(par: Paragraph, results, alpha=0.05) -> int:
    n = 0
    for st in par.statements:
        sentence = par.text[st.span[0]:st.span[1]]
        v = st.verdict
        if st.role == "hypothesis":
            word = {SUPPORTED: "채택되었다", REJECTED: "기각되었다", UNDETERMINED: "보류",
                    "채택": "채택되었다", "기각": "기각되었다", "부분채택": "부분채택되었다", "보류": "보류"}[v.status]
            assert word in sentence, sentence
            continue
        has = {
            "sig": any(m in sentence for m in T.SIG_MARKERS),
            "ns": any(m in sentence for m in T.NS_MARKERS),
            "und": any(m in sentence for m in T.UNDETERMINED_MARKERS),
        }
        if v.significant is None:
            assert has["und"] and not has["ns"], sentence
        elif v.significant:
            assert has["sig"] and not has["ns"] and not has["und"], sentence
            assert independent_significance(v, results, alpha) is True, (v, sentence)
        else:
            assert has["ns"] and not has["und"], sentence
            assert independent_significance(v, results, alpha) is False, (v, sentence)
        n += 1
    return n


def check_all(par: Paragraph, results, masks=(), settings=SETTINGS) -> int:
    assert isinstance(par, Paragraph) and par.text
    check_numbers(par, results, masks, settings)
    check_italic(par, masks)
    return check_statements(par, results, settings.alpha)


# ---------------------------------------------------------------------------
# 결과가 유효한지 (테스트 자료)
# ---------------------------------------------------------------------------


def test_fixture_results_are_valid():
    for res in F.reliability("s1").values():
        assert_valid_result(res)
    for res in (F.efa_result("s1", 2), F.harman_result("s1"), F.descriptives_result("s1"),
                F.correlations_result("s1"), F.paired_result(), F.regression_result("s1_r1")):
        assert_valid_result(res)
        assert res["status"] == "ok"


# ---------------------------------------------------------------------------
# 분석별 문단
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("set_name", ["s1", "s2"])
def test_reliability(set_name):
    results = F.reliability(set_name)
    par = reliability_paragraph(results, L)
    check_all(par, results)
    assert {e.source for e in par.evidence} == set(results)
    assert par.text.count("의 신뢰도는 α = ") == len(results)


def test_reliability_flags_item_raising_alpha():
    res = copy.deepcopy(F.reliability("s1")["xa"])
    alpha = cell_value(res, "reliability", ["scale"], "alpha")
    for t in res["tables"]:
        if t["id"] == "item_total":
            for c in t["cells"]:
                if c["row"] == ["xa2"] and c["col"] == "alpha_if_deleted":
                    c["value"] = alpha + 0.01
    par = reliability_paragraph({"xa": res}, L)
    assert "다만 XA-나 문항을 제외하면 직무요구의 신뢰도가 α = " in par.text
    check_all(par, {"xa": res})


@pytest.mark.parametrize(("set_name", "index"), [("s1", i) for i in range(1, 8)] + [("s2", i) for i in (1, 2, 3)])
def test_efa(set_name, index):
    res = F.efa_result(set_name, index)
    harman = F.harman_result(set_name, index)
    par = efa_paragraph(res, L, harman=harman)
    assert check_all(par, {None: res, "harman": harman}) == 1  # Bartlett
    k = F.factor_items(set_name, index)[2]
    assert f"{k}개" in par.text


def test_efa_low_and_cross_loadings():
    res = F.efa_result("s1", 4)  # FACTORS(2) 로 11문항: 기준 미만·교차 적재가 생기는지 설정으로 확인
    strict = InterpretSettings(loading_threshold=0.75)
    par = efa_paragraph(res, L, strict)
    assert "어느 요인에도 요인 적재량 .75 이상으로 적재되지 않았다" in par.text
    check_all(par, [res], settings=strict)
    loose = InterpretSettings(loading_threshold=0.20)
    par = efa_paragraph(res, L, loose)
    assert "교차 적재되었다" in par.text
    check_all(par, [res], settings=loose)


@pytest.mark.parametrize("set_name", ["s1", "s2"])
def test_descriptives(set_name):
    res = F.descriptives_result(set_name)
    par = descriptives_paragraph(res, L)
    check_all(par, [res])
    assert "정규분포 가정에 큰 문제가 없는" in par.text
    strict = InterpretSettings(skew_limit=0.05, kurt_limit=0.3)
    par = descriptives_paragraph(res, L, strict)
    assert "기준을 넘어 정규분포 가정을 충족하지 않을 수 있다" in par.text
    check_all(par, [res], settings=strict)


@pytest.mark.parametrize("set_name", ["s1", "s2"])
def test_correlations(set_name):
    res = F.correlations_result(set_name)
    par = correlation_paragraph(res, L)
    n = check_all(par, [res])
    names = list(dict.fromkeys(r[0] for t in res["tables"] for r in (c["row"] for c in t["cells"])))
    assert n == len(names) * (len(names) - 1) // 2


@pytest.mark.parametrize(("set_name", "dv"), [("s1", v) for v in ("xa", "med", "yv")] + [("s2", v) for v in ("pv", "qv", "ybv")])
def test_independent_t(set_name, dv):
    res = F.independent_result(set_name, dv)
    group = F.INDEPENDENT[set_name][0]
    par = independent_t_paragraph(res, dv=dv, group=group, labels=L,
                                  hypotheses=[Hypothesis("1", "difference", "+")])
    assert check_all(par, [res]) == 1
    (st,) = [s for s in par.statements if s.role == "effect"]
    use_welch = cell_value(res, "choice", ["default"], "use_welch")
    assert st.verdict.chosen == ("alternative" if use_welch == 1 else "standard")  # 엔진 choice 와 같음


def test_paired_t():
    res = F.paired_result()
    par = paired_t_paragraph(res, a="pv", b="qv", labels=L, hypotheses=[Hypothesis("2", "difference")])
    assert check_all(par, [res]) == 1
    assert hypothesis_verdicts(par)["2"].status == REJECTED  # t = 0, p = 1


@pytest.mark.parametrize(("set_name", "group", "dv"),
                         [(s, g, v) for s, runs in F.ANOVA.items() for g, vs in runs for v in vs])
def test_anova(set_name, group, dv):
    res = F.anova_result(set_name, group, dv)
    par = anova_paragraph(res, dv=dv, group=group, labels=L, hypotheses=[Hypothesis("3", "difference")])
    assert check_all(par, [res]) == 1
    (st,) = [s for s in par.statements if s.role == "effect"]
    use = cell_value(res, "choice", ["default"], "use_welch_f")
    assert st.verdict.chosen == ("alternative" if use == 1 else "standard")


def test_anova_posthoc_order():
    res = F.anova_result("s2", "g3", "ybv")
    par = anova_paragraph(res, dv="ybv", group="g3", labels=L)
    # Scheffé: 중학년 < 저학년 (p < .05), 중학년 < 고학년; 저학년-고학년은 유의하지 않음
    for lo, hi, sig in (("2", "1", True), ("2", "3", True), ("1", "3", False)):
        assert (cell_value(res, "scheffe", [lo, hi], "p") < 0.05) is sig
    assert "Scheffé 사후검정 결과, 중학년 < 저학년, 고학년의 차이를 보였다." in par.text
    check_all(par, [res])


@pytest.mark.parametrize(("set_name", "col"), [(s, c) for s, (_r, cs) in F.CROSSTABS.items() for c in cs])
def test_chi_square(set_name, col):
    res = F.crosstab_result(set_name, col)
    row = F.CROSSTABS[set_name][0]
    par = chi_square_paragraph(res, row_var=row, col_var=col, labels=L,
                               hypotheses=[Hypothesis("4", "association")])
    assert check_all(par, [res]) == 1


def test_chi_square_expected_warning():
    res = copy.deepcopy(F.crosstab_result("s1", "region"))
    for t in res["tables"]:
        for c in t["cells"]:
            if c["row"] == ["expected_lt_5"]:
                c["value"] = {"count": 3, "percent": 37.5}[c["col"]]
    par = chi_square_paragraph(res, row_var="gender", col_var="region", labels=L)
    assert "다만 기대빈도가 5 미만인 셀이 3개(37.50%)로 기준(20%)을 넘어" in par.text
    check_all(par, [res])


@pytest.mark.parametrize("key", list(F.REGRESSION))
def test_regression(key):
    res = F.regression_result(key)
    par = regression_paragraph(res, L)
    n_steps = len(F.REGRESSION[key][2])
    n_terms = len([t for b in F.REGRESSION[key][2] for t in b])
    assert check_all(par, [res]) == n_steps + n_terms


@pytest.mark.parametrize(("key", "x", "w", "term"), [("s1_r2", "cmed", "cwv", "cmedwv"), ("s1_r3", "cxa", "gdum", "cxag")])
def test_moderated_regression(key, x, w, term):
    res = F.regression_result(key)
    par = moderated_regression_paragraph(res, x=x, w=w, interaction=[term], labels=L,
                                         hypotheses=[Hypothesis("5", "moderation", "+")])
    assert check_all(par, [res]) == 1


def test_moderated_regression_multi_terms_uses_f_change():
    res = F.regression_result("s1_r1")  # 2단계 블록 하나 (med) 를 곱항 묶음처럼: 여럿이면 F 변화량
    par = moderated_regression_paragraph(res, x="xa", w="xb", interaction=["xa", "xb"], labels=L)
    (st,) = [s for s in par.statements]
    assert st.verdict.evidence == ("model_summary/1/p_f_change",)
    check_all(par, [res])


@pytest.mark.parametrize("key", list(F.BK))
def test_baron_kenny(key):
    bk, sob = F.baron_kenny_result(key)
    par = baron_kenny_paragraph(bk, L, sobel=sob, hypotheses=[
        Hypothesis("6-1", "a", "+"), Hypothesis("6-2", "mediation", "+"), Hypothesis("6-3", "sobel", "+")])
    assert check_all(par, {None: bk, "sobel": sob}) == 6  # a, c, b, c′, 단계 판정, Sobel
    outcome = cell_value(bk, "judgment", ["judgment"], "outcome")
    word = {2: "완전매개", 1: "부분매개"}.get(outcome)
    if word:
        assert f"매개 유형은 {word}" in par.text


# ---------------------------------------------------------------------------
# PROCESS: 모든 골든 실행
# ---------------------------------------------------------------------------

PROCESS_RUNS = F.process_runs()


def _decided_rows(res: dict) -> int:
    """판정 문장이 있어야 하는 행 수 (상호작용, 간접효과, 조절된 매개지수)."""
    count = 0
    for t in res["tables"]:
        if t["id"] in ("indirect", "index_modmed") or t["id"].endswith("_interactions"):
            count += len({tuple(c["row"]) for c in t["cells"]})
    return count


@pytest.mark.parametrize(("set_name", "index"), PROCESS_RUNS)
def test_process_all_golden_runs(set_name, index):
    res = F.process_result(set_name, index)
    assert_valid_result(res)
    assert res["status"] == "ok", res["messages"]
    par = process_paragraph(res, L)
    n = check_all(par, [res])
    assert n >= _decided_rows(res)
    model = res["options"]["model"]
    # 모형별 지정 확인: 매개 → 매개 유형, 조절된 매개 → 지수 문장
    if model in (4, 6) and res["options"]["bootstrap"]:
        n_paths = len(res["options"]["indirect_paths"])
        assert par.text.count("경로의 매개 유형은") + par.text.count("경로에서는 매개효과가 나타나지 않았다") == n_paths
    if res["options"]["bootstrap"] and any(t["id"] == "index_modmed" for t in res["tables"]):
        assert "조절된 매개지수" in par.text


@pytest.mark.parametrize(("set_name", "index"), [("s1", 1), ("s1", 24), ("s2", 1)])
def test_process_sobel_method(set_name, index):
    res = F.process_result(set_name, index)
    par = process_mediation_paragraph(res, L, method="sobel", hypotheses=[Hypothesis("7", "indirect", "+")])
    check_all(par, [res])
    assert "정규이론 검정(Sobel)" in par.text


def test_process_no_bootstrap_is_undetermined():
    """T-37 #3: 부트스트랩 기준인데 boot = 0 → criterion_unavailable (다른 기준으로 대신하지 않음)."""
    res = F.process_result("s1", 24)  # boot=0, normal=1 (Sobel p 는 있음)
    par = process_paragraph(res, L, hypotheses=[Hypothesis("8", "indirect", "+")])
    check_all(par, [res])
    v = hypothesis_verdicts(par)["8"]
    assert (v.status, v.reason, v.criterion) == (UNDETERMINED, "criterion_unavailable", "bootstrap")
    assert ("직무요구 → 직무열의 → 직무성과 경로의 간접효과는 부트스트랩을 실시하지 않아 부트스트랩 신뢰구간 "
            "기준으로 통계적 유의성을 판단할 수 없었다.") in par.text
    assert ("가설 8은 부트스트랩 95% 신뢰구간 기준으로 판정하도록 지정되었으나 결과에 그 기준의 값이 없어 "
            "보류되었다(다른 기준으로 대신 판정하지 않았다).") in par.text
    # 같은 결과를 Sobel 기준으로 정하면 그 기준으로 판정한다
    par = process_paragraph(res, L, hypotheses=[Hypothesis("8", "indirect", "+", method="sobel")])
    v = hypothesis_verdicts(par)["8"]
    assert (v.status, v.criterion) == (SUPPORTED, "sobel")
    assert "따라서 Sobel 검정 기준에 따라 가설 8은 채택되었다." in par.text


def test_process_model58_continuous_w_no_index():
    """T-37 #2: 지수가 없는 모형 — 조건부 간접효과를 제시하고 사용자 판정, override 는 decided_by user."""
    res = F.process_custom(58, y="yv", x="xa", m=("med",), w="wv")
    assert res["status"] == "ok"
    assert not any(t["id"] == "index_modmed" for t in res["tables"])
    par = process_paragraph(res, L, hypotheses=[Hypothesis("9", "index", "+")])
    check_all(par, [res])
    v = hypothesis_verdicts(par)["9"]
    assert (v.status, v.reason, v.decided_by) == (UNDETERMINED, "no_index_for_model", "rule")
    # 조건부 간접효과 (W 값 3개) 를 문단에 제시한다
    cond = [st for st in par.statements if st.verdict.claim_id.startswith("indirect:ind1.w=")]
    assert len(cond) == 3
    assert all("조건부 간접효과는" in par.text[st.span[0]:st.span[1]] for st in cond)
    assert "위에 제시한 조건부 간접효과를 바탕으로 연구자가 직접 판정한다(사용자 판정)." in par.text
    assert ("가설 9의 채택 여부는 위에 제시한 조건부 간접효과를 바탕으로 연구자가 직접 판정한다"
            "(사용자 판정, 보류).") in par.text
    decided = override(v, SUPPORTED, "자기효능감이 높을수록 조건부 간접효과가 커짐")
    assert (decided.status, decided.auto_status, decided.decided_by) == (SUPPORTED, UNDETERMINED, "user")
    hp = hypothesis_paragraph(decided)
    assert hp.text.startswith("따라서 가설 9는 채택되었다. 이 판정은 연구자가 직접 정한 것이다(사용자 판정;")
    check_statements(hp, [res])


def _multi_text(rule_sentence: str, sig: str | None, ns: str | None) -> str:
    path = "직무요구 → 직무열의 → 직무성과 경로에서 "
    tail = " 간 조건부 간접효과의 차이(조절된 매개지수)는 통계적으로 "
    out = []
    if sig:
        out.append(path + sig + tail + "유의하였다.")
    if ns:
        out.append(path + ns + tail + "유의하지 않았다.")
    return " ".join(out + [rule_sentence])


G2 = "연령대가 삼십대인 집단과 연령대가 이십대인 기준 집단"
G3 = "연령대가 사십대 이상인 집단과 연령대가 이십대인 기준 집단"


def test_process_multicategorical_index_rows():
    """T-37 #1: 다범주 조절변수의 지수 행이 여럿 — 기본 any, all, manual (결정표 D15)."""
    res = F.process_result("s1", 19)  # 모형 8, W = agegrp (mcw=1): 지수 2개, 둘 다 유의하지 않음
    par = process_paragraph(res, L, hypotheses=[
        Hypothesis("10", "index:ind1", "+"), Hypothesis("10-1", "index:ind1:g=2"),
        Hypothesis("10-2", "index:ind1:g=3"), Hypothesis("10-3", "index:ind1", multi_index_rule="manual")])
    check_all(par, [res])
    hv = hypothesis_verdicts(par)
    v = hv["10"]
    assert (v.status, v.reason) == (REJECTED, "no_index_significant")
    assert (v.significant_rows, v.nonsignificant_rows) == ((), ("g=2", "g=3"))
    assert v.evidence == tuple(a for k in ("g=2", "g=3") for a in (
        f"index_modmed/ind1.{k}/index", f"index_modmed_boot/ind1.{k}/boot_llci",
        f"index_modmed_boot/ind1.{k}/boot_ulci"))
    assert v.notes == (T.NOTE_DIRECTION_NOT_APPLIED,)
    assert _multi_text(
        "유의한 집단 대비가 없으므로, 집단 대비 중 하나 이상의 조절된 매개지수가 유의하면 채택하는 기준에 따라 "
        "가설 10은 기각되었다. 다만 여러 집단 대비의 지수를 함께 판정하므로 가설의 기대 방향은 적용하지 않았다.",
        None, G2 + ", " + G3) in par.text
    assert hv["10-1"].status == hv["10-2"].status == REJECTED
    v = hv["10-3"]
    assert (v.status, v.reason, v.nonsignificant_rows) == (UNDETERMINED, "multiple_indices", ("g=2", "g=3"))
    assert ("조절된 매개지수가 집단 대비마다 여럿이고 연구자가 직접 판정하도록 지정하였으므로, "
            "가설 10-3은 보류되었다(사용자 판정).") in par.text
    with pytest.raises(ValueError):
        process_paragraph(res, L, hypotheses=[Hypothesis("x", "index")])
    with pytest.raises(ValueError):
        process_paragraph(res, L, hypotheses=[Hypothesis("x", "index:ind1", multi_index_rule="most")])


def test_process_multicategorical_one_index_significant():
    """T-37 #1: 한 집단 대비만 유의 (g=2 의 CI 를 0 을 포함하지 않게 바꾼 결과) — any 채택, all 기각."""
    res = copy.deepcopy(F.process_result("s1", 19))
    _set_cell(res, "index_modmed_boot", ["ind1", "g=2"], "boot_llci", 0.0021)
    par = process_paragraph(res, L, hypotheses=[
        Hypothesis("11", "index:ind1"), Hypothesis("12", "index:ind1", multi_index_rule="all")])
    check_all(par, [res])
    hv = hypothesis_verdicts(par)
    assert (hv["11"].status, hv["11"].reason) == (SUPPORTED, "any_index_significant")
    assert (hv["11"].significant_rows, hv["11"].nonsignificant_rows) == (("g=2",), ("g=3",))
    assert _multi_text("집단 대비 중 하나 이상의 조절된 매개지수가 유의하면 채택하는 기준에 따라 가설 11은 채택되었다.",
                       G2, G3) in par.text
    assert (hv["12"].status, hv["12"].reason) == (REJECTED, "not_all_index_significant")
    assert _multi_text("모든 집단 대비의 조절된 매개지수가 유의하면 채택하는 기준에 따라 가설 12는 기각되었다.",
                       G2, G3) in par.text
    # 기대 방향을 주지 않으면 방향 문장을 붙이지 않는다 (notes 에는 남긴다)
    assert "기대 방향은 적용하지 않았다" not in par.text
    assert hv["11"].notes == (T.NOTE_DIRECTION_NOT_APPLIED,)
    # 이름표가 없어도 집단 대비를 수의 근거와 함께 쓴다
    par = process_paragraph(res, None, hypotheses=[Hypothesis("11", "index:ind1")])
    check_all(par, [res])
    assert "agegrp = 2.000인 집단과 agegrp = 1.000인 기준 집단 간" in par.text
    # 문단 밖에서 판정만으로 문장을 만들 때는 행 키를 그대로 쓴다
    hp = hypothesis_paragraph(hv["11"])
    check_numbers(hp, [res])
    assert hp.text.startswith("ind1 경로에서 g=2인 집단과 기준 집단 간 조건부 간접효과의 차이")


@pytest.mark.parametrize(("method", "target", "criterion"), [
    ("bootstrap", "indirect", "부트스트랩 95% 신뢰구간 기준"),
    ("sobel", "sobel", "Sobel 검정 기준"),
    ("baron_kenny", "mediation", "Baron과 Kenny의 단계별 판정 기준"),
])
def test_mediation_verdict_names_criterion(method, target, criterion):
    """T-37 #3: 매개 가설의 판정 문장은 쓴 기준을 밝힌다 (세 기준 모두)."""
    if method == "bootstrap":
        res = F.process_result("s1", 1)
        par = process_paragraph(res, L, hypotheses=[Hypothesis("13", target, "+")])
        results = [res]
    else:
        bk, sob = F.baron_kenny_result("s1_run1")
        par = baron_kenny_paragraph(bk, L, sobel=sob, hypotheses=[Hypothesis("13", target, "+")])
        results = {None: bk, "sobel": sob}
    check_all(par, results)
    v = hypothesis_verdicts(par)["13"]
    assert v.criterion == method
    word = {SUPPORTED: "채택", REJECTED: "기각"}[v.status]
    assert f"따라서 {criterion}에 따라 가설 13은 {word}되었다." in par.text


def test_mediation_criterion_override_on_paragraph():
    """T-37 #3: 문단의 기준과 다른 기준을 가설에 정하면 그 기준으로만 (근거가 없으면 보류)."""
    bk, _ = F.baron_kenny_result("s1_run1")
    par = baron_kenny_paragraph(bk, L, hypotheses=[Hypothesis("14", "mediation", method="sobel")])
    v = hypothesis_verdicts(par)["14"]
    assert (v.status, v.reason, v.criterion) == (UNDETERMINED, "criterion_unavailable", "sobel")
    assert "가설 14는 Sobel 검정 기준으로 판정하도록 지정되었으나 결과에 그 기준의 값이 없어 보류되었다" in par.text
    res = F.process_result("s1", 1)
    par = process_paragraph(res, L, hypotheses=[Hypothesis("15", "indirect", method="baron_kenny")])
    assert hypothesis_verdicts(par)["15"].reason == "criterion_unavailable"
    with pytest.raises(ValueError):
        process_paragraph(res, L, hypotheses=[Hypothesis("16", "indirect", method="percentile")])
    with pytest.raises(ValueError):  # 매개가 아닌 target 에는 method 를 쓸 수 없다
        process_paragraph(res, L, hypotheses=[Hypothesis("17", "a", method="sobel")])


def test_separate_estimation_note():
    """T-37 #5: 경로를 가설마다 따로 추정한 분석의 표 주석."""
    note = "경로를 따로 추정한 결과이며 한 모형으로 동시에 추정한 값과 다를 수 있음"
    assert T.SEPARATE_ESTIMATION_NOTE == note
    assert separate_estimation_note(True) == note
    assert separate_estimation_note(False) is None
    with pytest.raises(TypeError):
        separate_estimation_note(1)


def test_process_hypothesis_targets_model4():
    res = F.process_result("s1", 1)
    hyps = [Hypothesis("1-1", "a", "+"), Hypothesis("1-2", "b", "-"), Hypothesis("1-3", "c_prime", "+"),
            Hypothesis("1-4", "indirect", "+"), Hypothesis("1-5", "c", "+")]
    par = process_paragraph(res, L, hypotheses=hyps)
    check_all(par, [res])
    hv = hypothesis_verdicts(par)
    assert hv["1-1"].status == SUPPORTED
    assert (hv["1-2"].status, hv["1-2"].reason) == (REJECTED, "opposite_direction")
    # T-37 #4: 반대 방향으로 유의 — 문장과 판정 notes 모두
    assert hv["1-2"].notes == ("가설과 반대 방향으로 유의",)
    assert ("효과는 통계적으로 유의하였으나 가설과 반대 방향으로 나타났으므로(가설과 반대 방향으로 유의), "
            "가설 1-2는 기각되었다(연구자의 검토가 필요하다).") in par.text
    assert "따라서 부트스트랩 95% 신뢰구간 기준에 따라 가설 1-4는 채택되었다." in par.text
    parent = aggregate("1", [hv[k] for k in ("1-1", "1-2", "1-3", "1-4")])
    assert parent.status == "부분채택"
    hp = hypothesis_paragraph(parent)
    assert hp.text == "따라서 가설 1은 부분채택되었다."
    check_statements(hp, [res])
    o = override(hv["1-2"], SUPPORTED, "역코딩 확인 결과 방향 해석을 바꿈")
    assert aggregate("1", [hv["1-1"], o, hv["1-3"], hv["1-4"]]).status == ADOPTED
    text = hypothesis_paragraph(o).text
    assert text.startswith("따라서 가설 1-2는 채택되었다.") and "자동 판정: 기각" in text
    assert "가설과 반대 방향으로 유의" not in text  # 연구자가 정한 판정에는 자동 판정의 주석을 쓰지 않음
    pend = aggregate("2", [hv["1-1"], override(hv["1-3"], UNDETERMINED, "검토 중")])
    assert pend.status == PENDING
    assert hypothesis_paragraph(pend).text == "가설 2는 하위 가설 1-3의 판정이 보류되어 보류되었다."
    with pytest.raises(ValueError):
        process_paragraph(res, L, hypotheses=[Hypothesis("x", "nope")])


# ---------------------------------------------------------------------------
# 값이 없거나 오류인 결과, 표시 방식, 표시 일관성
# ---------------------------------------------------------------------------


def _set_cell(res, table, row, col, value, reason=None):
    for t in res["tables"]:
        if t["id"] == table:
            for c in t["cells"]:
                if c["row"] == row and c["col"] == col:
                    c["value"] = value
                    if reason:
                        c["reason"] = reason
                    return
    raise KeyError((table, row, col))


def test_missing_cells_give_neutral_sentences():
    res = copy.deepcopy(F.process_result("s1", 1))
    res["tables"] = [t for t in res["tables"] if t["id"] != "indirect_boot"]
    par = process_paragraph(res, L, hypotheses=[Hypothesis("1", "indirect")])
    check_all(par, [res])
    assert "판단할 수 없었다" in par.text and "0.056" not in par.text
    corr = copy.deepcopy(F.correlations_result("s1"))
    _set_cell(corr, "correlations", ["xa", "xb"], "p", None, "n < 3 이면 상관의 유의확률을 계산할 수 없음")
    par = correlation_paragraph(corr, L, hypotheses=[Hypothesis("2", "xb|xa", "+")])
    check_all(par, [corr])
    assert "직무요구와 직무자원의 상관의 값을 결과에서 구할 수 없어 통계적 유의성을 판단할 수 없었다." in par.text
    assert hypothesis_verdicts(par)["2"].status == UNDETERMINED


def test_error_results():
    err = {"status": "error", "messages": [{"level": "error", "code": "zero_variance", "detail": {}}],
           "options": {}, "tables": []}
    par = correlation_paragraph(err, L)
    assert par.text == "상관분석은 분석 오류로 계산되지 않았다(오류 코드: zero_variance)."
    assert par.statements == ()
    par = reliability_paragraph({"xa": err}, L)
    assert "직무요구의 신뢰도는 분석 오류로 계산되지 않았다(오류 코드: zero_variance)." in par.text


def test_p_modes():
    res = F.process_result("s1", 1)
    for mode, needle in (("A", "p = .000"), ("B", "p < .001"), ("C", "p < .001")):
        s = InterpretSettings(display=DisplaySettings(p_mode=mode))
        par = process_paragraph(res, L, s)
        assert needle in par.text
        check_all(par, [res], settings=s)


def test_display_consistency_in_sentence():
    corr = copy.deepcopy(F.correlations_result("s1"))
    _set_cell(corr, "correlations", ["xa", "xb"], "p", 0.04996)
    _set_cell(corr, "correlations", ["xa", "xc"], "p", 0.0500001)
    par = correlation_paragraph(corr, L)
    check_all(par, [corr])
    assert "직무요구와 직무자원(r = .321, p = .04996)" in par.text  # 유의 (p < .05) 쪽 문장
    assert "직무요구와 조직지원(r = .362, p > .050)" in par.text  # 유의하지 않음 쪽 문장
    sig = next(s for s in par.statements if "p = .04996" in par.text[s.span[0]:s.span[1]])
    assert "정적 상관이 나타났다" in par.text[sig.span[0]:sig.span[1]]
    # 신뢰구간 한계가 0 에 가까울 때
    res = copy.deepcopy(F.process_result("s1", 1))
    _set_cell(res, "indirect_boot", ["ind1"], "boot_llci", 0.00004)
    par = process_paragraph(res, L)
    check_all(par, [res])
    assert "[0.00004, 0.149]" in par.text


def test_alpha_setting():
    res = F.process_result("s1", 1)
    strict = InterpretSettings(alpha=0.001)
    par = process_paragraph(res, L, strict, hypotheses=[Hypothesis("1", "coef:y:xc")])
    check_all(par, [res], settings=strict)
    assert hypothesis_verdicts(par)["1"].status == REJECTED  # p = .011 ≥ .001


# ---------------------------------------------------------------------------
# 검토용 대표 문단 6개 (문구 변경 시 함께 고친다)
# ---------------------------------------------------------------------------

SNAPSHOTS = {
    "reliability_s1": (
        "측정도구의 내적 일관성 신뢰도를 확인하기 위해 Cronbach's α를 산출하였다. "
        "직무요구의 신뢰도는 α = .865로 나타났다. "
        "직무자원의 신뢰도는 α = .859로 나타났다. "
        "조직지원의 신뢰도는 α = .830으로 나타났다. "
        "직무열의의 신뢰도는 α = .889로 나타났다. "
        "자기효능감의 신뢰도는 α = .853으로 나타났다. "
        "직무성과의 신뢰도는 α = .889로 나타났다."
    ),
    "anova_s2_g3_ybv": (
        "학년에 따른 참여 의도의 차이를 검증하기 위해 일원분산분석을 실시하였다. "
        "집단별 평균과 표준편차는 저학년(M = 3.244, SD = 0.748), 중학년(M = 2.633, SD = 0.764), 고학년(M = 3.733, SD = 0.644)으로 나타났다. "
        "Levene의 등분산 검정 결과 등분산 가정이 충족되어(F(2, 57) = 0.214, p = .808) F 검정과 Scheffé 사후검정 결과를 보고하였다. "
        "분석 결과, 학년에 따른 참여 의도의 차이는 통계적으로 유의하였다(F(2, 57) = 8.232, p < .001). Scheffé 사후검정 결과, 중학년 < 저학년, 고학년의 차이를 보였다. "
        "따라서 가설 3은 채택되었다."
    ),
    "regression_s1_r1": (
        "직무성과에 대한 예측변수의 영향을 검증하기 위해 위계적 회귀분석을 실시하였다. "
        "1단계에서 직무요구, 직무자원, 조직지원을 투입한 결과, 모형은 통계적으로 유의하였다(R² = .252, F(3, 316) = 35.417, p < .001). 2단계에서 직무열의를 추가로 투입한 결과, 설명력의 증가는 통계적으로 유의하였다(ΔR² = .047, F(1, 315) = 21.226, p < .001). 최종 모형인 2단계의 회귀계수를 살펴본 결과는 다음과 같다. "
        "직무요구는 직무성과에 통계적으로 유의한 정(+)의 영향을 미치는 것으로 나타났다(B = 0.221, β = .237, t = 4.168, p < .001). 직무자원이 직무성과에 미치는 영향은 통계적으로 유의하지 않았다(B = 0.093, β = .097, t = 1.849, p = .065). 조직지원은 직무성과에 통계적으로 유의한 정(+)의 영향을 미치는 것으로 나타났다(B = 0.124, β = .134, t = 2.559, p = .011). 직무열의는 직무성과에 통계적으로 유의한 정(+)의 영향을 미치는 것으로 나타났다(B = 0.256, β = .260, t = 4.607, p < .001). 다중공선성을 확인한 결과 분산팽창지수(VIF)는 1.227~1.459의 범위로 기준값 10보다 작았다. "
        "잔차의 독립성을 확인하기 위한 Durbin-Watson 통계량은 1.979였다. "
        "따라서 가설 4-1은 기각되었다. "
        "따라서 가설 4-2는 채택되었다."
    ),
    "process_model4_s1_run1": (
        "직무요구와 직무성과의 관계에서 직무열의의 매개효과를 검증하기 위해 PROCESS macro Model 4를 이용하여 분석하였다. "
        "간접효과의 유의성은 5000회의 부트스트랩으로 구한 95% 신뢰구간으로 판단하였다. "
        "직무요구는 직무열의에 통계적으로 유의한 정(+)의 영향을 미치는 것으로 나타났다(B = 0.390, t = 7.962, p < .001). 직무열의는 직무성과에 통계적으로 유의한 정(+)의 영향을 미치는 것으로 나타났다(B = 0.256, t = 4.607, p < .001). 직무요구가 직무성과에 미치는 직접효과는 통계적으로 유의하였다(B = 0.221, t = 4.168, p < .001). 직무요구가 직무성과에 미치는 총효과는 통계적으로 유의하였다(B = 0.320, t = 6.427, p < .001). 직무요구 → 직무열의 → 직무성과 경로의 간접효과는 0.100이며, 95% 부트스트랩 신뢰구간 [0.056, 0.149]에 0이 포함되지 않아 통계적으로 유의하였다. "
        "직무요구 → 직무열의 → 직무성과 경로의 매개 유형은 부분매개로 나타났다. "
        "따라서 가설 1-1은 채택되었다. "
        "따라서 부트스트랩 95% 신뢰구간 기준에 따라 가설 1-2는 채택되었다."
    ),
    "process_model1_s1_run3": (
        "직무열의와 직무성과의 관계에서 자기효능감의 조절효과를 검증하기 위해 PROCESS macro Model 1을 이용하여 분석하였다. "
        "직무열의 × 자기효능감 상호작용은 직무성과에 대해 통계적으로 유의하였다(B = 0.147, t = 3.603, p < .001, ΔR² = .028). 자기효능감 = 2.944일 때 직무열의가 직무성과에 미치는 조건부 효과는 통계적으로 유의하지 않았다(B = 0.091, t = 1.324, p = .186). 자기효능감 = 3.998일 때 직무열의가 직무성과에 미치는 조건부 효과는 통계적으로 유의하였다(B = 0.246, t = 4.466, p < .001). 자기효능감 = 5.052일 때 직무열의가 직무성과에 미치는 조건부 효과는 통계적으로 유의하였다(B = 0.401, t = 5.640, p < .001). Johnson-Neyman 기법으로 확인한 결과, 자기효능감이 3.175보다 큰 구간(표본의 76.88%)에서 직무열의의 조건부 효과가 통계적으로 유의하였다. "
        "따라서 가설 2는 채택되었다."
    ),
    "process_model7_s1_run7": (
        "직무요구와 직무성과의 관계에서 직무열의의 매개효과가 자기효능감에 따라 달라지는지 검증하기 위해 PROCESS macro Model 7을 이용하여 분석하였다. "
        "간접효과의 유의성은 5000회의 부트스트랩으로 구한 95% 신뢰구간으로 판단하였다. "
        "직무요구 × 자기효능감 상호작용은 직무열의에 대해 통계적으로 유의하지 않았다(B = 0.020, t = 0.495, p = .621, ΔR² = .001). 직무요구가 직무성과에 미치는 직접효과는 통계적으로 유의하였다(B = 0.221, t = 4.168, p < .001). 자기효능감(평균중심화) = -1.054일 때 직무요구 → 직무열의 → 직무성과 경로의 조건부 간접효과는 0.083이며, 95% 부트스트랩 신뢰구간 [0.042, 0.132]에 0이 포함되지 않아 통계적으로 유의하였다. "
        "자기효능감(평균중심화) = 0.000일 때 직무요구 → 직무열의 → 직무성과 경로의 조건부 간접효과는 0.089이며, 95% 부트스트랩 신뢰구간 [0.050, 0.134]에 0이 포함되지 않아 통계적으로 유의하였다. "
        "자기효능감(평균중심화) = 1.054일 때 직무요구 → 직무열의 → 직무성과 경로의 조건부 간접효과는 0.094이며, 95% 부트스트랩 신뢰구간 [0.048, 0.150]에 0이 포함되지 않아 통계적으로 유의하였다. "
        "직무요구 → 직무열의 → 직무성과 경로의 조절된 매개지수는 0.005이며, 95% 부트스트랩 신뢰구간 [-0.017, 0.029]에 0이 포함되어 조절된 매개효과는 통계적으로 유의하지 않았다. "
        "따라서 가설 5는 기각되었다."
    ),
}


def snapshot_paragraphs() -> dict[str, Paragraph]:
    return {
        "reliability_s1": reliability_paragraph(F.reliability("s1"), L),
        "anova_s2_g3_ybv": anova_paragraph(F.anova_result("s2", "g3", "ybv"), dv="ybv", group="g3", labels=L,
                                           hypotheses=[Hypothesis("3", "difference")]),
        "regression_s1_r1": regression_paragraph(F.regression_result("s1_r1"), L,
                                                 hypotheses=[Hypothesis("4-1", "coef:xb", "+"),
                                                             Hypothesis("4-2", "step:2", "+")]),
        "process_model4_s1_run1": process_paragraph(F.process_result("s1", 1), L,
                                                    hypotheses=[Hypothesis("1-1", "a", "+"),
                                                                Hypothesis("1-2", "indirect", "+")]),
        "process_model1_s1_run3": process_paragraph(F.process_result("s1", 3), L,
                                                    hypotheses=[Hypothesis("2", "interaction", "+")]),
        "process_model7_s1_run7": process_paragraph(F.process_result("s1", 7), L,
                                                    hypotheses=[Hypothesis("5", "index", "+")]),
    }


def test_snapshots():
    pars = snapshot_paragraphs()
    for key, par in pars.items():
        assert par.text == SNAPSHOTS[key], f"{key}:\n{par.text}"

