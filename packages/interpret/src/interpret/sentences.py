"""분석별 해석 문단 생성기 (한국어 학술 문체, APA 7 통계 표기).

각 생성기는 statcore 결과 dict(들), 이름표(변수 이름 → 한국어 표시 이름), 설정을 받아 Paragraph 를 낸다.
- 유의성을 말하는 문장은 interpret.verdict 의 판정 함수로 같은 호출에서 판정한 결과에 따라 고른다
  (Paragraph.statements 에 판정과 문장 범위가 남는다).
- 문장 속 모든 수는 결과 셀(또는 결과 options, 설정)을 reporting.numfmt 로 표시한 것이다.
- 필요한 셀이 없거나 엔진이 이유(reason)와 함께 null 로 남긴 셀이면 추측하지 않고
  '구할 수 없어 … 판단할 수 없었다' 는 중립 문장을 쓴다.
- hypotheses 로 가설(Hypothesis: id, target, expected)을 주면 문단 끝에 가설마다 판정 문장을 붙인다.
  target 은 생성기마다 다르다 (각 docstring 참고). 없는 target 이면 ValueError.
  매개 가설의 판정 문장은 쓴 기준 (부트스트랩 95% 신뢰구간 기준 / Sobel 검정 기준 / Baron과 Kenny의
  단계별 판정 기준) 을 밝힌다. Hypothesis.method 로 기준을 바꾸면 그 기준으로만 판정한다
  (근거가 없으면 보류, criterion_unavailable).

이름표 (labels)
- 변수 이름 → 표시 이름. 없으면 변수 이름 그대로.
- 집단·범주 값 이름표는 ``"<변수>=<코드>"`` 키 (예: ``"gender=1": "남성"``). 없으면 코드 그대로.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from reporting.numfmt import DisplaySettings

from interpret import evidence as ev
from interpret import templates as T
from interpret.cells import Cell, columns, error_codes, has_table, is_ok, option, read, rows
from interpret.display import (
    ci_piece,
    const_piece,
    count_piece,
    eq_piece,
    label_piece,
    option_piece,
    p_piece,
    setting_piece,
    value_piece,
)
from interpret.paragraph import Paragraph, Piece, fill, join, sym
from interpret.verdict import (
    ALL_INDEX_SIGNIFICANT,
    ANY_INDEX_SIGNIFICANT,
    CRITERION_UNAVAILABLE,
    FULL_MEDIATION,
    LEAF_DECISION,
    MULTIPLE_INDICES,
    NO_INDEX_FOR_MODEL,
    NO_INDEX_SIGNIFICANT,
    NO_MEDIATION,
    NOT_ALL_INDEX_SIGNIFICANT,
    OPPOSITE_DIRECTION,
    PARTIAL_MEDIATION,
    REJECTED,
    SUPPORTED,
    Claim,
    DirectEvidence,
    Verdict,
    judge,
    mediation_type,
)


@dataclass(frozen=True)
class InterpretSettings:
    """해석 설정.

    - display: reporting 표시 설정 (p 방식 A/B/C, 소수 자리)
    - alpha: 유의수준 (기본 .05)
    - skew_limit, kurt_limit: 정규성 기준 (|왜도| > 2, |첨도| > 7 이면 기준을 넘음)
    - loading_threshold: 요인 적재량 기준 (|적재량| ≥ .40 이면 그 요인에 적재)
    - vif_limit: VIF 기준 (VIF ≥ 10 이면 다중공선성 주의)
    - expected_limit: 기대빈도 5 미만 셀의 비율 기준 (% 초과 시 주의 문장)
    - harman_threshold (T-41): Harman 판정 기준 (첫 요인 분산 %; 프로젝트 설정). None 이면 결과에 기록된 기준과
      판정을 그대로 쓴다. 주면 첫 요인 분산(전체 정밀도)을 이 기준과 비교해 판정한다 (요청은 바꾸지 않음).
    """

    display: DisplaySettings = field(default_factory=DisplaySettings)
    alpha: float = 0.05
    skew_limit: float = 2.0
    kurt_limit: float = 7.0
    loading_threshold: float = 0.40
    vif_limit: float = 10.0
    expected_limit: float = 20.0
    harman_threshold: float | None = None


@dataclass(frozen=True)
class Hypothesis:
    """가설 하나: id (예: ``"1-2"``), target (생성기별 대상), expected ("+", "−", None).

    - method: 매개 가설의 판정 기준 (bootstrap / sobel / baron_kenny). None 이면 문단의 기준
      (생성기의 method, Baron–Kenny 의 ``mediation`` 은 baron_kenny, ``sobel`` 은 sobel).
    - multi_index_rule: 다범주 조절변수의 지수 행이 여럿인 가설의 규칙 (any 기본 / all / manual).
    """

    id: str
    target: str
    expected: str | None = None
    method: str | None = None
    multi_index_rule: str = "any"


DEFAULT = InterpretSettings()


# ---------------------------------------------------------------------------
# 공통 도우미
# ---------------------------------------------------------------------------


class _Ctx:
    def __init__(self, labels: Mapping[str, str] | None, settings: InterpretSettings | None):
        self.labels = dict(labels or {})
        self.s = settings or DEFAULT
        self.d = self.s.display
        self.claims: dict[str, Claim] = {}
        self.verdicts: dict[str, Verdict] = {}
        # 지수 행이 여럿인 target → 경로 이름, 기준 집단, 집단 조각 (가설 문장에서 집단 대비를 쓴다)
        self.index_info: dict[str, dict] = {}

    def label(self, name: str) -> str:
        return self.labels.get(name, name)

    def value_label(self, var: str, code: str, address: str) -> Piece:
        key = f"{var}={code}"
        if key in self.labels:
            return Piece(self.labels[key])
        return label_piece(code, address)

    # 판정: target 이름마다 Claim 을 기록하고 판정한다 (문장과 가설 판정이 같은 판정을 쓴다)
    def judge(self, target: str, kind: str, evidence, method: str | None = None) -> Verdict:
        claim = Claim(target, kind, evidence, None, self.s.alpha, method)
        self.claims[target] = claim
        verdict = judge(claim)
        self.verdicts[target] = verdict
        return verdict

    def p(self, cell: Cell) -> Piece:
        return p_piece(cell, self.s.alpha, self.d)

    def v(self, cell: Cell, **kw) -> Piece:
        return value_piece(cell, self.d, **kw)

    def eq(self, symbol: str, cell: Cell, **kw) -> Piece:
        return eq_piece(symbol, cell, self.d, **kw)


def _all_ok(*cells: Cell) -> bool:
    return all(c is not None and c.ok for c in cells)


def _missing_sentence(ctx: _Ctx, what: str, verdict: Verdict | None = None) -> Piece:
    piece = fill(T.VALUE_MISSING, what=what)
    if verdict is not None:
        piece = piece.stating(verdict)
    return piece


def _error_sentence(what: str, result: dict) -> Piece:
    codes = ", ".join(error_codes(result)) or "-"
    return fill(T.RESULT_ERROR, what=what, codes=codes)


def _sentences(pieces: Sequence[Piece]) -> Piece:
    return join([p for p in pieces if p.text], " ")


def _criterion_piece(verdict: Verdict) -> Piece:
    """매개 판정 기준의 이름 (부트스트랩은 신뢰수준과 함께)."""
    if verdict.criterion == "bootstrap":
        if verdict.conf is not None and verdict.conf.ok:
            return fill(T.CRITERION_BOOTSTRAP, conf=option_piece(verdict.conf))
        return fill(T.CRITERION_BOOTSTRAP_NOCONF)
    if verdict.criterion == "sobel":
        return fill(T.CRITERION_SOBEL)
    return fill(T.CRITERION_BARON_KENNY)


def _criterion_hypothesis_piece(verdict: Verdict) -> Piece:
    hid, crit = verdict.claim_id, _criterion_piece(verdict)
    if verdict.status == SUPPORTED:
        return fill(T.HYP_ADOPTED_BY, criterion=crit, id=hid)
    if verdict.status == REJECTED:
        if verdict.reason == OPPOSITE_DIRECTION and verdict.override_reason is None:
            return fill(T.HYP_REJECTED_OPPOSITE_BY, criterion=crit, id=hid)
        return fill(T.HYP_REJECTED_BY, criterion=crit, id=hid)
    if verdict.reason == CRITERION_UNAVAILABLE and verdict.override_reason is None:
        return fill(T.HYP_CRITERION_UNAVAILABLE, criterion=crit, id=hid)
    return fill(T.HYP_PENDING_BY, criterion=crit, id=hid)


_MULTI_REASONS = (ANY_INDEX_SIGNIFICANT, ALL_INDEX_SIGNIFICANT, NOT_ALL_INDEX_SIGNIFICANT,
                  NO_INDEX_SIGNIFICANT, MULTIPLE_INDICES)


def _is_multi_index(verdict: Verdict) -> bool:
    return verdict.kind == "moderated_mediation" and (
        verdict.reason in _MULTI_REASONS or bool(verdict.significant_rows or verdict.nonsignificant_rows))


def _multi_index_piece(verdict: Verdict, info: dict | None) -> Piece:
    """여러 지수 행 판정: 유의한·유의하지 않은 집단 대비를 쓰고 규칙에 따른 판정 문장을 붙인다."""
    hid = verdict.claim_id
    addr = {}
    for a in verdict.evidence:
        table, row, col = a.split("/")
        if table == "index_modmed" and col == "index":
            path, _, key = row.partition(".")
            addr[key] = (path, a)
    if info is None:
        path, a = next(iter(addr.values()), ("", ""))
        info = {"path": label_piece(path, a) if a else Piece(path), "ref": None,
                "groups": {k: label_piece(k, a) for k, (_, a) in addr.items()}}

    def pairs(keys):
        out = []
        for k in keys:
            group = info["groups"].get(k) or label_piece(k, addr[k][1])
            if info["ref"] is not None:
                out.append(fill(T.MULTI_INDEX_PAIR, group=group, ref=info["ref"]))
            else:
                out.append(fill(T.MULTI_INDEX_PAIR_NOREF, group=group))
        return join(out, ", ")

    pieces = []
    if verdict.significant_rows:
        pieces.append(fill(T.MULTI_INDEX_SIG, path=info["path"], pairs=pairs(verdict.significant_rows)))
    if verdict.nonsignificant_rows:
        pieces.append(fill(T.MULTI_INDEX_NS, path=info["path"], pairs=pairs(verdict.nonsignificant_rows)))
    if verdict.override_reason is not None:
        tpl = {SUPPORTED: T.HYP_ADOPTED, REJECTED: T.HYP_REJECTED}.get(verdict.status, T.HYP_PENDING)
        pieces.append(fill(tpl, id=hid))
    elif verdict.reason == MULTIPLE_INDICES:
        pieces.append(fill(T.MULTI_INDEX_MANUAL, id=hid))
    elif verdict.reason == ANY_INDEX_SIGNIFICANT:
        pieces.append(fill(T.MULTI_INDEX_ANY_ADOPTED, id=hid))
    elif verdict.reason == ALL_INDEX_SIGNIFICANT:
        pieces.append(fill(T.MULTI_INDEX_ALL_ADOPTED, id=hid))
    elif verdict.reason == NOT_ALL_INDEX_SIGNIFICANT:
        pieces.append(fill(T.MULTI_INDEX_ALL_REJECTED, id=hid))
    elif verdict.reason == NO_INDEX_SIGNIFICANT:
        any_rule = verdict.status == REJECTED and not verdict.significant_rows
        pieces.append(fill(T.MULTI_INDEX_ANY_REJECTED if any_rule else T.MULTI_INDEX_ALL_REJECTED, id=hid))
    else:
        pieces.append(fill(T.HYP_PENDING, id=hid))
    if verdict.expected is not None:
        pieces.append(fill(T.MULTI_INDEX_DIRECTION))
    return _sentences(pieces)


def _hypothesis_piece(verdict, info: dict | None = None) -> Piece:
    """가설 판정 문장 (최종 status 기준). 수동 판정이면 그 사실과 사유를 덧붙인다.

    info: 지수 행이 여럿인 가설의 집단 이름 (문단 생성기가 넘긴다; 없으면 행 키를 그대로 쓴다).
    """
    hid = verdict.claim_id if isinstance(verdict, Verdict) else verdict.id
    if isinstance(verdict, Verdict) and _is_multi_index(verdict):
        piece = _multi_index_piece(verdict, info)
    elif isinstance(verdict, Verdict) and verdict.criterion is not None:
        piece = _criterion_hypothesis_piece(verdict)
    elif isinstance(verdict, Verdict):
        status = verdict.status
        if status == SUPPORTED:
            piece = fill(T.HYP_ADOPTED, id=hid)
        elif status == REJECTED:
            if verdict.reason == OPPOSITE_DIRECTION and verdict.override_reason is None:
                piece = fill(T.HYP_REJECTED_OPPOSITE, id=hid)
            else:
                piece = fill(T.HYP_REJECTED, id=hid)
        elif verdict.reason == NO_INDEX_FOR_MODEL and verdict.override_reason is None:
            piece = fill(T.HYP_PENDING_NO_INDEX, id=hid)
        else:
            piece = fill(T.HYP_PENDING, id=hid)
    else:
        status = verdict.status
        if status == "채택":
            piece = fill(T.HYP_ADOPTED, id=hid)
        elif status == "기각":
            piece = fill(T.HYP_REJECTED, id=hid)
        elif status == "부분채택":
            piece = fill(T.HYP_PARTIAL, id=hid)
        elif verdict.undetermined and verdict.override_reason is None:
            piece = fill(T.HYP_PENDING_CHILDREN, id=hid, children=", ".join(verdict.undetermined))
        else:
            piece = fill(T.HYP_PENDING, id=hid)
    if verdict.override_reason is not None:
        auto = verdict.auto_status
        if isinstance(verdict, Verdict):
            auto = LEAF_DECISION[auto]
        piece = piece + fill(T.HYP_OVERRIDE, auto=auto, reason=verdict.override_reason)
    return piece.stating(verdict, role="hypothesis")


def hypothesis_paragraph(verdict) -> Paragraph:
    """가설 판정 문장 하나 (Verdict 또는 aggregate 의 HypothesisVerdict)."""
    return _hypothesis_piece(verdict).paragraph()


def _finish(ctx: _Ctx, body: Piece, hypotheses: Sequence[Hypothesis]) -> Paragraph:
    """가설 판정 문장을 붙여 문단을 마친다."""
    pieces = [body]
    for h in hypotheses:
        if h.target not in ctx.claims:
            raise ValueError(
                f"가설 {h.id}: 이 결과에 없는 target {h.target!r} (가능한 target: {sorted(ctx.claims)})"
            )
        base = ctx.claims[h.target]
        claim = replace(base, id=h.id, expected=h.expected, multi_index_rule=h.multi_index_rule,
                        method=h.method if h.method is not None else base.method)
        pieces.append(_hypothesis_piece(judge(claim), ctx.index_info.get(h.target)))
    return _sentences(pieces).paragraph()


def separate_estimation_note(separately_estimated: bool) -> str | None:
    """가설마다 경로를 따로 추정한 분석 (한 연구모형의 일부를 따로 회귀·PROCESS 실행) 의 표 주석.

    separately_estimated 가 True 이면 고정 문구 (templates.SEPARATE_ESTIMATION_NOTE), 아니면 None.
    """
    if not isinstance(separately_estimated, bool):
        raise TypeError("separately_estimated: bool 이어야 함")
    return T.SEPARATE_ESTIMATION_NOTE if separately_estimated else None


def hypothesis_verdicts(paragraph: Paragraph) -> dict[str, Verdict]:
    """문단의 가설 판정 (id → Verdict). aggregate 에 넘길 때 쓴다."""
    return {s.verdict.claim_id: s.verdict for s in paragraph.statements if s.role == "hypothesis"}


def _direction(ctx: _Ctx, cell: Cell) -> str:
    return T.DIRECTION_POS if cell.value > 0 else T.DIRECTION_NEG


def _p_stats(ctx: _Ctx, *parts: Piece, p: Cell) -> Piece:
    return join([*parts, ctx.p(p)], ", ")


def _df_pair(ctx: _Ctx, df1: Cell, df2: Cell | None = None) -> Piece:
    if df2 is None:
        return "(" + ctx.v(df1) + ")"
    return "(" + ctx.v(df1) + ", " + ctx.v(df2) + ")"


def _f_stat(ctx: _Ctx, f: Cell, df1: Cell, df2: Cell, p: Cell, prefix: str = "") -> Piece:
    return join([prefix + sym("F") + _df_pair(ctx, df1, df2) + " = " + ctx.v(f), ctx.p(p)], ", ")


def _labels_join(names: Sequence[str]) -> str:
    return ", ".join(names)


# ---------------------------------------------------------------------------
# 신뢰도
# ---------------------------------------------------------------------------


def reliability_paragraph(results: Mapping[str, dict], labels=None, settings=None) -> Paragraph:
    """척도별 Cronbach α (statcore.reliability.cronbach_alpha 결과; 키 = 척도 이름).

    항목 삭제 시 α 가 전체 α 보다 (정확한 값으로) 큰 문항을 알린다.
    """
    ctx = _Ctx(labels, settings)
    pieces = [fill(T.REL_INTRO)]
    for name, result in results.items():
        scale = ctx.label(name)
        if not is_ok(result):
            pieces.append(_error_sentence(f"{scale}의 신뢰도", result))
            continue
        alpha = read(result, "reliability", ["scale"], "alpha")
        if not alpha.ok:
            pieces.append(fill(T.REL_MISSING, scale=scale))
            continue
        pieces.append(fill(T.REL_SCALE, scale=scale, alpha=ctx.eq("α", alpha, bounded=True)).sourced(name))
        for (item,) in rows(result, "item_total"):
            deleted = read(result, "item_total", [item], "alpha_if_deleted")
            if deleted.ok and deleted.value > alpha.value:
                pieces.append(fill(T.REL_ITEM_RAISE, item=ctx.label(item), scale=scale,
                                   alpha=ctx.eq("α", deleted, bounded=True)).using(alpha).sourced(name))
    return _sentences(pieces).paragraph()


# ---------------------------------------------------------------------------
# 탐색적 요인분석
# ---------------------------------------------------------------------------


def efa_paragraph(result: dict, labels=None, settings=None, harman: dict | None = None) -> Paragraph:
    """탐색적 요인분석 (statcore.factor.efa) 과 선택적으로 Harman 단일요인 검정 (harman_single_factor).

    KMO, Bartlett χ²(df), p; 추출 요인 수와 누적 설명 분산; 기준(설정 loading_threshold) 미만 문항과
    교차 적재 문항; Harman 첫 요인의 분산 비율.
    """
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence("탐색적 요인분석", result).paragraph()
    rotated = has_table(result, "rotated_component_matrix")
    pieces = [fill(T.EFA_INTRO if rotated else T.EFA_INTRO_UNROTATED)]

    kmo = read(result, "kmo_bartlett", ["kmo"], "kmo")
    chi = read(result, "kmo_bartlett", ["bartlett"], "chi_square")
    df = read(result, "kmo_bartlett", ["bartlett"], "df")
    p = read(result, "kmo_bartlett", ["bartlett"], "p")
    verdict = ctx.judge("bartlett", "direct", DirectEvidence(chi, p))
    if _all_ok(kmo, chi, df, p):
        bart = join([sym("χ²") + _df_pair(ctx, df) + " = " + ctx.v(chi), ctx.p(p)], ", ")
        tpl = T.EFA_KMO_SIG if verdict.significant else T.EFA_KMO_NS
        pieces.append(fill(tpl, kmo=ctx.v(kmo, bounded=True), bartlett=bart).stating(verdict))
    else:
        pieces.append(_missing_sentence(ctx, "KMO 또는 Bartlett의 구형성 검정", verdict))

    factor_rows = [r for r in rows(result, "total_variance")
                   if read(result, "total_variance", r, "extraction_total").ok]
    k = len(factor_rows)
    cum = read(result, "total_variance", [str(k)], "extraction_cumulative_percent")
    k_piece = count_piece(k, "total_variance/*/extraction_total")
    n_factors = option(result, "n_factors")
    if cum.ok:
        if n_factors.ok:
            pieces.append(fill(T.EFA_FACTORS_FIXED, k=k_piece, cum=ctx.v(cum)).using(n_factors))
        else:
            crit = option(result, "min_eigenvalue")
            pieces.append(fill(T.EFA_FACTORS_EIGEN, criterion=option_piece(crit), k=k_piece, cum=ctx.v(cum)))

    matrix = "rotated_component_matrix" if rotated else "component_matrix"
    thr = ctx.s.loading_threshold
    thr_piece = setting_piece("loading_threshold", thr, decimals=2, bounded=True)
    factors = [c for c in columns(result, matrix)]
    low, cross = [], []
    for (item,) in rows(result, matrix):
        cells = [read(result, matrix, [item], f) for f in factors]
        cells = [c for c in cells if c.ok]
        high = [c for c in cells if abs(c.value) >= thr]
        if not high and cells:
            top = max(cells, key=lambda c: abs(c.value))
            low.append((item, [top]))
        elif len(high) >= 2:
            cross.append((item, high))

    def detail(entries):
        return join([ctx.label(item) + ": " + join([ctx.v(c, bounded=True) for c in cs], ", ")
                     for item, cs in entries], "; ")

    if low:
        pieces.append(fill(T.EFA_LOW, items=_labels_join([ctx.label(i) for i, _ in low]),
                           thr=thr_piece, detail=detail(low)))
    if cross:
        pieces.append(fill(T.EFA_CROSS, items=_labels_join([ctx.label(i) for i, _ in cross]),
                           thr=thr_piece, detail=detail(cross)))
    if not low and not cross:
        pieces.append(fill(T.EFA_CLEAN, thr=thr_piece))

    if harman is not None:
        pieces.append(_harman_piece(ctx, harman).sourced("harman"))
    return _sentences(pieces).paragraph()


def _harman_piece(ctx: _Ctx, harman: dict) -> Piece:
    if not is_ok(harman):
        return _error_sentence("Harman의 단일요인 검정", harman)
    pct = read(harman, "harman", ["first_factor"], "percent_of_variance")
    thr = read(harman, "harman", ["first_factor"], "threshold")
    below = read(harman, "harman", ["first_factor"], "below_threshold")
    setting = ctx.s.harman_threshold
    if setting is not None:
        if not _all_ok(pct):
            return Piece()
        tpl = T.HARMAN_BELOW if pct.value < setting else T.HARMAN_ABOVE
        return fill(tpl, pct=ctx.v(pct), thr=setting_piece("harman_threshold", setting))
    if not _all_ok(pct, thr, below):
        return Piece()
    tpl = T.HARMAN_BELOW if below.value == 1 else T.HARMAN_ABOVE
    return fill(tpl, pct=ctx.v(pct), thr=option_piece(thr)).using(below)


# ---------------------------------------------------------------------------
# 기술통계 + 정규성
# ---------------------------------------------------------------------------


def descriptives_paragraph(result: dict, labels=None, settings=None) -> Paragraph:
    """기술통계 (statcore.descriptives.descriptives): 평균·표준편차, 왜도·첨도 범위와 기준 (설정 skew_limit, kurt_limit)."""
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence("기술통계", result).paragraph()
    names = [r[0] for r in rows(result, "descriptives")]
    items = []
    for name in names:
        m = read(result, "descriptives", [name], "mean")
        sd = read(result, "descriptives", [name], "sd")
        if _all_ok(m, sd):
            items.append(fill(T.GROUP_STATS, label=ctx.label(name),
                              stats=join([ctx.eq("M", m), ctx.eq("SD", sd)], ", ")))
    pieces = [fill(T.DESC_SUMMARY, list=join(items, ", "))] if items else []

    skews = [(n, read(result, "descriptives", [n], "skewness")) for n in names]
    kurts = [(n, read(result, "descriptives", [n], "kurtosis")) for n in names]
    ok_s = [c for _, c in skews if c.ok]
    ok_k = [c for _, c in kurts if c.ok]
    missing = [n for (n, s), (_, k) in zip(skews, kurts) if not (s.ok and k.ok)]
    if ok_s and ok_k:
        pieces.append(fill(
            T.NORM_RANGE,
            skew_min=ctx.v(min(ok_s, key=lambda c: c.value)), skew_max=ctx.v(max(ok_s, key=lambda c: c.value)),
            kurt_min=ctx.v(min(ok_k, key=lambda c: c.value)), kurt_max=ctx.v(max(ok_k, key=lambda c: c.value)),
        ))
        sl, kl = ctx.s.skew_limit, ctx.s.kurt_limit
        violators = [n for (n, s), (_, k) in zip(skews, kurts)
                     if (s.ok and abs(s.value) > sl) or (k.ok and abs(k.value) > kl)]
        lims = {"skew_lim": setting_piece("skew_limit", sl), "kurt_lim": setting_piece("kurt_limit", kl)}
        if violators:
            pieces.append(fill(T.NORM_VIOLATE, vars=_labels_join([ctx.label(n) for n in violators]), **lims))
        elif not missing:
            pieces.append(fill(T.NORM_OK, **lims))
    if missing:
        pieces.append(fill(T.NORM_MISSING, vars=_labels_join([ctx.label(n) for n in missing])))
    return _sentences(pieces).paragraph()


# ---------------------------------------------------------------------------
# 상관
# ---------------------------------------------------------------------------


def correlation_paragraph(result: dict, labels=None, settings=None,
                          hypotheses: Sequence[Hypothesis] = ()) -> Paragraph:
    """Pearson 상관 (statcore.descriptives.correlations). target: ``"<a>|<b>"`` (변수 쌍, 순서 무관)."""
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence("상관분석", result).paragraph()
    names: list[str] = []
    for r in rows(result, "correlations"):
        if r[0] not in names:
            names.append(r[0])
    groups: dict[str, list[tuple[Piece, Verdict]]] = {"pos": [], "neg": [], "ns": [], "na": []}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            e = ev.correlation(result, a, b)
            verdict = ctx.judge(f"{a}|{b}", "direct", e)
            ctx.claims[f"{b}|{a}"] = ctx.claims[f"{a}|{b}"]
            pair = fill(T.CORR_PAIR, a=ctx.label(a), b=ctx.label(b))
            if verdict.significant is None or not e.estimate.ok:
                groups["na"].append((pair, verdict))
                continue
            pair = pair + "(" + join([ctx.eq("r", e.estimate, bounded=True), ctx.p(e.p)], ", ") + ")"
            key = "ns" if not verdict.significant else ("pos" if e.estimate.value > 0 else "neg")
            groups[key].append((pair, verdict))
    pieces = [fill(T.CORR_INTRO)]
    for key, tpl in (("pos", T.CORR_POS), ("neg", T.CORR_NEG), ("ns", T.CORR_NS)):
        if groups[key]:
            piece = fill(tpl, pairs=join([p for p, _ in groups[key]], ", "))
            for _, verdict in groups[key]:
                piece = piece.stating(verdict)
            pieces.append(piece)
    for pair, verdict in groups["na"]:
        pieces.append(_missing_sentence(ctx, pair.text + "의 상관", verdict))
    return _finish(ctx, _sentences(pieces), hypotheses)


# ---------------------------------------------------------------------------
# 집단 차이
# ---------------------------------------------------------------------------


def _group_stats(ctx: _Ctx, label: Piece | str, mean: Cell, sd: Cell) -> Piece:
    return fill(T.GROUP_STATS, label=label, stats=join([ctx.eq("M", mean), ctx.eq("SD", sd)], ", "))


def independent_t_paragraph(result: dict, *, dv: str, group: str, labels=None, settings=None,
                            hypotheses: Sequence[Hypothesis] = ()) -> Paragraph:
    """독립표본 t (statcore.group_tests.independent_t). target: ``"difference"``.

    방향(expected "+")은 group_a 의 평균이 group_b 보다 큼 (평균 차이 = a − b > 0) 을 뜻한다.
    행 선택: Levene p ≥ .05 이면 등분산 가정 행, 아니면 Welch 행 (verdict 의 규칙; 엔진 choice 셀과 같음).
    """
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence(f"{ctx.label(dv)}의 독립표본 t 검정", result).paragraph()
    opts = result.get("options", {})
    codes = [str(opts.get("group_a")), str(opts.get("group_b"))]
    e = ev.independent_t(result)
    verdict = ctx.judge("difference", "difference", e)
    pieces = [fill(T.TT_INTRO, group=ctx.label(group), dv=ctx.label(dv))]
    lev = [read(result, "levene", ["mean_based"], c) for c in ("statistic", "df1", "df2", "p")]
    if verdict.chosen is None:
        pieces.append(fill(T.TT_LEVENE_MISSING).stating(verdict))
        return _finish(ctx, _sentences(pieces), hypotheses)
    levene = _f_stat(ctx, lev[0], lev[1], lev[2], lev[3])
    pieces.append(fill(T.TT_LEVENE_EQUAL if verdict.chosen == "standard" else T.TT_LEVENE_WELCH,
                       levene=levene).using(ev.choice_cell(result, "use_welch")))
    row = "equal_variances" if verdict.chosen == "standard" else "welch"
    t = read(result, "t_test", [row], "t")
    df = read(result, "t_test", [row], "df")
    p = read(result, "t_test", [row], "p")
    diff = read(result, "t_test", [row], "mean_difference")
    groups = []
    for code in codes:
        label = ctx.value_label(group, code, f"group_statistics/{code}/n")
        m = read(result, "group_statistics", [code], "mean")
        sd = read(result, "group_statistics", [code], "sd")
        groups.append((label, _group_stats(ctx, label, m, sd) if _all_ok(m, sd) else label))
    if not _all_ok(t, df, p) or verdict.significant is None:
        pieces.append(_missing_sentence(ctx, "독립표본 t 검정", verdict))
        return _finish(ctx, _sentences(pieces), hypotheses)
    stats = join([sym("t") + _df_pair(ctx, df) + " = " + ctx.v(t), ctx.p(p)], ", ")
    if verdict.significant and diff.ok and diff.value != 0:
        hi, lo = (groups[0][0], groups[1][0]) if diff.value > 0 else (groups[1][0], groups[0][0])
        piece = fill(T.TT_SIG, a=groups[0][1], b=groups[1][1], dv=ctx.label(dv), stats=stats,
                     hi=hi, lo=lo).using(diff)
    elif verdict.significant:
        piece = fill(T.TT_SIG_NODIR, a=groups[0][1], b=groups[1][1], dv=ctx.label(dv), stats=stats)
    else:
        piece = fill(T.TT_NS, a=groups[0][1], b=groups[1][1], dv=ctx.label(dv), stats=stats)
    pieces.append(piece.stating(verdict))
    return _finish(ctx, _sentences(pieces), hypotheses)


def paired_t_paragraph(result: dict, *, a: str, b: str, labels=None, settings=None,
                       hypotheses: Sequence[Hypothesis] = ()) -> Paragraph:
    """대응표본 t (statcore.group_tests.paired_t). target: ``"difference"`` (expected "+" = a > b)."""
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence("대응표본 t 검정", result).paragraph()
    e = ev.paired_t(result)
    verdict = ctx.judge("difference", "difference", e)
    la, lb = ctx.label(a), ctx.label(b)
    pieces = [fill(T.PT_INTRO, a=la, b=lb)]
    full = []
    for key, label in (("a", la), ("b", lb)):
        m = read(result, "paired_statistics", [key], "mean")
        sd = read(result, "paired_statistics", [key], "sd")
        full.append(_group_stats(ctx, label, m, sd) if _all_ok(m, sd) else Piece(label))
    t = read(result, "paired_test", ["difference"], "t")
    df = read(result, "paired_test", ["difference"], "df")
    p = read(result, "paired_test", ["difference"], "p")
    if not _all_ok(t, df, p):
        pieces.append(_missing_sentence(ctx, "대응표본 t 검정", verdict))
        return _finish(ctx, _sentences(pieces), hypotheses)
    stats = join([sym("t") + _df_pair(ctx, df) + " = " + ctx.v(t), ctx.p(p)], ", ")
    diff = e.estimate
    if verdict.significant and diff.ok and diff.value != 0:
        hi, lo = (la, lb) if diff.value > 0 else (lb, la)
        piece = fill(T.PT_SIG, a=full[0], b=full[1], stats=stats, hi=hi, lo=lo).using(diff)
    elif verdict.significant:
        piece = fill(T.PT_SIG_NODIR, a=full[0], b=full[1], stats=stats)
    else:
        piece = fill(T.PT_NS, a=full[0], b=full[1], stats=stats)
    pieces.append(piece.stating(verdict))
    return _finish(ctx, _sentences(pieces), hypotheses)


def _posthoc_order(ctx: _Ctx, result: dict, table: str, group: str, codes: list[str]) -> Piece | None:
    """사후검정의 유의한 쌍을 평균 오름차순으로 ``a < b, c; b < c`` 처럼 쓴다 (없으면 None)."""
    means = {c: read(result, "descriptives", [c], "mean") for c in codes}
    ordered = sorted((c for c in codes if means[c].ok), key=lambda c: means[c].value)
    relations = []
    used: list[Cell] = []
    for i, lo in enumerate(ordered):
        higher = []
        for hi in ordered[i + 1:]:
            e = DirectEvidence(read(result, table, [lo, hi], "difference"), read(result, table, [lo, hi], "p"))
            v = judge(Claim(f"{table}:{lo}-{hi}", "direct", e, None, ctx.s.alpha))
            used.extend([e.estimate, e.p])
            if v.significant and means[hi].value > means[lo].value:
                higher.append(ctx.value_label(group, hi, f"descriptives/{hi}/mean"))
        if higher:
            relations.append(ctx.value_label(group, lo, f"descriptives/{lo}/mean") + " < " + join(higher, ", "))
    if not relations:
        return None
    return join(relations, "; ").using(*used, *means.values())


def anova_paragraph(result: dict, *, dv: str, group: str, labels=None, settings=None,
                    hypotheses: Sequence[Hypothesis] = ()) -> Paragraph:
    """일원분산분석 (statcore.group_tests.oneway_anova). target: ``"difference"`` (방향 없음).

    Levene p ≥ .05 이면 F 와 Scheffé, 아니면 Welch F 와 Games-Howell. 전체 차이가 유의할 때만 사후검정 순서를 쓴다.
    """
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence(f"{ctx.label(dv)}의 일원분산분석", result).paragraph()
    e = ev.anova(result)
    verdict = ctx.judge("difference", "difference", e)
    codes = [r[0] for r in rows(result, "descriptives") if r[0] != "total"]
    pieces = [fill(T.AN_INTRO, group=ctx.label(group), dv=ctx.label(dv))]
    items = []
    for code in codes:
        m = read(result, "descriptives", [code], "mean")
        sd = read(result, "descriptives", [code], "sd")
        if _all_ok(m, sd):
            items.append(_group_stats(ctx, ctx.value_label(group, code, f"descriptives/{code}/n"), m, sd))
    if items:
        pieces.append(fill(T.AN_GROUPS, list=join(items, ", ")))
    lev = [read(result, "levene", ["mean_based"], c) for c in ("statistic", "df1", "df2", "p")]
    if verdict.chosen is None:
        pieces.append(fill(T.AN_LEVENE_MISSING).stating(verdict))
        return _finish(ctx, _sentences(pieces), hypotheses)
    standard = verdict.chosen == "standard"
    pieces.append(fill(T.AN_LEVENE_EQUAL if standard else T.AN_LEVENE_WELCH,
                       levene=_f_stat(ctx, *lev)).using(ev.choice_cell(result, "use_welch_f")))
    if standard:
        cells = (read(result, "anova", ["between"], "f"), read(result, "anova", ["between"], "df"),
                 read(result, "anova", ["within"], "df"), read(result, "anova", ["between"], "p"))
        prefix = ""
    else:
        cells = tuple(read(result, "welch", ["welch"], c) for c in ("statistic", "df1", "df2", "p"))
        prefix = "Welch "
    if not _all_ok(*cells) or verdict.significant is None:
        pieces.append(_missing_sentence(ctx, "분산분석", verdict))
        return _finish(ctx, _sentences(pieces), hypotheses)
    stats = _f_stat(ctx, *cells, prefix=prefix)
    tpl = T.AN_SIG if verdict.significant else T.AN_NS
    pieces.append(fill(tpl, group=ctx.label(group), dv=ctx.label(dv), stats=stats).stating(verdict))
    if verdict.significant:
        table, name = ("scheffe", T.POSTHOC_SCHEFFE) if standard else ("games_howell", T.POSTHOC_GH)
        order = _posthoc_order(ctx, result, table, group, codes)
        if order is None:
            pieces.append(fill(T.AN_POSTHOC_NONE, test=name))
        else:
            pieces.append(fill(T.AN_POSTHOC, test=name, order=order))
    return _finish(ctx, _sentences(pieces), hypotheses)


def chi_square_paragraph(result: dict, *, row_var: str, col_var: str, labels=None, settings=None,
                         hypotheses: Sequence[Hypothesis] = ()) -> Paragraph:
    """교차분석 (statcore.crosstabs.crosstab). target: ``"association"`` (Pearson χ² 의 p, 방향 없음).

    기대빈도 5 미만 셀이 있으면 그 수와 비율을 쓰고, 비율이 설정 expected_limit(%) 를 넘으면 주의 문장.
    """
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence("교차분석", result).paragraph()
    e = ev.chi_square(result)
    verdict = ctx.judge("association", "difference", e)
    pieces = [fill(T.CHI_INTRO, a=ctx.label(row_var), b=ctx.label(col_var))]
    chi = read(result, "chi_square", ["pearson"], "value")
    df = read(result, "chi_square", ["pearson"], "df")
    p = e.p_standard
    v = read(result, "symmetric_measures", ["cramers_v"], "value")
    if not _all_ok(chi, df, p):
        pieces.append(_missing_sentence(ctx, "카이제곱 검정", verdict))
    else:
        parts = [sym("χ²") + _df_pair(ctx, df) + " = " + ctx.v(chi), ctx.p(p)]
        if v.ok:
            parts.append("Cramér's " + sym("V") + " = " + ctx.v(v, bounded=True))
        tpl = T.CHI_SIG if verdict.significant else T.CHI_NS
        pieces.append(fill(tpl, stats=join(parts, ", ")).stating(verdict))
    count = read(result, "chi_square", ["expected_lt_5"], "count")
    pct = read(result, "chi_square", ["expected_lt_5"], "percent")
    if _all_ok(count, pct) and count.value > 0:
        five = const_piece("5")
        if pct.value > ctx.s.expected_limit:
            pieces.append(fill(T.CHI_WARN, five=five, count=ctx.v(count), pct=ctx.v(pct),
                               limit=setting_piece("expected_limit", ctx.s.expected_limit)))
        else:
            pieces.append(fill(T.CHI_SOME, five=five, count=ctx.v(count), pct=ctx.v(pct)))
    return _finish(ctx, _sentences(pieces), hypotheses)


# ---------------------------------------------------------------------------
# 위계적 회귀, 조절 회귀
# ---------------------------------------------------------------------------

CONSTANT = "(constant)"  # statcore.regression.CONSTANT 와 같은 문자열


def _coef_stats(ctx: _Ctx, b: Cell, beta: Cell | None, t: Cell, p: Cell) -> Piece:
    parts = [ctx.eq("B", b)]
    if beta is not None and beta.ok:
        parts.append(ctx.eq("β", beta, bounded=True))
    parts += [ctx.eq("t", t), ctx.p(p)]
    return join(parts, ", ")


def _coef_sentence(ctx: _Ctx, verdict: Verdict, x: str, y: str, b: Cell, stats: Piece,
                   sig_tpl=T.COEF_SIG, ns_tpl=T.COEF_NS, **extra) -> Piece:
    if verdict.significant:
        return fill(sig_tpl, x=x, y=y, dir=_direction(ctx, b), stats=stats, **extra).stating(verdict)
    return fill(ns_tpl, x=x, y=y, stats=stats, **extra).stating(verdict)


def regression_paragraph(result: dict, labels=None, settings=None,
                         hypotheses: Sequence[Hypothesis] = ()) -> Paragraph:
    """위계적 회귀 (statcore.regression.hierarchical_regression).

    target: ``"step:<단계>"`` (그 단계의 R² 변화 F 검정; 1단계는 모형 F), ``"coef:<항>"`` (최종 단계 계수),
    ``"coef:<단계>:<항>"``.
    """
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence("위계적 회귀분석", result).paragraph()
    opts = result["options"]
    y = ctx.label(opts["dependent"])
    blocks = opts["blocks"]
    pieces = [fill(T.HR_INTRO, dv=y)]
    steps = [r[0] for r in rows(result, "model_summary")]
    for i, step in enumerate(steps):
        cells = {c: read(result, "model_summary", [step], c)
                 for c in ("r2", "r2_change", "f_change", "df1", "df2", "p_f_change")}
        change = cells["r2"] if i == 0 else cells["r2_change"]
        verdict = ctx.judge(f"step:{step}", "direct", DirectEvidence(change, cells["p_f_change"]))
        step_piece = label_piece(step, f"model_summary/{step}/r2")
        names = _labels_join([ctx.label(v) for v in blocks[i]])
        if not _all_ok(change, cells["f_change"], cells["df1"], cells["df2"]) or verdict.significant is None:
            pieces.append(_missing_sentence(ctx, f"{step}단계 모형의 검정", verdict))
            continue
        r2 = ctx.eq("R²", change, bounded=True, prefix="" if i == 0 else "Δ")
        stats = join([r2, _f_stat(ctx, cells["f_change"], cells["df1"], cells["df2"], cells["p_f_change"])], ", ")
        if i == 0:
            tpl = T.HR_STEP_FIRST_SIG if verdict.significant else T.HR_STEP_FIRST_NS
        else:
            tpl = T.HR_STEP_NEXT_SIG if verdict.significant else T.HR_STEP_NEXT_NS
        pieces.append(fill(tpl, step=step_piece, vars=names, stats=stats).stating(verdict))

    last = steps[-1]
    pieces.append(fill(T.HR_COEF_INTRO, step=label_piece(last, f"model_summary/{last}/r2")))
    vifs = []
    for s, term in rows(result, "coefficients"):
        if term == CONSTANT:
            continue
        e = ev.regression_coefficient(result, s, term)
        verdict = ctx.judge(f"coef:{s}:{term}", "direct", e)
        if s != last:
            continue
        ctx.claims[f"coef:{term}"] = ctx.claims[f"coef:{s}:{term}"]
        beta = read(result, "coefficients", [s, term], "beta")
        t = read(result, "coefficients", [s, term], "t")
        if not _all_ok(e.estimate, t, e.p):
            pieces.append(_missing_sentence(ctx, f"{ctx.label(term)}의 회귀계수", verdict))
        else:
            stats = _coef_stats(ctx, e.estimate, beta, t, e.p)
            pieces.append(_coef_sentence(ctx, verdict, ctx.label(term), y, e.estimate, stats))
        vif = read(result, "coefficients", [s, term], "vif")
        if vif.ok:
            vifs.append((term, vif))
    if vifs:
        lim = ctx.s.vif_limit
        high = [t for t, c in vifs if c.value >= lim]
        lim_piece = setting_piece("vif_limit", lim)
        if high:
            pieces.append(fill(T.HR_VIF_HIGH, vlim=lim_piece, vars=_labels_join([ctx.label(t) for t in high])))
        else:
            cells = [c for _, c in vifs]
            pieces.append(fill(T.HR_VIF_OK, vmin=ctx.v(min(cells, key=lambda c: c.value)),
                               vmax=ctx.v(max(cells, key=lambda c: c.value)), vlim=lim_piece))
    dw = read(result, "model_summary", [last], "durbin_watson")
    if dw.ok:
        pieces.append(fill(T.HR_DW, dw=ctx.v(dw)))
    return _finish(ctx, _sentences(pieces), hypotheses)


def moderated_regression_paragraph(result: dict, *, x: str, w: str, interaction: Sequence[str],
                                   labels=None, settings=None,
                                   hypotheses: Sequence[Hypothesis] = ()) -> Paragraph:
    """조절 위계적 회귀 (hierarchical_regression 의 곱항 단계). target: ``"moderation"``.

    interaction: 곱항 변수 이름들 (하나면 그 계수의 p, 여럿이면 그 단계의 F 변화량 p 로 판정).
    """
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence("조절효과 분석", result).paragraph()
    interaction = list(interaction)
    blocks = result["options"]["blocks"]
    step_index = next((i for i, b in enumerate(blocks) if set(interaction) <= set(b)), None)
    if step_index is None:
        raise ValueError(f"interaction: 곱항이 한 블록에 모두 있어야 함 ({interaction!r})")
    step = str(step_index + 1)
    y = ctx.label(result["options"]["dependent"])
    e = ev.regression_interaction(result, step, interaction)
    verdict = ctx.judge("moderation", "moderation", e)
    step_piece = label_piece(step, f"model_summary/{step}/r2_change")
    pieces = [fill(T.MR_INTRO, x=ctx.label(x), w=ctx.label(w), step=step_piece)]
    ms = {c: read(result, "model_summary", [step], c) for c in ("r2_change", "f_change", "df1", "df2", "p_f_change")}
    if verdict.significant is None:
        pieces.append(_missing_sentence(ctx, "상호작용항의 검정", verdict))
        return _finish(ctx, _sentences(pieces), hypotheses)
    if e.n_terms == 1:
        term = interaction[0]
        beta = read(result, "coefficients", [step, term], "beta")
        t = read(result, "coefficients", [step, term], "t")
        stats = _coef_stats(ctx, e.estimate, beta, t, e.p)
        tpl = T.MR_SIG_SINGLE if verdict.significant else T.MR_NS_SINGLE
        pieces.append(fill(tpl, y=y, w=ctx.label(w), stats=stats).stating(verdict))
        if _all_ok(*ms.values()):
            dr2 = join([ctx.eq("R²", ms["r2_change"], bounded=True, prefix="Δ"),
                        _f_stat(ctx, ms["f_change"], ms["df1"], ms["df2"], ms["p_f_change"])], ", ")
            pieces.append(fill(T.MR_R2, step=step_piece, dr2=dr2))
    else:
        dr2 = join([ctx.eq("R²", ms["r2_change"], bounded=True, prefix="Δ"),
                    _f_stat(ctx, ms["f_change"], ms["df1"], ms["df2"], ms["p_f_change"])], ", ")
        tpl = T.MR_SIG_MULTI if verdict.significant else T.MR_NS_MULTI
        pieces.append(fill(tpl, w=ctx.label(w), stats=dr2).stating(verdict))
    return _finish(ctx, _sentences(pieces), hypotheses)


# ---------------------------------------------------------------------------
# Baron–Kenny (+ Sobel)
# ---------------------------------------------------------------------------


def baron_kenny_paragraph(result: dict, labels=None, settings=None, sobel: dict | None = None,
                          hypotheses: Sequence[Hypothesis] = ()) -> Paragraph:
    """Baron–Kenny 단계별 매개회귀 (statcore.mediation_regression.baron_kenny) + 선택적 Sobel 결과.

    target: ``"a"`` (1단계 X→M), ``"c"`` (2단계 X→Y), ``"b"`` (3단계 M→Y), ``"c_prime"`` (3단계 X→Y),
    ``"mediation"`` (엔진의 단계 판정), ``"sobel"`` (Sobel p; sobel 결과를 줄 때).
    """
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence("Baron–Kenny 매개분석", result).paragraph()
    opts = result["options"]
    x, m, y = opts["x"], opts["m"], opts["y"]
    lx, lm, ly = ctx.label(x), ctx.label(m), ctx.label(y)
    pieces = [fill(T.BK_INTRO, x=lx, y=ly, m=lm)]
    compare = opts.get("compare", "beta")
    for target, step, pred, out in (("a", "1", x, m), ("c", "2", x, y), ("b", "3", m, y), ("c_prime", "3", x, y)):
        e = ev.regression_coefficient(result, step, pred)
        verdict = ctx.judge(target, "direct", e)
        beta = read(result, "coefficients", [step, pred], "beta")
        t = read(result, "coefficients", [step, pred], "t")
        step_piece = label_piece(step, f"coefficients/{step}.{pred}/b")
        if not _all_ok(e.estimate, t, e.p):
            pieces.append(_missing_sentence(ctx, f"{step}단계 {ctx.label(pred)}의 계수", verdict))
            continue
        stats = _coef_stats(ctx, e.estimate, beta, t, e.p)
        if verdict.significant:
            piece = fill(T.BK_STEP_SIG, step=step_piece, pred=ctx.label(pred), out=ctx.label(out),
                         dir=_direction(ctx, e.estimate), stats=stats)
        else:
            piece = fill(T.BK_STEP_NS, step=step_piece, pred=ctx.label(pred), out=ctx.label(out), stats=stats)
        pieces.append(piece.stating(verdict))
    col, symbol, bounded = ("beta", "β", True) if compare == "beta" else ("b", "B", False)
    before = read(result, "coefficients", ["2", x], col)
    after = read(result, "coefficients", ["3", x], col)
    reduced = read(result, "judgment", ["judgment"], "coefficient_reduced")
    if _all_ok(before, after, reduced):
        tpl = T.BK_REDUCED if reduced.value == 1 else T.BK_NOT_REDUCED
        pieces.append(fill(tpl, x=lx, step_b=label_piece("2", f"coefficients/2.{x}/{col}"),
                           step_c=label_piece("3", f"coefficients/3.{x}/{col}"),
                           before=ctx.eq(symbol, before, bounded=bounded),
                           after=ctx.eq(symbol, after, bounded=bounded)).using(reduced))
    med = ev.baron_kenny_mediation(result, sobel)
    verdict = ctx.judge("mediation", "mediation", med, "baron_kenny")
    # 판정 주소 중 Sobel 결과의 셀 (간접효과 부호) 은 sobel 결과의 것이다 (Verdict.evidence 는 주소만 남긴다)
    if verdict.significant is None:
        pieces.append(_missing_sentence(ctx, "단계별 매개 판정", verdict))
    elif verdict.significant:
        label = FULL_MEDIATION if med.outcome.value == 2 else PARTIAL_MEDIATION
        pieces.append(fill(T.BK_RESULT_SIG, m=lm, type=label).stating(verdict))
    else:
        pieces.append(fill(T.BK_RESULT_NS, m=lm).stating(verdict))
    if sobel is not None:
        if not is_ok(sobel):
            pieces.append(_error_sentence("Sobel 검정", sobel))
        else:
            se = ev.sobel_mediation(sobel)
            sv = ctx.judge("sobel", "mediation", se, "sobel")
            z = read(sobel, "sobel", ["indirect"], "z")
            if not _all_ok(se.estimate, z, se.p):
                pieces.append(_missing_sentence(ctx, "Sobel 검정", sv).sourced("sobel"))
            else:
                stats = join([ctx.eq("z", z), ctx.p(se.p)], ", ")
                tpl = T.SOBEL_SIG if sv.significant else T.SOBEL_NS
                pieces.append(fill(tpl, effect=ctx.v(se.estimate), stats=stats).stating(sv).sourced("sobel"))
    return _finish(ctx, _sentences(pieces), hypotheses)


# ---------------------------------------------------------------------------
# PROCESS 공통
# ---------------------------------------------------------------------------


def _process_names(result: dict) -> dict:
    opts = result.get("options", {})
    return {"x": opts.get("x"), "y": opts.get("y"), "m": list(opts.get("m") or []),
            "w": opts.get("w"), "z": opts.get("z"), "cov": list(opts.get("cov") or [])}


def _and(ctx: _Ctx, names: Sequence[str]) -> Piece:
    """``A와 B`` / ``A, B와 C``."""
    labels = [ctx.label(n) for n in names if n]
    if len(labels) == 1:
        return Piece(labels[0])
    return fill(T.AND_PAIR, a=", ".join(labels[:-1]), b=labels[-1])


def _model_piece(result: dict) -> Piece:
    return option_piece(option(result, "model"))


def _conf_piece(result: dict) -> Piece:
    return option_piece(option(result, "conf"))


def _boot_piece(ctx: _Ctx, result: dict) -> Piece:
    boot = read(result, "bootstrap", ["resamples"], "boot")
    if result.get("options", {}).get("bootstrap") and boot.ok:
        return fill(T.PROCESS_BOOT, boot=ctx.v(boot), conf=_conf_piece(result))
    return fill(T.PROCESS_NO_BOOT)


def _path_text(ctx: _Ctx, result: dict, key: str) -> str:
    path = (result.get("options", {}).get("indirect_paths") or {}).get(key)
    if not path:
        return key
    return T.PATH_ARROW.join(ctx.label(n) for n in path)


def _eq_outcome(names: dict, eq: str) -> str:
    if eq == "y":
        return names["y"]
    return names["m"][int(eq[1:]) - 1]


def _equations(result: dict) -> list[str]:
    return [eq for eq in ("m1", "m2", "y") if has_table(result, f"eq_{eq}_coefficients")]


def _at_piece(ctx: _Ctx, result: dict, table: str, row, names: dict) -> Piece:
    """조절변수 값 조각 (``W = 2.944``, ``성별이 여성``, 둘이면 쉼표로).

    PROCESS 가 평균중심화한 조절변수(options.centered)는 중심화된 값이므로 ``W(평균중심화) = -1.054`` 로 쓴다.
    """
    parts = []
    for part in row:
        if "=" not in part:
            continue
        tag, code = part.split("=", 1)
        role = "z" if tag == "z" else "w"
        var = names[role]
        value_col = "z_value" if role == "z" else "w_value"
        if code.lstrip("-").isdigit() and f"{var}={code}" in ctx.labels:
            parts.append(fill(T.AT_GROUP, mod=ctx.label(var), group=ctx.labels[f"{var}={code}"]))
        else:
            cell = read(result, table, row, value_col)
            centered = var in (result.get("options", {}).get("centered") or [])
            if cell.ok:
                parts.append(fill(T.AT_VALUE_CENTERED if centered else T.AT_VALUE,
                                  mod=ctx.label(var), value=ctx.v(cell)))
            else:
                parts.append(fill(T.AT_VALUE, mod=ctx.label(var), value=label_piece(code, cell.address)))
    return join(parts, ", ")


def _interaction_label(ctx: _Ctx, names: dict, label: str) -> Piece:
    roles = {"X": names["x"], "W": names["w"], "Z": names["z"],
             "M": names["m"][0] if names["m"] else None,
             "M1": names["m"][0] if names["m"] else None,
             "M2": names["m"][1] if len(names["m"]) > 1 else None}
    if label == "BOTH":
        a = fill(T.INTERACTION_TERM, a=ctx.label(names["x"]), b=ctx.label(names["w"]))
        b = fill(T.INTERACTION_TERM, a=ctx.label(names["x"]), b=ctx.label(names["z"]))
        return fill(T.INTERACTION_BOTH, a=a, b=b)
    parts = [ctx.label(roles.get(p) or p) for p in label.split("*")]
    return Piece(" × ".join(parts))


def _interaction_pieces(ctx: _Ctx, result: dict, names: dict) -> list[Piece]:
    out = []
    for eq in _equations(result):
        table = f"eq_{eq}_interactions"
        for (label,) in rows(result, table):
            e = ev.process_interaction(result, eq, label)
            verdict = ctx.judge(f"interaction:{eq}:{label}", "moderation", e)
            term = _interaction_label(ctx, names, label)
            y = ctx.label(_eq_outcome(names, eq))
            r2 = read(result, table, [label], "r2_change")
            if verdict.significant is None:
                out.append(_missing_sentence(ctx, term.text + " 상호작용의 검정", verdict))
                continue
            if e.n_terms == 1 and e.estimate is not None and e.estimate.ok:
                term_name = ev.interaction_term(result, eq, label)
                t = read(result, f"eq_{eq}_coefficients", [term_name], "t")
                parts = [ctx.eq("B", e.estimate), ctx.eq("t", t), ctx.p(e.p)]
                if r2.ok:
                    parts.append(ctx.eq("R²", r2, bounded=True, prefix="Δ"))
                stats = join(parts, ", ")
            else:
                f = read(result, table, [label], "f")
                df1 = read(result, table, [label], "df1")
                df2 = read(result, table, [label], "df2")
                p = read(result, table, [label], "p")
                stats = join([ctx.eq("R²", r2, bounded=True, prefix="Δ"), _f_stat(ctx, f, df1, df2, p)], ", ")
            tpl = T.PROCESS_INT_SIG if verdict.significant else T.PROCESS_INT_NS
            out.append(fill(tpl, term=term, y=y, stats=stats).stating(verdict))
    # 모형 1 처럼 상호작용이 하나뿐이면 "interaction" 으로도 부른다
    ints = [k for k in ctx.claims if k.startswith("interaction:")]
    if len(ints) == 1:
        ctx.claims["interaction"] = ctx.claims[ints[0]]
    return out


def _conditional_pieces(ctx: _Ctx, result: dict, names: dict, table: str, x: str, y: str,
                        sig_tpl: str, ns_tpl: str, prefix: str) -> list[Piece]:
    out = []
    for row in rows(result, table):
        e = ev.process_conditional(result, table, row)
        verdict = ctx.judge(f"{prefix}:{'.'.join(row)}", "direct", e)
        t = read(result, table, row, "t")
        at = _at_piece(ctx, result, table, row, names)
        if not _all_ok(e.estimate, t, e.p):
            out.append(_missing_sentence(ctx, at.text + "일 때의 조건부 효과", verdict))
            continue
        stats = join([ctx.eq("B", e.estimate), ctx.eq("t", t), ctx.p(e.p)], ", ")
        tpl = sig_tpl if verdict.significant else ns_tpl
        out.append(fill(tpl, at=at, x=ctx.label(x), y=ctx.label(y), stats=stats).stating(verdict))
    return out


def _indirect_piece(ctx: _Ctx, result: dict, row, path: str, method: str, at: Piece | None) -> Piece:
    key = row[0]
    e = ev.process_indirect(result, row, method)
    target = "indirect:" + ".".join(row)
    verdict = ctx.judge(target, "mediation", e, method)
    total = key == "total"
    if method == "sobel":
        z = read(result, "normal_theory", row, "z")
        if not _all_ok(e.estimate, z, e.p):
            return fill(T.PROCESS_IND_MISSING, path=path, what="정규이론 검정").stating(verdict)
        stats = join([ctx.eq("B", e.estimate), ctx.eq("z", z), ctx.p(e.p)], ", ")
        tpl = T.PROCESS_SOBEL_SIG if verdict.significant else T.PROCESS_SOBEL_NS
        return fill(tpl, path=path, stats=stats).stating(verdict)
    if verdict.reason == CRITERION_UNAVAILABLE:
        return fill(T.PROCESS_IND_NO_BOOT, path=path if not total else T.PROCESS_IND_TOTAL).stating(verdict)
    if verdict.significant is None or not e.estimate.ok:
        return fill(T.PROCESS_IND_MISSING, path=path if not total else T.PROCESS_IND_TOTAL,
                    what="부트스트랩 신뢰구간").stating(verdict)
    fields = dict(effect=ctx.v(e.estimate), conf=_conf_piece(result),
                  ci=ci_piece(e.boot_llci, e.boot_ulci, ctx.d), zero=const_piece("0"))
    if at is not None:
        tpl = T.PROCESS_COND_IND_SIG if verdict.significant else T.PROCESS_COND_IND_NS
        return fill(tpl, at=at, path=path, **fields).stating(verdict)
    if total:
        tpl = T.PROCESS_TOTAL_IND_SIG if verdict.significant else T.PROCESS_TOTAL_IND_NS
        return fill(tpl, **fields).stating(verdict)
    tpl = T.PROCESS_IND_SIG if verdict.significant else T.PROCESS_IND_NS
    return fill(tpl, path=path, **fields).stating(verdict)


def _coefficient_pieces(ctx: _Ctx, result: dict, names: dict) -> list[Piece]:
    """매개 경로 계수 (a, d, b) 문장: 각 식에서 X 와 매개변수 항. 공변량·곱항 계수는 문장 없이 target 으로만."""
    out = []
    focal = [names["x"], *names["m"]]
    for eq in _equations(result):
        out_name = _eq_outcome(names, eq)
        for (term,) in rows(result, f"eq_{eq}_coefficients"):
            if term == "constant":
                continue
            e = ev.process_coefficient(result, eq, term)
            verdict = ctx.judge(f"coef:{eq}:{term}", "direct", e)
            if term not in focal or (eq == "y" and term == names["x"]):
                continue  # 공변량·곱항·직접효과(아래에서 따로)는 가설 대상으로만 둔다
            t = read(result, f"eq_{eq}_coefficients", [term], "t")
            if not _all_ok(e.estimate, t, e.p):
                out.append(_missing_sentence(ctx, f"{ctx.label(term)}의 계수", verdict))
                continue
            stats = join([ctx.eq("B", e.estimate), ctx.eq("t", t), ctx.p(e.p)], ", ")
            out.append(_coef_sentence(ctx, verdict, ctx.label(term), ctx.label(out_name), e.estimate, stats))
    return out


def _effect_piece(ctx: _Ctx, result: dict, which: str, names: dict) -> Piece | None:
    if read(result, "effects", [which], "effect").reason == "missing_cell":
        return None
    e = ev.process_effect(result, which)
    target = "c_prime" if which == "direct" else "c"
    verdict = ctx.judge(target, "direct", e)
    t = read(result, "effects", [which], "t")
    what = "직접효과" if which == "direct" else "총효과"
    if not _all_ok(e.estimate, t, e.p):
        return _missing_sentence(ctx, what, verdict)
    stats = join([ctx.eq("B", e.estimate), ctx.eq("t", t), ctx.p(e.p)], ", ")
    if which == "direct":
        tpl = T.PROCESS_DIRECT_SIG if verdict.significant else T.PROCESS_DIRECT_NS
    else:
        tpl = T.PROCESS_TOTAL_SIG if verdict.significant else T.PROCESS_TOTAL_NS
    return fill(tpl, x=ctx.label(names["x"]), y=ctx.label(names["y"]), stats=stats).stating(verdict)


# ---------------------------------------------------------------------------
# PROCESS 매개 (모형 4, 6)
# ---------------------------------------------------------------------------


def process_mediation_paragraph(result: dict, labels=None, settings=None, method: str = "bootstrap",
                                hypotheses: Sequence[Hypothesis] = ()) -> Paragraph:
    """PROCESS 매개 모형 (4, 6): a, (d), b, c′, c, 간접효과와 부트스트랩 신뢰구간, 매개 유형.

    method: ``"bootstrap"`` (기본, 부트스트랩 CI) 또는 ``"sobel"`` (normal=1 의 정규이론 검정).
    target: ``"coef:<식>:<항>"`` (예: ``coef:m1:xa``, ``coef:y:med``), ``"c_prime"``, ``"c"``,
    ``"indirect:<경로 키>"`` (예: ``indirect:ind1``, ``indirect:total``); 모형 4 는 ``"a"``, ``"b"``,
    ``"indirect"`` 도 쓸 수 있다.
    """
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence("PROCESS 분석", result).paragraph()
    names = _process_names(result)
    pieces = [fill(T.PROCESS_MED_INTRO, x=ctx.label(names["x"]), y=ctx.label(names["y"]),
                   ms=_and(ctx, names["m"]), model=_model_piece(result))]
    if method == "bootstrap":
        pieces.append(_boot_piece(ctx, result))
    pieces += _coefficient_pieces(ctx, result, names)
    direct = _effect_piece(ctx, result, "direct", names)
    if direct is not None:
        pieces.append(direct)
    total = _effect_piece(ctx, result, "total", names)
    if total is not None:
        pieces.append(total)
    table = "indirect" if method == "bootstrap" else "normal_theory"
    for row in rows(result, table):
        path = _path_text(ctx, result, row[0])
        pieces.append(_indirect_piece(ctx, result, row, path, method, None))
    direct_v = ctx.verdicts.get("c_prime")
    for row in rows(result, table):
        if row[0] == "total" or direct_v is None:
            continue
        path = _path_text(ctx, result, row[0])
        mt = mediation_type(ctx.verdicts["indirect:" + ".".join(row)], direct_v)
        if mt.label is None:
            pieces.append(fill(T.PROCESS_TYPE_UNKNOWN, path=path))
        elif mt.label == NO_MEDIATION:
            pieces.append(fill(T.PROCESS_TYPE_NONE, path=path))
        else:
            pieces.append(fill(T.PROCESS_TYPE, path=path, type=mt.label))
    if len(names["m"]) == 1:
        x, m = names["x"], names["m"][0]
        for alias, key in (("a", f"coef:m1:{x}"), ("b", f"coef:y:{m}"), ("indirect", "indirect:ind1")):
            if key in ctx.claims:
                ctx.claims[alias] = ctx.claims[key]
    return _finish(ctx, _sentences(pieces), hypotheses)


# ---------------------------------------------------------------------------
# PROCESS 조절 (모형 1, 2, 3)
# ---------------------------------------------------------------------------


def _jn_pieces(ctx: _Ctx, result: dict, names: dict) -> list[Piece]:
    if not has_table(result, "jn_table"):
        return []
    w, x = ctx.label(names["w"]), ctx.label(names["x"])
    points = rows(result, "jn_points")
    pts = [read(result, "jn_points", r, "value") for r in points]
    table = []
    for r in rows(result, "jn_table"):
        wv = read(result, "jn_table", r, "w_value")
        e = ev.process_conditional(result, "jn_table", r)
        if wv.ok and e.p.ok:
            table.append((wv, judge(Claim(f"jn:{r[0]}", "direct", e, None, ctx.s.alpha))))
    if not points:
        return [fill(T.PROCESS_JN_NONE, w=w)]
    if not all(c.ok for c in pts):
        return []
    bounds = [None] + [c.value for c in pts] + [None]
    segments = []  # (유의 여부 또는 None, 대표 판정)
    for lo, hi in zip(bounds[:-1], bounds[1:]):
        inside = [(c, v) for c, v in table
                  if (lo is None or c.value > lo) and (hi is None or c.value < hi)]
        sig = {v.significant for _, v in inside}
        if len(sig) != 1:
            segments.append((None, None))
        else:
            segments.append((sig.pop(), inside[0][1]))
    flags = [s for s, _ in segments]
    pct = lambda r, col: ctx.v(read(result, "jn_points", r, col))  # noqa: E731
    if len(points) == 1 and flags == [False, True]:
        piece = fill(T.PROCESS_JN_ONE_ABOVE, w=w, v=ctx.v(pts[0]), pct=pct(points[0], "pct_above"), x=x)
        return [piece.stating(segments[1][1])]
    if len(points) == 1 and flags == [True, False]:
        piece = fill(T.PROCESS_JN_ONE_BELOW, w=w, v=ctx.v(pts[0]), pct=pct(points[0], "pct_below"), x=x)
        return [piece.stating(segments[0][1])]
    if len(points) == 2 and flags == [True, False, True]:
        piece = fill(T.PROCESS_JN_TWO_OUTSIDE, w=w, v1=ctx.v(pts[0]), v2=ctx.v(pts[1]),
                     pct1=pct(points[0], "pct_below"), pct2=pct(points[1], "pct_above"), x=x)
        return [piece.stating(segments[0][1]).stating(segments[2][1])]
    if len(points) == 2 and flags == [False, True, False]:
        piece = fill(T.PROCESS_JN_TWO_INSIDE, w=w, v1=ctx.v(pts[0]), v2=ctx.v(pts[1]), x=x)
        return [piece.stating(segments[1][1])]
    return [fill(T.PROCESS_JN_UNCLEAR, points=join([ctx.v(c) for c in pts], ", "))]


def process_moderation_paragraph(result: dict, labels=None, settings=None,
                                 hypotheses: Sequence[Hypothesis] = ()) -> Paragraph:
    """PROCESS 조절 모형 (1, 2, 3): 상호작용, 조절변수 값별 조건부 효과, Johnson–Neyman 구간.

    곱항이 하나인 상호작용은 그 계수의 p, 여럿 (다범주 조절변수, 모형 2 의 BOTH) 은 R² 변화량 F 검정의 p.
    target: ``"interaction"`` (상호작용이 하나일 때), ``"interaction:y:<라벨>"`` (X*W, X*Z, BOTH, X*W*Z),
    ``"cond:<행 키를 '.' 으로 이은 것>"`` (예: ``cond:w=mean``).
    """
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence("PROCESS 분석", result).paragraph()
    names = _process_names(result)
    pieces = [fill(T.PROCESS_MOD_INTRO, x=ctx.label(names["x"]), y=ctx.label(names["y"]),
                   ws=_and(ctx, [names["w"], names["z"]]), model=_model_piece(result))]
    pieces += _interaction_pieces(ctx, result, names)
    pieces += _conditional_pieces(ctx, result, names, "conditional_x_on_y", names["x"], names["y"],
                                  T.PROCESS_COND_SIG, T.PROCESS_COND_NS, "cond")
    pieces += _jn_pieces(ctx, result, names)
    return _finish(ctx, _sentences(pieces), hypotheses)


# ---------------------------------------------------------------------------
# PROCESS 조절된 매개 (7, 8, 14, 15, 58, 59, 83, 85, 92; 5 포함)
# ---------------------------------------------------------------------------


def process_moderated_mediation_paragraph(result: dict, labels=None, settings=None,
                                          hypotheses: Sequence[Hypothesis] = ()) -> Paragraph:
    """PROCESS 조절된 매개 모형: 상호작용, 조건부 직접효과, 조건부 간접효과와 부트스트랩 CI, 조절된 매개지수.

    지수가 없는 경우 (모형 58, 59, 92 에서 조절변수가 연속형) 는 조건부 간접효과를 제시하고 사용자 판정이라는
    문장과 undetermined 판정. 다범주 조절변수로 지수 행이 여러 개인 경로의 ``"index:<경로 키>"`` 는
    Hypothesis.multi_index_rule (any 기본 / all / manual) 로 판정하고, 유의한·유의하지 않은 집단 대비를 쓴다.
    target: ``"index"`` (조절되는 경로가 하나이고 지수가 하나일 때), ``"index:<경로 키>"``,
    ``"index:<경로 키>:<g=코드>"`` (다범주 조절변수의 한 집단 대비), ``"interaction:<식>:<라벨>"``,
    ``"indirect:<경로 키>[.<w 행 조각>]"``, ``"c_prime"``, ``"cond_direct:<w 행 조각>"``.
    """
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence("PROCESS 분석", result).paragraph()
    names = _process_names(result)
    pieces = [fill(T.PROCESS_MODMED_INTRO, x=ctx.label(names["x"]), y=ctx.label(names["y"]),
                   ms=_and(ctx, names["m"]), ws=_and(ctx, [names["w"], names["z"]]),
                   model=_model_piece(result))]
    pieces.append(_boot_piece(ctx, result))
    pieces += _interaction_pieces(ctx, result, names)
    direct = _effect_piece(ctx, result, "direct", names)
    if direct is not None:
        pieces.append(direct)
    pieces += _conditional_pieces(ctx, result, names, "conditional_direct", names["x"], names["y"],
                                  T.PROCESS_COND_DIRECT_SIG, T.PROCESS_COND_DIRECT_NS, "cond_direct")
    moderated: list[str] = []
    for row in rows(result, "indirect"):
        path = _path_text(ctx, result, row[0])
        at = _at_piece(ctx, result, "indirect", row, names) if len(row) > 1 else None
        if len(row) > 1 and row[0] not in moderated:
            moderated.append(row[0])
        pieces.append(_indirect_piece(ctx, result, row, path, "bootstrap", at))
    index_targets = []
    for key in moderated:
        path = _path_text(ctx, result, key)
        index_rows = [r for r in rows(result, "index_modmed") if r[0] == key]
        if not index_rows:
            e = ev.process_index(result, key)
            verdict = ctx.judge(f"index:{key}", "moderated_mediation", e)
            index_targets.append(f"index:{key}")
            if verdict.reason == NO_INDEX_FOR_MODEL:
                pieces.append(fill(T.PROCESS_INDEX_NONE, model=_model_piece(result), path=path).stating(verdict))
            else:
                pieces.append(fill(T.PROCESS_INDEX_MISSING, path=path).stating(verdict))
            continue
        if len(index_rows) > 1:
            ctx.judge(f"index:{key}", "moderated_mediation", ev.process_index(result, key))
            ctx.index_info[f"index:{key}"] = _index_groups(ctx, result, key, index_rows, names, path)
        for r in index_rows:
            e = ev.process_index(result, key, r)
            target = f"index:{key}" if len(r) == 1 else f"index:{key}:{r[1]}"
            verdict = ctx.judge(target, "moderated_mediation", e)
            index_targets.append(target)
            if verdict.significant is None:
                pieces.append(fill(T.PROCESS_INDEX_MISSING, path=path).stating(verdict))
                continue
            fields = dict(path=path, index=ctx.v(e.index), conf=_conf_piece(result),
                          ci=ci_piece(e.boot_llci, e.boot_ulci, ctx.d), zero=const_piece("0"))
            if len(r) == 1:
                tpl = T.PROCESS_INDEX_SIG if verdict.significant else T.PROCESS_INDEX_NS
                pieces.append(fill(tpl, **fields).stating(verdict))
            else:
                at = _at_piece(ctx, result, "indirect", [key, r[1]], names)
                tpl = T.PROCESS_INDEX_GROUP_SIG if verdict.significant else T.PROCESS_INDEX_GROUP_NS
                pieces.append(fill(tpl, at=at, **fields).stating(verdict))
    single = [t for t in index_targets if t.count(":") == 1]
    if len(moderated) == 1 and len(single) == 1:
        ctx.claims["index"] = ctx.claims[single[0]]
    return _finish(ctx, _sentences(pieces), hypotheses)


def _index_groups(ctx: _Ctx, result: dict, key: str, index_rows, names: dict, path: str) -> dict:
    """지수 행이 여럿인 경로: 집단 조각과 기준 집단 (지수 행이 없는 간접효과 행의 집단)."""
    groups = {".".join(r[1:]): _at_piece(ctx, result, "indirect", [key, *r[1:]], names) for r in index_rows}
    refs = [r for r in rows(result, "indirect") if r[0] == key and len(r) > 1 and ".".join(r[1:]) not in groups]
    ref = _at_piece(ctx, result, "indirect", list(refs[0]), names) if len(refs) == 1 else None
    return {"path": path, "ref": ref, "groups": groups}


def process_paragraph(result: dict, labels=None, settings=None,
                      hypotheses: Sequence[Hypothesis] = ()) -> Paragraph:
    """PROCESS 결과를 모형 번호에 맞는 생성기로 넘긴다 (4, 6 매개 / 1, 2, 3 조절 / 그 밖 조절된 매개)."""
    model = result.get("options", {}).get("model")
    if model in (4, 6):
        return process_mediation_paragraph(result, labels, settings, hypotheses=hypotheses)
    if model in (1, 2, 3):
        return process_moderation_paragraph(result, labels, settings, hypotheses=hypotheses)
    return process_moderated_mediation_paragraph(result, labels, settings, hypotheses=hypotheses)


__all__ = [
    "Hypothesis",
    "InterpretSettings",
    "anova_paragraph",
    "baron_kenny_paragraph",
    "chi_square_paragraph",
    "correlation_paragraph",
    "descriptives_paragraph",
    "efa_paragraph",
    "hypothesis_paragraph",
    "hypothesis_verdicts",
    "independent_t_paragraph",
    "moderated_regression_paragraph",
    "paired_t_paragraph",
    "process_mediation_paragraph",
    "process_moderated_mediation_paragraph",
    "process_moderation_paragraph",
    "process_paragraph",
    "regression_paragraph",
    "reliability_paragraph",
    "separate_estimation_note",
]
