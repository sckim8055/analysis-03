"""템플릿 카드 24개 + 빈 캔버스 (계획서 4.6; 통계 계산 없음).

``template_catalog() -> dict``: ``{"groups": [...], "templates": [...], "blank": {...}}``.

카드
- ``id``, ``number`` (1–24), ``group`` (mediation / moderation / moderated_mediation / regression), ``title``
- ``method``: ``{"kind": "process", "model": n, "n_mediators": k}`` 또는
  ``{"kind": "regression", "method": "baron_kenny" | "hierarchical_moderation" | "group_regression"}``
- ``default_options``: 기본 옵션 (분석 요청의 옵션 조각; PROCESS 카드는 planner.build 가 만드는 요청과 같은 규칙:
  매개 모형은 boot 5000·conf 95, 모형 4·6 은 total, 모형 4 는 normal, 조절변수가 있으면 center 2 와 연속형
  조절변수의 moments, 모형 1 의 연속형 W 는 jn, 다범주는 mcw 1 — 여기에 카드의 기본 옵션을 덧씌움)
- ``choices``: UI 가 고를 수 있는 다른 값 (부트스트랩 5,000/10,000/직접 입력, 중심화 등)
- ``shape``: 기본 조합의 자료 모양 가정 (조절변수 종류 ``w_kind``·``z_kind``, 공변량 유무). 카드 제목이
  조절변수 종류를 정하지 않으면 연속형으로 둔다.
- ``graph``: ``modelspec.template_graph`` 의 그래프 (자리표시 변수 ``<X>`` 등; 집단별 회귀는 X → Y 그래프).
  그림은 저장하지 않는다 — UI 가 이 그래프로 그린다.
- ``hypothesis_kinds``: 이 그래프에서 modelspec.hypotheses 가 만드는 가설 종류와 개수
- ``verified``, ``verification``: 기본 조합을 statcore 검증 등록부(statcore.verified)로 분류한 결과.
  PROCESS 카드는 ``process.model<n>`` 의 갈래 값(model, mediators, w, z, center, moments, mcw, conf, total,
  normal, stand, jn, contrast, covariates), 회귀 카드는 쓰는 statcore 분석마다 분류하고 runner 가 만드는 처리
  (조절 회귀의 중심화·더미, 셀 빼기)는 runner.execute 의 골든 확인 표(MODERATION_VERIFIED, OMITTED_VERIFIED)로
  본다. 하나라도 등록부 밖이면 ``verified: false`` 와 이유. ``verified_alternatives`` 는 같은 분석의 등록된 갈래
  (골든 근거) 목록 — UI 가 "검증된 조합" 을 보여 줄 수 있게.
"""

from __future__ import annotations

from functools import cache

import modelspec
from runner.execute import MODERATION_VERIFIED, OMITTED_VERIFIED
from statcore import verified as V

CATALOG_FORMAT = "planner.templates.v1"
GROUPS = (
    ("mediation", "매개"),
    ("moderation", "조절"),
    ("moderated_mediation", "조절된 매개"),
    ("regression", "회귀 기반"),
)
BOOT_CHOICES = [5000, 10000, "custom"]
C, D, G = "continuous", "dichotomous", "multicategorical"

