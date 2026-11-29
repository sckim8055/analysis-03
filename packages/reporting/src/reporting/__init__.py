"""결과 표시 규칙과 중립 표 렌더링.

렌더러는 통계를 계산하지 않는다. statcore 결과 형식 v1 dict 를 읽어 문자열로 바꿀 뿐이며,
모든 반올림은 셀의 전체 정밀도 값에서 한 번만 한다 (numfmt.round_half_up).
표준 라이브러리만 쓴다 (numpy, scipy, statcore 를 import 하지 않는다).
"""

__version__ = "0.1.0"
