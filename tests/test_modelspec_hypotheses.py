"""T-35 가설 목록: 모형 4(병렬 2), 6, 7, 14, 59 고정, 하위요인 자식, 편집·병합."""

from __future__ import annotations

from dataclasses import replace

from modelspec import (
    HypothesisList,
    ModerationEdge,
    Node,
    PathEdge,
    edit,
    hypotheses,
    match,
    merge,
    template_graph,
)
from modelspec.graph import Graph
from modelspec.hypotheses import default_text

LAB = {
    "x": ("자기효능감", "se"),
    "m1": ("학습몰입", "flow"),
    "m2": ("성취동기", "motiv"),
    "w": ("교사지지", "support"),
    "z": ("또래지지", "peer"),
    "y": ("학업성취", "ach"),
}


def _graph(model: int, k: int | None = None) -> Graph:
    g = template_graph(model, k)
    return replace(g, nodes=tuple(replace(n, label=LAB[n.id][0], variable=LAB[n.id][1]) for n in g.nodes))


def _hyp(g: Graph, **kw) -> HypothesisList:
    return hypotheses(g, match(g), **kw)


def _compact(h: HypothesisList):
    return [(it.id, it.key, it.kind, it.text, it.analysis["read"]) for it in h.items]


COEF = lambda eq, term: [{"output": "coefficient", "equation": eq, "term": term}]
IND = lambda key: [{"output": "indirect", "path": key}]
INT = lambda eq, term: [{"output": "interaction", "equation": eq, "term": term}]

COMMON_1M = [
    ("H1", "direct:x>y", "direct", "자기효능감은 학업성취에 영향을 미칠 것이다.", COEF("Y", "X")),
    ("H2", "direct:x>m1", "direct", "자기효능감은 학습몰입에 영향을 미칠 것이다.", COEF("M1", "X")),
    ("H3", "direct:m1>y", "direct", "학습몰입은 학업성취에 영향을 미칠 것이다.", COEF("Y", "M1")),
    (
        "H4",
        "mediation:x>m1>y",
        "mediation",
        "자기효능감과 학업성취의 관계에서 학습몰입은 매개역할을 할 것이다.",
        IND("ind1"),
    ),
]
MODMED_TEXT = "교사지지는 자기효능감이 학습몰입을 거쳐 학업성취에 미치는 간접효과를 조절할 것이다."

