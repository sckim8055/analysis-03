"""비밀번호 규칙과 Argon2id 해시 (T-50).

- 규칙: NFKC 정규화 뒤 길이 10~200자, 이메일 전체·로컬 부분과 같으면 안 됨 (대소문자 무시), 흔한 비밀번호 목록
  (``common_passwords.txt``; 출처는 파일 머리말 — Openwall password.lst, public domain) 에 있으면 안 됨. 글자 종류 규칙은
  두지 않는다.
- 해시: Argon2id, time_cost 3, memory_cost 64 MiB, parallelism 1 (매개변수는 해시 문자열에 기록됨). 이 값보다 약한
  매개변수로 만든 해시는 로그인에 성공하면 다시 만든다 (``needs_rehash``).
- 계정이 없거나 비밀번호가 없는 계정의 로그인도 같은 시간이 걸리도록 ``verify_dummy`` 로 미리 만든 해시를 검증한다.
- 비밀번호는 어디에도 기록하지 않는다 (오류 메시지에도 없음).
- T-52: 해시 만들기·검증(더미 포함)은 ``GATE`` 를 거친다 — 동시에 ``concurrency`` (기본 2) 개만 돌고, 기다리는 요청은
  ``queue`` (기본 4) 개까지 ``wait_s`` (기본 5초) 동안만 기다린다. 그 밖은 바로 ``HashBusy`` (429 ``busy``, Retry-After).
  최악의 메모리: Argon2 는 해시 하나에 64 MiB 이므로 동시에 2 × 64 MiB = 128 MiB (+ 파이썬·스레드 몫). 예전에는 동시
  요청 수만큼 (60 개면 3.8 GiB) 커질 수 있었다.
- T-53: 줄은 공정(먼저 선 순서)하고, 사람 확인(Turnstile)을 통과하지 않은 요청은 자리가 바로 있을 때만 들어간다 — 기다려야
  하면 400 ``turnstile_required`` (``TurnstileNeeded``). 정답 비밀번호를 가진 계정 몇 개로 줄을 채워도 Turnstile 을
  통과한 다른 사용자의 로그인은 줄에 설 수 있다. 계정마다·클라이언트(/64)마다 동시 1 개는
  server.accounts.service.LoginSlots 가 맡는다.
"""

from __future__ import annotations

import threading
import time
import unicodedata
from contextlib import contextmanager
from functools import lru_cache
from importlib import resources

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from server.errors import ApiError

MIN_LEN = 10
MAX_LEN = 200
TIME_COST = 3
MEMORY_KIB = 64 * 1024
PARALLELISM = 1

_hasher = PasswordHasher(time_cost=TIME_COST, memory_cost=MEMORY_KIB, parallelism=PARALLELISM, hash_len=32,
                         salt_len=16, type=Type.ID)


class HashBusy(ApiError):
    """비밀번호 해시 동시 처리 한도 (T-52): 429 ``busy``."""

    def __init__(self, retry_after: int = 3) -> None:
        super().__init__(429, "busy", "서버가 바쁩니다 (로그인 처리 동시 한도). 잠시 뒤 다시 하세요",
                         {"retry_after": retry_after}, headers={"Retry-After": str(retry_after)})


class TurnstileNeeded(ApiError):
    """T-53: 해시 자리가 모두 차 있어 기다려야 하는데 사람 확인(Turnstile)을 통과하지 않은 요청 — 400
    ``turnstile_required`` (기다리는 줄에는 Turnstile 을 통과한 요청만 선다)."""

    def __init__(self) -> None:
        super().__init__(400, "turnstile_required", "지금은 사람 확인(Turnstile)이 필요합니다 (로그인 처리 혼잡)",
                         {"turnstile_required": True, "reason": "busy"})


