"""백업용 키 묶음 (T-32): 프로젝트 데이터 키들을 암호문(passphrase)으로 싼 파일.

- 키 유도: scrypt (hashlib.scrypt; n=2**17, r=8, p=1, 솔트 16바이트) → 32바이트 (T-43: 2**15 → 2**17, 형식
  버전 v2. 새로 만드는 묶음은 n ≥ ``MIN_SCRYPT_N`` (2**17) 이어야 한다. v1 묶음(n=2**15)도 그대로 풀 수 있다).
  scrypt 메모리 = 128·n·r 바이트 (2**17 이면 128 MiB).
- 암호화: AES-256-GCM (nonce 12바이트). AAD = 머리글(암호문을 뺀 나머지)의 정규 JSON.
- 파일은 JSON 한 개: {"format", "created_at", "kdf", "cipher", "nonce", "dump_sha256", "project_count",
  "ciphertext"} (바이트 값은 base64). 평문 = {"format", "keys": {프로젝트 id: 키 base64}} 의 정규 JSON.
- 암호문이 틀리거나 파일이 바뀌면 ``KeyBundleError`` (어느 쪽인지 구분하지 않음).

암호문과 키는 오류·로그·repr 에 넣지 않는다.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from store.canonical import canonical_json
from store.crypto import KEY_LEN
from store.errors import StoreError

BUNDLE_FORMAT = "analysis-03.key-bundle.v2"
BUNDLE_FORMAT_V1 = "analysis-03.key-bundle.v1"  # 읽기만 (T-32 의 묶음)
READABLE_FORMATS = (BUNDLE_FORMAT, BUNDLE_FORMAT_V1)
_PLAIN_FORMAT = "analysis-03.keys.v1"
MIN_PASSPHRASE_LEN = 12
SCRYPT_N = 2**17
MIN_SCRYPT_N = 2**17  # 새로 만드는 묶음의 최소 n (T-43)
SCRYPT_R = 8
SCRYPT_P = 1
_MAXMEM = 512 * 1024 * 1024  # n=2**20 까지 (128·n·r = 1 GiB 는 허용 범위 밖으로 둠: 아래 unwrap 의 n 상한 참고)


class KeyBundleError(StoreError):
    """키 묶음을 만들거나 풀 수 없음."""


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _unb64(text: Any, what: str) -> bytes:
    if not isinstance(text, str):
        raise KeyBundleError(f"키 묶음의 {what} 형식이 잘못됨")
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise KeyBundleError(f"키 묶음의 {what} 형식이 잘못됨") from None


def _derive(passphrase: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    if not isinstance(passphrase, str) or not passphrase:
        raise KeyBundleError("키 묶음 암호가 비어 있음")
    return hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=_MAXMEM, dklen=32)


def wrap_keys(keys: dict[uuid.UUID, bytes], passphrase: str, *, dump_sha256: str | None,
              scrypt_n: int = SCRYPT_N) -> bytes:
    """키들을 passphrase 로 싼 키 묶음 파일 바이트 (형식 v2; scrypt n ≥ MIN_SCRYPT_N)."""
    if not isinstance(passphrase, str) or len(passphrase) < MIN_PASSPHRASE_LEN:
        raise KeyBundleError(f"키 묶음 암호는 {MIN_PASSPHRASE_LEN}자 이상이어야 함")
    if isinstance(scrypt_n, bool) or not isinstance(scrypt_n, int) or scrypt_n < MIN_SCRYPT_N \
            or scrypt_n > 2**19 or scrypt_n & (scrypt_n - 1):
        raise KeyBundleError(f"scrypt n 은 {MIN_SCRYPT_N} 이상 2**19 이하의 2의 거듭제곱이어야 함")
    plain_keys = {}
    for pid, key in keys.items():
        if not isinstance(key, (bytes, bytearray)) or len(key) != KEY_LEN:
            raise KeyBundleError("데이터 키 길이가 잘못됨")
        plain_keys[str(uuid.UUID(str(pid)))] = _b64(bytes(key))
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    header = {
        "format": BUNDLE_FORMAT,
        "created_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "kdf": {"name": "scrypt", "n": scrypt_n, "r": SCRYPT_R, "p": SCRYPT_P, "salt": _b64(salt)},
        "cipher": "AES-256-GCM",
        "nonce": _b64(nonce),
        "dump_sha256": dump_sha256,
        "project_count": len(plain_keys),
    }
    wrapping = _derive(passphrase, salt, scrypt_n, SCRYPT_R, SCRYPT_P)
    plaintext = canonical_json({"format": _PLAIN_FORMAT, "keys": plain_keys}).encode("utf-8")
    ct = AESGCM(wrapping).encrypt(nonce, plaintext, canonical_json(header).encode("utf-8"))
    return (json.dumps({**header, "ciphertext": _b64(ct)}, ensure_ascii=False, indent=2, sort_keys=True)
            + "\n").encode("utf-8")


def read_header(data: bytes) -> dict[str, Any]:
    """키 묶음의 머리글 (암호문 제외; 암호 없이 읽음)."""
    try:
        doc = json.loads(bytes(data).decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise KeyBundleError("키 묶음 파일이 JSON 이 아님") from None
    if not isinstance(doc, dict) or doc.get("format") not in READABLE_FORMATS:
        raise KeyBundleError("키 묶음 형식이 아님")
    return {k: v for k, v in doc.items() if k != "ciphertext"}


def unwrap_keys(data: bytes, passphrase: str) -> dict[uuid.UUID, bytes]:
    """키 묶음을 풀어 {프로젝트 id: 키} 를 돌려준다. 암호가 틀리거나 바뀐 파일이면 KeyBundleError."""
    header = read_header(data)
    doc = json.loads(bytes(data).decode("utf-8"))
    kdf = header.get("kdf") or {}
    if kdf.get("name") != "scrypt" or header.get("cipher") != "AES-256-GCM":
        raise KeyBundleError("지원하지 않는 키 묶음 암호 방식")
    try:
        n, r, p = int(kdf["n"]), int(kdf["r"]), int(kdf["p"])
    except (KeyError, TypeError, ValueError):
        raise KeyBundleError("키 묶음의 kdf 형식이 잘못됨") from None
    # 읽기: v1 은 n=2**15 로 만들어졌다. 메모리 한도 (128·n·r ≤ 512 MiB) 를 넘는 값은 거부한다.
    if not (2**10 <= n <= 2**20 and 1 <= r <= 32 and 1 <= p <= 16) or 128 * n * r > _MAXMEM:
        raise KeyBundleError("키 묶음의 kdf 값이 허용 범위 밖")
    salt = _unb64(kdf.get("salt"), "salt")
    nonce = _unb64(header.get("nonce"), "nonce")
    ct = _unb64(doc.get("ciphertext"), "ciphertext")
    wrapping = _derive(passphrase, salt, n, r, p)
    try:
        plaintext = AESGCM(wrapping).decrypt(nonce, ct, canonical_json(header).encode("utf-8"))
    except InvalidTag:
        raise KeyBundleError("키 묶음을 풀 수 없음 (암호가 틀렸거나 파일이 바뀜)") from None
    inner = json.loads(plaintext.decode("utf-8"))
    if inner.get("format") != _PLAIN_FORMAT or not isinstance(inner.get("keys"), dict):
        raise KeyBundleError("키 묶음 내용 형식이 잘못됨")
    out: dict[uuid.UUID, bytes] = {}
    for pid, b64 in inner["keys"].items():
        key = _unb64(b64, "키")
        if len(key) != KEY_LEN:
            raise KeyBundleError("키 묶음의 데이터 키 길이가 잘못됨")
        out[uuid.UUID(pid)] = key
    return out
