"""T-41 끝에서 끝까지 (서버 + 테스트 PostgreSQL + worker.run_once): S1.

- 다중 X (xa, xb) × M × Y 와 X × 두 Y (yv, wv): 모형 문서 저장, 하나의 가설 번호, 나눈 그래프마다 계획·실행·판정
- 열 변수 gender(코드 2)·agegrp(코드 3): 조절변수 종류를 서버가 정하고, 템플릿 6·7·11·12·23·24 를 채워 실행·판정
- 수동 판정·판정 기준은 verdicts 문서 (실행이 낡지 않음), 가설 순서·잠근 번호 → display_number (판정·보고서 요약표)
- 실행 기록과 비교 (plan/runs, tables?compare_to), 선택 분석만 실행 (analysis_ids)
- 프로젝트 설정 (소수 집단 기준, 요인분석 제안 기준값, 보고서 글꼴, 부트스트랩 기본값, Harman 기준, meta 기본값)
- SPSS 배치 표시 문자열·엑셀, 비교 집단 표 배치, 매핑표 엑셀·매핑 제안, 업로드 인코딩, 측정 모형 블록·작업 문서,
  문항 중복 매핑 거부, 단계 상태 (클린징 뒤 인구통계 작업은 2단계를 낡게 하지 않음)
응답은 server.responses 모형으로 검증한다.
"""

from __future__ import annotations

import io

import docx
import openpyxl
from server_fixtures import API, S1_SAV, api, fake_opener, migrated_schema, pg_dsn, pg_schema, store, upload_file  # noqa: F401
from test_server_e2e import MAPPING_VARS

from interpret.cells import read
from server import responses as R
from server.worker import make_worker

BOOT = {"boot": 1000}
TWO_X = {"nodes": [{"id": "xa", "role": "X", "variable": "xa"}, {"id": "xb", "role": "X", "variable": "xb"},
                   {"id": "m", "role": "M", "variable": "med"}, {"id": "y", "role": "Y", "variable": "yv"}],
         "paths": [{"source": "xa", "target": "m"}, {"source": "xb", "target": "m"}, {"source": "m", "target": "y"},
                   {"source": "xa", "target": "y"}, {"source": "xb", "target": "y"}]}
TWO_Y = {"nodes": [{"id": "x", "role": "X", "variable": "xa"}, {"id": "m", "role": "M", "variable": "med"},
                   {"id": "y1", "role": "Y", "variable": "yv"}, {"id": "y2", "role": "Y", "variable": "wv"}],
         "paths": [{"source": "x", "target": "m"}, {"source": "m", "target": "y1"}, {"source": "m", "target": "y2"},
                   {"source": "x", "target": "y1"}, {"source": "x", "target": "y2"}]}
MODEL4 = {"nodes": [{"id": "x", "role": "X", "variable": "xa"}, {"id": "m", "role": "M", "variable": "med"},
                    {"id": "y", "role": "Y", "variable": "yv"}],
          "paths": [{"source": "x", "target": "m"}, {"source": "m", "target": "y"}, {"source": "x", "target": "y"}]}
COLUMNS = [{"kind": "column", "name": "gender", "label": "성별", "type": "W"},
           {"kind": "column", "name": "agegrp", "label": "연령대", "type": "W"}]


def _ok(resp, status=200, model=None):
    assert resp.status_code == status, (resp.status_code, resp.text[:3000])
    body = resp.json()
    if model is not None:
        model.model_validate(body)
    return body


def _err(resp, status, code):
    assert resp.status_code == status, (resp.status_code, resp.text[:1000])
    body = resp.json()
    assert body["error"]["code"] == code, body
    return body


def _drain(api) -> int:
    worker = make_worker(api.store, worker_id="t41-worker")
    n = 0
    while (job := worker.run_once()) is not None:
        assert job.status == "done", job.error
        n += 1
    return n


def _role_ops(up) -> list[dict]:
    ops = []
    for name, sug in up["structure"]["suggested_roles"].items():
        if sug["role"] != "other":
            ops.append({"op": "set_role", "params": {"column": name, "role": sug["role"]}})
        if sug["role"] == "item":
            ops.append({"op": "set_scale", "params": {"column": name, "scale_min": sug["scale_min"],
                                                      "scale_max": sug["scale_max"]}})
    return ops


def _mapping(sid, columns=COLUMNS, sub_labels=False) -> dict:
    out = {"sample_snapshot_id": sid, "variables": [
        {"name": n, "type": t, "sub_factors": [{"name": n, "items": [{"name": i, "reverse": i in rev} for i in items]}]}
        for n, t, items, rev in MAPPING_VARS], "columns": list(columns)}
    return out


