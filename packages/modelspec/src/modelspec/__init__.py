"""연구모형 그래프 → PROCESS 모형 대응, 역할 지정, 가설 목록 (통계 계산 없음).

- ``graph``: Node / PathEdge / ModerationEdge / Graph, 정규 JSON·해시, 구조 검사 ``validate``, ``template_graph``
- ``canonical``: ``statcore.process.models`` 의 식 표에서 이끌어 낸 모형별 표준 그래프
- ``matching``: ``match``, ``expand_multi_x``, ``expand_multi_y``
- ``hypotheses``: ``hypotheses``, ``edit``, ``merge``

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
from modelspec.hypotheses import HypothesisItem, HypothesisList, edit, hypotheses, merge
from modelspec.matching import MatchResult, expand_multi_x, expand_multi_y, match

__version__ = "0.1.0"

__all__ = [
    "CanonicalModel",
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
