"""T-38 에서 덧붙인 논문 표 명세: 빈도(조사대상자 일반적 특성), 탐색(정규성), 대응표본 t, 교차분석,
Harman 단일요인, Baron–Kenny (3단계 표 + Sobel).

명세 함수는 결과 dict 의 구조(행 키, options 의 변수 이름, 판정 셀처럼 표를 고르는 값)만 읽는다.
부분으로 나뉜 결과(runner 의 ``p<i>_`` 표)는 reporting.catalog 가 부분마다 접두어를 뗀 보기와 그 부분의
options(``options.parts[i].options`` 와 label) 를 넘긴다.

정수부 0 생략은 크기가 1 을 넘을 수 없는 값에만 (R², φ·Cramér V 는 지정, 상관이 아닌 통계량은 지정하지 않음).
"""

from __future__ import annotations

from reporting import numfmt
from reporting.table import ColumnSpec, RowSpec, TableSpec, cell_value, table_rows

CONSTANT = "(constant)"  # statcore.regression.CONSTANT 와 같은 문자열

NOTE_KS_LOWER = "Lilliefors 유의확률 보정. p = .200 은 참 유의확률의 하한값임."
NOTE_FREQ_PERCENT = "비율(%)은 소수 둘째 자리까지 표시함."
NOTE_EXPECTED = "기대빈도는 각 칸의 기대 빈도이며, 기대빈도 5 미만 셀의 수와 비율은 아래 표에 있음."
NOTE_HARMAN_BELOW = "첫 번째 요인이 설명하는 분산이 기준보다 작아 공통방법편의의 우려가 낮음."
NOTE_HARMAN_ABOVE = "첫 번째 요인이 설명하는 분산이 기준 이상이어서 공통방법편의의 가능성을 배제할 수 없음."
NOTE_BK = {2: "단계별 판정: 완전매개", 1: "단계별 판정: 부분매개", 0: "단계별 판정: 매개효과 없음"}
NOTE_SOBEL = "Sobel 검정의 p 는 표준정규분포에 따른 양측 확률임."

_FREQ_TOTAL = "전체"
_BK_STEP = {"1": "1단계 (X → M)", "2": "2단계 (X → Y)", "3": "3단계 (X, M → Y)"}


def _ok(result: dict) -> bool:
    return result.get("status") == "ok"


def _rows(result: dict, table_id: str) -> list[tuple[str, ...]]:
    return table_rows(result, table_id) if _ok(result) else []


def _has(result: dict, table_id: str) -> bool:
    return any(t.get("id") == table_id for t in result.get("tables", []))


def _cols(result: dict, table_id: str) -> list[str]:
    seen: dict[str, None] = {}
    for t in result.get("tables", []):
        if t.get("id") == table_id:
            for c in t["cells"]:
                seen.setdefault(c["col"], None)
    return list(seen)


def _error(title: str) -> TableSpec:
    return TableSpec(title=title, table_id="", label_headers=("",), columns=(), rows=())


# ---------------------------------------------------------------------------
# 빈도 (조사대상자의 일반적 특성, 계획서 7.1 표 4-1: 범주, 빈도(N), 비율(%) 소수 둘째 자리)
# ---------------------------------------------------------------------------


def frequencies_spec(result: dict, part_options: dict | None = None) -> TableSpec:
    var = (part_options or {}).get("variable") or result.get("options", {}).get("variable") or ""
    if not _ok(result):
        return _error(f"{var} 빈도")
    rows = tuple(RowSpec(k, (var, _FREQ_TOTAL if k[0] == "total" else k[0])) for k in _rows(result, "frequencies"))
    return TableSpec(
        title=f"조사대상자의 일반적 특성 ({var})",
        table_id="frequencies",
        label_headers=("변수", "범주"),
        columns=(ColumnSpec("빈도(N)", "count"), ColumnSpec("비율(%)", "percent", decimals=2)),
        rows=rows,
        notes=(NOTE_FREQ_PERCENT,),
    )


# ---------------------------------------------------------------------------
# 탐색 (정규성: 왜도·첨도, K-S, Shapiro–Wilk)
# ---------------------------------------------------------------------------


def _labelled(rows):
    width = max((len(r) for r in rows), default=1)
    return tuple(RowSpec(r, tuple(r) + ("",) * (width - len(r))) for r in rows), ("변수",) + ("집단",) * (width - 1)