def _project(api, name="T-41") -> tuple[str, str, dict]:
    pid = _ok(api.post(f"{API}/projects", json={"name": name}), 201)["id"]
    up = _ok(upload_file(api, pid, S1_SAV), 201, R.UploadIngest)
    sid = str(_ok(api.post(f"{API}/projects/{pid}/snapshots/{up['snapshot']['id']}/changes",
                           json={"operations": _role_ops(up)}), 201)["snapshot_id"])
    assert _ok(api.post(f"{API}/projects/{pid}/snapshots/{sid}/confirm-sample", json={}))["confirmed"]
    return pid, sid, up


def _model_hyp(api, P, graph, **hyp_put):
    _ok(api.put(f"{P}/docs/model", json={"body": graph}), model=R.DocPutResult)
    hr = _ok(api.post(f"{P}/model/hypotheses", json={"graph": graph}), model=R.HypothesesResponse)
    assert hr["hypotheses"]["status"] == "ok", hr["hypotheses"]["errors"]
    _ok(api.put(f"{P}/docs/hypotheses", json={"body": {"hypotheses": hr["hypotheses"], **hyp_put}}))
    return hr


def _evidence_exists(api, P, h, results_cache):
    rid = h["run_id"]
    if rid not in results_cache:
        results_cache[rid] = _ok(api.get(f"{P}/runs/{rid}"))["result"]
    for addr in h["verdict"]["evidence"]:
        table, _, rest = addr.partition("/")
        row, _, col = rest.rpartition("/")
        assert read(results_cache[rid], table, row.split("."), col).ok, (h["id"], addr)


def _plan_run_evaluate(api, P, sid, settings=None):
    plan = _ok(api.post(f"{P}/plan", json={"settings": {**BOOT, **(settings or {})}}), model=R.PlanDocPutResult)["body"]
    _ok(api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid, "which": "hypotheses"}), 202, R.PlanRunResult)
    _drain(api)
    ev = _ok(api.post(f"{P}/hypotheses/evaluate", json={}), model=R.Evaluation)
    return plan, ev


def test_t41_multi_x_and_multi_y(api):
    pid, sid, _up = _project(api)
    P = f"{API}/projects/{pid}"
    _ok(api.put(f"{P}/docs/mapping", json={"body": _mapping(sid)}))
    # 지원하지 않는 다중 그래프는 저장 거부 (나눈 그래프에 직접효과가 없어 대응 없음)
    bad = {"nodes": TWO_X["nodes"], "paths": TWO_X["paths"][:3]}
    body = _err(api.put(f"{P}/docs/model", json={"body": bad}), 422, "model_not_supported")
    assert [e["status"] for e in body["error"]["detail"]["expansions"]] == ["no_match", "no_match"]
    match = _ok(api.post(f"{P}/model/match", json={"graph": TWO_X}), model=R.MatchResponse)
    assert match["supported"] is True and [e["x"] for e in match["expanded"]] == ["xa", "xb"]

    # ---- 2 X × 1 M × 1 Y ----------------------------------------------------
    hr = _model_hyp(api, P, TWO_X)
    items = hr["hypotheses"]["items"]
    assert [i["key"] for i in items] == ["direct:xa>y", "direct:xb>y", "direct:xa>m", "direct:xb>m", "direct:m>y",
                                         "mediation:xa>m>y", "mediation:xb>m>y"]
    assert [i["display_number"] for i in items] == [f"H{k}" for k in range(1, 8)]
    assert [i["expansion"]["x"] for i in items] == ["xa", "xb", "xa", "xb", "xa", "xa", "xb"]
    plan, ev = _plan_run_evaluate(api, P, sid)
    hyp_an = [a for a in plan["analyses"] if a["section"] == "hypotheses"]
    assert [(a["request"]["model"], a["request"]["x"], a["request"]["cov"]) for a in hyp_an] == [
        (4, "xa", ["xb"]), (4, "xb", ["xa"])]
    cache = {}
    for h in ev["results"]:
        assert h["verdict"]["status"] in ("supported", "rejected"), (h["id"], h["verdict"])
        assert h["display_number"] == h["id"]
        _evidence_exists(api, P, h, cache)
    by = {h["id"]: h for h in ev["results"]}
    assert by["H7"]["analysis_id"] == "A002" and by["H6"]["analysis_id"] == "A001"

    # ---- 1 X × 2 Y (같은 프로젝트에서 모형을 바꿈) ------------------------------
    hr2 = _model_hyp(api, P, TWO_Y)
    keys = [i["key"] for i in hr2["hypotheses"]["items"]]
    assert keys == ["direct:x>y1", "direct:x>y2", "direct:x>m", "direct:m>y1", "direct:m>y2", "mediation:x>m>y1",
                    "mediation:x>m>y2"]
    plan2, ev2 = _plan_run_evaluate(api, P, sid)
    hyp2 = [a for a in plan2["analyses"] if a["section"] == "hypotheses"]
    assert [(a["request"]["model"], a["request"]["y"]) for a in hyp2] == [(4, "yv"), (4, "wv")]
    for h in ev2["results"]:
        assert h["verdict"]["status"] in ("supported", "rejected"), (h["id"], h["verdict"])
        _evidence_exists(api, P, h, cache)
    assert plan2["match"]["status"] == "expanded"


