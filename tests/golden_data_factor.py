"""요인분석 골든 테스트용 문항 단위 자료와 FACTOR 실행 정의 (golden_s1.sps, golden_s2.sps 와 같게).

.sav 는 golden_data.raw (pyreadstat dict 형식, pandas 없음) 로 읽는다.
역문항은 .sps 의 COMPUTE 와 같게 만든다: xa3r = 8 − xa3, m4r = 8 − m4.
"""

from __future__ import annotations

import numpy as np

from golden_data import raw

S1_ALL = (
    "xa1 xa2 xa3r xa4 xb1 xb2 xb3 xb4 xc1 xc2 xc3 "
    "m1 m2 m3 m4r m5 w1 w2 w3 w4 y1 y2 y3 y4 y5"
).split()
S1_IV = "xa1 xa2 xa3r xa4 xb1 xb2 xb3 xb4 xc1 xc2 xc3".split()
S1_IV_RAW = "xa1 xa2 xa3 xa4 xb1 xb2 xb3 xb4 xc1 xc2 xc3".split()
S1_MED = "m1 m2 m3 m4r m5".split()
S2_PQ = "p1 p2 p3 p4 q1 q2 q3 q4".split()
S2_PQY = "p1 p2 p3 p4 q1 q2 q3 q4 yb1 yb2 yb3".split()

# .sps 의 FACTOR 실행 순서 = 기대 표 factor_analysis#<i>.
# (변수 목록, efa 키워드 인자, 추출 요인 수)
FACTOR_RUNS = {
    "s1": [
        (S1_ALL, {"min_eigenvalue": 1.0}, 6),  # A1 MINEIGEN(1)
        (S1_IV, {"min_eigenvalue": 1.0}, 3),  # A2 MINEIGEN(1)
        (S1_IV_RAW, {"min_eigenvalue": 1.0}, 3),  # A3 원값 xa3, MINEIGEN(1)
        (S1_IV, {"n_factors": 2}, 2),  # A4 FACTORS(2)
        (S1_IV, {"n_factors": 4}, 4),  # A5 FACTORS(4)
        (S1_ALL, {"min_eigenvalue": 0.5}, 8),  # A6 MINEIGEN(0.5)
        (S1_MED, {"min_eigenvalue": 1.0}, 1),  # A7 요인 1개
    ],
    "s2": [
        (S2_PQ, {"min_eigenvalue": 1.0}, 1),  # MINEIGEN(1) → 요인 1개
        (S2_PQ, {"n_factors": 2}, 2),  # FACTORS(2)
        (S2_PQY, {"n_factors": 3}, 3),  # FACTORS(3)
    ],
}


def item_data(set_name: str) -> dict[str, np.ndarray]:
    """원자료 + .sps 에서 만든 역문항 변수 (호출마다 새 배열)."""
    data = raw(set_name)
    if set_name == "s1":
        data["xa3r"] = 8 - data["xa3"]
        data["m4r"] = 8 - data["m4"]
    return data


def factor_items(set_name: str, index: int) -> tuple[dict[str, np.ndarray], dict, int]:
    """index 번째(1부터) FACTOR 실행의 ({문항: 배열}, efa 키워드 인자, 요인 수)."""
    names, kwargs, k = FACTOR_RUNS[set_name][index - 1]
    data = item_data(set_name)
    return {name: data[name] for name in names}, dict(kwargs), k
