"""statcore 결과 dict 에서 판정 근거(interpret.verdict 의 근거 데이터클래스)를 읽는다.

결과의 표 구조는 statcore 각 함수의 docstring 과 같다. 셀을 읽기만 하고 계산하지 않는다.
"""

from __future__ import annotations

from interpret.cells import Cell, has_table, option, read, rows
from interpret.verdict import (
    DifferenceEvidence,
    DirectEvidence,
    IndexRow,
    MediationEvidence,
    ModeratedMediationEvidence,
    ModerationEvidence,
)

# ---------------------------------------------------------------------------
# 계수·상관 (direct)
# ---------------------------------------------------------------------------


def process_coefficient(result: dict, eq: str, term: str) -> DirectEvidence:
    """PROCESS 식 ``eq`` (m1, m2, y) 의 계수 (eq_<eq>_coefficients/[항]/coeff, p)."""
    table = f"eq_{eq}_coefficients"
    return DirectEvidence(read(result, table, [term], "coeff"), read(result, table, [term], "p"))


def process_effect(result: dict, which: str) -> DirectEvidence:
    """PROCESS 총효과·직접효과 (effects/[total|direct]/effect, p)."""
    return DirectEvidence(read(result, "effects", [which], "effect"),
                          read(result, "effects", [which], "p"))


def process_conditional(result: dict, table: str, row) -> DirectEvidence:
    """PROCESS 조건부 효과 행 (conditional_x_on_y 등 /[행]/effect, p)."""
    return DirectEvidence(read(result, table, row, "effect"), read(result, table, row, "p"))


def regression_coefficient(result: dict, step: str, term: str) -> DirectEvidence:
    """위계적 회귀·Baron–Kenny 계수 (coefficients/[단계, 항]/b, p)."""
    return DirectEvidence(read(result, "coefficients", [step, term], "b"),
                          read(result, "coefficients", [step, term], "p"))


def correlation(result: dict, a: str, b: str) -> DirectEvidence:
    """Pearson 상관 (correlations/[a, b]/r, p)."""
    return DirectEvidence(read(result, "correlations", [a, b], "r"),
                          read(result, "correlations", [a, b], "p"))


# ---------------------------------------------------------------------------
# 매개
# ---------------------------------------------------------------------------


def process_indirect(result: dict, row, method: str = "bootstrap") -> MediationEvidence:
    """PROCESS 간접효과 행 (indirect/[경로(, w)]). 결과에 있는 기준의 근거를 모두 읽는다.

    - bootstrap: indirect_boot 의 boot_llci, boot_ulci (부트스트랩을 하지 않았으면 None), 신뢰수준 options/conf
    - sobel: normal_theory/[경로]/p (정규이론 검정 표가 없으면 None)
    method 는 추정값을 어느 표에서 읽을지만 정한다 (sobel: normal_theory/effect, 그 밖: indirect/effect).
    판정 기준은 Claim.method 가 정한다.
    """
    if method not in ("bootstrap", "sobel"):
        raise ValueError(f"method: bootstrap 또는 sobel ({method!r})")
    row = list(row)
    # 부트스트랩을 하지 않은 결과 (boot = 0) 에는 기준의 근거가 없다 (None → criterion_unavailable).
    # 부트스트랩을 했는데 셀이 없으면 Cell(missing_cell) → missing_evidence.
    boot = bool(result.get("options", {}).get("bootstrap"))
    llci = read(result, "indirect_boot", row, "boot_llci") if boot else None
    ulci = read(result, "indirect_boot", row, "boot_ulci") if boot else None
    normal = has_table(result, "normal_theory")
    p = read(result, "normal_theory", row, "p") if normal else None
    table = "normal_theory" if method == "sobel" else "indirect"
    conf = option(result, "conf")
    return MediationEvidence(read(result, table, row, "effect"), llci, ulci, p, None,
                             conf if conf.ok else None)


def baron_kenny_mediation(result: dict, sobel: dict | None = None) -> MediationEvidence:
    """Baron–Kenny 단계 판정 (judgment/judgment/outcome).

    sobel 결과를 주면 간접효과 부호를 그 effect 로, Sobel 기준의 p 도 함께 읽는다.
    """
    estimate = read(sobel, "sobel", ["indirect"], "effect") if sobel is not None else None
    p = read(sobel, "sobel", ["indirect"], "p") if sobel is not None else None
    return MediationEvidence(estimate, p=p, outcome=read(result, "judgment", ["judgment"], "outcome"))


def sobel_mediation(sobel: dict) -> MediationEvidence:
    """Sobel 검정 결과 (sobel/indirect/effect, p)."""
    return MediationEvidence(read(sobel, "sobel", ["indirect"], "effect"),
                             p=read(sobel, "sobel", ["indirect"], "p"))


# ---------------------------------------------------------------------------
# 조절
# ---------------------------------------------------------------------------


