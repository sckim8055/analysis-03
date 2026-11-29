"""T-35 직렬화: 그래프·대응 결과 왕복, 정규 JSON, 정규 해시 고정."""

from __future__ import annotations

import json
from dataclasses import replace

from modelspec import (
    Graph,
    MatchResult,
    Node,
    canonical_hash,
    canonical_json,
    canonical_models,
    expand_multi_x,
    match,
    template_graph,
)

TEMPLATE_1_JSON = (
    '{"decisions":[],"moderations":[{"co_moderator":null,"moderator":"w","source":"x","target":"y"}],'
    '"nodes":[{"id":"x","label":"X","role":"X","variable":"<X>"},{"id":"w","label":"W","role":"W","variable":"<W>"},'
    '{"id":"y","label":"Y","role":"Y","variable":"<Y>"}],"options":{"cov_scope":"all"},'
    '"paths":[{"source":"x","target":"y"}]}'
)
HASH_92 = "969919a51f520fc51ad78f3ec9b91f015061f06c53a22ea4510f6c365014a089"
HASH_3_COV = "8b3fd5d17ad53225246513a533ca41162192760bfd7ca789a0de071bfe9e8d12"


def test_canonical_json_pinned():
    assert canonical_json(template_graph(1)) == TEMPLATE_1_JSON


def test_canonical_hash_pinned():
    assert canonical_hash(template_graph(92)) == HASH_92
    g = template_graph(3)
    g = replace(g, nodes=g.nodes + (Node("c", "COV", "나이", "연령"),))
    assert canonical_hash(g) == HASH_3_COV  # 한글은 UTF-8 그대로


def test_hash_independent_of_edge_order():
    for c in canonical_models():
        g = template_graph(c.model, c.n_mediators)
        rev = replace(g, paths=tuple(reversed(g.paths)), moderations=tuple(reversed(g.moderations)))
        assert canonical_hash(rev) == canonical_hash(g)
        assert canonical_json(rev) == canonical_json(g)


def test_hash_depends_on_node_order_and_content():
    g = template_graph(4, 2)
    swapped = replace(g, nodes=(g.nodes[0], g.nodes[2], g.nodes[1]) + g.nodes[3:])
    assert canonical_hash(swapped) != canonical_hash(g)  # 병렬 매개변수 순서(m 인자)가 달라진다
    relabeled = replace(g, nodes=(replace(g.nodes[0], label="효능감"),) + g.nodes[1:])
    assert canonical_hash(relabeled) != canonical_hash(g)


def test_graph_roundtrip_all_templates():
    for c in canonical_models():
        g = template_graph(c.model, c.n_mediators)
        d = json.loads(canonical_json(g))
        g2 = Graph.from_dict(d)
        assert canonical_json(g2) == canonical_json(g)
        assert match(g2).to_dict() == match(g).to_dict()


def test_decisions_roundtrip():
    g = template_graph(4)
    g = replace(g, nodes=g.nodes + (Node("x2", "X", "<X2>"),), paths=g.paths + (replace(g.paths[0], source="x2"),))
    out = expand_multi_x(g)
    d = json.loads(canonical_json(out[1]))
    assert d["decisions"] == [{"focal": "x2", "others": ["x"], "others_as": "cov", "type": "multi_x"}]
    assert canonical_json(Graph.from_dict(d)) == canonical_json(out[1])


def test_match_result_roundtrip():
    for g in (template_graph(92), template_graph(4, 3)):
        r = match(g)
        d = json.loads(canonical_json(r))
        assert MatchResult.from_dict(d).to_dict() == r.to_dict()
    g = template_graph(5)
    nm = match(replace(g, paths=g.paths[1:]))
    assert nm.status == "no_match"
    d = json.loads(canonical_json(nm))
    assert MatchResult.from_dict(d).to_dict() == nm.to_dict()
