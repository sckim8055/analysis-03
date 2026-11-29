"""가설 판정과 한국어 APA 식 해석 문장 (통계 계산 없음).

- ``interpret.verdict``: 가설 판정 규칙 (순수 함수; 데이터클래스 입력, 데이터클래스 출력).
- ``interpret.evidence``: statcore 결과 형식 v1 dict 에서 판정에 쓸 셀을 읽는다 (읽기만 함).
- ``interpret.display``: 표시 일관성 규칙 (p 와 유의수준, 0 에 가까운 신뢰구간 한계).
- ``interpret.templates``: 모든 문장 틀 (한곳에서 검토·수정).
- ``interpret.sentences``: 분석별 문단 생성기.
- ``interpret.paragraph``: Paragraph (본문, 기울임 범위, 근거 셀 주소).

판정은 언제나 결과 셀의 정확한 값으로 한다 (반올림·표시된 값으로 하지 않음).
문장의 모든 수는 결과 셀(또는 결과 options, 사용자 설정)에서 reporting.numfmt 로 표시한 것이다.
"""

__version__ = "0.1.0"
