"""F11 (1): 매핑에 모형이 쓰지 않는 구성개념이 있어도 가설을 만든다 (테스트 PostgreSQL; S1 합성 자료).

- mapping 에서 끌어온 하위요인은 그래프에 없는 변수·빈 목록을 빼고 modelspec.hypotheses 에 넘긴다
  (요청 본문으로 보낸 sub_factors 는 그대로 엄격하게 검사한다).
- 반대 방향: 모형 노드의 변수가 mapping 에 없으면 (4단계에서 이름을 바꾸거나 지움) 대응·가설 응답의
  ``missing_variables`` 에 그 변수 이름이 나온다.
"""

from __future__ import annotations

import copy

from server_fixtures import API, api, fake_opener, migrated_schema, pg_dsn, pg_schema, store, upload_file  # noqa: F401
from test_t41_server import MODEL4, _mapping, _ok, _project

from server import responses as R


def _two_sub_factors(body: dict, name: str, split: int) -> dict:
    """변수 name 의 하위요인 하나를 둘로 나눈 mapping (합성 이름 name_a, name_b)."""
    out = copy.deepcopy(body)
    var = next(v for v in out["variables"] if v["name"] == name)
    items = var["sub_factors"][0]["items"]
    var["sub_factors"] = [{"name": f"{name}_a", "items": items[:split]},
                          {"name": f"{name}_b", "items": items[split:]}]
    return out


def test_f11_unused_construct_with_sub_factors_does_not_block_hypotheses(api):
    pid, sid, _up = _project(api, name="F11")
    P = f"{API}/projects/{pid}"
    # 모형 4 (xa → med → yv) 는 xb 를 쓰지 않는데, mapping 의 xb 는 하위요인이 둘
    body = _two_sub_factors(_mapping(sid, []), "xb", 2)
    _ok(api.put(f"{P}/docs/mapping", json={"body": body}), model=R.DocPutResult)
    _ok(api.put(f"{P}/docs/model", json={"body": MODEL4}), model=R.DocPutResult)
    hr = _ok(api.post(f"{P}/model/hypotheses", json={"graph": MODEL4}), model=R.HypothesesResponse)
    assert hr["hypotheses"]["status"] == "ok", hr["hypotheses"]["errors"]
    assert hr["missing_variables"] == []
    assert all(not it["children"] for it in hr["hypotheses"]["items"])
    _ok(api.put(f"{P}/docs/hypotheses", json={"body": {"hypotheses": hr["hypotheses"]}}))
    # 저장된 가설과 병합해도 그대로, 계획도 만들어짐
    again = _ok(api.post(f"{P}/model/hypotheses", json={"graph": MODEL4}), model=R.HypothesesResponse)
    assert again["hypotheses"]["status"] == "ok" and again["merged_with_version"] == 1
    plan = _ok(api.post(f"{P}/plan", json={"settings": {"boot": 1000}}))["body"]
    assert not [i for i in plan["issues"] if i["severity"] == "error"], plan["issues"]

    # 모형이 쓰는 변수(med)의 하위요인은 여전히 하위가설이 된다
    body2 = _two_sub_factors(body, "med", 2)
    _ok(api.put(f"{P}/docs/mapping", json={"body": body2}), model=R.DocPutResult)
    hr2 = _ok(api.post(f"{P}/model/hypotheses", json={"graph": MODEL4}), model=R.HypothesesResponse)
    assert hr2["hypotheses"]["status"] == "ok", hr2["hypotheses"]["errors"]
    with_children = [it for it in hr2["hypotheses"]["items"] if it["children"]]
    assert with_children
    assert {v for it in with_children for c in it["children"] for v in c["variables"]} >= {"med_a", "med_b"}

    # 요청 본문으로 보낸 sub_factors 는 엄격한 검사 그대로 (그래프에 없는 변수·빈 목록 → invalid_sub_factors)
    strict = _ok(api.post(f"{P}/model/hypotheses", json={"graph": MODEL4, "sub_factors": {"xb": ["xb_a", "xb_b"],
                                                                                          "med": []}}))
    assert strict["hypotheses"]["status"] == "error"
    err = strict["hypotheses"]["errors"][0]
    assert err["code"] == "invalid_sub_factors"
    assert err["detail"] == {"empty": ["med"], "unknown": ["xb"]}


def test_f11_model_variable_missing_from_mapping_is_named(api):
    pid, sid, _up = _project(api, name="F11b")
    P = f"{API}/projects/{pid}"
    _ok(api.put(f"{P}/docs/mapping", json={"body": _mapping(sid, [])}), model=R.DocPutResult)
    _ok(api.put(f"{P}/docs/model", json={"body": MODEL4}), model=R.DocPutResult)
    # 4단계에서 med 를 med2 로 이름을 바꿈 → 모형의 med 는 mapping 에 없음
    renamed = _mapping(sid, [])
    next(v for v in renamed["variables"] if v["name"] == "med")["name"] = "med2"
    _ok(api.put(f"{P}/docs/mapping", json={"body": renamed}), model=R.DocPutResult)
    hr = _ok(api.post(f"{P}/model/hypotheses", json={"graph": MODEL4}), model=R.HypothesesResponse)
    assert hr["missing_variables"] == ["med"]
    mr = _ok(api.post(f"{P}/model/match", json={"graph": MODEL4}), model=R.MatchResponse)
    assert mr["missing_variables"] == ["med"]
    # 열 변수(gender)를 노드로 쓰면 mapping 에 있는 것으로 본다
    with_col = _mapping(sid, [{"kind": "column", "name": "gender", "type": "W"}])
    _ok(api.put(f"{P}/docs/mapping", json={"body": with_col}), model=R.DocPutResult)
    g7 = {"nodes": [{"id": "x", "role": "X", "variable": "xa"}, {"id": "w", "role": "W", "variable": "gender"},
                    {"id": "y", "role": "Y", "variable": "nope"}],
          "paths": [{"source": "x", "target": "y"}],
          "moderations": [{"moderator": "w", "source": "x", "target": "y"}]}
    mr2 = _ok(api.post(f"{P}/model/match", json={"graph": g7}), model=R.MatchResponse)
    assert mr2["missing_variables"] == ["nope"]


def test_f11_no_mapping_reports_no_missing(api):
    pid, _sid, _up = _project(api, name="F11c")
    P = f"{API}/projects/{pid}"
    mr = _ok(api.post(f"{P}/model/match", json={"graph": MODEL4}), model=R.MatchResponse)
    assert mr["missing_variables"] == []
