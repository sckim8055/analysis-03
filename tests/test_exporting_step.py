"""T-18 step_data_to_xlsx 테스트 (dataprep.export.step_export 의 4개 시트, syn_a.sav 실제 자료)."""

from __future__ import annotations

import io
import json

import pytest
from dataprep import (
    AnalysisSample,
    ChangeLog,
    apply,
    read_sav,
    step_export,
    suggest_roles,
)
from exporting import step_data_to_xlsx
from exporting_helpers import FORBIDDEN_METADATA, INJECTIONS, load_xlsx, zip_parts
from golden_runner import SYN
from reporting.table import formula_like

SYN_A = SYN / "s1" / "syn_a.sav"


def _sheets() -> dict:
    upload, raw = read_sav(SYN_A)
    log = ChangeLog(raw, operator=INJECTIONS[2])
    for name, sug in suggest_roles(raw).items():
        if sug["role"] != "other":
            log.set_role(name, sug["role"])
        if sug["role"] == "item":
            log.set_scale(name, sug["scale_min"], sug["scale_max"])
    log.set_reverse("xa3", True, reason="역문항")
    log.exclude_row(2, INJECTIONS[1])
    log.exclude_row(5, INJECTIONS[0])
    snap = apply(raw, log)
    sample = AnalysisSample.confirm(snap)
    return step_export(
        snap, log,
        {"raw_sha256": upload.sha256, "sample_hash": sample.sample_hash, "memo": INJECTIONS[4],
         "created_at": "2026-11-29T00:00:00Z"},
    )


def _write(sheets, **kw) -> bytes:
    buf = io.BytesIO()
    step_data_to_xlsx(sheets, buf, **kw)
    return buf.getvalue()


def test_step_sheets_values_and_types():
    sheets = _sheets()
    data = _write(sheets)
    wb = load_xlsx(data)
    assert wb.sheetnames == ["data", "codebook", "changelog", "meta"]
    n_numeric = 0
    for name in wb.sheetnames:
        ws = wb[name]
        rows = sheets[name]
        assert ws.max_row == len(rows)
        for i, row in enumerate(rows, start=1):
            for j, value in enumerate(row, start=1):
                c = ws.cell(i, j)
                if value is None:
                    assert c.value is None
                elif isinstance(value, bool):
                    assert c.data_type == "b" and c.value is value
                elif isinstance(value, (int, float)):
                    n_numeric += 1
                    assert c.data_type == "n" and c.value == value and type(c.value) in (int, float)
                else:
                    if value == "":
                        assert c.value is None
                    else:
                        # T-43: 자료 그대로 + 수식 모양이면 quotePrefix
                        assert c.data_type == "s" and c.value == value, (name, i, j)
                        assert bool(c.quotePrefix) == formula_like(value), (name, i, j)
    assert n_numeric > 320 * 30
    ws = wb["data"]
    assert [c.value for c in ws[1]][:3] == ["row_id", "제외 사유", "id"]
    assert ws.cell(3, 1).value == 2 and ws.cell(3, 2).value == INJECTIONS[1] and ws.cell(3, 2).quotePrefix
    assert ws.cell(6, 2).value == INJECTIONS[0] and ws.cell(6, 2).quotePrefix
    assert ws.cell(3, 3).data_type == "n" and ws.cell(3, 3).value == 2.0
    cb = wb["codebook"]
    xa3 = next(r for r in cb.iter_rows(min_row=2) if r[0].value == "xa3")
    assert xa3[5].value is True and xa3[3].value == 1.0 and xa3[3].data_type == "n"
    assert json.loads(xa3[6].value) == json.loads(sheets["codebook"][[r[0] for r in sheets["codebook"]].index("xa3")][6])
    lg = wb["changelog"]
    assert lg.cell(2, 3).value == INJECTIONS[2] and lg.cell(2, 3).quotePrefix  # 작업자 '@SUM(1)'
    meta = {r[0].value: r[1].value for r in wb["meta"].iter_rows(min_row=2)}
    assert meta["memo"] == INJECTIONS[4]
    assert meta["rows"] == 320 and meta["excluded_rows"] == 2
    for name, part in zip_parts(data).items():
        if name.startswith("xl/worksheets/"):
            assert b"<f>" not in part and b"<f " not in part
        for bad in FORBIDDEN_METADATA:
            assert bad not in part, (name, bad)


def test_step_deterministic_and_errors():
    sheets = _sheets()
    assert _write(sheets) == _write(sheets)
    with pytest.raises(ValueError):
        _write({k: sheets[k] for k in ("codebook", "data", "changelog", "meta")})
    bad = dict(sheets)
    bad["meta"] = sheets["meta"] + [["x", float("nan")]]
    with pytest.raises(ValueError):
        _write(bad)
    bad["meta"] = sheets["meta"] + [["x", object()]]
    with pytest.raises(TypeError):
        _write(bad)