def examine_shape_spec(result: dict, part_options: dict | None = None) -> TableSpec:
    if not _ok(result):
        return _error("왜도와 첨도")
    rows, headers = _labelled(_rows(result, "descriptives"))
    return TableSpec(
        title="왜도와 첨도",
        table_id="descriptives",
        label_headers=headers,
        columns=(
            ColumnSpec("N", "n"),
            ColumnSpec("평균", "mean"),
            ColumnSpec("표준편차", "sd"),
            ColumnSpec("왜도", "skewness"),
            ColumnSpec("왜도 표준오차", "skewness_se"),
            ColumnSpec("첨도", "kurtosis"),
            ColumnSpec("첨도 표준오차", "kurtosis_se"),
        ),
        rows=rows,
        explain_nulls=True,
    )


def examine_normality_spec(result: dict, part_options: dict | None = None) -> TableSpec:
    if not _ok(result):
        return _error("정규성 검정")
    keys = _rows(result, "normality")
    rows, headers = _labelled(keys)
    lower = any(cell_value(result, "normality", k, "ks_p_lower_bound") == 1 for k in keys
                if "ks_p_lower_bound" in _cols(result, "normality"))
    return TableSpec(
        title="정규성 검정",
        table_id="normality",
        label_headers=headers,
        columns=(
            ColumnSpec("Kolmogorov-Smirnov 통계량", "ks_statistic", star=True),
            ColumnSpec("자유도", "ks_df"),
            ColumnSpec("p", "ks_p"),
            ColumnSpec("Shapiro-Wilk 통계량", "sw_statistic", star=True),
            ColumnSpec("자유도", "sw_df"),
            ColumnSpec("p", "sw_p"),
        ),
        rows=rows,
        explain_nulls=True,
        notes=(NOTE_KS_LOWER,) if lower else (),
    )


# ---------------------------------------------------------------------------
# 대응표본 t
# ---------------------------------------------------------------------------


def _pair(part_options: dict | None, label: dict | None) -> tuple[str, str]:
    pair = (label or {}).get("pair") or (part_options or {}).get("pair") or ["a", "b"]
    return str(pair[0]), str(pair[1])


def paired_statistics_spec(result: dict, part_options: dict | None = None, label: dict | None = None) -> TableSpec:
    if not _ok(result):
        return _error("대응표본 통계")
    a, b = _pair(part_options, label)
    names = {"a": a, "b": b}
    return TableSpec(
        title=f"대응표본 통계 ({a}, {b})",
        table_id="paired_statistics",
        label_headers=("변수",),
        columns=(ColumnSpec("N", "n"), ColumnSpec("평균", "mean"), ColumnSpec("표준편차", "sd"),
                 ColumnSpec("평균의 표준오차", "se")),
        rows=tuple(RowSpec(k, (names.get(k[0], k[0]),)) for k in _rows(result, "paired_statistics")),
    )


def paired_test_spec(result: dict, part_options: dict | None = None, label: dict | None = None) -> TableSpec:
    if not _ok(result):
        return _error("대응표본 t 검정")
    a, b = _pair(part_options, label)
    return TableSpec(
        title=f"대응표본 t 검정 ({a} − {b})",
        table_id="paired_test",
        label_headers=("",),
        columns=(
            ColumnSpec("차이 평균", "mean"),
            ColumnSpec("표준편차", "sd"),
            ColumnSpec("평균의 표준오차", "se"),
            ColumnSpec("95% 신뢰구간 하한", "ci_low"),
            ColumnSpec("95% 신뢰구간 상한", "ci_high"),
            ColumnSpec("t", "t", star=True),
            ColumnSpec("자유도", "df"),
            ColumnSpec("p", "p"),
        ),
        rows=(RowSpec(("difference",), (f"{a} − {b}",)),),
    )


# ---------------------------------------------------------------------------
# 교차분석
# ---------------------------------------------------------------------------