# (번호, id, 묶음, 제목, 방법, 카드 기본 옵션(덧씌움), 모양, 선택지)
_CARDS = (
    (1, "m4_simple", "mediation", "Model 4 단순매개", ("process", 4, 1), {}, {}, {"boot": BOOT_CHOICES}),
    (2, "m4_covariates", "mediation", "Model 4 + 공변량", ("process", 4, 1), {}, {"covariates": True},
     {"boot": BOOT_CHOICES, "sub_factor_entry": ["simultaneous", "single"]}),
    (3, "m4_parallel", "mediation", "Model 4 병렬 다중매개", ("process", 4, 2), {"contrast": 1}, {},
     {"boot": BOOT_CHOICES}),
    (4, "m6_serial", "mediation", "Model 6 직렬 이중매개", ("process", 6, 2), {}, {}, {"boot": BOOT_CHOICES}),
    (5, "m1_continuous", "moderation", "Model 1 연속형 조절", ("process", 1, 0), {"center": 1}, {"w_kind": C},
     {"center": [1, 2]}),
    (6, "m1_two_groups", "moderation", "Model 1 집단 조절(2집단)", ("process", 1, 0), {}, {"w_kind": D}, {}),
    (7, "m1_multicategorical", "moderation", "Model 1 다범주 조절(3집단 이상)", ("process", 1, 0), {},
     {"w_kind": G}, {"reference_group": "first_code"}),
    (8, "m2_two_moderators", "moderation", "Model 2 이중 조절(병렬)", ("process", 2, 0), {},
     {"w_kind": C, "z_kind": C}, {}),
    (9, "m3_three_way", "moderation", "Model 3 삼중 조절", ("process", 3, 0), {}, {"w_kind": C, "z_kind": C}, {}),
    (10, "m5_direct_moderated", "moderated_mediation", "Model 5 직접효과 조절", ("process", 5, 1), {},
     {"w_kind": C}, {"boot": BOOT_CHOICES}),
    (11, "m7_group_w", "moderated_mediation", "Model 7 전반부(집단 W)", ("process", 7, 1), {}, {"w_kind": D},
     {"boot": BOOT_CHOICES, "center": [2, 1]}),
    (12, "m7_multicategorical_w", "moderated_mediation", "Model 7 전반부(다범주 W)", ("process", 7, 1), {},
     {"w_kind": G}, {"boot": BOOT_CHOICES, "reference_group": "first_code"}),
    (13, "m8", "moderated_mediation", "Model 8 전반부 + 직접효과", ("process", 8, 1), {}, {"w_kind": C},
     {"boot": BOOT_CHOICES}),
    (14, "m14", "moderated_mediation", "Model 14 후반부", ("process", 14, 1), {}, {"w_kind": C},
     {"boot": BOOT_CHOICES}),
    (15, "m15", "moderated_mediation", "Model 15 후반부 + 직접효과", ("process", 15, 1), {}, {"w_kind": C},
     {"boot": BOOT_CHOICES}),
    (16, "m58", "moderated_mediation", "Model 58 전반부 + 후반부", ("process", 58, 1), {}, {"w_kind": C},
     {"boot": BOOT_CHOICES}),
    (17, "m59", "moderated_mediation", "Model 59 전·후반·직접", ("process", 59, 1), {}, {"w_kind": C},
     {"boot": BOOT_CHOICES}),
    (18, "m83", "moderated_mediation", "Model 83 직렬매개 + 전반 조절", ("process", 83, 2), {}, {"w_kind": C},
     {"boot": BOOT_CHOICES}),
    (19, "m85", "moderated_mediation", "Model 85 직렬매개 + 전반·직접 조절", ("process", 85, 2), {}, {"w_kind": C},
     {"boot": BOOT_CHOICES}),
    (20, "m92", "moderated_mediation", "Model 92 직렬매개 + 전 경로 조절(W만)", ("process", 92, 2), {},
     {"w_kind": C}, {"boot": BOOT_CHOICES}),
    (21, "baron_kenny", "regression", "Baron & Kenny 3단계 매개", ("regression", "baron_kenny"),
     {"entry": "single", "sobel_order": 2}, {"covariates": False}, {"entry": ["single", "simultaneous"]}),
    (22, "hier_moderation_continuous", "regression", "조절 3단계 위계적 회귀(연속형 W)",
     ("regression", "hierarchical_moderation"), {"x_transform": "center", "w_transform": "center",
                                                  "collin": True, "durbin": False}, {"w_kind": C}, {}),
    (23, "hier_moderation_group", "regression", "조절 3단계 위계적 회귀(집단 W)",
     ("regression", "hierarchical_moderation"), {"x_transform": "center", "w_transform": {"subtract": "reference"},
                                                  "collin": True, "durbin": False}, {"w_kind": D},
     {"reference_group": "first_code"}),
    (24, "group_regression", "regression", "집단별 회귀 비교(2집단·3집단 이상)", ("regression", "group_regression"),
     {"collin": True, "durbin": True}, {"group": "any_categorical"}, {}),
)