def _template(cat, number):
    return next(t for t in cat["templates"] if t["number"] == number)


def _fill(graph: dict, variables: dict) -> dict:
    g = {**graph, "nodes": [{**n, "variable": variables[n["variable"]], "label": None} for n in graph["nodes"]]}
    return g


def test_t41_column_variables_and_templates(api):
    pid, sid, _up = _project(api)
    P = f"{API}/projects/{pid}"
    # 문항 중복·열 중복 거부 (10)
    twice = _mapping(sid)
    twice["variables"][1]["sub_factors"][0]["items"].append({"name": "xa1", "reverse": False})
    body = _err(api.put(f"{P}/docs/mapping", json={"body": twice}), 422, "item_mapped_twice")
    assert body["error"]["detail"] == {"item": "xa1", "places": ["xa/xa", "xb/xb"]}
    as_col = _mapping(sid, COLUMNS + [{"kind": "column", "name": "xa1", "type": "COV"}])
    body = _err(api.put(f"{P}/docs/mapping", json={"body": as_col}), 422, "item_mapped_twice")
    assert body["error"]["detail"]["places"] == ["xa/xa", "column:xa1"]
    _err(api.put(f"{P}/docs/mapping", json={"body": _mapping(sid, [{"kind": "column", "name": "agegrp",
                                                                     "type": "X"}])}),
         422, "column_not_dichotomous")
    _err(api.put(f"{P}/docs/mapping", json={"body": _mapping(sid, [{"kind": "column", "name": "nope",
                                                                     "type": "W"}])}), 422, "unknown_column")
    m = _ok(api.put(f"{P}/docs/mapping", json={"body": _mapping(sid)}), model=R.DocPutResult)
    derived = {c["name"]: c["derived"] for c in m["body"]["columns"]}
    assert derived["gender"] == {"codes": [1, 2], "n_codes": 2, "moderator_kind": "dichotomous",
                                 "reference_code": None}
    assert derived["agegrp"] == {"codes": [1, 2, 3], "n_codes": 3, "moderator_kind": "multicategorical",
                                 "reference_code": 1}
    # 보낸 derived 는 무시하고 다시 계산
    sent = _mapping(sid, [{**COLUMNS[0], "derived": {"codes": [9], "n_codes": 1, "moderator_kind": "continuous",
                                                     "reference_code": None}}])
    again = _ok(api.put(f"{P}/docs/mapping", json={"body": sent}))
    assert again["body"]["columns"][0]["derived"]["n_codes"] == 2
    _ok(api.put(f"{P}/docs/mapping", json={"body": _mapping(sid)}))

    cat = _ok(api.get(f"{API}/templates"), model=R.TemplateCatalog)
    cases = [(6, {"<X>": "xa", "<W>": "gender", "<Y>": "yv"}, "dichotomous"),
             (7, {"<X>": "xa", "<W>": "agegrp", "<Y>": "yv"}, "multicategorical"),
             (11, {"<X>": "xa", "<M1>": "med", "<W>": "gender", "<Y>": "yv"}, "dichotomous"),
             (12, {"<X>": "xa", "<M1>": "med", "<W>": "agegrp", "<Y>": "yv"}, "multicategorical"),
             (23, {"<X>": "xa", "<W>": "gender", "<Y>": "yv"}, "dichotomous")]
    cache = {}
    for number, variables, kind in cases:
        g = _fill(_template(cat, number)["graph"], variables)
        _model_hyp(api, P, g)
        plan, ev = _plan_run_evaluate(api, P, sid)
        codes = {i["code"] for i in plan["issues"]}
        assert "moderator_kind_assumed" not in codes, (number, plan["issues"])
        main = next(a for a in plan["analyses"] if a["section"] == "hypotheses")["request"]
        assert main["w"] == variables["<W>"]
        if kind == "multicategorical":
            assert main["mcw"] == 1 and "multicategorical_reference" in codes, number
            ref = next(i for i in plan["issues"] if i["code"] == "multicategorical_reference")
            assert ref["detail"]["reference_code"] == 1
        else:
            assert main["mcw"] == 0 and main["jn"] is False, number
        for h in ev["results"]:
            assert h["verdict"]["status"] in ("supported", "rejected"), (number, h["id"], h["verdict"])
            _evidence_exists(api, P, h, cache)
    # 템플릿 24: 집단별 회귀 (X → Y, 집단 변수 = 열 변수 G)
    _ok(api.put(f"{P}/docs/mapping", json={"body": _mapping(sid, [{"kind": "column", "name": "gender",
                                                                    "type": "G"}])}))
    g24 = _fill(_template(cat, 24)["graph"], {"<X>": "xa", "<Y>": "yv"})
    _model_hyp(api, P, g24)
    plan, ev = _plan_run_evaluate(api, P, sid, {"comparison_group": "gender"})
    assert [a["id"] for a in plan["analyses"] if a["section"] == "hypotheses"] == ["A001", "A001-g1", "A001-g2"]
    assert [g["verdict"]["status"] in ("supported", "rejected") for g in ev["results"][0]["groups"]] == [True, True]
    # 비교 집단 표 배치 (9): 전체 | gender = 1 | gender = 2 — 회귀 표는 12열을 넘어 차례로 쌓는다
    gt = _ok(api.get(f"{P}/plan/analyses/A001-g1/tables"), model=R.GroupTables)
    assert gt["analysis_id"] == "A001" and [b["label"] for b in gt["blocks"]] == ["전체", "gender = 1", "gender = 2"]
    assert [(t["layout"], t["reason"]) for t in gt["tables"]] == [("stacked", "too_wide")] * 2
    rel = next(a for a in plan["analyses"] if a["purpose"] == "reliability" and a["base"] is None)
    ids = [rel["id"]] + [a["id"] for a in plan["analyses"] if a["base"] == rel["id"]]
    _ok(api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid, "analysis_ids": ids}), 202)
    _drain(api)
    rt = _ok(api.get(f"{P}/plan/analyses/{rel['id']}/tables"), model=R.GroupTables)
    side = next(t for t in rt["tables"] if t["layout"] == "side_by_side")
    assert [b["label"] for b in side["blocks"]] == ["전체", "gender = 1", "gender = 2"]
    assert {c["run_id"] for row in side["rows"] for c in row if c["block"] is not None} == {
        b["run_id"] for b in rt["blocks"]}
    assert all(c["source"] for row in side["rows"] for c in row if c["block"] is not None)
    st = _ok(api.get(f"{P}/plan/analyses/A001/tables", params={"layout": "stacked"}), model=R.GroupTables)
    assert all(t["layout"] == "stacked" and len(t["tables"]) == 3 for t in st["tables"])
    _err(api.get(f"{P}/plan/analyses/A001/tables", params={"layout": "diagonal"}), 422, "invalid_request")
    _err(api.get(f"{P}/plan/analyses/Z9/tables"), 404, "not_found")
    rep = api.post(f"{P}/exports/report.docx", json={"sections": ["measurement"]})
    assert rep.status_code == 200
    heads = [[c.text for c in t.rows[0].cells] for t in docx.Document(io.BytesIO(rep.content)).tables]
    assert any(any(h.startswith("gender = 2 ") for h in row) for row in heads), heads  # 나란히 놓은 열 블록


