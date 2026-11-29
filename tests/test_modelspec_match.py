"""T-35 모형 대응: 표준 그래프 왕복, 간선 하나 빼기/더하기, 검사 코드, 다중 X/Y, 회귀."""

from __future__ import annotations

from dataclasses import replace

import pytest
from modelspec import (
    Graph,
    ModerationEdge,
    Node,
    PathEdge,
    canonical,
    canonical_models,
    expand_multi_x,
    expand_multi_y,
    load_graph,
    match,
    template_graph,
    validate,
)

CANON = canonical_models()
IDS = [f"m{c.model}k{c.n_mediators}" for c in CANON]


def _codes(result) -> list[str]:
    return [e["code"] for e in result.errors]


def _expected_args(c, cov=()):
    return {
        "model": c.model,
        "y": "<Y>",
        "x": "<X>",
        "m": [f"<{m}>" for m in c.mediators],
        "w": "<W>" if "W" in c.roles else None,
        "z": "<Z>" if "Z" in c.roles else None,
        "cov": list(cov),
    }


# ---------------------------------------------------------------------------
# 왕복
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("c", CANON, ids=IDS)
def test_roundtrip_exact(c):
    g = template_graph(c.model, c.n_mediators)
    r = match(g)
    assert r.status == "matched"
    assert (r.model, r.n_mediators) == (c.model, c.n_mediators)
    assert r.arguments == _expected_args(c)
    assert r.assignment == {role: role.lower() for role in c.roles}
    assert r.options == {"cov_scope": "all"}
    # 공변량을 더해도 같은 모형, cov 인자에 그린 순서대로
    g2 = replace(g, nodes=g.nodes + (Node("c1", "COV", "<C1>"), Node("c2", "COV", "<C2>")))
    r2 = match(g2)
    assert r2.status == "matched" and r2.model == c.model
    assert r2.arguments == _expected_args(c, cov=("<C1>", "<C2>"))


def test_no_canonical_graph_is_ambiguous():
    # 표준 그래프끼리 같은 것이 없고, 각 표준 그래프에 정확히 맞는 대응은 하나뿐
    seen = {}
    for c in CANON:
        key = (frozenset(c.roles), c.path_set(), c.moderation_set())
        assert key not in seen, (c.model, seen.get(key))
        seen[key] = c.model
        r = match(template_graph(c.model, c.n_mediators))
        assert r.status == "matched" and r.matches == ()


def test_parallel_mediators_in_drawn_order():
    nodes = (
        Node("y", "Y", "sat"),
        Node("mb", "M", "b"),
        Node("x", "X", "ef"),
        Node("ma", "M", "a"),
        Node("mc", "M", "c"),
    )
    paths = tuple(PathEdge("x", m) for m in ("ma", "mb", "mc")) + tuple(
        PathEdge(m, "y") for m in ("mc", "ma", "mb")
    ) + (PathEdge("x", "y"),)
    r = match(Graph(nodes, paths))
    assert r.status == "matched" and r.model == 4 and r.n_mediators == 3
    assert r.arguments["m"] == ["b", "a", "c"]  # 노드를 그린 순서


def test_serial_order_from_drawn_edge():
    # M 노드를 m_late, m_early 순으로 그렸지만 경로는 m_early → m_late
    nodes = (Node("x", "X", "vx"), Node("ml", "M", "late"), Node("me", "M", "early"), Node("y", "Y", "vy"))
    paths = (
        PathEdge("x", "ml"),
        PathEdge("x", "me"),
        PathEdge("me", "ml"),
        PathEdge("x", "y"),
        PathEdge("ml", "y"),
        PathEdge("me", "y"),
    )
    r = match(Graph(nodes, paths))
    assert r.status == "matched" and r.model == 6
    assert r.arguments["m"] == ["early", "late"]
    assert r.assignment == {"X": "x", "Y": "y", "M1": "me", "M2": "ml"}
    # 모형 83: W 는 첫 매개변수로 가는 경로를 조절
    g = Graph(nodes + (Node("w", "W", "vw"),), paths, (ModerationEdge("w", "x", "me"),))
    r = match(g)
    assert r.status == "matched" and r.model == 83 and r.arguments["m"] == ["early", "late"]
    # 같은 조절을 둘째 매개변수 쪽에 그리면 지원 모형이 없음
    g = Graph(nodes + (Node("w", "W", "vw"),), paths, (ModerationEdge("w", "x", "ml"),))
    r = match(g)
    assert r.status == "no_match"
    # 가장 가까운 것은 모형 6 (W 의 조절 간선 하나가 extra, W 는 쓰이지 않는 노드)
    best = r.candidates[0]
    assert (best["model"], best["distance"], best["extra_nodes"]) == (6, 1, ["w"])
    assert [e["text"] for e in best["extra"]] == ["vw → (vx → late)"]
    c83 = next(x for x in r.candidates if x["model"] == 83)
    assert c83["distance"] == 2
    assert [e["text"] for e in c83["missing"]] == ["vw → (vx → early)"]
    assert [e["text"] for e in c83["extra"]] == ["vw → (vx → late)"]


