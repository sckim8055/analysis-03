"""F8 (a) 서버 끝에서 끝까지 (테스트 PostgreSQL + worker.run_once; S1 합성 자료):

범주 병합(region → region_r) → 열 변수(다범주 조절변수 W)·비교 집단으로 사용 → 실행 → 병합 다시 정의 → 영향 목록
(dry-run, 저장 안 함) → 적용 → 단계·실행 "재실행 필요" → 표본 다시 확정·mapping 다시 저장 → 다시 계획·실행 → 낡지 않음.
다시 정의의 undo(앞 정의로), 병합 풀기(열 없어짐)도 본다. 응답은 server.responses 모형으로 검증한다.
"""

from __future__ import annotations

from server_fixtures import API, S1_SAV, api, fake_opener, migrated_schema, pg_dsn, pg_schema, store, upload_file  # noqa: F401
from test_t41_server import _drain, _err, _fill, _mapping, _ok, _role_ops, _steps, _template

from server import responses as R

BOOT = {"boot": 1000}
MERGE1 = [[3, 5], [4, 5]]  # {3,4} → 5
LABELS1 = {"1": "서울", "2": "경기", "5": "그 밖"}
MERGE2 = [[1, 6], [2, 6], [3, 5], [4, 5]]  # {3,4} → 5, {1,2} → 6 (한 열에 두 묶음)
LABELS2 = {"5": "그 밖", "6": "수도권"}
COLUMN = [{"kind": "column", "name": "region_r", "label": "지역(병합)", "type": "W"}]


def _redefine(mapping, labels) -> dict:
    return {"op": "redefine_derived_column",
            "params": {"column": "region_r", "source": "region", "mapping": mapping, "labels": labels}}


def _setup(api):
    pid = _ok(api.post(f"{API}/projects", json={"name": "F8"}), 201)["id"]
    P = f"{API}/projects/{pid}"
    up = _ok(upload_file(api, pid, S1_SAV), 201, R.UploadIngest)
    ops = _role_ops(up) + [
        {"op": "set_role", "params": {"column": "region", "role": "demographic"}},
        {"op": "recode_to_new_column", "params": {"source": "region", "new_name": "region_r", "mapping": MERGE1,
                                                  "labels": LABELS1}}]
    sid = str(_ok(api.post(f"{P}/snapshots/{up['snapshot']['id']}/changes", json={"operations": ops}), 201)
              ["snapshot_id"])
    assert _ok(api.post(f"{P}/snapshots/{sid}/confirm-sample", json={}))["confirmed"]
    return pid, P, sid


