"""T-32: tools/backup.py · tools/restore.py 복원 훈련 (로컬 테스트 PostgreSQL 에 자체 데이터베이스를 만들고 지움).

프로젝트·자료 만들기 → 백업(덤프 + manifest + 키 묶음) → 원본 데이터베이스 삭제 → 새 데이터베이스·빈 키 저장소에
복원 → 무결성 검사 통과. 음성 사례: 틀린 암호, 키 묶음 없음, 바뀐 덤프, 같은 폴더의 키, 비어 있지 않은 대상,
pg_dump 없음, 지운 프로젝트(crypto-shredding)가 옛 백업에서 되살아나지 않음.
F10: 계정 모드의 서버 키(``__server__``)도 키 묶음에 들어가고 복원되며, 무결성 검사가 계정(app_user)을 복호화한다.

데이터베이스 이름은 ``a03_t32_`` 로 시작한다. DSN 은 ANALYSIS03_TEST_DSN 에서만 읽는다.
"""

from __future__ import annotations

import importlib.util
import json
import os
import secrets
import shutil
import sys
from pathlib import Path

import pytest
from store_fixtures import SKIP_REASON, TEST_DSN_ENV, assert_no_key_material, capture_logs

REPO = Path(__file__).resolve().parents[1]
PASSPHRASE = "test passphrase " + "q" * 8
SAMPLE = "b" * 64


def _load(name: str):
    path = REPO / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"a03_tools_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(str(path.parent))
    return mod


backup_tool = _load("backup")
restore_tool = _load("restore")


@pytest.fixture
def base_dsn() -> str:
    dsn = os.environ.get(TEST_DSN_ENV)
    if not dsn:
        pytest.skip(SKIP_REASON)
    if shutil.which("pg_dump") is None or shutil.which("pg_restore") is None:
        pytest.skip("pg_dump/pg_restore 가 PATH 에 없음")
    tool, server = backup_tool.tool_major(shutil.which("pg_dump")), backup_tool.server_major(dsn)
    if tool != server:
        pytest.skip(f"pg_dump 주 버전({tool})이 테스트 서버({server})와 달라 백업·복원 테스트를 건너뜀")
    return dsn


@pytest.fixture
def databases(base_dsn):
    """새 데이터베이스를 만드는 함수. 테스트가 끝나면 모두 지운다."""
    import psycopg
    from psycopg import conninfo, sql

    made: list[str] = []

    def make() -> str:
        name = "a03_t32_" + secrets.token_hex(6)
        with psycopg.connect(base_dsn, autocommit=True) as conn:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        made.append(name)
        return conninfo.make_conninfo(base_dsn, dbname=name)

    def drop(dsn: str) -> None:
        name = conninfo.conninfo_to_dict(dsn)["dbname"]
        with psycopg.connect(base_dsn, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))

    make.drop = drop  # type: ignore[attr-defined]
    try:
        yield make
    finally:
        for name in made:
            with psycopg.connect(base_dsn, autocommit=True) as conn:
                conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def _secrets_of(dsn: str) -> list[str]:
    from psycopg import conninfo

    return [dsn] + [str(v) for k, v in conninfo.conninfo_to_dict(dsn).items() if k != "dbname" and len(str(v)) >= 4]


def _populate(dsn: str, keystore) -> dict:
    import store
    from store.setup import migrate_dsn

    migrate_dsn(dsn, keystore=keystore)
    out = {}
    with store.Store(dsn, keystore=keystore, min_size=1, max_size=2) as st:
        for tag in ("alpha", "beta"):
            p = st.create_project(f"project-{tag}")
            up = st.add_upload(p.id, "csv", f"{tag}.csv", f"id,score\n1,{tag}\n".encode())
            s0, _ = st.put_snapshot(p.id, f"snapshot-{tag}".encode() * 30, step=0, n_rows=1, n_cols=2)
            s1, _ = st.put_snapshot(p.id, f"next-{tag}".encode(), step=1, n_rows=1, n_cols=2, parent_id=s0.id)
            st.add_change_log(p.id, s1.id, [{"op": "recode", "label": tag}], from_snapshot=s0.id)
            st.put_doc(p.id, "mapping", {"variables": [tag]})
            run, _ = st.get_or_create_run(p.id, SAMPLE, {"analysis": tag}, "0.1.0")
            st.finish_run(run.id, f'{{"result":"{tag}"}}'.encode())
            job = st.enqueue(p.id, "analysis", {"run_id": str(run.id)}, run_id=run.id)
            st.claim("w")
            st.finish(job.id, "w", result={"display_order": [tag]}, run_id=run.id)
            out[tag] = {"project": p.id, "upload": up.id, "snapshot": s0.id, "run": run.id, "job": job.id}
    return out