def test_t41_verdicts_order_history_compare(api):
    pid, sid, _up = _project(api)
    P = f"{API}/projects/{pid}"
    _ok(api.put(f"{P}/docs/mapping", json={"body": _mapping(sid)}))
    _model_hyp(api, P, MODEL4)
    plan, ev = _plan_run_evaluate(api, P, sid)
    status0 = _ok(api.get(f"{P}/plan/status"), model=R.PlanStatus)
    assert not any(a["stale"] for a in status0["analyses"] if a["status"] == "done")
    hyp_v = _ok(api.get(f"{P}/docs/hypotheses"))["version"]

    # 수동 판정 → verdicts (가설 문서·실행 그대로)
    ov = _ok(api.post(f"{P}/hypotheses/H1/override", json={"status": "rejected", "reason": "검토"}),
             model=R.VerdictsDocPutResult)
    assert ov["kind"] == "verdicts" and _ok(api.get(f"{P}/docs/hypotheses"))["version"] == hyp_v
    st1 = _ok(api.get(f"{P}/plan/status"), model=R.PlanStatus)
    assert st1["plan_outdated"] == [] and st1["docs_changed"] == ["verdicts"]
    assert not any(a["stale"] for a in st1["analyses"] if a["status"] == "done")
    # 요청을 바꾸지 않는 기준 (모형 4 의 Sobel): 낡지 않고 다시 실행하지 않고 판정
    _ok(api.post(f"{P}/hypotheses/H4/criterion", json={"method": "sobel"}), model=R.VerdictsDocPutResult)
    ev2 = _ok(api.post(f"{P}/hypotheses/evaluate", json={}), model=R.Evaluation)
    h4 = next(h for h in ev2["results"] if h["id"] == "H4")
    assert h4["criterion"] == "sobel" and h4["verdict"]["evidence"][-1] == "normal_theory/ind1/p"
    assert next(h for h in ev2["results"] if h["id"] == "H1")["verdict"]["decided_by"] == "user"
    assert ev2["verdicts_version"] == 2 and ev2["hypotheses_version"] == hyp_v
    assert not any(a["stale"] for a in _ok(api.get(f"{P}/plan/status"))["analyses"] if a["status"] == "done")
    _err(api.post(f"{P}/hypotheses/H1/criterion", json={"method": "sobel"}), 422, "invalid_criterion")
    _err(api.post(f"{P}/hypotheses/H9/criterion", json={}), 404, "not_found")
    # 요청을 바꾸는 기준 (Baron & Kenny 요청이 새로 필요): 계획이 낡음 → 실행 거부, 계획을 다시 만들어야 함
    _ok(api.post(f"{P}/hypotheses/H4/criterion", json={"method": "baron_kenny"}))
    bk = _ok(api.get(f"{P}/plan/status"))
    assert bk["plan_outdated"] == ["verdicts"]
    _err(api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid}), 409, "plan_stale")
    _ok(api.post(f"{P}/hypotheses/H4/criterion", json={"method": "sobel"}))

    # 문장·기대 방향·순서·잠근 번호: 낡지 않고 display_number 가 따라온다
    body = _ok(api.get(f"{P}/docs/hypotheses"))["body"]
    body["hypotheses"]["items"][0]["text"] = "고친 문장."
    body["hypotheses"]["items"][0]["text_edited"] = True
    body["hypotheses"]["items"][1]["expected"] = "+"
    body["order"] = ["H4", "H1", "H2", "H3"]
    body["numbers"] = {"H3": {"number": "H9", "locked": True}}
    _ok(api.put(f"{P}/docs/hypotheses", json={"body": body}))
    _err(api.put(f"{P}/docs/hypotheses", json={"body": {**body, "order": ["H1", "H1", "H2", "H3"]}}), 422,
         "invalid_order")
    _err(api.put(f"{P}/docs/hypotheses", json={"body": {**body, "numbers": {
        "H3": {"number": "H1", "locked": True}, "H2": {"number": "H1", "locked": True}}}}), 422, "duplicate_number")
    st2 = _ok(api.get(f"{P}/plan/status"))
    assert st2["plan_outdated"] == [] and not any(a["stale"] for a in st2["analyses"] if a["status"] == "done")
    ev3 = _ok(api.post(f"{P}/hypotheses/evaluate", json={}), model=R.Evaluation)
    assert [(h["id"], h["display_number"]) for h in ev3["results"]] == [("H4", "H1"), ("H1", "H2"), ("H2", "H3"),
                                                                       ("H3", "H9")]
    hr = _ok(api.post(f"{P}/model/hypotheses", json={"graph": MODEL4}), model=R.HypothesesResponse)
    assert hr["order"] == ["H4", "H1", "H2", "H3"] and hr["display_numbers"]["H3"] == "H9"
    xl = api.post(f"{P}/exports/report.xlsx", json={"sections": ["summary"]})
    ws = openpyxl.load_workbook(io.BytesIO(xl.content))["표 1"]
    assert [ws.cell(row=r, column=1).value for r in range(3, 7)] == ["H1", "H2", "H3", "H9"]
    a001 = next(a for a in plan["analyses"] if a["id"] == "A001")
    tables = _ok(api.get(f"{P}/runs/{_ok(api.get(f'{P}/plan/status'))['analyses'][0]['run_id']}/tables"),
                 model=R.RunTables)
    assert {v["display_number"] for v in tables["verdict_inputs"]} == {"H1", "H2", "H3", "H9"}

    # 실행 기록, 선택 분석만 실행, 이전 설정과 비교
    first_run = next(a for a in _ok(api.get(f"{P}/plan/status"))["analyses"] if a["id"] == "A001")["run_id"]
    _ok(api.post(f"{P}/plan", json={"settings": {"boot": 2000}}))
    _err(api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid, "analysis_ids": ["Z1"]}), 422,
         "unknown_analysis")
    only = _ok(api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid, "analysis_ids": ["A001"]}), 202,
               R.PlanRunResult)
    assert list(only["analyses"]) == ["A001"] and only["analysis_ids"] == ["A001"]
    assert _drain(api) == 1
    hist = _ok(api.get(f"{P}/plan/runs", params={"analysis_id": "A001"}), model=R.PlanRunHistory)
    assert len(hist["runs"]) == 2 and hist["runs"][0]["is_current"] and not hist["runs"][1]["is_current"]
    assert hist["runs"][0]["diff"] == [] and {"key": "boot", "previous": 1000, "current": 2000} in hist["runs"][1]["diff"]
    assert str(hist["runs"][1]["run_id"]) == str(first_run) and a001["request"]["boot"] == 1000
    new_run = hist["runs"][0]["run_id"]
    cmp = _ok(api.get(f"{P}/runs/{new_run}/tables", params={"compare_to": str(first_run)}), model=R.RunTables)
    flags = {(t["title"], c["source"]): c["changed"] for t in cmp["tables"] for row in t["rows"] for c in row
             if c["source"] is not None}
    assert all(isinstance(v, bool) for v in flags.values())
    assert any(v for (title, src), v in flags.items() if "boot" in src)  # 부트스트랩 수가 달라 CI 문자열이 다름
    assert not any(v for (title, src), v in flags.items() if src.startswith("eq_"))  # 계수는 같음
    same = _ok(api.get(f"{P}/runs/{new_run}/tables", params={"compare_to": str(new_run)}))
    assert not any(c.get("changed") for t in same["tables"] for row in t["rows"] for c in row)
    plain = _ok(api.get(f"{P}/runs/{new_run}/tables"))
    assert all("changed" not in c for t in plain["tables"] for row in t["rows"] for c in row)
    assert _ok(api.get(f"{P}/plan/runs", params={"analysis_id": "S001"}))["runs"] == []