# ---------------------------------------------------------------------------
# 간선 하나 빼기 / 더하기
# ---------------------------------------------------------------------------


def _edge_descr(g: Graph, edge) -> dict:
    disp = lambda i: g.node(i).display()
    if isinstance(edge, PathEdge):
        return {
            "kind": "path",
            "source": edge.source,
            "target": edge.target,
            "text": f"{disp(edge.source)} → {disp(edge.target)}",
        }
    ms = sorted(edge.moderators(), key=lambda i: (g.node(i).role, i))
    return {
        "kind": "moderation",
        "moderators": ms,
        "source": edge.source,
        "target": edge.target,
        "text": " × ".join(disp(m) for m in ms) + f" → ({disp(edge.source)} → {disp(edge.target)})",
    }


def _is_exact(result, g: Graph) -> bool:
    """matched 결과의 모형 표준 그래프를 역할 지정으로 옮기면 그린 그래프와 같은지 (독립 확인)."""
    c = canonical(result.model, result.n_mediators)
    a = result.assignment
    paths = {(a[s], a[t]) for s, t in c.paths}
    mods = {(frozenset(a[w] for w in m.moderators), a[m.source], a[m.target]) for m in c.moderations}
    return paths == {(p.source, p.target) for p in g.paths} and mods == {
        (m.moderators(), m.source, m.target) for m in g.moderations
    }


def _check_neighbor(c, g_new: Graph, edge, kind: str, allowed_errors: set[str]):
    r = match(g_new)
    if r.status == "error":
        assert set(_codes(r)) <= allowed_errors, (c.model, edge, _codes(r))
        return "error"
    if r.status == "matched":
        assert (r.model, r.n_mediators) != (c.model, c.n_mediators)
        assert _is_exact(r, g_new)
        return "matched"
    assert r.status == "no_match", r.status
    d = _edge_descr(g_new, edge)
    own = [x for x in r.candidates if (x["model"], x["n_mediators"]) == (c.model, c.n_mediators)]
    assert len(own) == 1, (c.model, edge)
    own = own[0]
    assert own["distance"] == 1
    assert r.candidates[0]["distance"] == 1
    if kind == "delete":
        assert own["missing"] == [d] and own["extra"] == []
    else:
        assert own["missing"] == [] and own["extra"] == [d]
    return "no_match"


@pytest.mark.parametrize("c", CANON, ids=IDS)
def test_single_edge_deletion(c):
    g = template_graph(c.model, c.n_mediators)
    tally = {}
    for i, p in enumerate(g.paths):
        g2 = replace(g, paths=g.paths[:i] + g.paths[i + 1 :])
        moderated = any((m.source, m.target) == (p.source, p.target) for m in g.moderations)
        allowed = {"moderator_target_missing"} if moderated else set()
        # 그 경로가 노드의 유일한 간선이면 고립 노드
        others = [q for q in g2.paths if p.source in (q.source, q.target)]
        if not others:
            allowed.add("isolated_node")
        out = _check_neighbor(c, g2, p, "delete", allowed)
        tally[out] = tally.get(out, 0) + 1
    for i, m in enumerate(g.moderations):
        g2 = replace(g, moderations=g.moderations[:i] + g.moderations[i + 1 :])
        still = any(m.moderator in mm.moderators() for mm in g2.moderations)
        allowed = set() if still else {"isolated_node"}
        _check_neighbor(c, g2, m, "delete", allowed)


