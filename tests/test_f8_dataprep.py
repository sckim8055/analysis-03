"""F8 (a): 파생 열(범주 병합 ``_r``) 다시 정의·지우기 — 재생 결정성, 대체·undo 사슬, 여러 병합 묶음, 지우기."""

from __future__ import annotations

import pytest

from dataprep import ChangeLog, DataprepError, Dataset, apply
from dataprep.canonical import dataset_canonical_bytes


def raw() -> Dataset:
    return Dataset(
        {
            "a01": [1.0, 2.0, 3.0, 4.0, 5.0, 2.0],
            "region": [1.0, 2.0, 3.0, 4.0, 4.0, 1.0],
        },
        codebook={
            "region": {
                "label": "지역",
                "value_labels": {1: "서울", 2: "경기", 3: "강원", 4: "제주"},
                "role": "demographic",
            }
        },
    )


LABELS1 = {"1": "서울", "2": "경기", "5": "강원·제주"}
MAP1 = [[3, 5], [4, 5]]
# 두 묶음: {3,4}→5, {1,2}→6 (병합하지 않은 범주는 없음)
MAP2 = [[1, 6], [2, 6], [3, 5], [4, 5]]
LABELS2 = {"5": "강원·제주", "6": "수도권"}


def _log(base: Dataset | None = None) -> ChangeLog:
    log = ChangeLog(base)
    log.recode_to_new_column("region", "region_r", MAP1, LABELS1)
    log.redefine_derived_column("region_r", "region", MAP2, LABELS2)
    return log


def test_redefine_replaces_definition_in_place():
    base = raw()
    log = _log(base)
    ds = log.current
    assert ds.names == ["a01", "region", "region_r"]  # 열은 하나만 (덮어쓰기)
    assert ds.column("region_r") == [6.0, 6.0, 5.0, 5.0, 5.0, 6.0]
    assert ds.column("region") == base.column("region")  # 원래 열은 그대로
    assert ds.meta("region_r").value_labels == LABELS2
    assert ds.meta("region_r").label == "지역"
    snap = apply(base, log)
    assert snap.derived == {
        "region_r": {"source": "region", "seq": 2, "mapping": MAP2, "definition": 2},
    }


def test_replay_determinism_from_list():
    base = raw()
    entries = _log().to_list()
    a = apply(base, entries)
    b = apply(base, ChangeLog.from_list(entries, base=base))
    assert a.snapshot_hash == b.snapshot_hash
    assert dataset_canonical_bytes(a.dataset) == dataset_canonical_bytes(_log(base).current)
    # 마지막 정의만 남는다: 처음부터 MAP2 로 만든 것과 같은 자료
    direct = ChangeLog(base)
    direct.recode_to_new_column("region", "region_r", MAP2, LABELS2)
    assert a.snapshot_hash == apply(base, direct).snapshot_hash
    assert [e["op"] for e in entries] == ["recode_to_new_column", "redefine_derived_column"]
    assert entries[1]["params"] == {"column": "region_r", "source": "region", "mapping": MAP2, "labels": LABELS2}


def test_undo_latest_redefinition_restores_previous_definition():
    base = raw()
    log = _log(base)
    first = ChangeLog(base)
    first.recode_to_new_column("region", "region_r", MAP1, LABELS1)
    log.undo(2)
    snap = apply(base, log)
    assert snap.snapshot_hash == apply(base, first).snapshot_hash
    assert snap.derived["region_r"]["definition"] == 1
    assert snap.derived["region_r"]["mapping"] == MAP1
    # undo 를 다시 undo 하면 두 번째 정의로
    log.undo(3)
    assert apply(base, log).snapshot_hash == apply(base, _log()).snapshot_hash
    assert apply(base, log).derived["region_r"]["definition"] == 2


def test_supersede_chain_three_definitions_and_undo_order():
    base = raw()
    log = _log(base)
    map3 = [[4, 3]]
    labels3 = {"1": "서울", "2": "경기", "3": "강원·제주"}
    log.redefine_derived_column("region_r", "region", map3, labels3)  # 3번째 정의
    ds = log.current
    assert ds.column("region_r") == [1.0, 2.0, 3.0, 3.0, 3.0, 1.0]
    assert apply(base, log).derived["region_r"]["definition"] == 3
    # 가운데(2번째) 정의를 undo 하면 그 뒤 정의가 같은 열을 바꿨으므로 거부 (조용히 덮어쓰지 않음)
    with pytest.raises(DataprepError) as e:
        log.undo(2)
    assert e.value.code == "undo_conflict"
    assert len(log) == 3  # 실패한 작업은 덧붙지 않음
    # 처음 만든 작업도 그 뒤 정의가 있으므로 거부
    with pytest.raises(DataprepError) as e:
        log.undo(1)
    assert e.value.code == "undo_conflict"
    # 마지막부터 차례로 되돌리면 앞 정의로
    log.undo(3)
    assert log.current.column("region_r") == [6.0, 6.0, 5.0, 5.0, 5.0, 6.0]
    log.undo(2)
    assert log.current.column("region_r") == [1.0, 2.0, 5.0, 5.0, 5.0, 1.0]
    log.undo(1)
    assert log.current.names == ["a01", "region"]
    assert apply(base, log).derived == {}


