"""중립 표 모형과 렌더러 (통계 계산 없음).

- ``render(result, spec, settings)`` 는 결과 형식 v1 dict 의 셀을 표 명세(TableSpec)대로
  골라 문자열로 바꾼다. 모든 수는 셀의 전체 정밀도 값에서 numfmt 로 한 번만 반올림한다.
- 표의 각 칸은 최종 문자열과 출처 셀 주소(``<표 id>/<행>/<열>``, 행은 '.' 으로 잇는다;
  결과 형식의 decisions.basis 와 같은 형식)를 함께 갖는다. 이름표 칸과 구조상 빈 칸은 출처가 없다.
- 출력: ``to_markdown``, ``to_html`` (세 줄 표), ``to_rows`` (스프레드시트용 목록).

렌더링 규칙
- null 셀은 빈 문자열. 명세의 explain_nulls=True 이면 그 reason 을 각주로 모은다.
- 결과에 그 주소의 셀이 없으면 (예: 상수항의 β) 빈 문자열이고 각주도 없다. 다만 명세의
  열 키나 행 키가 표 어디에도 없으면 명세 오류로 ValueError 를 낸다 (조용히 비우지 않음).
- 별표는 검정통계량 열(ColumnSpec.star=True, 셀 kind 가 statistic 이어야 함)의 문자열 뒤에
  붙인다. se, CI, B 에는 붙이지 않는다. settings.star_target="beta" 이고 명세에 β 열
  (ColumnSpec.beta=True)이 있으면 그 표에서는 β 열에만 붙인다.
  별표는 같은 행의 p 셀(ColumnSpec.star_from, 없으면 셀의 p_ref)의 정확한 값에서 정한다.
- 별표가 하나라도 있으면 각주 ``*p<.05, **p<.01, ***p<.001``.
- p_mode C 에서 p 칸이 ``.000`` 으로 나오면 각주 ``.000은 p < .001을 뜻함``.
- status 가 error 인 결과는 행 없이 오류 코드 각주만 낸다 (0 으로 채운 표를 내지 않음).
- verification.level 이 verified 가 아니면 미검증 각주를 붙인다.
- T-43: 렌더링할 칸 수(행 × 열)가 ``MAX_RENDER_CELLS`` 를 넘으면 칸 문자열을 만들기 전에 렌더링하지 않고
  ``TableTooLarge`` (code ``table_too_large``) 를 던진다 (큰 표를 문자열로 만들며 메모리를 쓰지 않게).
"""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field

from reporting import numfmt
from reporting.numfmt import DisplaySettings

NOTE_STARS = "*p<.05, **p<.01, ***p<.001"
NOTE_P000 = ".000은 p < .001을 뜻함"
NOTE_UNVERIFIED = "미검증: 이 분석·옵션 조합은 SPSS 대조를 거치지 않았습니다."
NOTE_ERROR_PREFIX = "분석 오류: "
NOTE_NULL_PREFIX = "빈 칸: "

MAX_RENDER_CELLS = 20_000  # 표 하나의 칸 수 한도 (T-43; /api/v1/meta 가 알림)


class TableTooLarge(ValueError):
    """렌더링 한도를 넘는 표 (code, detail: 표 id, 칸 수, 한도)."""

    code = "table_too_large"

    def __init__(self, table_id: str, cells: int, maximum: int) -> None:
        super().__init__(f"표 {table_id!r} 의 칸 {cells}개가 렌더링 한도 {maximum}개를 넘음")
        self.detail = {"table_id": table_id, "cells": int(cells), "max": int(maximum),
                       "message": f"표 '{table_id}' 의 칸이 {cells}개라 표로 만들 수 있는 한도 {maximum}개를 넘음"}


_KINDS = frozenset(
    {"estimate", "se", "statistic", "p", "df", "ci_low", "ci_high", "n", "count", "percent", "other"}
)


# ---------------------------------------------------------------------------
# 표 모형
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Column:
    header: str


