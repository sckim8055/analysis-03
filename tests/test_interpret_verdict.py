"""T-33 interpret: 가설 판정 규칙 (순수 함수) 테스트."""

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
        judge(Claim("h", "direct", MediationEvidence("bootstrap")))


# ---------------------------------------------------------------------------
# mediation
# ---------------------------------------------------------------------------


def boot(lo, hi, est=0.1, expected=None):
    e = MediationEvidence("bootstrap", c(est, "indirect/ind1/effect"), c(lo, "indirect_boot/ind1/boot_llci"),
                          c(hi, "indirect_boot/ind1/boot_ulci"))
    return judge(Claim("h", "mediation", e, expected))


def test_mediation_bootstrap_strict_same_sign():
    assert boot(0.01, 0.2).significant is True
    assert boot(-0.2, -0.01, -0.1).significant is True
    assert boot(-0.01, 0.2).significant is False
    assert boot(0.0, 0.2).significant is False  # 한계가 정확히 0 → 유의하지 않음
    assert boot(-0.2, 0.0).significant is False
    assert boot(1e-12, 0.2).significant is True
    assert boot(-0.2, -0.01, -0.1, "+").reason == "opposite_direction"
    v = judge(Claim("h", "mediation", MediationEvidence("bootstrap", c(0.1), miss(), miss())))
    assert (v.status, v.reason) == (UNDETERMINED, "missing_evidence")
    v = judge(Claim("h", "mediation", MediationEvidence("bootstrap", c(0.1))))
    assert v.status == UNDETERMINED


def test_mediation_sobel_and_baron_kenny():
    sob = MediationEvidence("sobel", c(0.14), p=c(0.049))
    assert judge(Claim("h", "mediation", sob)).significant is True
    sob = MediationEvidence("sobel", c(0.14), p=c(0.05))
    assert judge(Claim("h", "mediation", sob)).significant is False
    for outcome, sig in ((2, True), (1, True), (0, False)):
        bk = MediationEvidence("baron_kenny", outcome=c(outcome, "judgment/judgment/outcome"))
        v = judge(Claim("h", "mediation", bk))
        assert v.significant is sig
    # 방향 기대 + BK 판정만 (부호를 알 수 없음) → undetermined
    bk = MediationEvidence("baron_kenny", outcome=c(2))
    assert judge(Claim("h", "mediation", bk, "+")).reason == "direction_unavailable"
    bk = MediationEvidence("baron_kenny", c(0.14), outcome=c(1))
    assert judge(Claim("h", "mediation", bk, "+")).status == SUPPORTED
    with pytest.raises(ValueError):
        judge(Claim("h", "mediation", MediationEvidence("magic")))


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


def modmed(model, index, lo, hi, expected=None, n_rows=1):
    e = ModeratedMediationEvidence(model, None if index is None else c(index), None if lo is None else c(lo),
                                   None if hi is None else c(hi), n_rows)
    return judge(Claim("h", "moderated_mediation", e, expected))


def test_moderated_mediation_rules():
    assert modmed(7, 0.05, 0.01, 0.1).status == SUPPORTED
    assert modmed(7, 0.05, -0.01, 0.1).status == REJECTED
    assert modmed(7, 0.05, 0.0, 0.1).status == REJECTED  # 0 은 제외하지 않음
    assert modmed(7, -0.05, -0.1, -0.01, "+").reason == "opposite_direction"
    for model in (58, 59, 92):
        v = modmed(model, None, None, None)
        assert (v.status, v.reason, v.significant) == (UNDETERMINED, "no_index_for_model", None)
    assert modmed(7, None, None, None).reason == "missing_evidence"
    assert modmed(8, None, None, None, n_rows=2).reason == "multiple_indices"
    # 지수가 있으면 (예: 이분형 W 의 모형 58) 그 CI 로 판정
    assert modmed(58, 0.1, 0.01, 0.2).status == SUPPORTED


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
    o = override(v, SUPPORTED, "선행연구와 일관된 방향")
    assert (o.status, o.auto_status, o.override_reason) == (SUPPORTED, REJECTED, "선행연구와 일관된 방향")
    assert v.status == REJECTED  # 원본은 그대로
    # 모음은 최종 status 를 쓴다
    assert aggregate("1", [o, leaf(2, SUPPORTED)]).status == ADOPTED
    assert aggregate("1", [v, leaf(2, SUPPORTED)]).status == PARTIAL
    # 연구자가 보류된 판정을 정함
    u = override(leaf(3, UNDETERMINED), REJECTED, "지수가 없는 모형: 조건부 간접효과 검토 결과")
    assert aggregate("1", [u]).status == NOT_ADOPTED
    p = aggregate("1", [leaf(1, SUPPORTED), leaf(2, REJECTED)])
    po = override(p, ADOPTED, "검토")
    assert isinstance(po, HypothesisVerdict) and (po.status, po.auto_status) == (ADOPTED, PARTIAL)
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
