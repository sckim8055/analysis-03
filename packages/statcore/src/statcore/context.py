"""계산 엔진 함수에 넘기는 실행 문맥(ctx).

ctx 는 결과 형식 v1 의 ``engine`` 과 ``inputs`` 를 그대로 담은 dict 다::

    {"engine": {"version": ..., "lock_hash": ...},
     "inputs": {"sample_hash": ..., "measurement_hash": ..., "model_hash": ...,
                "n": ..., "group": ..., "seed": ...}}

엔진 함수는 ctx 를 바꾸지 않고 결과에 복사해 넣는다.
"""

from __future__ import annotations

import statcore


def make_context(
    n: int,
    *,
    engine_version: str = statcore.__version__,
    lock_hash: str = "",
    sample_hash: str | None = None,
    measurement_hash: str | None = None,
    model_hash: str | None = None,
    group: dict | None = None,
    seed: int | None = None,
) -> dict:
    """결과 형식 v1 의 engine, inputs 키를 갖춘 ctx dict 를 만든다.

    n 은 분석 표본 크기다. 엔진 함수는 입력 배열 길이가 n 과 같은지 확인한다.
    """
    return {
        "engine": {"version": engine_version, "lock_hash": lock_hash},
        "inputs": {
            "sample_hash": sample_hash,
            "measurement_hash": measurement_hash,
            "model_hash": model_hash,
            "n": n,
            "group": group,
            "seed": seed,
        },
    }
