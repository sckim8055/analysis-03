"""PROCESS 4.3.1 (SPSS) 회귀 기반 모형의 독립 재구현.

- ``process_model(ctx, data, *, model, y, x, …, boot=0, seed=None, progress=None)``: 결과 형식 v1 dict
  (표 id 는 ``engine`` 모듈 문서, 부트스트랩 규칙은 ``bootstrap`` 모듈 문서).
- ``derive_seed(project_seed, *keys)``: 분석·가설·집단별 재현 가능한 63비트 부트스트랩 시드.
- ``prepare`` / ``estimate``: 부트스트랩용 순수 함수. ``prepare`` 로 만든 행렬의 행을 재추출해
  ``estimate(matrix[idx], spec)`` 를 부르면 계수·간접효과·조절된 매개 지수 점추정값만 계산한다.
"""

from statcore.process.engine import process_model, t_critical
from statcore.process.models import SUPPORTED_MODELS, Spec, SpecError, estimate, prepare
from statcore.process.seeds import derive_seed

__all__ = ["process_model", "t_critical", "prepare", "estimate", "Spec", "SpecError", "SUPPORTED_MODELS",
           "derive_seed"]