@dataclass(frozen=True)
class Cell:
    """최종 문자열과 출처 셀 주소 (이름표·구조상 빈 칸은 None).

    수를 문자열로 바꾼 칸은 내보내기(exporting)가 다시 반올림하지 않고 숫자 셀을 쓸 수 있도록
    출처의 전체 정밀도 값(value), 쓴 소수 자리(decimals), 정수부 0 생략 여부(drop_leading_zero)
    도 갖는다. 이 세 필드는 비교(==)에 쓰지 않는다 (표시 문자열과 출처만 비교).
    수가 아닌 칸(이름표, 빈 칸)은 value=None, decimals=None 이다.
    """

    text: str
    source: str | None = None
    value: float | int | None = field(default=None, compare=False)
    decimals: int | None = field(default=None, compare=False)
    drop_leading_zero: bool = field(default=False, compare=False)


@dataclass(frozen=True)
class Row:
    cells: tuple[Cell, ...]


@dataclass(frozen=True)
class Table:
    title: str
    columns: list[Column]
    rows: list[Row]
    notes: list[str]


# ---------------------------------------------------------------------------
# 표 명세
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ColumnSpec:
    """표시 열 하나.

    - header: 열 머리글 (한국어)
    - col: 출처 셀의 열 키
    - kind: 셀 kind 대신 쓸 종류 (None 이면 셀의 kind)
    - decimals: 소수 자리 (None 이면 설정의 종류별 값; p 열에는 줄 수 없음)
    - drop_leading_zero: 정수부 0 생략 (크기가 1 을 넘을 수 없는 값의 열에만 지정한다)
    - star: 검정통계량 열 (별표 대상)
    - beta: β 열 (star_target="beta" 일 때 별표 대상)
    - star_from: 별표를 정할 p 셀의 열 키 (None 이면 셀의 p_ref)
    - row_suffix: 출처 셀 행 = 행 명세의 key + row_suffix (상관 행렬처럼 열마다 행이 다를 때)
    """

    header: str
    col: str
    kind: str | None = None
    decimals: int | None = None
    drop_leading_zero: bool = False
    star: bool = False
    beta: bool = False
    star_from: str | None = None
    row_suffix: tuple[str, ...] = ()


@dataclass(frozen=True)
class RowSpec:
    """표시 행 하나.

    - key: 출처 셀의 행 키
    - labels: 이름표 칸 문자열 (TableSpec.label_headers 와 개수가 같아야 함)
    - blank: 구조상 비워 둘 열 번호 (0부터, 데이터 열 기준; 예: 상관 행렬의 위 삼각)
    - decimals: 열 번호 → 이 칸만의 소수 자리 (예: 상관 행렬 대각선 ``1``)
    """

    key: tuple[str, ...]
    labels: tuple[str, ...]
    blank: frozenset[int] = frozenset()
    decimals: Mapping[int, int] = field(default_factory=dict)


@dataclass(frozen=True)
class TableSpec:
    """결과의 표 하나(table_id)를 표시 표로 옮기는 명세.

    rows 가 None 이면 결과 표의 행을 처음 나온 순서대로 모두 쓰고 이름표는 행 키 그대로다.
    """

    title: str
    table_id: str
    label_headers: tuple[str, ...]
    columns: tuple[ColumnSpec, ...]
    rows: tuple[RowSpec, ...] | None = None
    explain_nulls: bool = False
    notes: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# 결과 읽기 도우미
# ---------------------------------------------------------------------------


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _key(row, col) -> tuple[tuple[str, ...], str]:
    return tuple(_nfc(p) for p in row), _nfc(col)


def address(table_id: str, row, col: str) -> str:
    """셀 주소 문자열 ``<표 id>/<행 원소를 '.' 으로 이은 것>/<열>``."""
    return f"{table_id}/{'.'.join(row)}/{col}"


def _table_index(result: dict, table_id: str) -> dict[tuple[tuple[str, ...], str], dict]:
    for table in result.get("tables", []):
        if table.get("id") == table_id:
            return {_key(c["row"], c["col"]): c for c in table["cells"]}
    raise ValueError(f"결과에 표가 없음: {table_id!r}")


