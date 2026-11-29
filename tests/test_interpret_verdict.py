"""T-33 interpret: 가설 판정 규칙 (순수 함수) 테스트. T-37: 결정표 D15 에 맞춘 규칙."""

from __future__ import annotations

import itertools

import pytest

from interpret.cells import Cell
from interpret.verdict import (
    ADOPTED,
    FULL_MEDIATION,
    NO_MEDIATION,
    NOT_ADOPTED,
    PARTIAL,
    PARTIAL_MEDIATION,
    PENDING,
    REJECTED,
    SUPPORTED,
    UNDETERMINED,
    Claim,
    DifferenceEvidence,
    DirectEvidence,
    HypothesisVerdict,
    IndexRow,
    MediationEvidence,
    ModeratedMediationEvidence,
    ModerationEvidence,
    Verdict,
    aggregate,
    judge,
    mediation_type,
    override,
)


def c(value, name="t/r/c"):
    return Cell(name, value, "estimate")


def miss(name="t/r/c", reason="missing_cell"):
    return Cell(name, None, None, reason)


def direct(p, est=1.0, expected=None, alpha=0.05):
    return judge(Claim("h", "direct", DirectEvidence(c(est, "t/r/b"), c(p, "t/r/p")), expected, alpha))


# ---------------------------------------------------------------------------
# direct
# ---------------------------------------------------------------------------


def test_direct_strict_alpha():
    assert direct(0.0499999).significant is True
    assert direct(0.05).significant is False  # p == alpha 는 유의하지 않음
    assert direct(0.05).reason == "not_significant"
    assert direct(0.0101, alpha=0.01).significant is False
    assert direct(0.0099, alpha=0.01).significant is True
    v = direct(0.001)
    assert (v.status, v.auto_status, v.reason, v.sign) == (SUPPORTED, SUPPORTED, None, "+")
    assert v.evidence == ("t/r/b", "t/r/p")


def test_direction_rules():
    assert direct(0.01, 0.3, "+").status == SUPPORTED
    assert direct(0.01, -0.3, "-").status == SUPPORTED  # "-" 와 "−" 모두 받는다
    assert direct(0.01, -0.3, "−").status == SUPPORTED
    v = direct(0.01, -0.3, "+")
    assert (v.status, v.reason, v.significant) == (REJECTED, "opposite_direction", True)
    v = direct(0.20, -0.3, "+")
    assert (v.status, v.reason) == (REJECTED, "not_significant")  # 유의하지 않으면 방향을 보지 않음
    v = direct(0.01, 0.0, "+")
    assert (v.status, v.reason) == (UNDETERMINED, "zero_estimate")
    with pytest.raises(ValueError):
        Claim("h", "direct", DirectEvidence(c(1.0), c(0.1)), "up")


def test_direct_missing_evidence():
    v = judge(Claim("h", "direct", DirectEvidence(c(0.3), miss("t/r/p", "n < 3"))))
    assert (v.status, v.reason, v.significant) == (UNDETERMINED, "missing_evidence", None)
    assert v.missing == (("t/r/p", "n < 3"),)
    # 방향을 기대하는데 추정값이 없음
    v = judge(Claim("h", "direct", DirectEvidence(miss("t/r/b"), c(0.01)), "+"))
    assert (v.status, v.reason) == (UNDETERMINED, "direction_unavailable")
    # 방향을 기대하지 않으면 추정값이 없어도 유의성으로 판정
    assert judge(Claim("h", "direct", DirectEvidence(miss("t/r/b"), c(0.01)))).status == SUPPORTED


def test_claim_validation():
    with pytest.raises(ValueError):
        Claim("h", "nope", None)
    with pytest.raises(ValueError):
        Claim("h", "direct", DirectEvidence(c(1.0), c(0.1)), alpha=0)
    with pytest.raises(TypeError):
        judge(Claim("h", "direct", MediationEvidence()))


# ---------------------------------------------------------------------------
# mediation
# ---------------------------------------------------------------------------


