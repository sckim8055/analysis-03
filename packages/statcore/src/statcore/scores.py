"""척도 점수 계산 (역문항 뒤집기, 문항 평균).

결과 dict 를 만들지 않는 일반 함수다. 잘못된 입력은 조용히 처리하지 않고 ValueError 를 낸다.
제품은 분석 표본에 결측이 없음을 보장하므로 결측(NaN)은 오류로 본다.
원자료 배열은 절대 제자리에서 바꾸지 않는다 (항상 새 배열을 만든다).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping

import numpy as np


def _check_scale(scale_min: float, scale_max: float) -> None:
    if not (np.isfinite(scale_min) and np.isfinite(scale_max)):
        raise ValueError(f"척도 범위가 유한하지 않음: [{scale_min}, {scale_max}]")
    if not scale_min < scale_max:
        raise ValueError(f"척도 최솟값이 최댓값보다 작아야 함: [{scale_min}, {scale_max}]")


def _as_item_array(name: str, values) -> np.ndarray:
    """1차원 float64 복사본을 만든다 (원본과 메모리를 공유하지 않음)."""
    arr = np.array(values, dtype=np.float64, copy=True)
    if arr.ndim != 1:
        raise ValueError(f"{name}: 1차원 배열이어야 함 (ndim={arr.ndim})")
    if np.isnan(arr).any():
        raise ValueError(f"{name}: 결측값(NaN)이 있음")
    return arr


def _check_range(name: str, arr: np.ndarray, scale_min: float, scale_max: float) -> None:
    bad = (arr < scale_min) | (arr > scale_max)
    if bad.any():
        first = int(np.flatnonzero(bad)[0])
        raise ValueError(
            f"{name}: 척도 범위 [{scale_min}, {scale_max}] 밖의 값이 있음 "
            f"(첫 위치 {first}, 값 {arr[first]!r})"
        )


def reverse_code(values, scale_min: float, scale_max: float) -> np.ndarray:
    """역문항 뒤집기: scale_min + scale_max - value. 새 배열을 반환한다.

    NaN 또는 척도 범위 밖의 값이 있으면 ValueError.
    """
    _check_scale(scale_min, scale_max)
    arr = _as_item_array("values", values)
    _check_range("values", arr, scale_min, scale_max)
    return (scale_min + scale_max) - arr


def scale_score(
    items: Mapping[str, object],
    reverse: Collection[str] = (),
    scale_min: float = 1,
    scale_max: float = 5,
) -> np.ndarray:
    """응답자별 문항 산술평균 (reverse 에 있는 문항은 먼저 뒤집는다).

    SPSS 의 ``COMPUTE x = MEAN(a, b, ...)`` (역문항은 ``max + min - 원값`` 으로 미리 뒤집음) 과 같다.
    - 문항이 없으면 ValueError
    - 문항 길이가 다르면 ValueError
    - NaN 이 있으면 ValueError (결측 처리를 하지 않는다)
    - 척도 범위 밖의 값이 있으면 ValueError
    - reverse 에 items 에 없는 이름이 있으면 ValueError
    """
    _check_scale(scale_min, scale_max)
    if len(items) == 0:
        raise ValueError("문항이 없음")
    if isinstance(reverse, str):
        # 문자열 하나를 넘기면 글자 단위로 쪼개지므로 막는다.
        raise ValueError("reverse 는 문항 이름의 모음이어야 함 (문자열 하나가 아님)")
    reverse_set = set(reverse)
    unknown = sorted(reverse_set - set(items))
    if unknown:
        raise ValueError(f"reverse 에 없는 문항 이름: {unknown}")

    columns: list[np.ndarray] = []
    length: int | None = None
    for name, values in items.items():
        arr = _as_item_array(name, values)
        if length is None:
            length = arr.shape[0]
        elif arr.shape[0] != length:
            raise ValueError(f"{name}: 문항 길이가 다름 ({arr.shape[0]} != {length})")
        _check_range(name, arr, scale_min, scale_max)
        if name in reverse_set:
            arr = (scale_min + scale_max) - arr
        columns.append(arr)

    stacked = np.column_stack(columns)
    return stacked.sum(axis=1) / stacked.shape[1]
