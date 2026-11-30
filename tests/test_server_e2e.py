"""T-16b 끝에서 끝까지: fastapi TestClient + 테스트 PostgreSQL + 워커(run_once), 합성 세트 S1.

프로젝트 → syn_a.sav 업로드 → 역할·척도 → 표본 확정 → mapping 문서 → model 문서(모형 4 그래프) →
대응 → 가설 → 분석(신뢰도 2, 요인분석, 상관, 위계적 회귀, PROCESS 4 boot=1000, PROCESS 7 boot=1000)
→ worker.run_once() → 실행 → 표(렌더링한 칸 ↔ SPSS/PROCESS 기대값을 reporting 으로 표시한 것) →
가설 판정 → 수동 판정 → 내보내기(xlsx·docx·zip 을 다시 열어 실행의 수를 확인, 신택스 검사).

숫자 대조
- SPSS 표(신뢰도·요인분석·상관·회귀): 기존 엔진 테스트의 mapping 으로 우리 셀 주소 → expected_spss.json
  값을 얻고, 결과의 그 셀 값을 기대값으로 바꾼 사본을 같은 명세로 렌더링해 칸 문자열을 비교한다
  (기대값을 reporting 으로 표시한 문자열 = 우리 표의 문자열). 기본 허용 오차 대조(assert_golden)도 한다.
- PROCESS: 저장된 결과(표시 순서를 되돌린 것)를 golden_data_process.compare_run 으로 expected_process.json
  과 대조한다 (부트스트랩 열은 boot 수·난수가 달라 대조하지 않음 — 기존 규칙과 같음). 렌더링한 계수 칸은
  그 값의 reporting 표시와 비교한다 (PROCESS 토큰은 넷째 자리라 셋째 자리로 다시 반올림하면 이중 반올림).
"""

from __future__ import annotations

import copy
import io
import json
import zipfile

import docx
import openpyxl
import pyreadstat
import pytest
from golden_data_factor import FACTOR_RUNS
from golden_data_process import compare_run, runs
from golden_runner import assert_golden, assert_valid_result, expected_cell, load_expected
from reporting import numfmt
from reporting.catalog import apply_display_order, table_specs
from reporting.table import address, render
from server_fixtures import API, S1_SAV, api, fake_opener, migrated_schema, pg_dsn, pg_schema, store, upload_file  # noqa: F401
from test_descriptives import _corr_mapping
from test_factor import _factor_mapping
from test_process import COMPARED as PROCESS_COMPARED
from test_regression import EXCLUDED as REG_EXCLUDED
from test_regression import RUNS as REG_RUNS
from test_regression import _reg_mapping, _without_excluded
from test_reliability import _mapping as rel_mapping

import repro
from server.worker import make_worker
from statcore.process import derive_seed

REV = {"xa3": "xa3r", "m4": "m4r"}  # 우리 문항 이름 → 골든 이름 (뒤집은 문항)
BACK = {v: k for k, v in REV.items()}
S1_IV = ["xa1", "xa2", "xa3", "xa4", "xb1", "xb2", "xb3", "xb4", "xc1", "xc2", "xc3"]
SCALES = ["xa", "xb", "xc", "med", "wv", "yv"]
MAPPING_VARS = [
    ("xa", "independent", ["xa1", "xa2", "xa3", "xa4"], ["xa3"]),
    ("xb", "control", ["xb1", "xb2", "xb3", "xb4"], []),
    ("xc", "control", ["xc1", "xc2", "xc3"], []),
    ("med", "mediator", ["m1", "m2", "m3", "m4", "m5"], ["m4"]),
    ("wv", "moderator", ["w1", "w2", "w3", "w4"], []),
    ("yv", "dependent", ["y1", "y2", "y3", "y4", "y5"], []),
]
MODEL4_GRAPH = {
    "nodes": [{"id": "x", "role": "X", "variable": "xa", "label": "자기효능감"},
              {"id": "m", "role": "M", "variable": "med"},
              {"id": "y", "role": "Y", "variable": "yv"},
              {"id": "c1", "role": "COV", "variable": "xb"},
              {"id": "c2", "role": "COV", "variable": "xc"}],
    "paths": [{"source": "x", "target": "m"}, {"source": "m", "target": "y"}, {"source": "x", "target": "y"}],
}
# 골든 PROCESS 실행 1 (모형 4) 과 7 (모형 7) 의 옵션 — boot 만 1000 으로, seed 는 서버가 파생
PROCESS4 = {"type": "process", "model": 4, "y": "yv", "x": "xa", "m": ["med"], "cov": ["xb", "xc"],
            "total": True, "normal": True, "stand": True, "boot": 1000}
