"""T-55 F1 (심각): 저장 용량을 업로드에서만 세서 디스크를 채울 수 있었음 — 이제 저장소 층의 회계 함수 하나
(store.storage.StorageMixin._account) 를 모든 쓰기가 거친다.

DSN 은 ``ANALYSIS03_TEST_DSN`` 에서만. 메모리 1 GB 를 넘게 잡지 않는다.
"""

from __future__ import annotations

import inspect
import re
import time
import uuid

import pytest
from accounts_fixtures import API, build_env
from store_fixtures import connect_raw, migrated_schema, pg_dsn, pg_schema, raw_conn, store  # noqa: F401

import dataprep
import store as store_pkg
from server.data import save_workspace, store_raw_snapshot, workspace_body
from server.settings import Quotas
from store import repository as repo_mod
from store import storage as storage_mod
from store.storage import ACCOUNTED_TABLES, ROW_OVERHEAD_BYTES, StoragePolicy

MIB = 1024 * 1024


def _user(st, name):
    u, _ = st.create_user(f"{name}@example.org", display_name=None)
    u, _ = st.activate_user(u.id)
    return u


def _policy(owner_bytes=10 ** 9, site_bytes=10 ** 12, min_free=0, volume=None) -> StoragePolicy:
    return StoragePolicy(owner_bytes, site_bytes, min_free, volume)


# ---------------------------------------------------------------------------
# 구조: 모든 프로젝트 표·모든 쓰기 메서드가 회계를 거친다
# ---------------------------------------------------------------------------


def test_every_project_table_is_accounted(store, raw_conn):  # noqa: F811
    """project_id 열(또는 owner_id)을 가진 표가 모두 사용량 쿼리에 들어 있어야 한다 (새 표를 더하면 여기서 실패)."""
    rows = raw_conn.execute(
        "SELECT DISTINCT table_name FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND column_name IN ('project_id', 'owner_id')").fetchall()
    tables = {r[0] for r in rows}
    assert tables, "표를 찾지 못함"
    missing = sorted(tables - set(ACCOUNTED_TABLES))
    assert not missing, f"사용량 회계에 없는 프로젝트 표: {missing}"
    for t in ACCOUNTED_TABLES:  # 사용량 쿼리가 실제로 그 표를 잰다
        assert re.search(rf"FROM {t} x", storage_mod._USAGE_OWNER), t
        assert re.search(rf"FROM {t}\b", storage_mod._USAGE_SITE), t
    assert storage_mod._USAGE_OWNER.count("+ 100)") == len(ACCOUNTED_TABLES) == 8 and ROW_OVERHEAD_BYTES == 100


# 쓰기 SQL 상수 → 표. INSERT/UPDATE 로 프로젝트 표에 바이트를 넣는 상수를 찾는다.
_WRITE_SQL = re.compile(r"^\s*(?:INSERT\s+INTO|UPDATE)\s+(\w+)", re.IGNORECASE)
# 바이트를 늘리지 않는 상태 바꾸기 (회계 불필요) — 이유와 함께
_STATE_ONLY = {
    "_JOB_CLAIM": "상태·잠금 열만 (바이트 없음)",
    "_JOB_HEARTBEAT": "진행 수만",
    "_JOB_ACK_CANCEL": "상태만",
    "_JOB_REQUEST_CANCEL": "상태만",
    "_JOB_REQUEUE_STALE": "상태만 (오류는 _JOB_SET_ERROR 로 따로 — 회계함)",
    "_AUDIT_INSERT": "감사 기록 — 고정 모양의 작은 detail; _audit 도우미 (사용량에는 들어감)",
    "_AUDIT_INSERT_USER": "계정 감사 기록 (project_id 없음)",
    "_AUDIT_ANONYMISE": "계정 삭제 때 감사 기록에서 사용자 id 를 지움 (줄어듦)",
    "_ALERT_AUDIT": "사이트 감사 기록 (project_id NULL)",
    "_AUDIT_ACCOUNT_INSERT": "T-56: 계정 감사 기록 (project_id NULL) — _audit_account 의 주체·종류별 하루 상한, 사이트 사용량",
    "_AUDIT_REPEAT_BUMP": "T-56: 되풀이 행의 수만 올림 (고정 크기)",
    "_ASSIGN_ORPHANS": "운영자 CLI (assign-orphans) 가 이미 있는 프로젝트의 소유자만 바꿈 (새 바이트 없음)",
}
# 쓰기 SQL 을 직접 쓰지만 회계는 부르는 쪽이 하는 도우미
_HELPERS = {"_insert_change_log": ("put_snapshot", "add_change_log"), "_audit": ()}


