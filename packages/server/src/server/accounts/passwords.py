"""비밀번호 규칙과 Argon2id 해시 (T-50).

- 규칙: NFKC 정규화 뒤 길이 10~200자, 이메일 전체·로컬 부분과 같으면 안 됨 (대소문자 무시), 흔한 비밀번호 목록
  (``common_passwords.txt``; 출처는 파일 머리말 — Openwall password.lst, public domain) 에 있으면 안 됨. 글자 종류 규칙은
  두지 않는다.
- 해시: Argon2id, time_cost 3, memory_cost 64 MiB, parallelism 1 (매개변수는 해시 문자열에 기록됨). 이 값보다 약한
  매개변수로 만든 해시는 로그인에 성공하면 다시 만든다 (``needs_rehash``).
- 계정이 없거나 비밀번호가 없는 계정의 로그인도 같은 시간이 걸리도록 ``verify_dummy`` 로 미리 만든 해시를 검증한다.
- 비밀번호는 어디에도 기록하지 않는다 (오류 메시지에도 없음).
"""

from __future__ import annotations

import unicodedata
from functools import lru_cache
from importlib import resources

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

MIN_LEN = 10
MAX_LEN = 200
TIME_COST = 3
MEMORY_KIB = 64 * 1024
PARALLELISM = 1

_hasher = PasswordHasher(time_cost=TIME_COST, memory_cost=MEMORY_KIB, parallelism=PARALLELISM, hash_len=32,
                         salt_len=16, type=Type.ID)


class PasswordRejected(ValueError):
    """비밀번호가 규칙에 맞지 않음. ``code`` = password_too_short | password_too_long | password_like_email |
    password_too_common | password_invalid."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(code)
        self.code = code
        self.message = message


@lru_cache(maxsize=1)
def common_passwords() -> frozenset[str]:
    text = resources.files("server.accounts").joinpath("common_passwords.txt").read_text(encoding="utf-8")
    return frozenset(line for line in text.splitlines() if line and not line.startswith("# "))


def normalize(password: object) -> str:
    if not isinstance(password, str):
        raise PasswordRejected("password_invalid", "비밀번호는 문자열이어야 함")
    return unicodedata.normalize("NFKC", password)


def check(password: object, email: str | None) -> str:
    """규칙을 검사하고 정규화한 비밀번호를 돌려준다. 맞지 않으면 PasswordRejected."""
    pw = normalize(password)
    if "\x00" in pw:
        raise PasswordRejected("password_invalid", "비밀번호에 쓸 수 없는 글자가 있음")
    if len(pw) < MIN_LEN:
        raise PasswordRejected("password_too_short", f"비밀번호는 {MIN_LEN}자 이상이어야 합니다")
    if len(pw) > MAX_LEN:
        raise PasswordRejected("password_too_long", f"비밀번호는 {MAX_LEN}자 이하여야 합니다")
    low = pw.lower()
    if email:
        e = email.lower()
        if low == e or low == e.split("@", 1)[0]:
            raise PasswordRejected("password_like_email", "비밀번호가 이메일 주소와 같습니다")
    if low in common_passwords():
        raise PasswordRejected("password_too_common", "너무 흔한 비밀번호입니다. 다른 비밀번호를 고르세요")
    return pw


def hash_password(normalized: str) -> str:
    return _hasher.hash(normalized)


def verify(stored_hash: str, password: object) -> bool:
    """저장된 해시와 비교 (정규화 포함). 형식 오류·불일치는 False."""
    try:
        pw = normalize(password)
    except PasswordRejected:
        verify_dummy()
        return False
    if len(pw) > MAX_LEN * 4:
        verify_dummy()
        return False
    try:
        return _hasher.verify(stored_hash, pw)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(stored_hash)
    except (InvalidHashError, ValueError):
        return True


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return _hasher.hash("analysis-03 dummy password for constant-ish time")


def verify_dummy() -> None:
    """계정이 없을 때도 같은 일을 한다 (시간 차이로 계정이 있는지 알 수 없게)."""
    try:
        _hasher.verify(_dummy_hash(), "not the dummy password")
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        pass


def parameters() -> dict[str, int]:
    return {"time_cost": TIME_COST, "memory_kib": MEMORY_KIB, "parallelism": PARALLELISM}