def _env(monkeypatch, dsn: str, keystore_dir: Path, passphrase: str | None = PASSPHRASE) -> None:
    monkeypatch.setenv("ANALYSIS03_DSN", dsn)
    monkeypatch.setenv("ANALYSIS03_KEYSTORE", f"file:{keystore_dir}")
    if passphrase is None:
        monkeypatch.delenv("ANALYSIS03_BACKUP_PASSPHRASE", raising=False)
    else:
        monkeypatch.setenv("ANALYSIS03_BACKUP_PASSPHRASE", passphrase)
    monkeypatch.delenv("ANALYSIS03_PG_BIN", raising=False)


@pytest.fixture
def made_backup(databases, tmp_path, monkeypatch, capsys):
    """원본 데이터베이스 + 파일 키 저장소 + 백업 (키 묶음 포함). 원본은 지운 상태로 넘긴다."""
    import store

    src = databases()
    ks_dir = tmp_path / "keys-src"
    ks = store.FileKeyStore(ks_dir)
    data = _populate(src, ks)
    out, keys_out = tmp_path / "backups", tmp_path / "key-bundles"
    _env(monkeypatch, src, ks_dir)
    with capture_logs() as logs:
        code = backup_tool.main(["--out", str(out), "--keys-out", str(keys_out)])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    [bdir] = list(out.iterdir())
    [bundle] = list(keys_out.iterdir())
    manifest = json.loads((bdir / "manifest.json").read_text(encoding="utf-8"))
    keys = [ks.get(p) for p in ks.list_ids()]
    texts = [captured.out, captured.err, json.dumps(manifest), *logs.texts()]
    for s in _secrets_of(src):
        for t in texts:
            assert s not in t
    assert_no_key_material(keys, texts + [bundle.read_text(encoding="utf-8")], [(bdir / "db.dump").read_bytes()])
    databases.drop(src)
    return {"dir": bdir, "bundle": bundle, "manifest": manifest, "data": data, "keys": keys, "ks_dir": ks_dir,
            "src": src}


def test_manifest_contents(made_backup):
    m = made_backup["manifest"]
    assert m["format"] == "analysis-03.backup.v1" and m["schema_version"] == 6 and m["projects"] == 2
    assert m["row_counts"]["project"] == 2 and m["row_counts"]["snapshot"] == 4 and m["row_counts"]["job"] == 2
    assert m["dump"]["sha256"] == backup_tool.sha256_file(made_backup["dir"] / "db.dump")
    assert m["key_bundle"]["project_count"] == 2 and m["unknown_tables"] == []
    assert {"app_version", "engine_version", "created_at", "pg_dump_version"} <= set(m)
    if os.name == "posix":
        assert (made_backup["bundle"].stat().st_mode & 0o077) == 0