def _sql_constants():
    out = {}
    for mod in (repo_mod, store_pkg.accounts, storage_mod):
        for name, value in vars(mod).items():
            if name.startswith("_") and name.isupper() and isinstance(value, str):
                m = _WRITE_SQL.match(value)
                if m and m.group(1) in ACCOUNTED_TABLES:
                    out[name] = m.group(1)
    return out


def test_every_write_method_calls_the_accounting_function():
    """Store 의 모든 메서드 가운데 프로젝트 표에 INSERT/UPDATE 하는 SQL 상수를 쓰는 것은 ``self._account(`` 를 불러야
    한다 (바이트를 늘리지 않는 상태 바꾸기·도우미는 이유와 함께 목록에)."""
    consts = _sql_constants()
    assert {"_UPLOAD_INSERT", "_SNAPSHOT_INSERT", "_CHANGE_LOG_INSERT", "_DOC_INSERT", "_RUN_INSERT", "_RUN_FINISH",
            "_RUN_FAIL", "_JOB_INSERT", "_JOB_FINISH", "_JOB_FAIL", "_JOB_SET_ERROR", "_PROJECT_INSERT",
            "_PROJECT_UPDATE"} <= set(consts), sorted(consts)
    checked = []
    for name, fn in inspect.getmembers(store_pkg.Store, inspect.isfunction):
        src = inspect.getsource(fn)
        used = [c for c in consts if re.search(rf"\b{c}\b", src) and c not in _STATE_ONLY]
        if not used:
            continue
        checked.append(name)
        if name in _HELPERS:
            for caller in _HELPERS[name]:
                assert "self._account(" in inspect.getsource(getattr(store_pkg.Store, caller)), (name, caller)
            continue
        assert "self._account(" in src, f"{name} 가 {used} 로 쓰는데 회계 함수를 부르지 않음"
    assert {"add_upload", "put_snapshot", "_insert_change_log", "put_doc", "get_or_create_run", "finish_run", "fail_run",
            "enqueue", "enqueue_many", "finish", "fail", "requeue_stale", "create_project", "update_project"} \
        <= set(checked), sorted(checked)


def test_every_write_is_refused_over_quota_and_soft_writes_still_go(store):  # noqa: F811
    """정책의 한도를 지금 사용량에 맞춰 두면 모든 (soft 가 아닌) 쓰기 메서드가 storage_quota 로 거절된다."""
    u = _user(store, "quota")
    p = store.create_project("p", owner_id=u.id)
    s0, _ = store.put_snapshot(p.id, b"a,b\n1,2\n", step=0, n_rows=1, n_cols=2)
    run, _ = store.get_or_create_run(p.id, "a" * 64, {"x": 1}, "e1")
    job = store.enqueue(p.id, "analysis", {"run_id": str(run.id)}, run_id=run.id)
    claimed = store.claim("w1")
    assert claimed.id == job.id
    used = store.user_usage(u.id)["stored_bytes"]
    store.set_storage_policy(_policy(owner_bytes=used))  # 한 바이트도 더 못 씀
    refused = {
        "create_project": lambda: store.create_project("q", owner_id=u.id),
        "update_project": lambda: store.update_project(p.id, name="새 이름이 더 길어짐"),
        "add_upload": lambda: store.add_upload(p.id, "csv", "a.csv", b"q\n1\n"),
        "put_snapshot": lambda: store.put_snapshot(p.id, b"a,b\n3,4\n", step=1, n_rows=1, n_cols=2),
        "put_snapshot+log": lambda: store.put_snapshot(p.id, b"a,b\n5,6\n", step=1, n_rows=1, n_cols=2,
                                                       change_log=([{"op": "x"}], s0.id)),
        "add_change_log": lambda: store.add_change_log(p.id, s0.id, [{"op": "x"}], from_snapshot=s0.id),
        "put_doc": lambda: store.put_doc(p.id, "mapping", {"x": 1}),
        "get_or_create_run": lambda: store.get_or_create_run(p.id, "b" * 64, {"x": 2}, "e1"),
        "finish_run": lambda: store.finish_run(run.id, b"result-bytes"),
        "enqueue": lambda: store.enqueue(p.id, "analysis", {"k": 1}),
        "enqueue_many": lambda: store.enqueue_many(p.id, "analysis", [({"k": 2}, uuid.uuid4())]),
        "finish": lambda: store.finish(job.id, "w1", result={"r": 1}),
    }
    for name, call in refused.items():
        with pytest.raises(store_pkg.QuotaExceeded) as ei:
            call()
        assert ei.value.code == "storage_quota", name
        assert ei.value.detail["limit_bytes"] == used
    assert store.user_usage(u.id)["stored_bytes"] == used  # 거절된 쓰기는 아무것도 남기지 않음
    # 묶인 시스템 쓰기는 거절하지 않는다 (작업이 실패로 끝날 수 있어야 함)
    store.fail(job.id, "w1", {"type": "QuotaExceeded", "message": "저장 용량 한도"})
    store.fail_run(run.id, {"code": "storage_quota"})
    store.append_audit("test.event", {"n": 1}, project_id=p.id)
    assert store.user_usage(u.id)["stored_bytes"] > used  # 그래도 사용량에는 들어감
    # 로컬 모드 (정책 없음) 와 소유자 없는 프로젝트는 한도 없음
    store.set_storage_policy(None)
    store.put_doc(p.id, "mapping", {"x": 1})
    store.set_storage_policy(_policy(owner_bytes=0))
    lp = store.create_project("local")
    store.put_doc(lp.id, "mapping", {"x": 2})


