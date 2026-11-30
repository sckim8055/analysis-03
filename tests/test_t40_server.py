"""T-40 끝에서 끝까지 (서버 + 테스트 PostgreSQL + worker.run_once): S1, 모형 7 그래프.

작업 상태(workspace)·업로드 목록·스냅숏 점검·변수 프로파일·범주 빈도·코드 제안·메타·템플릿, 계획 실행 뒤
결과 화면(검증 표시·SPSS 배치·선택 출력 묶음), 요인분석 문항 제거 제안, 측정 모형 확정(제외 문항이 점수와
기본 분석에서 빠지고 실행이 낡음으로 표시됨), 전체 보고서(빠진·낡은 실행 안내), 계획 재현 패키지(내용 해시).
응답마다 server.responses 의 문서 모형으로 검증한다 (OpenAPI 응답 스키마가 실제 응답과 맞는지).
"""

from __future__ import annotations

import io
import json
import zipfile

import docx
import openpyxl
from server_fixtures import API, S1_SAV, api, fake_opener, migrated_schema, pg_dsn, pg_schema, store, upload_file  # noqa: F401
from test_planner_server import GRAPH7
from test_server_e2e import MAPPING_VARS

from server import responses as R
from server.worker import make_worker
from statcore import serialize


def _ok(resp, status=200, model=None):
    assert resp.status_code == status, (resp.status_code, resp.text[:2000])
    body = resp.json()
    if model is not None:
        model.model_validate(body)
    return body


def _err(resp, status, code):
    assert resp.status_code == status, (resp.status_code, resp.text[:1000])
    body = resp.json()
    R.ErrorResponse.model_validate(body)
    assert body["error"]["code"] == code, body
    return body


def _drain(api) -> int:
    worker = make_worker(api.store, worker_id="t40-worker")
    n = 0
    while (job := worker.run_once()) is not None:
        assert job.status == "done", job.error
        n += 1
    return n


def _steps(ws) -> dict:
    return {s["step"]: s["state"] for s in ws["steps"]}


