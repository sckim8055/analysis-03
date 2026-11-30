"""범주 수·표 크기 한도 (T-43). 한도 상수는 이 모듈 하나에만 둔다.

교차표·빈도표·집단 비교는 범주 수에 비례하거나(빈도) 그 곱에 비례하는(교차표, 사후검정 쌍) 메모리를 쓴다.
서로 다른 코드가 1000 개인 두 변수의 교차표는 워커를 메모리 부족으로 죽였다 (보안 검토). 그래서

- 엔진(statcore)은 배열을 만들기 **전에** 서로 다른 값의 수를 세어 한도를 넘으면 오류 결과를 낸다
  (엔진이 스스로를 지킨다; 호출자가 검사했다고 믿지 않는다).
- runner 와 서버의 요청 정규화도 같은 한도로 먼저 거부한다 (작업을 큐에 넣기 전에).
- reporting 은 칸이 ``reporting.table.MAX_RENDER_CELLS`` (20,000) 를 넘는 표를 렌더링하지 않고 오류를 낸다
  (reporting 은 의존성이 없는 패키지라 그 한도는 reporting 에 하나만 둔다 — 의존성·lock 파일을 바꾸지 않기 위함).
- ``/api/v1/meta`` 가 이 값들을 그대로 알린다 (``as_dict`` + reporting 의 렌더링 한도).

한도 (변수마다 서로 다른 값의 수 = 범주 수)
- 교차표: 행·열 변수 각각 ≤ ``MAX_CROSSTAB_CATEGORIES`` (50), 칸 수 (행 범주 × 열 범주) ≤ ``MAX_CROSSTAB_CELLS`` (2,500)
- 빈도표: 변수 ≤ ``MAX_FREQUENCY_CATEGORIES`` (200)
- 집단 변수 (탐색 BY, 집단 비교의 집단 변수): ≤ ``MAX_GROUP_CATEGORIES`` (200).
  독립표본 t 검정은 집단 코드 두 개만 쓴다 (두 코드 밖의 사례는 뺌). 일원분산분석은 집단 ≤ ``MAX_ANOVA_GROUPS`` (20; Games-Howell 이 쌍마다 스튜던트화 범위 분포를 계산해 50 집단이면 200초쯤 걸림).
"""

from __future__ import annotations

MAX_CROSSTAB_CATEGORIES = 50
MAX_CROSSTAB_CELLS = 2_500
MAX_FREQUENCY_CATEGORIES = 200
MAX_GROUP_CATEGORIES = 200
MAX_ANOVA_GROUPS = 20

# 오류 코드
TOO_MANY_CATEGORIES = "too_many_categories"
TOO_MANY_CELLS = "too_many_cells"
TOO_MANY_GROUPS = "too_many_groups"


def as_dict() -> dict[str, int]:
    """/api/v1/meta 가 내보내는 한도 (이 모듈의 값을 호출할 때마다 읽는다)."""
    return {
        "crosstab_categories": MAX_CROSSTAB_CATEGORIES,
        "crosstab_cells": MAX_CROSSTAB_CELLS,
        "frequency_categories": MAX_FREQUENCY_CATEGORIES,
        "group_categories": MAX_GROUP_CATEGORIES,
        "anova_groups": MAX_ANOVA_GROUPS,
    }


def categories_message(variable: str, distinct: int, maximum: int, what: str) -> str:
    """한국어 오류 문구 (변수 이름과 서로 다른 값의 수를 적는다)."""
    return (f"변수 '{variable}' 의 서로 다른 값이 {distinct}개라 {what}에 쓸 수 있는 한도 {maximum}개를 넘음 "
            "(범주를 합치거나 다른 변수를 고르세요)")


def categories_detail(variable: str, distinct: int, maximum: int, what: str) -> dict:
    return {"variable": variable, "distinct": int(distinct), "max": int(maximum), "analysis": what,
            "message": categories_message(variable, distinct, maximum, what)}


def cells_detail(row: str, row_distinct: int, col: str, col_distinct: int, maximum: int) -> dict:
    cells = int(row_distinct) * int(col_distinct)
    return {"row_variable": row, "row_distinct": int(row_distinct), "col_variable": col,
            "col_distinct": int(col_distinct), "cells": cells, "max": int(maximum),
            "message": (f"교차표 '{row}' × '{col}' 의 칸이 {row_distinct}×{col_distinct}={cells}개라 한도 "
                        f"{maximum}개를 넘음 (범주를 합치세요)")}
