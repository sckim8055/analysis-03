"""분석 종류 → 논문 표 명세 목록 (T-16b 서버가 쓰는 덧붙인 도우미, 통계 계산 없음).

``table_specs(analysis_type, result)`` 는 runner 결과(분석 종류는 repro 요청의 ``type``)에 맞는
TableSpec 목록을 돌려준다. 부분으로 나뉜 결과(표 id 앞 ``p<i>_``)는 부분마다 기본 명세를 만들고
표 id 에 접두어를 붙인다 (그래서 렌더링한 칸의 출처 주소는 결과의 실제 주소이다).

- reliability: 신뢰도 통계, 항목 총계 통계 (specs)
- descriptives: 기술통계 / correlations: 상관 아래 삼각 행렬
- regression, moderated_regression: 모형 요약, 계수
- ttest_independent: 부분마다 집단 통계, 독립표본 t 검정 / oneway: 부분마다 분산 분석
- factor: KMO 와 Bartlett 검정, 설명된 총분산, (회전된) 성분 행렬 — 행 순서는 결과의
  sort_order 표(/FORMAT SORT)의 position 값 순서 (이 모듈의 새 명세)
- process: 식마다 모형 요약과 계수, 상호작용, 총효과·직접효과, 간접효과와 부트스트랩 신뢰구간,
  조절된 매개지수 (이 모듈의 새 명세; 행 이름표는 결과의 행 키 그대로)
- frequencies: 부분(변수)마다 조사대상자의 일반적 특성 (빈도, 비율 % 소수 둘째 자리)
- examine: 부분마다 왜도·첨도, 정규성 검정 (K-S, Shapiro–Wilk)
- ttest_paired: 부분(쌍)마다 대응표본 통계, 대응표본 t 검정
- crosstabs: 부분(행×열 변수)마다 교차표 (빈도·기대빈도·행 %), 카이제곱 검정, 기대빈도, 대칭적 측도
- harman: Harman 단일요인 검정 / baron_kenny: 단계별 계수, 단계별 모형 요약, Sobel 검정
  (이 여섯 종류의 명세는 reporting.specs_extra, T-38)
표시 순서: statcore 의 정규 직렬화(저장된 결과)는 셀을 (행, 열) 순으로 정렬하므로 엔진이 낸 행 순서
(상관 행렬의 변수 순서, PROCESS 의 항 순서, 조절변수 값 행 -1SD·평균·+1SD 등)를 잃는다. 기본 명세는
행을 처음 나온 순서로 쓰므로, 저장하기 전 결과에서 ``display_order(result)`` 로 표·행·열 순서를 따로
기록하고 렌더링 전에 ``apply_display_order(result, order)`` 로 되돌린다 (값은 건드리지 않음).

오류 결과는 명세를 만들 수 있는 종류면 그 명세(렌더링하면 오류 각주만 나옴)를, 표 구조를 읽어야
하는 새 명세(factor, process)는 오류 각주용 빈 명세 하나를 돌려준다.
"""

from __future__ import annotations

import re
from dataclasses import replace

from reporting import specs, specs_extra
from reporting.table import ColumnSpec, RowSpec, TableSpec, cell_value, table_rows

SPEC_TYPES = frozenset(
    {"reliability", "descriptives", "correlations", "regression", "moderated_regression",
     "ttest_independent", "oneway", "factor", "process",
     "frequencies", "examine", "ttest_paired", "crosstabs", "harman", "baron_kenny"}
)
_PART_RE = re.compile(r"p(\d+)_")


def _ok(result: dict) -> bool:
    return result.get("status") == "ok"


def _table_ids(result: dict) -> list[str]:
    return [t.get("id") for t in result.get("tables", [])]


def _has(result: dict, table_id: str) -> bool:
    return table_id in _table_ids(result)


def _part_prefixes(result: dict) -> list[str]:
    seen: dict[int, None] = {}
    for tid in _table_ids(result):
        m = _PART_RE.match(tid or "")
        if m:
            seen.setdefault(int(m.group(1)), None)
    return [f"p{i}_" for i in sorted(seen)]