def test_usage_equals_bytes_actually_stored(store, raw_conn):  # noqa: F811
    """내 계정의 사용량 = 데이터베이스에 실제로 저장된 행의 크기 (pg_column_size(행 전체) 합; 행마다 고정 부분 차이만)."""
    u = _user(store, "usage")
    p = store.create_project("p", owner_id=u.id)
    store.set_storage_policy(_policy())
    import os

    payload = os.urandom(300_000)  # 압축되지 않는 바이트 (TOAST 밖으로 나감)
    s0, _ = store.put_snapshot(p.id, payload, step=0, n_rows=1, n_cols=1)
    prev = store.put_snapshot(p.id, payload + b"x", step=1, n_rows=1, n_cols=1,
                              change_log=([{"op": "a", "reason": "r" * 400}], s0.id))[2]
    for i in range(30):
        store.put_doc(p.id, "measurement_draft", {"i": i, "pad": "z" * 5000})
    store.add_upload(p.id, "csv", "a.csv", os.urandom(50_000))
    run, _ = store.get_or_create_run(p.id, "c" * 64, {"x": 1}, "e1")
    store.finish_run(run.id, os.urandom(20_000))
    store.enqueue(p.id, "analysis", {"run_id": str(run.id)})
    assert prev.entries[0]["op"] == "a"
    usage = store.user_usage(u.id)["stored_bytes"]
    truth = 0
    rows = 0
    for t in ACCOUNTED_TABLES:
        col = "id" if t == "project" else "project_id"
        n, size = raw_conn.execute(
            f"SELECT count(*), COALESCE(sum(pg_column_size(t.*)), 0) FROM {t} t WHERE {col} = %s",  # 시험 전용 SQL
            (p.id,)).fetchone()
        truth += int(size)
        rows += int(n)
    assert truth > 600_000
    # 가변 길이 열은 정확히 같은 크기로 세고, 행마다의 고정 부분(머리글·uuid·시각)만 ROW_OVERHEAD_BYTES 로 어림
    assert abs(usage - truth) <= 0.01 * truth + 120 * rows, (usage, truth, rows)


def test_doc_versions_kept_to_last_20(store):  # noqa: F811
    u = _user(store, "docs")
    p = store.create_project("p", owner_id=u.id)
    store.set_storage_policy(_policy())
    for i in range(45):
        store.put_doc(p.id, "model", {"i": i})
    versions = [d.version for d in store.list_doc_versions(p.id, "model")]
    assert versions == list(range(26, 46))
    assert store.get_doc(p.id, "model").body == {"i": 44}
    with pytest.raises(store_pkg.NotFound):
        store.get_doc(p.id, "model", 1)


