"""분석 계획: 연구모형 그래프 + 가설 → 실행할 분석 → 판정 근거 (통계 계산 없음).

- ``build_plan(graph, hypotheses, mapping, settings, *, standard=None, sources=None) -> Plan``
  (순수 함수, 결정적; ``Plan.to_dict()`` 는 정규 JSON 으로 직렬화되고 ``hash`` 를 가진다)
- ``standard_analyses(mapping, sample_columns, settings)``: 기본 분석 (빈도, 신뢰도, 요인분석, Harman,
  기술통계·정규성, 상관)
- ``evaluate(plan, hypotheses, results_by_analysis_id, …)``: 계획의 연결로 interpret 판정
- ``match_runs``, ``verdict_inputs``: 실행 ↔ 분석 대응, 결과 하나의 판정 근거

검정 방법 배정은 ``planner.build``, 근거 위치(locator)와 행 키 규칙은 ``planner.locate``,
계획 문제 코드는 ``planner.common``, 설정은 ``planner.settings`` 문서에 있다.

T-40: ``efa_suggestion`` (문항 제거 제안, planner.efa), 측정 모형 문서와 유효 mapping (planner.measurement),
템플릿 카드 (``template_catalog``, planner.templates).

T-41: 다중 X·Y 그래프를 나눠 계획 (planner.build), 열 변수의 조절변수 종류, 매핑 자동 제안
(``suggest_mapping``, planner.suggest), 측정 모형의 블록별 요인 추출 규칙 (planner.measurement.efa_blocks).
"""

from planner import efa, measurement, suggest, templates
from planner.build import PLAN_FORMAT, Plan, build_plan
from planner.efa import efa_suggestion
from planner.measurement import check_measurement, effective_mapping
from planner.templates import template_catalog
from planner.common import ISSUE_CODES
from planner.evaluate import NO_MATCHING_RUN, NOT_PLANNED, evaluate, identity, judge_link, match_runs, verdict_inputs
from planner.locate import READERS, address_matches, read_evidence, row_matches
from planner.settings import DEFAULTS, PlanSettingsError, normalize_settings
from planner.standard import standard_analyses
from planner.suggest import suggest_mapping

__version__ = "0.1.0"

__all__ = [
    "DEFAULTS",
    "ISSUE_CODES",
    "NOT_PLANNED",
    "NO_MATCHING_RUN",
    "PLAN_FORMAT",
    "READERS",
    "Plan",
    "PlanSettingsError",
    "address_matches",
    "build_plan",
    "check_measurement",
    "efa",
    "efa_suggestion",
    "effective_mapping",
    "measurement",
    "template_catalog",
    "templates",
    "evaluate",
    "identity",
    "judge_link",
    "match_runs",
    "normalize_settings",
    "read_evidence",
    "row_matches",
    "standard_analyses",
    "suggest",
    "suggest_mapping",
    "verdict_inputs",
]
