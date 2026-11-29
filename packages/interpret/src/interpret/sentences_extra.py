"""T-38 에서 덧붙인 해석 문단: 빈도, 탐색(정규성), Harman 단일요인 (문장 틀은 interpret.templates).

Baron–Kenny 문단은 sentences.baron_kenny_paragraph 를 쓴다 (runner 의 baron_kenny 결과를 단계 회귀 보기와
Sobel 보기로 나눠 넘기는 것은 interpret.catalog).
"""

from __future__ import annotations

from interpret import templates as T
from interpret.cells import is_ok, read, rows
from interpret.display import const_piece, setting_piece
from interpret.paragraph import Paragraph, Piece, fill, join
from interpret.sentences import _all_ok, _Ctx, _error_sentence, _harman_piece, _missing_sentence, _sentences
from interpret.verdict import DirectEvidence


def frequencies_paragraph(result: dict, *, variable: str, labels=None, settings=None,
                          intro: bool = True) -> Paragraph:
    """빈도 (statcore.descriptives.frequencies): 범주마다 빈도(명)와 비율(%)."""
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence(f"{ctx.label(variable)}의 빈도분석", result).paragraph()
    items = []
    for (code,) in rows(result, "frequencies"):
        if code == "total":
            continue
        n = read(result, "frequencies", [code], "count")
        pct = read(result, "frequencies", [code], "percent")
        if _all_ok(n, pct):
            items.append(fill(T.FREQ_CATEGORY, label=ctx.value_label(variable, code, f"frequencies/{code}/count"),
                              n=ctx.v(n), pct=ctx.v(pct)))
    pieces = [fill(T.FREQ_INTRO)] if intro else []
    if items:
        pieces.append(fill(T.FREQ_VAR, var=ctx.label(variable), list=join(items, ", ")))
    return _sentences(pieces).paragraph()


def _test_piece(ctx: _Ctx, result: dict, row, name: str, stat_col: str, df_col: str, p_col: str) -> Piece:
    stat = read(result, "normality", row, stat_col)
    df = read(result, "normality", row, df_col)
    p = read(result, "normality", row, p_col)
    verdict = ctx.judge(name, "direct", DirectEvidence(stat, p))
    if not _all_ok(stat, df, p):
        return _missing_sentence(ctx, f"{name} 검정", verdict)
    stats = join([Piece("통계량") + "(" + ctx.v(df) + ") = " + ctx.v(stat), ctx.p(p)], ", ")
    tpl = T.EXAMINE_TEST_SIG if verdict.significant else T.EXAMINE_TEST_NS
    return fill(tpl, test=name, stats=stats).stating(verdict)


def examine_paragraph(result: dict, *, variable: str, labels=None, settings=None) -> Paragraph:
    """탐색 (statcore.normality.explore): 왜도·첨도와 기준(설정 skew_limit, kurt_limit), K-S, Shapiro–Wilk."""
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence(f"{ctx.label(variable)}의 정규성 검정", result).paragraph()
    keys = rows(result, "normality")
    row = list(keys[0]) if keys else [variable]
    var = ctx.label(variable)
    pieces = [fill(T.EXAMINE_INTRO, var=var)]
    skew = read(result, "descriptives", row, "skewness")
    kurt = read(result, "descriptives", row, "kurtosis")
    if _all_ok(skew, kurt):
        sl, kl = ctx.s.skew_limit, ctx.s.kurt_limit
        lims = {"skew_lim": setting_piece("skew_limit", sl), "kurt_lim": setting_piece("kurt_limit", kl)}
        pieces.append(fill(T.EXAMINE_SHAPE, var=var, skew=ctx.v(skew), kurt=ctx.v(kurt)))
        over = abs(skew.value) > sl or abs(kurt.value) > kl
        pieces.append(fill(T.EXAMINE_SHAPE_VIOLATE if over else T.EXAMINE_SHAPE_OK, **lims))
    else:
        pieces.append(fill(T.NORM_MISSING, vars=var))
    pieces.append(_test_piece(ctx, result, row, "Kolmogorov-Smirnov", "ks_statistic", "ks_df", "ks_p"))
    lower = read(result, "normality", row, "ks_p_lower_bound")
    if lower.ok and lower.value == 1:
        pieces.append(fill(T.EXAMINE_KS_LOWER).using(lower))
    pieces.append(_test_piece(ctx, result, row, "Shapiro-Wilk", "sw_statistic", "sw_df", "sw_p"))
    return _sentences(pieces).paragraph()


def harman_paragraph(result: dict, labels=None, settings=None) -> Paragraph:
    """Harman 단일요인 검정 (statcore.factor.harman_single_factor): 첫 요인 분산 % 와 기준, 고유값."""
    ctx = _Ctx(labels, settings)
    if not is_ok(result):
        return _error_sentence("Harman의 단일요인 검정", result).paragraph()
    pieces = [_harman_piece(ctx, result)]
    eig = read(result, "harman", ["first_factor"], "eigenvalue")
    k = read(result, "harman", ["first_factor"], "n_eigenvalue_above_1")
    if _all_ok(eig, k):
        pieces.append(fill(T.HARMAN_EIGEN, eig=ctx.v(eig), one=const_piece("1"), k=ctx.v(k)))
    if not pieces[0].text:
        pieces[0] = fill(T.VALUE_MISSING, what="Harman의 단일요인 검정")
    return _sentences(pieces).paragraph()


__all__ = ["examine_paragraph", "frequencies_paragraph", "harman_paragraph"]
