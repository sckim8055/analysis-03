"""T-18 SPSS 배치 시트 테스트 (항목 총계 통계, 회귀 계수, 기술통계).

골든 대조: 배치의 칸마다 (행 이름표, 열 머리글) 을 SPSS 기대 표의 (row, col) 로 보고, 시트에 쓴
값을 SPSS 22 값과 기본 허용 오차로 비교한다 (배치가 SPSS 피벗 표와 같은 자리에 같은 값을 놓는지).
시트의 값은 결과 셀과 비트까지 같음을 따로 확인하므로, 결과 셀로 assert_golden 을 부른다.

대상 기대 표 (모든 수치 셀을 덮는다; 제외는 EXCLUDED 에 이유와 함께)
- S1 reliability#1~4/item_total_statistics#1, S2 reliability#1~2/item_total_statistics#1
- S1 regression#1~3/coefficients#1, S2 regression#1/coefficients#1
  (S1 regression#3 은 /STATISTICS 에 TOL 이 없어 공선성 열 없는 배치를 쓴다)
- S1·S2 descriptives#1/descriptive_statistics#1
그 밖의 기대 표: 이 티켓의 대상이 아니다 (SPSS 배치는 위 세 분석만 제공; 각 통계 티켓이 대조).
"""

from __future__ import annotations

import io
import struct

import pytest
from exporting import (
    coefficients_layout,
    descriptives_layout,
    item_total_layout,
    spss_layout_to_xlsx,
)
from exporting.spss_layout import (
    MAPPING_HEADER,
    NOT_IN_LAYOUT,
    LayoutRow,
    SpssLayout,
    layout_cell_ref,
)
from exporting_helpers import (
    REGRESSION_RUNS,
    RELIABILITY_RUNS,
    SPEC_FUNCS,
    descriptives_result,
    load_xlsx,
    regression_result,
    reliability_result,
    source_cell,
)
from golden_runner import assert_golden, load_expected, uncovered_expected
from reporting.table import render


def _bits(x) -> bytes:
    return struct.pack("<d", float(x))


def _cases():
    out = {}
    for key, (s, *_rest, labels, index) in RELIABILITY_RUNS.items():
        out[f"alpha_{key}"] = (
            s, lambda k=key, lb=labels: item_total_layout(reliability_result(k), lb),
            lambda k=key: reliability_result(k), f"reliability#{index}/item_total_statistics#1",
        )
    for key, (s, index, _dep, _blocks, tol) in REGRESSION_RUNS.items():
        out[f"reg_{key}"] = (
            s, lambda k=key, t=tol: coefficients_layout(regression_result(k), collinearity=t),
            lambda k=key: regression_result(k), f"regression#{index}/coefficients#1",
        )
    for s in ("s1", "s2"):
        out[f"desc_{s}"] = (
            s, lambda x=s: descriptives_layout(descriptives_result(x)),
            lambda x=s: descriptives_result(x), "descriptives#1/descriptive_statistics#1",
        )
    return out


CASES = _cases()

# 대조 대상 표 안에서 제외한 셀과 이유
EXCLUDED = {key: [] for key in CASES}
for _s in ("s1", "s2"):
    # 유효한 N(목록별): descriptives 결과에 목록별 N 셀이 없다 (분석 표본에 결측이 없어 각 변수의 N 과
    # 같음; 제품은 결측 없는 분석 표본만 받는다). 배치에 행을 넣지 않았다.
    EXCLUDED[f"desc_{_s}"] = [("descriptives#1/descriptive_statistics#1", ("유효한 N(목록별)",), ("N", "통계"))]

# 비교한 셀 수 (배치에서 주소가 있는 칸 수)
COMPARED = {
    "alpha_s1_xa": 16, "alpha_s1_xa_raw": 16, "alpha_s1_xc": 12, "alpha_s1_med": 20,
    "alpha_s2_pv": 16, "alpha_s2_ybv": 12,
    "reg_s1_r1": 57, "reg_s1_r2": 54, "reg_s1_r3": 42, "reg_s2_r1": 29,
    "desc_s1": 54, "desc_s2": 27,
}


def _mapping(layout: SpssLayout, expected_table: str) -> list:
    mapping = []
    for row in layout.rows:
        for j, addr in enumerate(row.cells):
            if addr is None:
                continue
            table_id, row_text, col = addr.split("/")
            mapping.append(((table_id, row_text.split("."), col), (expected_table, list(row.labels), list(layout.column_headers[j]))))
    return mapping


def _write(result, layout, **kw) -> bytes:
    buf = io.BytesIO()
    spss_layout_to_xlsx(result, layout, buf, **kw)
    return buf.getvalue()


