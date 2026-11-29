"""runner: 분석 요청 하나 → 엔진 결과 (statcore 위의 단일 진입점).

같은 요청 dict 가 (a) 우리 계산과 (b) 재현 신택스(repro)를 함께 만든다. 그래서 요청 형식은
``repro.normalize_request`` 를 그대로 쓰고(두 번째 형식을 만들지 않음), 계산은 repro 가 내보내는
SPSS 명령이 하는 일(점수 COMPUTE, 역문항 뒤집기, SELECT IF, AGGREGATE 평균중심화, 결측 규칙)을
그대로 따른다.

- ``execute(sample, scores, analysis, *, engine_options=None)`` → 결과 형식 v1 dict
- ``request_hash(request, group=None)`` → ``sha256:<64자리 16진수>`` (키 순서와 무관)
- ``spss_mean(columns)`` → SPSS ``MEAN(a, b, …)`` (결측이 아닌 문항의 평균, 모두 결측일 때만 결측)
"""

from runner.execute import RESULT_TYPES, execute, request_hash
from runner.resolve import spss_mean

__version__ = "0.1.0"

__all__ = ["RESULT_TYPES", "execute", "request_hash", "spss_mean"]