def med(e, expected=None, method="bootstrap"):
    return judge(Claim("h", "mediation", e, expected, method=method))


def boot(lo, hi, est=0.1, expected=None):
    e = MediationEvidence(c(est, "indirect/ind1/effect"), c(lo, "indirect_boot/ind1/boot_llci"),
                          c(hi, "indirect_boot/ind1/boot_ulci"))
    return med(e, expected)


def test_mediation_bootstrap_strict_same_sign():
    assert boot(0.01, 0.2).significant is True
    assert boot(-0.2, -0.01, -0.1).significant is True
    assert boot(-0.01, 0.2).significant is False
    assert boot(0.0, 0.2).significant is False  # 한계가 정확히 0 → 유의하지 않음
    assert boot(-0.2, 0.0).significant is False
    assert boot(1e-12, 0.2).significant is True
    assert boot(-0.2, -0.01, -0.1, "+").reason == "opposite_direction"
    assert boot(0.01, 0.2).criterion == "bootstrap"
    # 부트스트랩을 했는데 셀 값이 없음 → missing_evidence
    v = med(MediationEvidence(c(0.1), miss(), miss()))
    assert (v.status, v.reason) == (UNDETERMINED, "missing_evidence")


def test_mediation_sobel_and_baron_kenny():
    sob = MediationEvidence(c(0.14), p=c(0.049))
    assert med(sob, method="sobel").significant is True
    sob = MediationEvidence(c(0.14), p=c(0.05))
    assert med(sob, method="sobel").significant is False
    for outcome, sig in ((2, True), (1, True), (0, False)):
        bk = MediationEvidence(outcome=c(outcome, "judgment/judgment/outcome"))
        v = med(bk, method="baron_kenny")
        assert v.significant is sig and v.criterion == "baron_kenny"
    # 방향 기대 + BK 판정만 (부호를 알 수 없음) → undetermined
    bk = MediationEvidence(outcome=c(2))
    assert med(bk, "+", "baron_kenny").reason == "direction_unavailable"
    bk = MediationEvidence(c(0.14), outcome=c(1))
    assert med(bk, "+", "baron_kenny").status == SUPPORTED


def test_mediation_method_must_be_exactly_one():
    """T-37 #3: 매개 주장의 method 는 bootstrap / sobel / baron_kenny 중 정확히 하나."""
    for bad in (None, "magic", "Bootstrap", ""):
        with pytest.raises(ValueError):
            Claim("h", "mediation", MediationEvidence(), method=bad)
    with pytest.raises(ValueError):  # 매개가 아닌 주장에는 method 를 쓰지 않는다
        Claim("h", "direct", DirectEvidence(c(1.0), c(0.1)), method="sobel")


def test_mediation_criterion_unavailable_never_falls_back():
    """T-37 #3: 기준의 근거가 결과에 없으면 criterion_unavailable (다른 기준으로 대신하지 않음)."""
    # 부트스트랩 기준인데 boot = 0 (CI 없음) — Sobel p 와 BK 판정이 있어도 쓰지 않는다
    rich = MediationEvidence(c(0.14), None, None, c(0.001, "normal_theory/ind1/p"), c(2), None)
    v = med(rich, "+", "bootstrap")
    assert (v.status, v.reason, v.significant, v.criterion) == (UNDETERMINED, "criterion_unavailable", None,
                                                               "bootstrap")
    # Sobel 기준인데 Sobel p 가 없음 — CI 가 유의해도 쓰지 않는다
    ci_only = MediationEvidence(c(0.1), c(0.01), c(0.2))
    v = med(ci_only, method="sobel")
    assert (v.status, v.reason, v.criterion) == (UNDETERMINED, "criterion_unavailable", "sobel")
    assert med(ci_only, method="bootstrap").status == SUPPORTED
    # BK 기준인데 단계 판정이 없음
    v = med(MediationEvidence(c(0.1), c(0.01), c(0.2), c(0.001)), method="baron_kenny")
    assert (v.status, v.reason, v.criterion) == (UNDETERMINED, "criterion_unavailable", "baron_kenny")
    # 셀은 있는데 값이 없음은 missing_evidence
    assert med(MediationEvidence(c(0.1), p=miss()), method="sobel").reason == "missing_evidence"
    assert med(MediationEvidence(outcome=miss()), method="baron_kenny").reason == "missing_evidence"
    # 부트스트랩 기준은 신뢰수준 셀을 판정에 남긴다 (문장에 '부트스트랩 95% 신뢰구간 기준')
    conf = Cell("options/conf", 95.0, "option")
    v = med(MediationEvidence(c(0.1), c(0.01), c(0.2), conf=conf))
    assert v.conf == conf
    assert med(MediationEvidence(c(0.1), p=c(0.01), conf=conf), method="sobel").conf is None