PINNED = {
    (4, 2): [
        ("H1", "direct:x>y", "direct", "자기효능감은 학업성취에 영향을 미칠 것이다.", COEF("Y", "X")),
        ("H2", "direct:x>m1", "direct", "자기효능감은 학습몰입에 영향을 미칠 것이다.", COEF("M1", "X")),
        ("H3", "direct:x>m2", "direct", "자기효능감은 성취동기에 영향을 미칠 것이다.", COEF("M2", "X")),
        ("H4", "direct:m1>y", "direct", "학습몰입은 학업성취에 영향을 미칠 것이다.", COEF("Y", "M1")),
        ("H5", "direct:m2>y", "direct", "성취동기는 학업성취에 영향을 미칠 것이다.", COEF("Y", "M2")),
        (
            "H6",
            "mediation:x>m1>y",
            "mediation",
            "자기효능감과 학업성취의 관계에서 학습몰입은 매개역할을 할 것이다.",
            IND("ind1"),
        ),
        (
            "H7",
            "mediation:x>m2>y",
            "mediation",
            "자기효능감과 학업성취의 관계에서 성취동기는 매개역할을 할 것이다.",
            IND("ind2"),
        ),
    ],
    (6, 2): [
        ("H1", "direct:x>y", "direct", "자기효능감은 학업성취에 영향을 미칠 것이다.", COEF("Y", "X")),
        ("H2", "direct:x>m1", "direct", "자기효능감은 학습몰입에 영향을 미칠 것이다.", COEF("M1", "X")),
        ("H3", "direct:x>m2", "direct", "자기효능감은 성취동기에 영향을 미칠 것이다.", COEF("M2", "X")),
        ("H4", "direct:m1>y", "direct", "학습몰입은 학업성취에 영향을 미칠 것이다.", COEF("Y", "M1")),
        ("H5", "direct:m2>y", "direct", "성취동기는 학업성취에 영향을 미칠 것이다.", COEF("Y", "M2")),
        ("H6", "direct:m1>m2", "direct", "학습몰입은 성취동기에 영향을 미칠 것이다.", COEF("M2", "M1")),
        (
            "H7",
            "mediation:x>m1>y",
            "mediation",
            "자기효능감과 학업성취의 관계에서 학습몰입은 매개역할을 할 것이다.",
            IND("ind1"),
        ),
        (
            "H8",
            "mediation:x>m2>y",
            "mediation",
            "자기효능감과 학업성취의 관계에서 성취동기는 매개역할을 할 것이다.",
            IND("ind2"),
        ),
        (
            "H9",
            "mediation:x>m1>m2>y",
            "mediation",
            "자기효능감과 학업성취의 관계에서 학습몰입과 성취동기는 순차적으로 매개역할을 할 것이다.",
            IND("ind3"),
        ),
    ],
    (7, 1): COMMON_1M
    + [
        ("H5", "moderation:w|x>m1", "moderation", "교사지지는 자기효능감과 학습몰입의 관계를 조절할 것이다.", INT("M1", "X*W")),
        (
            "H6",
            "moderated_mediation:w|x>m1>y",
            "moderated_mediation",
            MODMED_TEXT,
            [{"output": "index_modmed", "path": "ind1"}],
        ),
    ],
    (14, 1): COMMON_1M
    + [
        ("H5", "moderation:w|m1>y", "moderation", "교사지지는 학습몰입과 학업성취의 관계를 조절할 것이다.", INT("Y", "M1*W")),
        (
            "H6",
            "moderated_mediation:w|x>m1>y",
            "moderated_mediation",
            MODMED_TEXT,
            [{"output": "index_modmed", "path": "ind1"}],
        ),
    ],
    (59, 1): COMMON_1M
    + [
        ("H5", "moderation:w|x>m1", "moderation", "교사지지는 자기효능감과 학습몰입의 관계를 조절할 것이다.", INT("M1", "X*W")),
        ("H6", "moderation:w|x>y", "moderation", "교사지지는 자기효능감과 학업성취의 관계를 조절할 것이다.", INT("Y", "X*W")),
        ("H7", "moderation:w|m1>y", "moderation", "교사지지는 학습몰입과 학업성취의 관계를 조절할 것이다.", INT("Y", "M1*W")),
        (
            "H8",
            "moderated_mediation:w|x>m1>y",
            "moderated_mediation",
            MODMED_TEXT,
            # 모형 59 는 간접효과가 W 에 대해 선형이 아니라 연속형 W 의 지수가 없다 (엔진 LINEAR_INDEX_MODELS)
            [
                {"output": "index_modmed", "path": "ind1", "w_kind": ["dichotomous", "multicategorical"]},
                {"output": "indirect", "path": "ind1", "by": "w"},
            ],
        ),
    ],
}


def test_pinned_lists():
    for (model, k), expected in PINNED.items():
        h = _hyp(_graph(model, k))
        assert h.status == "ok" and h.model == model
        assert _compact(h) == expected, (model, k)
        for it in h.items:
            assert it.expected is None and not it.text_edited and it.children == ()
            assert it.analysis["method"] == "process" and it.analysis["model"] == model


def test_item_details_model7():
    h = _hyp(_graph(7))
    mod = h.find("H5")
    assert mod.nodes == ("w", "x", "m1") and mod.roles == ("W", "X", "M1")
    assert mod.variables == ("support", "se", "flow")
    assert mod.analysis["arguments"] == {
        "model": 7,
        "y": "ach",
        "x": "se",
        "m": ["flow"],
        "w": "support",
        "z": None,
        "cov": [],
    }
    mm = h.find("H6")
    assert mm.roles == ("W", "X", "M1", "Y")


def test_ids_stable_on_regeneration():
    g = _graph(59)
    assert _hyp(g).to_dict() == _hyp(g).to_dict()


def test_model3_three_way_text():
    h = _hyp(_graph(3))
    assert [(i.id, i.kind, i.text) for i in h.items] == [
        ("H1", "direct", "자기효능감은 학업성취에 영향을 미칠 것이다."),
        ("H2", "moderation", "교사지지는 자기효능감과 학업성취의 관계를 조절할 것이다."),
        ("H3", "moderation", "또래지지는 자기효능감과 학업성취의 관계를 조절할 것이다."),
        ("H4", "moderation", "또래지지는 교사지지가 자기효능감과 학업성취의 관계를 조절하는 효과를 조절할 것이다."),
    ]
    assert h.items[3].analysis["read"] == INT("Y", "X*W*Z")
    assert h.items[3].key == "moderation:w+z|x>y"