def _part_view(result: dict, prefix: str) -> dict:
    tables = [{**t, "id": t["id"][len(prefix):]} for t in result.get("tables", []) if t["id"].startswith(prefix)]
    return {**result, "tables": tables}


def _part_label(result: dict, prefix: str) -> str:
    """부분의 이름표: options.parts 의 label 값들 (예: ``xa, region``). 없으면 ``p1`` 처럼 접두어."""
    index = int(prefix[1:-1])
    for part in result.get("options", {}).get("parts") or []:
        if isinstance(part, dict) and part.get("part") == index and isinstance(part.get("label"), dict):
            return ", ".join(str(v) for v in part["label"].values())
    return prefix[:-1]


def _per_part(result: dict, builders) -> list[TableSpec]:
    out: list[TableSpec] = []
    if not _ok(result):
        return [b(result) for b in builders]
    for prefix in _part_prefixes(result):
        view = _part_view(result, prefix)
        label = _part_label(result, prefix)
        for b in builders:
            spec = b(view)
            out.append(replace(spec, table_id=prefix + spec.table_id, title=f"{spec.title} ({label})"))
    return out


def _part_info(result: dict, prefix: str) -> tuple[dict, dict]:
    """부분의 (options, label) — options.parts 에서."""
    index = int(prefix[1:-1])
    for part in result.get("options", {}).get("parts") or []:
        if isinstance(part, dict) and part.get("part") == index:
            return dict(part.get("options") or {}), dict(part.get("label") or {})
    return {}, {}


def _per_part_with_options(result: dict, builders, title_label: bool = True) -> list[TableSpec]:
    """부분마다 명세 (builder(view, part_options[, label])). 표 id 에 접두어를 붙인다."""
    out: list[TableSpec] = []
    if not _ok(result):
        return [b(result) for b, _ in builders]
    for prefix in _part_prefixes(result):
        view = _part_view(result, prefix)
        opts, label = _part_info(result, prefix)
        for b, wants_label in builders:
            spec = b(view, opts, label) if wants_label else b(view, opts)
            title = f"{spec.title} ({_part_label(result, prefix)})" if title_label else spec.title
            out.append(replace(spec, table_id=prefix + spec.table_id, title=title))
    return out


def _error_spec(title: str) -> TableSpec:
    return TableSpec(title=title, table_id="", label_headers=("",), columns=(), rows=())


# ---------------------------------------------------------------------------
# 탐색적 요인분석 (statcore.factor.efa)
# ---------------------------------------------------------------------------


def factor_kmo_spec(result: dict) -> TableSpec:
    return TableSpec(
        title="KMO 와 Bartlett 의 검정",
        table_id="kmo_bartlett",
        label_headers=("",),
        columns=(
            ColumnSpec("KMO", "kmo"),
            ColumnSpec("χ²", "chi_square"),
            ColumnSpec("자유도", "df"),
            ColumnSpec("p", "p"),
        ),
        rows=(RowSpec(("kmo",), ("표본 적합도 (KMO)",)), RowSpec(("bartlett",), ("Bartlett 의 구형성 검정",))),
    )


def _has_col(result: dict, table_id: str, col: str) -> bool:
    return any(t["id"] == table_id and any(c["col"] == col for c in t["cells"]) for t in result.get("tables", []))


def factor_variance_spec(result: dict) -> TableSpec:
    """설명된 총분산 (T-41: SPSS 처럼 초기 고유값, 추출 제곱합 적재값, 회전 제곱합 적재값 — 결과에 있는 묶음 모두)."""
    cols = [
        ColumnSpec("초기 고유값 합계", "initial_total"),
        ColumnSpec("초기 분산 %", "initial_percent"),
        ColumnSpec("초기 누적 %", "initial_cumulative_percent"),
    ]
    if _has_col(result, "total_variance", "extraction_total"):
        cols += [ColumnSpec("추출 제곱합 합계", "extraction_total"),
                 ColumnSpec("추출 분산 %", "extraction_percent"),
                 ColumnSpec("추출 누적 %", "extraction_cumulative_percent")]
    if _has(result, "rotated_component_matrix") and _has_col(result, "total_variance", "rotation_total"):
        cols += [ColumnSpec("회전 제곱합 합계", "rotation_total"),
                 ColumnSpec("회전 분산 %", "rotation_percent"),
                 ColumnSpec("회전 누적 %", "rotation_cumulative_percent")]
    return TableSpec(
        title="설명된 총분산",
        table_id="total_variance",
        label_headers=("성분",),
        columns=tuple(cols),
        explain_nulls=False,
    )