# 카드 설명 (계획서 4.6 표의 기본 옵션 열)
_NOTES = {
    1: "부트스트랩 5,000(10,000·직접 입력 선택), Sobel, 총효과", 2: "다른 하위요인 동시 투입", 3: "간접효과 대비",
    4: "간접경로 3개, 총효과", 5: "평균중심화, 평균±1SD, J-N", 6: "집단별 조건부 효과",
    7: "지시코딩(mcw=1), 기준 집단 선택", 8: "W·Z 조합별 조건부 효과", 9: "Z값별 X×W 검정",
    10: "조건부 직접효과", 11: "조절된 매개지수, 결과표에 집단 이름 표시. 중심화 옵션: 연속형만(center=2, 기본) / 전부(center=1)",
    12: "집단별 간접효과·차이", 13: "조건부 직접·간접효과", 14: "조절된 매개지수", 15: "조건부 직접·간접효과",
    16: "조건부 간접효과(지수 없음)", 17: "조건부 직접·간접효과", 18: "경로별 지수", 19: "경로별 지수",
    20: "조건부 간접효과 3경로", 21: "단독/동시 투입, Sobel", 22: "평균중심화, β·ΔR²", 23: "0/1 더미, 기준 집단 선택",
    24: "집단 변수 자유 선택",
}


def _process_options(model: int, k: int, shape: dict, extra: dict) -> dict:
    """planner.build._Builder.process_request 와 같은 기본 규칙 + 카드 옵션."""
    opts: dict = {}
    mods = {r: shape.get(f"{r}_kind") for r in ("w", "z") if shape.get(f"{r}_kind")}
    if mods:
        opts["center"] = 2
        if any(v == C for v in mods.values()):
            opts["moments"] = True
        if model == 1 and mods.get("w") == C:
            opts["jn"] = True
        if any(v == G for v in mods.values()):
            opts["mcw"] = 1
    if model >= 4:
        opts["boot"] = 5000
        opts["conf"] = 95
        if model in (4, 6):
            opts["total"] = True
        if model == 4:
            opts["normal"] = True
    opts.update(extra)
    return opts


def process_features(model: int, k: int, opts: dict, shape: dict) -> dict:
    """statcore 검증 등록부의 PROCESS 갈래 값 (조절변수가 없으면 center·moments 는 None, 연속형 조절변수가
    없으면 moments 는 None — statcore.verified 문서의 규칙)."""
    w, z = shape.get("w_kind"), shape.get("z_kind")
    has_mod = w is not None or z is not None
    cont = C in (w, z)
    return {
        "model": model, "mediators": k, "w": w, "z": z,
        "center": int(opts.get("center", 0)) if has_mod else None,
        "moments": int(bool(opts.get("moments", False))) if cont else None,
        "mcw": int(opts.get("mcw", 0)), "conf": float(opts.get("conf", 95)),
        "total": int(bool(opts.get("total"))), "normal": int(bool(opts.get("normal"))),
        "stand": int(bool(opts.get("stand"))), "jn": int(bool(opts.get("jn"))),
        "contrast": int(opts.get("contrast", 0)), "covariates": bool(shape.get("covariates", False)),
    }


def _verdict(analysis: str, features: dict) -> dict:
    v = V.classify(analysis, features)
    out = {"analysis": analysis, "features": features, "status": v.status}
    if v.status == "verified":
        out.update({"golden": list(v.golden), "basis": v.basis})
    else:
        out["reason"] = v.reason
    return out


def _runner_part(name: str, table: dict, key) -> dict:
    basis = table.get(key)
    if basis is None:
        return {"analysis": f"runner.{name}", "features": {"key": list(key)}, "status": "unverified",
                "reason": f"runner 처리 {name}={key} 는 골든 runner 케이스에 없음"}
    return {"analysis": f"runner.{name}", "features": {"key": list(key)}, "status": "verified", "basis": basis}


