"""프로젝트 데이터 키 저장소 (T-32). 키는 데이터베이스 밖에만 둔다.

- ``WindowsCredentialKeyStore``: Windows 자격 증명 관리자 (``keyring`` 의 Windows 백엔드).
  서비스 이름 ``analysis-03``, 항목 이름 = 프로젝트 id, 값 = 키의 base64. Windows 의 기본값.
  자격 증명 관리자는 항목 목록을 주지 않으므로 키 없는 색인 항목 ``__index__`` (프로젝트 id 목록)을 함께 둔다.
- ``FileKeyStore(dir)``: 프로젝트마다 파일 하나 (``<id>.key``, 소유자만 읽고 쓰기). Windows 가 아닌 개발 환경과
  테스트용. 저장소(git 작업 트리) 안의 폴더는 거부한다.
- ``MemoryKeyStore``: 테스트용 (프로세스 메모리).

선택: ``ANALYSIS03_KEYSTORE=windows`` 또는 ``file:<폴더>`` (``keystore_from_setting``). 설정한 저장소를 쓸 수
없으면 ``KeyStoreUnavailable`` 을 던지며 다른 저장소로 넘어가지 않는다.
키 바이트·base64 는 repr, 오류 메시지, 로그에 넣지 않는다.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import stat
import sys
import threading
import uuid
from abc import ABC, abstractmethod
from pathlib import Path

from store.crypto import KEY_LEN
from store.errors import KeyStoreUnavailable, KeyUnavailable, StoreError

KEYSTORE_ENV = "ANALYSIS03_KEYSTORE"
SERVICE_NAME = "analysis-03"
INDEX_ENTRY = "__index__"
# T-50: 프로젝트가 아닌 서버 수준 키 (계정 모드의 이메일·표시 이름 암호화와 이메일 조회용 HMAC). 프로젝트 키와 같은
# 저장소에 이 이름으로 둔다 (파일: ``__server__.key``, Windows: 항목 ``__server__``). ``list_ids`` 에는 나오지 않는다
# (uuid 가 아니므로) — 그래서 고아 키 정리(purge_orphan_keys)가 지우지 않는다.
SERVER_KEY_NAME = "__server__"
_KEY_SUFFIX = ".key"


class KeyExists(StoreError):
    """같은 프로젝트의 키가 이미 있음 (덮어쓰지 않는다)."""

    def __init__(self, project_id: object) -> None:
        self.project_id = str(project_id)
        super().__init__(f"프로젝트 {self.project_id} 의 데이터 키가 이미 있음 (덮어쓰지 않음)")


def _pid(project_id: object) -> uuid.UUID | str:
    """프로젝트 id (uuid) 또는 서버 키 이름 ``SERVER_KEY_NAME`` (T-50)."""
    if isinstance(project_id, uuid.UUID):
        return project_id
    if project_id == SERVER_KEY_NAME:
        return SERVER_KEY_NAME
    try:
        return uuid.UUID(str(project_id))
    except ValueError:
        raise StoreError("프로젝트 id 는 uuid 여야 함") from None


def _check_key(key: bytes) -> bytes:
    if not isinstance(key, (bytes, bytearray)) or len(key) != KEY_LEN:
        raise StoreError(f"데이터 키는 {KEY_LEN} 바이트여야 함")
    return bytes(key)


class KeyStore(ABC):
    """키 저장소 인터페이스. ``kind`` 는 "windows" | "file" | "memory"."""

    kind: str = "?"

    @abstractmethod
    def create(self, project_id: object, key: bytes) -> None:
        """새 키를 저장한다. 이미 있으면 KeyExists."""

    @abstractmethod
    def get(self, project_id: object) -> bytes:
        """키 바이트. 없거나 읽을 수 없으면 KeyUnavailable(project_id)."""

    @abstractmethod
    def delete(self, project_id: object) -> bool:
        """키를 지운다. 지웠으면 True, 원래 없었으면 False. 지우지 못하면 예외."""

    @abstractmethod
    def list_ids(self) -> list[uuid.UUID]:
        """키가 있는 프로젝트 id 목록."""

    def has(self, project_id: object) -> bool:
        try:
            self.get(project_id)
        except KeyUnavailable:
            return False
        return True

    def check_available(self) -> None:
        """저장소를 쓸 수 있는지 확인한다 (못 쓰면 KeyStoreUnavailable)."""

    def __repr__(self) -> str:  # 경로·키를 드러내지 않는다
        return f"<{type(self).__name__}>"


class MemoryKeyStore(KeyStore):
    """테스트용 메모리 키 저장소 (스레드 안전)."""

    kind = "memory"

    def __init__(self) -> None:
        self._keys: dict[uuid.UUID, bytes] = {}
        self._lock = threading.Lock()

    def create(self, project_id: object, key: bytes) -> None:
        pid, key = _pid(project_id), _check_key(key)
        with self._lock:
            if pid in self._keys:
                raise KeyExists(pid)
            self._keys[pid] = key

    def get(self, project_id: object) -> bytes:
        pid = _pid(project_id)
        with self._lock:
            key = self._keys.get(pid)
        if key is None:
            raise KeyUnavailable(pid)
        return key

    def delete(self, project_id: object) -> bool:
        pid = _pid(project_id)
        with self._lock:
            return self._keys.pop(pid, None) is not None

    def list_ids(self) -> list[uuid.UUID]:
        with self._lock:
            return sorted((k for k in self._keys if isinstance(k, uuid.UUID)), key=str)


# ---------------------------------------------------------------------------
# 파일
# ---------------------------------------------------------------------------


def _inside_git_worktree(path: Path) -> bool:
    for p in (path, *path.parents):
        if (p / ".git").exists():
            return True
    return False


class FileKeyStore(KeyStore):
    """폴더 안에 프로젝트마다 ``<id>.key`` (32 바이트, 권한 0600; 폴더 0700).

    저장소(git 작업 트리) 안의 폴더는 거부한다 (키가 커밋되지 않게). POSIX 에서는 그룹·다른 사용자 권한이
    있는 폴더나 파일도 거부한다. Windows 에서는 파일 권한(ACL)을 이 클래스가 관리하지 않는다 (Windows 는
    WindowsCredentialKeyStore 를 쓴다).
    """

    kind = "file"

    def __init__(self, directory: str | os.PathLike, *, create: bool = True) -> None:
        if directory is None or str(directory).strip() == "":
            raise KeyStoreUnavailable("파일 키 저장소 폴더가 비어 있음")
        path = Path(directory).expanduser()
        if not path.is_absolute():
            raise KeyStoreUnavailable("파일 키 저장소 폴더는 절대 경로여야 함")
        path = path.resolve()
        if _inside_git_worktree(path):
            raise KeyStoreUnavailable("파일 키 저장소 폴더가 저장소(git 작업 트리) 안에 있음 — 저장소 밖의 폴더를 지정")
        if not path.exists():
            if not create:
                raise KeyStoreUnavailable("파일 키 저장소 폴더가 없음")
            try:
                path.mkdir(mode=0o700, parents=True)
            except OSError:
                raise KeyStoreUnavailable("파일 키 저장소 폴더를 만들 수 없음") from None
        if not path.is_dir():
            raise KeyStoreUnavailable("파일 키 저장소 경로가 폴더가 아님")
        self._dir = path
        self._lock = threading.Lock()
        self.check_available()

    def check_available(self) -> None:
        if not self._dir.is_dir():
            raise KeyStoreUnavailable("파일 키 저장소 폴더가 없음")
        if os.name == "posix":
            mode = self._dir.stat().st_mode
            if mode & (stat.S_IRWXG | stat.S_IRWXO):
                raise KeyStoreUnavailable("파일 키 저장소 폴더를 소유자 말고도 쓸 수 있음 (권한 0700 으로 바꿀 것)")
        if not os.access(self._dir, os.R_OK | os.W_OK | os.X_OK):
            raise KeyStoreUnavailable("파일 키 저장소 폴더를 읽거나 쓸 수 없음")

    def _path(self, pid: uuid.UUID) -> Path:
        return self._dir / (str(pid) + _KEY_SUFFIX)

    def create(self, project_id: object, key: bytes) -> None:
        pid, key = _pid(project_id), _check_key(key)
        path = self._path(pid)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        with self._lock:
            try:
                fd = os.open(path, flags, 0o600)
            except FileExistsError:
                raise KeyExists(pid) from None
            except OSError:
                raise KeyStoreUnavailable("파일 키 저장소에 키 파일을 만들 수 없음") from None
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(key)
                    fh.flush()
                    os.fsync(fh.fileno())
            except OSError:
                path.unlink(missing_ok=True)
                raise KeyStoreUnavailable("파일 키 저장소에 키를 쓸 수 없음") from None

    def get(self, project_id: object) -> bytes:
        pid = _pid(project_id)
        path = self._path(pid)
        try:
            if os.name == "posix" and path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
                raise KeyUnavailable(pid)  # 다른 사용자가 읽을 수 있는 키 파일은 쓰지 않는다
            data = path.read_bytes()
        except OSError:
            raise KeyUnavailable(pid) from None
        if len(data) != KEY_LEN:
            raise KeyUnavailable(pid)
        return data

    def delete(self, project_id: object) -> bool:
        pid = _pid(project_id)
        path = self._path(pid)
        with self._lock:
            try:
                path.unlink()
            except FileNotFoundError:
                return False
            except OSError:
                raise KeyStoreUnavailable("파일 키 저장소의 키 파일을 지울 수 없음") from None
        return True

    def list_ids(self) -> list[uuid.UUID]:
        out = []
        for p in self._dir.iterdir():
            if p.name.endswith(_KEY_SUFFIX):
                try:
                    out.append(uuid.UUID(p.name[: -len(_KEY_SUFFIX)]))
                except ValueError:
                    continue
        return sorted(out, key=str)


# ---------------------------------------------------------------------------
# Windows 자격 증명 관리자
# ---------------------------------------------------------------------------


def _is_windows_backend(backend: object) -> bool:
    mod = type(backend).__module__
    return mod == "keyring.backends.Windows" and type(backend).__name__ == "WinVaultKeyring"


PERSIST = "local machine"  # keyring WinVaultKeyring.persist → win32cred.CRED_PERSIST_LOCAL_MACHINE (T-43)


class WindowsCredentialKeyStore(KeyStore):
    """``keyring`` 의 Windows 자격 증명 관리자 백엔드 (WinVaultKeyring) 만 쓴다.

    ``backend`` 를 주지 않으면 ``keyring.get_keyring()`` 이 WinVaultKeyring 이어야 한다 (다른 백엔드로
    넘어가지 않는다). 테스트는 같은 메서드(get_password, set_password, delete_password)를 가진 가짜 백엔드를
    ``backend=`` 로 넘긴다.
    """

    kind = "windows"

    def __init__(self, backend: object | None = None, *, service: str = SERVICE_NAME) -> None:
        if backend is None:
            if sys.platform != "win32":
                raise KeyStoreUnavailable("Windows 자격 증명 관리자 키 저장소는 Windows 에서만 쓸 수 있음")
            try:
                import keyring
            except ImportError:
                raise KeyStoreUnavailable("keyring 패키지를 불러올 수 없음") from None
            try:
                backend = keyring.get_keyring()
            except Exception:
                raise KeyStoreUnavailable("Windows 자격 증명 관리자에 연결할 수 없음") from None
            if not _is_windows_backend(backend):
                raise KeyStoreUnavailable(
                    "keyring 백엔드가 Windows 자격 증명 관리자가 아님 (다른 백엔드로 넘어가지 않음)"
                )
        for name in ("get_password", "set_password", "delete_password"):
            if not callable(getattr(backend, name, None)):
                raise KeyStoreUnavailable("keyring 백엔드에 필요한 메서드가 없음")
        # T-43: 자격 증명을 이 PC 에만 둔다 (CRED_PERSIST_LOCAL_MACHINE). keyring 의 기본값은 로밍
        # (CRED_PERSIST_ENTERPRISE: 도메인 계정이면 다른 PC 로 복사될 수 있음). 이미 있는 항목은 다시 쓸 때 바뀐다.
        if hasattr(backend, "persist"):
            try:
                backend.persist = PERSIST
            except Exception:
                raise KeyStoreUnavailable("Windows 자격 증명 관리자의 저장 범위(로컬 컴퓨터)를 정할 수 없음") from None
        self._backend = backend
        self._service = service
        self._lock = threading.Lock()

    def check_available(self) -> None:
        try:
            self._backend.get_password(self._service, INDEX_ENTRY)
        except Exception:
            raise KeyStoreUnavailable("Windows 자격 증명 관리자를 읽을 수 없음") from None

    # 색인 (프로젝트 id 목록; 키 없음)
    def _read_index(self) -> set[str]:
        try:
            text = self._backend.get_password(self._service, INDEX_ENTRY)
        except Exception:
            raise KeyStoreUnavailable("Windows 자격 증명 관리자를 읽을 수 없음") from None
        if not text:
            return set()
        try:
            ids = json.loads(text)
        except ValueError:
            return set()
        return {str(i) for i in ids if isinstance(i, str)} if isinstance(ids, list) else set()

    def _write_index(self, ids: set[str]) -> None:
        try:
            self._backend.set_password(self._service, INDEX_ENTRY, json.dumps(sorted(ids)))
        except Exception:
            raise KeyStoreUnavailable("Windows 자격 증명 관리자에 쓸 수 없음") from None

    def create(self, project_id: object, key: bytes) -> None:
        pid, key = _pid(project_id), _check_key(key)
        with self._lock:
            try:
                existing = self._backend.get_password(self._service, str(pid))
            except Exception:
                raise KeyStoreUnavailable("Windows 자격 증명 관리자를 읽을 수 없음") from None
            if existing:
                raise KeyExists(pid)
            try:
                self._backend.set_password(self._service, str(pid), base64.b64encode(key).decode("ascii"))
            except Exception:
                raise KeyStoreUnavailable("Windows 자격 증명 관리자에 키를 쓸 수 없음") from None
            ids = self._read_index()
            ids.add(str(pid))
            self._write_index(ids)

    def get(self, project_id: object) -> bytes:
        pid = _pid(project_id)
        try:
            text = self._backend.get_password(self._service, str(pid))
        except Exception:
            raise KeyUnavailable(pid) from None
        if not text:
            raise KeyUnavailable(pid)
        try:
            key = base64.b64decode(text, validate=True)
        except (binascii.Error, ValueError):
            raise KeyUnavailable(pid) from None
        if len(key) != KEY_LEN:
            raise KeyUnavailable(pid)
        return key

    def delete(self, project_id: object) -> bool:
        pid = _pid(project_id)
        with self._lock:
            try:
                existing = self._backend.get_password(self._service, str(pid))
            except Exception:
                raise KeyStoreUnavailable("Windows 자격 증명 관리자를 읽을 수 없음") from None
            if existing:
                try:
                    self._backend.delete_password(self._service, str(pid))
                except Exception:
                    raise KeyStoreUnavailable("Windows 자격 증명 관리자에서 키를 지울 수 없음") from None
            ids = self._read_index()
            if str(pid) in ids:
                ids.discard(str(pid))
                self._write_index(ids)
        return bool(existing)

    def list_ids(self) -> list[uuid.UUID]:
        out = []
        for i in self._read_index():
            try:
                out.append(uuid.UUID(i))
            except ValueError:
                continue
        return sorted(out, key=str)


# ---------------------------------------------------------------------------
# 설정
# ---------------------------------------------------------------------------


def default_keystore_setting() -> str | None:
    """Windows 에서는 "windows", 그 밖에는 기본값 없음 (명시해야 함)."""
    return "windows" if sys.platform == "win32" else None


def parse_keystore_setting(value: str | None) -> tuple[str, str | None]:
    """설정 문자열 → (종류, 폴더). 잘못되면 KeyStoreUnavailable (값은 메시지에 넣지 않음)."""
    if value is None or not value.strip():
        raise KeyStoreUnavailable(
            f"키 저장소가 설정되지 않음: 환경 변수 {KEYSTORE_ENV} 를 windows 또는 file:<저장소 밖 폴더> 로 설정"
        )
    v = value.strip()
    if v == "windows":
        return "windows", None
    if v.startswith("file:") and v[5:].strip():
        return "file", v[5:].strip()
    raise KeyStoreUnavailable(f"{KEYSTORE_ENV} 는 windows 또는 file:<폴더> 여야 함")


def keystore_from_setting(value: str | None) -> KeyStore:
    """설정 문자열로 키 저장소를 열고 쓸 수 있는지 확인한다 (못 쓰면 KeyStoreUnavailable)."""
    kind, directory = parse_keystore_setting(value)
    ks: KeyStore = WindowsCredentialKeyStore() if kind == "windows" else FileKeyStore(directory)
    ks.check_available()
    return ks


def keystore_from_env(env_var: str = KEYSTORE_ENV) -> KeyStore:
    value = os.environ.get(env_var)
    if value is None or not value.strip():
        value = default_keystore_setting()
    return keystore_from_setting(value)