@pytest.mark.parametrize("key", list(CASES))
def test_layout_golden(key):
    set_name, make_layout, get_result, expected_table = CASES[key]
    result = get_result()
    layout = make_layout()
    expected = load_expected(set_name)
    mapping = _mapping(layout, expected_table)
    assert len(mapping) == COMPARED[key]
    assert_golden(result, mapping, expected)
    assert uncovered_expected(expected, [expected_table], mapping) == EXCLUDED[key]

    # 시트: 배치 자리마다 결과 셀 값 그대로 (비트까지), 주소 없는 칸은 비어 있다
    ws = load_xlsx(_write(result, layout)).worksheets[0]
    assert ws.title == layout.title and ws["A1"].value == layout.title
    for i, row in enumerate(layout.rows):
        for j, addr in enumerate(row.cells):
            c = ws[layout_cell_ref(layout, i, j)]
            if addr is None:
                assert c.value is None
                continue
            v = source_cell(result, addr)["value"]
            assert c.data_type == "n" and _bits(c.value) == _bits(v), addr
            assert c.number_format == "General"


def test_layout_header_and_labels_coefficients():
    res = regression_result("s1_r1")
    layout = coefficients_layout(res)
    ws = load_xlsx(_write(res, layout)).worksheets[0]
    assert [ws.cell(2, k).value for k in range(1, 10)] == [
        "모형", None, "비표준 계수", None, "표준 계수", "t", "유의수준", "공선성 통계", None,
    ]
    assert [ws.cell(3, k).value for k in range(1, 10)] == [
        None, None, "B", "표준 오차", "베타", None, None, "허용 오차", "VIF",
    ]
    merged = {str(r) for r in ws.merged_cells.ranges}
    assert {"A2:A3", "B2:B3", "C2:D2", "F2:F3", "G2:G3", "H2:I2"} <= merged
    # 모형 번호는 바뀔 때만 (피벗 표처럼), 변수 이름은 언제나
    assert [ws.cell(r, 1).value for r in range(4, 4 + len(layout.rows))] == [
        "1", None, None, None, "2", None, None, None, None,
    ]
    assert [ws.cell(r, 2).value for r in range(4, 9)] == ["(상수)", "xa", "xb", "xc", "(상수)"]
    assert ws["E4"].value is None  # 상수항의 베타
    assert layout_cell_ref(layout, 1, 2) == "E5"


def test_layout_single_level_headers():
    res = reliability_result("s1_xa")
    layout = item_total_layout(res, {"xa3": "xa3r"})
    ws = load_xlsx(_write(res, layout)).worksheets[0]
    assert [ws.cell(2, k).value for k in range(1, 6)] == [
        None, "항목 삭제 시 척도 평균", "항목 삭제 시 척도 분산", "수정된 항목 총계 상관", "항목 삭제 시 Cronbach의 알파",
    ]
    assert [ws.cell(r, 1).value for r in range(3, 7)] == ["xa1", "xa2", "xa3r", "xa4"]
    assert layout_cell_ref(layout, 0, 0) == "B3"


@pytest.mark.parametrize("key", ["reg_s1_r1", "alpha_s1_xa", "desc_s1"])
def test_mapping_sheet(key):
    _set, make_layout, get_result, _exp = CASES[key]
    result, layout = get_result(), make_layout()
    tables = [render(result, f(result)) for f in SPEC_FUNCS[result["analysis"]]]
    wb = load_xlsx(_write(result, layout, tables=tables))
    assert wb.sheetnames == [layout.title, "대응"]
    spss, mp = wb.worksheets
    assert tuple(c.value for c in mp[1]) == MAPPING_HEADER
    rows = list(mp.iter_rows(min_row=2, values_only=True))
    expected_rows = []
    for t in tables:
        for i, row in enumerate(t.rows, start=1):
            for j, cell in enumerate(row.cells):
                if cell.source is not None:
                    expected_rows.append((t.title, i, t.columns[j].header, cell.text, cell.source))
    assert [(r[0], r[1], r[3], r[4], r[5]) for r in rows] == expected_rows
    in_layout = 0
    for r in rows:
        source, ref = r[5], r[6]
        if ref == NOT_IN_LAYOUT:
            assert source not in layout.positions
            continue
        in_layout += 1
        assert ref == layout_cell_ref(layout, *layout.positions[source])
        v = source_cell(result, source)["value"]
        if v is None:
            assert spss[ref].value is None
        else:
            assert _bits(spss[ref].value) == _bits(v)
    assert in_layout > 0
    if key == "alpha_s1_xa":  # 신뢰도 통계 표(알파·문항 수)는 항목 총계 배치에 없다
        assert sum(r[6] == NOT_IN_LAYOUT for r in rows) == 2


def test_layout_validation_and_determinism():
    res = regression_result("s2_r1")
    layout = coefficients_layout(res)
    assert _write(res, layout) == _write(res, layout)
    with pytest.raises(ValueError):
        SpssLayout("x", ("a",), (("c",),), (LayoutRow(("r",), ("t/a/b", "t/a/c")),))
    with pytest.raises(ValueError):
        SpssLayout("x", ("a",), (("c",), ("d",)), (LayoutRow(("r",), ("t/a/b", "t/a/b")),))
    bad = SpssLayout("x", ("a",), (("c",),), (LayoutRow(("r",), ("coefficients/9.zz/b",)),))
    with pytest.raises(ValueError):
        _write(res, bad)
    err = {"status": "error", "messages": [{"level": "error", "code": "too_few_cases"}], "tables": []}
    with pytest.raises(ValueError):
        coefficients_layout(err)
    with pytest.raises(ValueError):
        _write(err, layout)