def _verification(number: int, method: tuple, opts: dict, shape: dict) -> list[dict]:
    if method[0] == "process":
        _k, model, k = method
        return [_verdict(f"process.model{model}", process_features(model, k, opts, shape))]
    kind = method[1]
    if kind == "baron_kenny":
        cov = bool(shape.get("covariates"))
        return [_verdict("mediation.baron_kenny", {"covariates": cov}),
                _verdict("mediation.sobel", {"input": "data", "order": opts["sobel_order"], "covariates": cov})]
    reg = _verdict("regression.hierarchical", {"spss_tolerance_ok": True})
    reg["assumed"] = "spss_tolerance_ok=True (자료가 SPSS 공차 기준을 통과한다고 가정)"
    parts = [reg]
    if kind == "hierarchical_moderation":
        tr = tuple("subtract" if isinstance(opts[k], dict) else opts[k] for k in ("x_transform", "w_transform"))
        parts.append(_runner_part("moderation_terms", MODERATION_VERIFIED, tr))
    collin, durbin = opts["collin"], opts["durbin"]
    if (collin, durbin) != (True, True):
        parts.append(_runner_part("omitted_cells", OMITTED_VERIFIED, (collin, durbin)))
    return parts


def _graph(method: tuple) -> dict:
    if method[0] == "process":
        return modelspec.template_graph(method[1], method[2]).to_dict()
    if method[1] in ("baron_kenny",):
        return modelspec.template_graph(4, 1).to_dict()
    if method[1] == "hierarchical_moderation":
        return modelspec.template_graph(1).to_dict()
    g = modelspec.Graph((modelspec.Node("x", "X", "<X>", "X"), modelspec.Node("y", "Y", "<Y>", "Y")),
                        (modelspec.PathEdge("x", "y"),))
    return g.to_dict()


def _kinds(graph: dict) -> dict[str, int]:
    g, _errors = modelspec.load_graph(graph)
    hl = modelspec.hypotheses(g, modelspec.match(g))
    out: dict[str, int] = {}
    for item in hl.items:
        out[item.kind] = out.get(item.kind, 0) + 1
    return out


def _alternatives(parts: list[dict]) -> list[dict]:
    out = []
    for p in parts:
        if p["analysis"].startswith("runner."):
            continue
        for e in V.entries_for(p["analysis"]):
            out.append({"analysis": e.analysis, "features": e.feature_dict(), "golden": list(e.golden)})
    return out


@cache
def _catalog() -> dict:
    cards = []
    for number, tid, group, title, method, extra, shape, choices in _CARDS:
        if method[0] == "process":
            opts = _process_options(method[1], method[2], shape, extra)
            m = {"kind": "process", "model": method[1], "n_mediators": method[2]}
        else:
            opts = dict(extra)
            m = {"kind": "regression", "method": method[1]}
        graph = _graph(method)
        parts = _verification(number, method, opts, shape)
        ok = all(p["status"] == "verified" for p in parts)
        reasons = [f"{p['analysis']}: {p['reason']}" for p in parts if p["status"] != "verified"]
        cards.append({
            "id": tid, "number": number, "group": group, "title": title, "method": m,
            "default_options_text": _NOTES[number], "default_options": opts, "choices": choices, "shape": shape,
            "graph": graph, "hypothesis_kinds": _kinds(graph),
            "verified": ok, "verification": {"status": "verified" if ok else "unverified", "parts": parts,
                                             **({} if ok else {"reason": " / ".join(reasons)})},
            "verified_alternatives": _alternatives(parts),
        })
    blank = {"id": "blank", "number": None, "group": None, "title": "빈 캔버스", "method": None,
             "graph": {"nodes": [], "paths": [], "moderations": [], "options": {"cov_scope": "all"},
                       "decisions": []},
             "note": "직접 그린 구조는 모형 판정(POST /model/match)을 거친다", "verified": False,
             "verification": {"status": "unverified", "reason": "빈 캔버스는 모형이 정해지지 않아 검증 대상이 아님"}}
    return {"format": CATALOG_FORMAT, "groups": [{"id": g, "title": t} for g, t in GROUPS],
            "templates": cards, "blank": blank}


def template_catalog() -> dict:
    import copy

    return copy.deepcopy(_catalog())


__all__ = ["CATALOG_FORMAT", "GROUPS", "process_features", "template_catalog"]