def test_full_drill_restore_into_fresh_database_with_new_keystore(made_backup, databases, tmp_path, monkeypatch,
                                                                 capsys):
    import store

    target = databases()
    new_ks = tmp_path / "keys-new-pc"
    _env(monkeypatch, target, new_ks)
    code = restore_tool.main(["--backup", str(made_backup["dir"]), "--keys", str(made_backup["bundle"])])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert "무결성 검사 통과" in captured.out and "키 가져옴 2" in captured.out
    for s in _secrets_of(target):
        assert s not in captured.out + captured.err
    ks = store.FileKeyStore(new_ks)
    assert sorted(ks.list_ids(), key=str) == sorted((d["project"] for d in made_backup["data"].values()), key=str)
    with store.Store(target, keystore=ks, min_size=1, max_size=2) as st:
        report = store.verify_store(st)
        assert report["problems"] == []
        assert report["checked"] == {"project": 2, "upload": 2, "snapshot": 4, "analysis_run": 2, "change_log": 2,
                                     "doc": 2, "job": 2, "app_user": 0}
        a = made_backup["data"]["alpha"]
        assert st.get_upload(a["upload"]).content == b"id,score\n1,alpha\n"
        assert st.get_snapshot(a["snapshot"]).payload == b"snapshot-alpha" * 30
        assert st.get_run(a["run"]).result == b'{"result":"alpha"}'
        assert st.get_job(a["job"]).result == {"display_order": ["alpha"]}
    # 같은 키 저장소로 다시 복원 (같은 PC): 키는 이미 있음
    target2 = databases()
    _env(monkeypatch, target2, new_ks)
    assert restore_tool.main(["--backup", str(made_backup["dir"]), "--keys", str(made_backup["bundle"])]) == 0
    assert "이미 있음 2" in capsys.readouterr().out


def _is_empty(dsn: str) -> bool:
    import psycopg

    with psycopg.connect(dsn) as conn:
        return conn.execute(restore_tool._NON_EMPTY_SQL).fetchone()[0] == 0


def test_wrong_passphrase_refused_before_restore(made_backup, databases, tmp_path, monkeypatch, capsys):
    target = databases()
    _env(monkeypatch, target, tmp_path / "ks", passphrase="not the right passphrase")
    code = restore_tool.main(["--backup", str(made_backup["dir"]), "--keys", str(made_backup["bundle"])])
    assert code == 3
    assert "암호가 틀렸거나" in capsys.readouterr().err
    assert _is_empty(target)


def test_missing_key_bundle_fails_integrity_check(made_backup, databases, tmp_path, monkeypatch, capsys):
    target = databases()
    _env(monkeypatch, target, tmp_path / "empty-ks")
    code = restore_tool.main(["--backup", str(made_backup["dir"])])
    err = capsys.readouterr().err
    assert code == 4
    assert "KeyUnavailable" in err and "되살릴 수 없음" in err
    for d in made_backup["data"].values():
        assert str(d["project"]) in err