def _role_vars(opts: dict) -> dict[str, str | None]:
    m = list(opts.get("m") or [])
    return {
        "X": opts.get("x"),
        "W": opts.get("w"),
        "Z": opts.get("z"),
        "M": m[0] if m else None,
        "M1": m[0] if m else None,
        "M2": m[1] if len(m) > 1 else None,
    }


def interaction_term(result: dict, eq: str, label: str) -> str | None:
    """상호작용 라벨(X*W, M*W, X*W*Z …)에 해당하는 곱항 이름 (Int_k). 곱항이 하나가 아니면 None."""
    opts = result.get("options", {})
    roles = _role_vars(opts)
    parts = label.split("*")
    if any(p not in roles or roles[p] is None for p in parts):
        return None
    want = {roles[p] for p in parts}
    found = [name for name, vs in (opts.get("product_terms") or {}).get(eq, {}).items() if set(vs) == want]
    return found[0] if len(found) == 1 else None


def process_interaction(result: dict, eq: str, label: str) -> ModerationEvidence:
    """PROCESS 상호작용 (eq_<eq>_interactions/[라벨]).

    df1 == 1 이면 곱항 계수 (B, p), df1 > 1 (다범주 조절변수, BOTH) 이면 R² 변화량 F 검정의 p.
    """
    table = f"eq_{eq}_interactions"
    df1 = read(result, table, [label], "df1")
    n_terms = int(df1.value) if df1.ok else 1
    p_change = read(result, table, [label], "p")
    if n_terms > 1:
        return ModerationEvidence(n_terms, None, None, p_change)
    term = interaction_term(result, eq, label)
    if term is None:
        return ModerationEvidence(1, None, p_change, p_change)
    ev = process_coefficient(result, eq, term)
    return ModerationEvidence(1, ev.estimate, ev.p, p_change)


def regression_interaction(result: dict, step: str, terms) -> ModerationEvidence:
    """조절 위계적 회귀: 곱항이 하나면 그 계수, 여럿이면 그 단계의 F 변화량 p."""
    terms = list(terms)
    p_change = read(result, "model_summary", [step], "p_f_change")
    if len(terms) > 1:
        return ModerationEvidence(len(terms), None, None, p_change)
    ev = regression_coefficient(result, step, terms[0])
    return ModerationEvidence(1, ev.estimate, ev.p, p_change)


# ---------------------------------------------------------------------------
# 조절된 매개
# ---------------------------------------------------------------------------


def process_index(result: dict, path: str, row=None) -> ModeratedMediationEvidence:
    """조절된 매개지수 (index_modmed/[경로(, g=코드)]/index, index_modmed_boot/…/boot_llci, boot_ulci).

    row 를 주지 않았는데 그 경로의 지수 행이 여럿이면 (다범주 조절변수) 하나를 고르지 않고 모든 행을
    rows 에 담는다 (판정: Claim.multi_index_rule). 지수 행이 없으면 index None, rows 빈 값.
    """
    model = result.get("options", {}).get("model")
    model = model if isinstance(model, int) else -1
    found = [r for r in rows(result, "index_modmed") if r and r[0] == path]
    if row is None:
        if len(found) > 1:
            return ModeratedMediationEvidence(model, rows=tuple(
                IndexRow(".".join(r[1:]),
                         read(result, "index_modmed", r, "index"),
                         read(result, "index_modmed_boot", r, "boot_llci"),
                         read(result, "index_modmed_boot", r, "boot_ulci"))
                for r in found))
        if not found:
            return ModeratedMediationEvidence(model)
        row = found[0]
    row = list(row)
    index = read(result, "index_modmed", row, "index")
    if not index.ok and index.reason == "missing_cell":
        return ModeratedMediationEvidence(model)
    return ModeratedMediationEvidence(
        model, index,
        read(result, "index_modmed_boot", row, "boot_llci"),
        read(result, "index_modmed_boot", row, "boot_ulci"),
    )


# ---------------------------------------------------------------------------
# 집단 차이
# ---------------------------------------------------------------------------


def independent_t(result: dict) -> DifferenceEvidence:
    return DifferenceEvidence(
        "independent_t",
        read(result, "t_test", ["equal_variances"], "p"),
        read(result, "t_test", ["welch"], "p"),
        read(result, "levene", ["mean_based"], "p"),
        read(result, "t_test", ["equal_variances"], "mean_difference"),
    )


def anova(result: dict) -> DifferenceEvidence:
    return DifferenceEvidence(
        "anova",
        read(result, "anova", ["between"], "p"),
        read(result, "welch", ["welch"], "p"),
        read(result, "levene", ["mean_based"], "p"),
        None,
    )


def paired_t(result: dict) -> DifferenceEvidence:
    return DifferenceEvidence("paired_t", read(result, "paired_test", ["difference"], "p"),
                              estimate=read(result, "paired_test", ["difference"], "mean"))


def chi_square(result: dict) -> DifferenceEvidence:
    return DifferenceEvidence("chi_square", read(result, "chi_square", ["pearson"], "p"))


def choice_cell(result: dict, col: str) -> Cell:
    """엔진의 행 선택 셀 (choice/default/<col>)."""
    return read(result, "choice", ["default"], col)
