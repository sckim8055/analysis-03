"""SPSS 결과 파일(.spv)에서 셀 단위 기대값(골든 값)을 뽑는 관리자용 도구.

사용법:
    python tools/golden/extract_spv.py SPV --out-dir DIR [--sps SPS] [--pspp-output PATH]
                                           [--no-display]

출력:
    DIR/expected_spss.json     SPSS 피벗 표의 모든 숫자 셀 (전체 double 정밀도)
    DIR/expected_process.json  PROCESS 실행별로 출력된 모든 숫자 (4자리 표시값)

동작 개요 (자세한 설명은 tools/golden/README.md):
- .spv 는 zip 이다. outputViewer*.xml (구조 파일) 을 파일 순서대로 읽어
  명령 그룹·표·텍스트 항목을 찾는다.
- 표 값은 *_lightTableData.bin (light detail member) 을 PSPP 개발자 문서의
  "Light Detail Member Format" 문법대로 직접 읽는다. 셀 값은 파일에 저장된
  IEEE-754 double 그대로이므로 모든 셀이 정확한 값이다.
- 화면 표시 문자열(display)은 GNU PSPP 의 `pspp-output dump` 출력에서 행·열 이름으로
  맞춰 붙인다. pspp-output 이 없으면 --no-display 로 display 없이 만들 수 있다.
- PROCESS 출력은 Matrix 명령의 텍스트 항목(HTML)을 줄 단위 텍스트로 바꿔 해석한다.

개인 정보 보호: "Notes"(노트) 표, 로그, 제목, "활성 데이터 세트" 텍스트는 읽지 않는다.
dump 출력의 머리 부분(dataset, datafile 등)도 쓰지 않는다.

표준 라이브러리만 사용한다.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import re
import shutil
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

SPSS_SCHEMA = "golden-spss/1"
PROCESS_SCHEMA = "golden-process/1"

# SYSMIS 는 -DBL_MAX 로 저장된다.
SYSMIS = -sys.float_info.max


# ----------------------------------------------------------------------
# light detail member 읽기
# ----------------------------------------------------------------------


class LightFormatError(Exception):
    """light 표 이진 형식을 예상대로 읽지 못했을 때."""


@dataclass
class Value:
    """light 표의 Value 하나 (숫자 또는 문자열)."""

    kind: int  # 1..6, 0 = 템플릿
    number: float | None = None
    fmt: int | None = None
    text: str | None = None  # 문자열(local/s) 또는 렌더링한 템플릿
    var_name: str = ""
    value_label: str = ""
    show: int = 0
    refs: list[int] = field(default_factory=list)
    subscripts: list[str] = field(default_factory=list)
    template: str | None = None
    args: list[list["Value"]] = field(default_factory=list)


@dataclass
class Category:
    name: Value
    leaf_index: int | None  # 잎이면 데이터 인덱스, 그룹이면 None
    merge: bool = False
    children: list["Category"] = field(default_factory=list)


@dataclass
class Dimension:
    name: Value
    hide_dim_label: bool
    hide_all_labels: bool
    categories: list[Category]

    def leaves(self) -> list[tuple[list[Category], Category]]:
        """표시 순서대로 (조상 그룹 목록, 잎) 을 돌려준다."""
        out: list[tuple[list[Category], Category]] = []

        def walk(cats: list[Category], path: list[Category]) -> None:
            for cat in cats:
                if cat.leaf_index is not None:
                    out.append((path, cat))
                else:
                    walk(cat.children, path + [cat])

        walk(self.categories, [])
        return out


@dataclass
class LightTable:
    version: int
    title: Value
    subtype: Value
    user_title: Value
    footnote_markers: list[str | None]
    show_alphabetic_markers: bool
    dimensions: list[Dimension]
    layers: list[int]
    rows: list[int]
    columns: list[int]
    cells: list[tuple[int, Value]]


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0
        self.version = 3

    def need(self, n: int) -> None:
        if self.pos + n > len(self.data):
            raise LightFormatError(f"데이터 끝을 넘어 읽음 (위치 {self.pos}, 필요 {n})")

    def byte(self) -> int:
        self.need(1)
        b = self.data[self.pos]
        self.pos += 1
        return b

    def peek(self, offset: int = 0) -> int:
        if self.pos + offset >= len(self.data):
            return -1
        return self.data[self.pos + offset]

    def expect(self, *values: int) -> None:
        for v in values:
            b = self.byte()
            if b != v:
                raise LightFormatError(f"위치 {self.pos - 1}: {v:#04x} 예상, {b:#04x} 읽음")

    def bool(self) -> bool:
        b = self.byte()
        if b not in (0, 1):
            raise LightFormatError(f"위치 {self.pos - 1}: bool 이 아님 ({b})")
        return b == 1

    def i16(self) -> int:
        self.need(2)
        (v,) = struct.unpack_from("<H", self.data, self.pos)
        self.pos += 2
        return v

    def i32(self) -> int:
        self.need(4)
        (v,) = struct.unpack_from("<i", self.data, self.pos)
        self.pos += 4
        return v

    def u32(self) -> int:
        self.need(4)
        (v,) = struct.unpack_from("<I", self.data, self.pos)
        self.pos += 4
        return v

    def i64(self) -> int:
        self.need(8)
        (v,) = struct.unpack_from("<q", self.data, self.pos)
        self.pos += 8
        return v

    def f64(self) -> float:
        self.need(8)
        (v,) = struct.unpack_from("<d", self.data, self.pos)
        self.pos += 8
        return v

    def string(self) -> str:
        n = self.u32()
        self.need(n)
        raw = self.data[self.pos : self.pos + n]
        self.pos += n
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("cp949", errors="replace")

    def skip_count(self) -> None:
        n = self.u32()
        self.need(n)
        self.pos += n

    # --- ValueMod / Value ---

    def value_mod(self, v: Value) -> None:
        b = self.byte()
        if b == 0x58:
            return
        if b != 0x31:
            raise LightFormatError(f"위치 {self.pos - 1}: ValueMod 는 31/58 로 시작해야 함 ({b:#04x})")
        n_refs = self.u32()
        v.refs = [self.i16() for _ in range(n_refs)]
        n_sub = self.u32()
        v.subscripts = [self.string() for _ in range(n_sub)]
        if self.version == 1:
            self.expect(0)
            self.u32()  # i1 | i2
            if self.peek() == 0:
                self.pos += 1
            if self.peek() == 0:
                self.pos += 1
            self.u32()
            if self.peek() == 0:
                self.pos += 1
            if self.peek() == 0:
                self.pos += 1
        else:
            self.skip_count()  # TemplateString StylePair

    def value(self) -> Value:
        for _ in range(4):
            if self.peek() == 0:
                self.pos += 1
            else:
                break
        t = self.byte()
        if t == 0x01:
            v = Value(kind=1)
            self.value_mod(v)
            v.fmt = self.u32()
            v.number = self.f64()
        elif t == 0x02:
            v = Value(kind=2)
            self.value_mod(v)
            v.fmt = self.u32()
            v.number = self.f64()
            v.var_name = self.string()
            v.value_label = self.string()
            v.show = self.byte()
        elif t == 0x03:
            v = Value(kind=3)
            v.text = self.string()
            self.value_mod(v)
            self.string()  # id
            self.string()  # c
            self.bool()  # fixed
        elif t == 0x04:
            v = Value(kind=4)
            self.value_mod(v)
            v.fmt = self.u32()
            v.value_label = self.string()
            v.var_name = self.string()
            v.show = self.byte()
            v.text = self.string()
        elif t == 0x05:
            v = Value(kind=5)
            self.value_mod(v)
            v.var_name = self.string()
            v.value_label = self.string()  # 여기서는 변수 레이블
            v.show = self.byte()
        elif t == 0x06:
            v = Value(kind=6)
            v.text = self.string()
            self.value_mod(v)
            self.string()  # id
            self.string()  # c
        elif t in (0x31, 0x58):
            v = Value(kind=0)
            self.pos -= 1
            self.value_mod(v)
            v.template = self.string()
            n_args = self.u32()
            for _ in range(n_args):
                x = self.u32()
                if x == 0:
                    v.args.append([self.value()])
                else:
                    self.expect(0, 0, 0, 0)
                    v.args.append([self.value() for _ in range(x)])
        else:
            raise LightFormatError(f"위치 {self.pos - 1}: 알 수 없는 Value 종류 {t:#04x}")
        return v

    # --- Table 구성 요소 ---

    def category(self) -> Category:
        name = self.value()
        # 잎: 00 00 00 i2 ... / 그룹: bool[merge] 00 01 ...
        if self.peek(2) == 0:
            self.expect(0, 0, 0)
            if self.u32() != 2:
                raise LightFormatError(f"위치 {self.pos - 4}: 잎 범주 표시(i2)가 아님")
            leaf = self.u32()
            if self.u32() != 0:
                raise LightFormatError(f"위치 {self.pos - 4}: 잎 범주 끝(i0)이 아님")
            return Category(name=name, leaf_index=leaf)
        merge = self.bool()
        self.expect(0, 1)
        self.u32()  # x23
        if self.i32() != -1:
            raise LightFormatError(f"위치 {self.pos - 4}: 그룹 범주 표시(i-1)가 아님")
        n = self.u32()
        children = [self.category() for _ in range(n)]
        return Category(name=name, leaf_index=None, merge=merge, children=children)


def parse_light_table(data: bytes) -> LightTable:
    """light detail member(.bin) 를 읽는다. 형식이 어긋나면 LightFormatError."""
    r = _Reader(data)
    # Header
    r.expect(0x01, 0x00)
    version = r.u32()
    if version not in (1, 3):
        raise LightFormatError(f"알 수 없는 버전 {version}")
    r.version = version
    r.pos += 5 + 4 + 16 + 8  # bool*5, x3, 열·행 너비 4개, table-id

    # Titles
    title = r.value()
    if r.peek() == 0x01:
        r.pos += 1
    subtype = r.value()
    if r.peek() == 0x01:
        r.pos += 1
    r.expect(0x31)
    user_title = r.value()
    if r.peek() == 0x01:
        r.pos += 1
    for _ in range(2):  # corner-text, caption
        b = r.byte()
        if b == 0x31:
            r.value()
        elif b != 0x58:
            raise LightFormatError(f"위치 {r.pos - 1}: corner/caption 표시 오류")

    # Footnotes
    markers: list[str | None] = []
    for _ in range(r.u32()):
        r.value()  # 각주 본문 (저장하지 않음)
        b = r.byte()
        marker: str | None = None
        if b == 0x31:
            mv = r.value()
            marker = mv.text if mv.text is not None else None
        elif b != 0x58:
            raise LightFormatError(f"위치 {r.pos - 1}: 각주 표시 오류")
        r.i32()  # show
        markers.append(marker)

    # Areas
    if r.peek() == 0:
        r.pos += 1
    for i in range(8):
        idx = r.byte()
        if idx != i + 1:
            raise LightFormatError(f"위치 {r.pos - 1}: Area 번호 {idx} (예상 {i + 1})")
        r.expect(0x31)
        r.string()
        r.pos += 4 + 4 + 1 + 4 + 4  # size, style, underline, halign, valign
        r.string()
        r.string()
        r.bool()
        r.string()
        r.string()
        if version == 3:
            r.pos += 16

    # Borders, PrintSettings
    r.skip_count()
    r.skip_count()

    # TableSettings (show-alphabetic-markers 만 필요)
    show_alpha = True
    n = r.u32()
    start = r.pos
    if version == 3 and n >= 15:
        # ib1 x5 current-layer omit-empty show-row-labels-in-corner show-alphabetic-markers
        show_alpha = data[start + 14] == 1
    r.need(n)
    r.pos = start + n

    # Formats
    n_widths = r.u32()
    r.pos += 4 * n_widths
    r.string()  # locale
    r.u32()  # current-layer
    r.pos += 3  # x7 x8 x9
    r.pos += 6  # Y0
    for _ in range(r.u32()):
        r.string()
    r.skip_count()

    # Dimensions
    dims: list[Dimension] = []
    for _ in range(r.u32()):
        name = r.value()
        r.byte()  # x1
        r.byte()  # x2
        r.u32()  # x3
        hide_dim = r.bool()
        hide_all = r.bool()
        r.expect(0x01)
        r.i32()  # dim-index
        cats = [r.category() for _ in range(r.u32())]
        dims.append(Dimension(name, hide_dim, hide_all, cats))

    # Axes
    n_l, n_r, n_c = r.u32(), r.u32(), r.u32()
    layers = [r.u32() for _ in range(n_l)]
    rows = [r.u32() for _ in range(n_r)]
    cols = [r.u32() for _ in range(n_c)]
    if sorted(layers + rows + cols) != list(range(len(dims))):
        raise LightFormatError("축 배정이 차원 번호의 순열이 아님")

    # Cells
    cells: list[tuple[int, Value]] = []
    for _ in range(r.u32()):
        index = r.i64()
        if version == 1 and r.peek() == 0:
            r.pos += 1
        cells.append((index, r.value()))
    if r.peek() == 0x01:
        r.pos += 1
    if r.pos != len(data):
        raise LightFormatError(f"표 끝 뒤에 {len(data) - r.pos} 바이트가 남음")

    return LightTable(
        version=version,
        title=title,
        subtype=subtype,
        user_title=user_title,
        footnote_markers=markers,
        show_alphabetic_markers=show_alpha,
        dimensions=dims,
        layers=layers,
        rows=rows,
        columns=cols,
        cells=cells,
    )


# ----------------------------------------------------------------------
# Value 를 화면 문자열로 바꾸기 (범주 이름용)
# ----------------------------------------------------------------------

# 시스템 파일 형식 번호 (PSPP 문서 "System File Output Formats")
_FMT_COMMA = 3
_FMT_DOLLAR = 4
_FMT_F = 5
_FMT_PCT = 31
_FMT_F40 = 40


def format_number(x: float, fmt: int | None) -> str:
    """범주 이름에 쓰인 숫자를 SPSS 처럼 표시한다 (F·COMMA·PCT 정도만 지원).

    셀 값의 display 는 이 함수가 아니라 PSPP 출력에서 가져온다.
    """
    if x == SYSMIS:
        return "."
    ftype = (fmt or 0) >> 16 & 0xFF
    decimals = (fmt or 0) & 0xFF
    text = f"{abs(x):.{decimals}f}"
    if ftype in (_FMT_COMMA, _FMT_DOLLAR):
        whole, _, frac = text.partition(".")
        whole = f"{int(whole):,}"
        text = whole + ("." + frac if frac else "")
    if text.startswith("0.") and ftype in (_FMT_F, _FMT_F40, _FMT_COMMA, _FMT_PCT):
        text = text[1:]
    if x < 0 and float(text.replace(",", "")) != 0:
        text = "-" + text
    if ftype == _FMT_PCT:
        text += "%"
    if ftype == _FMT_DOLLAR:
        text = "$" + text
    return text


def _render_template(template: str, args: list[list[Value]]) -> str:
    out: list[str] = []
    i = 0
    n = len(template)

    def arg_value(index: int, k: int, values: list[Value]) -> str:
        if 0 <= k < len(values):
            return render_value(values[k])
        return ""

    def expand(sub: str, values: list[Value], marker: str) -> tuple[str, int]:
        """sub 안의 marker+J 를 values[J-1] 로 바꾼다. (결과, 사용한 값 개수)"""
        res: list[str] = []
        used = 0
        j = 0
        while j < len(sub):
            c = sub[j]
            if c == "\\" and j + 1 < len(sub):
                nxt = sub[j + 1]
                res.append("\n" if nxt == "n" else nxt)
                j += 2
                continue
            if c == marker:
                m = re.match(r"\d+", sub[j + 1 :])
                if m:
                    k = int(m.group(0))
                    used = max(used, k)
                    res.append(arg_value(0, k - 1, values))
                    j += 1 + len(m.group(0))
                    continue
            res.append(c)
            j += 1
        return "".join(res), max(used, 1)

    while i < n:
        c = template[i]
        if c == "\\" and i + 1 < n:
            nxt = template[i + 1]
            out.append("\n" if nxt == "n" else nxt)
            i += 2
        elif c == "^":
            m = re.match(r"\d+", template[i + 1 :])
            if m:
                k = int(m.group(0))
                vals = args[k - 1] if 0 < k <= len(args) else []
                out.append(render_value(vals[0]) if vals else "")
                i += 1 + len(m.group(0))
            else:
                out.append(c)
                i += 1
        elif c == "[":
            # [A:B:]I 또는 [:A:]I
            m = re.match(r"\[((?:\\.|[^:\\])*):((?:\\.|[^:\\])*):\](\d+)", template[i:])
            if not m:
                out.append(c)
                i += 1
                continue
            first, rest, k = m.group(1), m.group(2), int(m.group(3))
            vals = args[k - 1] if 0 < k <= len(args) else []
            pos = 0
            is_first = True
            while pos < len(vals):
                if is_first and first:
                    text, used = expand(first, vals[pos:], "%")
                else:
                    text, used = expand(rest, vals[pos:], "^")
                out.append(text)
                pos += used
                is_first = False
            i += len(m.group(0))
        else:
            out.append(c)
            i += 1
    return "".join(out)


def render_value(v: Value) -> str:
    """Value 를 각주 표시 없이 화면 문자열로 바꾼다."""
    if v.kind in (3, 6):
        return v.text or ""
    if v.kind == 5:
        if v.show == 1 or not v.value_label:
            return v.var_name
        if v.show == 3:
            return f"{v.var_name} {v.value_label}"
        return v.value_label
    if v.kind == 4:
        if v.value_label and v.show in (0, 2):
            return v.value_label
        if v.value_label and v.show == 3:
            return f"{v.text} {v.value_label}"
        return v.text or ""
    if v.kind == 2:
        num = format_number(v.number, v.fmt)
        if v.value_label and v.show in (0, 2):
            return v.value_label
        if v.value_label and v.show == 3:
            return f"{num} {v.value_label}"
        return num
    if v.kind == 1:
        return format_number(v.number, v.fmt)
    return _render_template(v.template or "", v.args)


def footnote_marks(v: Value, table: LightTable) -> list[str]:
    """Value 에 달린 각주 표시(a, b, …) 목록."""
    marks: list[str] = []
    for ref in v.refs:
        custom = table.footnote_markers[ref] if 0 <= ref < len(table.footnote_markers) else None
        if custom:
            marks.append(custom)
        elif table.show_alphabetic_markers:
            marks.append(_alpha_marker(ref))
        else:
            marks.append(str(ref + 1))
    return marks


def _alpha_marker(index: int) -> str:
    s = ""
    index += 1
    while index > 0:
        index, rem = divmod(index - 1, 26)
        s = chr(ord("a") + rem) + s
    return s


# ----------------------------------------------------------------------
# 표 → 셀 목록
# ----------------------------------------------------------------------


@dataclass
class AxisEntry:
    labels: list[str]
    footnotes: list[str]


def _axis_entries(
    table: LightTable, dim_ids: list[int], with_dim_label: bool
) -> list[tuple[list[int], AxisEntry]]:
    """축의 모든 칸을 표시 순서로 돌려준다: (차원별 잎 번호 목록, 이름 정보).

    dim_ids 는 파일에 적힌 대로 안쪽 차원이 먼저 온다. 결과의 이름은 바깥 → 안쪽 순서.
    with_dim_label 이면 '차원 이름 표시'가 켜진 차원의 이름도 넣는다 (열·층 축:
    열 머리 위에 실제로 표시됨. 행 축의 차원 이름은 모서리에 표시되므로 넣지 않는다).
    """
    outer_first = list(reversed(dim_ids))
    combos: list[tuple[list[int], AxisEntry]] = [([], AxisEntry([], []))]
    for d in outer_first:
        dim = table.dimensions[d]
        items: list[tuple[int, list[str], list[str]]] = []
        for groups, leaf in dim.leaves():
            labels: list[str] = []
            notes: list[str] = []
            if not dim.hide_all_labels:
                if with_dim_label and not dim.hide_dim_label:
                    text = render_value(dim.name)
                    if text:
                        labels.append(text)
                        notes.extend(footnote_marks(dim.name, table))
                for g in groups:
                    if not g.merge:
                        text = render_value(g.name)
                        if text:
                            labels.append(text)
                            notes.extend(footnote_marks(g.name, table))
                text = render_value(leaf.name)
                if text:
                    labels.append(text)
                    notes.extend(footnote_marks(leaf.name, table))
            items.append((leaf.leaf_index, labels, notes))
        new: list[tuple[list[int], AxisEntry]] = []
        for coords, entry in combos:
            for leaf_index, labels, notes in items:
                new.append(
                    (
                        coords + [leaf_index],
                        AxisEntry(entry.labels + labels, entry.footnotes + notes),
                    )
                )
        combos = new
    # coords 는 outer_first 순서
    return [(coords, entry) for coords, entry in combos]


def _n_leaves(dim: Dimension) -> int:
    return len(dim.leaves())


def table_cells(table: LightTable) -> list[dict]:
    """숫자 셀을 (층, 행, 열) 표시 순서로 돌려준다."""
    sizes = [_n_leaves(d) for d in table.dimensions]
    by_index: dict[int, Value] = {}
    for index, value in table.cells:
        by_index[index] = value

    def cell_index(coord_of_dim: dict[int, int]) -> int:
        idx = 0
        for d, n in enumerate(sizes):
            idx = n * idx + coord_of_dim[d]
        return idx

    layer_entries = _axis_entries(table, table.layers, True)
    row_entries = _axis_entries(table, table.rows, False)
    col_entries = _axis_entries(table, table.columns, True)
    layer_dims = list(reversed(table.layers))
    row_dims = list(reversed(table.rows))
    col_dims = list(reversed(table.columns))

    out: list[dict] = []
    for l_coords, l_entry in layer_entries:
        for r_coords, r_entry in row_entries:
            for c_coords, c_entry in col_entries:
                coord: dict[int, int] = {}
                coord.update(zip(layer_dims, l_coords))
                coord.update(zip(row_dims, r_coords))
                coord.update(zip(col_dims, c_coords))
                v = by_index.get(cell_index(coord))
                if v is None or v.kind not in (1, 2) or v.number is None:
                    continue
                if v.number == SYSMIS or not math.isfinite(v.number):
                    continue
                cell: dict = {
                    "row": r_entry.labels,
                    "col": c_entry.labels,
                    "layer": l_entry.labels,
                    "value": v.number,
                    "exact": True,
                }
                cell_notes = footnote_marks(v, table)
                if cell_notes:
                    cell["footnotes"] = cell_notes
                label_notes = l_entry.footnotes + r_entry.footnotes + c_entry.footnotes
                if label_notes:
                    cell["label_footnotes"] = label_notes
                out.append(cell)
    return out


# ----------------------------------------------------------------------
# 구조 파일(outputViewer*.xml) 읽기
# ----------------------------------------------------------------------

_NS_TABLE = "{http://xml.spss.com/spss/viewer/viewer-table}"
_NS_TEXT = "{http://xml.spss.com/spss/viewer/viewer-text}"
_NS_TREE = "{http://xml.spss.com/spss/viewer/viewer-tree}"


@dataclass
class TableItem:
    command: str
    command_index: int
    subtype: str
    member: str
    hidden: bool


@dataclass
class TextItem:
    command: str
    command_index: int
    html: str


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def read_structure(zf: zipfile.ZipFile) -> tuple[list[TableItem], list[TextItem]]:
    """구조 파일을 파일 순서대로 읽어 표·텍스트 항목을 모은다.

    Notes(노트) 표와 로그·제목 텍스트는 건너뛴다. 텍스트는 type="text" 만 모은다
    (PROCESS 출력 판별은 호출하는 쪽에서 내용으로 한다).
    """
    names = sorted(
        n for n in zf.namelist() if re.fullmatch(r"outputViewer\d+(_heading)?\.xml", n)
    )
    tables: list[TableItem] = []
    texts: list[TextItem] = []
    command_counts: dict[str, int] = {}

    def walk(elem: ET.Element, command: str, command_index: int, hidden: bool) -> None:
        for child in elem:
            tag = _local(child.tag)
            if tag == "heading":
                walk(child, command, command_index, hidden)
            elif tag == "container":
                child_hidden = hidden or child.get("visibility") == "hidden"
                for item in child:
                    itag = item.tag
                    if itag == _NS_TABLE + "table":
                        if item.get("type") == "note" or item.get("subType") == "Notes":
                            continue
                        path = item.find(f"{_NS_TABLE}tableStructure/{_NS_TABLE}dataPath")
                        if path is None or not path.text:
                            continue
                        tables.append(
                            TableItem(
                                command=item.get("commandName") or command,
                                command_index=command_index,
                                subtype=item.get("subType") or "",
                                member=path.text.strip(),
                                hidden=child_hidden,
                            )
                        )
                    elif itag == _NS_TEXT + "text":
                        if item.get("type") != "text":
                            continue  # 제목·로그 등
                        h = item.find("{http://www.w3.org/1999/xhtml}html")
                        if h is None:
                            h = item.find("html")
                        texts.append(TextItem(command, command_index, (h.text or "") if h is not None else ""))

    for name in names:
        root = ET.fromstring(zf.read(name))
        # 최상위 heading(label=Output) 아래의 각 heading 이 명령 그룹 하나다.
        for top in root:
            if _local(top.tag) != "heading":
                continue  # 최상위 로그 등
            command = top.get("commandName") or ""
            command_counts[command] = command_counts.get(command, 0) + 1
            walk(top, command, command_counts[command], False)
    return tables, texts


# ----------------------------------------------------------------------
# display: pspp-output dump 출력과 맞추기
# ----------------------------------------------------------------------

_MARK_RE = re.compile(r"(\[[^\[\]]{1,3}\])+$")


def _strip_marks(text: str) -> str:
    return _MARK_RE.sub("", text)


def _clean_key(labels: list[str]) -> tuple[str, ...]:
    """비교용 키: 각주 표시 제거, 빈 칸 제거, 연속 중복 제거."""
    out: list[str] = []
    for lab in labels:
        lab = _strip_marks(lab.strip())
        if not lab:
            continue
        if out and out[-1] == lab:
            continue
        out.append(lab)
    return tuple(out)


def dump_display(pspp_output: str, spv: Path, member: str) -> dict[tuple, str] | None:
    """`pspp-output dump` 의 격자에서 (층 키, 행 키, 열 키) → 표시 문자열 사전을 만든다.

    dump 머리 부분(데이터 파일 경로 등)은 읽지 않고 'layer N:' 아래 격자만 쓴다.
    """
    proc = subprocess.run(
        [pspp_output, "dump", f"--members={member}", str(spv)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        return None
    lines = proc.stdout.splitlines()
    result: dict[tuple, str] = {}
    i = 0
    found = False
    while i < len(lines):
        m = re.fullmatch(r"    layer (\d+):(.*)", lines[i])
        if not m:
            i += 1
            continue
        found = True
        layer_key = _clean_key([s for s in m.group(2).split("; ")])
        i += 1
        headers: list[list[str]] = []
        while i < len(lines) and lines[i].strip() != "-" * 47:
            headers.append(lines[i][6:].split("; "))
            i += 1
        i += 1
        body_lines: list[tuple[str, str]] = []
        while i < len(lines) and lines[i].startswith("      "):
            body = lines[i][6:]
            i += 1
            sep = body.find(" | ")
            if sep >= 0:
                body_lines.append((body[:sep], body[sep + 3 :]))
            else:
                body_lines.append(("", body))
        if not body_lines:
            continue
        # 빈 열을 숨긴 표는 머리 줄 끝에 빈 칸이 더 붙어 나온다. 첫 행의 셀 수를 열 수로 보고,
        # 그 뒤 머리 칸이 모두 비어 있을 때만 받아들인다.
        n_cols = len(body_lines[0][1].split("; "))
        if any(any(x.strip() for x in h[n_cols:]) for h in headers):
            continue
        col_keys = [
            _clean_key([h[c] if c < len(h) else "" for h in headers]) for c in range(n_cols)
        ]
        for row_part, cell_part in body_lines:
            row_key = _clean_key(row_part.split("; "))
            cells = cell_part.split("; ")
            if len(cells) != n_cols:
                continue  # 셀 안에 '; ' 가 있어 나눌 수 없는 행: display 생략
            for c, text in enumerate(cells):
                key = (layer_key, row_key, col_keys[c])
                if key in result:
                    result[key] = None  # 키가 겹치면 쓰지 않는다
                else:
                    result[key] = text
    return result if found else None


# ----------------------------------------------------------------------
# expected_spss.json
# ----------------------------------------------------------------------


def _snake(text: str) -> str:
    return re.sub(r"[^0-9a-z]+", "_", text.lower()).strip("_")


def _display_decimals(text: str) -> int | None:
    t = text.strip().replace(",", "").rstrip("%")
    if not re.fullmatch(r"-?(\d+\.?\d*|\.\d+)", t):
        return None
    return len(t.split(".", 1)[1]) if "." in t else 0


def extract_spss(spv: Path, pspp_output: str | None, stats: dict) -> dict:
    with zipfile.ZipFile(spv) as zf:
        table_items, _ = read_structure(zf)
        tables_out: list[dict] = []
        subtype_counts: dict[tuple[str, int, str], int] = {}
        for item in table_items:
            if not item.member.endswith("_lightTableData.bin"):
                stats.setdefault("skipped_members", []).append(item.member)
                continue
            table = parse_light_table(zf.read(item.member))
            key = (item.command, item.command_index, item.subtype)
            subtype_counts[key] = subtype_counts.get(key, 0) + 1
            subtype_index = subtype_counts[key]
            table_id = (
                f"{_snake(item.command)}#{item.command_index}/"
                f"{_snake(item.subtype)}#{subtype_index}"
            )
            cells = table_cells(table)
            display = dump_display(pspp_output, spv, item.member) if pspp_output else None
            if pspp_output and display is None:
                stats.setdefault("dump_failed", []).append(table_id)
            for cell in cells:
                stats["cells"] += 1
                if display is None:
                    continue
                k = (_clean_key(cell["layer"]), _clean_key(cell["row"]), _clean_key(cell["col"]))
                text = display.get(k)
                if text is None:
                    stats["no_display"] += 1
                    stats.setdefault("no_display_tables", {}).setdefault(table_id, 0)
                    stats["no_display_tables"][table_id] += 1
                    continue
                shown = _strip_marks(text)
                if _display_decimals(shown) is None:
                    stats["display_not_numeric"] += 1
                    stats.setdefault("display_not_numeric_examples", []).append((table_id, text))
                    continue
                cell["display"] = shown
            # 키 순서를 고정한다.
            ordered = []
            for cell in cells:
                c = {k: cell[k] for k in ("row", "col", "layer", "value", "exact")}
                if "display" in cell:
                    c["display"] = cell["display"]
                for k in ("footnotes", "label_footnotes"):
                    if k in cell:
                        c[k] = cell[k]
                ordered.append(c)
            entry = {
                "id": table_id,
                "command": item.command,
                "command_index": item.command_index,
                "subtype": item.subtype,
                "subtype_index": subtype_index,
                "title": render_value(table.title),
            }
            title_notes = footnote_marks(table.title, table)
            if title_notes:
                entry["title_footnotes"] = title_notes
            if item.hidden:
                entry["hidden"] = True
            entry["cells"] = ordered
            tables_out.append(entry)
            stats["tables"] += 1
    ids = [t["id"] for t in tables_out]
    if len(ids) != len(set(ids)):
        raise SystemExit("표 id 가 겹칩니다: " + ", ".join(sorted({i for i in ids if ids.count(i) > 1})))
    return {"schema": SPSS_SCHEMA, "source": spv.name, "tables": tables_out}


# ----------------------------------------------------------------------
# expected_process.json
# ----------------------------------------------------------------------

BANNER_RE = re.compile(r"^\*+ PROCESS Procedure for SPSS Version [\d.]+ \*+$")
END_MATRIX = "------ END MATRIX -----"
STAR_RE = re.compile(r"^\*{5,}(?: (.*?) \*+)?$")
NUMBER_RE = re.compile(r"^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?$")
FOUR_DEC_RE = re.compile(r"(?<![\w.])-?\d*\.\d{4}(?!\d)")
NOTES_SECTION = "ANALYSIS NOTES AND ERRORS"
TOTAL_EFFECT_SECTION = "TOTAL EFFECT MODEL"
BOOT_COLUMNS = ("BootSE", "BootLLCI", "BootULCI")
# 머리 줄에서 공백이 들어간 열 이름 (Johnson-Neyman 표)
MULTIWORD_HEADERS = (("%", "below"), ("%", "above"))


def html_to_lines(fragment: str) -> list[str]:
    """Matrix 텍스트 항목의 HTML 조각을 줄 목록으로 바꾼다."""
    text = re.sub(r"<head>.*?</head>", "", fragment, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>\s*(</br>)?", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text).replace("\xa0", " ")
    return [line.rstrip() for line in text.split("\n")]


def split_runs(lines: list[str]) -> list[list[str]]:
    """배너 줄마다 실행 하나. END MATRIX 뒤의 줄은 버린다."""
    runs: list[list[str]] = []
    current: list[str] | None = None
    for line in lines:
        if BANNER_RE.match(line.strip()):
            current = []
            runs.append(current)
            continue
        if current is None:
            continue
        if line.strip() == END_MATRIX:
            current = None
            continue
        current.append(line)
    return runs


def read_process_commands(sps: Path) -> list[str]:
    """.sps 에서 process 명령을 순서대로 읽는다 (마침표로 끝날 때까지 줄을 이어 붙임)."""
    text = sps.read_text(encoding="utf-8-sig")
    commands: list[str] = []
    buf: list[str] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if buf is None:
            if re.match(r"(?i)^process\s", line):
                buf = [line]
            else:
                continue
        else:
            buf.append(line)
        if line.endswith("."):
            commands.append(" ".join(" ".join(buf).split()))
            buf = None
    if buf is not None:
        raise SystemExit(f"{sps.name}: 마침표로 끝나지 않은 process 명령이 있습니다")
    return commands


def _command_options(command: str) -> dict[str, str]:
    body = command.rstrip(".")
    body = re.sub(r"(?i)^process\s+", "", body)
    opts: dict[str, str] = {}
    for part in body.split("/"):
        if "=" in part:
            k, v = part.split("=", 1)
            opts[k.strip().lower()] = " ".join(v.split())
    return opts


def _is_number(tok: str) -> bool:
    return bool(NUMBER_RE.match(tok))


def _split_row(line: str) -> tuple[str | None, list[str]] | None:
    """'label n1 n2 …' 또는 'n1 n2 …' 이면 (label, 숫자 토큰들). 숫자가 없으면 None."""
    toks = line.split()
    k = len(toks)
    while k > 0 and _is_number(toks[k - 1]):
        k -= 1
    nums = toks[k:]
    if not nums:
        return None
    label = " ".join(toks[:k]) if k > 0 else None
    return label, nums


def _header_tokens(line: str) -> list[str]:
    toks = line.split()
    out: list[str] = []
    i = 0
    while i < len(toks):
        if i + 1 < len(toks) and (toks[i], toks[i + 1]) in MULTIWORD_HEADERS:
            out.append(f"{toks[i]} {toks[i + 1]}")
            i += 2
        else:
            out.append(toks[i])
            i += 1
    return out


def _to_float(tok: str) -> float:
    return float(tok)


def parse_run(lines: list[str]) -> dict:
    """PROCESS 실행 하나의 줄들을 블록으로 나눈다."""
    info: dict[str, str] = {}
    blocks: list[dict] = []
    notes: list[str] = []
    errors: list[str] = []
    unparsed: list[str] = []
    product_terms: list[dict] = []
    occurrences: dict[tuple, int] = {}

    body = lines
    # 배너 바로 뒤(저자·문서 안내 두 줄)는 PREAMBLE, 첫 '*' 줄 다음은 HEADER.
    section: str | None = "PREAMBLE"
    heading: str | None = None
    context: str | None = None
    pending_prefix: str | None = None
    in_product_terms = False
    block: dict | None = None
    i = 0
    n = len(body)

    def next_nonblank(j: int) -> str | None:
        """j 번째 줄 (공백 정리). 빈 줄이거나 끝이면 None."""
        if j < n and body[j].strip():
            return " ".join(body[j].split())
        return None

    header_general = False  # HEADER 안의 표(범주형 변수 코딩표)를 일반 규칙으로 읽는 중

    while i < n:
        line = " ".join(body[i].split())
        i += 1
        if not line:
            block = None
            in_product_terms = False
            header_general = False
            continue

        star = STAR_RE.match(line)
        if star:
            block = None
            in_product_terms = False
            heading = None
            context = None
            section = star.group(1) if star.group(1) else None
            if section is None and not info:
                section = "HEADER"
            continue

        if section == "PREAMBLE":
            if line.startswith("Written by") or line.startswith("Documentation available"):
                continue
            unparsed.append(line)
            continue

        if section == "HEADER" and not header_general:
            after = next_nonblank(i + 1) if next_nonblank(i) is not None else None
            if (
                line.endswith(":")
                and next_nonblank(i) is not None
                and _split_row(body[i]) is None
                and after is not None
                and _split_row(after) is not None
            ):
                # 예: 'Coding of categorical W variable for analysis:' + 머리 줄 + 숫자 행
                header_general = True
                block = None
                heading = line
                continue
            m = re.match(r"^(.+?)\s*:\s*(.*)$", line)
            if m:
                key, val = m.group(1).strip(), m.group(2).strip()
                if pending_prefix:
                    key = f"{pending_prefix} {key}"
                    pending_prefix = None
                if not val and next_nonblank(i) is not None:
                    val = next_nonblank(i)
                    i += 1
                info[key] = val
            elif not re.search(r"\d", line) and ":" not in line:
                pending_prefix = line  # 'Sample' + 'Size: 320'
            else:
                unparsed.append(line)
            continue

        if section == NOTES_SECTION:
            text = line
            while text.endswith(":") and next_nonblank(i) is not None:
                text = f"{text} {next_nonblank(i)}"
                i += 1
            if text.startswith("ERROR"):
                errors.append(text)
            notes.append(text)
            continue

        if line == "OUTCOME VARIABLE:":
            var = next_nonblank(i)
            if var is None:
                unparsed.append(line)
                continue
            i += 1
            block = None
            heading = None
            context = None
            if section != TOTAL_EFFECT_SECTION:
                section = f"OUTCOME VARIABLE: {var}"
            continue

        if line == "INDIRECT EFFECT:":
            path = next_nonblank(i)
            if path is None:
                unparsed.append(line)
                continue
            i += 1
            block = None
            heading = context = f"INDIRECT EFFECT: {path}"
            continue

        if re.fullmatch(r"-+", line):
            block = None
            continue

        if line == "Product terms key:":
            block = None
            heading = line
            in_product_terms = True
            continue
        if in_product_terms:
            m = re.match(r"^(\S+)\s*:\s*(.+)$", line)
            if m:
                product_terms.append(
                    {"section": section, "term": m.group(1), "definition": " ".join(m.group(2).split())}
                )
                continue
            in_product_terms = False

        row = _split_row(line)
        if row is not None:
            label, nums = row
            if block is None or len(nums) != len(block["header"]):
                unparsed.append(line)
                continue
            block["rows"].append(
                {"label": label, "values": [_to_float(t) for t in nums], "text": nums}
            )
            continue

        # 숫자가 없는 줄: 바로 다음 줄이 숫자 행이면 열 머리, 아니면 제목 줄.
        nxt = next_nonblank(i)
        if nxt is not None and _split_row(nxt) is not None and not line.endswith(":"):
            header = _header_tokens(line)
            key = (section, heading)
            occurrences[key] = occurrences.get(key, 0) + 1
            block = {
                "section": section,
                "heading": heading,
                "occurrence": occurrences[key],
            }
            if context is not None and context != heading:
                block["context"] = context
            block["header"] = header
            if any(col in BOOT_COLUMNS for col in header):
                block["bootstrap"] = True
            block["rows"] = []
            blocks.append(block)
            continue

        block = None
        if FOUR_DEC_RE.search(line):
            unparsed.append(line)  # 숫자가 든 줄을 제목으로 삼지 않는다
            continue
        heading = line

    return {
        "info": info,
        "blocks": blocks,
        "notes": notes,
        "errors": errors,
        "product_terms": product_terms,
        "unparsed": unparsed,
    }


def extract_process(spv: Path, sps: Path, stats: dict) -> dict:
    with zipfile.ZipFile(spv) as zf:
        _, texts = read_structure(zf)
    all_runs: list[list[str]] = []
    for item in texts:
        if item.command != "Matrix":
            continue
        lines = html_to_lines(item.html)
        if not any(ln.strip() == "Run MATRIX procedure:" for ln in lines):
            continue  # '활성 데이터 세트' 등 PROCESS 출력이 아닌 텍스트
        all_runs.extend(split_runs(lines))

    real: list[dict] = []
    skipped: list[dict] = []
    for raw in all_runs:
        if any(ln.strip() == "PROCESS is now ready for use." for ln in raw):
            skipped.append({"reason": "process.sps 불러오기 (PROCESS is now ready for use.)"})
            continue
        p = parse_run(raw)
        if "Model" in p["info"]:
            real.append(p)
            continue
        joined = " ".join(p["notes"] + p["unparsed"])
        if p["errors"]:
            skipped.append({"reason": "모형 없이 끝난 실행 (오류만 출력)", "errors": p["errors"]})
        else:
            raise SystemExit(f"분류할 수 없는 PROCESS 출력: {joined[:200]}")

    commands = read_process_commands(sps)
    if len(commands) != len(real):
        raise SystemExit(
            f"{sps.name} 의 process 명령 {len(commands)}개와 실제 실행 {len(real)}개의 수가 다릅니다"
        )
    runs_out: list[dict] = []
    for idx, (cmd, p) in enumerate(zip(commands, real), start=1):
        opts = _command_options(cmd)
        info = p["info"]
        for opt, key in (("model", "Model"), ("y", "Y"), ("x", "X")):
            if opts.get(opt) != info.get(key):
                raise SystemExit(
                    f"실행 {idx}: 명령의 {opt}={opts.get(opt)!r} 와 출력의 {key}={info.get(key)!r} 가 다릅니다"
                )
        run = {
            "index": idx,
            "command": cmd,
            "model": int(info["Model"]),
            "n": int(info["Sample Size"]),
            "info": info,
            "blocks": p["blocks"],
            "product_terms": p["product_terms"],
            "notes": p["notes"],
        }
        if p["unparsed"]:
            run["unparsed"] = p["unparsed"]
        runs_out.append(run)
        stats["runs"].append((idx, len(p["blocks"]), len(p["unparsed"])))
    return {
        "schema": PROCESS_SCHEMA,
        "source": spv.name,
        "skipped_runs": skipped,
        "runs": runs_out,
    }


# ----------------------------------------------------------------------
# 분석 id (재현 패키지 신택스의 '* 분석 <id> 결과 해시 …' 주석)
# ----------------------------------------------------------------------

ANALYSIS_COMMENT_RE = re.compile(r"^\*\s*분석\s+([A-Za-z0-9_-]+)\s+결과 해시")
# 신택스 명령 첫 낱말 → .spv 명령 그룹 이름 (commandName). 표·PROCESS 출력을 내는 명령만.
OUTPUT_COMMANDS = {
    "FACTOR": "Factor Analysis",
    "REGRESSION": "Regression",
    "RELIABILITY": "Reliability",
    "DESCRIPTIVES": "Descriptives",
    "CORRELATIONS": "Correlations",
    "T-TEST": "T-Test",
    "FREQUENCIES": "Frequencies",
    "EXAMINE": "Explore",
    "ONEWAY": "Oneway",
    "CROSSTABS": "Crosstabs",
    "SHOW": "SHOW",
    "PROCESS": "Matrix",
}
# 표를 내지 않는 명령 (이 밖의 명령이 나오면 짝짓기를 믿을 수 없으므로 멈춘다)
SILENT_COMMANDS = frozenset({
    "GET", "DATASET", "SPLIT", "FILTER", "USE", "WEIGHT", "INSERT", "COMPUTE", "EXECUTE",
    "VARIABLE", "AGGREGATE", "SELECT", "RECODE", "VALUE", "MISSING", "FORMATS",
})


def read_analysis_commands(sps: Path) -> list[tuple[str | None, str]]:
    """.sps 의 출력 명령을 순서대로 (분석 id, .spv 명령 그룹 이름) 로.

    분석 id 는 바로 앞의 ``* 분석 <id> 결과 해시 …`` 주석 (repro 패키지 형식). 주석이 없으면 None.
    """
    text = sps.read_text(encoding="utf-8-sig")
    out: list[tuple[str | None, str]] = []
    current: str | None = None
    in_command = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if in_command:
            in_command = not line.endswith(".")
            continue
        if line.startswith("*"):
            m = ANALYSIS_COMMENT_RE.match(line)
            if m:
                current = m.group(1)
            continue
        word = line.split()[0].rstrip(".").upper()
        in_command = not line.endswith(".")
        if word in OUTPUT_COMMANDS:
            out.append((current, OUTPUT_COMMANDS[word]))
        elif word not in SILENT_COMMANDS:
            raise SystemExit(f"{sps.name}: 출력 여부를 모르는 명령 {word!r}")
    return out


def assign_analysis_ids(spss: dict, proc: dict, sps: Path) -> bool:
    """신택스 주석의 분석 id 를 표(``analysis``)와 PROCESS 실행(``analysis``)에 붙인다.

    명령 그룹 이름별로 k 번째 명령 ↔ k 번째 명령 그룹(command_index = k) 으로 짝짓는다.
    수가 다르면 멈춘다. 주석이 하나도 없으면(S1·S2 신택스) 아무것도 붙이지 않고 False.
    """
    commands = read_analysis_commands(sps)
    if not any(aid for aid, _ in commands):
        return False
    by_name: dict[str, list[str | None]] = {}
    for aid, name in commands:
        by_name.setdefault(name, []).append(aid)
    seen: dict[str, set[int]] = {}
    for table in spss["tables"]:
        seen.setdefault(table["command"], set()).add(table["command_index"])
    for name, indexes in seen.items():
        if name == "Matrix":
            continue
        if sorted(indexes) != list(range(1, len(by_name.get(name, [])) + 1)):
            raise SystemExit(f"명령 그룹 {name!r}: 출력 {len(indexes)}개와 신택스 명령 "
                             f"{len(by_name.get(name, []))}개가 맞지 않습니다")
    for name, ids in by_name.items():
        if name != "Matrix" and len(ids) != len(seen.get(name, ())):
            raise SystemExit(f"명령 그룹 {name!r}: 신택스 명령 {len(ids)}개에 출력이 {len(seen.get(name, ()))}개")
    for table in spss["tables"]:
        aid = by_name[table["command"]][table["command_index"] - 1]
        if aid is not None:
            table["analysis"] = aid
    process_ids = by_name.get("Matrix", [])
    if len(process_ids) != len(proc["runs"]):
        raise SystemExit(f"process 명령 {len(process_ids)}개와 실행 {len(proc['runs'])}개가 맞지 않습니다")
    for run, aid in zip(proc["runs"], process_ids):
        if aid is not None:
            run["analysis"] = aid
    return True


# ----------------------------------------------------------------------
# 개인 정보 검사 (쓰기 전에; tests/test_golden_bundles.py 도 같은 함수로 golden/ 전체를 검사)
# ----------------------------------------------------------------------

PRIVATE_MARKERS = ("내 드라이브", "Papers")
DRIVE_PATH_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]")
CD_COMMAND_RE = re.compile(r"(?im)^\s*CD\s+['\"]")


def private_findings(text: str) -> list[str]:
    """개인 경로의 흔적: 드라이브 문자 경로, '내 드라이브', 'Papers', 경로를 준 CD 명령."""
    found = [f"표지 {m!r}" for m in PRIVATE_MARKERS if m in text]
    found += [f"드라이브 경로 {m.group(0)!r} (위치 {m.start()})" for m in DRIVE_PATH_RE.finditer(text)]
    found += [f"CD 명령 (위치 {m.start()})" for m in CD_COMMAND_RE.finditer(text)]
    return found


# ----------------------------------------------------------------------
# 진입점
# ----------------------------------------------------------------------


def json_text(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1, allow_nan=False) + "\n"


def write_json(path: Path, data: dict) -> None:
    path.write_text(json_text(data), encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="SPSS .spv 에서 셀 단위 골든 기대값을 뽑는다.")
    ap.add_argument("spv", type=Path, help="SPSS 결과 파일 (.spv)")
    ap.add_argument("--out-dir", type=Path, required=True, help="JSON 을 쓸 폴더")
    ap.add_argument("--sps", type=Path, help="process 명령을 읽을 .sps (기본: out-dir 안의 *.sps 하나)")
    ap.add_argument("--pspp-output", default="pspp-output", help="pspp-output 실행 파일 경로")
    ap.add_argument("--no-display", action="store_true", help="pspp-output 없이 display 를 생략")
    args = ap.parse_args(argv)

    spv: Path = args.spv
    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    sps = args.sps
    if sps is None:
        candidates = sorted(out_dir.glob("*.sps"))
        if len(candidates) != 1:
            ap.error("--sps 를 지정하세요 (out-dir 안의 .sps 가 하나가 아님)")
        sps = candidates[0]

    pspp = None
    if not args.no_display:
        pspp = shutil.which(args.pspp_output)
        if pspp is None:
            ap.error(f"{args.pspp_output} 를 찾을 수 없습니다 (--no-display 로 display 없이 실행 가능)")

    st: dict = {"tables": 0, "cells": 0, "no_display": 0, "display_not_numeric": 0}
    spss = extract_spss(spv, pspp, st)
    pst: dict = {"runs": []}
    proc = extract_process(spv, sps, pst)
    with_ids = assign_analysis_ids(spss, proc, sps)
    # 쓰기 전에 개인 경로 흔적 검사 (하나라도 있으면 아무 파일도 쓰지 않고 멈춘다)
    for name, data in (("expected_spss.json", spss), ("expected_process.json", proc)):
        found = private_findings(json_text(data))
        if found:
            raise SystemExit(f"{name}: 개인 경로 흔적 {len(found)}개 — 쓰지 않음: {found[:5]}")
    write_json(out_dir / "expected_spss.json", spss)
    write_json(out_dir / "expected_process.json", proc)

    exact = sum(1 for t in spss["tables"] for c in t["cells"] if c["exact"])
    with_display = sum(1 for t in spss["tables"] for c in t["cells"] if "display" in c)
    print(f"[SPSS] 표 {st['tables']}개, 숫자 셀 {st['cells']}개 (정확 {exact}, 비정확 {st['cells'] - exact})")
    print(f"[SPSS] display 있음 {with_display}, 없음 {st['cells'] - with_display}"
          f" (짝 못 찾음 {st['no_display']}, 숫자 아닌 표시 {st['display_not_numeric']})")
    for key in ("skipped_members", "dump_failed"):
        if st.get(key):
            print(f"[SPSS] {key}: {st[key]}")
    total_unparsed = sum(u for _, _, u in pst["runs"])
    print(f"[PROCESS] 실행 {len(proc['runs'])}개, 건너뛴 출력 {len(proc['skipped_runs'])}개, "
          f"파싱 못 한 줄 {total_unparsed}개")
    for idx, nb, nu in pst["runs"]:
        print(f"[PROCESS]   run {idx:2d}: 블록 {nb}개, 파싱 못 한 줄 {nu}개")
    if with_ids:
        n_tables = sum(1 for t in spss["tables"] if "analysis" in t)
        n_runs = sum(1 for r in proc["runs"] if "analysis" in r)
        print(f"[분석 id] 표 {n_tables}개, PROCESS 실행 {n_runs}개에 신택스 주석의 분석 id 를 붙임")
    print("[개인 정보] 드라이브 경로·'내 드라이브'·'Papers'·CD 명령 없음")
    return 0


if __name__ == "__main__":
    sys.exit(main())