class HashGate:
    """Argon2 동시 실행 수와 기다리는 수를 묶는다 (스레드 사이; 프로세스 하나).

    T-53: 공정한 줄 (먼저 선 요청이 먼저). ``may_wait=False`` 인 요청(사람 확인을 통과하지 않은 요청)은 빈 자리가 있고
    아무도 기다리지 않을 때에만 바로 들어가고, 아니면 ``TurnstileNeeded`` — 기다리는 줄은 Turnstile 을 통과한 요청만
    차지한다 (정답 비밀번호로 줄을 채워 남의 로그인을 막는 공격을 막음). 줄이 ``queue`` 개로 차 있거나 ``wait_s`` 안에
    자리를 얻지 못하면 ``HashBusy``."""

    def __init__(self, concurrency: int = 2, queue: int = 4, wait_s: float = 5.0) -> None:
        self._cond = threading.Condition()
        self.peak = 0  # 시험용: 동시에 돈 최대 수
        self._running = 0
        self._waiters: list[object] = []
        self.configure(concurrency, queue, wait_s)

    def configure(self, concurrency: int, queue: int, wait_s: float = 5.0) -> None:
        with self._cond:
            self.concurrency = int(concurrency)
            self.queue = int(queue)
            self.wait_s = float(wait_s)
            self._cond.notify_all()

    def contended(self) -> bool:
        """지금 들어오면 기다려야 하는지 (빈 자리가 없거나 누가 기다림)."""
        with self._cond:
            return self._running >= self.concurrency or bool(self._waiters)

    def _acquire(self, may_wait: bool) -> None:
        with self._cond:
            if self._running < self.concurrency and not self._waiters:
                self._running += 1
                self.peak = max(self.peak, self._running)
                return
            if not may_wait:
                raise TurnstileNeeded()
            if len(self._waiters) >= self.queue:
                raise HashBusy()
            ticket = object()
            self._waiters.append(ticket)
            deadline = time.monotonic() + self.wait_s
            try:
                while True:
                    if self._waiters[0] is ticket and self._running < self.concurrency:
                        self._running += 1
                        self.peak = max(self.peak, self._running)
                        return
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise HashBusy()
                    self._cond.wait(remaining)
            finally:
                self._waiters.remove(ticket)
                self._cond.notify_all()

    def _release(self) -> None:
        with self._cond:
            self._running -= 1
            self._cond.notify_all()

    @contextmanager
    def slot(self, may_wait: bool = True):
        self._acquire(may_wait)
        try:
            yield
        finally:
            self._release()


GATE = HashGate()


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


def hash_password(normalized: str, *, may_wait: bool = True) -> str:
    with GATE.slot(may_wait):
        return _hasher.hash(normalized)


def verify(stored_hash: str, password: object, *, may_wait: bool = True) -> bool:
    """저장된 해시와 비교 (정규화 포함). 형식 오류·불일치는 False. may_wait (T-53): 자리가 없을 때 줄에 설 수 있는지
    (사람 확인을 통과한 요청만 True; 아니면 TurnstileNeeded)."""
    try:
        pw = normalize(password)
    except PasswordRejected:
        verify_dummy(may_wait=may_wait)
        return False
    if len(pw) > MAX_LEN * 4:
        verify_dummy(may_wait=may_wait)
        return False
    with GATE.slot(may_wait):
        try:
            return _hasher.verify(stored_hash, pw)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False


def needs_rehash(stored_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(stored_hash)
    except (InvalidHashError, ValueError):
        return True


_DUMMY: list[str] = []
_DUMMY_LOCK = threading.Lock()


def _dummy_hash() -> str:
    with _DUMMY_LOCK:
        if not _DUMMY:
            _DUMMY.append(_hasher.hash("analysis-03 dummy password for constant-ish time"))
        return _DUMMY[0]


def verify_dummy(*, may_wait: bool = True) -> None:
    """계정이 없을 때도 같은 일을 한다 (시간 차이로 계정이 있는지 알 수 없게). GATE 를 거친다."""
    dummy = _dummy_hash()
    with GATE.slot(may_wait):
        try:
            _hasher.verify(dummy, "not the dummy password")
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            pass


def parameters() -> dict[str, int]:
    return {"time_cost": TIME_COST, "memory_kib": MEMORY_KIB, "parallelism": PARALLELISM}
