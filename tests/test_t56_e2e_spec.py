"""T-56 E2E: 연기 시험의 기대값은 자료에서 계산한다 (tools/e2e_synthetic.py) — 저장소의 web/e2e/syn_a.e2e.json 이 syn_a.sav
에서 다시 계산한 것과 같은지, 넓은 합성 자료(320 × 80)를 만들 수 있는지."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pyreadstat

ROOT = Path(__file__).resolve().parents[1]
SYN_A = ROOT / "golden" / "synthetic" / "s1" / "syn_a.sav"


def _tool():
    spec = importlib.util.spec_from_file_location("e2e_synthetic", ROOT / "tools" / "e2e_synthetic.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_committed_spec_matches_fixture():
    tool = _tool()
    data, meta = pyreadstat.read_sav(str(SYN_A), output_format="dict")
    committed = json.loads((ROOT / "web" / "e2e" / "syn_a.e2e.json").read_text("utf-8"))
    assert committed == tool.spec_of(data, meta)
    assert committed["rows"] == 320 and committed["items"] == 25 and committed["reverse"] == ["xa3", "m4"]


def test_wide_dataset_320_by_80(tmp_path):
    tool = _tool()
    assert tool.main(["wide", str(tmp_path)]) == 0
    data, _meta = pyreadstat.read_sav(str(tmp_path / "syn_wide.sav"), output_format="dict")
    assert len(data) == 80 and all(len(v) == 320 for v in data.values())
    spec = json.loads((tmp_path / "syn_wide.sav.e2e.json").read_text("utf-8"))
    assert spec["columns"] == 80 and spec["items"] == 37 and "z" in spec["scales"]
