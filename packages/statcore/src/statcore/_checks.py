"""엔진 함수 공통 입력 검사.

문제가 있으면 ResultBuilder.fail 로 error 결과를 만들게 하고 None 을 반환한다.
0 을 돌려주거나 문제 있는 값을 조용히 건너뛰지 않는다.

오류 코드
- ``too_few_variables``: 변수가 없거나 필요한 개수보다 적음 (detail 에 개수)
- ``invalid_name``: 변수 이름이 문자열이 아니거나, 비어 있거나, '.' '/' 를 포함하거나,
  NFC 정규화 후 겹침 (결과의 행 이름으로 쓸 수 없음)
- ``not_1d``: 1차원 배열이 아님
- ``length_mismatch``: 변수 길이가 서로 다름
- ``n_mismatch``: 변수 길이가 ctx 의 inputs.n 과 다름
- ``missing_values``: NaN 이 있음
- ``non_finite``: 무한대가 있음
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

from statcore.result import ResultBuilder
from statcore.validate import nfc


def name_problem(name: object) -> str | None:
    """결과의 행 이름으로 쓸 수 없는 변수 이름이면 이유를, 쓸 수 있으면 None."""
    if not isinstance(name, str):
        return "문자열이 아님"
    if name == "":
        return "빈 문자열"
    if "." in name or "/" in name:
        return "'.' 또는 '/' 를 포함함"
    return None


def check_variables(
    builder: ResultBuilder,
    ctx: dict,
    variables: Mapping[str, object],
    *,
    min_count: int = 1,
) -> dict[str, np.ndarray] | None:
    """변수 dict 를 검사해 {이름: float64 1차원 복사본} 을 반환한다.

    문제가 있으면 builder.fail(...) 을 부르고 None 을 반환한다.
    """
    if len(variables) < min_count:
        builder.fail(
            "too_few_variables", {"count": len(variables), "min_count": min_count}
        )
        return None

    seen: dict[str, str] = {}
    for name in variables:
        problem = name_problem(name)
        if problem is not None:
            builder.fail("invalid_name", {"name": str(name), "problem": problem})
            return None
        key = nfc(name)
        if key in seen:
            builder.fail(
                "invalid_name",
                {"name": name, "problem": f"NFC 정규화 후 {seen[key]!r} 와 겹침"},
            )
            return None
        seen[key] = name

    arrays: dict[str, np.ndarray] = {}
    length: int | None = None
    first_name: str | None = None
    for name, values in variables.items():
        arr = np.array(values, dtype=np.float64, copy=True)
        if arr.ndim != 1:
            builder.fail("not_1d", {"variable": name, "ndim": int(arr.ndim)})
            return None
        if length is None:
            length, first_name = arr.shape[0], name
        elif arr.shape[0] != length:
            builder.fail(
                "length_mismatch",
                {
                    "variable": name,
                    "length": int(arr.shape[0]),
                    "reference_variable": first_name,
                    "reference_length": int(length),
                },
            )
            return None
        nan_count = int(np.isnan(arr).sum())
        if nan_count:
            builder.fail("missing_values", {"variable": name, "count": nan_count})
            return None
        inf_count = int(np.isinf(arr).sum())
        if inf_count:
            builder.fail("non_finite", {"variable": name, "count": inf_count})
            return None
        arrays[name] = arr

    n_ctx = ctx["inputs"]["n"]
    if length != n_ctx:
        builder.fail("n_mismatch", {"length": int(length), "inputs_n": n_ctx})
        return None
    return arrays


def check_min_cases(builder: ResultBuilder, n: int, min_n: int) -> bool:
    """n 이 min_n 보다 작으면 too_few_cases 로 실패시키고 False."""
    if n < min_n:
        builder.fail("too_few_cases", {"n": int(n), "min_n": int(min_n)})
        return False
    return True
