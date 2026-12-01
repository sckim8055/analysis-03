"""T-32 (PostgreSQL): 저장 암호화, crypto-shredding, 고아 키 정리, 기존 평문 행 암호화 단계.

DB 가 필요하다 (ANALYSIS03_TEST_DSN; 없으면 건너뜀). 모든 테스트는 ``store`` 픽스처의 키 노출 검사(로그·감사·
작업 payload·repr)를 함께 받는다.
"""

from __future__ import annotations

import uuid
import zlib
from importlib import resources

import psycopg
import pytest
from psycopg import sql
from store_fixtures import (  # noqa: F401
    all_keys,
    capture_logs,
    connect_raw,
    migrated_schema,
    pg_dsn,
    pg_schema,
    raw_conn,
    recording_keystore,
    scan_db_for_keys,
    store,
)

from store import (
    ENCRYPTED_COLUMNS,
    IntegrityError,
    KeyUnavailable,
    MemoryKeyStore,
    NotFound,
    Store,
    encrypt_existing,
    migrate,
    verify_store,
)
from store.crypto import is_envelope

SAMPLE = "a" * 64
# 16진수가 아닌 글자로 된 표지 (uuid·해시와 우연히 겹치지 않게)
MARK = "QZXRESPONDENT"


def _marker(tag: str) -> str:
    return f"{MARK}-{tag}-QZX"


def _fill(store: Store, tag: str):
    """모든 암호화 열에 표지가 든 값을 넣는다."""
    m = _marker(tag)
    p = store.create_project("p-" + tag)
    up = store.add_upload(p.id, "csv", f"{m}-name.csv", f"name,score\n{m},5\n".encode())
    a, _ = store.put_snapshot(p.id, f"rows:{m}".encode() * 50, step=0, n_rows=1, n_cols=2)
    b, _ = store.put_snapshot(p.id, f"rows2:{m}".encode(), step=1, n_rows=1, n_cols=2, parent_id=a.id)
    store.add_change_log(p.id, b.id, [{"op": "recode", "params": {"map": {"1": m}, "labels": {"1": m}}}],
                         from_snapshot=a.id)
    store.put_doc(p.id, "plan", {"issues": [{"code": "group_too_small", "value": m, "n": 3}]})
    run, _ = store.get_or_create_run(p.id, SAMPLE, {"group": {"variable": "gender", "value": m}}, "0.1.0")
    store.finish_run(run.id, f'{{"rows":["{m}"]}}'.encode())
    run2, _ = store.get_or_create_run(p.id, SAMPLE, {"other": m}, "0.1.0")
    store.fail_run(run2.id, {"type": "ValueError", "message": m})
    job = store.enqueue(p.id, "analysis", {"run_id": str(run.id)}, run_id=run.id)
    claimed = store.claim("w1")
    assert claimed.id == job.id
    store.finish(job.id, "w1", result={"display_order": {"rows": [[m]]}}, run_id=run.id)
    job2 = store.enqueue(p.id, "analysis", {"run_id": str(run2.id)})
    store.claim("w1")
    store.fail(job2.id, "w1", {"type": "ValueError", "message": m})
    return p, up, a, b, run, run2, job, job2


def _row_texts(conn, table: str) -> list[str]:
    q = sql.SQL("SELECT t::text FROM {} t").format(sql.Identifier(table))
    return [r[0] for r in conn.execute(q).fetchall()]