def table_rows(result: dict, table_id: str) -> list[tuple[str, ...]]:
    """결과 표의 행 키를 처음 나온 순서대로 (중복 없이)."""
    for table in result.get("tables", []):
        if table.get("id") == table_id:
            seen: dict[tuple[str, ...], None] = {}
            for cell in table["cells"]:
                seen.setdefault(tuple(cell["row"]), None)
            return list(seen)
    raise ValueError(f"결과에 표가 없음: {table_id!r}")


def cell_value(result: dict, table_id: str, row, col: str):
    """셀 값 (없으면 KeyError). 계산은 하지 않고 읽기만 한다."""
    cell = _table_index(result, table_id).get(_key(row, col))
    if cell is None:
        raise KeyError(address(table_id, row, col))
    return cell["value"]


# ---------------------------------------------------------------------------
# 렌더링
# ---------------------------------------------------------------------------


def _format_value(value, kind: str, decimals: int | None, drop_zero: bool, settings) -> str:
    return _format_value_info(value, kind, decimals, drop_zero, settings)[0]


def _format_value_info(
    value, kind: str, decimals: int | None, drop_zero: bool, settings
) -> tuple[str, int, bool]:
    """(표시 문자열, 쓴 소수 자리, 정수부 0 생략 여부). 반올림은 numfmt 에서 한 번만 한다."""
    if kind not in _KINDS:
        raise ValueError(f"알 수 없는 kind: {kind!r}")
    if kind == "p":
        # fmt_p 는 언제나 소수 셋째 자리, 정수부 0 생략 (``<.001`` 은 수가 아닌 문자열)
        return numfmt.fmt_p(value, settings.p_mode, "table"), numfmt.P_DECIMALS, True
    if kind in ("n", "count"):
        return numfmt.fmt_int(value), 0, False
    d = settings.decimals_for(kind) if decimals is None else decimals
    if kind == "df":
        text = numfmt.fmt_df(value, d)
        if float(value).is_integer():
            d = 0
    elif kind == "percent":
        text = numfmt.fmt_percent(value, d)
    else:
        text = numfmt.fmt_stat(value, d)
    if drop_zero and -1 < value < 1:
        text = numfmt._drop_zero(text)
    return text, d, drop_zero


def _check_spec(spec: TableSpec) -> None:
    for i, cs in enumerate(spec.columns):
        if cs.kind is not None and cs.kind not in _KINDS:
            raise ValueError(f"columns[{i}].kind: 알 수 없는 종류 {cs.kind!r}")
        if cs.star and cs.beta:
            raise ValueError(f"columns[{i}]: star 와 beta 를 함께 지정할 수 없음")
        if cs.kind == "p" and cs.decimals is not None:
            raise ValueError(f"columns[{i}]: p 열에는 decimals 를 줄 수 없음")
    if spec.rows is not None:
        for j, rs in enumerate(spec.rows):
            if len(rs.labels) != len(spec.label_headers):
                raise ValueError(f"rows[{j}].labels: label_headers 와 개수가 다름")