PROCESS7 = {"type": "process", "model": 7, "y": "yv", "x": "xa", "m": ["med"], "w": "wv", "cov": ["xb", "xc"],
            "center": 1, "moments": True, "boot": 1000}
ANALYSES = {
    "rel_xa": {"type": "reliability", "items": ["xa1", "xa2", "xa3", "xa4"], "reverse": ["xa3"], "scale_name": "xa"},
    "rel_med": {"type": "reliability", "items": ["m1", "m2", "m3", "m4", "m5"], "reverse": ["m4"],
                "scale_name": "med"},
    "efa_iv": {"type": "factor", "items": S1_IV, "reverse": ["xa3"]},
    "corr": {"type": "correlations", "variables": SCALES},
    "reg": {"type": "regression", "dv": "yv", "blocks": [["xa", "xb", "xc"], ["med"]]},
    "p4": PROCESS4,
    "p7": PROCESS7,
}


def _ok(resp, status=200):
    assert resp.status_code == status, (resp.status_code, resp.text[:2000])
    return resp.json()


def _golden_mapping(aid: str, result: dict) -> list:
    """(우리 주소, 기대 주소) 목록 — 기존 엔진 테스트의 mapping 을 우리 이름으로 되돌린 것."""
    if aid == "rel_xa":
        mapping = rel_mapping(1, ["xa1", "xa2", "xa3r", "xa4"])
    elif aid == "rel_med":
        mapping = rel_mapping(4, ["m1", "m2", "m3", "m4r", "m5"])
    elif aid == "efa_iv":
        names, _kw, k = FACTOR_RUNS["s1"][1]
        mapping = _factor_mapping(2, list(names), len(names), k)
    elif aid == "corr":
        mapping = _corr_mapping(SCALES)
    elif aid == "reg":
        _set, prefix, _dep, _blocks, tol, collin, durbin = REG_RUNS["s1_r1"]
        mapping = _without_excluded(_reg_mapping(result, prefix, tol=tol, collin=collin, durbin=durbin),
                                    REG_EXCLUDED["s1_r1"])
    else:
        raise KeyError(aid)
    return [((t, [BACK.get(x, x) for x in row], col), theirs) for (t, row, col), theirs in mapping]


def _renamed(result: dict) -> dict:
    out = copy.deepcopy(result)
    for t in out["tables"]:
        for c in t["cells"]:
            c["row"] = [REV.get(x, x) for x in c["row"]]
    return out


def _rendered_vs_expected(kind: str, result: dict, mapping: list, expected: dict) -> int:
    """기대값으로 바꾼 사본의 렌더링 = 우리 렌더링 (출처 주소가 mapping 에 있는 칸). 비교한 칸 수."""
    exp_by_addr = {address(t, row, col): expected_cell(expected, *theirs) for (t, row, col), theirs in mapping}
    sub = copy.deepcopy(result)
    for t in sub["tables"]:
        for c in t["cells"]:
            a = address(t["id"], c["row"], c["col"])
            if a in exp_by_addr:
                c["value"] = exp_by_addr[a]
    compared = 0
    for spec in table_specs(kind, result):
        ours, theirs = render(result, spec), render(sub, spec)
        for row_o, row_t in zip(ours.rows, theirs.rows, strict=True):
            for co, ct in zip(row_o.cells, row_t.cells, strict=True):
                if co.source in exp_by_addr:
                    assert co.text == ct.text, (co.source, co.text, ct.text)
                    compared += 1
    return compared


def _cells_by_source(tables: list[dict]) -> dict[str, str]:
    return {c["source"]: c["text"] for t in tables for row in t["rows"] for c in row if c["source"]}