def test_model83_moderated_mediation_only_on_moderated_paths():
    h = _hyp(_graph(83))
    mm = [i for i in h.items if i.kind == "moderated_mediation"]
    assert [i.key for i in mm] == ["moderated_mediation:w|x>m1>y", "moderated_mediation:w|x>m1>m2>y"]
    assert mm[1].text == (
        "교사지지는 자기효능감이 학습몰입과 성취동기를 순차적으로 거쳐 학업성취에 미치는 간접효과를 조절할 것이다."
    )


def test_regression_hypotheses():
    g = Graph(
        (Node("a", "X", "va", "스트레스"), Node("b", "X", "vb", "소진"), Node("y", "Y", "vy", "이직의도"), Node("c", "COV", "age")),
        (PathEdge("a", "y"), PathEdge("b", "y")),
    )
    h = _hyp(g)
    assert h.status == "ok" and h.model is None
    assert [(i.id, i.text) for i in h.items] == [
        ("H1", "스트레스는 이직의도에 영향을 미칠 것이다."),
        ("H2", "소진은 이직의도에 영향을 미칠 것이다."),
    ]
    assert h.items[1].analysis == {
        "method": "regression",
        "model": None,
        "arguments": {"y": "vy", "predictors": ["va", "vb", "age"]},
        "read": [{"output": "coefficient", "equation": "Y", "term": "vb"}],
    }


def test_not_matched_is_error():
    g = Graph((Node("x", "X", "a"), Node("m", "M", "b"), Node("y", "Y", "c")), (PathEdge("x", "m"), PathEdge("m", "y")))
    h = _hyp(g)
    assert h.status == "error" and h.errors[0]["code"] == "not_matched" and h.items == ()


def test_sub_factors_children():
    g = _graph(4, 1)
    subs = {"se": ["se_a", "se_b"], "ach": ["ach_1", "ach_2", "ach_3"]}
    h = _hyp(g, sub_factors=subs)
    h1 = h.find("H1")  # X → Y: 2 × 3
    assert [(c.id, c.variables) for c in h1.children] == [
        ("H1-1", ("se_a", "ach_1")),
        ("H1-2", ("se_a", "ach_2")),
        ("H1-3", ("se_a", "ach_3")),
        ("H1-4", ("se_b", "ach_1")),
        ("H1-5", ("se_b", "ach_2")),
        ("H1-6", ("se_b", "ach_3")),
    ]
    c = h1.children[4]
    assert c.text == "se_b는 ach_2에 영향을 미칠 것이다."
    assert c.key == "direct:x>y|x=se_b,y=ach_2"
    assert c.analysis["arguments"]["x"] == "se_b" and c.analysis["arguments"]["y"] == "ach_2"
    assert c.analysis["arguments"]["m"] == ["flow"]
    assert c.analysis["read"] == COEF("Y", "X")
    # X → M: X 하위요인만 (2개), M → Y: Y 하위요인만 (3개), 매개: 2 × 3
    assert [len(h.find(i).children) for i in ("H1", "H2", "H3", "H4")] == [6, 2, 3, 6]
    assert h.find("H2-2").variables == ("se_b", "flow")
    # 부모는 원래 변수
    assert h1.variables == ("se", "ach")


def test_sub_factors_regression_substitutes_term():
    g = Graph((Node("a", "X", "va"), Node("y", "Y", "vy")), (PathEdge("a", "y"),))
    h = _hyp(g, sub_factors={"va": ["va1", "va2"]})
    kid = h.find("H1-2")
    assert kid.analysis["arguments"] == {"y": "vy", "predictors": ["va2"]}
    assert kid.analysis["read"] == [{"output": "coefficient", "equation": "Y", "term": "va2"}]


def test_sub_factors_invalid():
    g = _graph(4, 1)
    h = _hyp(g, sub_factors={"nope": ["a"]})
    assert h.status == "error" and h.errors[0]["code"] == "invalid_sub_factors"
    h = _hyp(g, sub_factors={"se": []})
    assert h.status == "error"


def test_edit_and_expected_text():
    h = _hyp(_graph(4, 1))
    h2 = edit(h, "H1", expected="+")
    assert h2.find("H1").text == "자기효능감은 학업성취에 정(+)의 영향을 미칠 것이다."
    h3 = edit(h2, "H2", expected="-")  # ASCII '-' → '−'
    assert h3.find("H2").expected == "−"
    assert h3.find("H2").text == "자기효능감은 학습몰입에 부(−)의 영향을 미칠 것이다."
    h4 = edit(h3, "H4", text="사용자 문장.")
    assert h4.find("H4").text == "사용자 문장." and h4.find("H4").text_edited
    assert edit(h, "H9", expected="+").errors[-1]["code"] == "unknown_id"
    assert edit(h, "H1", expected="up").errors[-1]["code"] == "invalid_expected"
    assert edit(h, "H1", text="  ").errors[-1]["code"] == "invalid_text"


