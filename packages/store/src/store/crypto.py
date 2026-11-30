"""저장 암호화 (T-32): 값 하나를 AES-256-GCM 봉투로 싸고 푼다.

봉투 형식 (바이트)::

    버전(1) ‖ 키 id(8) ‖ nonce(12) ‖ 암호문 + 태그(16)

- 버전은 ``ENVELOPE_VERSION`` (지금 1).
- 키 id 는 키에서 유도한 8바이트 식별자 (SHA-256("analysis-03/key-id/v1" ‖ 키) 의 앞 8바이트).
  키를 되돌릴 수 없고, 잘못된 키(다른 프로젝트·바뀐 키 저장소)를 복호화 전에 알아보는 데 쓴다.
  ``project.key_id`` 열에도 같은 값을 둔다.
- nonce 는 값마다 ``secrets.token_bytes(12)`` 로 새로 만든다 (다시 쓰지 않음).
- AAD 는 ``project_id | 표 | 행 id | 열`` (UTF-8). 암호문을 다른 행·열·프로젝트로 옮기면 인증에 실패한다.
- 압축(스냅숏)은 암호화 전에 한다. 평문 SHA-256 은 봉인한 ``*_sealed`` 열에 두고 복호화 뒤에 검증한다.
- T-43: 평문으로 남는 해시 열(upload.sha256, snapshot.sha256, analysis_run.sample_sha256)과 audit.detail 의 해시는
  ``DataKey.mac(label, 평문 16진수 해시)`` = HMAC-SHA-256(MAC 키, label ‖ 0x00 ‖ 해시) 의 16진수다. MAC 키는 데이터
  키에서 유도한다 (HMAC-SHA-256(데이터 키, "analysis-03/at-rest-mac/v1")). 키 없이는 계산할 수 없다.

키 바이트는 ``DataKey`` 안에만 두며 repr·오류 메시지·로그에 넣지 않는다.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from store.errors import IntegrityError, KeyUnavailable

ENVELOPE_VERSION = 1
KEY_LEN = 32
KEY_ID_LEN = 8
NONCE_LEN = 12
TAG_LEN = 16
HEADER_LEN = 1 + KEY_ID_LEN + NONCE_LEN
MIN_ENVELOPE_LEN = HEADER_LEN + TAG_LEN
_KEY_ID_LABEL = b"analysis-03/key-id/v1"
_MAC_KEY_LABEL = b"analysis-03/at-rest-mac/v1"
MAC_CONTENT = "content-sha256"  # 업로드·스냅숏 내용 해시
MAC_SAMPLE = "sample-sha256"  # 분석 표본 해시


def new_key_bytes() -> bytes:
    """새 프로젝트 데이터 키 (32 무작위 바이트)."""
    return secrets.token_bytes(KEY_LEN)


def key_id_of(key: bytes) -> bytes:
    return hashlib.sha256(_KEY_ID_LABEL + key).digest()[:KEY_ID_LEN]


class DataKey:
    """프로젝트 데이터 키. repr·str 에 키를 드러내지 않는다."""

    __slots__ = ("_aead", "_key", "_mac_key", "key_id", "project_id")

    def __init__(self, project_id: uuid.UUID, key: bytes) -> None:
        if not isinstance(key, (bytes, bytearray)) or len(key) != KEY_LEN:
            raise KeyUnavailable(project_id)
        self.project_id = project_id
        self._key = bytes(key)
        self.key_id = key_id_of(self._key)
        self._aead = AESGCM(self._key)
        self._mac_key = hmac.new(self._key, _MAC_KEY_LABEL, hashlib.sha256).digest()

    def __repr__(self) -> str:
        return f"<DataKey project={self.project_id}>"

    __str__ = __repr__

    def __reduce__(self):  # 피클로 키가 새지 않게
        raise TypeError("DataKey 는 직렬화할 수 없음")

    def raw(self) -> bytes:
        """키 바이트 (키 저장소·백업 키 묶음에만 쓴다)."""
        return self._key

    def mac(self, label: str, value: str) -> str:
        """저장용 HMAC-SHA-256 16진수 (T-43): 평문 해시 대신 쓴다 (같은 키·같은 값 → 같은 결과)."""
        return hmac.new(self._mac_key, label.encode("utf-8") + b"\x00" + value.encode("utf-8"),
                        hashlib.sha256).hexdigest()

    def seal(self, plaintext: bytes, aad: bytes) -> bytes:
        nonce = secrets.token_bytes(NONCE_LEN)
        return bytes([ENVELOPE_VERSION]) + self.key_id + nonce + self._aead.encrypt(nonce, plaintext, aad)

    def open(self, envelope: bytes, aad: bytes, what: str) -> bytes:
        """봉투를 푼다. 형식·키 id·태그 오류 → IntegrityError (키 자체가 맞는지는 Store 가 키를 읽을 때
        project.key_id 와 대조해 KeyUnavailable 로 알린다)."""
        env = bytes(envelope)
        if len(env) < MIN_ENVELOPE_LEN or env[0] != ENVELOPE_VERSION:
            raise IntegrityError(f"{what}: 암호화 봉투 형식이 아님 (평문이거나 손상)")
        if not hmac.compare_digest(env[1 : 1 + KEY_ID_LEN], self.key_id):
            # 키 자체는 project.key_id 와 대조해 둔 것이므로 (Store._key) 값 쪽이 이 프로젝트의 것이 아니다.
            raise IntegrityError(f"{what}: 이 프로젝트의 키로 만든 암호문이 아님 (다른 프로젝트에서 옮겨 왔거나 손상)")
        nonce = env[1 + KEY_ID_LEN : HEADER_LEN]
        try:
            return self._aead.decrypt(nonce, env[HEADER_LEN:], aad)
        except InvalidTag:
            raise IntegrityError(f"{what}: 암호문 인증 실패 (손상, 또는 다른 행·열에서 옮겨 온 값)") from None


def is_envelope(value: bytes | None, key_id: bytes | None) -> bool:
    """이 키 id 의 봉투처럼 보이는지 (버전 바이트 + 키 id 일치 + 최소 길이). 인증은 하지 않는다."""
    if value is None or key_id is None:
        return False
    v = bytes(value)
    return len(v) >= MIN_ENVELOPE_LEN and v[0] == ENVELOPE_VERSION and hmac.compare_digest(
        v[1 : 1 + KEY_ID_LEN], bytes(key_id)
    )


def aad(project_id: uuid.UUID, table: str, row_id: object, column: str) -> bytes:
    return f"{project_id}|{table}|{row_id}|{column}".encode()


def doc_row_id(kind: str, version: int) -> str:
    """doc 표는 (project_id, kind, version) 이 기본 키이므로 행 id 로 ``kind/version`` 을 쓴다."""
    return f"{kind}/{version}"