def factor_communalities_spec(result: dict) -> TableSpec:
    """T-41: 공통성 (초기·추출; SPSS 순서 = 결과의 문항 순서)."""
    rows = table_rows(result, "communalities")
    return TableSpec(
        title="공통성",
        table_id="communalities",
        label_headers=("문항",),
        columns=(ColumnSpec("초기", "initial"), ColumnSpec("추출", "extraction")),
        rows=tuple(RowSpec(r, r) for r in rows),
    )


def factor_loadings_spec(result: dict) -> TableSpec:
    """(회전된) 성분 행렬. 행 순서는 sort_order/[문항]/position (결과가 정한 SPSS /FORMAT SORT 순서)."""
    table_id = "rotated_component_matrix" if _has(result, "rotated_component_matrix") else "component_matrix"
    rows = table_rows(result, table_id)
    if _has(result, "sort_order"):
        rows = sorted(rows, key=lambda r: cell_value(result, "sort_order", r, "position"))
    cols: list[str] = []
    for table in result["tables"]:
        if table["id"] == table_id:
            for c in table["cells"]:
                if c["col"] not in cols:
                    cols.append(c["col"])
    return TableSpec(
        title="회전된 성분 행렬" if table_id.startswith("rotated") else "성분 행렬",
        table_id=table_id,
        label_headers=("문항",),
        columns=tuple(ColumnSpec(f"성분 {c}", c) for c in cols),
        rows=tuple(RowSpec(r, r) for r in rows),
    )


def factor_specs(result: dict) -> list[TableSpec]:
    if not _ok(result):
        return [_error_spec("탐색적 요인분석")]
    out = [factor_kmo_spec(result)]
    if _has(result, "communalities"):
        out.append(factor_communalities_spec(result))
    return out + [factor_variance_spec(result), factor_loadings_spec(result)]


# ---------------------------------------------------------------------------
# PROCESS (statcore.process.process_model)
# ---------------------------------------------------------------------------

_COEF_COLUMNS = (
    ColumnSpec("B", "coeff"),
    ColumnSpec("표준오차", "se"),
    ColumnSpec("t", "t", star=True),
    ColumnSpec("p", "p"),
    ColumnSpec("LLCI", "llci"),
    ColumnSpec("ULCI", "ulci"),
)
_EFFECT_COLUMNS = (
    ColumnSpec("효과", "effect"),
    ColumnSpec("표준오차", "se"),
    ColumnSpec("t", "t", star=True),
    ColumnSpec("p", "p"),
    ColumnSpec("LLCI", "llci"),
    ColumnSpec("ULCI", "ulci"),
)
_EFFECT_LABELS = {"total": "총효과", "direct": "직접효과"}


def _outcome(result: dict, eq: str) -> str:
    opts = result.get("options", {})
    if eq == "y":
        return str(opts.get("y"))
    m = list(opts.get("m") or [])
    k = int(eq[1:]) - 1 if eq[1:].isdigit() else -1
    return str(m[k]) if 0 <= k < len(m) else eq


def _rows_spec(result: dict, table_id: str, labels=None) -> tuple[tuple[RowSpec, ...], tuple[str, ...]]:
    rows = table_rows(result, table_id)
    width = max((len(r) for r in rows), default=1)
    headers = ("",) * width
    out = []
    for r in rows:
        if len(r) != width:
            raise ValueError(f"표 {table_id!r}: 행 키 길이가 서로 다름")
        lab = tuple(labels.get(r[0], r[0]) if (labels and i == 0) else x for i, x in enumerate(r))
        out.append(RowSpec(r, lab))
    return tuple(out), headers


