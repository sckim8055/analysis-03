"""T-31 보안 규칙 (테스트 PostgreSQL 사용) + 작업 취소·워커 스레드·오류 결과·표본 거부.

모든 테스트의 응답은 api 픽스처가 끝날 때 검사한다 (server_fixtures.assert_clean_responses):
보안 머리글, 한 가지 오류 형식, 오류 본문에 경로·SQL·DSN·토큰이 없음.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid

import pytest
from server_fixtures import (  # noqa: F401
    API,
    BASE,
    S1_SAV,
    api,
    fake_opener,
    make_client,
    make_settings,
    migrated_schema,
    pg_dsn,
    pg_schema,
    store,
    upload_file,
)

from server.worker import make_worker, run_worker


def _ok(resp, status=200):
    assert resp.status_code == status, (resp.status_code, resp.text[:1000])
    return resp.json()


def _code(resp) -> str:
    return resp.json()["error"]["code"]


def _project(api, name="p") -> str:
    return _ok(api.post(f"{API}/projects", json={"name": name}), 201)["id"]


def _ready_snapshot(api, pid: str) -> str:
    """S1 업로드 → 제안 역할·척도 적용한 스냅숏 id."""
    up = _ok(upload_file(api, pid, S1_SAV), 201)
    ops = []
    for name, sug in up["structure"]["suggested_roles"].items():
        if sug["role"] != "other":
            ops.append({"op": "set_role", "params": {"column": name, "role": sug["role"]}})
        if sug["role"] == "item":
            ops.append({"op": "set_scale", "params": {"column": name, "scale_min": sug["scale_min"],
                                                      "scale_max": sug["scale_max"]}})
    return _ok(api.post(f"{API}/projects/{pid}/snapshots/{up['snapshot']['id']}/changes",
                        json={"operations": ops}), 201)["snapshot_id"]


def _submit(api, pid, sid, aid, request):
    return api.post(f"{API}/projects/{pid}/analyses",
                    json={"sample_snapshot_id": sid, "analysis": {"id": aid, "request": request}})


# ---------------------------------------------------------------------------
# Host, 토큰, Content-Type
# ---------------------------------------------------------------------------
def test_host_header_allow_list(api):
    for host in ("evil.example.com", "127.0.0.1:9999", "127.0.0.1", "localhost", "[::1]:8765", "0.0.0.0:8765"):
        r = api.get(f"{API}/health", headers={"Host": host})
        assert r.status_code == 400 and _code(r) == "invalid_host", host
        r = api.get(f"{API}/projects", headers={"Host": host})
        assert r.status_code == 400, host
    assert api.get(f"{API}/health", headers={"Host": "localhost:8765"}).status_code == 200
    assert api.get(f"{API}/projects", headers={"Host": "LOCALHOST:8765"}).status_code == 200


def test_token_required(api):
    good = api.headers["Authorization"]
    h = api.get(f"{API}/health", headers={"Authorization": ""})
    assert h.status_code == 200 and h.json() == {"status": "ok", "version": h.json()["version"], "worker": "external",
                                                 "worker_seen_s": None}
    assert set(h.json()) == {"status", "version", "worker", "worker_seen_s"}  # F9: 워커 상태·생존 기록
    for value in ("", "Bearer", "Bearer wrong-token", "Basic " + good.split()[1], good + "x", good[:-1],
                  ("Bearer " + "가" * 10).encode("utf-8")):
        r = api.get(f"{API}/projects", headers={"Authorization": value})
        assert r.status_code == 401 and _code(r) == "unauthorized", value
        r = api.post(f"{API}/projects", json={"name": "x"}, headers={"Authorization": value})
        assert r.status_code == 401, value
    assert api.store.list_projects() == []
    assert api.get(f"{API}/nope").status_code == 404  # 토큰이 맞아도 없는 경로는 한 가지 형식의 404
    assert api.get(f"{API}/nope", headers={"Authorization": ""}).status_code == 401


def test_token_not_logged(api, caplog):
    caplog.set_level(logging.DEBUG)
    api.get(f"{API}/projects")
    api.get(f"{API}/projects", headers={"Authorization": "Bearer " + "z" * 40})
    pid = _project(api)
    api.get(f"{API}/projects/{pid}/runs/{uuid.uuid4()}")
    assert api.settings.token not in caplog.text


def test_state_changing_requests_need_json_or_multipart(api):
    pid = _project(api)
    for ctype in ("text/plain", "application/x-www-form-urlencoded", "", "application/jsonx", "text/json"):
        headers = {"Content-Type": ctype} if ctype else {}
        r = api.post(f"{API}/projects", content=b'{"name": "x"}', headers=headers)
        assert r.status_code == 415 and _code(r) == "unsupported_media_type", ctype
        r = api.request("DELETE", f"{API}/projects/{pid}", headers=headers)
        assert r.status_code == 415, ctype
    r = api.post(f"{API}/projects/{pid}/uploads", data={"google_sheet_url": "x"})  # 양식 인코딩
    assert r.status_code == 415
    assert len(api.store.list_projects()) == 1
    assert api.get(f"{API}/projects/{pid}").status_code == 200  # GET 은 Content-Type 이 필요 없음


def test_unknown_fields_rejected(api):
    r = api.post(f"{API}/projects", json={"name": "x", "owner": "someone"})
    assert r.status_code == 422 and _code(r) == "invalid_request"
    pid = _project(api)
    sid = str(uuid.uuid4())
    bodies = [
        (f"/projects/{pid}/analyses", {"sample_snapshot_id": sid, "analysis": {"id": "a", "request": {}}, "x": 1}),
        (f"/projects/{pid}/analyses", {"sample_snapshot_id": sid, "analysis": {"id": "a", "request": {}, "x": 1}}),
        (f"/projects/{pid}/analyses",
         {"sample_snapshot_id": sid, "analysis": {"id": "a", "request": {}, "group": {"variable": "g", "value": 1,
                                                                                         "x": 2}}}),
        (f"/projects/{pid}/model/match", {"graph": {}, "extra": True}),
        (f"/projects/{pid}/hypotheses/evaluate", {"run_ids": [sid], "all": True}),
        (f"/projects/{pid}/exports/tables.xlsx", {"run_ids": [sid], "format": "x"}),
        (f"/projects/{pid}/uploads", {"google_sheet_url": "https://docs.google.com/x", "follow": True}),
    ]
    for path, body in bodies:
        r = api.post(API + path, json=body)
        assert r.status_code == 422, (path, r.text)
    r = api.put(f"{API}/projects/{pid}/docs/settings", json={"body": {"display": {"p_mode": "C", "color": "red"}}})
    assert r.status_code == 422 and _code(r) == "invalid_document"
    r = api.put(f"{API}/projects/{pid}/docs/settings", json={"body": {}, "note": 1})
    assert r.status_code == 422
    r = api.patch(f"{API}/projects/{pid}", json={"name": "y", "settings": {}})
    assert r.status_code == 422


def test_ids_are_typed_uuids(api):
    pid = _project(api)
    for path in (f"/projects/not-a-uuid", f"/projects/{pid}/runs/1", f"/projects/{pid}/jobs/../../etc",
                 f"/projects/{pid}/snapshots/' OR 1=1 --"):
        r = api.get(API + path)
        assert r.status_code in (404, 422), path
    r = api.get(f"{API}/projects/{pid}/docs/secrets")
    assert r.status_code == 422  # 문서 종류는 정해진 목록


# ---------------------------------------------------------------------------
# 프로젝트 사이 접근
# ---------------------------------------------------------------------------
def test_cross_project_access_refused(api):
    a, b = _project(api, "a"), _project(api, "b")
    sid = _ready_snapshot(api, a)
    raw = _ok(api.get(f"{API}/projects/{a}/snapshots"))["snapshots"]
    raw_id = next(s["id"] for s in raw if s["step"] == 0)
    run = _ok(_submit(api, a, sid, "c1", {"type": "correlations", "variables": ["xa1", "xa2"]}), 202)
    _ok(api.put(f"{API}/projects/{a}/docs/settings", json={"body": {}}))
    # b 경로로 a 의 대상을 가리키면 없는 것과 같다 (404)
    for path in (f"/snapshots/{sid}", f"/snapshots/{sid}/rows", f"/snapshots/{raw_id}/export.xlsx",
                 f"/runs/{run['run_id']}", f"/runs/{run['run_id']}/tables", f"/jobs/{run['job_id']}"):
        r = api.get(f"{API}/projects/{b}{path}")
        assert r.status_code == 404 and _code(r) == "not_found", path
    posts = [
        (f"/snapshots/{sid}/changes", {"operations": [{"op": "exclude_row", "params": {"row_id": 1}, "reason": "x"}]}),
        (f"/snapshots/{sid}/confirm-sample", {}),
        ("/analyses", {"sample_snapshot_id": sid, "analysis": {"id": "c1", "request": {"type": "correlations",
                                                                                        "variables": ["xa1", "xa2"]}}}),
        (f"/jobs/{run['job_id']}/cancel", {}),
        ("/exports/tables.xlsx", {"run_ids": [run["run_id"]]}),
        ("/exports/repro.zip", {"run_ids": [run["run_id"]]}),
    ]
    for path, body in posts:
        r = api.post(f"{API}/projects/{b}{path}", json=body)
        assert r.status_code == 404, (path, r.text)
    r = api.put(f"{API}/projects/{b}/docs/mapping", json={"body": {
        "sample_snapshot_id": sid, "variables": [{"name": "xa", "type": "independent", "sub_factors": [
            {"name": "xa", "items": [{"name": "xa1"}, {"name": "xa2"}]}]}]}})
    assert r.status_code == 404
    assert api.get(f"{API}/projects/{b}/docs/settings").status_code == 404
    assert api.store.list_snapshots(b) == [] and api.store.list_jobs(b) == []
    assert api.store.get_job(run["job_id"]).status == "queued"  # a 의 작업은 그대로


# ---------------------------------------------------------------------------
# 업로드
# ---------------------------------------------------------------------------
def test_oversize_upload_refused_before_reading(store, pg_dsn, migrated_schema):  # noqa: F811
    from server_fixtures import assert_clean_responses, dsn_secrets

    client = make_client(store, make_settings(max_upload_bytes=4096))
    with client:
        pid = _ok(client.post(f"{API}/projects", json={"name": "p"}), 201)["id"]
        big = S1_SAV.read_bytes()
        assert len(big) > 4096 + 64 * 1024
        r = client.post(f"{API}/projects/{pid}/uploads", files={"file": ("a.sav", big, "application/octet-stream")})
        assert r.status_code == 413 and _code(r) == "payload_too_large"
        # 본문 한도 안이지만 파일이 한도를 넘음 → 읽은 뒤 413 (파싱 전)
        r = client.post(f"{API}/projects/{pid}/uploads", files={"file": ("a.csv", b"a\n" + b"1\n" * 3000, "text/csv")})
        assert r.status_code == 413
        assert store.list_uploads(pid) == [] and store.list_snapshots(pid) == []
        r = client.post(f"{API}/projects", content=b'{"name": "' + b"x" * 3_000_000 + b'"}',
                        headers={"Content-Type": "application/json"})
        assert r.status_code == 413  # JSON 본문 한도 (2 MB)
    assert_clean_responses(client.responses, (pg_dsn, migrated_schema, client.settings.token), dsn_secrets(pg_dsn))


def test_upload_type_and_content_checks(api):
    pid = _project(api)
    r = api.post(f"{API}/projects/{pid}/uploads", files={"file": ("data.txt", b"a,b\n1,2\n", "text/plain")})
    assert r.status_code == 415 and _code(r) == "unsupported_file_type"
    r = api.post(f"{API}/projects/{pid}/uploads", files={"file": ("../../etc/passwd.sav", b"not a sav", "x/y")})
    assert r.status_code == 422  # dataprep 리더가 내용을 거부
    r = api.post(f"{API}/projects/{pid}/uploads", files={"file": ("a.xlsx", b"PK not really", "x/y")})
    assert r.status_code == 422 and _code(r) == "not_xlsx"
    r = api.post(f"{API}/projects/{pid}/uploads", files={"other": ("a.csv", b"a\n1\n", "text/csv")})
    assert r.status_code == 422
    name = "../../../../tmp/x\\..\\evil.csv"
    up = _ok(api.post(f"{API}/projects/{pid}/uploads", files={"file": (name, b"a,b\n1,2\n3,4\n", "text/csv")}), 201)
    assert up["upload"]["original_name"] == name  # 글자로만 저장 (경로에 쓰지 않음)
    assert up["structure"]["n_rows"] == 2
    x = api.get(f"{API}/projects/{pid}/snapshots/{up['snapshot']['id']}/export.xlsx")
    disp = x.headers["content-disposition"]
    assert disp.startswith('attachment; filename="analysis03-step0-') and disp.isascii() and "evil" not in disp


def test_google_sheet_url_allow_list(api, fake_opener):
    pid = _project(api)
    bad = [
        "https://example.com/spreadsheets/d/abcdefghijklmnopqrstuvwxyz/edit",
        "https://127.0.0.1/spreadsheets/d/abcdefghijklmnopqrstuvwxyz/edit",
        "https://169.254.169.254/latest/meta-data/",
        "http://docs.google.com/spreadsheets/d/abcdefghijklmnopqrstuvwxyz/edit",
        "https://docs.google.com@10.0.0.1/spreadsheets/d/abcdefghijklmnopqrstuvwxyz/edit",
        "https://docs.google.com:8443/spreadsheets/d/abcdefghijklmnopqrstuvwxyz/edit",
        "https://localhost/spreadsheets/d/abcdefghijklmnopqrstuvwxyz/edit",
        "file:///etc/passwd",
    ]
    for url in bad:
        r = api.post(f"{API}/projects/{pid}/uploads", json={"google_sheet_url": url})
        assert r.status_code == 422 and _code(r) == "invalid_url", url
    assert fake_opener.calls == []  # 허용 목록 밖은 열지 않음
    good = "https://docs.google.com/spreadsheets/d/abcdefghijklmnopqrstuvwxyz/edit#gid=0"
    up = _ok(api.post(f"{API}/projects/{pid}/uploads", json={"google_sheet_url": good}), 201)
    assert up["upload"]["kind"] == "gsheet" and len(fake_opener.calls) == 1
    assert fake_opener.calls[0].startswith("https://docs.google.com/spreadsheets/d/abcdefghijklmnopqrstuvwxyz/export")


# ---------------------------------------------------------------------------
# 자료 단계: 페이지, 표본 거부
# ---------------------------------------------------------------------------
def test_rows_paging_limits_and_sample_refusal(api):
    pid = _project(api)
    up = _ok(api.post(f"{API}/projects/{pid}/uploads",
                      files={"file": ("d.csv", b"q1,q2,g\n1,2,1\n5,3,2\n4,9,1\n", "text/csv")}), 201)
    raw = up["snapshot"]["id"]
    assert api.get(f"{API}/projects/{pid}/snapshots/{raw}/rows", params={"limit": 501}).status_code == 422
    assert api.get(f"{API}/projects/{pid}/snapshots/{raw}/rows", params={"offset": -1}).status_code == 422
    ops = [{"op": "set_role", "params": {"column": c, "role": "item"}} for c in ("q1", "q2")]
    ops += [{"op": "set_scale", "params": {"column": c, "scale_min": 1, "scale_max": 5}} for c in ("q1", "q2")]
    sid = _ok(api.post(f"{API}/projects/{pid}/snapshots/{raw}/changes", json={"operations": ops}), 201)["snapshot_id"]
    refused = _ok(api.post(f"{API}/projects/{pid}/snapshots/{sid}/confirm-sample", json={}))
    assert refused["confirmed"] is False
    assert refused["refusals"] == [{"problem": "out_of_range", "column": "q2", "row_id": 3, "value": 9.0}]
    r = _submit(api, pid, sid, "c", {"type": "correlations", "variables": ["q1", "q2"]})
    assert r.status_code == 409 and _code(r) == "sample_not_confirmable"
    fix = _ok(api.post(f"{API}/projects/{pid}/snapshots/{sid}/changes", json={"operations": [
        {"op": "exclude_row", "params": {"row_id": 3}, "reason": "척도 밖 응답"}]}), 201)
    assert _ok(api.post(f"{API}/projects/{pid}/snapshots/{fix['snapshot_id']}/confirm-sample", json={}))["n"] == 2
    bad = api.post(f"{API}/projects/{pid}/snapshots/{sid}/changes", json={"operations": [
        {"op": "exclude_row", "params": {"row_id": 3}}]})
    assert bad.status_code == 422 and _code(bad) == "reason_required"
    bad = api.post(f"{API}/projects/{pid}/snapshots/{sid}/changes", json={"operations": [
        {"op": "drop_table", "params": {}}]})
    assert bad.status_code == 422 and _code(bad) == "invalid_operation"
    assert len(api.store.list_snapshots(pid)) == 3  # 실패한 변경은 스냅숏을 만들지 않음


# ---------------------------------------------------------------------------
# 작업: 취소, 워커 스레드, 엔진 오류 결과, 처리기 예외
# ---------------------------------------------------------------------------
def test_cancel_queued_and_running_jobs(api):
    pid = _project(api)
    sid = _ready_snapshot(api, pid)
    req = {"type": "process", "model": 4, "y": "y1", "x": "xa1", "m": ["m1"], "boot": 100_000}  # T-43: 상한 100,000
    queued = _ok(_submit(api, pid, sid, "q", req), 202)
    c = _ok(api.post(f"{API}/projects/{pid}/jobs/{queued['job_id']}/cancel", json={}))
    assert c["status"] == "cancelled"
    again = api.post(f"{API}/projects/{pid}/jobs/{queued['job_id']}/cancel", json={})
    assert again.status_code == 409 and _code(again) == "conflict"
    # 취소된 실행은 pending 으로 남고, 같은 요청을 다시 내면 새 작업을 만든다
    resub = _ok(_submit(api, pid, sid, "q", req), 202)
    assert resub["run_id"] == queued["run_id"] and resub["job_id"] not in (None, queued["job_id"])

    stop = threading.Event()
    thread = threading.Thread(target=run_worker, args=(api.store, stop), kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 60
        while True:
            job = _ok(api.get(f"{API}/projects/{pid}/jobs/{resub['job_id']}"))
            if job["status"] == "running" and job["progress"] > 0:
                break
            assert time.monotonic() < deadline, job
            time.sleep(0.05)
        assert job["total"] == 100_000
        c = _ok(api.post(f"{API}/projects/{pid}/jobs/{resub['job_id']}/cancel", json={}))
        assert c["cancel_requested"] is True
        while (job := _ok(api.get(f"{API}/projects/{pid}/jobs/{resub['job_id']}")))["status"] == "running":
            assert time.monotonic() < deadline
            time.sleep(0.05)
        assert job["status"] == "cancelled"
    finally:
        stop.set()
        thread.join(30)
    assert not thread.is_alive()
    run = _ok(api.get(f"{API}/projects/{pid}/runs/{queued['run_id']}"))
    assert run["run"]["status"] == "pending" and run["result"] is None


def test_worker_thread_engine_error_result_and_handler_failure(api):
    pid = _project(api)
    sid = _ready_snapshot(api, pid)
    ok = _ok(_submit(api, pid, sid, "ok", {"type": "correlations", "variables": ["xa1", "xa2", "xa3"]}), 202)
    err = _ok(_submit(api, pid, sid, "err", {"type": "correlations", "variables": ["xa1", "no_such_column"]}), 202)
    ghost = api.store.enqueue(pid, "analysis", {"run_id": str(uuid.uuid4())})
    stop = threading.Event()
    thread = threading.Thread(target=run_worker, args=(api.store, stop), kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 60
        while any(api.store.get_job(j).status in ("queued", "running") for j in (ok["job_id"], err["job_id"], ghost.id)):
            assert time.monotonic() < deadline
            time.sleep(0.05)
    finally:
        stop.set()
        thread.join(30)
    assert _ok(api.get(f"{API}/projects/{pid}/jobs/{ok['job_id']}"))["status"] == "done"
    # 엔진의 오류 결과는 끝난 실행으로 저장된다 (작업 실패가 아님)
    assert _ok(api.get(f"{API}/projects/{pid}/jobs/{err['job_id']}"))["status"] == "done"
    run = _ok(api.get(f"{API}/projects/{pid}/runs/{err['run_id']}"))
    assert run["run"]["status"] == "done" and run["result"]["status"] == "error"
    tables = _ok(api.get(f"{API}/projects/{pid}/runs/{err['run_id']}/tables"))
    assert tables["result_status"] == "error" and all(t["rows"] == [] for t in tables["tables"])
    assert any(n.startswith("분석 오류: ") for t in tables["tables"] for n in t["notes"])
    # 처리기 예외 → 작업 실패 (T-43: 형식과 사고 번호만; 예외 메시지는 기록하지 않음)
    failed = api.store.get_job(ghost.id)
    assert failed.status == "failed" and set(failed.error) == {"type", "message", "incident_id"}
    assert failed.error["message"] == f"내부 오류 (사고 번호 {failed.error['incident_id']})"
    assert "Traceback" not in failed.error["message"]


def test_seed_kept_when_given_and_invalid_requests(api):
    pid = _project(api)
    sid = _ready_snapshot(api, pid)
    given = _ok(_submit(api, pid, sid, "s", {"type": "process", "model": 4, "y": "y1", "x": "xa1", "m": ["m1"],
                                             "boot": 1000, "seed": 77}), 202)
    assert given["seed"] == 77 and given["seed_derived"] is False
    r = _submit(api, pid, sid, "bad", {"type": "process", "model": 4, "y": "y1", "x": "xa1", "m": ["m1"]})
    assert r.status_code == 422 and _code(r) == "invalid_request"  # boot 필수 (repro 규칙)
    r = _submit(api, pid, sid, "bad", {"type": "nope"})
    assert r.status_code == 422 and _code(r) == "unknown_analysis"
    r = api.post(f"{API}/projects/{pid}/analyses", json={"sample_snapshot_id": sid, "analysis": {
        "id": "bad id!", "request": {"type": "correlations", "variables": ["xa1", "xa2"]}}})
    assert r.status_code == 422
    r = api.post(f"{API}/projects/{pid}/analyses", json={"sample_snapshot_id": sid, "analysis": {
        "id": "g", "request": {"type": "correlations", "variables": ["xa1", "xa2"]},
        "group": {"variable": "gender", "value": True}}})
    assert r.status_code == 422
    g1 = _ok(api.post(f"{API}/projects/{pid}/analyses", json={"sample_snapshot_id": sid, "analysis": {
        "id": "g", "request": {"type": "correlations", "variables": ["xa1", "xa2"]},
        "group": {"variable": "gender", "value": 1}}}), 202)
    g2 = _ok(api.post(f"{API}/projects/{pid}/analyses", json={"sample_snapshot_id": sid, "analysis": {
        "id": "g", "request": {"type": "correlations", "variables": ["xa1", "xa2"]},
        "group": {"variable": "gender", "value": 1.0}}}), 202)
    assert g1["run_id"] == g2["run_id"] and g2["created"] is False  # 1 과 1.0 은 같은 요청


def test_documents_validation(api):
    pid = _project(api)
    sid = _ready_snapshot(api, pid)
    r = api.put(f"{API}/projects/{pid}/docs/model", json={"body": {"nodes": [{"id": "x", "role": "X"}]}})
    assert r.status_code == 422 and _code(r) == "invalid_model"
    r = api.put(f"{API}/projects/{pid}/docs/model", json={"body": {"nodes": [
        {"id": "x", "role": "X", "variable": "xa"}, {"id": "y", "role": "Y", "variable": "yv"}], "paths": [
        {"source": "y", "target": "x"}]}})
    assert r.status_code == 422 and {e["code"] for e in r.json()["error"]["detail"]["errors"]} >= {"path_out_of_y"}
    item_map = {"sample_snapshot_id": sid, "variables": [{"name": "xa", "type": "independent", "sub_factors": [
        {"name": "xa", "items": [{"name": "xa1"}, {"name": "gender"}]}]}]}
    r = api.put(f"{API}/projects/{pid}/docs/mapping", json={"body": item_map})
    assert r.status_code == 422 and _code(r) == "not_item"  # 역할이 item 이 아닌 열 (runner 규칙)
    clash = {"sample_snapshot_id": sid, "variables": [{"name": "xa1", "type": "independent", "sub_factors": [
        {"name": "xa1", "items": [{"name": "xa2"}]}]}]}
    r = api.put(f"{API}/projects/{pid}/docs/mapping", json={"body": clash})
    assert r.status_code == 422 and _code(r) == "score_name_clash"
    two = {"sample_snapshot_id": sid, "variables": [{"name": "xall", "type": "independent", "sub_factors": [
        {"name": "fa", "items": [{"name": "xa1"}, {"name": "xa3", "reverse": True}]},
        {"name": "fb", "items": [{"name": "xb1"}, {"name": "xb2"}]}]}]}
    doc = _ok(api.put(f"{API}/projects/{pid}/docs/mapping", json={"body": two}))
    assert doc["version"] == 1
    graph = {"nodes": [{"id": "x", "role": "X", "variable": "xall"}, {"id": "y", "role": "Y", "variable": "yv"}],
             "paths": [{"source": "x", "target": "y"}]}
    hyp = _ok(api.post(f"{API}/projects/{pid}/model/hypotheses", json={"graph": graph}))
    assert [c["variables"][0] for c in hyp["hypotheses"]["items"][0]["children"]] == ["fa", "fb"]
    r = api.put(f"{API}/projects/{pid}/docs/hypotheses", json={"body": {"hypotheses": {"items": "x"}}})
    assert r.status_code == 422
    ok = _ok(api.put(f"{API}/projects/{pid}/docs/hypotheses", json={"body": {"hypotheses": hyp["hypotheses"]}}))
    for criteria, code in (({"H1": {"method": "sobel"}}, "invalid_criterion"), ({"H9": {}}, "not_found"),
                           ({"H1": {"multi_index_rule": "most"}}, "invalid_document")):
        r = api.put(f"{API}/projects/{pid}/docs/hypotheses",
                    json={"body": {"hypotheses": hyp["hypotheses"], "criteria": criteria}})
        assert _code(r) == code, (criteria, r.text)
    r = api.post(f"{API}/projects/{pid}/hypotheses/H1/override", json={"status": "supported", "reason": "x"})
    assert r.status_code == 422 and _code(r) == "invalid_override"  # 자식이 있는 가설은 채택/기각/부분채택/보류
    ov = _ok(api.post(f"{API}/projects/{pid}/hypotheses/H1/override", json={"status": "채택", "reason": "검토"}))
    assert ov["kind"] == "verdicts" and ov["version"] == 1  # T-41: 가설 문서 버전을 올리지 않음
    assert api.get(f"{API}/projects/{pid}/docs/hypotheses").json()["version"] == ok["version"]
    assert api.get(f"{API}/projects/{pid}/docs/hypotheses").json()["body"]["overrides"] == {}
    r = api.post(f"{API}/projects/{pid}/hypotheses/evaluate", json={"run_ids": [str(uuid.uuid4())]})
    assert r.status_code == 404


@pytest.mark.parametrize("path", ["/projects", "/health"])
def test_cors_not_enabled_by_default(api, path):
    r = api.get(API + path, headers={"Origin": "http://evil.example.com"})
    assert "access-control-allow-origin" not in r.headers
    r = api.options(API + path, headers={"Origin": "http://evil.example.com", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in r.headers