# ---------------------------------------------------------------------------
# moderation, moderated mediation
# ---------------------------------------------------------------------------


def test_moderation_single_and_multi():
    single = ModerationEvidence(1, c(0.15, "eq_y_coefficients/Int_1/coeff"), c(0.0004, "eq_y_coefficients/Int_1/p"),
                                c(0.0004, "eq_y_interactions/X*W/p"))
    v = judge(Claim("h", "moderation", single, "+"))
    assert v.status == SUPPORTED and v.evidence == ("eq_y_coefficients/Int_1/coeff", "eq_y_coefficients/Int_1/p")
    multi = ModerationEvidence(2, None, None, c(0.76, "eq_y_interactions/X*W/p"))
    v = judge(Claim("h", "moderation", multi))
    assert (v.status, v.reason, v.evidence) == (REJECTED, "not_significant", ("eq_y_interactions/X*W/p",))
    multi = ModerationEvidence(2, None, None, c(0.01))
    assert judge(Claim("h", "moderation", multi)).status == SUPPORTED
    # 곱항이 여럿이면 하나의 부호가 없다
    assert judge(Claim("h", "moderation", multi, "+")).reason == "direction_unavailable"


def modmed(model, index, lo, hi, expected=None):
    e = ModeratedMediationEvidence(model, None if index is None else c(index), None if lo is None else c(lo),
                                   None if hi is None else c(hi))
    return judge(Claim("h", "moderated_mediation", e, expected))


def index_rows(*cis):
    """지수 행 (g=2, g=3, …): cis = [(llci, ulci), …]; None 이면 값 없는 셀."""
    out = []
    for i, ci in enumerate(cis, 2):
        base = f"index_modmed/ind1.g={i}"
        boot = f"index_modmed_boot/ind1.g={i}"
        if ci is None:
            out.append(IndexRow(f"g={i}", c(0.1, f"{base}/index"), miss(f"{boot}/boot_llci"),
                                miss(f"{boot}/boot_ulci")))
        else:
            out.append(IndexRow(f"g={i}", c((ci[0] + ci[1]) / 2, f"{base}/index"),
                                c(ci[0], f"{boot}/boot_llci"), c(ci[1], f"{boot}/boot_ulci")))
    return ModeratedMediationEvidence(8, rows=tuple(out))


def multi(*cis, rule="any", expected=None):
    return judge(Claim("h", "moderated_mediation", index_rows(*cis), expected, multi_index_rule=rule))


def test_moderated_mediation_rules():
    assert modmed(7, 0.05, 0.01, 0.1).status == SUPPORTED
    assert modmed(7, 0.05, -0.01, 0.1).status == REJECTED
    assert modmed(7, 0.05, 0.0, 0.1).status == REJECTED  # 0 은 제외하지 않음
    assert modmed(7, -0.05, -0.1, -0.01, "+").reason == "opposite_direction"
    for model in (58, 59, 92):
        v = modmed(model, None, None, None)
        assert (v.status, v.reason, v.significant) == (UNDETERMINED, "no_index_for_model", None)
    assert modmed(7, None, None, None).reason == "missing_evidence"
    # 지수가 있으면 (예: 이분형 W 의 모형 58) 그 CI 로 판정
    assert modmed(58, 0.1, 0.01, 0.2).status == SUPPORTED