def _cols_present(result: dict, table_id: str, columns) -> tuple[ColumnSpec, ...]:
    present = set()
    for table in result["tables"]:
        if table["id"] == table_id:
            present = {c["col"] for c in table["cells"]}
    return tuple(c for c in columns if c.col in present)


def process_specs(result: dict) -> list[TableSpec]:
    if not _ok(result):
        return [_error_spec("PROCESS")]
    out: list[TableSpec] = []
    ids = _table_ids(result)
    eqs = [tid[3:-len("_coefficients")] for tid in ids if tid.startswith("eq_") and tid.endswith("_coefficients")]
    for eq in eqs:
        outcome = _outcome(result, eq)
        summary = f"eq_{eq}_summary"
        if summary in ids:
            out.append(TableSpec(
                title=f"모형 요약 (결과변수: {outcome})",
                table_id=summary,
                label_headers=("",),
                columns=_cols_present(result, summary, (
                    ColumnSpec("R²", "r2", drop_leading_zero=True),
                    ColumnSpec("F", "f", star=True),
                    ColumnSpec("df1", "df1"),
                    ColumnSpec("df2", "df2"),
                    ColumnSpec("p", "p"),
                )),
                rows=(RowSpec(("model",), ("모형",)),),
            ))
        coef = f"eq_{eq}_coefficients"
        rows, headers = _rows_spec(result, coef, {"constant": "(상수)"})
        out.append(TableSpec(title=f"계수 (결과변수: {outcome})", table_id=coef, label_headers=("변수",),
                             columns=_cols_present(result, coef, _COEF_COLUMNS), rows=rows))
        inter = f"eq_{eq}_interactions"
        if inter in ids:
            rows, headers = _rows_spec(result, inter)
            out.append(TableSpec(
                title=f"상호작용에 따른 R² 변화 (결과변수: {outcome})", table_id=inter, label_headers=("상호작용",),
                columns=_cols_present(result, inter, (
                    ColumnSpec("ΔR²", "r2_change", drop_leading_zero=True),
                    ColumnSpec("F", "f", star=True),
                    ColumnSpec("df1", "df1"),
                    ColumnSpec("df2", "df2"),
                    ColumnSpec("p", "p"),
                )),
                rows=rows,
            ))
    if "effects" in ids:
        rows, _ = _rows_spec(result, "effects", _EFFECT_LABELS)
        out.append(TableSpec(title="총효과와 직접효과", table_id="effects", label_headers=("효과",),
                             columns=_cols_present(result, "effects", _EFFECT_COLUMNS), rows=rows))
    for table_id, title, columns in (
        ("indirect", "간접효과", (ColumnSpec("효과", "effect"), ColumnSpec("조절변수 값", "w_value"))),
        ("indirect_boot", "간접효과의 부트스트랩 신뢰구간",
         (ColumnSpec("Boot SE", "boot_se"), ColumnSpec("BootLLCI", "boot_llci"), ColumnSpec("BootULCI", "boot_ulci"))),
        ("index_modmed", "조절된 매개지수", (ColumnSpec("지수", "index"),)),
        ("index_modmed_boot", "조절된 매개지수의 부트스트랩 신뢰구간",
         (ColumnSpec("Boot SE", "boot_se"), ColumnSpec("BootLLCI", "boot_llci"), ColumnSpec("BootULCI", "boot_ulci"))),
    ):
        if table_id in ids:
            rows, headers = _rows_spec(result, table_id)
            out.append(TableSpec(title=title, table_id=table_id, label_headers=headers,
                                 columns=_cols_present(result, table_id, columns), rows=rows))
    return out


# ---------------------------------------------------------------------------
# 표시 순서
# ---------------------------------------------------------------------------

DISPLAY_ORDER_FORMAT = "reporting.display_order.v1"