def test_t41_settings_layout_mapping_measurement_steps(api):
    meta = _ok(api.get(f"{API}/meta"), model=R.Meta)
    d = meta["settings_defaults"]
    assert d["small_group_threshold"] == 30 and d["boot"] == 5000 and d["conf"] == 95 and d["harman_threshold"] == 50
    assert d["report"] == {"font_name": "맑은 고딕", "font_size": 10} and d["efa_thresholds"]["communality"] == 0.4
    pid, sid, up = _project(api)
    P = f"{API}/projects/{pid}"
    # 업로드 인코딩 (15)
    ups = _ok(api.get(f"{P}/uploads"), model=R.UploadList)["uploads"]
    assert "encoding" in ups[0] and "sheet" in ups[0] and up["upload"]["encoding"] == ups[0]["encoding"]
    # 설정 (7)
    _err(api.put(f"{P}/docs/settings", json={"body": {"nope": 1}}), 422, "invalid_document")
    _err(api.put(f"{P}/docs/settings", json={"body": {"boot": 10}}), 422, "invalid_document")
    _err(api.put(f"{P}/docs/settings", json={"body": {"efa_thresholds": {"loading": 0.1}}}), 422, "invalid_thresholds")
    _ok(api.put(f"{P}/docs/settings", json={"body": {"small_group_threshold": 200, "boot": 1000, "conf": 90,
                                                      "report": {"font_name": "바탕", "font_size": 11},
                                                      "efa_thresholds": {"communality": 0.7},
                                                      "harman_threshold": 40}}))
    snap = _ok(api.get(f"{P}/snapshots/{sid}"), model=R.SnapshotDetail)
    assert snap["small_group_threshold"] == 200
    assert _ok(api.get(f"{P}/snapshots/{sid}", params={"small_group_threshold": 5}))["small_group_threshold"] == 5
    assert _ok(api.get(f"{P}/snapshots/{sid}/categories"))["threshold"] == 200
    _ok(api.put(f"{P}/docs/mapping", json={"body": _mapping(sid)}))
    _model_hyp(api, P, MODEL4)
    plan = _ok(api.post(f"{P}/plan", json={}))["body"]
    assert plan["settings"]["boot"] == 1000 and plan["settings"]["conf"] == 90
    assert _ok(api.post(f"{P}/plan", json={"settings": {"boot": 2000}}))["body"]["settings"]["boot"] == 2000
    _ok(api.post(f"{P}/plan", json={}))
    _ok(api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid}), 202)
    _drain(api)
    status = _ok(api.get(f"{P}/plan/status"))["analyses"]
    plan = _ok(api.get(f"{P}/plan"), model=R.PlanDoc)["body"]
    rid = {a["id"]: a["run_id"] for a in status}
    by_purpose = {}
    for a in plan["analyses"]:
        by_purpose.setdefault(a["purpose"], []).append(a)
    fac = next(a for a in by_purpose["factor"] if "xa1" in a["request"]["items"])
    sug = _ok(api.post(f"{P}/efa/suggest", json={"run_id": rid[fac["id"]]}), model=R.EfaSuggestion)
    assert sug["thresholds"]["communality"] == 0.7  # 설정
    assert _ok(api.post(f"{P}/efa/suggest", json={"run_id": rid[fac["id"]], "thresholds": {"communality": 0.5}})
               )["thresholds"]["communality"] == 0.5
    # 제안 근거 칸이 렌더링한 표에 있다 (13)
    ft = _ok(api.get(f"{P}/runs/{rid[fac['id']]}/tables"), model=R.RunTables)
    shown = {c["source"] for t in ft["tables"] for row in t["rows"] for c in row if c["source"]}
    assert "공통성" in [t["title"] for t in ft["tables"]]
    cited = {e["address"] for it in sug["items"] for e in it.get("evidence") or []}
    if sug["suggestion"]:
        cited |= {e["address"] for e in sug["suggestion"]["evidence"]}
    assert cited and cited <= shown, sorted(cited - shown)
    # Harman 기준 (14)
    har = by_purpose["harman"][0]
    ht = _ok(api.get(f"{P}/runs/{rid[har['id']]}/tables"))
    assert any("40% 미만" in n for n in ht["tables"][0]["notes"]) and "기준(40%)" in ht["paragraphs"][0]["text"]
    # 보고서 글꼴 (7)
    rep = api.post(f"{P}/exports/report.docx", json={})
    assert docx.Document(io.BytesIO(rep.content)).styles["Normal"].font.name == "바탕"
    # SPSS 배치 표시 문자열·엑셀 (8)
    rel = by_purpose["reliability"][0]
    lay = _ok(api.get(f"{P}/runs/{rid[rel['id']]}/spss-layout"), model=R.SpssLayoutResponse)["layouts"][0]
    cells = [c for row in lay["rows"] for c in row["cells"] if c is not None]
    assert cells and all(c["decimals"] == 3 and len(c["text"].split(".")[1]) == 3 for c in cells)
    assert all(not c["text"].startswith("0.") for c in cells)
    desc = by_purpose["descriptives"][0]
    dl = _ok(api.get(f"{P}/runs/{rid[desc['id']]}/spss-layout"))["layouts"][0]
    assert dl["column_decimals"][0] == 0 and dl["rows"][0]["cells"][0]["text"] == "320"
    xl = api.get(f"{P}/runs/{rid[rel['id']]}/spss-layout.xlsx")
    assert xl.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xl.content))
    assert wb.sheetnames == ["항목 총계 통계", "대응"]
    _err(api.get(f"{P}/runs/{rid['A001']}/spss-layout.xlsx"), 404, "no_spss_layout")
    # 매핑표 엑셀·매핑 제안 (15)
    mx = api.get(f"{P}/docs/mapping/export.xlsx")
    assert mx.status_code == 200
    ws = openpyxl.load_workbook(io.BytesIO(mx.content))["매핑표"]
    rows = [[c.value for c in r] for r in ws.iter_rows(min_row=2)]
    assert ["independent", "xa", "xa", "xa3", None, "예", None] in rows
    assert ["column:W", "gender", None, "gender", "성별", None, None] in rows
    sg = _ok(api.post(f"{P}/mapping/suggest", json={"items": ["xa1", "xa2", "m1", "m2", "gender"]}),
             model=R.MappingSuggestion)
    assert [v["name"] for v in sg["variables"]] == ["xa", "m"] and sg["unmatched"] == ["gender"]
    _err(api.post(f"{P}/mapping/suggest", json={"items": []}), 422, "invalid_request")
    # 측정 모형: 블록별 규칙, 작업 문서 (12)
    mdoc = _ok(api.get(f"{P}/docs/mapping"))
    mbody = {"sample_snapshot_id": sid, "mapping_version": mdoc["version"], "scope": {"mode": "pooled"},
             "extraction": {"rule": "eigen", "min_eigenvalue": 1.0,
                            "blocks": {"dependent": {"rule": "fixed", "n_factors": 1}}},
             "efa_run_ids": [rid[fac["id"]]]}
    _err(api.put(f"{P}/docs/measurement", json={"body": {**mbody, "extraction": {
        "rule": "eigen", "min_eigenvalue": 1.0, "blocks": {"dependent": {"rule": "fixed", "n_factors": 99}}}}}),
         422, "invalid_extraction")
    mm = _ok(api.put(f"{P}/docs/measurement", json={"body": mbody}))
    assert mm["body"]["extraction"]["blocks"]["dependent"] == {"rule": "fixed", "n_factors": 1}
    assert mm["body"]["extraction"]["blocks"]["independent"] == {"rule": "eigen", "min_eigenvalue": 1.0}
    before = _ok(api.get(f"{P}/plan/status"))
    draft = _ok(api.put(f"{P}/docs/measurement_draft", json={"body": {
        "excluded": [{"item": "xa3", "reason": "검토 중"}], "thresholds": {"communality": 0.5}, "note": "작업"}}))
    assert draft["kind"] == "measurement_draft" and draft["body"]["excluded"][0]["item"] == "xa3"
    _err(api.put(f"{P}/docs/measurement_draft", json={"body": {"zzz": 1}}), 422, "invalid_document")
    after = _ok(api.get(f"{P}/plan/status"))
    assert after["plan_outdated"] == before["plan_outdated"]  # 작업 문서는 분석에 영향 없음
    assert [a["stale"] for a in after["analyses"]] == [a["stale"] for a in before["analyses"]]


