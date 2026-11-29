"""T-26·T-27 골든 테스트용 자료: EXAMINE·CROSSTABS 에 쓰는 변수 (golden_s1.sps, golden_s2.sps 와 같게).

- S1: 원자료(nrm1 nrm2 nrm3 gender region agegrp …) + 척도 점수(xa …)
- S2: 원자료(grp g3 …) + 척도 점수(pv qv ybv) + ``RECODE g3 (1=1) (ELSE=2) INTO g2``
"""

from __future__ import annotations

import numpy as np
from golden_data import raw, scores


def variables(set_name: str) -> dict[str, np.ndarray]:
    """원자료와 척도 점수, S2 의 g2 를 합친 {변수: float64 배열} (호출마다 새 dict)."""
    data = raw(set_name)
    data.update(scores(set_name))
    if set_name == "s2":
        # RECODE g3 (1=1) (ELSE=2) INTO g2. (g3 에 결측이 없으므로 ELSE 는 1 이 아닌 모든 값)
        data["g2"] = np.where(data["g3"] == 1.0, 1.0, 2.0)
    return data


def group_subsets(
    set_name: str, var: str, by: str
) -> list[tuple[float, np.ndarray]]:
    """EXAMINE var BY by 의 집단별 부분 배열 [(집단 값, 배열), …] (집단 값 오름차순)."""
    data = variables(set_name)
    x, g = data[var], data[by]
    return [(float(v), x[g == v].copy()) for v in np.unique(g)]


def category_label(value: float) -> str:
    """기대 JSON 의 범주 이름 (SPSS F8.2 형식, 예: '1.00')."""
    return f"{value:.2f}"
