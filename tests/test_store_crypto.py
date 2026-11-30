"""T-32 (DB 불필요): 봉투 암호화, 키 저장소 (메모리·파일·Windows 자격 증명 관리자 — 가짜 keyring 백엔드),
설정 해석, 백업 키 묶음."""

from __future__ import annotations

import os
import pickle
import stat
import sys
import uuid
from pathlib import Path

import pytest
from store_fixtures import assert_no_key_material

from store import (
    FileKeyStore,
    IntegrityError,
    KeyExists,
    KeyStoreUnavailable,
    KeyUnavailable,
    MemoryKeyStore,
    WindowsCredentialKeyStore,
    keystore_from_setting,
)
from store.crypto import (
    ENVELOPE_VERSION,
    HEADER_LEN,
    KEY_ID_LEN,
    DataKey,
    aad,
    is_envelope,
    key_id_of,
    new_key_bytes,
)
from store.keybundle import KeyBundleError, read_header, unwrap_keys, wrap_keys
from store.keystore import INDEX_ENTRY, SERVICE_NAME, parse_keystore_setting

REPO = Path(__file__).resolve().parents[1]
PID = uuid.UUID("11111111-2222-4333-8444-555555555555")
OTHER = uuid.UUID("66666666-7777-4888-9999-000000000000")


# -- 봉투 ------------------------------------------------------------------------


def test_envelope_layout_roundtrip_and_fresh_nonce():
    key = DataKey(PID, new_key_bytes())
    a = aad(PID, "upload", "row-1", "content")
    env1 = key.seal(b"secret response 42", a)
    env2 = key.seal(b"secret response 42", a)
    assert env1[0] == ENVELOPE_VERSION and env1[1 : 1 + KEY_ID_LEN] == key.key_id
    assert len(env1) == HEADER_LEN + len(b"secret response 42") + 16
    assert env1[1 + KEY_ID_LEN : HEADER_LEN] != env2[1 + KEY_ID_LEN : HEADER_LEN]  # nonce 다시 쓰지 않음
    assert env1 != env2 and b"secret" not in env1
    assert key.open(env1, a, "x") == b"secret response 42"
    assert is_envelope(env1, key.key_id) and not is_envelope(b"plain", key.key_id)
    nonces = {key.seal(b"", a)[1 + KEY_ID_LEN : HEADER_LEN] for _ in range(2000)}
    assert len(nonces) == 2000


@pytest.mark.parametrize("other_aad", [
    aad(PID, "upload", "row-2", "content"),       # 다른 행
    aad(PID, "upload", "row-1", "original_name"),  # 다른 열
    aad(PID, "snapshot", "row-1", "content"),      # 다른 표
    aad(OTHER, "upload", "row-1", "content"),      # 다른 프로젝트 (같은 키라고 해도)
])
def test_aad_binds_value_to_its_place(other_aad):
    key = DataKey(PID, new_key_bytes())
    env = key.seal(b"v", aad(PID, "upload", "row-1", "content"))
    with pytest.raises(IntegrityError, match="인증"):
        key.open(env, other_aad, "x")


def test_foreign_key_id_tamper_and_plaintext_rejected():
    key = DataKey(PID, new_key_bytes())
    other = DataKey(OTHER, new_key_bytes())
    a = aad(PID, "doc", "mapping/1", "body")
    env = other.seal(b"v", a)
    with pytest.raises(IntegrityError, match="이 프로젝트의 키"):
        key.open(env, a, "x")
    good = bytearray(key.seal(b"value", a))
    good[-1] ^= 1
    with pytest.raises(IntegrityError, match="인증"):
        key.open(bytes(good), a, "x")
    with pytest.raises(IntegrityError, match="봉투"):
        key.open(b"{\"plain\": true}" * 3, a, "x")


def test_datakey_hides_key_material():
    raw = new_key_bytes()
    key = DataKey(PID, raw)
    assert_no_key_material([raw], [repr(key), str(key), repr(key_id_of(raw))])
    with pytest.raises(TypeError):
        pickle.dumps(key)
    with pytest.raises(KeyUnavailable):
        DataKey(PID, b"short")


def test_key_unavailable_names_project_only():
    exc = KeyUnavailable(PID)
    assert exc.project_id == str(PID) and str(PID) in str(exc)


# -- 키 저장소 ----------------------------------------------------------------------


def _exercise(ks) -> None:
    k1, k2 = new_key_bytes(), new_key_bytes()
    ks.create(PID, k1)
    ks.create(OTHER, k2)
    with pytest.raises(KeyExists):
        ks.create(PID, new_key_bytes())
    assert ks.get(PID) == k1 and ks.get(str(OTHER)) == k2
    assert set(ks.list_ids()) == {PID, OTHER}
    assert ks.delete(PID) is True and ks.delete(PID) is False
    with pytest.raises(KeyUnavailable) as info:
        ks.get(PID)
    assert info.value.project_id == str(PID)
    assert ks.list_ids() == [OTHER] and ks.has(OTHER) and not ks.has(PID)
    assert_no_key_material([k1, k2], [repr(ks)])


def test_memory_keystore():
    _exercise(MemoryKeyStore())


def test_file_keystore_permissions_and_behaviour(tmp_path):
    d = tmp_path / "keys"
    ks = FileKeyStore(d)
    _exercise(ks)
    assert ks.kind == "file" and str(d) not in repr(ks)
    if os.name == "posix":
        assert stat.S_IMODE(d.stat().st_mode) == 0o700
        f = d / f"{OTHER}.key"
        assert stat.S_IMODE(f.stat().st_mode) == 0o600
        # 다른 사용자가 읽을 수 있게 바뀐 키 파일은 쓰지 않는다
        f.chmod(0o644)
        with pytest.raises(KeyUnavailable):
            ks.get(OTHER)
        f.chmod(0o600)
        # 잘린 키 파일
        f.write_bytes(b"x" * 5)
        with pytest.raises(KeyUnavailable):
            ks.get(OTHER)