SIG, NS, ZERO = (0.01, 0.2), (-0.01, 0.2), (0.0, 0.2)


@pytest.mark.parametrize(
    ("cis", "rule", "status", "reason", "sig_rows", "ns_rows"),
    [
        # any (기본): 하나 이상 유의 → 채택
        ((SIG, NS), "any", SUPPORTED, "any_index_significant", ("g=2",), ("g=3",)),
        ((NS, SIG), "any", SUPPORTED, "any_index_significant", ("g=3",), ("g=2",)),
        ((SIG, SIG), "any", SUPPORTED, "any_index_significant", ("g=2", "g=3"), ()),
        ((NS, NS), "any", REJECTED, "no_index_significant", (), ("g=2", "g=3")),
        ((ZERO, NS, NS), "any", REJECTED, "no_index_significant", (), ("g=2", "g=3", "g=4")),  # 한계 0 은 엄격
        # all: 모두 유의해야 채택
        ((SIG, SIG), "all", SUPPORTED, "all_index_significant", ("g=2", "g=3"), ()),
        ((SIG, NS), "all", REJECTED, "not_all_index_significant", ("g=2",), ("g=3",)),
        ((NS, NS), "all", REJECTED, "no_index_significant", (), ("g=2", "g=3")),
        # manual: 보류 (집단 대비별 유의 여부는 남긴다)
        ((SIG, NS), "manual", UNDETERMINED, "multiple_indices", ("g=2",), ("g=3",)),
    ],
)
def test_multi_index_rules(cis, rule, status, reason, sig_rows, ns_rows):
    """T-37 #1: 다범주 조절변수의 지수 행이 여럿일 때 (결정표 D15)."""
    v = multi(*cis, rule=rule)
    assert (v.status, v.auto_status, v.reason) == (status, status, reason)
    assert (v.significant_rows, v.nonsignificant_rows) == (sig_rows, ns_rows)
    assert v.significant is ({SUPPORTED: True, REJECTED: False}.get(status))
    # 모든 행의 근거 셀 (지수, 하한, 상한)
    keys = [f"g={i}" for i in range(2, 2 + len(cis))]
    assert v.evidence == tuple(a for k in keys for a in (f"index_modmed/ind1.{k}/index",
                                                         f"index_modmed_boot/ind1.{k}/boot_llci",
                                                         f"index_modmed_boot/ind1.{k}/boot_ulci"))
    assert v.notes == ("여러 집단 대비의 지수를 함께 판정하므로 가설의 기대 방향은 적용하지 않았다",)
    assert v.sign is None


def test_multi_index_direction_not_applied_and_missing():
    # 기대 방향을 주어도 적용하지 않는다 (지수가 음수여도 채택)
    v = multi((-0.2, -0.01), NS, expected="+")
    assert (v.status, v.reason, v.expected) == (SUPPORTED, "any_index_significant", "+")
    assert multi((-0.2, -0.01), (-0.3, -0.02), rule="all", expected="+").status == SUPPORTED
    # 행 하나라도 값이 없으면 보류 (any 에서 다른 행이 유의해도)
    v = multi(SIG, None)
    assert (v.status, v.reason) == (UNDETERMINED, "missing_evidence")
    assert v.missing == (("index_modmed_boot/ind1.g=3/boot_llci", "missing_cell"),
                         ("index_modmed_boot/ind1.g=3/boot_ulci", "missing_cell"))
    assert multi(SIG, None, rule="manual").reason == "multiple_indices"
    with pytest.raises(ValueError):
        Claim("h", "moderated_mediation", index_rows(SIG, NS), multi_index_rule="majority")