PATH_ADD_ERRORS = {"cycle", "path_into_x", "path_out_of_y", "moderator_causal_path", "path_into_moderator"}


@pytest.mark.parametrize("c", CANON, ids=IDS)
def test_single_edge_addition(c):
    g = template_graph(c.model, c.n_mediators)
    have = {(p.source, p.target) for p in g.paths}
    ids = [n.id for n in g.nodes]
    outcomes = {}
    for a in ids:
        for b in ids:
            if a == b or (a, b) in have:
                continue
            e = PathEdge(a, b)
            out = _check_neighbor(c, replace(g, paths=g.paths + (e,)), e, "add", PATH_ADD_ERRORS)
            outcomes[out] = outcomes.get(out, 0) + 1
    mods = {(m.moderators(), m.source, m.target) for m in g.moderations}
    moderators = [n.id for n in g.nodes if n.role in ("W", "Z")]
    combos = [(w, None) for w in moderators]
    if len(moderators) == 2:
        combos.append(tuple(moderators))
    for s, t in sorted(have):
        for w, z in combos:
            e = ModerationEdge(w, s, t, z)
            if (e.moderators(), s, t) in mods:
                continue
            out = _check_neighbor(c, replace(g, moderations=g.moderations + (e,)), e, "add", set())
            outcomes[out] = outcomes.get(out, 0) + 1
    assert sum(outcomes.values()) > 0


def test_known_neighbors():
    # 모형 4(2) + M1→M2 = 모형 6, 모형 5 + W→(X→M) = 모형 8, 모형 7 + W→(M→Y) = 모형 58
    g = template_graph(4, 2)
    r = match(replace(g, paths=g.paths + (PathEdge("m1", "m2"),)))
    assert (r.status, r.model) == ("matched", 6)
    g = template_graph(5)
    r = match(replace(g, moderations=g.moderations + (ModerationEdge("w", "x", "m1"),)))
    assert (r.status, r.model) == ("matched", 8)
    g = template_graph(7)
    r = match(replace(g, moderations=g.moderations + (ModerationEdge("w", "m1", "y"),)))
    assert (r.status, r.model) == ("matched", 58)
    g = template_graph(2)
    r = match(replace(g, moderations=g.moderations + (ModerationEdge("w", "x", "y", "z"),)))
    assert (r.status, r.model) == ("matched", 3)


def test_no_match_never_picks_model():
    # X→M→Y 만 (X→Y 없음): PROCESS 모형 4 는 직접효과를 늘 포함하므로 정확한 대응 없음
    g = Graph(
        (Node("x", "X", "a"), Node("m", "M", "b"), Node("y", "Y", "c")),
        (PathEdge("x", "m"), PathEdge("m", "y")),
    )
    r = match(g)
    assert r.status == "no_match" and r.model is None and r.arguments is None
    best = r.candidates[0]
    assert (best["model"], best["n_mediators"], best["distance"]) == (4, 1, 1)
    assert best["missing"] == [{"kind": "path", "source": "x", "target": "y", "text": "a → c"}]
    assert best["extra"] == []
    assert len(r.candidates) <= 5 or all(x["distance"] == 1 for x in r.candidates)


def test_missing_node_candidate():
    # 모형 5 에서 W 를 빼면 X→M→Y + X→Y = 모형 4 (정확), W 자리표시 후보는 나오지 않는다
    g = Graph(
        (Node("x", "X", "a"), Node("m", "M", "b"), Node("y", "Y", "c"), Node("w", "W", "d")),
        (PathEdge("x", "m"), PathEdge("m", "y")),
        (ModerationEdge("w", "m", "y"),),
    )
    r = match(g)
    assert r.status == "no_match"
    c14 = next(x for x in r.candidates if x["model"] == 14)
    assert c14["missing"] == [{"kind": "path", "source": "x", "target": "y", "text": "a → c"}]
    # 모형 1 후보: M 쪽 간선이 모두 extra, W 는 조절해야 할 X→Y 가 없어 missing
    g = Graph(
        (Node("x", "X", "a"), Node("m", "M", "b"), Node("y", "Y", "c")),
        (PathEdge("x", "m"), PathEdge("m", "y"), PathEdge("x", "y")),
        (),
    )
    assert match(g).model == 4


# ---------------------------------------------------------------------------
# 회귀
# ---------------------------------------------------------------------------


