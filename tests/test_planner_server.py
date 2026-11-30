"""T-38 끝에서 끝까지 (서버 + 테스트 PostgreSQL + worker.run_once): S1, 모형 7 그래프.

계획 → 모두 실행 → 가설 판정: 직접효과(모형 7), 매개(모형 4 를 따로 추정), 조절(모형 1 을 따로 추정),
조절된 매개(모형 7) 가 모두 보류가 아닌 판정을 받고, 판정 근거 셀이 실행 결과에 실제로 있는지 확인한다.
계획 상태(실행 전·후, 문서가 바뀐 뒤의 낡음), 다시 제출해도 새 작업이 생기지 않음, 새 표 명세
(빈도·Harman 등) 도 서버에서 렌더링된다.
"""

from __future__ import annotations

from server_fixtures import API, S1_SAV, api, fake_opener, migrated_schema, pg_dsn, pg_schema, store, upload_file  # noqa: F401
from test_server_e2e import MAPPING_VARS

from interpret.cells import read
from server.worker import make_worker

GRAPH7 = {
    "nodes": [{"id": "x", "role": "X", "variable": "xa", "label": "직무요구"},
              {"id": "m", "role": "M", "variable": "med"},
              {"id": "w", "role": "W", "variable": "wv"},
              {"id": "y", "role": "Y", "variable": "yv"},
              {"id": "c1", "role": "COV", "variable": "xb"},
              {"id": "c2", "role": "COV", "variable": "xc"}],
    "paths": [{"source": "x", "target": "m"}, {"source": "m", "target": "y"}, {"source": "x", "target": "y"}],
    "moderations": [{"moderator": "w", "source": "x", "target": "m"}],
}


def _ok(resp, status=200):
    assert resp.status_code == status, (resp.status_code, resp.text[:2000])
    return resp.json()


def _setup(api) -> tuple[str, str]:
    pid = _ok(api.post(f"{API}/projects", json={"name": "T-38 계획"}), 201)["id"]
    up = _ok(upload_file(api, pid, S1_SAV), 201)
    ops = []
    for name, sug in up["structure"]["suggested_roles"].items():
        if sug["role"] != "other":
            ops.append({"op": "set_role", "params": {"column": name, "role": sug["role"]}})
        if sug["role"] == "item":
            ops.append({"op": "set_scale", "params": {"column": name, "scale_min": sug["scale_min"],
                                                      "scale_max": sug["scale_max"]}})
    sid = _ok(api.post(f"{API}/projects/{pid}/snapshots/{up['snapshot']['id']}/changes",
                       json={"operations": ops}), 201)["snapshot_id"]
    assert _ok(api.post(f"{API}/projects/{pid}/snapshots/{sid}/confirm-sample", json={}))["confirmed"]
    mapping = {"sample_snapshot_id": sid, "variables": [
        {"name": n, "type": t, "sub_factors": [{"name": n, "items": [{"name": i, "reverse": i in rev} for i in items]}]}
        for n, t, items, rev in MAPPING_VARS]}
    _ok(api.put(f"{API}/projects/{pid}/docs/mapping", json={"body": mapping}))
    _ok(api.put(f"{API}/projects/{pid}/docs/model", json={"body": GRAPH7}))
    hl = _ok(api.post(f"{API}/projects/{pid}/model/hypotheses", json={"graph": GRAPH7}))["hypotheses"]
    assert [i["kind"] for i in hl["items"]] == ["direct", "direct", "direct", "mediation", "moderation",
                                               "moderated_mediation"]
    hl["items"][1]["expected"] = "+"
    _ok(api.put(f"{API}/projects/{pid}/docs/hypotheses", json={"body": {"hypotheses": hl}}))
    return pid, sid


def _drain(api) -> int:
    worker = make_worker(api.store, worker_id="t38-worker")
    done = 0
    while (job := worker.run_once()) is not None:
        assert job.status == "done", job.error
        done += 1
    return done