def test_opposite_direction_note():
    """T-37 #4: 반대 방향으로 유의하면 판정 notes 에 '가설과 반대 방향으로 유의'."""
    v = direct(0.01, -0.3, "+")
    assert (v.status, v.reason, v.notes) == (REJECTED, "opposite_direction", ("가설과 반대 방향으로 유의",))
    assert direct(0.01, 0.3, "+").notes == ()
    assert direct(0.20, -0.3, "+").notes == ()  # 유의하지 않으면 방향 주석 없음
    assert boot(-0.2, -0.01, -0.1, "+").notes == ("가설과 반대 방향으로 유의",)


# ---------------------------------------------------------------------------
# difference
# ---------------------------------------------------------------------------


def tt(levene, p_eq, p_welch, diff=0.5, expected=None):
    e = DifferenceEvidence("independent_t", c(p_eq, "t_test/equal_variances/p"), c(p_welch, "t_test/welch/p"),
                           None if levene is None else c(levene, "levene/mean_based/p"),
                           c(diff, "t_test/equal_variances/mean_difference"))
    return judge(Claim("h", "difference", e, expected))


def test_difference_row_choice():
    v = tt(0.05, 0.03, 0.07)  # Levene p == .05 → 등분산 행 (≥ .05)
    assert (v.chosen, v.significant) == ("standard", True)
    assert "t_test/equal_variances/p" in v.evidence and "t_test/welch/p" not in v.evidence
    v = tt(0.0499, 0.03, 0.07)
    assert (v.chosen, v.significant) == ("alternative", False)
    assert "t_test/welch/p" in v.evidence
    v = tt(None, 0.03, 0.07)
    assert (v.status, v.reason) == (UNDETERMINED, "levene_unavailable")
    assert tt(0.5, 0.01, 0.01, -0.2, "+").reason == "opposite_direction"
    assert tt(0.5, 0.01, 0.01, 0.2, "+").status == SUPPORTED


def test_difference_anova_paired_chi():
    an = DifferenceEvidence("anova", c(0.2), c(0.01), c(0.01))
    v = judge(Claim("h", "difference", an))
    assert (v.chosen, v.status) == ("alternative", SUPPORTED)
    assert judge(Claim("h", "difference", an, "+")).reason == "direction_unavailable"
    pt = DifferenceEvidence("paired_t", c(0.03), estimate=c(-0.4))
    assert judge(Claim("h", "difference", pt, "−")).status == SUPPORTED
    chi = DifferenceEvidence("chi_square", c(0.6))
    assert judge(Claim("h", "difference", chi)).status == REJECTED
    chi = DifferenceEvidence("chi_square", miss())
    assert judge(Claim("h", "difference", chi)).status == UNDETERMINED
    with pytest.raises(ValueError):
        judge(Claim("h", "difference", DifferenceEvidence("ks", c(0.1))))


# ---------------------------------------------------------------------------
# 모음 (하위 가설 3개까지 모든 조합), 수동 판정, 매개 유형
# ---------------------------------------------------------------------------


def leaf(i: int, status: str) -> Verdict:
    sig = {SUPPORTED: True, REJECTED: False, UNDETERMINED: None}[status]
    return Verdict(f"1-{i}", "direct", status, status, sig, None, (f"t/{i}/p",))


def expected_parent(statuses):
    if UNDETERMINED in statuses:
        return PENDING
    if all(s == SUPPORTED for s in statuses):
        return ADOPTED
    if not any(s == SUPPORTED for s in statuses):
        return NOT_ADOPTED
    return PARTIAL


AGG_CASES = [combo for k in (1, 2, 3)
             for combo in itertools.product((SUPPORTED, REJECTED, UNDETERMINED), repeat=k)]


def test_aggregation_case_count():
    assert len(AGG_CASES) == 3 + 9 + 27