def test_regression_status():
    g = Graph(
        (Node("x1", "X", "a"), Node("x2", "X", "b"), Node("y", "Y", "c"), Node("k", "COV", "age")),
        (PathEdge("x1", "y"), PathEdge("x2", "y")),
    )
    r = match(g)
    assert r.status == "regression"
    assert r.predictors == ("a", "b", "age")
    assert r.model is None


# ---------------------------------------------------------------------------
# 다중 X / Y
# ---------------------------------------------------------------------------


def _multi_x_graph():
    nodes = (
        Node("x1", "X", "a"),
        Node("x2", "X", "b"),
        Node("m", "M", "med"),
        Node("y", "Y", "out"),
        Node("k", "COV", "age"),
    )
    paths = (
        PathEdge("x1", "m"),
        PathEdge("x2", "m"),
        PathEdge("x1", "y"),
        PathEdge("x2", "y"),
        PathEdge("m", "y"),
    )
    return Graph(nodes, paths)


def test_multi_x_error_and_expand():
    g = _multi_x_graph()
    r = match(g)
    assert r.status == "error" and _codes(r) == ["multiple_x"]
    out = expand_multi_x(g)
    assert len(out) == 2
    r1, r2 = (match(x) for x in out)
    assert r1.status == r2.status == "matched" and r1.model == r2.model == 4
    assert r1.arguments == {"model": 4, "y": "out", "x": "a", "m": ["med"], "w": None, "z": None, "cov": ["b", "age"]}
    assert r2.arguments["x"] == "b" and r2.arguments["cov"] == ["a", "age"]
    assert r1.decisions == ({"type": "multi_x", "focal": "x1", "others": ["x2"], "others_as": "cov"},)
    dropped = expand_multi_x(g, others_as_cov=False)
    r3 = match(dropped[0])
    assert r3.arguments["cov"] == ["age"]
    assert r3.decisions[0]["others_as"] == "dropped"
    assert [n.id for n in dropped[0].nodes] == ["x1", "m", "y", "k"]
    # X 하나면 그대로
    single = expand_multi_x(template_graph(4))
    assert single == [template_graph(4)]


def test_multi_y_expand():
    nodes = (Node("x", "X", "a"), Node("y1", "Y", "o1"), Node("y2", "Y", "o2"), Node("w", "W", "mod"))
    g = Graph(
        nodes,
        (PathEdge("x", "y1"), PathEdge("x", "y2")),
        (ModerationEdge("w", "x", "y1"), ModerationEdge("w", "x", "y2")),
    )
    r = match(g)
    assert r.status == "error" and "multiple_y" in _codes(r)
    out = expand_multi_y(g)
    rs = [match(x) for x in out]
    assert [(x.status, x.model, x.arguments["y"]) for x in rs] == [("matched", 1, "o1"), ("matched", 1, "o2")]
    assert rs[1].decisions == ({"type": "multi_y", "focal": "y2", "others": ["y1"], "others_as": "dropped"},)


def test_multi_x_and_y_decisions_chain():
    g = _multi_x_graph()
    g = replace(g, nodes=g.nodes + (Node("y2", "Y", "out2"),), paths=g.paths + (PathEdge("m", "y2"),))
    graphs = [gy for gx in expand_multi_x(g) for gy in expand_multi_y(gx)]
    assert len(graphs) == 4
    assert [d["type"] for d in graphs[0].decisions] == ["multi_x", "multi_y"]


# ---------------------------------------------------------------------------
# 검사 코드
# ---------------------------------------------------------------------------


def _base():
    return template_graph(7)  # x, m1, w, y


def _with(**kw):
    return replace(_base(), **kw)


def _n(*extra):
    return _base().nodes + tuple(extra)