def test_plan_run_evaluate_model7(api):
    pid, sid = _setup(api)
    P = f"{API}/projects/{pid}"
    assert api.get(f"{P}/plan/status").status_code == 404
    assert api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid}).status_code == 404

    # ---- 계획 --------------------------------------------------------------
    made = _ok(api.post(f"{P}/plan", json={"settings": {"boot": 1000}}))
    assert made["kind"] == "plan" and made["version"] == 1 and made["created"] is True
    plan = made["body"]
    assert plan["format"] == "planner.plan.v1" and plan["settings"]["boot"] == 1000
    assert plan["sources"]["model"]["version"] == 1 and plan["sources"]["sample_snapshot_id"] == sid
    hyp = [a for a in plan["analyses"] if a["section"] == "hypotheses"]
    std = [a for a in plan["analyses"] if a["section"] == "standard"]
    assert [(a["id"], a["request"]["model"]) for a in hyp] == [("A001", 7), ("A002", 4), ("A003", 1)]
    assert [a["purpose"] for a in std][:2] == ["frequencies", "reliability"]
    assert {"harman", "factor", "descriptives", "examine", "correlations"} <= {a["purpose"] for a in std}
    links = {x["hypothesis"]: x for x in plan["links"]}
    assert links["H4"]["analysis"] == "A002" and links["H4"]["separately_estimated"] is True
    assert links["H5"]["analysis"] == "A003" and links["H5"]["separately_estimated"] is True
    assert links["H6"]["analysis"] == "A001" and links["H6"]["separately_estimated"] is False
    again = _ok(api.post(f"{P}/plan", json={"settings": {"boot": 1000}}))
    assert again["version"] == 1 and again["created"] is False  # 같은 계획 → 새 버전 없음
    assert _ok(api.get(f"{P}/plan"))["body"]["hash"] == plan["hash"]

    status = _ok(api.get(f"{P}/plan/status"))
    assert status["plan_outdated"] == [] and {a["status"] for a in status["analyses"]} == {"not_run"}

    # ---- 실행 --------------------------------------------------------------
    run = _ok(api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid, "which": "all"}), 202)
    assert set(run["analyses"]) == {a["id"] for a in plan["analyses"]}
    assert all(v["created"] and v["job_id"] for v in run["analyses"].values())
    rerun = _ok(api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid, "which": "hypotheses"}), 202)
    assert set(rerun["analyses"]) == {"A001", "A002", "A003"}
    for aid, v in rerun["analyses"].items():  # 같은 요청 → 같은 실행, 같은 작업 (새 작업 없음)
        assert (v["run_id"], v["job_id"], v["created"]) == (run["analyses"][aid]["run_id"],
                                                            run["analyses"][aid]["job_id"], False)
    running = _ok(api.get(f"{P}/plan/status"))
    assert {a["status"] for a in running["analyses"]} == {"pending"}
    assert all(a["job"]["status"] == "queued" for a in running["analyses"])
    assert _drain(api) == len(plan["analyses"])
    status = _ok(api.get(f"{P}/plan/status"))
    assert {a["status"] for a in status["analyses"]} == {"done"}
    assert not any(a["stale"] for a in status["analyses"])
    a001 = next(a for a in status["analyses"] if a["id"] == "A001")
    assert a001["job"]["progress"] == a001["job"]["total"] == 1000

    # ---- 판정 (실행 id 없이: 계획의 실행 기록에서) ---------------------------
    ev = _ok(api.post(f"{P}/hypotheses/evaluate", json={}))
    assert ev["plan_version"] == 1 and ev["plan_hash"] == plan["hash"]
    by_id = {h["id"]: h for h in ev["results"]}
    results = {}
    for aid, v in run["analyses"].items():
        results[aid] = _ok(api.get(f"{P}/runs/{v['run_id']}"))["result"]
    for hid, aid in (("H1", "A001"), ("H2", "A001"), ("H3", "A001"), ("H4", "A002"), ("H5", "A003"),
                     ("H6", "A001")):
        h = by_id[hid]
        assert h["verdict"]["status"] in ("supported", "rejected"), (hid, h["verdict"])
        assert h["analysis_id"] == aid and h["run_id"] == str(run["analyses"][aid]["run_id"])
        assert h["verdict"]["evidence"]
        for addr in h["verdict"]["evidence"]:  # 근거 셀이 결과에 실제로 있다
            table, _, rest = addr.partition("/")
            row, _, col = rest.rpartition("/")
            assert read(results[aid], table, row.split("."), col).ok, (hid, addr)
    assert by_id["H4"]["separately_estimated"] is True and by_id["H4"]["criterion"] == "bootstrap"
    assert by_id["H4"]["verdict"]["evidence"] == ["indirect/ind1/effect", "indirect_boot/ind1/boot_llci",
                                                  "indirect_boot/ind1/boot_ulci"]
    assert by_id["H4"]["decision"]["drawn_model"] == 7 and by_id["H4"]["decision"]["estimated_model"] == 4
    assert by_id["H5"]["verdict"]["evidence"] == ["eq_y_coefficients/Int_1/coeff", "eq_y_coefficients/Int_1/p"]
    assert by_id["H6"]["verdict"]["evidence"][0] == "index_modmed/ind1/index"
    assert by_id["H1"]["separately_estimated"] is False

    # 실행 id 를 주는 예전 방식도 같은 판정 (계획의 분석에 대응)
    ids = [run["analyses"][a]["run_id"] for a in ("A001", "A002", "A003")]
    ev_ids = _ok(api.post(f"{P}/hypotheses/evaluate", json={"run_ids": ids}))
    assert [h["verdict"] for h in ev_ids["results"]] == [h["verdict"] for h in ev["results"]]
    only7 = _ok(api.post(f"{P}/hypotheses/evaluate", json={"run_ids": ids[:1]}))
    assert next(h for h in only7["results"] if h["id"] == "H4")["verdict"]["reason"] == "no_matching_run"

    # ---- 표: 판정 근거 입력, 새 표 명세 --------------------------------------
    t1 = _ok(api.get(f"{P}/runs/{run['analyses']['A001']['run_id']}/tables"))
    assert [v["id"] for v in t1["verdict_inputs"]] == ["H1", "H2", "H3", "H6"]
    assert all(v["analysis_id"] == "A001" for v in t1["verdict_inputs"])
    for purpose in ("frequencies", "harman", "examine"):
        aid = next(a["id"] for a in std if a["purpose"] == purpose)
        tables = _ok(api.get(f"{P}/runs/{run['analyses'][aid]['run_id']}/tables"))
        assert tables["tables"] and tables["paragraphs"], purpose

    # ---- 요청을 바꾸지 않는 문서 변경: 낡지 않음 (T-41: 요청 해시로 판단), 판정은 지금 문서로 -----
    body = _ok(api.get(f"{P}/docs/hypotheses"))["body"]
    body["criteria"] = {"H4": {"method": "sobel", "multi_index_rule": "any"}}
    _ok(api.put(f"{P}/docs/hypotheses", json={"body": body}))
    stale = _ok(api.get(f"{P}/plan/status"))
    assert stale["plan_outdated"] == [] and stale["docs_changed"] == ["hypotheses"]
    assert not any(a["stale"] for a in stale["analyses"])
    allowed = _ok(api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid}), 202)
    assert not any(v["created"] for v in allowed["analyses"].values())  # 같은 실행
    ev2 = _ok(api.post(f"{P}/hypotheses/evaluate", json={}))
    h4 = next(h for h in ev2["results"] if h["id"] == "H4")
    assert h4["criterion"] == "sobel" and h4["verdict"]["evidence"][-1] == "normal_theory/ind1/p"
    assert h4["verdict"]["status"] in ("supported", "rejected")
    remade = _ok(api.post(f"{P}/plan", json={"settings": {"boot": 1000}}))
    assert remade["version"] == 2
    fresh = _ok(api.get(f"{P}/plan/status"))
    assert fresh["plan_outdated"] == [] and not any(a["stale"] for a in fresh["analyses"])
    assert {a["status"] for a in fresh["analyses"]} == {"done"}  # 요청이 같으면 같은 실행

    # 모형 문서가 바뀌면 그 요청이 달라진 분석은 request_changed
    g2 = {**GRAPH7, "nodes": [n for n in GRAPH7["nodes"] if n["id"] != "c2"]}
    _ok(api.put(f"{P}/docs/model", json={"body": g2}))
    changed = _ok(api.get(f"{P}/plan/status"))
    reasons = {a["id"]: a["stale_reasons"] for a in changed["analyses"]}
    assert changed["plan_outdated"] == ["model"]
    assert reasons["A001"] == ["request_changed"]
    freq = next(a for a in changed["analyses"] if a["purpose"] == "frequencies")
    assert freq["stale_reasons"] == [] and freq["stale"] is False  # 자기 요청이 같은 분석은 낡지 않음
    refused = api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid})
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "plan_stale"


