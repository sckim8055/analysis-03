"""T-35 표준 모형 그래프: 엔진 식 표에서 이끌어 낸 구조를 읽을 수 있는 글자로 고정한다.

엔진(statcore.process.models)이 바뀌면 이 테스트가 깨져야 한다. 또 ``prepare`` 가 만든 ``Spec``
(열 요인 곱, 간접 경로)에서 같은 구조가 나오는지 따로 확인한다.
"""

from __future__ import annotations

import numpy as np
import pytest
from modelspec.canonical import (
    MAX_MEDIATORS,
    EngineStructureError,
    canonical,
    canonical_models,
    derive,
    structure_table,
)
from statcore.process import models as pm
from statcore.process import prepare

# 모형 → (경로, 조절된 경로, 매개변수 개수 범위, 종류) — 모형 4 는 매개변수 2개일 때
EXPECTED_TABLE = {
    1: (["X→Y"], ["W→(X→Y)"], (0, 0), "none"),
    2: (["X→Y"], ["W→(X→Y)", "Z→(X→Y)"], (0, 0), "none"),
    3: (["X→Y"], ["W→(X→Y)", "Z→(X→Y)", "W×Z→(X→Y)"], (0, 0), "none"),
    4: (["X→M1", "X→M2", "X→Y", "M1→Y", "M2→Y"], [], (1, 10), "parallel"),
    5: (["X→M1", "X→Y", "M1→Y"], ["W→(X→Y)"], (1, 1), "simple"),
    6: (["X→M1", "X→M2", "M1→M2", "X→Y", "M1→Y", "M2→Y"], [], (2, 2), "serial"),
    7: (["X→M1", "X→Y", "M1→Y"], ["W→(X→M1)"], (1, 1), "simple"),
    8: (["X→M1", "X→Y", "M1→Y"], ["W→(X→M1)", "W→(X→Y)"], (1, 1), "simple"),
    14: (["X→M1", "X→Y", "M1→Y"], ["W→(M1→Y)"], (1, 1), "simple"),
    15: (["X→M1", "X→Y", "M1→Y"], ["W→(X→Y)", "W→(M1→Y)"], (1, 1), "simple"),
    58: (["X→M1", "X→Y", "M1→Y"], ["W→(X→M1)", "W→(M1→Y)"], (1, 1), "simple"),
    59: (["X→M1", "X→Y", "M1→Y"], ["W→(X→M1)", "W→(X→Y)", "W→(M1→Y)"], (1, 1), "simple"),
    83: (["X→M1", "X→M2", "M1→M2", "X→Y", "M1→Y", "M2→Y"], ["W→(X→M1)"], (2, 2), "serial"),
    85: (
        ["X→M1", "X→M2", "M1→M2", "X→Y", "M1→Y", "M2→Y"],
        ["W→(X→M1)", "W→(X→M2)", "W→(X→Y)"],
        (2, 2),
        "serial",
    ),
    92: (
        ["X→M1", "X→M2", "M1→M2", "X→Y", "M1→Y", "M2→Y"],
        ["W→(X→M1)", "W→(X→M2)", "W→(M1→M2)", "W→(X→Y)", "W→(M1→Y)", "W→(M2→Y)"],
        (2, 2),
        "serial",
    ),
}

# 간접 경로 (키, 역할, 조절 여부)
EXPECTED_INDIRECT = {
    (4, 1): [("ind1", "X>M1>Y", False)],
    (4, 3): [("ind1", "X>M1>Y", False), ("ind2", "X>M2>Y", False), ("ind3", "X>M3>Y", False)],
    (5, 1): [("ind1", "X>M1>Y", False)],
    (6, 2): [("ind1", "X>M1>Y", False), ("ind2", "X>M2>Y", False), ("ind3", "X>M1>M2>Y", False)],
    (7, 1): [("ind1", "X>M1>Y", True)],
    (8, 1): [("ind1", "X>M1>Y", True)],
    (14, 1): [("ind1", "X>M1>Y", True)],
    (15, 1): [("ind1", "X>M1>Y", True)],
    (58, 1): [("ind1", "X>M1>Y", True)],
    (59, 1): [("ind1", "X>M1>Y", True)],
    (83, 2): [("ind1", "X>M1>Y", True), ("ind2", "X>M2>Y", False), ("ind3", "X>M1>M2>Y", True)],
    (85, 2): [("ind1", "X>M1>Y", True), ("ind2", "X>M2>Y", True), ("ind3", "X>M1>M2>Y", True)],
    (92, 2): [("ind1", "X>M1>Y", True), ("ind2", "X>M2>Y", True), ("ind3", "X>M1>M2>Y", True)],
}


