"""X 가 여럿이거나 Y 가 여럿인 그래프 → X 하나·Y 하나짜리 그래프들 (T-41; 통계 계산 없음).

``expand(graph, others_as_cov=None) -> list[Expansion]``
- 매개·조절변수(M, W, Z)가 있고 X 가 여럿이면 ``expand_multi_x`` 로 X 마다 나눈다 (나머지 X 는
  ``others_as_cov`` 이면 공변량, 아니면 빠짐). 매개·조절변수가 없는 X… → Y 그래프는 X 를 나누지 않는다
  (X 들을 한 회귀식에 넣는 위계적 회귀 — ``match`` 의 ``regression``).
- 그다음 Y 가 여럿이면 ``expand_multi_y`` 로 Y 마다 나눈다 (나머지 Y 와 그리로 가는 간선은 빠짐).
- 순서: X 순서 (그린 순서) 가 바깥, Y 순서가 안쪽. X 하나·Y 하나 그래프는 자기 자신 하나.
- ``others_as_cov`` 를 주지 않으면 그래프 옵션 ``options["others_as_cov"]`` (없으면 True).

``Expansion``: ``x`` (초점 X 노드 id; X 를 나누지 않은 회귀 그래프에서 X 가 여럿이면 None), ``y`` (초점 Y 노드
id), ``graph`` (나눈 그래프), ``match`` (그 그래프의 ``match`` 결과). ``supported`` 는 대응 상태가 matched 또는
regression 인지 (모형 문서·가설·계획이 받아들이는 조건).
"""

from __future__ import annotations

from dataclasses import dataclass

from modelspec.graph import Graph
from modelspec.matching import MatchResult, expand_multi_x, expand_multi_y, match

SUPPORTED_STATUSES = ("matched", "regression")


@dataclass(frozen=True)
class Expansion:
    x: str | None
    y: str | None
    graph: Graph
    match: MatchResult

    @property
    def supported(self) -> bool:
        return self.match.status in SUPPORTED_STATUSES

    def ref(self) -> dict:
        return {"x": self.x, "y": self.y}

    def summary(self) -> dict:
        m = self.match
        return {"x": self.x, "y": self.y, "status": m.status, "model": m.model, "n_mediators": m.n_mediators,
                "supported": self.supported}

    def to_dict(self) -> dict:
        return {"x": self.x, "y": self.y, "graph": self.graph.to_dict(), "match": self.match.to_dict(),
                "supported": self.supported}


def others_as_cov_option(graph: Graph) -> bool:
    v = graph.options.get("others_as_cov", True)
    return v if isinstance(v, bool) else True


def is_multi(graph: Graph) -> bool:
    """X 를 나눌 그래프(매개·조절변수가 있고 X 가 여럿)이거나 Y 가 여럿인가."""
    return len(expand(graph)) > 1


def _has_structure(graph: Graph) -> bool:
    return any(n.role in ("M", "W", "Z") for n in graph.nodes)


def expand(graph: Graph, others_as_cov: bool | None = None) -> list[Expansion]:
    """모듈 문서 참조. 결정은 나눈 그래프의 ``decisions`` 에 남는다."""
    oac = others_as_cov_option(graph) if others_as_cov is None else others_as_cov
    xs = graph.by_role("X")
    graphs = expand_multi_x(graph, oac) if _has_structure(graph) and len(xs) > 1 else [graph]
    out: list[Expansion] = []
    for g in graphs:
        subs = expand_multi_y(g) if len(g.by_role("Y")) > 1 else [g]
        for h in subs:
            hx, hy = h.by_role("X"), h.by_role("Y")
            out.append(Expansion(hx[0].id if len(hx) == 1 else None, hy[0].id if len(hy) == 1 else None,
                                 h, match(h)))
    return out


def all_supported(expansions: list[Expansion]) -> bool:
    return bool(expansions) and all(e.supported for e in expansions)


__all__ = ["Expansion", "SUPPORTED_STATUSES", "all_supported", "expand", "is_multi", "others_as_cov_option"]