CASES = {
    "duplicate_node_id": _with(nodes=_n(Node("x", "COV", "other"))),
    "invalid_role": _with(nodes=_n(Node("q", "V", "q"))),
    "missing_variable": _with(nodes=_n(Node("q", "COV", ""))),
    "duplicate_variable": _with(nodes=_n(Node("q", "COV", "<X>"))),
    "unknown_node": _with(paths=_base().paths + (PathEdge("x", "nope"),)),
    "self_loop": _with(paths=_base().paths + (PathEdge("m1", "m1"),)),
    "duplicate_edge": _with(paths=_base().paths + (PathEdge("x", "y"),)),
    "no_y": Graph((Node("x", "X", "a"), Node("m", "M", "b")), (PathEdge("x", "m"),)),
    "multiple_y": _with(nodes=_n(Node("y2", "Y", "o2")), paths=_base().paths + (PathEdge("x", "y2"),)),
    "no_x": Graph((Node("m", "M", "b"), Node("y", "Y", "c")), (PathEdge("m", "y"),)),
    "multiple_w": _with(
        nodes=_n(Node("w2", "W", "w2")), moderations=_base().moderations + (ModerationEdge("w2", "x", "y"),)
    ),
    "multiple_z": Graph(
        (Node("x", "X", "a"), Node("y", "Y", "b"), Node("z1", "Z", "c"), Node("z2", "Z", "d")),
        (PathEdge("x", "y"),),
        (ModerationEdge("z1", "x", "y"), ModerationEdge("z2", "x", "y")),
    ),
    "cycle": Graph(
        (Node("x", "X", "a"), Node("m1", "M", "b"), Node("m2", "M", "c"), Node("y", "Y", "d")),
        (PathEdge("x", "m1"), PathEdge("m1", "m2"), PathEdge("m2", "m1"), PathEdge("m2", "y")),
    ),
    "path_into_x": _with(paths=_base().paths + (PathEdge("m1", "x"),)),
    "path_out_of_y": _with(paths=_base().paths + (PathEdge("y", "m1"),)),
    "moderator_causal_path": _with(paths=_base().paths + (PathEdge("w", "y"),)),
    "path_into_moderator": _with(paths=_base().paths + (PathEdge("x", "w"),)),
    "covariate_edge": _with(nodes=_n(Node("k", "COV", "age")), paths=_base().paths + (PathEdge("k", "y"),)),
    "invalid_moderator_role": _with(moderations=_base().moderations + (ModerationEdge("m1", "x", "y"),)),
    "invalid_moderation": _with(moderations=(ModerationEdge("w", "x", "m1", "w"),)),
    "moderator_target_missing": _with(moderations=(ModerationEdge("w", "m1", "x"),)),
    "duplicate_moderation": _with(moderations=_base().moderations * 2),
    "isolated_node": _with(nodes=_n(Node("q", "M", "lonely"))),
    "too_many_mediators": replace(
        template_graph(4, 10),
        nodes=template_graph(4, 10).nodes + (Node("m11", "M", "<M11>"),),
        paths=template_graph(4, 10).paths + (PathEdge("x", "m11"), PathEdge("m11", "y")),
    ),
    "invalid_option": _with(options={"cov_scope": "y_only"}),
}


@pytest.mark.parametrize("code", sorted(CASES))
def test_validation_codes(code):
    g = CASES[code]
    codes = [e["code"] for e in validate(g)]
    assert code in codes, codes
    r = match(g)
    assert r.status == "error" and code in _codes(r)
    assert r.model is None and r.arguments is None


def test_validation_codes_are_targeted():
    # 각 사례는 (부수 효과를 빼면) 그 코드만 낸다 — 엉뚱한 코드가 섞이지 않는지
    side = {
        "no_y": set(),
        "duplicate_node_id": set(),
        "invalid_role": {"isolated_node"},
        "cycle": set(),
        "path_into_x": {"cycle"},  # m1 → x 는 x → m1 과 순환
        "path_out_of_y": {"cycle"},
    }
    for code, g in CASES.items():
        codes = {e["code"] for e in validate(g)}
        assert codes - {code} <= side.get(code, set()), (code, codes)


def test_valid_templates_have_no_errors():
    for c in CANON:
        assert validate(template_graph(c.model, c.n_mediators)) == []


def test_load_graph_malformed():
    g, errs = load_graph({"nodes": [{"id": "x", "role": "X"}]})
    assert g is None and errs[0]["code"] == "malformed"
    g, errs = load_graph("not a dict")
    assert g is None and errs[0]["code"] == "malformed"
    g, errs = load_graph({"nodes": [], "extra": 1})
    assert g is None and errs[0]["code"] == "malformed"
    g, errs = load_graph(template_graph(5).to_dict())
    assert errs == [] and g.to_dict() == template_graph(5).to_dict()