@pytest.mark.skipif(os.name != "posix", reason="POSIX 권한 검사")
def test_file_keystore_refuses_open_directory(tmp_path):
    d = tmp_path / "loose"
    d.mkdir(mode=0o755)
    d.chmod(0o755)
    with pytest.raises(KeyStoreUnavailable, match="0700"):
        FileKeyStore(d)


def test_file_keystore_refuses_repository_tree(tmp_path):
    with pytest.raises(KeyStoreUnavailable, match="저장소"):
        FileKeyStore(REPO / "keys-should-not-be-here")
    assert not (REPO / "keys-should-not-be-here").exists()
    fake_repo = tmp_path / "proj"
    (fake_repo / ".git").mkdir(parents=True)
    with pytest.raises(KeyStoreUnavailable, match="저장소"):
        FileKeyStore(fake_repo / "sub" / "keys")
    with pytest.raises(KeyStoreUnavailable, match="절대 경로"):
        FileKeyStore("relative/keys")


class FakeKeyring:
    """keyring 백엔드 흉내 (get_password / set_password / delete_password). 호출을 기록한다."""

    def __init__(self) -> None:
        self.data: dict[tuple[str, str], str] = {}
        self.calls: list[tuple[str, str, str]] = []
        self.fail_delete = False

    def get_password(self, service, username):
        self.calls.append(("get", service, username))
        return self.data.get((service, username))

    def set_password(self, service, username, password):
        self.calls.append(("set", service, username))
        self.data[(service, username)] = password

    def delete_password(self, service, username):
        self.calls.append(("delete", service, username))
        if self.fail_delete:
            raise RuntimeError("자격 증명 관리자 오류")
        del self.data[(service, username)]


def test_windows_keystore_with_fake_backend():
    fake = FakeKeyring()
    ks = WindowsCredentialKeyStore(backend=fake)
    assert ks.kind == "windows"
    _exercise(ks)
    # 서비스 이름 analysis-03, 항목 이름 = 프로젝트 id, 색인 항목에는 id 만
    assert {s for _op, s, _u in fake.calls} == {SERVICE_NAME}
    assert (SERVICE_NAME, str(OTHER)) in fake.data
    assert fake.data[(SERVICE_NAME, INDEX_ENTRY)] == f'["{OTHER}"]'


def test_windows_keystore_delete_failure_raises():
    fake = FakeKeyring()
    ks = WindowsCredentialKeyStore(backend=fake)
    ks.create(PID, new_key_bytes())
    fake.fail_delete = True
    with pytest.raises(KeyStoreUnavailable):
        ks.delete(PID)
    assert ks.has(PID)


def test_windows_keystore_corrupt_entry_is_unavailable():
    fake = FakeKeyring()
    ks = WindowsCredentialKeyStore(backend=fake)
    fake.data[(SERVICE_NAME, str(PID))] = "not base64 !!"
    with pytest.raises(KeyUnavailable):
        ks.get(PID)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows 가 아닌 곳에서의 거부")
def test_windows_keystore_refused_off_windows():
    with pytest.raises(KeyStoreUnavailable, match="Windows"):
        WindowsCredentialKeyStore()
    with pytest.raises(KeyStoreUnavailable):
        keystore_from_setting("windows")


def test_windows_keystore_refuses_other_keyring_backends(monkeypatch):
    """backend 를 주지 않으면 WinVaultKeyring 만 받는다 (다른 백엔드로 넘어가지 않음)."""
    import keyring

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(keyring, "get_keyring", lambda: FakeKeyring())
    with pytest.raises(KeyStoreUnavailable, match="자격 증명 관리자가 아님"):
        WindowsCredentialKeyStore()


def test_keystore_setting_parsing(tmp_path):
    assert parse_keystore_setting("windows") == ("windows", None)
    assert parse_keystore_setting(" file:/x/y ") == ("file", "/x/y")
    for bad in (None, "", "  ", "file:", "memory", "file", "WINDOWS"):
        with pytest.raises(KeyStoreUnavailable):
            parse_keystore_setting(bad)
    ks = keystore_from_setting(f"file:{tmp_path / 'ks'}")
    assert isinstance(ks, FileKeyStore)


# -- 키 묶음 ----------------------------------------------------------------------


def test_key_bundle_roundtrip_wrong_passphrase_and_tamper():
    keys = {PID: new_key_bytes(), OTHER: new_key_bytes()}
    data = wrap_keys(keys, "correct horse battery", dump_sha256="d" * 64)  # T-43: v2, n = 2**17
    assert_no_key_material(list(keys.values()), [data.decode("utf-8")], [data])
    header = read_header(data)
    assert header["dump_sha256"] == "d" * 64 and header["project_count"] == 2 and "ciphertext" not in header
    assert unwrap_keys(data, "correct horse battery") == keys
    with pytest.raises(KeyBundleError, match="암호가 틀렸거나"):
        unwrap_keys(data, "wrong horse battery")
    tampered = data.replace(b'"d' + b"d" * 63, b'"e' + b"d" * 63)
    with pytest.raises(KeyBundleError):
        unwrap_keys(tampered, "correct horse battery")
    with pytest.raises(KeyBundleError, match="12자"):
        wrap_keys(keys, "short", dump_sha256=None)
    with pytest.raises(KeyBundleError):
        read_header(b"not json")
