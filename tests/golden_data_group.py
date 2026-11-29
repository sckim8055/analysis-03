"""집단 차이 검정 골든 테스트용 자료 (T-TEST, ONEWAY).

golden_data.py 의 척도 점수에 집단 변수(원자료 그대로)를 붙여 돌려준다.
"""

from __future__ import annotations

import numpy as np

from golden_data import raw, scores

# .sps 의 T-TEST / ONEWAY 명령과 같은 변수 (기대 표 순서 = 명령 순서)
INDEPENDENT = {
    "s1": {"table": "t_test#1", "group": "gender", "codes": (1, 2), "vars": ("xa", "med", "yv")},
    "s2": {"table": "t_test#1", "group": "grp", "codes": (1, 2), "vars": ("pv", "qv", "ybv")},
}
PAIRED = {"s2": {"table": "t_test#2", "a": "pv", "b": "qv"}}
ONEWAY = {
    "s1": (
        {"table": "oneway#1", "group": "region", "vars": ("xa", "med", "yv")},
        {"table": "oneway#2", "group": "agegrp", "vars": ("xa", "med", "yv")},
    ),
    "s2": ({"table": "oneway#1", "group": "g3", "vars": ("pv", "qv", "ybv")},),
}


def group_data(set_name: str) -> dict[str, np.ndarray]:
    """척도 점수와 원자료 변수를 합친 {변수: float64 배열} (호출마다 복사본)."""
    data = raw(set_name)
    data.update(scores(set_name))
    return data


def spss_code(label: str) -> str:
    """우리 행 이름(정수 코드 문자열) → SPSS 범주 표시 이름 (F8.2, 예: '1' → '1.00')."""
    return f"{int(label):.2f}"