def test_merge_after_adding_edge():
    # 모형 4(1) → W → (X → M) 를 더해 모형 7
    g = _graph(4, 1)
    old = _hyp(g)
    old = edit(old, "H1", expected="+")
    old = edit(old, "H4", text="사용자가 고친 매개 가설.")
    g2 = replace(
        g,
        nodes=g.nodes + (Node("w", "W", "support", "교사지지"),),
        moderations=(ModerationEdge("w", "x", "m1"),),
    )
    new = _hyp(g2)
    merged = merge(old, new)
    assert [(i.id, i.key) for i in merged.items] == [
        ("H1", "direct:x>y"),
        ("H2", "direct:x>m1"),
        ("H3", "direct:m1>y"),
        ("H4", "mediation:x>m1>y"),
        ("H5", "moderation:w|x>m1"),
        ("H6", "moderated_mediation:w|x>m1>y"),
    ]
    assert merged.find("H1").expected == "+"
    assert merged.find("H1").text == "자기효능감은 학업성취에 정(+)의 영향을 미칠 것이다."
    assert merged.find("H4").text == "사용자가 고친 매개 가설." and merged.find("H4").text_edited
    assert merged.model == 7 and merged.find("H1").analysis["model"] == 7
    # 다시 병합해도 그대로
    assert merge(merged, _hyp(g2)).to_dict() == merged.to_dict()


def test_merge_new_items_appended_after_max_id():
    # 병렬(모형 4, 2개) 에 M1 → M2 를 더해 직렬(모형 6): 새 항목은 고정 순서와 달리 뒤에 붙는다
    g = _graph(4, 2)
    old = _hyp(g)
    g_parallel_to_serial = replace(g, paths=g.paths + (PathEdge("m1", "m2"),))
    merged = merge(old, _hyp(g_parallel_to_serial))
    assert [(i.id, i.key) for i in merged.items] == [
        ("H1", "direct:x>y"),
        ("H2", "direct:x>m1"),
        ("H3", "direct:x>m2"),
        ("H4", "direct:m1>y"),
        ("H5", "direct:m2>y"),
        ("H6", "mediation:x>m1>y"),
        ("H7", "mediation:x>m2>y"),
        ("H8", "direct:m1>m2"),
        ("H9", "mediation:x>m1>m2>y"),
    ]
    # 항목이 사라지면 빠지고, 번호는 다시 쓰지 않는다
    back = merge(merged, _hyp(g))
    assert [i.id for i in back.items] == ["H1", "H2", "H3", "H4", "H5", "H6", "H7"]
    again = merge(back, _hyp(g_parallel_to_serial))
    assert [i.id for i in again.items][-2:] == ["H8", "H9"]


def test_merge_children():
    g = _graph(4, 1)
    old = _hyp(g, sub_factors={"se": ["se_a", "se_b"]})
    old = edit(old, "H1-2", text="하위요인 b 가설.")
    new = _hyp(g, sub_factors={"se": ["se_a", "se_b", "se_c"]})
    merged = merge(old, new)
    kids = merged.find("H1").children
    assert [(c.id, c.variables) for c in kids] == [
        ("H1-1", ("se_a", "ach")),
        ("H1-2", ("se_b", "ach")),
        ("H1-3", ("se_c", "ach")),
    ]
    assert kids[1].text == "하위요인 b 가설."


def test_josa():
    assert default_text("direct", ("A", "B"), ("X", "Y"), None) == "A는 B에 영향을 미칠 것이다."
    assert default_text("direct", ("M1", "Y"), ("M1", "Y"), None) == "M1은 Y에 영향을 미칠 것이다."
    assert default_text("mediation", ("X", "M", "Y"), ("X", "M1", "Y"), None) == (
        "X와 Y의 관계에서 M은 매개역할을 할 것이다."
    )
    assert default_text("moderation", ("W", "A", "B"), ("W", "X", "Y"), None) == "W는 A와 B의 관계를 조절할 것이다."
    assert default_text("moderated_mediation", ("W", "A", "M", "B"), ("W", "X", "M1", "Y"), None) == (
        "W는 A가 M을 거쳐 B에 미치는 간접효과를 조절할 것이다."
    )


def test_hypothesis_list_roundtrip():
    h = edit(_hyp(_graph(59), sub_factors={"support": ["s1", "s2"]}), "H2", expected="+")
    d = h.to_dict()
    assert HypothesisList.from_dict(d).to_dict() == d