def test_plan_settings_and_comparison_group(api):
    pid, sid = _setup(api)
    P = f"{API}/projects/{pid}"
    bad = api.post(f"{P}/plan", json={"settings": {"boot": 10}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_plan_settings"
    assert api.post(f"{P}/plan", json={"settings": {"unknown": 1}}).status_code == 422
    made = _ok(api.post(f"{P}/plan", json={"settings": {"boot": 1000, "comparison_group": "gender"}}))
    plan = made["body"]
    assert plan["settings"]["comparison_codes"] == [1, 2]  # 표본에서 찾은 코드
    ids = [a["id"] for a in plan["analyses"]]
    assert ids[:3] == ["A001", "A001-g1", "A001-g2"]
    link = next(x for x in plan["links"] if x["hypothesis"] == "H1")
    assert [g["analysis"] for g in link["groups"]] == ["A001-g1", "A001-g2"]
    run = _ok(api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid, "which": "hypotheses"}), 202)
    assert len(run["analyses"]) == 9
    assert _drain(api) == 9
    ev = _ok(api.post(f"{P}/hypotheses/evaluate", json={}))
    h1 = ev["results"][0]
    assert [g["value"] for g in h1["groups"]] == [1, 2]
    for g in h1["groups"]:
        assert g["verdict"]["status"] in ("supported", "rejected") and g["analysis_id"].startswith("A001-g")
    groups = {g["id"]: g for g in _ok(api.get(f"{P}/plan/status"))["analyses"]}
    assert groups["A001-g1"]["group"] == {"variable": "gender", "value": 1.0}
    assert groups["A001-g1"]["status"] == "done" and groups["S001"]["status"] == "not_run"