def _assert_no_plaintext(conn, markers: list[str], key_ids: dict) -> None:
    """모든 표의 원시 행 (bytea 는 16진수 텍스트) 에 표지가 없고, 암호화 열 값이 모두 봉투다."""
    tables = [r[0] for r in conn.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()").fetchall()]
    for table in tables:
        for text in _row_texts(conn, table):
            for m in markers:
                assert m not in text, (table, "평문 표지")
                assert m.encode().hex() not in text, (table, "평문 표지 (bytea)")
    for table, cols in ENCRYPTED_COLUMNS.items():
        for col, _form in cols:
            owner = "id" if table == "project" else "project_id"  # T-43: project.name
            q = sql.SQL("SELECT {}, {} FROM {}").format(sql.Identifier(owner), sql.Identifier(col),
                                                        sql.Identifier(table))
            for pid, value in conn.execute(q).fetchall():
                if value is not None:
                    assert is_envelope(value, key_ids[pid]), (table, col)
    # 압축만 된 평문도 남지 않는다 (스냅숏 payload 는 압축 → 암호화)
    for (payload,) in conn.execute("SELECT payload FROM snapshot").fetchall():
        with pytest.raises(zlib.error):
            zlib.decompress(bytes(payload))


def _key_ids(conn) -> dict:
    return {r[0]: bytes(r[1]) for r in conn.execute("SELECT id, key_id FROM project").fetchall()}


# -- 쓰기 → 원시 바이트에 평문 없음, 읽기는 그대로 ------------------------------------------


def test_every_encrypted_column_holds_envelopes_only(store, raw_conn):
    p, up, a, b, run, run2, job, job2 = _fill(store, "a")
    m = _marker("a")
    _assert_no_plaintext(raw_conn, [m, MARK], _key_ids(raw_conn))
    # 읽으면 평문 그대로, 해시 검증 통과
    full = store.get_upload(up.id)
    assert full.original_name == f"{m}-name.csv" and m.encode() in full.content
    assert [u.original_name for u in store.list_uploads(p.id)] == [f"{m}-name.csv"]
    assert store.get_snapshot(a.id).payload == f"rows:{m}".encode() * 50
    assert store.list_change_logs(p.id)[0].entries[0]["params"]["labels"] == {"1": m}
    assert store.get_doc(p.id, "plan").body["issues"][0]["value"] == m
    got = store.get_run(run.id)
    assert got.request["group"]["value"] == m and m.encode() in got.result
    assert store.get_run(run2.id).error == {"type": "ValueError", "message": m}
    assert store.get_job(job.id).result == {"display_order": {"rows": [[m]]}}
    assert store.get_job(job2.id).error["message"] == m
    report = verify_store(store)
    assert report["problems"] == [] and report["checked"]["snapshot"] == 2


def test_plaintext_columns_are_what_the_ticket_allows(store, raw_conn):
    """평문으로 남는 JSON 열: project.settings, job.payload, audit.detail (자료 값 없음).
    T-50: 계정 표의 bytea 는 서버 키로 암호화한 개인 정보 (store.accounts.SERVER_ENCRYPTED_COLUMNS), JSON 은
    app_user.quota_overrides (한도 수만) 와 site_setting.value (사이트 설정)."""
    from store.accounts import SERVER_ENCRYPTED_COLUMNS

    rows = raw_conn.execute(
        "SELECT table_name, column_name, data_type FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND data_type IN ('jsonb', 'json', 'text', 'bytea') "
        "ORDER BY table_name, column_name").fetchall()
    bytea = {(t, c) for t, c, d in rows if d == "bytea"}
    encrypted = {(t, c) for t, cols in ENCRYPTED_COLUMNS.items() for c, _f in cols}
    # T-52: 메일 대기열의 본문도 서버 키로 암호화 (주소·링크·코드)
    assert bytea == encrypted | {("project", "key_id")} | set(SERVER_ENCRYPTED_COLUMNS) | {("mail_outbox", "payload_enc")}
    json_cols = {(t, c) for t, c, d in rows if d in ("json", "jsonb")}
    assert json_cols == {("project", "settings"), ("job", "payload"), ("audit", "detail"),
                         ("app_user", "quota_overrides"), ("site_setting", "value")}


@pytest.mark.parametrize("table,column", [(t, c) for t, cols in ENCRYPTED_COLUMNS.items() for c, _f in cols])
def test_ciphertext_moved_to_another_row_fails_authentication(store, raw_conn, table, column):
    p, up, a, b, run, run2, job, job2 = _fill(store, "m")
    q, *_ = _fill(store, "other")
    getters = {
        "project": (lambda i: store.get_project(i), p.id),
        "upload": (lambda i: store.get_upload(i), up.id),
        "snapshot": (lambda i: store.get_snapshot(i), a.id),
        "analysis_run": (lambda i: store.get_run(i), run.id),
        "job": (lambda i: store.get_job(i), job.id),
    }
    if table in ("change_log", "doc"):
        # 같은 프로젝트의 다른 행으로 / 다른 프로젝트의 행으로 옮긴다
        if table == "doc":
            store.put_doc(p.id, "plan", {"v": 2})
            raw_conn.execute("UPDATE doc SET body = (SELECT body FROM doc WHERE project_id = %s AND version = 1) "
                             "WHERE project_id = %s AND version = 2", (p.id, p.id))
            with pytest.raises(IntegrityError):
                store.get_doc(p.id, "plan", 2)
        else:
            raw_conn.execute("UPDATE change_log SET entries = (SELECT entries FROM change_log WHERE project_id = %s) "
                             "WHERE project_id = %s", (q.id, p.id))
            with pytest.raises(IntegrityError):
                store.list_change_logs(p.id)
        return
    get, target = getters[table]
    if column == "error":  # error 는 실패한 실행·작업에만 있다 (CHECK 제약)
        target = run2.id if table == "analysis_run" else job2.id
    owner = "id" if table == "project" else "project_id"
    src = raw_conn.execute(
        sql.SQL("SELECT {} FROM {} WHERE {} = %s AND {} IS NOT NULL LIMIT 1").format(
            sql.Identifier(column), sql.Identifier(table), sql.Identifier(owner), sql.Identifier(column)),
        (q.id,)).fetchone()
    if src is None:
        pytest.skip("다른 프로젝트에 이 열의 값이 없음")
    # 다른 프로젝트의 암호문을 옮겨 옴 → 이 프로젝트의 키가 아님
    raw_conn.execute(sql.SQL("UPDATE {} SET {} = %s WHERE id = %s").format(
        sql.Identifier(table), sql.Identifier(column)), (src[0], target))
    with pytest.raises(IntegrityError):
        get(target)


def test_copy_within_project_between_rows_fails(store, raw_conn):
    p = store.create_project("p")
    s1, _ = store.put_snapshot(p.id, b"one" * 10, step=0, n_rows=1, n_cols=1)
    s2, _ = store.put_snapshot(p.id, b"two" * 10, step=1, n_rows=1, n_cols=1, parent_id=s1.id)
    raw_conn.execute("UPDATE snapshot SET payload = (SELECT payload FROM snapshot WHERE id = %s) WHERE id = %s",
                     (s1.id, s2.id))
    with pytest.raises(IntegrityError, match="인증"):
        store.get_snapshot(s2.id)
    assert store.get_snapshot(s1.id).payload == b"one" * 10


# -- 키 없음 / 틀린 키 ----------------------------------------------------------------


def test_missing_or_wrong_key_raises_key_unavailable(pg_dsn, migrated_schema):
    ks = recording_keystore()
    with capture_logs() as logs:
        with Store(pg_dsn, schema=migrated_schema, keystore=ks) as s:
            p = s.create_project("p")
            snap, _ = s.put_snapshot(p.id, b"data", step=0, n_rows=1, n_cols=1)
        # 키 저장소에서 키가 사라짐 (새 Store: 메모리 캐시 없음)
        saved = ks.get(p.id)
        ks.delete(p.id)
        with Store(pg_dsn, schema=migrated_schema, keystore=ks) as s:
            with pytest.raises(KeyUnavailable) as info:
                s.get_snapshot(snap.id)
            assert info.value.project_id == str(p.id)
            assert str(info.value) == f"프로젝트 {p.id} 의 데이터 키를 찾을 수 없거나 맞지 않음"
            # 다른 키를 넣음 → key_id 불일치 → KeyUnavailable (새 키로 덮어쓴 것을 알아본다)
            ks.create(p.id, b"\x07" * 32)
            with pytest.raises(KeyUnavailable):
                s.get_snapshot(snap.id)
            ks.delete(p.id)
            ks.create(p.id, saved)
            assert s.get_snapshot(snap.id).payload == b"data"
            # 키 없는 프로젝트에 쓰기도 KeyUnavailable (평문으로 쓰지 않음)
            ks.delete(p.id)
            s.forget_keys()
            with pytest.raises(KeyUnavailable):
                s.put_snapshot(p.id, b"more", step=1, n_rows=1, n_cols=1)
            ks.create(p.id, saved)
    scan_db_for_keys(pg_dsn, migrated_schema, all_keys(ks) + [b"\x07" * 32], logs.texts())


def test_store_requires_keystore(pg_dsn, migrated_schema):
    from store import StoreConfigError

    with pytest.raises(StoreConfigError, match="keystore"):
        Store(pg_dsn, schema=migrated_schema)  # type: ignore[call-arg]
    with pytest.raises(StoreConfigError, match="keystore"):
        Store(pg_dsn, schema=migrated_schema, keystore={})  # type: ignore[arg-type]


def test_project_creation_creates_key_and_failed_insert_leaves_none(store, raw_conn):
    ks = store.keystore
    p = store.create_project("p")
    assert ks.has(p.id)
    kid = raw_conn.execute("SELECT key_id FROM project WHERE id = %s", (p.id,)).fetchone()[0]
    from store.crypto import key_id_of

    assert bytes(kid) == key_id_of(ks.get(p.id))

    class Boom(Exception):
        pass

    orig = ks.create

    def failing_create(pid, key):
        raise Boom()

    ks.create = failing_create
    try:
        with pytest.raises(Boom):
            store.create_project("q")
    finally:
        ks.create = orig
    assert [x.name for x in store.list_projects()] == ["p"]  # 키를 못 쓰면 행도 없음
    assert ks.list_ids() == [p.id]


# -- crypto-shredding ------------------------------------------------------------------


def test_delete_project_deletes_rows_then_key(store, raw_conn):
    ks = store.keystore
    p, *_ = _fill(store, "del")
    keep, *_ = _fill(store, "keep")
    counts = store.delete_project(p.id)
    assert counts["project"] == 1 and counts["key"] == 1 and counts["key_delete_failed"] == 0
    assert not ks.has(p.id) and ks.has(keep.id)
    assert verify_store(store)["problems"] == []
    with pytest.raises(NotFound):
        store.delete_project(p.id)


def test_key_deletion_failure_is_reported_audited_and_purged(store, raw_conn):
    ks = store.keystore
    p = store.create_project("p")
    orig = ks.delete

    def broken(pid):
        raise OSError("키 저장소 잠김")

    ks.delete = broken
    with capture_logs() as logs:
        counts = store.delete_project(p.id)
    ks.delete = orig
    assert counts["project"] == 1 and counts["key"] == 0 and counts["key_delete_failed"] == 1
    assert any("데이터 키를 지우지 못함" in t for t in logs.texts())
    assert ks.has(p.id)  # 행은 지워졌고 키만 남음
    failed = [e for e in store.list_audit() if e.action == "key.delete_failed"]
    assert len(failed) == 1 and failed[0].project_id is None
    assert failed[0].detail == {"project_id": str(p.id), "reason": "project.delete", "error_type": "OSError"}
    out = store.purge_orphan_keys()
    assert out == {"deleted": [str(p.id)], "failed": []}
    assert not ks.has(p.id)
    assert [e.detail for e in store.list_audit() if e.action == "key.purge"] == [{"project_id": str(p.id)}]
    assert store.purge_orphan_keys() == {"deleted": [], "failed": []}


def test_purge_orphan_keys_scope(store):
    ks = store.keystore
    live = store.create_project("live")
    stranger = uuid.uuid4()  # 이 DB 에 기록이 없는 키 (다른 DB 의 것일 수 있음)
    ks.create(stranger, b"\x01" * 32)
    assert store.purge_orphan_keys() == {"deleted": [], "failed": []}
    assert ks.has(stranger) and ks.has(live.id)
    out = store.purge_orphan_keys(include_unrecorded=True)
    assert out == {"deleted": [str(stranger)], "failed": []}
    assert ks.has(live.id) and not ks.has(stranger)


# -- 작업 큐: requeue_stale 의 error 도 암호화 ------------------------------------------------


def test_requeue_stale_error_is_encrypted(store, raw_conn):
    p = store.create_project("p")
    job = store.enqueue(p.id, "analysis", {"n": 1}, max_attempts=1)
    store.claim("w")
    raw_conn.execute("UPDATE job SET heartbeat_at = now() - interval '1 hour' WHERE id = %s", (job.id,))
    [moved] = store.requeue_stale(60)
    assert moved.status == "failed" and moved.error["type"] == "StaleHeartbeat"
    raw = raw_conn.execute("SELECT error FROM job WHERE id = %s", (job.id,)).fetchone()[0]
    assert is_envelope(raw, _key_ids(raw_conn)[p.id]) and b"StaleHeartbeat" not in bytes(raw)
    assert store.get_job(job.id).error == moved.error


# -- 기존 평문 행의 암호화 단계 (0001 → 0002) ----------------------------------------------------


def _v1_dir(tmp_path):
    d = tmp_path / "m1"
    d.mkdir()
    src = resources.files("store").joinpath("migrations").joinpath("0001_init.sql")
    (d / "0001_init.sql").write_bytes(src.read_bytes())
    return d


def _insert_v1_project(conn, tag: str) -> dict:
    """0001 스키마에 평문 행을 직접 넣는다 (T-32 이전의 데이터베이스 흉내)."""
    from store import canonical_json, sha256_hex

    m = _marker(tag)
    pid, uid, s0, s1, cid, rid, jid = (uuid.uuid4() for _ in range(7))
    conn.execute("INSERT INTO project (id, name, settings, project_seed) VALUES (%s, %s, '{}'::jsonb, 1)",
                 (pid, "v1-" + tag))
    content = f"name\n{m}\n".encode()
    conn.execute("INSERT INTO upload (id, project_id, kind, original_name, sha256, size_bytes, content) "
                 "VALUES (%s, %s, 'csv', %s, %s, %s, %s)", (uid, pid, f"{m}.csv", sha256_hex(content),
                                                            len(content), content))
    for sid, payload, parent in ((s0, f"base:{m}".encode() * 20, None), (s1, f"next:{m}".encode(), s0)):
        conn.execute("INSERT INTO snapshot (id, project_id, step, parent_id, sha256, payload, n_rows, n_cols) "
                     "VALUES (%s, %s, 0, %s, %s, %s, 1, 1)",
                     (sid, pid, parent, sha256_hex(payload), zlib.compress(payload)))
    conn.execute("INSERT INTO change_log (id, project_id, from_snapshot, to_snapshot, entries) "
                 "VALUES (%s, %s, %s, %s, %s::jsonb)", (cid, pid, s0, s1, canonical_json([{"label": m}])))
    body = {"name": m, "x": 1.5}
    conn.execute("INSERT INTO doc (project_id, kind, version, body, sha256) VALUES (%s, 'mapping', 1, %s::jsonb, %s)",
                 (pid, canonical_json(body), sha256_hex(canonical_json(body).encode())))
    request = {"group": {"value": m}}
    result = f'{{"cells":["{m}"]}}'.encode()
    conn.execute("INSERT INTO analysis_run (id, project_id, sample_sha256, request, request_sha256, engine_version, "
                 "status, result, result_sha256, finished_at) VALUES (%s, %s, %s, %s::jsonb, %s, '0.1.0', 'done', "
                 "%s, %s, now())", (rid, pid, SAMPLE, canonical_json(request),
                                    sha256_hex(canonical_json(request).encode()), result, sha256_hex(result)))
    conn.execute("INSERT INTO job (id, project_id, kind, payload, status, result, error, finished_at, run_id) "
                 "VALUES (%s, %s, 'analysis', %s::jsonb, 'done', %s::jsonb, %s::jsonb, now(), %s)",
                 (jid, pid, canonical_json({"run_id": str(rid)}), canonical_json({"rows": [m]}),
                  canonical_json({"message": m}), rid))
    return {"pid": pid, "uid": uid, "s0": s0, "s1": s1, "rid": rid, "jid": jid, "marker": m, "content": content}


def test_encrypt_existing_plaintext_rows(pg_dsn, pg_schema, tmp_path):
    with psycopg.connect(pg_dsn) as conn:
        assert migrate(conn, pg_schema, migrations_dir=_v1_dir(tmp_path)) == [1]
    with connect_raw(pg_dsn, pg_schema) as raw:
        olds = [_insert_v1_project(raw, f"v{i}") for i in range(3)]
        assert any(o["marker"] in t for o in olds for t in _row_texts(raw, "job"))  # 표지 검사가 실제로 작동
    ks = recording_keystore()
    with capture_logs() as logs:
        with psycopg.connect(pg_dsn) as conn:
            assert migrate(conn, pg_schema) == [2, 3, 4, 5, 6, 7, 8]  # 0008 = T-55, 0007 = T-54, 0006 = T-52, 0003 = 메타데이터 (T-43), 0004 = 워커 생존 기록 (F9), 0005 = 계정 (T-50)
            report = encrypt_existing(conn, ks, pg_schema)
        # 값 11 개 = 10 + 프로젝트 이름 (T-43), 해시 4 개 = 업로드 1 + 스냅숏 2 + 실행 1 (T-43)
        assert report == {"projects": 3, "keys_created": 3, "values_encrypted": 3 * 11, "values_skipped": 0,
                          "hashes_protected": 3 * 4, "audit_rewritten": 0}
        markers = [o["marker"] for o in olds]
        with connect_raw(pg_dsn, pg_schema) as raw:
            _assert_no_plaintext(raw, markers + [MARK], _key_ids(raw))
        # 다시 실행: 아무것도 바꾸지 않음 (멱등)
        with psycopg.connect(pg_dsn) as conn:
            again = encrypt_existing(conn, ks, pg_schema)
        assert again == {"projects": 3, "keys_created": 0, "values_encrypted": 0, "values_skipped": 33,
                         "hashes_protected": 0, "audit_rewritten": 0}
        with Store(pg_dsn, schema=pg_schema, keystore=ks) as s:
            assert verify_store(s)["problems"] == []
            o = olds[0]
            up = s.get_upload(o["uid"])
            assert up.content == o["content"] and up.original_name == f"{o['marker']}.csv"
            assert s.get_snapshot(o["s0"]).payload == f"base:{o['marker']}".encode() * 20
            assert s.list_change_logs(o["pid"])[0].entries == [{"label": o["marker"]}]
            assert s.get_doc(o["pid"], "mapping").body == {"name": o["marker"], "x": 1.5}
            run = s.get_run(o["rid"])
            assert run.request == {"group": {"value": o["marker"]}} and o["marker"].encode() in run.result
            job = s.get_job(o["jid"])
            assert job.result == {"rows": [o["marker"]]} and job.error == {"message": o["marker"]}
            # 새 행도 같은 키로 이어 쓴다
            s.put_doc(o["pid"], "mapping", {"name": "new"})
            assert s.get_doc(o["pid"], "mapping").version == 2
    scan_db_for_keys(pg_dsn, pg_schema, all_keys(ks), logs.texts())


def test_encrypt_existing_is_resumable_per_project(pg_dsn, pg_schema, tmp_path, monkeypatch):
    import store.encryption as enc

    with psycopg.connect(pg_dsn) as conn:
        migrate(conn, pg_schema, migrations_dir=_v1_dir(tmp_path))
    with connect_raw(pg_dsn, pg_schema) as raw:
        olds = [_insert_v1_project(raw, f"r{i}") for i in range(3)]
    ks = MemoryKeyStore()
    real = enc._encrypt_project
    calls = {"n": 0}

    def crash_on_second(cur, key, report):
        calls["n"] += 1
        real(cur, key, report)
        if calls["n"] == 2:
            raise RuntimeError("중간에 멈춤")

    monkeypatch.setattr(enc, "_encrypt_project", crash_on_second)
    with psycopg.connect(pg_dsn) as conn:
        migrate(conn, pg_schema)
        with pytest.raises(RuntimeError):
            encrypt_existing(conn, ks, pg_schema)
    monkeypatch.setattr(enc, "_encrypt_project", real)
    order = sorted(o["pid"] for o in olds)
    with connect_raw(pg_dsn, pg_schema) as raw:
        kids = {r[0]: r[1] for r in raw.execute("SELECT id, key_id FROM project").fetchall()}
    # 첫 프로젝트는 커밋됨, 두 번째는 되돌려짐 (키는 만들어졌지만 key_id 는 NULL), 세 번째는 아직
    assert kids[order[0]] is not None and kids[order[1]] is None and kids[order[2]] is None
    assert ks.has(order[1])
    with psycopg.connect(pg_dsn) as conn:
        report = encrypt_existing(conn, ks, pg_schema)
    # 두 번째 프로젝트는 남은 키를 다시 쓴다 (새로 만들지 않음)
    assert report["keys_created"] == 1 and report["values_encrypted"] == 22 and report["values_skipped"] == 11
    with Store(pg_dsn, schema=pg_schema, keystore=ks) as s:
        assert verify_store(s)["problems"] == []
    with connect_raw(pg_dsn, pg_schema) as raw:
        _assert_no_plaintext(raw, [o["marker"] for o in olds], _key_ids(raw))


def test_encrypt_existing_refuses_wrong_key(pg_dsn, migrated_schema):
    ks = MemoryKeyStore()
    with Store(pg_dsn, schema=migrated_schema, keystore=ks) as s:
        p = s.create_project("p")
    ks.delete(p.id)
    ks.create(p.id, b"\x02" * 32)
    with psycopg.connect(pg_dsn) as conn:
        with pytest.raises(KeyUnavailable):
            encrypt_existing(conn, ks, migrated_schema)


def test_migrate_dsn_runs_encryption_step(pg_dsn, pg_schema, tmp_path):
    from store.setup import migrate_dsn

    with psycopg.connect(pg_dsn) as conn:
        migrate(conn, pg_schema, migrations_dir=_v1_dir(tmp_path))
    with connect_raw(pg_dsn, pg_schema) as raw:
        old = _insert_v1_project(raw, "setup")
    ks = MemoryKeyStore()
    assert migrate_dsn(pg_dsn, pg_schema, keystore=ks) == [2, 3, 4, 5, 6, 7, 8]  # 0008 = T-55, 0007 = T-54, 0006 = T-52, 0004 = 워커 생존 기록 (F9), 0005 = 계정 (T-50)
    with connect_raw(pg_dsn, pg_schema) as raw:
        _assert_no_plaintext(raw, [old["marker"]], _key_ids(raw))