def test_f8_redefine_merge_impact_stale_rerun(api):
    pid, P, sid = _setup(api)
    detail = _ok(api.get(f"{P}/snapshots/{sid}"), model=R.SnapshotDetail)
    n_ops = len(detail["changes"])
    assert detail["derived_definitions"] == [{"column": "region_r", "source": "region", "seq": n_ops,
                                              "mapping": MERGE1, "definition": 1}]
    # 열 변수 region_r (W, 코드 1·2·5 → 다범주, 기준 집단 1) + 모형 7 (X × W → Y) + 비교 집단 region_r
    m = _ok(api.put(f"{P}/docs/mapping", json={"body": _mapping(sid, COLUMN)}), model=R.DocPutResult)
    assert m["body"]["columns"][0]["derived"]["codes"] == [1, 2, 5]
    assert m["body"]["columns"][0]["derived"]["reference_code"] == 1
    cat = _ok(api.get(f"{API}/templates"), model=R.TemplateCatalog)
    graph = _fill(_template(cat, 7)["graph"], {"<X>": "xa", "<W>": "region_r", "<Y>": "yv"})
    _ok(api.put(f"{P}/docs/model", json={"body": graph}))
    hr = _ok(api.post(f"{P}/model/hypotheses", json={"graph": graph}), model=R.HypothesesResponse)
    _ok(api.put(f"{P}/docs/hypotheses", json={"body": {"hypotheses": hr["hypotheses"]}}))
    plan = _ok(api.post(f"{P}/plan", json={"settings": {**BOOT, "comparison_group": "region_r"}}))["body"]
    assert plan["settings"]["comparison_codes"] == [1, 2, 5]
    _ok(api.post(f"{P}/plan/run", json={"sample_snapshot_id": sid, "which": "all"}), 202)
    assert _drain(api) > 0
    status = _ok(api.get(f"{P}/plan/status"), model=R.PlanStatus)
    done_ids = [a["id"] for a in status["analyses"] if a["status"] == "done"]
    assert done_ids and not any(a["stale"] for a in status["analyses"])
    ws_before = _ok(api.get(f"{P}/workspace"), model=R.Workspace)
    assert _steps(ws_before)[3] == "done" and _steps(ws_before)[8] == "done", ws_before["steps"]
    n_snapshots = len(_ok(api.get(f"{P}/snapshots"))["snapshots"])

    # ---- 영향 목록 (dry-run): 저장하지 않는다 ----
    imp = _ok(api.post(f"{P}/snapshots/{sid}/changes/impact", json={"operations": [_redefine(MERGE2, LABELS2)]}),
              model=R.ChangeImpact)
    assert imp["changes_data"] and imp["sample_confirmed"] and imp["sample_changes"]
    assert imp["columns"] == [{"column": "region_r", "change": "changed", "removed_codes": [1, 2],
                               "added_codes": [6]}]
    kinds = {(u["kind"], u["column"]) for u in imp["usages"]}
    assert {("mapping_column", "region_r"), ("model_node", "region_r"), ("comparison_group", "region_r"),
            ("run", "region_r")} <= kinds, imp["usages"]
    mc = next(u for u in imp["usages"] if u["kind"] == "mapping_column")
    assert mc["removed_codes"] == [1, 2] and mc["reference_code_removed"] is True and mc["ref"] == "W"
    cg = next(u for u in imp["usages"] if u["kind"] == "comparison_group")
    assert cg["removed_codes"] == [1, 2] and cg["doc_kind"] == "plan"
    runs = [u for u in imp["usages"] if u["kind"] == "run"]
    refs = {u["ref"] for u in runs}
    # 모형 7 실행(A001)과 region_r 로 나눈 집단 실행만 (region_r 를 쓰지 않는 표준 분석 실행은 목록에 없음)
    assert "A001" in refs and refs <= set(done_ids) and refs != set(done_ids), refs
    assert all(u["run_status"] == "done" and u["run_id"] for u in runs)
    assert imp["finished_runs_on_sample"] >= len(done_ids)
    stale_steps = [s["step"] for s in imp["stale_steps"]]
    assert stale_steps[0] == 3 and {4, 6, 7, 8} <= set(stale_steps), imp["stale_steps"]
    assert not any(s["already"] for s in imp["stale_steps"])
    assert len(_ok(api.get(f"{P}/snapshots"))["snapshots"]) == n_snapshots  # 저장하지 않음
    assert _ok(api.get(f"{P}/workspace"))["current_snapshot_id"] == sid
    # 같은 정의로 다시 정의 = 자료가 그대로 → 낡는 것 없음
    same = _ok(api.post(f"{P}/snapshots/{sid}/changes/impact", json={"operations": [_redefine(MERGE1, LABELS1)]}),
               model=R.ChangeImpact)
    assert not same["changes_data"] and not same["sample_changes"] and same["stale_steps"] == []
    assert same["columns"] == [] and same["usages"] == []
    # 잘못된 작업은 …/changes 와 같은 422 (원자료 열은 다시 정의할 수 없음)
    _err(api.post(f"{P}/snapshots/{sid}/changes/impact", json={"operations": [
        {"op": "redefine_derived_column", "params": {"column": "region", "source": "region", "mapping": MERGE1,
                                                     "labels": {}}}]}), 422, "not_derived_column")

    # ---- 적용: 열은 하나, 정의만 바뀜 → 3단계부터 재실행 필요 ----
    s2 = str(_ok(api.post(f"{P}/snapshots/{sid}/changes", json={"operations": [_redefine(MERGE2, LABELS2)]}), 201)
             ["snapshot_id"])
    d2 = _ok(api.get(f"{P}/snapshots/{s2}"), model=R.SnapshotDetail)
    assert d2["columns"].count("region_r") == 1 and not any(c.startswith("region_r_") for c in d2["columns"])
    assert d2["derived_definitions"] == [{"column": "region_r", "source": "region", "seq": n_ops + 1,
                                          "mapping": MERGE2, "definition": 2}]
    assert d2["codebook"]["region_r"]["value_labels"] == LABELS2
    cats = _ok(api.get(f"{P}/snapshots/{s2}/categories", params={"column": "region_r"}))
    assert sorted(c["value"] for c in cats["variables"][0]["categories"]) == [5, 6]
    ws = _ok(api.get(f"{P}/workspace"), model=R.Workspace)
    st = _steps(ws)
    assert st[3] == "stale" and all(st[k] == "stale" for k in (4, 6, 7, 8)), ws["steps"]
    labels = {s["step"]: s["label"] for s in ws["steps"]}
    assert labels[3] == "재실행 필요" and labels[8] == "재실행 필요"
    # 영향 목록이 말한 단계가 실제로 재실행 필요
    assert {s["step"] for s in imp["stale_steps"]} <= {k for k, v in st.items() if v == "stale"}

    # ---- 표본 다시 확정 → mapping 다시 저장 → 실행이 낡음 (sample_changed) → 다시 계획·실행 ----
    assert _ok(api.post(f"{P}/snapshots/{s2}/confirm-sample", json={}))["confirmed"]
    m2 = _ok(api.put(f"{P}/docs/mapping", json={"body": _mapping(s2, COLUMN)}), model=R.DocPutResult)
    assert m2["body"]["columns"][0]["derived"]["codes"] == [5, 6]
    assert m2["body"]["columns"][0]["derived"]["moderator_kind"] == "dichotomous"
    status = _ok(api.get(f"{P}/plan/status"), model=R.PlanStatus)
    old = [a for a in status["analyses"] if a["id"] in done_ids]
    assert old and all(a["stale"] and "sample_changed" in a["stale_reasons"] for a in old), old
    hr = _ok(api.post(f"{P}/model/hypotheses", json={"graph": graph}), model=R.HypothesesResponse)
    _ok(api.put(f"{P}/docs/hypotheses", json={"body": {"hypotheses": hr["hypotheses"]}}))
    plan2 = _ok(api.post(f"{P}/plan", json={"settings": {**BOOT, "comparison_group": "region_r"}}))["body"]
    assert plan2["settings"]["comparison_codes"] == [5, 6]
    _ok(api.post(f"{P}/plan/run", json={"sample_snapshot_id": s2, "which": "all"}), 202)
    assert _drain(api) > 0
    status = _ok(api.get(f"{P}/plan/status"), model=R.PlanStatus)
    hyp = [a for a in status["analyses"] if a["section"] == "hypotheses"]
    assert hyp and all(a["status"] == "done" and not a["stale"] for a in hyp), hyp
    st = _steps(_ok(api.get(f"{P}/workspace")))
    assert st[3] == "done" and st[4] == "done", st


