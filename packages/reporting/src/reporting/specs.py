"""main 에 있는 분석의 기본 표 명세.

명세 함수는 결과 dict 의 구조(행 키, 변수 이름, choice 표의 선택값)만 읽어 TableSpec 을 만든다.
값을 계산하지 않는다. 오류 결과를 넘겨도 명세를 만들 수 있고, render 는 그때 오류 각주만 낸다.

정수부 0 생략(drop_leading_zero)은 크기가 1 을 넘을 수 없는 값의 열에만 지정한다:
상관계수 r, 수정된 항목-전체 상관, R², ΔR², 공차. (Cronbach 알파, 수정된 R², β 는 크기가
1 을 넘을 수 있으므로 지정하지 않는다.)
"""

from __future__ import annotations

from reporting.table import ColumnSpec, RowSpec, TableSpec, cell_value, table_rows

CONSTANT = "(constant)"  # statcore.regression.CONSTANT 와 같은 문자열 (statcore 를 import 하지 않음)


def _ok(result: dict) -> bool:
    return result.get("status") == "ok"


def _rows_or_empty(result: dict, table_id: str) -> list[tuple[str, ...]]:
    return table_rows(result, table_id) if _ok(result) else []


# ---------------------------------------------------------------------------
# 기술통계
# ---------------------------------------------------------------------------


