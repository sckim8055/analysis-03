"""T-32 서버 연결: /meta 의 encryption, 프로젝트 만들기·지우기와 키, KeyUnavailable → 분명한 오류 응답,
키 저장소를 쓸 수 없으면 시작하지 않음, 설정."""

from __future__ import annotations

import pytest
from server_fixtures import API, S1_SAV, api, fake_opener, migrated_schema, pg_dsn, pg_schema, store, upload_file  # noqa: F401
from store_fixtures import all_keys, assert_no_key_material, capture_logs

from server.settings import Settings, SettingsError, open_keystore


def test_meta_reports_encryption_without_paths(api):
    meta = api.get(f"{API}/meta").json()
    assert meta["encryption"] == {"enabled": True, "keystore": "memory"}


def test_project_create_makes_key_and_delete_shreds_it(api):
    ks = api.store.keystore
    pid = api.post(f"{API}/projects", json={"name": "p"}).json()["id"]
    assert ks.has(pid)
    resp = api.request("DELETE", f"{API}/projects/{pid}", headers={"Content-Type": "application/json"})
    assert resp.status_code == 200
    deleted = resp.json()["deleted"]
    assert deleted["project"] == 1 and deleted["key"] == 1 and deleted["key_delete_failed"] == 0
    assert not ks.has(pid)


def test_key_unavailable_maps_to_clear_error(api):
    ks = api.store.keystore
    pid = api.post(f"{API}/projects", json={"name": "p"}).json()["id"]
    up = upload_file(api, pid, S1_SAV, name="원자료.sav")
    assert up.status_code == 201, up.text
    sid = up.json()["snapshot"]["id"]
    keys = all_keys(ks)
    saved = ks.get(pid)
    ks.delete(pid)
    api.store.forget_keys()
    with capture_logs() as logs:
        for resp in (api.get(f"{API}/projects/{pid}/snapshots/{sid}"),
                     api.get(f"{API}/projects/{pid}/uploads"),
                     api.post(f"{API}/projects/{pid}/uploads",
                              files={"file": ("a.csv", b"x,y\n1,2\n", "text/csv")})):
            assert resp.status_code == 503, resp.text
            body = resp.json()
            assert body["error"]["code"] == "key_unavailable"
            assert "암호 키" in body["error"]["message"] and "되살릴 수 없음" in body["error"]["message"]
            assert body["error"]["detail"] == {"project_id": pid}
            assert "Traceback" not in resp.text
    assert any(pid in t for t in logs.texts())
    assert_no_key_material(keys, logs.texts() + [r.text for r in api.responses])
    ks.create(pid, saved)
    assert api.get(f"{API}/projects/{pid}/snapshots/{sid}").status_code == 200


def test_settings_keystore_validation(monkeypatch, tmp_path):
    s = Settings(token="t" * 40, keystore="windows")
    assert "windows" not in repr(s) or "keystore" not in repr(s)
    with pytest.raises(SettingsError):
        Settings(token="t" * 40, keystore="memory")
    with pytest.raises(SettingsError):
        Settings(token="t" * 40, keystore="file:")
    monkeypatch.setenv("ANALYSIS03_KEYSTORE", f"file:{tmp_path / 'k'}")
    assert Settings.from_env().keystore == f"file:{tmp_path / 'k'}"
    assert open_keystore(Settings.from_env().keystore).kind == "file"


@pytest.mark.parametrize("setting,needle", [
    (None, "ANALYSIS03_KEYSTORE"),
    ("file:{repo}/keys", "저장소(git 작업 트리) 안"),
    ("file:relative/dir", "절대 경로"),
])
def test_server_refuses_to_start_without_usable_keystore(setting, needle, capsys):
    from pathlib import Path

    from server.__main__ import STARTUP_FAILED, startup_keystore

    repo = Path(__file__).resolve().parents[1]
    value = None if setting is None else setting.format(repo=repo)
    if value == "windows":  # pragma: no cover
        pytest.skip("Windows")
    settings = Settings(token="t" * 40, keystore=value)
    with pytest.raises(SystemExit) as info:
        startup_keystore(settings)
    assert info.value.code == STARTUP_FAILED
    err = capsys.readouterr().err
    assert "analysis-03 를 시작하지 않음" in err and "데이터 키 저장소를 쓸 수 없음" in err and needle in err
    assert str(repo) not in err  # 경로를 출력하지 않음
    assert not (repo / "keys").exists()


def test_server_refuses_windows_keystore_off_windows(capsys):
    import sys

    from server.__main__ import startup_keystore

    if sys.platform == "win32":  # pragma: no cover
        pytest.skip("Windows 에서는 실제 자격 증명 관리자를 씀")
    with pytest.raises(SystemExit):
        startup_keystore(Settings(token="t" * 40, keystore="windows"))
    assert "Windows" in capsys.readouterr().err