def test_change_log_is_stored_incrementally_and_old_rows_stay_readable(store, raw_conn):  # noqa: F811
    """변경 기록: 새 행에는 새로 붙인 작업만 (prev_id 사슬). 저장 바이트가 작업 수에 비례. 예전 형식(전체 목록) 행도 읽힘."""
    p = store.create_project("p")
    s0, _ = store.put_snapshot(p.id, b"raw", step=0, n_rows=1, n_cols=1)
    # 예전 형식: 원자료부터 전체 목록 한 행
    old = store.add_change_log(p.id, s0.id, [{"seq": 1, "op": "a"}], from_snapshot=s0.id)
    entries = [{"seq": 1, "op": "a"}]
    prev = old.id
    sizes = []
    n = 300
    for i in range(2, n + 2):
        entries = entries + [{"seq": i, "op": "set_label", "reason": "r" * 200}]
        info, _c, log = store.put_snapshot(p.id, b"raw-%d" % i, step=i, n_rows=1, n_cols=1,
                                           change_log=(entries, s0.id, (prev, len(entries) - 1)))
        assert log.entries == entries and log.prev_id == prev
        prev = log.id
        if i in (51, 301):
            sizes.append(raw_conn.execute("SELECT sum(octet_length(entries)) FROM change_log WHERE project_id = %s",
                                          (p.id,)).fetchone()[0])
    latest = store.latest_change_log(p.id, info.id)
    assert latest.entries == entries and len(latest.entries) == n + 1
    assert store.latest_change_log(p.id, s0.id).entries == [{"seq": 1, "op": "a"}]  # 예전 행
    by_id = {c.id: c for c in store.list_change_logs(p.id)}
    assert by_id[latest.id].entries == entries and by_id[old.id].entries == [{"seq": 1, "op": "a"}]
    per_row = (sizes[1] - sizes[0]) / 250
    assert per_row < 400, per_row  # 한 행 ≈ 작업 하나 (예전 방식이면 행마다 평균 약 150 작업 ≈ 40 KB)
    full_quadratic = sum(k * 260 for k in range(1, n + 2))
    assert sizes[1] < full_quadratic / 50, (sizes[1], full_quadratic)


# ---------------------------------------------------------------------------
# 서버: 검토자의 공격 재현 (문서·변경 반복, 길이, 사이트 보호)
# ---------------------------------------------------------------------------


@pytest.fixture
def small_env(store):  # noqa: F811
    e = build_env(store, account_kw={"quotas": Quotas(stored_bytes=3 * MIB)})
    yield e
    e.close()


def _project_with_data(client, st, n_rows=200, n_cols=10):
    import random

    rng = random.Random(55)
    pid = client.post(API + "/projects", json={"name": "p"}).json()["id"]
    data = {f"q{j}": [float(rng.randint(1, 10_000)) for _ in range(n_rows)] for j in range(n_cols)}
    info, _ = store_raw_snapshot(st, uuid.UUID(pid), dataprep.Dataset(data))
    ws = workspace_body(st, uuid.UUID(pid))
    ws["current_snapshot_id"] = str(info.id)
    save_workspace(st, uuid.UUID(pid), ws)
    return pid, str(info.id)


def test_doc_spam_stops_at_quota(small_env, migrated_schema):  # noqa: F811
    """검토자 t_docdisk: 큰 measurement_draft 를 되풀이해 넣어 22.9 MB/s 로 디스크를 채움 → 이제 버전은 20개만 남고, 한도에
    닿으면 413 storage_quota (사용량은 한도를 넘지 않음)."""
    env = small_env
    dave = env.register("dave@example.org")
    pid = dave.post(API + "/projects", json={"name": "d"}).json()["id"]
    codes: dict[int, int] = {}
    t0 = time.monotonic()
    for n in range(40):
        body = {"excluded": [{"item": f"i{i}", "reason": (f"r{n}" * 200)[:480]} for i in range(400)]}
        r = dave.put(f"{API}/projects/{pid}/docs/measurement_draft", json={"body": body})
        codes[r.status_code] = codes.get(r.status_code, 0) + 1
        if r.status_code == 413:
            assert r.json()["error"]["code"] == "storage_quota"
    elapsed = time.monotonic() - t0
    usage = dave.get(API + "/auth/me").json()["usage"]["stored_bytes"]
    assert codes.get(413, 0) > 0 and usage <= 3 * MIB, (codes, usage)
    assert len(env.store.list_doc_versions(uuid.UUID(pid), "measurement_draft")) <= 20
    print(f"\n[F1 measured] doc spam: {codes} in {elapsed:.1f}s; stored {usage / MIB:.2f} MiB (quota 3 MiB)")