def crosstab_spec(result: dict, part_options: dict | None = None, label: dict | None = None) -> TableSpec:
    """교차표: 행 = 행 변수의 범주 (+ 전체), 열 = 열 변수의 범주 (+ 전체) × (빈도, 기대빈도, 행 %)."""
    opts = part_options or {}
    row_var = (label or {}).get("row") or opts.get("row_variable") or ""
    col_var = (label or {}).get("column") or opts.get("col_variable") or ""
    if not _ok(result):
        return _error("교차표")
    keys = _rows(result, "crosstabulation")
    row_codes = list(dict.fromkeys(k[0] for k in keys))
    col_codes = _cols(result, "crosstabulation")
    columns = []
    for c in col_codes:
        head = "전체" if c == "total" else f"{col_var}={c}"
        columns += [
            ColumnSpec(f"{head} 빈도", c, row_suffix=("count",)),
            ColumnSpec(f"{head} 기대빈도", c, kind="other", decimals=1, row_suffix=("expected",)),
            ColumnSpec(f"{head} 행 %", c, row_suffix=("row_percent",)),
        ]
    rows = tuple(RowSpec((r,), ("전체" if r == "total" else r,)) for r in row_codes)
    return TableSpec(title=f"{row_var} × {col_var} 교차표", table_id="crosstabulation", label_headers=(row_var,),
                     columns=tuple(columns), rows=rows, notes=(NOTE_EXPECTED,))


_CHI_LABELS = {"pearson": "Pearson 카이제곱", "likelihood_ratio": "우도비", "linear_by_linear": "선형 대 선형 결합"}


def chi_square_spec(result: dict, part_options: dict | None = None, label: dict | None = None) -> TableSpec:
    if not _ok(result):
        return _error("카이제곱 검정")
    present = {k[0] for k in _rows(result, "chi_square")}
    rows = tuple(RowSpec((k,), (v,)) for k, v in _CHI_LABELS.items() if k in present)
    return TableSpec(title="카이제곱 검정", table_id="chi_square", label_headers=("",),
                     columns=(ColumnSpec("χ²", "value", star=True), ColumnSpec("자유도", "df"), ColumnSpec("p", "p")),
                     rows=rows)


def expected_count_spec(result: dict, part_options: dict | None = None, label: dict | None = None) -> TableSpec:
    if not _ok(result):
        return _error("기대빈도")
    present = {k[0] for k in _rows(result, "chi_square")}
    rows = []
    if "expected_lt_5" in present:
        rows.append(RowSpec(("expected_lt_5",), ("기대빈도 5 미만 셀",)))
    if "min_expected" in present:
        rows.append(RowSpec(("min_expected",), ("최소 기대빈도",)))
    return TableSpec(title="기대빈도", table_id="chi_square", label_headers=("",),
                     columns=(ColumnSpec("셀 수", "count"), ColumnSpec("비율(%)", "percent"),
                              ColumnSpec("값", "value", kind="other", decimals=2)),
                     rows=tuple(rows))


def symmetric_measures_spec(result: dict, part_options: dict | None = None, label: dict | None = None) -> TableSpec:
    if not _ok(result):
        return _error("대칭적 측도")
    present = {k[0] for k in _rows(result, "symmetric_measures")}
    rows = tuple(RowSpec((k,), (v,)) for k, v in (("phi", "φ"), ("cramers_v", "Cramér의 V")) if k in present)
    return TableSpec(title="대칭적 측도", table_id="symmetric_measures", label_headers=("",),
                     columns=(ColumnSpec("값", "value", drop_leading_zero=True), ColumnSpec("p", "p")), rows=rows)


# ---------------------------------------------------------------------------
# Harman 단일요인
# ---------------------------------------------------------------------------