def render(result: dict, spec: TableSpec, settings: DisplaySettings | None = None) -> Table:
    """결과 dict 를 표 명세대로 중립 표로 만든다 (계산 없음)."""
    if settings is None:
        settings = DisplaySettings()
    _check_spec(spec)
    columns = [Column(h) for h in spec.label_headers] + [Column(cs.header) for cs in spec.columns]
    notes: list[str] = list(spec.notes)
    unverified = result.get("verification", {}).get("level") != "verified"

    if result.get("status") != "ok":
        codes = [m["code"] for m in result.get("messages", []) if m.get("level") == "error"]
        notes.append(NOTE_ERROR_PREFIX + (", ".join(codes) if codes else "(코드 없음)"))
        if unverified:
            notes.append(NOTE_UNVERIFIED)
        return Table(spec.title, columns, [], notes)

    index = _table_index(result, spec.table_id)
    present_rows = {k[0] for k in index}
    present_cols = {k[1] for k in index}
    for i, cs in enumerate(spec.columns):
        if _nfc(cs.col) not in present_cols:
            raise ValueError(f"columns[{i}].col: 표 {spec.table_id!r} 에 열 {cs.col!r} 이 없음")

    if spec.rows is None:
        row_specs = []
        for key in table_rows(result, spec.table_id):
            if len(key) != len(spec.label_headers):
                raise ValueError(f"행 {key!r}: label_headers 와 개수가 다름")
            row_specs.append(RowSpec(key, key))
    else:
        row_specs = list(spec.rows)
    if len(row_specs) * len(columns) > MAX_RENDER_CELLS:
        raise TableTooLarge(spec.table_id, len(row_specs) * len(columns), MAX_RENDER_CELLS)

    beta_mode = settings.star_target == "beta" and any(cs.beta for cs in spec.columns)
    null_reasons: dict[str, None] = {}
    any_star = False
    any_p000 = False
    rows: list[Row] = []
    for j, rs in enumerate(row_specs):
        cells = [Cell(label) for label in rs.labels]
        for i, cs in enumerate(spec.columns):
            if i in rs.blank:
                cells.append(Cell(""))
                continue
            row = tuple(rs.key) + tuple(cs.row_suffix)
            nrow = tuple(_nfc(p) for p in row)
            if nrow not in present_rows:
                raise ValueError(f"rows[{j}]: 표 {spec.table_id!r} 에 행 {list(row)!r} 이 없음")
            cell = index.get((nrow, _nfc(cs.col)))
            if cell is None:  # 그 행에는 이 열의 셀이 없음 (예: 상수항의 β)
                cells.append(Cell(""))
                continue
            src = address(spec.table_id, row, cs.col)
            value = cell["value"]
            if value is None:
                if spec.explain_nulls and cell.get("reason"):
                    null_reasons.setdefault(cell["reason"], None)
                cells.append(Cell("", src))
                continue
            kind = cs.kind or cell["kind"]
            decimals = rs.decimals.get(i, cs.decimals)
            if kind == "p" and decimals is not None:
                raise ValueError(f"columns[{i}]: p 칸에는 decimals 를 줄 수 없음 (셋째 자리 고정)")
            text, used_decimals, used_drop = _format_value_info(
                value, kind, decimals, cs.drop_leading_zero, settings
            )
            if kind == "p" and settings.p_mode == "C" and text == ".000":
                any_p000 = True
            starred = (cs.beta and beta_mode) or (cs.star and not beta_mode)
            if starred:
                if cs.star and kind != "statistic":
                    raise ValueError(
                        f"columns[{i}]: 별표는 검정통계량(kind statistic)에만 붙임 ({kind!r})"
                    )
                p_col = cs.star_from or cell.get("p_ref")
                if p_col is None:
                    raise ValueError(f"columns[{i}]: 별표를 정할 p 셀이 없음 (star_from, p_ref)")
                p_cell = index.get((nrow, _nfc(p_col)))
                if p_cell is None or p_cell["kind"] != "p":
                    raise ValueError(
                        f"columns[{i}]: 같은 행에 p 셀이 없음 ({address(spec.table_id, row, p_col)})"
                    )
                if p_cell["value"] is not None:
                    mark = numfmt.stars(p_cell["value"])
                    if mark:
                        any_star = True
                        text += mark
            cells.append(Cell(text, src, value, used_decimals, used_drop))
        rows.append(Row(tuple(cells)))

    notes.extend(NOTE_NULL_PREFIX + reason for reason in null_reasons)
    if any_star:
        notes.append(NOTE_STARS)
    if any_p000:
        notes.append(NOTE_P000)
    if unverified:
        notes.append(NOTE_UNVERIFIED)
    return Table(spec.title, columns, rows, notes)


# ---------------------------------------------------------------------------
# 출력
# ---------------------------------------------------------------------------


def _md_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def to_markdown(table: Table) -> str:
    """Markdown 표 (제목은 굵게, 각주는 표 아래 줄마다)."""
    lines = [f"**{_md_escape(table.title)}**", ""]
    lines.append("| " + " | ".join(_md_escape(c.header) for c in table.columns) + " |")
    lines.append("|" + "|".join("---" for _ in table.columns) + "|")
    for row in table.rows:
        lines.append("| " + " | ".join(_md_escape(c.text) for c in row.cells) + " |")
    if table.notes:
        lines.append("")
        lines.extend(_md_escape(n) for n in table.notes)
    return "\n".join(lines) + "\n"