def test_one_op_change_spam_stops_at_quota(small_env, migrated_schema):  # noqa: F811
    """검토자 t_disk: 한 작업짜리 변경을 되풀이 (변경마다 새 스냅숏 + 예전에는 전체 변경 기록) → 413 storage_quota."""
    env = small_env
    alice = env.register("alice@example.org")
    pid, sid = _project_with_data(alice, env.store, n_rows=2000, n_cols=20)
    cur = sid
    last = None
    for n in range(400):
        r = alice.post(f"{API}/projects/{pid}/snapshots/{cur}/changes",
                       json={"operations": [{"op": "set_label", "params": {"column": "q0", "label": f"L{n}"}}]})
        last = r
        if r.status_code != 201:
            break
        cur = r.json()["snapshot_id"]
    assert last.status_code == 413 and last.json()["error"]["code"] == "storage_quota", last.text[:300]
    usage = alice.get(API + "/auth/me").json()["usage"]["stored_bytes"]
    assert usage <= 3 * MIB
    print(f"\n[F1 measured] 1-op change spam refused after {n} changes; stored {usage / MIB:.2f} MiB (quota 3 MiB)")


def test_length_caps(small_env, migrated_schema):  # noqa: F811
    env = small_env
    u = env.register("caps@example.org")
    pid, sid = _project_with_data(u, env.store, n_rows=5, n_cols=2)
    url = f"{API}/projects/{pid}/snapshots/{sid}/changes"

    def change(**kw):
        op = {"op": "set_label", "params": {"column": "q0", "label": "ok"}}
        op.update(kw.pop("op", {}))
        return u.post(url, json={"operations": [op], **kw})

    assert change(op={"reason": "r" * 501}).status_code == 422
    assert change(op={"params": {"column": "q0", "label": "l" * 501}}).status_code == 422
    assert change(op={"op": "set_value_labels", "params": {"column": "q0", "labels": {"1": "v" * 501}}}).status_code \
        == 422
    assert change(operator="o" * 101).status_code == 422
    assert change(op={"reason": "r" * 500}, operator="o" * 100).status_code == 201
    # 문서 본문 1 MiB
    big = {"excluded": [{"item": f"item{i:05d}", "reason": "x" * 400} for i in range(3000)]}
    r = u.put(f"{API}/projects/{pid}/docs/measurement_draft", json={"body": big})
    assert r.status_code == 413 and r.json()["error"]["code"] in ("doc_too_large", "payload_too_large"), r.text[:200]
    mid = {"excluded": [{"item": f"item{i:05d}", "reason": "x" * 400} for i in range(2500)]}  # ≈ 1.08 MB 본문 (> 1 MiB, < 요청 한도 2 MiB)
    r = u.put(f"{API}/projects/{pid}/docs/measurement_draft", json={"body": mid})
    assert r.status_code == 413 and r.json()["error"]["code"] == "doc_too_large", r.text[:200]
    # light 경로의 JSON 본문 1 MiB (가설 수동 판정 = light)
    r = u.post(f"{API}/projects/{pid}/hypotheses/h1/override",
               content=b'{"status": "x", "reason": "' + b"y" * (MIB + 10) + b'"}',
               headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_site_storage_low_refuses_writes_and_health_degraded(store, tmp_path, migrated_schema):  # noqa: F811
    env = build_env(store, account_kw={"site_min_free_bytes": 10 ** 18, "site_db_volume": str(tmp_path)})
    try:
        u = env.register("site@example.org")
        r = u.post(API + "/projects", json={"name": "p"})
        assert r.status_code == 507 and r.json()["error"]["code"] == "site_storage_low", r.text
        h = u.get(API + "/health")
        assert h.status_code == 200 and h.json()["status"] == "degraded"
        alerts = [a for a in env.store.list_security_audit(100) if a.action == "alert.site_storage"]
        assert len(alerts) == 1 and alerts[0].detail["reason"] == "free_space"
        u.post(API + "/projects", json={"name": "p2"})
        assert len([a for a in env.store.list_security_audit(100) if a.action == "alert.site_storage"]) == 1
    finally:
        env.close()
    # 사이트 전체 저장 한도
    env = build_env(store, account_kw={"site_storage_bytes": 1})
    try:
        u = env.register("site2@example.org")
        r = u.post(API + "/projects", json={"name": "p"})
        assert r.status_code == 507 and r.json()["error"]["detail"]["reason"] in ("site_total", "free_space")
    finally:
        env.close()


def test_local_mode_clears_policy(store, migrated_schema):  # noqa: F811
    from server_fixtures import make_client, make_settings

    store.set_storage_policy(_policy(owner_bytes=1))
    make_client(store, make_settings())
    assert store.storage_policy() is None