def descriptives_spec(result: dict) -> TableSpec:
    """기술통계 (statcore.descriptives.descriptives)."""
    rows = tuple(RowSpec(key, key) for key in _rows_or_empty(result, "descriptives"))
    return TableSpec(
        title="기술통계",
        table_id="descriptives",
        label_headers=("변수",),
        columns=(
            ColumnSpec("N", "n"),
            ColumnSpec("최솟값", "min"),
            ColumnSpec("최댓값", "max"),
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


# ---------------------------------------------------------------------------
# 상관 (아래 삼각 행렬)
# ---------------------------------------------------------------------------


def correlation_spec(result: dict) -> TableSpec:
    """Pearson 상관 아래 삼각 행렬 (statcore.descriptives.correlations).

    행 i, 열 j: j < i 이면 r (정수부 0 생략, 별표), j == i 이면 ``1`` (r = 1 을 소수 0자리로),
    j > i 이면 빈 칸. 행 이름표는 ``1. 변수``, 열 머리글은 번호.
    """
    names: list[str] = []
    for key in _rows_or_empty(result, "correlations"):
        if key[0] not in names:
            names.append(key[0])
    columns = tuple(
        ColumnSpec(str(j), "r", drop_leading_zero=True, star=True, row_suffix=(b,))
        for j, b in enumerate(names, start=1)
    )
    rows = tuple(
        RowSpec(
            key=(a,),
            labels=(f"{i + 1}. {a}",),
            blank=frozenset(range(i + 1, len(names))),
            decimals={i: 0},
        )
        for i, a in enumerate(names)
    )
    return TableSpec(
        title="상관",
        table_id="correlations",
        label_headers=("변수",),
        columns=columns,
        rows=rows,
    )


# ---------------------------------------------------------------------------
# 신뢰도
# ---------------------------------------------------------------------------


def reliability_spec(result: dict) -> TableSpec:
    """신뢰도 통계 (Cronbach 알파, 문항 수) (statcore.reliability.cronbach_alpha)."""
    return TableSpec(
        title="신뢰도 통계",
        table_id="reliability",
        label_headers=("척도",),
        columns=(ColumnSpec("Cronbach 알파", "alpha"), ColumnSpec("문항 수", "n_items")),
        rows=(RowSpec(("scale",), ("척도",)),) if _ok(result) else (),
    )


def item_total_spec(result: dict) -> TableSpec:
    """항목 총계 통계 (statcore.reliability.cronbach_alpha)."""
    rows = tuple(RowSpec(key, key) for key in _rows_or_empty(result, "item_total"))
    return TableSpec(
        title="항목 총계 통계",
        table_id="item_total",
        label_headers=("문항",),
        columns=(
            ColumnSpec("항목 삭제 시 척도 평균", "scale_mean_if_deleted"),
            ColumnSpec("항목 삭제 시 척도 분산", "scale_variance_if_deleted"),
            ColumnSpec("수정된 항목-전체 상관", "corrected_item_total_r", drop_leading_zero=True),
            ColumnSpec("항목 삭제 시 Cronbach 알파", "alpha_if_deleted"),
        ),
        rows=rows,
        explain_nulls=True,
    )


# ---------------------------------------------------------------------------
# 위계적 회귀
# ---------------------------------------------------------------------------


def _term_label(term: str) -> str:
    return "(상수)" if term == CONSTANT else term


def regression_coefficients_spec(result: dict) -> TableSpec:
    """위계적 회귀 계수 (모형 × 예측변수 행) (statcore.regression.hierarchical_regression).

    별표는 t 에 붙는다. star_target="beta" 이면 β 에 붙는다 (β 의 p 는 같은 행의 t 검정 p).
    """
    rows = tuple(
        RowSpec(key, (key[0], _term_label(key[1])))
        for key in _rows_or_empty(result, "coefficients")
    )
    return TableSpec(
        title="계수",
        table_id="coefficients",
        label_headers=("모형", "변수"),
        columns=(
            ColumnSpec("B", "b"),
            ColumnSpec("표준오차", "se"),
            ColumnSpec("β", "beta", beta=True, star_from="p"),
            ColumnSpec("t", "t", star=True),
            ColumnSpec("p", "p"),
            ColumnSpec("공차", "tolerance", drop_leading_zero=True),
            ColumnSpec("VIF", "vif"),
        ),
        rows=rows,
    )


def regression_model_summary_spec(result: dict) -> TableSpec:
    """위계적 회귀 모형 요약 (R², 수정된 R², ΔR², F 변화량 + 별표, df1, df2, p)."""
    rows = tuple(RowSpec(key, key) for key in _rows_or_empty(result, "model_summary"))
    return TableSpec(
        title="모형 요약",
        table_id="model_summary",
        label_headers=("모형",),
        columns=(
            ColumnSpec("R²", "r2", drop_leading_zero=True),
            ColumnSpec("수정된 R²", "adj_r2"),
            ColumnSpec("ΔR²", "r2_change", drop_leading_zero=True),
            ColumnSpec("F 변화량", "f_change", star=True),
            ColumnSpec("df1", "df1"),
            ColumnSpec("df2", "df2"),
            ColumnSpec("p", "p_f_change"),
        ),
        rows=rows,
    )


# ---------------------------------------------------------------------------
# 독립표본 t 검정
# ---------------------------------------------------------------------------

NOTE_T_EQUAL = "Levene 검정 결과(p ≥ .05)에 따라 등분산 가정 행을 표시함."
NOTE_T_WELCH = "Levene 검정 결과(p < .05)에 따라 등분산을 가정하지 않은(Welch) 행을 표시함."
NOTE_T_BOTH = "Levene 검정을 할 수 없어 두 행을 모두 표시함."

_T_ROW_LABELS = {"equal_variances": "등분산 가정", "welch": "등분산 가정 안 함 (Welch)"}


def independent_t_group_spec(result: dict) -> TableSpec:
    """독립표본 t 검정의 집단 통계 (statcore.group_tests.independent_t)."""
    rows = tuple(RowSpec(key, key) for key in _rows_or_empty(result, "group_statistics"))
    return TableSpec(
        title="집단 통계",
        table_id="group_statistics",
        label_headers=("집단",),
        columns=(
            ColumnSpec("N", "n"),
            ColumnSpec("평균", "mean"),
            ColumnSpec("표준편차", "sd"),
            ColumnSpec("평균의 표준오차", "se"),
        ),
        rows=rows,
    )


def independent_t_spec(result: dict) -> TableSpec:
    """독립표본 t 검정. 기본 행은 결과의 choice 표(use_welch)가 정한 행 하나.

    use_welch 가 null (Levene 검정 불가) 이면 두 행을 모두 보이고 그렇다는 각주를 붙인다.
    """
    rows: tuple[RowSpec, ...] = ()
    notes: tuple[str, ...] = ()
    if _ok(result):
        use_welch = cell_value(result, "choice", ["default"], "use_welch")
        if use_welch is None:
            chosen = ["equal_variances", "welch"]
            notes = (NOTE_T_BOTH,)
        elif use_welch == 1:
            chosen = ["welch"]
            notes = (NOTE_T_WELCH,)
        elif use_welch == 0:
            chosen = ["equal_variances"]
            notes = (NOTE_T_EQUAL,)
        else:
            raise ValueError(f"choice/default/use_welch: 0, 1, null 이 아님 ({use_welch!r})")
        rows = tuple(RowSpec((r,), (_T_ROW_LABELS[r],)) for r in chosen)
    return TableSpec(
        title="독립표본 t 검정",
        table_id="t_test",
        label_headers=("",),
        columns=(
            ColumnSpec("t", "t", star=True),
            ColumnSpec("자유도", "df"),
            ColumnSpec("p", "p"),
            ColumnSpec("평균 차이", "mean_difference"),
            ColumnSpec("차이의 표준오차", "se_difference"),
            ColumnSpec("95% 신뢰구간 하한", "ci_low"),
            ColumnSpec("95% 신뢰구간 상한", "ci_high"),
        ),
        rows=rows,
        notes=notes,
    )


# ---------------------------------------------------------------------------
# 일원분산분석
# ---------------------------------------------------------------------------

_ANOVA_ROW_LABELS = {"between": "집단 간", "within": "집단 내", "total": "전체"}


def oneway_anova_spec(result: dict) -> TableSpec:
    """일원분산분석 요약표 (statcore.group_tests.oneway_anova): 제곱합, 자유도, 평균제곱, F(별표), p."""
    rows = tuple(
        RowSpec(key, (_ANOVA_ROW_LABELS[key[0]],)) for key in _rows_or_empty(result, "anova")
    )
    return TableSpec(
        title="분산 분석",
        table_id="anova",
        label_headers=("",),
        columns=(
            ColumnSpec("제곱합", "ss"),
            ColumnSpec("자유도", "df"),
            ColumnSpec("평균제곱", "ms"),
            ColumnSpec("F", "f", star=True),
            ColumnSpec("p", "p"),
        ),
        rows=rows,
    )
