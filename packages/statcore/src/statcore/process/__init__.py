"""PROCESS 4.3.1 (SPSS) 회귀 기반 모형의 독립 재구현 (부트스트랩 제외).

- ``process_model(ctx, data, *, model, y, x, …)``: 결과 형식 v1 dict (표 id 는 ``engine`` 모듈 문서).
- ``prepare`` / ``estimate``: 부트스트랩용 순수 함수. ``prepare`` 로 만든 행렬의 행을 재추출해
  ``estimate(matrix[idx], spec)`` 를 부르면 계수·간접효과·조절된 매개 지수 점추정값만 계산한다.
"""

from statcore.process.engine import process_model, t_critical
from statcore.process.models import SUPPORTED_MODELS, Spec, SpecError, estimate, prepare

__all__ = ["process_model", "t_critical", "prepare", "estimate", "Spec", "SpecError", "SUPPORTED_MODELS"]
