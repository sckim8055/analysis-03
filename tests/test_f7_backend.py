"""F7 서버 추가분: 역문항 미리보기, 병합용 다음 빈 코드, 코드 제안이 이미 쓰는 코드를 건너뜀, 만든 열의 원래 열,
요인분석 기준값·고유값 범위 확대.

단위 시험은 dataprep·planner·server.app.derived_columns 만 쓰고, 서버 시험은 테스트 PostgreSQL 이 있을 때만 돈다.
"""

from __future__ import annotations

import dataprep
import pytest
from dataprep.model import ColumnMeta, Dataset
from planner.efa import normalize_thresholds
from planner.measurement import EIGEN_RANGE, MeasurementError, _one_rule
from server import responses as R
from server.app import derived_columns
from server_fixtures import (  # noqa: F401
    API,
    S1_SAV,
    api,
    fake_opener,
    migrated_schema,
    pg_dsn,
    pg_schema,
    store,
    upload_file,
)


def _ds(values, meta=None) -> Dataset:
    return Dataset({"v": list(values)}, codebook={"v": meta or ColumnMeta()})


def test_reverse_preview_item_scale():
    ds = _ds([1.0, 2.0, 5.0], ColumnMeta(role="item", scale_min=1, scale_max=5, reverse=True))
    prof = dataprep.column_profile(ds, "v")
    assert prof["reverse_preview"] == [{"from": "1", "to": "5"}, {"from": "2", "to": "4"}, {"from": "3", "to": "3"},
                                       {"from": "4", "to": "2"}, {"from": "5", "to": "1"}]
    # 0~6 척도
    ds2 = _ds([0.0], ColumnMeta(role="item", scale_min=0, scale_max=6))
    assert dataprep.column_profile(ds2, "v")["reverse_preview"][:2] == [{"from": "0", "to": "6"},
                                                                       {"from": "1", "to": "5"}]
    # 문항이 아니거나 척도가 없거나 정수가 아니면 없음
    assert dataprep.column_profile(_ds([1.0]), "v")["reverse_preview"] is None
    ds3 = _ds([1.0], ColumnMeta(role="item", scale_min=0.5, scale_max=5))
    assert dataprep.column_profile(ds3, "v")["reverse_preview"] is None


def test_next_code_and_suggestion_skip_used_codes():
    ds = _ds([1.0, 2.0, "남", "여", None, 2.0])
    cat = dataprep.category_frequencies(ds, "v")
    assert cat["next_code"] == 3
    sug = dataprep.suggest_codes(ds, "v")
    assert [s["code"] for s in sug["suggestion"]] == [3, 4]  # 1, 2 는 숫자 셀이 이미 씀
    # 값 라벨의 숫자 코드도 쓰는 코드로 본다
    ds2 = _ds(["a", "b"], ColumnMeta(value_labels={"1": "a", "3": "c"}))
    assert [s["code"] for s in dataprep.suggest_codes(ds2, "v")["suggestion"]] == [2, 4]
    assert dataprep.category_frequencies(ds2, "v")["next_code"] == 4
    # 숫자 코드가 없으면 1 부터 (예전과 같음)
    assert [s["code"] for s in dataprep.suggest_codes(_ds(["x", "y"]), "v")["suggestion"]] == [1, 2]
    assert dataprep.category_frequencies(_ds(["x"]), "v")["next_code"] == 1


def test_derived_columns_with_undo():
    rec = {"seq": 1, "op": "recode_to_new_column", "params": {"source": "region", "new_name": "region_r"}}
    rec2 = {"seq": 2, "op": "recode_to_new_column", "params": {"source": "agegrp", "new_name": "agegrp_r"}}
    names = ["region", "agegrp", "region_r", "agegrp_r"]
    assert derived_columns([rec, rec2], names) == [{"column": "region_r", "source": "region", "seq": 1},
                                                   {"column": "agegrp_r", "source": "agegrp", "seq": 2}]
    undo = {"seq": 3, "op": "undo", "params": {"target": 2}}
    assert derived_columns([rec, rec2, undo], names[:3]) == [{"column": "region_r", "source": "region", "seq": 1}]
    redo = {"seq": 4, "op": "undo", "params": {"target": 3}}
    assert [d["column"] for d in derived_columns([rec, rec2, undo, redo], names)] == ["region_r", "agegrp_r"]
    assert derived_columns([], names) == []


def test_threshold_ranges_widened():
    out = normalize_thresholds({"communality": 0, "loading": 1, "cross_loading": 0.05, "cumulative_variance": 0})
    assert out["communality"] == 0.0 and out["loading"] == 1.0
    assert normalize_thresholds({"cumulative_variance": 100})["cumulative_variance"] == 100.0
    assert normalize_thresholds({})["communality"] == 0.4  # 기본값 그대로
    assert EIGEN_RANGE == (0.0, 5.0)
    assert _one_rule({"rule": "eigen", "min_eigenvalue": 0}, 4, None)["min_eigenvalue"] == 0.0
    assert _one_rule({"rule": "eigen", "min_eigenvalue": 5}, 4, None)["min_eigenvalue"] == 5.0
    with pytest.raises(MeasurementError):
        _one_rule({"rule": "eigen", "min_eigenvalue": 5.01}, 4, None)


def test_f7_server_fields(api):  # noqa: F811
    meta = api.get(f"{API}/meta").json()
    R.Meta.model_validate(meta)
    assert meta["efa_eigenvalue"] == {"default": 1.0, "min": 0.0, "max": 5.0}
    assert meta["efa_thresholds"]["cumulative_variance"] == {"default": 60.0, "min": 0.0, "max": 100.0}
    pid = api.post(f"{API}/projects", json={"name": "F7"}).json()["id"]
    P = f"{API}/projects/{pid}"
    up = upload_file(api, pid, S1_SAV).json()
    sid = up["snapshot"]["id"]
    ops = [{"op": "set_role", "params": {"column": "xa1", "role": "item"}},
           {"op": "set_scale", "params": {"column": "xa1", "scale_min": 1, "scale_max": 7}},
           {"op": "set_role", "params": {"column": "region", "role": "demographic"}},
           {"op": "recode_to_new_column",
            "params": {"source": "region", "new_name": "region_r", "mapping": [[4, 5]], "labels": {}}}]
    res = api.post(f"{P}/snapshots/{sid}/changes", json={"operations": ops})
    assert res.status_code == 201, res.text
    s2 = res.json()["snapshot_id"]
    detail = api.get(f"{P}/snapshots/{s2}").json()
    R.SnapshotDetail.model_validate(detail)
    assert detail["derived_columns"] == [{"column": "region_r", "source": "region", "seq": 4}]
    prof = api.get(f"{P}/snapshots/{s2}/profile", params={"column": "xa1"}).json()
    R.ProfilePage.model_validate(prof)
    assert prof["profiles"][0]["reverse_preview"][:3] == [{"from": "1", "to": "7"}, {"from": "2", "to": "6"},
                                                          {"from": "3", "to": "5"}]
    cats = api.get(f"{P}/snapshots/{s2}/categories", params={"column": "region"}).json()
    R.CategoryList.model_validate(cats)
    assert cats["variables"][0]["next_code"] == 5  # region 1~4