_TOP = "border-top:2px solid #000"
_HEAD = "border-bottom:1px solid #000"
_BOTTOM = "border-bottom:2px solid #000"


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def to_html(table: Table) -> str:
    """세 줄 표 HTML (위 굵은 선, 머리글 아래 선, 아래 굵은 선). 모든 칸과 각주를 HTML 이스케이프한다.

    출처 주소는 ``data-source`` 속성으로 남긴다 (UI 에서 숫자의 출처를 보여 줄 수 있게).
    """
    out = [f'<table class="three-line" style="border-collapse:collapse;{_TOP};{_BOTTOM}">']
    out.append(f"<caption>{_esc(table.title)}</caption>")
    out.append("<thead><tr>")
    out.extend(f'<th style="{_HEAD}">{_esc(c.header)}</th>' for c in table.columns)
    out.append("</tr></thead>")
    out.append("<tbody>")
    for row in table.rows:
        out.append("<tr>")
        for cell in row.cells:
            attr = f' data-source="{_esc(cell.source)}"' if cell.source else ""
            out.append(f"<td{attr}>{_esc(cell.text)}</td>")
        out.append("</tr>")
    out.append("</tbody>")
    out.append("</table>")
    out.extend(f'<p class="table-note">{_esc(n)}</p>' for n in table.notes)
    return "\n".join(out) + "\n"


# 스프레드시트 수식 주입 방지 규칙:
# 앞의 공백·제어 문자(유니코드 공백, 탭, 줄바꿈, 그 밖의 Cc 문자)를 뺀 문자열이 '=', '+', '-', '@' 또는 전각
# '＝', '＋', '－', '＠' 로 시작하고, 아래 '평범한 수' 형식이 아니면 수식으로 해석될 수 있는 문자열이다
# (``formula_like``). 평범한 수 = 부호(+/-) 선택, 숫자와 소수점만 (예: -.062, -1.234, 20.561). 별표가 붙은 통계량
# (20.561***) 은 그대로다. 음수 통계량에 별표가 붙은 '-3.210***' 은 평범한 수가 아니므로 수식으로 본다.
# - 글자 목록(CSV 등, ``to_rows``)에는 ``sanitize_spreadsheet`` 가 앞에 작은따옴표(')를 붙인다.
# - xlsx 작성기(exporting.xlsx)는 자료에 작은따옴표를 넣지 않고 셀 서식 quotePrefix 를 켠다 (T-43).
_FORMULA_START = ("=", "+", "-", "@", "\uff1d", "\uff0b", "\uff0d", "\uff20")
_PLAIN_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)")


def _lead_stripped(text: str) -> str:
    i = 0
    while i < len(text) and (text[i].isspace() or unicodedata.category(text[i]) in ("Cc", "Cf", "Zs")):
        i += 1
    return text[i:]


def formula_like(text: str) -> bool:
    """스프레드시트가 수식으로 해석할 수 있는 문자열인지 (앞 공백·제어 문자를 뺀 뒤 검사; 평범한 수는 아님)."""
    if not isinstance(text, str) or text == "":
        return False
    if _PLAIN_NUMBER.fullmatch(text):
        return False
    return _lead_stripped(text).startswith(_FORMULA_START)


def sanitize_spreadsheet(text: str) -> str:
    """수식으로 해석될 수 있는 문자열 앞에 ``'`` 를 붙인다 (평범한 수는 그대로). 글자 목록(CSV)용."""
    if formula_like(text):
        return "'" + text
    return text


def to_rows(table: Table) -> list[list[str]]:
    """스프레드시트 작성기용 목록: [제목], [머리글…], 데이터 행…, [각주]… (모든 칸에 주입 방지 적용)."""
    rows = [[table.title], [c.header for c in table.columns]]
    rows.extend([c.text for c in row.cells] for row in table.rows)
    rows.extend([n] for n in table.notes)
    return [[sanitize_spreadsheet(t) for t in r] for r in rows]
