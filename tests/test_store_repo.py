"""store.Store 저장소 API: CRUD, 불변·해시 검증(손상 감지), 문서 버전, 분석 실행 멱등성,
크기 한도, 프로젝트 삭제 완전성, CHECK 제약, 오류 메시지에 DSN·값이 없음."""

from __future__ import annotations

import threading
import uuid
import zlib

import psycopg
import pytest
from store_fixtures import migrated_schema, pg_dsn, pg_schema, raw_conn, store  # noqa: F401

from store import (
    ImmutableError,
    IntegrityError,
    InvalidArgument,
    MemoryKeyStore,
    NotFound,
    PayloadTooLarge,
    Store,
    StoreConfigError,
    StoreConnectionError,
    StoreDatabaseError,
    canonical_json,
    sha256_hex,
)

SAMPLE = "a" * 64


def _run_threads(n: int, fn) -> list:
    barrier = threading.Barrier(n)
    out: list = [None] * n
    errors: list[BaseException] = []

    def target(i: int) -> None:
        try:
            barrier.wait()
            out[i] = fn(i)
        except BaseException as exc:  # pragma: no cover - 실패 보고용
            errors.append(exc)

    threads = [threading.Thread(target=target, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    assert errors == []
    return out


# -- 프로젝트 --------------------------------------------------------------------


def test_project_crud(store):
    p = store.create_project("설문 A", settings={"b": 1, "a": [1, 2]}, project_seed=12345)
    assert isinstance(p.id, uuid.UUID)
    assert p.settings == {"a": [1, 2], "b": 1}
    assert p.project_seed == 12345
    assert store.get_project(p.id) == p
    assert store.get_project(str(p.id)) == p
    q = store.update_project(p.id, name="설문 B")
    assert q.name == "설문 B" and q.settings == p.settings and q.updated_at >= p.updated_at
    q2 = store.update_project(p.id, settings={"x": True})
    assert q2.settings == {"x": True} and q2.name == "설문 B"
    assert [x.id for x in store.list_projects()] == [p.id]
    auto = store.create_project("시드 자동")
    assert 0 <= auto.project_seed < 2**63
    with pytest.raises(NotFound):
        store.get_project(uuid.uuid4())
    with pytest.raises(InvalidArgument):
        store.create_project("")
    with pytest.raises(InvalidArgument):
        store.get_project("not-a-uuid")


def test_settings_canonical_json_rejects_nan(store):
    with pytest.raises(InvalidArgument):
        store.create_project("x", settings={"v": float("nan")})


# -- 업로드 ----------------------------------------------------------------------


def test_upload_roundtrip_and_name_kept_verbatim(store):
    p = store.create_project("p")
    name = "../../etc/passwd 응답.sav"
    info = store.add_upload(p.id, "sav", name, b"\x00\x01binary")
    assert info.original_name == name
    assert info.sha256 == sha256_hex(b"\x00\x01binary") and info.size_bytes == 8
    up = store.get_upload(info.id)
    assert up.content == b"\x00\x01binary"
    assert [u.id for u in store.list_uploads(p.id)] == [info.id]
    with pytest.raises(InvalidArgument):
        store.add_upload(p.id, "exe", "a", b"x")
    with pytest.raises(NotFound):
        store.add_upload(uuid.uuid4(), "sav", "a", b"x")


def test_upload_corruption_detected(store, raw_conn):
    p = store.create_project("p")
    info = store.add_upload(p.id, "csv", "a.csv", b"abcdef")
    raw_conn.execute(
        "UPDATE upload SET content = set_byte(content, 0, get_byte(content, 0) # 1) WHERE id = %s",
        (info.id,),
    )
    with pytest.raises(IntegrityError):
        store.get_upload(info.id)


# -- 스냅숏 ----------------------------------------------------------------------


def test_snapshot_roundtrip_dedup_and_compression(store, raw_conn):
    p = store.create_project("p")
    payload = b'{"rows":[1,2,3]}' * 1000
    s1, created = store.put_snapshot(p.id, payload, step=0, n_rows=3, n_cols=1)
    assert created and s1.sha256 == sha256_hex(payload)
    s2, created2 = store.put_snapshot(p.id, payload, step=5, n_rows=3, n_cols=1)
    assert not created2 and s2.id == s1.id
    child, _ = store.put_snapshot(p.id, b"child", step=1, n_rows=1, n_cols=1, parent_id=s1.id)
    assert child.parent_id == s1.id
    full = store.get_snapshot(s1.id)
    assert full.payload == payload
    assert store.get_snapshot_by_sha(p.id, s1.sha256).id == s1.id
    stored = bytes(raw_conn.execute("SELECT payload FROM snapshot WHERE id = %s", (s1.id,)).fetchone()[0])
    # T-32: 압축한 뒤 암호화한다 (저장 바이트는 봉투; 압축 덕에 원문보다 작음, 원문 조각 없음)
    assert len(stored) < len(payload) and b'{"rows"' not in stored
    assert [s.id for s in store.list_snapshots(p.id)] == [s1.id, child.id]
    # 다른 프로젝트의 부모는 거부
    other = store.create_project("q")
    with pytest.raises(NotFound):
        store.put_snapshot(other.id, b"z", step=1, n_rows=0, n_cols=0, parent_id=s1.id)


def test_snapshot_corruption_flipped_byte(store, raw_conn):
    p = store.create_project("p")
    payload = bytes(range(256)) * 50
    s, _ = store.put_snapshot(p.id, payload, step=0, n_rows=1, n_cols=1)
    raw_conn.execute(
        "UPDATE snapshot SET payload = set_byte(payload, 20, get_byte(payload, 20) # 255) WHERE id = %s",
        (s.id,),
    )
    with pytest.raises(IntegrityError):
        store.get_snapshot(s.id)


def test_snapshot_corruption_valid_zlib_wrong_content(store, raw_conn):
    from store.crypto import aad

    p = store.create_project("p")
    s, _ = store.put_snapshot(p.id, b"original", step=0, n_rows=1, n_cols=1)
    # T-32: 올바른 키·AAD 로 암호화한 다른 내용 (봉투·압축은 유효, 해시만 다름)
    with store._tx() as cur:
        key = store._key(cur, p.id)
    forged = key.seal(zlib.compress(b"tampered"), aad(p.id, "snapshot", s.id, "payload"))
    raw_conn.execute("UPDATE snapshot SET payload = %s WHERE id = %s", (forged, s.id))
    with pytest.raises(IntegrityError, match="해시"):
        store.get_snapshot(s.id)
    # 평문 zlib 을 넣으면 봉투가 아니므로 거부
    raw_conn.execute("UPDATE snapshot SET payload = %s WHERE id = %s", (zlib.compress(b"tampered"), s.id))
    with pytest.raises(IntegrityError, match="봉투"):
        store.get_snapshot(s.id)


# -- 변경 기록 --------------------------------------------------------------------


def test_change_log(store):
    p = store.create_project("p")
    a, _ = store.put_snapshot(p.id, b"a", step=0, n_rows=1, n_cols=1)
    b, _ = store.put_snapshot(p.id, b"b", step=1, n_rows=1, n_cols=1, parent_id=a.id)
    c = store.add_change_log(p.id, b.id, [{"op": "recode", "z": 1, "a": 2}], from_snapshot=a.id)
    assert c.entries == [{"a": 2, "op": "recode", "z": 1}]
    assert [x.id for x in store.list_change_logs(p.id)] == [c.id]
    with pytest.raises(InvalidArgument):
        store.add_change_log(p.id, b.id, {"not": "list"})


# -- 문서 ------------------------------------------------------------------------


def test_doc_versions_and_identical_body_noop(store):
    p = store.create_project("p")
    d1, c1 = store.put_doc(p.id, "mapping", {"b": 1, "a": 2})
    assert c1 and d1.version == 1
    assert d1.sha256 == sha256_hex(canonical_json({"a": 2, "b": 1}).encode())
    d1b, c1b = store.put_doc(p.id, "mapping", {"a": 2, "b": 1})  # 키 순서만 다름 → 같은 문서
    assert not c1b and d1b.version == 1
    d2, c2 = store.put_doc(p.id, "mapping", {"a": 3})
    assert c2 and d2.version == 2
    d3, c3 = store.put_doc(p.id, "mapping", {"b": 1, "a": 2})  # 최신과 다르면 같은 옛 내용도 새 버전
    assert c3 and d3.version == 3
    assert store.get_doc(p.id, "mapping").version == 3
    assert store.get_doc(p.id, "mapping", 1).body == {"a": 2, "b": 1}
    assert [d.version for d in store.list_doc_versions(p.id, "mapping")] == [1, 2, 3]
    m1, _ = store.put_doc(p.id, "model", [1, 2])
    assert m1.version == 1
    with pytest.raises(NotFound):
        store.get_doc(p.id, "hypotheses")
    with pytest.raises(InvalidArgument):
        store.put_doc(p.id, "Bad Kind", {})


def test_doc_concurrent_writers_get_contiguous_versions(store):
    p = store.create_project("p")
    per_thread = 5

    def writer(i: int):
        return [store.put_doc(p.id, "settings", {"thread": i, "k": k})[0].version for k in range(per_thread)]

    out = _run_threads(8, writer)
    versions = sorted(v for vs in out for v in vs)
    assert versions == list(range(1, 8 * per_thread + 1))
    for vs in out:  # 한 스레드 안에서는 버전이 증가
        assert vs == sorted(vs)


def test_doc_concurrent_identical_body_one_version(store):
    p = store.create_project("p")
    out = _run_threads(8, lambda i: store.put_doc(p.id, "hypotheses", {"h": [1, 2]}))
    assert sum(1 for _, created in out if created) == 1
    assert {d.version for d, _ in out} == {1}


# -- 분석 실행 --------------------------------------------------------------------


def test_run_idempotent_and_seed_null_handling(store):
    p = store.create_project("p")
    req = {"analysis": "descriptives", "vars": ["x"]}
    r1, c1 = store.get_or_create_run(p.id, SAMPLE, req, "0.1.0")
    r2, c2 = store.get_or_create_run(p.id, SAMPLE, {"vars": ["x"], "analysis": "descriptives"}, "0.1.0")
    assert c1 and not c2 and r1.id == r2.id and r1.seed is None
    r3, c3 = store.get_or_create_run(p.id, SAMPLE, req, "0.1.0", seed=0)
    assert c3 and r3.id != r1.id and r3.seed == 0
    r4, c4 = store.get_or_create_run(p.id, SAMPLE, req, "0.1.0", seed=0)
    assert not c4 and r4.id == r3.id
    r5, _ = store.get_or_create_run(p.id, SAMPLE, req, "0.2.0")
    r6, _ = store.get_or_create_run(p.id, "b" * 64, req, "0.1.0")
    assert len({r1.id, r3.id, r5.id, r6.id}) == 4
    assert r1.request_sha256 == sha256_hex(canonical_json(req).encode())
    assert r1.status == "pending" and r1.result is None
    with pytest.raises(InvalidArgument):
        store.get_or_create_run(p.id, "XYZ", req, "0.1.0")


def test_run_concurrent_get_or_create_returns_one_row(store, raw_conn):
    p = store.create_project("p")
    req = {"analysis": "process", "model": 4}
    out = _run_threads(8, lambda i: store.get_or_create_run(p.id, SAMPLE, req, "0.1.0", seed=42))
    assert len({r.id for r, _ in out}) == 1
    assert sum(1 for _, created in out if created) == 1
    n = raw_conn.execute("SELECT count(*) FROM analysis_run WHERE project_id = %s", (p.id,)).fetchone()[0]
    assert n == 1
    out_null = _run_threads(8, lambda i: store.get_or_create_run(p.id, SAMPLE, req, "0.1.0"))
    assert len({r.id for r, _ in out_null}) == 1


def test_run_finish_immutable_and_fail(store):
    p = store.create_project("p")
    run, _ = store.get_or_create_run(p.id, SAMPLE, {"a": 1}, "0.1.0")
    result = b'{"status":"ok","tables":[]}'
    done = store.finish_run(run.id, result, expected_sha256=sha256_hex(result))
    assert done.status == "done" and done.result == result and done.result_sha256 == sha256_hex(result)
    assert done.finished_at is not None
    with pytest.raises(ImmutableError):
        store.finish_run(run.id, b"other")
    with pytest.raises(ImmutableError):
        store.finish_run(run.id, result)
    with pytest.raises(ImmutableError):
        store.fail_run(run.id, {"type": "X", "message": "m"})
    assert store.get_run(run.id).result == result
    again, created = store.get_or_create_run(p.id, SAMPLE, {"a": 1}, "0.1.0")
    assert not created and again.status == "done" and again.result == result

    run2, _ = store.get_or_create_run(p.id, SAMPLE, {"a": 2}, "0.1.0")
    with pytest.raises(IntegrityError):
        store.finish_run(run2.id, b"x", expected_sha256="0" * 64)
    failed = store.fail_run(run2.id, {"type": "ValueError", "message": "bad"})
    assert failed.status == "failed" and failed.error == {"message": "bad", "type": "ValueError"}
    with pytest.raises(ImmutableError):
        store.finish_run(run2.id, b"x")
    with pytest.raises(NotFound):
        store.finish_run(uuid.uuid4(), b"x")


def test_run_result_corruption_detected(store, raw_conn):
    p = store.create_project("p")
    run, _ = store.get_or_create_run(p.id, SAMPLE, {"a": 1}, "0.1.0")
    store.finish_run(run.id, b'{"value":1.25}')
    raw_conn.execute(
        "UPDATE analysis_run SET result = set_byte(result, 3, get_byte(result, 3) # 1) WHERE id = %s",
        (run.id,),
    )
    with pytest.raises(IntegrityError):
        store.get_run(run.id)
    with pytest.raises(IntegrityError):
        store.get_or_create_run(p.id, SAMPLE, {"a": 1}, "0.1.0")


# -- 크기 한도 --------------------------------------------------------------------


def test_payload_size_limit(pg_dsn, migrated_schema):
    with Store(pg_dsn, schema=migrated_schema, max_payload_bytes=100, keystore=MemoryKeyStore()) as s:
        p = s.create_project("p")
        s.add_upload(p.id, "csv", "a", b"x" * 100)
        with pytest.raises(PayloadTooLarge):
            s.add_upload(p.id, "csv", "a", b"x" * 101)
        with pytest.raises(PayloadTooLarge):
            s.put_snapshot(p.id, b"x" * 101, step=0, n_rows=0, n_cols=0)
        with pytest.raises(PayloadTooLarge):
            s.put_doc(p.id, "model", {"v": "x" * 200})
        with pytest.raises(PayloadTooLarge):
            s.enqueue(p.id, "analysis", {"v": "x" * 200})
        run, _ = s.get_or_create_run(p.id, SAMPLE, {"a": 1}, "0.1.0")
        with pytest.raises(PayloadTooLarge):
            s.finish_run(run.id, b"x" * 101)


def test_default_payload_limit_is_200mb(store):
    assert store.max_payload_bytes == 200 * 1024 * 1024


# -- 프로젝트 삭제 ----------------------------------------------------------------


def _fill_project(store: Store, name: str):
    p = store.create_project(name)
    store.add_upload(p.id, "sav", "a.sav", b"raw")
    a, _ = store.put_snapshot(p.id, b"snap-" + name.encode(), step=0, n_rows=1, n_cols=1)
    b, _ = store.put_snapshot(p.id, b"snap2-" + name.encode(), step=1, n_rows=1, n_cols=1, parent_id=a.id)
    store.add_change_log(p.id, b.id, [{"op": "x"}], from_snapshot=a.id)
    store.put_doc(p.id, "mapping", {"m": 1})
    store.put_doc(p.id, "mapping", {"m": 2})
    run, _ = store.get_or_create_run(p.id, SAMPLE, {"a": 1}, "0.1.0")
    store.finish_run(run.id, b"{}")
    store.enqueue(p.id, "analysis", {"run": str(run.id)}, run_id=run.id)
    store.enqueue(p.id, "analysis", {"n": 2})
    store.append_audit("test.event", {"k": 1}, project_id=p.id)
    return p


def _tables_with_project_id(conn, schema: str) -> list[str]:
    rows = conn.execute(
        "SELECT table_name FROM information_schema.columns "
        "WHERE table_schema = %s AND column_name = 'project_id' ORDER BY table_name",
        (schema,),
    ).fetchall()
    return [r[0] for r in rows]


def test_delete_project_removes_every_row(store, raw_conn, migrated_schema):
    from psycopg import sql

    victim = _fill_project(store, "victim")
    keep = _fill_project(store, "keep")
    tables = _tables_with_project_id(raw_conn, migrated_schema)
    assert set(tables) == {"upload", "snapshot", "change_log", "doc", "analysis_run", "job", "audit"}

    def count(table: str, pid) -> int:
        q = sql.SQL("SELECT count(*) FROM {} WHERE project_id = %s").format(sql.Identifier(table))
        return raw_conn.execute(q, (pid,)).fetchone()[0]

    before = {t: count(t, victim.id) for t in tables}
    assert all(n > 0 for n in before.values())
    counts = store.delete_project(victim.id)
    # T-32: 행 수 + 지운 키 수 (crypto-shredding)
    assert counts == {**before, "project": 1, "key": 1, "key_delete_failed": 0}
    for t in tables:
        assert count(t, victim.id) == 0, t
        assert count(t, keep.id) > 0, t
    assert raw_conn.execute("SELECT count(*) FROM project WHERE id = %s", (victim.id,)).fetchone()[0] == 0
    # 삭제 기록은 project_id 없이 남는다 (자료 값 없음)
    entries = [e for e in store.list_audit() if e.action == "project.delete"]
    assert len(entries) == 1 and entries[0].project_id is None
    assert entries[0].detail == {"project_id": str(victim.id),
                                 "counts": {k: v for k, v in counts.items() if not k.startswith("key")}}
    with pytest.raises(NotFound):
        store.delete_project(victim.id)


def test_delete_project_refuses_unknown_project_table(store, raw_conn):
    p = store.create_project("p")
    raw_conn.execute("CREATE TABLE future_t (project_id uuid REFERENCES project(id) ON DELETE CASCADE)")
    with pytest.raises(Exception, match="future_t"):
        store.delete_project(p.id)
    assert store.get_project(p.id).id == p.id  # 롤백됨


# -- 감사 기록 --------------------------------------------------------------------


def test_audit_details_contain_no_data_values(store):
    p = store.create_project("비밀 프로젝트", settings={"secret_setting": "SECRET-SETTING-QQ"})
    store.add_upload(p.id, "csv", "응답자명단.csv", b"name,score\nKIMQZX,SCOREQZX\n")
    store.put_snapshot(p.id, b"VALUE-123", step=0, n_rows=1, n_cols=1)
    text = canonical_json([e.detail for e in store.list_audit(p.id)])
    # 무작위 uuid·해시(16진수)와 우연히 겹치지 않도록 16진수가 아닌 글자로 된 값을 쓴다.
    for forbidden in ("KIMQZX", "SCOREQZX", "VALUE-123", "응답자명단", "SECRET-SETTING-QQ", "비밀"):
        assert forbidden not in text
    assert {e.action for e in store.list_audit(p.id)} == {"project.create", "upload.add", "snapshot.put"}


# -- CHECK 제약 -------------------------------------------------------------------


@pytest.mark.parametrize(
    "stmt",
    [
        "UPDATE job SET status = 'weird' WHERE project_id = %s",
        "UPDATE job SET progress = -1 WHERE project_id = %s",
        "UPDATE job SET max_attempts = 0 WHERE project_id = %s",
        "UPDATE job SET status = 'running' WHERE project_id = %s",
        "UPDATE analysis_run SET status = 'running' WHERE project_id = %s",
        "UPDATE analysis_run SET status = 'pending' WHERE project_id = %s",
        "UPDATE upload SET kind = 'exe' WHERE project_id = %s",
        "UPDATE upload SET sha256 = 'XYZ' WHERE project_id = %s",
        "UPDATE doc SET kind = 'Bad Kind' WHERE project_id = %s",
        "UPDATE snapshot SET n_rows = -1 WHERE project_id = %s",
    ],
)
def test_check_constraints(store, raw_conn, stmt):
    p = _fill_project(store, "c")
    with pytest.raises(psycopg.errors.CheckViolation):
        raw_conn.execute(stmt, (p.id,))


# -- 보안: 오류 메시지 ------------------------------------------------------------


def test_errors_do_not_leak_dsn_or_values(pg_dsn, store, raw_conn):
    p = store.create_project("p")
    secret_value = "RESPONDENT-VALUE-777"
    # 드라이버 오류(유니크 위반)의 DETAIL 에는 값이 들어가지만 바깥으로는 SQLSTATE 만 나온다.
    raw_conn.execute(
        "INSERT INTO doc (project_id, kind, version, body, sha256) VALUES (%s, 'mapping', 1, %s, %s)",
        (p.id, canonical_json({"v": secret_value}).encode(), "c" * 64),
    )
    with pytest.raises(StoreDatabaseError) as info:
        with store._tx() as cur:
            cur.execute(
                "INSERT INTO doc (project_id, kind, version, body, sha256) VALUES (%s, 'mapping', 1, %s, %s)",
                (p.id, canonical_json({"v": secret_value}).encode(), "c" * 64),
            )
    assert info.value.sqlstate == "23505"
    msg = str(info.value)
    assert secret_value not in msg and str(p.id) not in msg
    assert pg_dsn not in msg and pg_dsn not in repr(store)


def test_connection_error_message_has_no_dsn(monkeypatch):
    # 닫힌 포트로의 연결 정보 (실제 서버·계정 아님)
    bad = psycopg.conninfo.make_conninfo(host="127.0.0.1", port=1, dbname="nodb", connect_timeout=1)
    with pytest.raises(StoreConnectionError) as info:
        Store(bad, connect_timeout_s=1.0, keystore=MemoryKeyStore())
    assert bad not in str(info.value) and "nodb" not in str(info.value)
    monkeypatch.delenv("ANALYSIS03_DSN", raising=False)
    with pytest.raises(StoreConfigError, match="ANALYSIS03_DSN"):
        Store.from_env()