def test_f8_undo_and_drop(api):
    pid, P, sid = _setup(api)
    n = len(_ok(api.get(f"{P}/snapshots/{sid}"))["changes"])
    s2 = str(_ok(api.post(f"{P}/snapshots/{sid}/changes", json={"operations": [_redefine(MERGE2, LABELS2)]}), 201)
             ["snapshot_id"])
    # 마지막 다시 정의를 undo → 앞 정의 (스냅숏 내용이 같으므로 store 가 같은 스냅숏으로 합친다)
    s3 = str(_ok(api.post(f"{P}/snapshots/{s2}/changes", json={"operations": [
        {"op": "undo", "params": {"target": n + 1}}]}), 201)["snapshot_id"])
    d3 = _ok(api.get(f"{P}/snapshots/{s3}"), model=R.SnapshotDetail)
    assert d3["hash"] == _ok(api.get(f"{P}/snapshots/{sid}"))["hash"]
    # 같은 해시 → 같은 스냅숏 (변경 기록은 가장 나중 것을 씀); 정의는 첫 번째로 돌아감
    defs = {d["column"]: d for d in d3["derived_definitions"]}
    assert defs["region_r"]["mapping"] == MERGE1 and defs["region_r"]["definition"] == 1
    assert _steps(_ok(api.get(f"{P}/workspace")))[3] == "done"
    # 병합 풀기: 영향 목록은 열이 없어짐을 알리고, 적용하면 열과 정의가 없어진다
    imp = _ok(api.post(f"{P}/snapshots/{s3}/changes/impact", json={"operations": [
        {"op": "drop_derived_column", "params": {"column": "region_r"}}]}), model=R.ChangeImpact)
    assert imp["columns"] == [{"column": "region_r", "change": "removed", "removed_codes": [1, 2, 5],
                               "added_codes": []}]
    assert imp["sample_changes"] and imp["stale_steps"][0]["step"] == 3
    s4 = str(_ok(api.post(f"{P}/snapshots/{s3}/changes", json={"operations": [
        {"op": "drop_derived_column", "params": {"column": "region_r"}}]}), 201)["snapshot_id"])
    d4 = _ok(api.get(f"{P}/snapshots/{s4}"), model=R.SnapshotDetail)
    assert "region_r" not in d4["columns"] and d4["derived_definitions"] == [] and d4["derived_columns"] == []
    # 다시 병합하면 같은 이름 하나 (정의 1번째)
    s5 = str(_ok(api.post(f"{P}/snapshots/{s4}/changes", json={"operations": [
        {"op": "recode_to_new_column", "params": {"source": "region", "new_name": "region_r", "mapping": MERGE2,
                                                  "labels": LABELS2}}]}), 201)["snapshot_id"])
    d5 = _ok(api.get(f"{P}/snapshots/{s5}"), model=R.SnapshotDetail)
    assert d5["columns"].count("region_r") == 1
    assert d5["derived_definitions"][0]["definition"] == 1 and d5["derived_definitions"][0]["mapping"] == MERGE2
    # 단계 분류: 다시 정의·병합 풀기는 인구통계 작업 (2단계를 낡게 하지 않음)
    from server.steps import step_of

    for e in d5["changes"][n:]:
        assert step_of(e, {x["seq"]: x for x in d5["changes"]}) == "demographic", e