def test_t40_end_to_end(api):
    meta = _ok(api.get(f"{API}/meta"), model=R.Meta)
    assert meta["upload_kinds"] == ["csv", "sav", "xlsx"] and "measurement" in meta["doc_kinds"]
    assert meta["efa_thresholds"]["communality"] == {"default": 0.4, "min": 0.0, "max": 1.0}
    assert meta["efa_eigenvalue"] == {"default": 1.0, "min": 0.0, "max": 5.0}
    cat = _ok(api.get(f"{API}/templates"), model=R.TemplateCatalog)
    assert len(cat["templates"]) == 24 and cat["blank"]["id"] == "blank"

    pid = _ok(api.post(f"{API}/projects", json={"name": "T-40"}), 201, R.Project)["id"]
    P = f"{API}/projects/{pid}"
    ws0 = _ok(api.get(f"{P}/workspace"), model=R.Workspace)
    assert ws0["version"] is None and set(_steps(ws0).values()) == {"not_started"}

    # ---- 업로드·스냅숏 ------------------------------------------------------
    up = _ok(upload_file(api, pid, S1_SAV), 201, R.UploadIngest)
    raw_sid = up["snapshot"]["id"]
    ws1 = _ok(api.get(f"{P}/workspace"), model=R.Workspace)
    assert ws1["current_snapshot_id"] == raw_sid and ws1["upload_id"] == up["upload"]["id"]
    assert _steps(ws1)[1] == "done"
    ups = _ok(api.get(f"{P}/uploads"), model=R.UploadList)["uploads"]
    assert [(u["id"], u["snapshot_id"], u["original_name"]) for u in ups] == [(up["upload"]["id"], raw_sid,
                                                                              "syn_a.sav")]
    detail = _ok(api.get(f"{P}/uploads/{up['upload']['id']}"), model=R.UploadDetail)
    assert detail["structure"]["suggested_roles"] == up["structure"]["suggested_roles"]
    ops = []
    for name, sug in up["structure"]["suggested_roles"].items():
        if sug["role"] != "other":
            ops.append({"op": "set_role", "params": {"column": name, "role": sug["role"]}})
        if sug["role"] == "item":
            ops.append({"op": "set_scale", "params": {"column": name, "scale_min": sug["scale_min"],
                                                      "scale_max": sug["scale_max"]}})
    ch = _ok(api.post(f"{P}/snapshots/{raw_sid}/changes", json={"operations": ops}), 201, R.ChangesResult)
    sid = str(ch["snapshot_id"])
    rc = ch["issues"]["reverse_candidates"]
    assert rc and all(c["r_text"].startswith(("-.", ".")) and len(c["r_text"].split(".")[1]) == 3 for c in rc)
    snap = _ok(api.get(f"{P}/snapshots/{sid}", params={"small_group_threshold": 300}), model=R.SnapshotDetail)
    assert snap["small_group_threshold"] == 300 and snap["small_groups"] and snap["issues"]["reverse_candidates"] == rc
    _err(api.get(f"{P}/snapshots/{sid}", params={"small_group_threshold": 0}), 422, "invalid_request")
    prof = _ok(api.get(f"{P}/snapshots/{sid}/profile", params={"column": "xa1"}), model=R.ProfilePage)
    p1 = prof["profiles"][0]
    assert p1["column"] == "xa1" and p1["missing"] == 0 and sum(f["count"] for f in p1["frequencies"]) == p1["n"]
    page = _ok(api.get(f"{P}/snapshots/{sid}/profile", params={"offset": 2, "limit": 3}), model=R.ProfilePage)
    assert [p["column"] for p in page["profiles"]] == snap["columns"][2:5]
    _err(api.get(f"{P}/snapshots/{sid}/profile", params={"column": "nope"}), 422, "unknown_column")
    cats = _ok(api.get(f"{P}/snapshots/{sid}/categories", params={"threshold": 100}), model=R.CategoryList)
    assert {v["column"] for v in cats["variables"]} >= {"gender", "region"}
    region = next(v for v in cats["variables"] if v["column"] == "region")
    assert sum(c["count"] for c in region["categories"]) == region["n"] - region["missing"]
    cs = _ok(api.get(f"{P}/snapshots/{sid}/code-suggestion", params={"column": "gender"}), model=R.CodeSuggestion)
    assert cs["suggestion"] == [] and cs["numeric_values"] == 2  # 숫자 코드는 제안하지 않음
    ws2 = _ok(api.get(f"{P}/workspace"), model=R.Workspace)
    assert ws2["current_snapshot_id"] == sid and ws2["upload_id"] == up["upload"]["id"]  # 계통의 업로드

    conf = _ok(api.post(f"{P}/snapshots/{sid}/confirm-sample", json={}), model=R.ConfirmSample)
    assert conf["confirmed"] and conf["confirmed_at"]
    again = _ok(api.post(f"{P}/snapshots/{sid}/confirm-sample", json={}), model=R.ConfirmSample)
    assert again["confirmed_at"] == conf["confirmed_at"]
    ws3 = _ok(api.put(f"{P}/workspace", json={"steps": {"2": {"done": True}}}), model=R.Workspace)
    assert ws3["confirmed_sample"]["sample_hash"] == conf["sample_hash"] and ws3["confirmed_sample"]["n"] == conf["n"]
    assert _steps(ws3)[2] == "done" and _steps(ws3)[3] == "done" and _steps(ws3)[4] == "not_started"
    _err(api.put(f"{P}/workspace", json={"current_snapshot_id": "00000000-0000-0000-0000-000000000001"}), 404,
         "not_found")
    _err(api.put(f"{P}/workspace", json={"steps": {"10": {"done": True}}}), 422, "invalid_request")

    # ---- 문서·계획·실행 -----------------------------------------------------
    mapping = {"sample_snapshot_id": sid, "variables": [
        {"name": n, "type": t, "sub_factors": [{"name": n, "items": [{"name": i, "reverse": i in rev} for i in items]}]}
        for n, t, items, rev in MAPPING_VARS]}
    mdoc = _ok(api.put(f"{P}/docs/mapping", json={"body": mapping}), model=R.DocPutResult)
    _ok(api.put(f"{P}/docs/model", json={"body": GRAPH7}), model=R.DocPutResult)
    hl = _ok(api.post(f"{P}/model/hypotheses", json={"graph": GRAPH7}), model=R.HypothesesResponse)["hypotheses"]
    _ok(api.put(f"{P}/docs/hypotheses", json={"body": {"hypotheses": hl}}), model=R.DocPutResult)
    plan = _ok(api.post(f"{P}/plan", json={"settings": {"boot": 1000}}), model=R.DocPutResult)["body"]
    assert plan["sources"]["measurement"] is None
    run = _ok(api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid}), 202, R.PlanRunResult)
    assert _steps(_ok(api.get(f"{P}/workspace")))[8] == "not_started"
    assert _drain(api) == len(plan["analyses"])
    status = _ok(api.get(f"{P}/plan/status"), model=R.PlanStatus)
    assert not any(a["stale"] for a in status["analyses"])
    ws4 = _ok(api.get(f"{P}/workspace"), model=R.Workspace)
    assert _steps(ws4)[8] == "done" and _steps(ws4)[5] == "not_started"
    rid = {a: v["run_id"] for a, v in run["analyses"].items()}
    by_purpose = {}
    for a in plan["analyses"]:
        by_purpose.setdefault(a["purpose"], []).append(a["id"])

    # ---- 결과 화면 ----------------------------------------------------------
    t1 = _ok(api.get(f"{P}/runs/{rid['A001']}/tables"), model=R.RunTables)
    assert t1["spss_layout"] is False and t1["verification"]["status"] in ("verified", "unverified")
    assert [b["block"] for b in t1["output_blocks"]] == ["direct", "indirect", "conditional_effects", "index"]
    boot = next(t for t in t1["tables"] if t["title"] == "간접효과의 부트스트랩 신뢰구간")
    if t1["verification"]["status"] == "verified":
        assert boot["verification"]["status"] == "unverified"
        assert any("verification" in c for row in boot["rows"] for c in row)
    assert "indirect" in boot["blocks"]
    _err(api.get(f"{P}/runs/{rid['A001']}/spss-layout"), 404, "no_spss_layout")
    rel_id = by_purpose["reliability"][0]
    trel = _ok(api.get(f"{P}/runs/{rid[rel_id]}/tables"), model=R.RunTables)
    assert trel["spss_layout"] is True and trel["output_blocks"] == []
    lay = _ok(api.get(f"{P}/runs/{rid[rel_id]}/spss-layout"), model=R.SpssLayoutResponse)
    assert lay["layouts"][0]["title"] == "항목 총계 통계" and lay["layouts"][0]["correspondence"]

    # ---- 요인분석 제안 -------------------------------------------------------
    fac = next(a for a in plan["analyses"] if a["purpose"] == "factor" and "xa1" in a["request"]["items"])
    sug = _ok(api.post(f"{P}/efa/suggest", json={"run_id": str(rid[fac["id"]])}), model=R.EfaSuggestion)
    assert sug["status"] == "ok" and sug["mapping_version"] == mdoc["version"] and sug["applied"] is False
    sug2 = _ok(api.post(f"{P}/efa/suggest", json={"run_id": str(rid[fac["id"]]),
                                                  "thresholds": {"communality": 0.7}}), model=R.EfaSuggestion)
    assert sug2["suggestion"] is not None and sug2["suggestion"]["rule"] == "low_communality"
    _err(api.post(f"{P}/efa/suggest", json={"run_id": str(rid["A001"])}), 422, "not_factor_run")
    _err(api.post(f"{P}/efa/suggest", json={"run_id": str(rid[fac["id"]]), "thresholds": {"loading": 1.1}}),
         422, "invalid_thresholds")

    # ---- 보고서 (측정 모형 전: 모두 끝남) -------------------------------------
    rep = api.post(f"{P}/exports/report.docx", json={})
    assert rep.status_code == 200 and rep.headers["x-report-missing"] == "0"
    d = docx.Document(io.BytesIO(rep.content))
    paras = [p.text for p in d.paragraphs]
    assert paras[0] == "분석 결과 보고서" and paras[1].startswith("빠진 분석 없음")
    heads = [p for p in paras if p in ("표본 특성", "측정도구의 타당도와 신뢰도", "기술통계와 상관관계", "가설 검증",
                                      "가설 검증 결과 요약")]
    assert heads == ["표본 특성", "측정도구의 타당도와 신뢰도", "기술통계와 상관관계", "가설 검증", "가설 검증 결과 요약"]
    assert any(p.startswith("<표 1> 조사대상자의 일반적 특성") for p in paras)
    assert any(r.italic for p in d.paragraphs for r in p.runs)
    summary = d.tables[-1]
    assert [c.text for c in summary.rows[0].cells] == ["가설", "경로", "판정", "근거 통계", "비고"]
    assert len(summary.rows) == 1 + len(hl["items"])
    xl = api.post(f"{P}/exports/report.xlsx", json={"sections": ["summary"]})
    assert xl.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xl.content))
    assert wb.sheetnames == ["안내", "표 1"] and wb["표 1"]["A1"].value == "<표 1> 가설 검증 결과 요약"
    _err(api.post(f"{P}/exports/report.docx", json={"sections": ["nope"]}), 422, "invalid_request")

    # ---- 측정 모형 확정 -------------------------------------------------------
    rel_xa = next(a for a in plan["analyses"] if a["purpose"] == "reliability" and a["request"]["scale_name"] == "xa")
    mbody = {"sample_snapshot_id": sid, "mapping_version": mdoc["version"],
             "scope": {"mode": "pooled"}, "extraction": {"rule": "eigen", "min_eigenvalue": 1.0},
             "thresholds": {"communality": 0.4}, "excluded": [{"item": "xa3", "reason": "교차적재"}],
             "efa_run_ids": [str(rid[fac["id"]])], "reliability_run_ids": [str(rid[rel_xa["id"]])]}
    _err(api.put(f"{P}/docs/measurement", json={"body": {**mbody, "excluded": [{"item": "zz", "reason": "x"}]}}),
         422, "excluded_item_unknown")
    _err(api.put(f"{P}/docs/measurement", json={"body": {**mbody, "efa_run_ids": [str(rid["A001"])]}}),
         422, "run_not_usable")
    _err(api.put(f"{P}/docs/measurement", json={"body": {**mbody, "mapping_version": 99}}), 422,
         "mapping_version_unknown")
    _err(api.put(f"{P}/docs/measurement", json={"body": {**mbody, "item_counts": []}}), 422, "invalid_document")
    mm = _ok(api.put(f"{P}/docs/measurement", json={"body": mbody}), model=R.DocPutResult)
    xa_counts = mm["body"]["item_counts"][0]
    assert (xa_counts["initial"], xa_counts["final"]) == (4, 3)
    assert mm["body"]["thresholds"]["loading"] == 0.5
    stale = _ok(api.get(f"{P}/plan/status"), model=R.PlanStatus)
    assert "measurement" in stale["plan_outdated"]
    assert all("measurement_changed" in a["stale_reasons"] for a in stale["analyses"])
    ws5 = _ok(api.get(f"{P}/workspace"), model=R.Workspace)
    assert _steps(ws5)[5] == "done" and _steps(ws5)[8] == "stale" and ws5["measurement_effective"]
    assert next(s for s in ws5["steps"] if s["step"] == 8)["label"] == "재실행 필요"
    refused = api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid})
    _err(refused, 409, "plan_stale")
    stale_rep = api.post(f"{P}/exports/report.docx", json={})
    assert stale_rep.status_code == 200 and int(stale_rep.headers["x-report-missing"]) == len(plan["analyses"])
    sp = [p.text for p in docx.Document(io.BytesIO(stale_rep.content)).paragraphs]
    assert sp[1].startswith("보고서에 넣지 않은 분석") and any("재실행 필요" in p for p in sp)

    # 새 계획: 제외 문항이 점수·신뢰도·요인분석·Harman 에서 빠진다
    plan2 = _ok(api.post(f"{P}/plan", json={"settings": {"boot": 1000}}), model=R.DocPutResult)["body"]
    assert plan2["sources"]["measurement"]["version"] == mm["version"]
    for a in plan2["analyses"]:
        assert "xa3" not in (a["request"].get("items") or []), a["id"]
    run2 = _ok(api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid, "which": "hypotheses"}), 202)
    _drain(api)
    r2 = _ok(api.get(f"{P}/runs/{run2['analyses']['A001']['run_id']}"), model=R.RunDetail)["run"]
    assert r2["request"]["measurement_version"] == mm["version"]
    assert next(s for s in r2["request"]["scores"] if s["name"] == "xa")["items"] == ["xa1", "xa2", "xa4"]
    st2 = _ok(api.get(f"{P}/plan/status"), model=R.PlanStatus)
    hyp_items = [a for a in st2["analyses"] if a["section"] == "hypotheses"]
    assert all(a["status"] == "done" and not a["stale"] for a in hyp_items)
    sub = _ok(api.post(f"{P}/analyses", json={"sample_snapshot_id": sid, "analysis": {
        "id": "adhoc", "request": {"type": "descriptives", "variables": ["xa"]}}}), 202, R.SubmitResult)
    assert sub["measurement_version"] == mm["version"]

    # ---- 계획 재현 패키지: 끝난 실행만, 빠진 것은 README, 내용 해시 ------------
    z = api.post(f"{P}/exports/plan-repro.zip", json={})
    assert z.status_code == 200, z.text
    n_std = sum(1 for a in plan2["analyses"] if a["section"] == "standard")
    assert z.headers["x-report-missing"] == str(n_std)
    with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
        readme = zf.read("README.txt").decode("utf-8-sig")
        settings_json = json.loads(zf.read("settings.json"))
    assert "이 패키지에 넣지 않은 분석" in readme and "S001" in readme and "statcore.serialize.result_hash" in readme
    res = _ok(api.get(f"{P}/runs/{run2['analyses']['A001']['run_id']}"))["result"]
    hashes = {a["id"]: a["result_hash"] for a in settings_json["analyses"]}
    assert hashes["A001"] == serialize.result_hash(res)
    assert hashes["A001"] != "sha256:" + r2["result_sha256"]  # 저장 바이트 해시(환경 포함)와 다름
    zr = api.post(f"{P}/exports/repro.zip", json={"run_ids": [run2["analyses"]["A001"]["run_id"]]})
    with zipfile.ZipFile(io.BytesIO(zr.content)) as zf:
        assert json.loads(zf.read("settings.json"))["analyses"][0]["result_hash"] == serialize.result_hash(res)


def test_t40_comparison_sizes_from_sample(api):
    from test_planner_server import _setup

    pid, sid = _setup(api)
    P = f"{API}/projects/{pid}"
    plan = _ok(api.post(f"{P}/plan", json={"settings": {"boot": 1000, "comparison_group": "gender"}}))["body"]
    sizes = plan["settings"]["comparison_sizes"]
    snap = _ok(api.get(f"{P}/snapshots/{sid}/categories", params={"column": "gender"}))
    assert sizes == {str(int(c["value"])): c["count"] for c in snap["variables"][0]["categories"]}
    codes = {i["code"] for i in plan["issues"]}
    assert "comparison_sizes_missing" not in codes and "group_too_small" not in codes
