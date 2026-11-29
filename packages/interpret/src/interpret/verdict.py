"""가설 판정 규칙 (순수 함수: 데이터클래스 입력, 데이터클래스 출력).

모든 판정은 셀의 정확한 값으로 한다 (표시·반올림된 값으로 하지 않는다).

유의성 (alpha 기본 .05, Claim.alpha 로 바꿀 수 있음)
- ``direct`` (회귀·PROCESS 계수, 상관): p < alpha (엄격한 부등호).
- ``mediation``: 주장(Claim.method) 에 정한 기준 하나로만 판정한다 (bootstrap / sobel / baron_kenny 중
  정확히 하나; 다른 기준으로 대신 판정하지 않는다).
  - ``bootstrap``: BootLLCI 와 BootULCI 가 엄격하게 같은 부호 (한계가 정확히 0 이면 유의하지 않음)
  - ``sobel``: p < alpha
  - ``baron_kenny``: 엔진의 단계 판정 (judgment/outcome: 2 완전매개, 1 부분매개 → 유의, 0 → 유의하지 않음)
  - 정한 기준의 근거가 결과에 아예 없으면 (예: bootstrap 인데 boot = 0) undetermined
    (이유 ``criterion_unavailable``). 근거 셀은 있으나 값이 없으면 ``missing_evidence``.
- ``moderation``: 곱항이 하나면 상호작용 계수의 p < alpha, 곱항이 여럿(다범주 조절변수)이면
  R² 변화량 F 검정의 p < alpha.
- ``moderated_mediation``: 조절된 매개지수의 부트스트랩 신뢰구간이 0 을 포함하지 않음 (같은 엄격 규칙).
  지수가 없는 모형 (58, 59, 92 에서 조절변수가 연속형일 때) 은 ``undetermined`` (이유
  ``no_index_for_model``): 조건부 간접효과를 보고 연구자가 판정한다 (사용자 판정; override 하면
  decided_by = "user").
  다범주 조절변수로 지수 행이 여럿 (기준 집단이 아닌 집단마다 하나) 이고 주장이 한 행을 고르지 않았으면
  Claim.multi_index_rule 로 판정한다 (결정표 D15):
  - ``"any"`` (기본): 하나 이상의 행의 신뢰구간이 0 을 포함하지 않으면 supported
    (이유 ``any_index_significant``), 하나도 없으면 rejected (``no_index_significant``)
  - ``"all"``: 모든 행이 유의하면 supported (``all_index_significant``), 그렇지 않으면 rejected
    (하나도 없으면 ``no_index_significant``, 일부만이면 ``not_all_index_significant``)
  - ``"manual"``: undetermined (``multiple_indices``; 연구자가 판정)
  어느 규칙이든 판정에 유의한 행·유의하지 않은 행의 키 (예: ``g=2`` 는 g=2 집단 대 기준 집단) 와
  모든 행의 근거 셀을 남긴다. 행 하나라도 값이 없으면 undetermined (``missing_evidence``).
  기대 방향(expected)은 여러 행 판정에 적용하지 않는다 (판정 notes 에 그 사실을 남긴다).
- ``difference``: 독립표본 t (Levene p ≥ .05 이면 등분산 가정 행, 아니면 Welch 행), 일원분산분석
  (Levene p ≥ .05 이면 F, 아니면 Welch F), 대응표본 t, 카이제곱: p < alpha.

방향: expected ∈ {"+", "−", None} ("-" 도 받는다).
- supported = 유의 AND (expected 가 None 또는 sign(추정값) == expected)
- 유의하지만 방향이 반대 → rejected (이유 ``opposite_direction``; 판정 notes 에 "가설과 반대 방향으로 유의";
  연구자 판단 필요)
- 유의하지 않음 → rejected (이유 ``not_significant``)
- 근거가 없거나 계산되지 않음 → undetermined (이유와 함께)
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from interpret import templates as T
from interpret.cells import Cell

ALPHA = 0.05
LEVENE_ALPHA = 0.05  # 독립표본 t·일원분산분석의 행 선택 기준 (statcore.group_tests 의 choice 와 같음)

SUPPORTED = "supported"
REJECTED = "rejected"
UNDETERMINED = "undetermined"
LEAF_STATUSES = (SUPPORTED, REJECTED, UNDETERMINED)

ADOPTED = "채택"
NOT_ADOPTED = "기각"
PARTIAL = "부분채택"
PENDING = "보류"
PARENT_STATUSES = (ADOPTED, NOT_ADOPTED, PARTIAL, PENDING)

# 하위 판정 → 가설 문장의 판정 이름
LEAF_DECISION = {SUPPORTED: ADOPTED, REJECTED: NOT_ADOPTED, UNDETERMINED: PENDING}

KINDS = ("direct", "mediation", "moderation", "moderated_mediation", "difference")
MEDIATION_METHODS = ("bootstrap", "sobel", "baron_kenny")
DIFFERENCE_TESTS = ("independent_t", "anova", "paired_t", "chi_square")
NO_INDEX_MODELS = frozenset({58, 59, 92})
MULTI_INDEX_RULES = ("any", "all", "manual")

# 판정한 주체 (Verdict.decided_by)
DECIDED_BY_RULE = "rule"
DECIDED_BY_USER = "user"

# 이유 코드
NOT_SIGNIFICANT = "not_significant"
OPPOSITE_DIRECTION = "opposite_direction"
MISSING_EVIDENCE = "missing_evidence"
NO_INDEX_FOR_MODEL = "no_index_for_model"
MULTIPLE_INDICES = "multiple_indices"
LEVENE_UNAVAILABLE = "levene_unavailable"
DIRECTION_UNAVAILABLE = "direction_unavailable"
ZERO_ESTIMATE = "zero_estimate"
CRITERION_UNAVAILABLE = "criterion_unavailable"
ANY_INDEX_SIGNIFICANT = "any_index_significant"
ALL_INDEX_SIGNIFICANT = "all_index_significant"
NOT_ALL_INDEX_SIGNIFICANT = "not_all_index_significant"
NO_INDEX_SIGNIFICANT = "no_index_significant"

# 판정 notes (문장 틀과 같은 문자열; interpret.templates 에서 한곳에서 관리)
NOTE_OPPOSITE_DIRECTION = T.NOTE_OPPOSITE_DIRECTION
NOTE_DIRECTION_NOT_APPLIED = T.NOTE_DIRECTION_NOT_APPLIED

# 매개 유형 (서술용 이름)
FULL_MEDIATION = "완전매개"
PARTIAL_MEDIATION = "부분매개"
NO_MEDIATION = "매개효과 없음"


def _norm_expected(expected: str | None) -> str | None:
    if expected is None:
        return None
    if expected == "+":
        return "+"
    if expected in ("-", "−"):
        return "−"
    raise ValueError(f"expected: '+', '−', None 중 하나여야 함 ({expected!r})")


# ---------------------------------------------------------------------------
# 근거 (입력 데이터클래스)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DirectEvidence:
    """계수·상관: 추정값(부호)과 p."""

    estimate: Cell
    p: Cell


@dataclass(frozen=True)
class MediationEvidence:
    """간접효과의 근거. 판정 기준은 근거가 아니라 주장(Claim.method)이 정한다.

    bootstrap: boot_llci·boot_ulci (conf: 신뢰수준 options/conf 셀) / sobel: p /
    baron_kenny: outcome (judgment 셀). 결과에 그 기준의 근거가 아예 없으면 None 으로 둔다
    (예: boot = 0 이면 boot_llci·boot_ulci 가 None → criterion_unavailable).
    """

    estimate: Cell | None = None
    boot_llci: Cell | None = None
    boot_ulci: Cell | None = None
    p: Cell | None = None
    outcome: Cell | None = None
    conf: Cell | None = None


@dataclass(frozen=True)
class ModerationEvidence:
    """상호작용. n_terms == 1: estimate·p (계수), n_terms > 1: r2_change_p (R² 변화량 F 검정)."""

    n_terms: int
    estimate: Cell | None = None
    p: Cell | None = None
    r2_change_p: Cell | None = None


@dataclass(frozen=True)
class IndexRow:
    """다범주 조절변수의 지수 행 하나. key: 행 키의 집단 조각 (예: ``g=2`` = g=2 집단 대 기준 집단)."""

    key: str
    index: Cell
    boot_llci: Cell
    boot_ulci: Cell


@dataclass(frozen=True)
class ModeratedMediationEvidence:
    """조절된 매개지수. index 가 None 이고 rows 가 비었으면 그 모형·조절변수에서 지수가 없음.

    rows: 지수 행이 여럿 (다범주 조절변수) 이고 하나를 고르지 않았을 때 모든 행 (Claim.multi_index_rule 로 판정).
    """

    model: int
    index: Cell | None = None
    boot_llci: Cell | None = None
    boot_ulci: Cell | None = None
    rows: tuple[IndexRow, ...] = ()


@dataclass(frozen=True)
class DifferenceEvidence:
    """집단 차이.

    - independent_t: p_standard = 등분산 가정 행 p, p_alternative = Welch 행 p, levene_p,
      estimate = 평균 차이 (a − b)
    - anova: p_standard = F 의 p, p_alternative = Welch F 의 p, levene_p, estimate = None
    - paired_t: p_standard, estimate = 차이 평균 (a − b)
    - chi_square: p_standard = Pearson χ² 의 p, estimate = None
    """

    test: str
    p_standard: Cell
    p_alternative: Cell | None = None
    levene_p: Cell | None = None
    estimate: Cell | None = None


@dataclass(frozen=True)
class Claim:
    """판정할 주장 하나.

    - method: ``mediation`` 이면 반드시 bootstrap / sobel / baron_kenny 중 하나 (판정 기준), 그 밖의 kind 는 None
    - multi_index_rule: 다범주 조절변수의 지수 행이 여럿일 때 규칙 (any 기본 / all / manual)
    """

    id: str
    kind: str
    evidence: object
    expected: str | None = None
    alpha: float = ALPHA
    method: str | None = None
    multi_index_rule: str = "any"

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"kind: {KINDS} 중 하나여야 함 ({self.kind!r})")
        object.__setattr__(self, "expected", _norm_expected(self.expected))
        if not (isinstance(self.alpha, float | int) and 0 < self.alpha < 1):
            raise ValueError(f"alpha: 0 과 1 사이여야 함 ({self.alpha!r})")
        if self.kind == "mediation":
            if self.method not in MEDIATION_METHODS:
                raise ValueError(f"method: 매개 주장은 {MEDIATION_METHODS} 중 정확히 하나여야 함 ({self.method!r})")
        elif self.method is not None:
            raise ValueError(f"method: 매개 주장에만 씀 ({self.kind}, {self.method!r})")
        if self.multi_index_rule not in MULTI_INDEX_RULES:
            raise ValueError(f"multi_index_rule: {MULTI_INDEX_RULES} 중 하나여야 함 ({self.multi_index_rule!r})")


# ---------------------------------------------------------------------------
# 판정 (출력 데이터클래스)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Verdict:
    """하위 주장 하나의 판정.

    - significant: True/False, 판단할 수 없으면 None
    - sign: 추정값의 부호 "+", "−", "0" 또는 None (없음)
    - auto_status: 규칙으로 정한 판정, status: 최종 판정 (override 하면 다를 수 있음)
    - evidence: 판정에 쓴 셀 주소
    - chosen: 행 선택이 있는 검정에서 고른 행 (``standard`` | ``alternative``), 그 밖에는 None
    - missing: undetermined 일 때 값이 없던 셀 (주소, 이유)
    - criterion: 매개 판정에 쓴 기준 (bootstrap / sobel / baron_kenny), 그 밖에는 None
    - conf: bootstrap 기준의 신뢰수준 셀 (options/conf; 문장에 기준을 쓸 때)
    - significant_rows / nonsignificant_rows: 여러 지수 행 판정에서 유의한·유의하지 않은 행 키
    - notes: 판정에 덧붙인 설명 (예: "가설과 반대 방향으로 유의")
    - decided_by: ``"rule"`` (규칙) 또는 ``"user"`` (override 로 연구자가 정함)
    """

    claim_id: str
    kind: str
    status: str
    auto_status: str
    significant: bool | None
    reason: str | None
    evidence: tuple[str, ...]
    expected: str | None = None
    sign: str | None = None
    chosen: str | None = None
    missing: tuple[tuple[str, str], ...] = ()
    override_reason: str | None = None
    criterion: str | None = None
    conf: Cell | None = None
    significant_rows: tuple[str, ...] = ()
    nonsignificant_rows: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    decided_by: str = DECIDED_BY_RULE

    @property
    def decision(self) -> str:
        """가설 문장의 판정 이름 (채택/기각/보류)."""
        return LEAF_DECISION[self.status]


@dataclass(frozen=True)
class HypothesisVerdict:
    """상위 가설의 판정 (하위 판정의 모음)."""

    id: str
    status: str
    auto_status: str
    children: tuple[str, ...]
    undetermined: tuple[str, ...] = ()
    override_reason: str | None = None
    evidence: tuple[str, ...] = field(default=())
    decided_by: str = DECIDED_BY_RULE

    @property
    def decision(self) -> str:
        return self.status


def _sign(value: float) -> str:
    if value > 0:
        return "+"
    if value < 0:
        return "−"
    return "0"


def _missing(*cells: Cell | None) -> tuple[tuple[str, str], ...]:
    out = []
    for c in cells:
        if c is None:
            continue
        if not c.ok:
            out.append((c.address, c.reason or "null"))
    return tuple(out)


def _addresses(*cells: Cell | None) -> tuple[str, ...]:
    return tuple(dict.fromkeys(c.address for c in cells if c is not None))


def _undetermined(claim: Claim, reason: str, cells, missing=(), chosen=None) -> Verdict:
    return Verdict(
        claim.id, claim.kind, UNDETERMINED, UNDETERMINED, None, reason,
        _addresses(*cells), claim.expected, None, chosen, tuple(missing),
    )


def _finish(claim: Claim, significant: bool, estimate: Cell | None, cells, chosen=None) -> Verdict:
    """유의성과 방향으로 최종 판정을 만든다."""
    addrs = _addresses(*cells)
    sign = _sign(estimate.value) if estimate is not None and estimate.ok else None
    if not significant:
        status, reason = REJECTED, NOT_SIGNIFICANT
    elif claim.expected is None:
        status, reason = SUPPORTED, None
    elif sign is None:
        return Verdict(claim.id, claim.kind, UNDETERMINED, UNDETERMINED, True, DIRECTION_UNAVAILABLE,
                       addrs, claim.expected, None, chosen,
                       _missing(estimate) if estimate is not None else ())
    elif sign == "0":
        return Verdict(claim.id, claim.kind, UNDETERMINED, UNDETERMINED, True, ZERO_ESTIMATE,
                       addrs, claim.expected, sign, chosen)
    elif sign == claim.expected:
        status, reason = SUPPORTED, None
    else:
        return Verdict(claim.id, claim.kind, REJECTED, REJECTED, significant, OPPOSITE_DIRECTION, addrs,
                       claim.expected, sign, chosen, notes=(NOTE_OPPOSITE_DIRECTION,))
    return Verdict(claim.id, claim.kind, status, status, significant, reason, addrs,
                   claim.expected, sign, chosen)


def ci_excludes_zero(low: float, high: float) -> bool:
    """두 한계가 엄격하게 같은 부호이면 True (한계가 정확히 0 이면 False)."""
    return (low > 0 and high > 0) or (low < 0 and high < 0)


def p_significant(p: float, alpha: float) -> bool:
    return p < alpha


def _judge_direct(claim: Claim, ev: DirectEvidence) -> Verdict:
    if not ev.p.ok:
        return _undetermined(claim, MISSING_EVIDENCE, (ev.estimate, ev.p), _missing(ev.p))
    return _finish(claim, p_significant(ev.p.value, claim.alpha), ev.estimate, (ev.estimate, ev.p))


def _judge_mediation(claim: Claim, ev: MediationEvidence) -> Verdict:
    """Claim.method 의 기준 하나로만 판정한다 (근거가 없으면 다른 기준으로 대신하지 않는다)."""
    v = _judge_mediation_by(claim, ev)
    conf = ev.conf if claim.method == "bootstrap" else None
    return replace(v, criterion=claim.method, conf=conf)


def _judge_mediation_by(claim: Claim, ev: MediationEvidence) -> Verdict:
    method = claim.method
    if method == "bootstrap":
        cells = (ev.estimate, ev.boot_llci, ev.boot_ulci)
        if ev.boot_llci is None or ev.boot_ulci is None:
            return _undetermined(claim, CRITERION_UNAVAILABLE, cells, (("bootstrap", "no_bootstrap"),))
        if not (ev.boot_llci.ok and ev.boot_ulci.ok):
            return _undetermined(claim, MISSING_EVIDENCE, cells, _missing(ev.boot_llci, ev.boot_ulci))
        sig = ci_excludes_zero(ev.boot_llci.value, ev.boot_ulci.value)
        return _finish(claim, sig, ev.estimate, cells)
    if method == "sobel":
        cells = (ev.estimate, ev.p)
        if ev.p is None:
            return _undetermined(claim, CRITERION_UNAVAILABLE, cells, (("sobel", "no_sobel"),))
        if not ev.p.ok:
            return _undetermined(claim, MISSING_EVIDENCE, cells, _missing(ev.p))
        return _finish(claim, p_significant(ev.p.value, claim.alpha), ev.estimate, cells)
    cells = (ev.estimate, ev.outcome)
    if ev.outcome is None:
        return _undetermined(claim, CRITERION_UNAVAILABLE, cells, (("judgment", "no_baron_kenny"),))
    if not ev.outcome.ok or ev.outcome.value not in (0, 1, 2):
        return _undetermined(claim, MISSING_EVIDENCE, cells,
                             _missing(ev.outcome) or ((ev.outcome.address, "invalid_outcome"),))
    return _finish(claim, ev.outcome.value in (1, 2), ev.estimate, cells)


def _judge_moderation(claim: Claim, ev: ModerationEvidence) -> Verdict:
    if ev.n_terms > 1:
        cells = (ev.r2_change_p,)
        if ev.r2_change_p is None or not ev.r2_change_p.ok:
            return _undetermined(claim, MISSING_EVIDENCE, cells,
                                 _missing(ev.r2_change_p) or (("r2_change", "missing"),))
        # 곱항이 여럿이면 하나의 부호가 없다: 방향을 기대하면 판단할 수 없음
        return _finish(claim, p_significant(ev.r2_change_p.value, claim.alpha), None, cells)
    cells = (ev.estimate, ev.p)
    if ev.p is None or not ev.p.ok:
        return _undetermined(claim, MISSING_EVIDENCE, cells, _missing(ev.p) or (("p", "missing"),))
    return _finish(claim, p_significant(ev.p.value, claim.alpha), ev.estimate, cells)


def _judge_multi_index(claim: Claim, ev: ModeratedMediationEvidence) -> Verdict:
    """지수 행이 여럿일 때 (결정표 D15). 방향은 적용하지 않는다."""
    cells = [c for r in ev.rows for c in (r.index, r.boot_llci, r.boot_ulci)]
    notes = (NOTE_DIRECTION_NOT_APPLIED,)
    missing = _missing(*cells)
    sig_rows: tuple[str, ...] = ()
    ns_rows: tuple[str, ...] = ()
    if not missing:
        sig_rows = tuple(r.key for r in ev.rows if ci_excludes_zero(r.boot_llci.value, r.boot_ulci.value))
        ns_rows = tuple(r.key for r in ev.rows if r.key not in sig_rows)
    if claim.multi_index_rule == "manual":
        # 연구자가 판정한다: 판정은 보류하되 집단 대비별 유의 여부는 남긴다 (판단 자료)
        v = _undetermined(claim, MULTIPLE_INDICES, cells, missing)
        return replace(v, significant_rows=sig_rows, nonsignificant_rows=ns_rows, notes=notes)
    if missing:
        v = _undetermined(claim, MISSING_EVIDENCE, cells, missing)
        return replace(v, notes=notes)
    if claim.multi_index_rule == "any":
        ok = bool(sig_rows)
        reason = ANY_INDEX_SIGNIFICANT if ok else NO_INDEX_SIGNIFICANT
    else:  # all
        ok = not ns_rows
        reason = (ALL_INDEX_SIGNIFICANT if ok
                  else NOT_ALL_INDEX_SIGNIFICANT if sig_rows else NO_INDEX_SIGNIFICANT)
    status = SUPPORTED if ok else REJECTED
    return Verdict(claim.id, claim.kind, status, status, ok, reason, _addresses(*cells), claim.expected,
                   None, None, (), significant_rows=sig_rows, nonsignificant_rows=ns_rows, notes=notes)


def _judge_modmed(claim: Claim, ev: ModeratedMediationEvidence) -> Verdict:
    cells = (ev.index, ev.boot_llci, ev.boot_ulci)
    if ev.index is None and len(ev.rows) > 1:
        return _judge_multi_index(claim, ev)
    if ev.index is None:
        if ev.model in NO_INDEX_MODELS:
            return _undetermined(claim, NO_INDEX_FOR_MODEL, cells)
        return _undetermined(claim, MISSING_EVIDENCE, cells, (("index_modmed", "missing"),))
    if ev.boot_llci is None or ev.boot_ulci is None or not (ev.boot_llci.ok and ev.boot_ulci.ok):
        return _undetermined(claim, MISSING_EVIDENCE, cells,
                             _missing(ev.boot_llci, ev.boot_ulci) or (("index_modmed_boot", "missing"),))
    sig = ci_excludes_zero(ev.boot_llci.value, ev.boot_ulci.value)
    return _finish(claim, sig, ev.index, cells)


def _judge_difference(claim: Claim, ev: DifferenceEvidence) -> Verdict:
    if ev.test not in DIFFERENCE_TESTS:
        raise ValueError(f"test: {DIFFERENCE_TESTS} 중 하나여야 함 ({ev.test!r})")
    chosen = None
    if ev.test in ("independent_t", "anova"):
        if ev.levene_p is None or not ev.levene_p.ok:
            return _undetermined(claim, LEVENE_UNAVAILABLE, (ev.levene_p, ev.p_standard),
                                 _missing(ev.levene_p) or (("levene", "missing"),))
        chosen = "standard" if ev.levene_p.value >= LEVENE_ALPHA else "alternative"
        p = ev.p_standard if chosen == "standard" else ev.p_alternative
        cells = (ev.levene_p, p, ev.estimate)
    else:
        p = ev.p_standard
        cells = (p, ev.estimate)
    if p is None or not p.ok:
        return _undetermined(claim, MISSING_EVIDENCE, cells,
                             _missing(p) or ((f"{ev.test}", "missing_row"),), chosen)
    return _finish(claim, p_significant(p.value, claim.alpha), ev.estimate, cells, chosen)


_JUDGES = {
    "direct": (DirectEvidence, _judge_direct),
    "mediation": (MediationEvidence, _judge_mediation),
    "moderation": (ModerationEvidence, _judge_moderation),
    "moderated_mediation": (ModeratedMediationEvidence, _judge_modmed),
    "difference": (DifferenceEvidence, _judge_difference),
}


def judge(claim: Claim) -> Verdict:
    """주장 하나를 판정한다."""
    cls, fn = _JUDGES[claim.kind]
    if not isinstance(claim.evidence, cls):
        raise TypeError(f"{claim.kind}: 근거는 {cls.__name__} 이어야 함 ({type(claim.evidence).__name__})")
    return fn(claim, claim.evidence)


# ---------------------------------------------------------------------------
# 모음, 수동 판정, 매개 유형
# ---------------------------------------------------------------------------


def aggregate(hypothesis_id: str, children: Sequence[Verdict]) -> HypothesisVerdict:
    """하위 판정(최종 status)을 모아 상위 가설을 판정한다.

    하나라도 undetermined → 보류 (undetermined 목록과 함께), 모두 supported → 채택,
    supported 가 하나도 없음 → 기각, 그 밖 → 부분채택.
    """
    if not children:
        raise ValueError("children: 하위 판정이 하나 이상 있어야 함")
    for c in children:
        if not isinstance(c, Verdict):
            raise TypeError("children: Verdict 여야 함 (상위 가설을 다시 모으지 않음)")
    ids = tuple(c.claim_id for c in children)
    if len(set(ids)) != len(ids):
        raise ValueError(f"children: 같은 id 가 있음 ({ids!r})")
    statuses = [c.status for c in children]
    undetermined = tuple(c.claim_id for c in children if c.status == UNDETERMINED)
    if undetermined:
        status = PENDING
    elif all(s == SUPPORTED for s in statuses):
        status = ADOPTED
    elif not any(s == SUPPORTED for s in statuses):
        status = NOT_ADOPTED
    else:
        status = PARTIAL
    evidence = tuple(dict.fromkeys(a for c in children for a in c.evidence))
    return HypothesisVerdict(hypothesis_id, status, status, ids, undetermined, None, evidence)


def override(verdict, new_status: str, reason_text: str):
    """연구자의 수동 판정 (decided_by = "user"). 사유가 비어 있으면 ValueError.

    자동 판정(auto_status)은 그대로 둔다. 지수가 없는 모형 (no_index_for_model) 처럼 규칙이 보류한
    판정을 연구자가 정할 때도 이것을 쓴다.
    """
    if not isinstance(reason_text, str) or not reason_text.strip():
        raise ValueError("reason_text: 수동 판정에는 사유가 있어야 함")
    if isinstance(verdict, Verdict):
        allowed = LEAF_STATUSES
    elif isinstance(verdict, HypothesisVerdict):
        allowed = PARENT_STATUSES
    else:
        raise TypeError("verdict: Verdict 또는 HypothesisVerdict 여야 함")
    if new_status not in allowed:
        raise ValueError(f"new_status: {allowed} 중 하나여야 함 ({new_status!r})")
    return replace(verdict, status=new_status, override_reason=reason_text.strip(),
                   decided_by=DECIDED_BY_USER)


@dataclass(frozen=True)
class MediationType:
    """매개 유형 (서술용). label 이 None 이면 판단할 수 없음 (reason 에 이유)."""

    label: str | None
    evidence: tuple[str, ...]
    reason: str | None = None


def mediation_type(indirect: Verdict, direct: Verdict) -> MediationType:
    """간접효과 유의 & 직접효과(c′) 유의하지 않음 → 완전매개, 둘 다 유의 → 부분매개,
    간접효과 유의하지 않음 → 매개효과 없음. 방향(expected)은 보지 않고 유의성만 본다."""
    evidence = tuple(dict.fromkeys(indirect.evidence + direct.evidence))
    if indirect.significant is None:
        return MediationType(None, evidence, MISSING_EVIDENCE)
    if not indirect.significant:
        return MediationType(NO_MEDIATION, evidence)
    if direct.significant is None:
        return MediationType(None, evidence, MISSING_EVIDENCE)
    return MediationType(PARTIAL_MEDIATION if direct.significant else FULL_MEDIATION, evidence)
