"""부트스트랩 시드 파생.

프로젝트 시드 하나에서 분석·가설·집단마다 서로 다른, 재현 가능한 시드를 만든다.
Python 의 ``hash`` (실행마다 달라짐) 대신 SHA-256 을 쓰므로 운영체제·실행과 무관하게 같은 값이다.
"""

from __future__ import annotations

import hashlib

import numpy as np

from statcore.validate import is_bool, is_int

_SEP = b"\x1f"  # 키 구분자 (키 안에 나올 수 없는 제어 문자)


def _key_bytes(key: object) -> bytes:
    """키 하나를 형(型) 표시와 함께 바이트로: 정수 1 과 문자열 '1' 은 다른 키다."""
    if is_bool(key):
        raise TypeError("키에 bool 은 쓸 수 없음")
    if is_int(key):
        return b"i:" + str(int(key)).encode("ascii")
    if isinstance(key, str):
        if "\x1f" in key:
            raise ValueError("키에 구분자 문자(\\x1f)를 쓸 수 없음")
        return b"s:" + key.encode("utf-8")
    raise TypeError(f"키는 str 또는 int 여야 함: {type(key).__name__}")


def derive_seed(project_seed: int, *keys: str | int) -> int:
    """프로젝트 시드와 키들(분석 id, 가설 id, 집단 코드 …)에서 63비트 시드 (0 ≤ 값 < 2**63).

    ``np.random.SeedSequence([project_seed, SHA-256(키들) 정수])`` 의 첫 64비트 상태를
    오른쪽으로 1비트 밀어 63비트로 만든다. 키 순서가 다르면 다른 시드다.
    """
    if is_bool(project_seed) or not is_int(project_seed) or project_seed < 0:
        raise ValueError(f"project_seed 는 0 이상의 정수여야 함: {project_seed!r}")
    digest = hashlib.sha256(_SEP.join(_key_bytes(k) for k in keys)).digest()
    entropy = [int(project_seed), int.from_bytes(digest, "big")]
    state = np.random.SeedSequence(entropy).generate_state(1, dtype=np.uint64)
    return int(state[0]) >> 1
