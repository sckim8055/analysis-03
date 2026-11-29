"""결과를 계산한 환경 (결과 형식 v1 의 ``engine.environment``).

기계마다 선형대수 루틴(BLAS/LAPACK, CPU 명령어)이 달라 마지막 비트가 다른 결과가 관찰되었으므로,
저장된 결과가 어디서 계산되었는지 남긴다. 이 값은 내용 해시(``serialize.result_hash``)에
들어가지 않는다.
"""

from __future__ import annotations

import platform
import sys
from functools import cache

import numpy
import scipy


@cache
def _environment() -> tuple[tuple[str, str], ...]:
    system = platform.system() or sys.platform
    machine = platform.machine() or "unknown"
    return (
        ("python", platform.python_version()),
        ("numpy", numpy.__version__),
        ("scipy", scipy.__version__),
        ("platform", f"{system} {machine}"),
    )


def environment() -> dict:
    """{"python", "numpy", "scipy", "platform"} 새 dict.

    platform 은 '<운영체제> <기계>' (예: 'Linux x86_64', 'Windows AMD64').
    """
    return dict(_environment())
