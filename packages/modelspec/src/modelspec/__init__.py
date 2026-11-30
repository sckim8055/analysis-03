"""연구모형 그래프 → PROCESS 모형 대응, 역할 지정, 가설 목록 (통계 계산 없음).

- ``graph``: Node / PathEdge / ModerationEdge / Graph, 정규 JSON·해시, 구조 검사 ``validate``, ``template_graph``
- ``canonical``: ``statcore.process.models`` 의 식 표에서 이끌어 낸 모형별 표준 그래프
- ``matching``: ``match``, ``expand_multi_x``, ``expand_multi_y``
- ``hypotheses``: ``hypotheses``, ``edit``, ``merge``; T-41 표시 순서·번호 ``default_order``, ``resolve_order``,
  ``merge_order``, ``check_order``, ``display_numbers``
- ``expansion`` (T-41): ``expand`` — X 여럿·Y 여럿 그래프를 X 하나·Y 하나 그래프로 나누고 대응을 본다

statcore(모형 표)만 쓴다.
"""

from modelspec.canonical import (
    CanonicalModel,
    canonical,
    canonical_models,
    structure_table,
)
from modelspec.graph import (
    Graph,
    GraphFormatError,
    ModerationEdge,
    Node,
    PathEdge,
    canonical_hash,
    canonical_json,
    load_graph,
    template_graph,
    validate,
)
from modelspec.expansion import Expansion, all_supported, expand, is_multi, others_as_cov_option
from modelspec.hypotheses import (
    HypothesisItem,
    HypothesisList,
    OrderError,
    check_order,
    default_order,
    display_numbers,
    edit,
    hypotheses,
    merge,
    merge_order,
    resolve_order,
)
from modelspec.matching import MatchResult, expand_multi_x, expand_multi_y, match

__version__ = "0.1.0"

__all__ = [
    "CanonicalModel",
    "Expansion",
    "OrderError",
    "all_supported",
    "check_order",
    "default_order",
    "display_numbers",
    "expand",
    "is_multi",
    "merge_order",
    "others_as_cov_option",
    "resolve_order",
    "Graph",
    "GraphFormatError",
    "HypothesisItem",
    "HypothesisList",
    "MatchResult",
    "ModerationEdge",
    "Node",
    "PathEdge",
    "canonical",
    "canonical_hash",
    "canonical_json",
    "canonical_models",
    "edit",
    "expand_multi_x",
    "expand_multi_y",
    "hypotheses",
    "load_graph",
    "match",
    "merge",
    "structure_table",
    "template_graph",
    "validate",
]