@pytest.mark.parametrize("statuses", AGG_CASES, ids=lambda s: "-".join(x[0] for x in s))
def test_aggregation_table(statuses):
    children = [leaf(i, s) for i, s in enumerate(statuses, 1)]
    parent = aggregate("1", children)
    assert parent.status == parent.auto_status == expected_parent(statuses)
    assert parent.children == tuple(f"1-{i}" for i in range(1, len(statuses) + 1))
    assert parent.undetermined == tuple(f"1-{i}" for i, s in enumerate(statuses, 1) if s == UNDETERMINED)
    assert parent.evidence == tuple(f"t/{i}/p" for i in range(1, len(statuses) + 1))


def test_aggregation_errors():
    with pytest.raises(ValueError):
        aggregate("1", [])
    with pytest.raises(ValueError):
        aggregate("1", [leaf(1, SUPPORTED), leaf(1, REJECTED)])
    with pytest.raises(TypeError):
        aggregate("1", [aggregate("1a", [leaf(1, SUPPORTED)])])


def test_override():
    v = leaf(1, REJECTED)
    with pytest.raises(ValueError):
        override(v, SUPPORTED, "")
    with pytest.raises(ValueError):
        override(v, SUPPORTED, "   ")
    with pytest.raises(ValueError):
        override(v, ADOPTED, "사유")  # 하위 판정에는 하위 상태만
    assert v.decided_by == "rule"
    o = override(v, SUPPORTED, "선행연구와 일관된 방향")
    assert (o.status, o.auto_status, o.override_reason) == (SUPPORTED, REJECTED, "선행연구와 일관된 방향")
    assert o.decided_by == "user"
    assert v.status == REJECTED  # 원본은 그대로
    # 모음은 최종 status 를 쓴다
    assert aggregate("1", [o, leaf(2, SUPPORTED)]).status == ADOPTED
    assert aggregate("1", [v, leaf(2, SUPPORTED)]).status == PARTIAL
    # 연구자가 보류된 판정을 정함
    u = override(leaf(3, UNDETERMINED), REJECTED, "지수가 없는 모형: 조건부 간접효과 검토 결과")
    assert aggregate("1", [u]).status == NOT_ADOPTED
    # T-37 #2: 지수가 없는 모형의 보류 판정을 연구자가 정하면 decided_by = "user"
    no_index = modmed(58, None, None, None)
    assert (no_index.reason, no_index.decided_by) == ("no_index_for_model", "rule")
    decided = override(no_index, SUPPORTED, "조건부 간접효과가 W 에 따라 커짐")
    assert (decided.status, decided.auto_status, decided.decided_by) == (SUPPORTED, UNDETERMINED, "user")
    assert decided.reason == "no_index_for_model"
    p = aggregate("1", [leaf(1, SUPPORTED), leaf(2, REJECTED)])
    po = override(p, ADOPTED, "검토")
    assert isinstance(po, HypothesisVerdict) and (po.status, po.auto_status) == (ADOPTED, PARTIAL)
    assert (p.decided_by, po.decided_by) == ("rule", "user")
    with pytest.raises(ValueError):
        override(p, SUPPORTED, "검토")
    with pytest.raises(TypeError):
        override("채택", ADOPTED, "검토")


def test_mediation_type():
    sig, ns, und = leaf(1, SUPPORTED), leaf(2, REJECTED), leaf(3, UNDETERMINED)
    assert mediation_type(sig, ns).label == FULL_MEDIATION
    assert mediation_type(sig, sig).label == PARTIAL_MEDIATION
    assert mediation_type(ns, sig).label == NO_MEDIATION
    assert mediation_type(ns, ns).label == NO_MEDIATION
    assert mediation_type(und, sig).label is None
    assert mediation_type(sig, und).label is None
    assert mediation_type(sig, ns).evidence == ("t/1/p", "t/2/p")
    # 방향으로 기각된 간접효과도 유의하면 매개 유형은 유의성으로 정한다
    opp = Verdict("x", "mediation", REJECTED, REJECTED, True, "opposite_direction", ("a",))
    assert mediation_type(opp, ns).label == FULL_MEDIATION