def test_multiple_groups_in_one_column_and_unmerged_keep_code():
    base = raw()
    log = ChangeLog(base)
    # {3,4}→5, {1,2}→6 를 한 열에; 전체 mapping 을 한 번에 보낸다
    log.recode_to_new_column("region", "region_r", [[1, 1], [2, 2], [3, 5], [4, 5]], LABELS1)
    log.redefine_derived_column("region_r", "region", MAP2, LABELS2)
    assert sorted(set(log.current.column("region_r"))) == [5.0, 6.0]
    # 하나만 병합하고 나머지는 원래 코드 유지 (mapping 에 없는 값은 그대로)
    log.redefine_derived_column("region_r", "region", [[1, 6], [2, 6]], {"6": "수도권", "3": "강원", "4": "제주"})
    assert log.current.column("region_r") == [6.0, 6.0, 3.0, 4.0, 4.0, 6.0]


def test_drop_then_merge_again_and_undo_drop():
    base = raw()
    log = _log(base)
    log.drop_derived_column("region_r")
    assert log.current.names == ["a01", "region"]
    assert apply(base, log).derived == {}
    assert apply(base, log).snapshot_hash == apply(base, []).snapshot_hash  # 병합 풀기 = 열 없음
    # 같은 이름으로 다시 만들 수 있다 (열은 언제나 하나)
    log.recode_to_new_column("region", "region_r", MAP1, LABELS1)
    snap = apply(base, log)
    assert snap.derived["region_r"] == {"source": "region", "seq": 4, "mapping": MAP1, "definition": 1}
    # 다시 만든 것을 undo 하고 drop 을 undo 하면 지우기 직전(2번째 정의)으로
    log.undo(4)
    log.undo(3)
    snap = apply(base, log)
    assert snap.snapshot_hash == apply(base, _log()).snapshot_hash
    assert snap.derived["region_r"]["definition"] == 2


def test_redefine_and_drop_refuse_non_derived_columns():
    base = raw()
    log = ChangeLog(base)
    with pytest.raises(DataprepError) as e:
        log.redefine_derived_column("region", "region", MAP1, LABELS1)  # 원자료 열은 덮어쓸 수 없음
    assert e.value.code == "not_derived_column"
    with pytest.raises(DataprepError) as e:
        log.drop_derived_column("region")
    assert e.value.code == "not_derived_column"
    with pytest.raises(DataprepError) as e:
        log.redefine_derived_column("nope_r", "region", MAP1)
    assert e.value.code == "not_derived_column"
    log.recode_to_new_column("region", "region_r", MAP1, LABELS1)
    with pytest.raises(DataprepError) as e:
        log.redefine_derived_column("region_r", "a01", MAP1)  # 다른 원래 열
    assert e.value.code == "not_derived_column"
    assert e.value.details["recorded_source"] == "region"
    log.drop_derived_column("region_r")
    with pytest.raises(DataprepError) as e:
        log.drop_derived_column("region_r")  # 이미 지움
    assert e.value.code == "not_derived_column"
    assert len(log) == 2


def test_redefine_keeps_other_meta_of_derived_column():
    base = raw()
    log = ChangeLog(base)
    log.recode_to_new_column("region", "region_r", MAP1, LABELS1)
    log.set_label("region_r", "지역(병합)")
    log.redefine_derived_column("region_r", "region", MAP2, LABELS2)
    m = log.current.meta("region_r")
    assert m.label == "지역(병합)" and m.role == "demographic" and m.value_labels == LABELS2


@pytest.mark.parametrize(
    "op, params",
    [
        ("redefine_derived_column", {"column": "x_r", "source": "x", "mapping": []}),
        ("redefine_derived_column", {"column": "x_r", "mapping": [[1, 2]], "labels": {}}),
        ("redefine_derived_column", {"column": "", "source": "x", "mapping": [[1, 2]], "labels": {}}),
        ("drop_derived_column", {"column": "x_r", "extra": 1}),
        ("drop_derived_column", {}),
    ],
)
def test_invalid_params_rejected(op, params):
    with pytest.raises(DataprepError) as e:
        ChangeLog.from_list([{"seq": 1, "op": op, "params": params}])
    assert e.value.code == "invalid_operation"