def test_end_to_end_s1(api):
    # ---- 프로젝트, 업로드 -------------------------------------------------
    project = _ok(api.post(f"{API}/projects", json={"name": "S1 합성 세트"}), 201)
    pid = project["id"]
    up = _ok(upload_file(api, pid, S1_SAV, name="설문 원자료.sav"), 201)
    assert up["upload"]["original_name"] == "설문 원자료.sav" and up["upload"]["kind"] == "sav"
    assert up["structure"]["n_rows"] == 320
    raw_id = up["snapshot"]["id"]
    roles = up["structure"]["suggested_roles"]

    # ---- 역할·척도 (변경 기록 → 새 스냅숏) --------------------------------
    ops = []
    for name, sug in roles.items():
        if sug["role"] != "other":
            ops.append({"op": "set_role", "params": {"column": name, "role": sug["role"]}})
        if sug["role"] == "item":
            ops.append({"op": "set_scale", "params": {"column": name, "scale_min": sug["scale_min"],
                                                      "scale_max": sug["scale_max"]}})
    ch = _ok(api.post(f"{API}/projects/{pid}/snapshots/{raw_id}/changes", json={"operations": ops, "operator": "t"}), 201)
    sid = ch["snapshot_id"]
    assert sid != raw_id and ch["n_operations"] == len(ops)
    snap = _ok(api.get(f"{API}/projects/{pid}/snapshots/{sid}"))
    assert snap["base_snapshot_id"] == raw_id and len(snap["changes"]) == len(ops)
    assert snap["snapshot"]["parent_id"] == raw_id
    assert _ok(api.get(f"{API}/projects/{pid}/snapshots/{raw_id}"))["changes"] == []  # 원자료는 그대로
    page = _ok(api.get(f"{API}/projects/{pid}/snapshots/{sid}/rows", params={"offset": 310, "limit": 500}))
    assert page["total"] == 320 and len(page["rows"]) == 10 and page["rows"][0]["row_id"] == 311

    # ---- 표본 확정 ---------------------------------------------------------
    sample = _ok(api.post(f"{API}/projects/{pid}/snapshots/{sid}/confirm-sample", json={}))
    assert sample["confirmed"] is True and sample["n"] == 320

    # ---- mapping, model, 대응, 가설 ----------------------------------------
    mapping = {"sample_snapshot_id": sid, "variables": [
        {"name": n, "type": t, "sub_factors": [{"name": n, "items": [{"name": i, "reverse": i in rev} for i in items]}]}
        for n, t, items, rev in MAPPING_VARS]}
    mdoc = _ok(api.put(f"{API}/projects/{pid}/docs/mapping", json={"body": mapping}))
    assert mdoc["version"] == 1 and mdoc["created"] is True
    again = _ok(api.put(f"{API}/projects/{pid}/docs/mapping", json={"body": mapping}))
    assert again["version"] == 1 and again["created"] is False  # 같은 본문 → 새 버전 없음
    _ok(api.put(f"{API}/projects/{pid}/docs/model", json={"body": MODEL4_GRAPH}))
    assert [v["version"] for v in _ok(api.get(f"{API}/projects/{pid}/docs/model/versions"))["versions"]] == [1]
    match = _ok(api.post(f"{API}/projects/{pid}/model/match", json={"graph": MODEL4_GRAPH}))
    assert match["match"]["status"] == "matched" and match["match"]["model"] == 4
    assert match["match"]["arguments"]["cov"] == ["xb", "xc"]
    hyp = _ok(api.post(f"{API}/projects/{pid}/model/hypotheses", json={"graph": MODEL4_GRAPH}))
    hl = hyp["hypotheses"]
    assert hyp["merged_with_version"] is None
    assert [i["id"] for i in hl["items"]] == ["H1", "H2", "H3", "H4"]
    assert [i["kind"] for i in hl["items"]] == ["direct", "direct", "direct", "mediation"]
    hl["items"][1]["expected"] = "+"
    hdoc = _ok(api.put(f"{API}/projects/{pid}/docs/hypotheses", json={"body": {"hypotheses": hl}}))
    assert hdoc["version"] == 1
    merged = _ok(api.post(f"{API}/projects/{pid}/model/hypotheses", json={"graph": MODEL4_GRAPH}))
    assert merged["merged_with_version"] == 1 and merged["hypotheses"]["items"][1]["expected"] == "+"

    # ---- 분석 제출 ---------------------------------------------------------
    submitted = {}
    for aid, req in ANALYSES.items():
        out = _ok(api.post(f"{API}/projects/{pid}/analyses",
                           json={"sample_snapshot_id": sid, "analysis": {"id": aid, "request": req}}), 202)
        assert out["created"] is True and out["status"] == "pending" and out["job_id"] is not None
        submitted[aid] = out
    seed4 = submitted["p4"]["seed"]
    assert submitted["p4"]["seed_derived"] is True
    assert seed4 == 1 + derive_seed(int(project["project_seed"]), "p4") % (2**31 - 1)
    same = _ok(api.post(f"{API}/projects/{pid}/analyses",
                        json={"sample_snapshot_id": sid, "analysis": {"id": "p4", "request": PROCESS4}}), 202)
    assert same["run_id"] == submitted["p4"]["run_id"] and same["created"] is False
    assert same["job_id"] == submitted["p4"]["job_id"]  # 같은 요청 → 같은 실행, 새 작업 없음

    pending = _ok(api.get(f"{API}/projects/{pid}/runs/{submitted['reg']['run_id']}"))
    assert pending["run"]["status"] == "pending" and pending["result"] is None
    r = api.get(f"{API}/projects/{pid}/runs/{submitted['reg']['run_id']}/tables")
    assert r.status_code == 409 and r.json()["error"]["code"] == "run_not_finished"

    # ---- 워커 --------------------------------------------------------------
    worker = make_worker(api.store, worker_id="test-worker")
    done = 0
    while (job := worker.run_once()) is not None:
        assert job.status == "done", job.error
        done += 1
    assert done == len(ANALYSES)
    job = _ok(api.get(f"{API}/projects/{pid}/jobs/{submitted['p4']['job_id']}"))
    assert job["status"] == "done" and job["progress"] == job["total"] == 1000 and job["run_id"] == submitted["p4"]["run_id"]

    # ---- 실행 결과 ----------------------------------------------------------
    results = {}
    for aid, sub in submitted.items():
        body = _ok(api.get(f"{API}/projects/{pid}/runs/{sub['run_id']}"))
        assert body["run"]["status"] == "done"
        res = body["result"]
        assert_valid_result(res)
        assert res["status"] == "ok", res["messages"]
        assert res["inputs"]["sample_hash"] == sample["sample_hash"] == body["run"]["sample_sha256"]
        stored = body["run"]["request"]
        assert stored["analysis"]["id"] == aid and stored["mapping_version"] == 1
        assert [s["name"] for s in stored["scores"]] == SCALES
        assert body["display_order"]["table_ids"]
        results[aid] = (stored, apply_display_order(res, body["display_order"]))
    p4_req = results["p4"][0]["analysis"]["request"]
    assert p4_req["seed"] == seed4 and results["p4"][1]["inputs"]["seed"] == seed4  # 시드가 요청 안에 기록됨
    again = _ok(api.post(f"{API}/projects/{pid}/analyses",
                         json={"sample_snapshot_id": sid, "analysis": {"id": "p4", "request": p4_req}}), 202)
    assert again["run_id"] == submitted["p4"]["run_id"] and again["job_id"] is None and again["status"] == "done"

    # ---- 숫자 대조: SPSS ---------------------------------------------------
    expected = load_expected("s1")
    compared_rendered = {}
    for aid in ("rel_xa", "rel_med", "efa_iv", "corr", "reg"):
        res = results[aid][1]
        kind = ANALYSES[aid]["type"]
        mapping = _golden_mapping(aid, res)
        assert_golden(res, mapping, expected)
        compared_rendered[aid] = _rendered_vs_expected(kind, res, mapping, expected)
        assert compared_rendered[aid] > 0
        tables = _ok(api.get(f"{API}/projects/{pid}/runs/{submitted[aid]['run_id']}/tables"))
        assert tables["analysis_type"] == kind and tables["tables"] and tables["paragraphs"]
        ours = _cells_by_source(tables["tables"])
        local = {c.source: c.text for spec in table_specs(kind, res) for row in render(res, spec).rows
                 for c in row.cells if c.source}
        assert ours == local
    # T-41: 요인분석에 공통성 표·추출 제곱합 열이 더해져 대조 칸이 79 → 110
    assert compared_rendered == {"rel_xa": 18, "rel_med": 22, "efa_iv": 110, "corr": 21, "reg": 71}

    # ---- 숫자 대조: PROCESS -------------------------------------------------
    for aid, index in (("p4", 1), ("p7", 7)):
        res = results[aid][1]
        run = next(x for x in runs("s1") if x["index"] == index)
        stats = compare_run(res, run)
        assert stats.mismatches == [], stats.mismatches[:5]
        assert stats.compared == PROCESS_COMPARED[("s1", index)]
    tables = _ok(api.get(f"{API}/projects/{pid}/runs/{submitted['p4']['run_id']}/tables"))
    cells = _cells_by_source(tables["tables"])
    res4 = results["p4"][1]
    for src in ("eq_y_coefficients/xa/coeff", "eq_y_coefficients/med/coeff", "eq_m1_coefficients/xa/coeff",
                "eq_y_coefficients/med/se", "effects/direct/effect"):
        t, row, col = src.split("/")
        value = next(c["value"] for tb in res4["tables"] if tb["id"] == t for c in tb["cells"]
                     if c["row"] == [row] and c["col"] == col)
        # 값은 compare_run 으로 PROCESS 출력 토큰(넷째 자리)과 같음을 확인했다. 토큰을 다시 셋째 자리로
        # 반올림하면 이중 반올림이 되므로 (예: se 0.05549… → 토큰 .0555 → .056) 전체 정밀도 값의 표시와 비교한다.
        assert cells[src] == numfmt.fmt_stat(value, 3)
    assert any(p["text"].startswith("xa와 yv의 관계에서 med의 매개효과") for p in tables["paragraphs"])
    assert {v["id"] for v in tables["verdict_inputs"]} == {"H1", "H2", "H3", "H4"}
    t7 = _ok(api.get(f"{API}/projects/{pid}/runs/{submitted['p7']['run_id']}/tables"))
    assert any(t["title"] == "조절된 매개지수" for t in t7["tables"]) and t7["verdict_inputs"] == []

    # ---- 가설 판정, 수동 판정 ------------------------------------------------
    run_ids = [submitted[a]["run_id"] for a in ("p4", "p7", "reg")]
    ev = _ok(api.post(f"{API}/projects/{pid}/hypotheses/evaluate", json={"run_ids": run_ids}))
    by_id = {h["id"]: h for h in ev["results"]}
    assert all(h["run_id"] == submitted["p4"]["run_id"] for h in ev["results"])
    assert [by_id[h]["verdict"]["status"] for h in ("H1", "H2", "H3", "H4")] == ["supported"] * 4
    assert by_id["H4"]["verdict"]["evidence"] == ["indirect/ind1/effect", "indirect_boot/ind1/boot_llci",
                                                   "indirect_boot/ind1/boot_ulci"]
    assert (by_id["H4"]["method"], by_id["H4"]["multi_index_rule"]) == ("bootstrap", "any")  # 기본 기준
    assert by_id["H4"]["verdict"]["criterion"] == "bootstrap" and by_id["H1"]["method"] is None
    assert by_id["H1"]["paragraph"]["text"] == "따라서 가설 H1은 채택되었다."
    bad = api.post(f"{API}/projects/{pid}/hypotheses/H1/override", json={"status": "rejected", "reason": "  "})
    assert bad.status_code == 422
    missing = api.post(f"{API}/projects/{pid}/hypotheses/H9/override", json={"status": "rejected", "reason": "x"})
    assert missing.status_code == 404
    ov = _ok(api.post(f"{API}/projects/{pid}/hypotheses/H1/override",
                      json={"status": "rejected", "reason": "이론적 근거 재검토"}))
    # T-41: 수동 판정은 verdicts 문서 (가설 문서 버전은 그대로)
    assert ov["kind"] == "verdicts" and ov["version"] == 1 and ov["body"]["overrides"]["H1"]["reason"] == "이론적 근거 재검토"
    ev2 = _ok(api.post(f"{API}/projects/{pid}/hypotheses/evaluate", json={"run_ids": run_ids}))
    h1 = next(h for h in ev2["results"] if h["id"] == "H1")
    assert h1["verdict"]["status"] == "rejected" and h1["verdict"]["auto_status"] == "supported"
    assert ev2["hypotheses_version"] == 1 and ev2["verdicts_version"] == 1
    assert "연구자가 직접 정한 것" in h1["paragraph"]["text"]
    assert h1["verdict"]["decided_by"] == "user"
    # 매개 가설의 판정 기준을 Sobel 로 (PROCESS 4 는 normal=1 이라 정규이론 표가 있음)
    body = _ok(api.get(f"{API}/projects/{pid}/docs/hypotheses"))["body"]
    body["criteria"] = {"H4": {"method": "sobel", "multi_index_rule": "any"}}
    assert _ok(api.put(f"{API}/projects/{pid}/docs/hypotheses", json={"body": body}))["version"] == 2
    ev3 = _ok(api.post(f"{API}/projects/{pid}/hypotheses/evaluate", json={"run_ids": run_ids}))
    h4 = next(h for h in ev3["results"] if h["id"] == "H4")
    assert h4["method"] == "sobel" and h4["verdict"]["criterion"] == "sobel"
    assert h4["verdict"]["evidence"][-1] == "normal_theory/ind1/p"
    assert next(h for h in ev3["results"] if h["id"] == "H1")["verdict"]["status"] == "rejected"  # 수동 판정 유지
    t4 = _ok(api.get(f"{API}/projects/{pid}/runs/{submitted['p4']['run_id']}/tables"))
    assert next(v for v in t4["verdict_inputs"] if v["id"] == "H4")["method"] == "sobel"

    # ---- 내보내기 ----------------------------------------------------------
    export_ids = [submitted[a]["run_id"] for a in ("rel_xa", "corr", "reg", "p4")]
    x = api.post(f"{API}/projects/{pid}/exports/tables.xlsx", json={"run_ids": export_ids})
    assert x.status_code == 200 and x.headers["content-disposition"].startswith('attachment; filename="analysis03-')
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    values = {c.value for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None}
    alpha = next(c["value"] for t in results["rel_xa"][1]["tables"] if t["id"] == "reliability" for c in t["cells"]
                 if c["col"] == "alpha")
    assert alpha in values  # 숫자 셀은 전체 정밀도 값
    d = api.post(f"{API}/projects/{pid}/exports/tables.docx", json={"run_ids": export_ids})
    assert d.status_code == 200
    text = "\n".join(p.text for p in docx.Document(io.BytesIO(d.content)).paragraphs)
    assert "xa와 yv의 관계에서 med의 매개효과" in text
    doc_cells = {c.text for t in docx.Document(io.BytesIO(d.content)).tables for row in t.rows for c in row.cells}
    assert cells["eq_y_coefficients/xa/coeff"] in doc_cells
    z = api.post(f"{API}/projects/{pid}/exports/repro.zip", json={"run_ids": export_ids})
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip", z.text
    with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
        names = zf.namelist()
        syntax_name = next(n for n in names if n.endswith(".sps"))
        syntax = zf.read(syntax_name).decode("utf-8-sig")
        repro.validate_syntax(syntax)
        settings_json = json.loads(zf.read(next(n for n in names if n.endswith(".json"))))
        sav_name = next(n for n in names if n.endswith(".sav"))
        sav_bytes = zf.read(sav_name)
    assert f"/seed={seed4}" in syntax  # 파생 시드가 PROCESS 신택스에 그대로
    assert str(seed4) in json.dumps(settings_json)
    sav_path = api.tmp_path / "check.sav"
    sav_path.write_bytes(sav_bytes)
    data, _meta = pyreadstat.read_sav(str(sav_path), output_format="dict")
    assert len(next(iter(data.values()))) == 320
    xs = api.post(f"{API}/projects/{pid}/exports/tables.xlsx", json={"run_ids": [submitted["p7"]["run_id"]]})
    assert xs.status_code == 200
    step = api.get(f"{API}/projects/{pid}/snapshots/{sid}/export.xlsx")
    assert step.status_code == 200 and step.headers["content-disposition"].startswith("attachment;")
    assert openpyxl.load_workbook(io.BytesIO(step.content)).sheetnames == ["data", "codebook", "changelog", "meta"]

    # ---- 프로젝트 삭제 -------------------------------------------------------
    deleted = _ok(api.request("DELETE", f"{API}/projects/{pid}", headers={"Content-Type": "application/json"}))
    assert deleted["deleted"]["project"] == 1 and deleted["deleted"]["analysis_run"] == len(ANALYSES)
    assert api.get(f"{API}/projects/{pid}").status_code == 404


@pytest.fixture(autouse=True)
def _tmp(api, tmp_path):
    api.tmp_path = tmp_path