def test_structure_table_pinned():
    table = {r["model"]: (r["paths"], r["moderations"], r["n_mediators"], r["kind"]) for r in structure_table()}
    assert table == EXPECTED_TABLE
    assert tuple(table) == pm.SUPPORTED_MODELS


def test_all_model_mediator_counts():
    keys = [(c.model, c.n_mediators) for c in canonical_models()]
    expected = [(m, k) for m in pm.SUPPORTED_MODELS for k in range(pm.MEDIATOR_COUNT[m][0], pm.MEDIATOR_COUNT[m][1] + 1)]
    assert keys == expected
    assert len(keys) == 14 + 10  # 모형 4 는 1…10
    assert MAX_MEDIATORS == 10


def test_model4_general_k():
    for k in range(1, 11):
        c = canonical(4, k)
        ms = [f"M{i}" for i in range(1, k + 1)]
        assert c.paths == tuple([("X", m) for m in ms] + [("X", "Y")] + [(m, "Y") for m in ms])
        assert c.moderations == ()
        assert [p.roles for p in c.indirect] == [("X", m, "Y") for m in ms]
        assert not c.serial and c.is_mediator_symmetric()


def test_indirect_pinned():
    for (model, k), rows in EXPECTED_INDIRECT.items():
        got = [(p.key, ">".join(p.roles), p.moderated) for p in canonical(model, k).indirect]
        assert got == rows, (model, k)
    for model in (1, 2, 3):
        assert canonical(model, 0).indirect == ()


def test_symmetry_flags():
    assert canonical(4, 2).is_mediator_symmetric()
    for model in (6, 83, 85, 92):
        assert not canonical(model, 2).is_mediator_symmetric()
        assert canonical(model, 2).serial


def test_out_of_range_mediator_count():
    with pytest.raises(EngineStructureError):
        derive(4, 11)
    with pytest.raises(EngineStructureError):
        derive(6, 1)


# ---------------------------------------------------------------------------
# prepare 의 Spec 에서 같은 구조가 나오는지
# ---------------------------------------------------------------------------


def _spec(model: int, k: int):
    rng = np.random.default_rng(model * 100 + k)
    roles = {"X": "vx", "Y": "vy"}
    roles.update({f"M{i}": f"vm{i}" for i in range(1, k + 1)})
    if model in pm.W_MODELS:
        roles["W"] = "vw"
    if model in pm.Z_MODELS:
        roles["Z"] = "vz"
    arrays = {name: rng.normal(size=40) for name in roles.values()}
    arrays["vc"] = rng.normal(size=40)
    _matrix, spec, _centered = prepare(
        model, roles, arrays, ("vc",), center=0, mcw=0, moments=0, total=0
    )
    return spec


def _structure_from_spec(spec):
    paths, mods = set(), set()
    for eq in spec.equations:
        for factors in eq.factors:
            rs = [f[0] for f in factors]
            preds = [r for r in rs if r not in ("W", "Z", "C")]
            ms = frozenset(r for r in rs if r in ("W", "Z"))
            if "C" in rs or not preds:
                continue
            assert len(preds) == 1
            if ms:
                mods.add((ms, preds[0], eq.outcome))
            else:
                paths.add((preds[0], eq.outcome))
    return paths, mods


@pytest.mark.parametrize("c", canonical_models(), ids=lambda c: f"m{c.model}k{c.n_mediators}")
def test_matches_prepared_spec(c):
    spec = _spec(c.model, c.n_mediators)
    paths, mods = _structure_from_spec(spec)
    assert paths == set(c.paths)
    assert mods == c.moderation_set()
    assert [(p.key, p.roles, p.moderated) for p in spec.paths] == [
        (p.key, p.roles, p.moderated) for p in c.indirect
    ]
    # 공변량은 모든 식의 끝에 들어간다 (cov_scope "all")
    for eq in spec.equations:
        assert eq.terms[-1] == "C"