def test_tampered_dump_refused(made_backup, databases, tmp_path, monkeypatch, capsys):
    dump = made_backup["dir"] / "db.dump"
    raw = bytearray(dump.read_bytes())
    raw[len(raw) // 2] ^= 0x01
    dump.write_bytes(bytes(raw))
    target = databases()
    _env(monkeypatch, target, tmp_path / "ks")
    code = restore_tool.main(["--backup", str(made_backup["dir"]), "--keys", str(made_backup["bundle"])])
    assert code == 3 and "sha256" in capsys.readouterr().err
    assert _is_empty(target)


def test_tampered_manifest_hash_refused(made_backup, databases, tmp_path, monkeypatch, capsys):
    mpath = made_backup["dir"] / "manifest.json"
    m = json.loads(mpath.read_text(encoding="utf-8"))
    m["dump"]["sha256"] = "0" * 64
    mpath.write_text(json.dumps(m), encoding="utf-8")
    target = databases()
    _env(monkeypatch, target, tmp_path / "ks")
    assert restore_tool.main(["--backup", str(made_backup["dir"]), "--keys", str(made_backup["bundle"])]) == 3
    assert _is_empty(target)


def test_restore_refuses_non_empty_target(made_backup, databases, tmp_path, monkeypatch, capsys):
    import psycopg

    target = databases()
    with psycopg.connect(target) as conn:
        conn.execute("CREATE TABLE something_else (x integer)")
    _env(monkeypatch, target, tmp_path / "ks")
    assert restore_tool.main(["--backup", str(made_backup["dir"]), "--keys", str(made_backup["bundle"])]) == 3
    assert "비어 있지 않음" in capsys.readouterr().err


def test_backup_refuses_keys_next_to_dump(databases, tmp_path, monkeypatch, capsys):
    import store

    src = databases()
    ks_dir = tmp_path / "ks"
    _populate(src, store.FileKeyStore(ks_dir))
    _env(monkeypatch, src, ks_dir)
    out = tmp_path / "same"
    for keys_out in (out, out / "inner", tmp_path):
        assert backup_tool.main(["--out", str(out), "--keys-out", str(keys_out)]) == 2
        assert "같은 폴더" in capsys.readouterr().err
    assert not out.exists() or not any(out.iterdir())


def test_backup_without_keys_and_missing_pg_dump(databases, tmp_path, monkeypatch, capsys):
    import store

    src = databases()
    ks_dir = tmp_path / "ks"
    _populate(src, store.FileKeyStore(ks_dir))
    _env(monkeypatch, src, ks_dir, passphrase=None)
    empty_bin = tmp_path / "no-pg-here"
    empty_bin.mkdir()
    assert backup_tool.main(["--out", str(tmp_path / "o1"), "--pg-bin", str(empty_bin)]) == 2
    assert "pg_dump 를 찾을 수 없음" in capsys.readouterr().err
    monkeypatch.setenv("PATH", str(empty_bin))
    monkeypatch.setenv("ANALYSIS03_PG_BIN", "")
    assert backup_tool.main(["--out", str(tmp_path / "o1")]) == 2
    assert "PATH" in capsys.readouterr().err
    monkeypatch.undo()
    _env(monkeypatch, src, ks_dir, passphrase=None)
    pg_bin = str(Path(shutil.which("pg_dump")).parent)  # 설정한 폴더로 찾기
    assert backup_tool.main(["--out", str(tmp_path / "o2"), "--pg-bin", pg_bin]) == 0
    out = capsys.readouterr().out
    assert "키 묶음을 만들지 않았음" in out
    [bdir] = list((tmp_path / "o2").iterdir())
    assert json.loads((bdir / "manifest.json").read_text(encoding="utf-8"))["key_bundle"] is None


def test_backup_refuses_when_a_key_is_missing(databases, tmp_path, monkeypatch, capsys):
    import store

    src = databases()
    ks_dir = tmp_path / "ks"
    ks = store.FileKeyStore(ks_dir)
    data = _populate(src, ks)
    ks.delete(data["beta"]["project"])
    _env(monkeypatch, src, ks_dir)
    assert backup_tool.main(["--out", str(tmp_path / "o"), "--keys-out", str(tmp_path / "k")]) == 3
    err = capsys.readouterr().err
    assert str(data["beta"]["project"]) in err and not (tmp_path / "k").exists()
    assert list((tmp_path / "o").iterdir()) == []  # 반쯤 만든 백업 폴더를 남기지 않음


def test_deleted_project_cannot_be_decrypted_from_old_backup(databases, tmp_path, monkeypatch, capsys):
    """crypto-shredding: 프로젝트를 지운 뒤에는 그 프로젝트가 든 옛 데이터베이스 백업을 (키 묶음 없이) 복원해도
    그 프로젝트는 복호화할 수 없다. 다른 프로젝트는 그대로 읽힌다."""
    import store

    src = databases()
    ks_dir = tmp_path / "ks"
    ks = store.FileKeyStore(ks_dir)
    data = _populate(src, ks)
    _env(monkeypatch, src, ks_dir, passphrase=None)
    assert backup_tool.main(["--out", str(tmp_path / "old")]) == 0  # 키 묶음 없는 옛 백업
    [bdir] = list((tmp_path / "old").iterdir())
    gone = data["alpha"]["project"]
    with store.Store(src, keystore=ks, min_size=1, max_size=2) as st:
        counts = st.delete_project(gone)
    assert counts["key"] == 1 and not ks.has(gone)
    capsys.readouterr()
    target = databases()
    _env(monkeypatch, target, ks_dir, passphrase=None)
    assert restore_tool.main(["--backup", str(bdir)]) == 4
    err = capsys.readouterr().err
    assert str(gone) in err and str(data["beta"]["project"]) not in err
    with store.Store(target, keystore=ks, min_size=1, max_size=2) as st:
        with pytest.raises(store.KeyUnavailable):
            st.get_snapshot(data["alpha"]["snapshot"])
        assert st.get_snapshot(data["beta"]["snapshot"]).payload == b"snapshot-beta" * 30


def test_tool_major_parsing_and_mismatch_refused(monkeypatch):
    monkeypatch.setattr(backup_tool, "tool_version", lambda exe: "pg_dump (PostgreSQL) 16.4 (Ubuntu 16.4-1)")
    assert backup_tool.tool_major("x") == 16
    monkeypatch.setattr(backup_tool, "tool_version", lambda exe: "pg_restore (PostgreSQL) 17.2")
    assert backup_tool.tool_major("x") == 17
    monkeypatch.setattr(backup_tool, "server_major", lambda dsn: 16)
    with pytest.raises(backup_tool.ToolError) as exc:
        backup_tool.require_same_major("x", "dbname=unused", "pg_restore")
    assert "주 버전(17)" in str(exc.value) and "(16)" in str(exc.value)


# ---------------------------------------------------------------------------
# F10: 계정 모드의 서버 키 (__server__)
# ---------------------------------------------------------------------------

TERMS = "0123456789abcdef"
USER_EMAILS = ("backup-one@example.org", "backup-two@example.org")


def _populate_accounts(dsn: str, keystore) -> dict:
    """프로젝트 자료 + 계정 둘 (서버 키가 처음 쓸 때 만들어짐)."""
    import store

    data = _populate(dsn, keystore)
    users = {}
    with store.Store(dsn, keystore=keystore, min_size=1, max_size=2) as st:
        for i, email in enumerate(USER_EMAILS):
            u, created = st.create_user(email, password_hash=None, display_name=f"사용자 {i}", terms_version=TERMS)
            assert created
            users[email] = u.id
    return {"projects": data, "users": users}


def test_server_key_backup_and_restore_drill(databases, tmp_path, monkeypatch, capsys):
    import store
    from store.keybundle import read_header, unwrap_bundle
    from store.keystore import SERVER_KEY_NAME

    src = databases()
    ks_dir = tmp_path / "ks-src"
    ks = store.FileKeyStore(ks_dir)
    data = _populate_accounts(src, ks)
    server_key = ks.get(SERVER_KEY_NAME)
    _env(monkeypatch, src, ks_dir)
    out, keys_out = tmp_path / "b", tmp_path / "k"
    assert backup_tool.main(["--out", str(out), "--keys-out", str(keys_out)]) == 0
    printed = capsys.readouterr().out
    assert "서버 키(__server__)도 들어 있음" in printed
    [bdir] = list(out.iterdir())
    [bundle] = list(keys_out.iterdir())
    manifest = json.loads((bdir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["server_key_recorded"] is True and manifest["key_bundle"]["server_key"] is True
    raw = bundle.read_bytes()
    assert read_header(raw)["server_key"] is True
    keys, sk = unwrap_bundle(raw, PASSPHRASE)
    assert sk == server_key and len(keys) == 2
    assert_no_key_material([server_key], [printed, json.dumps(manifest), raw.decode("utf-8")],
                           [(bdir / "db.dump").read_bytes()])
    databases.drop(src)

    # 새 PC: 빈 키 저장소 + 키 묶음 → 서버 키도 들어가고 계정이 읽힌다
    target = databases()
    new_ks = tmp_path / "ks-new"
    _env(monkeypatch, target, new_ks)
    assert restore_tool.main(["--backup", str(bdir), "--keys", str(bundle)]) == 0
    printed = capsys.readouterr().out
    assert "서버 키 가져옴" in printed and "app_user 2" in printed
    ks2 = store.FileKeyStore(new_ks)
    assert ks2.get(SERVER_KEY_NAME) == server_key
    with store.Store(target, keystore=ks2, min_size=1, max_size=2) as st:
        report = store.verify_store(st)
        assert report["problems"] == [] and report["checked"]["app_user"] == 2
        for email, uid in data["users"].items():
            assert st.get_user(uid).email == email
            assert st.find_user(email).id == uid  # 이메일 HMAC 도 같은 키
    # 같은 키 저장소로 다시: 서버 키는 이미 있음
    target2 = databases()
    _env(monkeypatch, target2, new_ks)
    assert restore_tool.main(["--backup", str(bdir), "--keys", str(bundle)]) == 0
    assert "서버 키 이미 있음" in capsys.readouterr().out

    # 키 묶음 없이 빈 키 저장소: 무결성 검사가 계정을 읽을 수 없다고 알린다 (새 서버 키를 만들지 않음)
    target3 = databases()
    empty = tmp_path / "ks-empty"
    _env(monkeypatch, target3, empty)
    assert restore_tool.main(["--backup", str(bdir)]) == 4
    err = capsys.readouterr().err
    assert "ServerKeyUnavailable" in err and "계정 2개" in err and "서버 키(__server__)" in err
    assert not store.FileKeyStore(empty).has(SERVER_KEY_NAME)


def test_server_key_conflict_refused_on_restore(databases, tmp_path, monkeypatch, capsys):
    import store
    from store.keystore import SERVER_KEY_NAME

    src = databases()
    ks_dir = tmp_path / "ks-src"
    _populate_accounts(src, store.FileKeyStore(ks_dir))
    _env(monkeypatch, src, ks_dir)
    assert backup_tool.main(["--out", str(tmp_path / "b"), "--keys-out", str(tmp_path / "k")]) == 0
    capsys.readouterr()
    [bdir] = list((tmp_path / "b").iterdir())
    [bundle] = list((tmp_path / "k").iterdir())
    other = tmp_path / "ks-other"
    store.FileKeyStore(other).create(SERVER_KEY_NAME, b"\x07" * 32)  # 다른 서버 키가 이미 있음
    target = databases()
    _env(monkeypatch, target, other)
    assert restore_tool.main(["--backup", str(bdir), "--keys", str(bundle)]) == 4
    assert "다른 서버 키" in capsys.readouterr().err
    assert store.FileKeyStore(other).get(SERVER_KEY_NAME) == b"\x07" * 32  # 덮어쓰지 않음


def test_backup_refuses_when_server_key_missing(databases, tmp_path, monkeypatch, capsys):
    import store
    from store.keystore import SERVER_KEY_NAME

    src = databases()
    ks_dir = tmp_path / "ks"
    ks = store.FileKeyStore(ks_dir)
    _populate_accounts(src, ks)
    ks.delete(SERVER_KEY_NAME)
    _env(monkeypatch, src, ks_dir)
    assert backup_tool.main(["--out", str(tmp_path / "o"), "--keys-out", str(tmp_path / "k")]) == 3
    assert "서버 키(__server__)" in capsys.readouterr().err
    assert not (tmp_path / "k").exists() and list((tmp_path / "o").iterdir()) == []
    # 키 묶음 없는 백업은 만들되 서버 키도 없다고 알린다
    _env(monkeypatch, src, ks_dir, passphrase=None)
    assert backup_tool.main(["--out", str(tmp_path / "o2")]) == 0
    assert "서버 키(__server__)도 키 묶음에 없음" in capsys.readouterr().out


def test_key_bundle_server_key_flag_is_authenticated():
    """머리글의 server_key 표시를 지우면 (AAD) 풀리지 않는다; 예전 묶음(서버 키 없음)은 그대로 풀린다."""
    import uuid

    from store.keybundle import KeyBundleError, unwrap_bundle, wrap_keys

    pid = uuid.uuid4()
    data = wrap_keys({pid: b"\x01" * 32}, PASSPHRASE, dump_sha256=None, server_key=b"\x02" * 32)
    doc = json.loads(data)
    del doc["server_key"]
    with pytest.raises(KeyBundleError):
        unwrap_bundle(json.dumps(doc).encode(), PASSPHRASE)
    plain = wrap_keys({pid: b"\x01" * 32}, PASSPHRASE, dump_sha256=None)
    assert unwrap_bundle(plain, PASSPHRASE) == ({pid: b"\x01" * 32}, None)
    with pytest.raises(KeyBundleError):
        wrap_keys({}, PASSPHRASE, dump_sha256=None, server_key=b"short")