def harman_spec(result: dict, threshold: float | None = None) -> TableSpec:
    """threshold (T-41, 프로젝트 설정의 판정 기준 %): 주면 첫 요인 분산(전체 정밀도)을 그 기준과 비교해 판정 주석을
    달고, 결과에 기록된 기준 열 대신 주석에 설정 기준을 적는다 (요청·결과는 그대로)."""
    if not _ok(result):
        return _error("Harman 단일요인 검정")
    if threshold is not None:
        pct = cell_value(result, "harman", ["first_factor"], "percent_of_variance")
        shown = numfmt.fmt_stat(threshold, 0) if float(threshold).is_integer() else numfmt.fmt_stat(threshold, 2)
        notes = ((NOTE_HARMAN_BELOW if pct < threshold else NOTE_HARMAN_ABOVE),
                 f"판정 기준: 첫 요인 분산 {shown}% 미만이면 공통방법편의 우려 낮음 (프로젝트 설정).") \
            if isinstance(pct, (int, float)) else ()
        return TableSpec(
            title="Harman 단일요인 검정",
            table_id="harman",
            label_headers=("",),
            columns=(
                ColumnSpec("첫 요인 고유값", "eigenvalue"),
                ColumnSpec("첫 요인 분산(%)", "percent_of_variance"),
                ColumnSpec("고유값 1 이상 요인 수", "n_eigenvalue_above_1"),
            ),
            rows=(RowSpec(("first_factor",), ("회전하지 않은 첫 요인",)),),
            notes=notes,
        )
    below = cell_value(result, "harman", ["first_factor"], "below_threshold")
    notes = ()
    if below == 1:
        notes = (NOTE_HARMAN_BELOW,)
    elif below == 0:
        notes = (NOTE_HARMAN_ABOVE,)
    return TableSpec(
        title="Harman 단일요인 검정",
        table_id="harman",
        label_headers=("",),
        columns=(
            ColumnSpec("첫 요인 고유값", "eigenvalue"),
            ColumnSpec("첫 요인 분산(%)", "percent_of_variance"),
            ColumnSpec("기준(%)", "threshold", kind="percent"),
            ColumnSpec("고유값 1 이상 요인 수", "n_eigenvalue_above_1"),
        ),
        rows=(RowSpec(("first_factor",), ("회전하지 않은 첫 요인",)),),
        notes=notes,
    )


# ---------------------------------------------------------------------------
# Baron–Kenny (3단계 회귀 + Sobel; runner 의 baron_kenny 결과)
# ---------------------------------------------------------------------------


def _term_label(term: str) -> str:
    return "(상수)" if term == CONSTANT else term


def baron_kenny_steps_spec(result: dict) -> TableSpec:
    """1·2·3 단계 계수 (B, SE, β, t, p). 각주: 엔진의 단계 판정 (judgment/outcome)."""
    if not _ok(result):
        return _error("Baron–Kenny 단계별 매개회귀")
    notes = ()
    if _has(result, "judgment"):
        outcome = cell_value(result, "judgment", ["judgment"], "outcome")
        if outcome in NOTE_BK:
            notes = (NOTE_BK[outcome],)
    rows = tuple(RowSpec(k, (_BK_STEP.get(k[0], k[0]), _term_label(k[1]))) for k in _rows(result, "coefficients"))
    return TableSpec(
        title="Baron–Kenny 단계별 매개회귀",
        table_id="coefficients",
        label_headers=("단계", "변수"),
        columns=(ColumnSpec("B", "b"), ColumnSpec("표준오차", "se"), ColumnSpec("β", "beta", beta=True, star_from="p"),
                 ColumnSpec("t", "t", star=True), ColumnSpec("p", "p")),
        rows=rows,
        notes=notes,
    )


def baron_kenny_summary_spec(result: dict) -> TableSpec:
    if not _ok(result):
        return _error("단계별 모형 요약")
    rows = tuple(RowSpec(k, (_BK_STEP.get(k[0], k[0]),)) for k in _rows(result, "model_summary"))
    return TableSpec(
        title="단계별 모형 요약",
        table_id="model_summary",
        label_headers=("단계",),
        columns=(ColumnSpec("R²", "r2", drop_leading_zero=True), ColumnSpec("수정된 R²", "adj_r2"),
                 ColumnSpec("F", "f", star=True), ColumnSpec("df1", "df1"), ColumnSpec("df2", "df2"),
                 ColumnSpec("p", "p")),
        rows=rows,
    )


def sobel_spec(result: dict) -> TableSpec:
    if not _ok(result) or not _has(result, "sobel"):
        return _error("Sobel 검정")
    return TableSpec(
        title="Sobel 검정",
        table_id="sobel",
        label_headers=("",),
        columns=(ColumnSpec("간접효과", "effect"), ColumnSpec("표준오차", "se"), ColumnSpec("z", "z", star=True),
                 ColumnSpec("p", "p")),
        rows=(RowSpec(("indirect",), ("간접효과 (a × b)",)),),
        notes=(NOTE_SOBEL,),
    )