def _steps(ws) -> dict:
    return {s["step"]: s["state"] for s in ws["steps"]}


def test_t41_step_states(api):
    pid = _ok(api.post(f"{API}/projects", json={"name": "T-41 단계"}), 201)["id"]
    P = f"{API}/projects/{pid}"
    up = _ok(upload_file(api, pid, S1_SAV), 201)
    s1 = str(_ok(api.post(f"{P}/snapshots/{up['snapshot']['id']}/changes",
                          json={"operations": _role_ops(up)}), 201)["snapshot_id"])
    # 클린징 (값 수정) → 표시
    rows = _ok(api.get(f"{P}/snapshots/{s1}/rows", params={"limit": 1}))
    first = rows["rows"][0]
    row_id = first["row_id"]
    old = first["values"][rows["columns"].index("xa1")]
    s2 = str(_ok(api.post(f"{P}/snapshots/{s1}/changes", json={"operations": [
        {"op": "exclude_row", "params": {"row_id": row_id}, "reason": "불성실 응답"}]}), 201)["snapshot_id"])
    assert _steps(_ok(api.put(f"{P}/workspace", json={"steps": {"2": {"done": True}}})))[2] == "done"
    # 인구통계 작업 (값 레이블, 범주 병합 → _r, 변수 레이블) → 표본 확정: 아무것도 낡지 않음
    s3 = str(_ok(api.post(f"{P}/snapshots/{s2}/changes", json={"operations": [
        {"op": "set_value_labels", "params": {"column": "gender", "labels": {"1": "남", "2": "여"}}},
        {"op": "recode_to_new_column", "params": {"source": "region", "new_name": "region_r",
                                                  "mapping": [[4, 3]], "labels": {"3": "기타"}}},
        {"op": "set_role", "params": {"column": "region_r", "role": "demographic"}},
        {"op": "set_label", "params": {"column": "gender", "label": "성별"}}]}), 201)["snapshot_id"])
    assert _ok(api.post(f"{P}/snapshots/{s3}/confirm-sample", json={}))["confirmed"]
    ws = _ok(api.get(f"{P}/workspace"), model=R.Workspace)
    st = _steps(ws)
    assert st[2] == "done" and st[3] == "done", ws["steps"]
    assert not any(s["state"] == "stale" for s in ws["steps"])
    # 나중의 클린징 작업 (값 수정) → 2단계부터 낡음
    new = 2.0 if old != 2.0 else 3.0
    _ok(api.post(f"{P}/snapshots/{s3}/changes", json={"operations": [
        {"op": "set_value", "params": {"row_id": row_id, "column": "xa1", "old": old, "new": new}}]}), 201)
    st = _steps(_ok(api.get(f"{P}/workspace")))
    assert st[2] == "stale" and st[3] == "stale", st