def display_order(result: dict) -> dict:
    """결과의 표 순서, 표마다 행·열이 처음 나온 순서 (JSON 으로 직렬화할 수 있는 dict)."""
    tables = {}
    for t in result.get("tables", []):
        rows: dict[tuple, None] = {}
        cols: dict[str, None] = {}
        for c in t.get("cells", []):
            rows.setdefault(tuple(c["row"]), None)
            cols.setdefault(c["col"], None)
        tables[t["id"]] = {"rows": [list(r) for r in rows], "cols": list(cols)}
    return {"format": DISPLAY_ORDER_FORMAT, "table_ids": [t["id"] for t in result.get("tables", [])],
            "tables": tables}


def apply_display_order(result: dict, order: dict | None) -> dict:
    """display_order 로 기록한 순서로 표와 셀을 다시 늘어놓은 사본 (기록에 없는 것은 원래 순서로 뒤에)."""
    if not order or order.get("format") != DISPLAY_ORDER_FORMAT:
        return result
    big = 1 << 30
    table_rank = {tid: i for i, tid in enumerate(order.get("table_ids", []))}
    tables = []
    for pos, t in enumerate(result.get("tables", [])):
        spec = order.get("tables", {}).get(t["id"], {})
        row_rank = {tuple(r): i for i, r in enumerate(spec.get("rows", []))}
        col_rank = {c: i for i, c in enumerate(spec.get("cols", []))}
        cells = sorted(enumerate(t.get("cells", [])),
                       key=lambda ic: (row_rank.get(tuple(ic[1]["row"]), big), col_rank.get(ic[1]["col"], big), ic[0]))
        tables.append((table_rank.get(t["id"], big), pos, {**t, "cells": [c for _i, c in cells]}))
    tables.sort(key=lambda x: (x[0], x[1]))
    return {**result, "tables": [t for _r, _p, t in tables]}


# ---------------------------------------------------------------------------
# 목록
# ---------------------------------------------------------------------------


def table_specs(analysis_type: str, result: dict, *, harman_threshold: float | None = None) -> list[TableSpec]:
    """분석 종류의 표 명세 목록 (명세가 없는 종류는 빈 목록). harman_threshold: T-41 Harman 판정 기준 (설정)."""
    if analysis_type == "reliability":
        return [specs.reliability_spec(result), specs.item_total_spec(result)]
    if analysis_type == "descriptives":
        return [specs.descriptives_spec(result)]
    if analysis_type == "correlations":
        return [specs.correlation_spec(result)]
    if analysis_type in ("regression", "moderated_regression"):
        return [specs.regression_model_summary_spec(result), specs.regression_coefficients_spec(result)]
    if analysis_type == "ttest_independent":
        return _per_part(result, (specs.independent_t_group_spec, specs.independent_t_spec))
    if analysis_type == "oneway":
        return _per_part(result, (specs.oneway_anova_spec,))
    if analysis_type == "factor":
        return factor_specs(result)
    if analysis_type == "process":
        return process_specs(result)
    if analysis_type == "frequencies":
        return _per_part_with_options(result, ((specs_extra.frequencies_spec, False),), title_label=False)
    if analysis_type == "examine":
        return _per_part_with_options(result, ((specs_extra.examine_shape_spec, False),
                                               (specs_extra.examine_normality_spec, False)))
    if analysis_type == "ttest_paired":
        return _per_part_with_options(result, ((specs_extra.paired_statistics_spec, True),
                                               (specs_extra.paired_test_spec, True)), title_label=False)
    if analysis_type == "crosstabs":
        return _per_part_with_options(result, ((specs_extra.crosstab_spec, True), (specs_extra.chi_square_spec, True),
                                               (specs_extra.expected_count_spec, True),
                                               (specs_extra.symmetric_measures_spec, True)))
    if analysis_type == "harman":
        return [specs_extra.harman_spec(result, harman_threshold)]
    if analysis_type == "baron_kenny":
        return [specs_extra.baron_kenny_steps_spec(result), specs_extra.baron_kenny_summary_spec(result),
                specs_extra.sobel_spec(result)]
    return []
