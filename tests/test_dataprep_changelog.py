"""T-04 변경 기록·스냅숏·정규 직렬화·해시 테스트."""

from __future__ import annotations

import json

import pytest

from dataprep import ChangeLog, DataprepError, Dataset, apply, read_csv_bytes
from dataprep.canonical import canonical_bytes, dataset_canonical_bytes, snapshot_hash


def tiny() -> Dataset:
    return Dataset(
        {
            "a01": [1.0, 2.0, 3.0],
            "a02": [2.5, None, 4.0],
            "성별": [1.0, 2.0, 1.0],
            "메모": ["가", None, "x"],
        },
        codebook={"성별": {"label": "성별", "value_labels": {1: "남", 2: "여"}, "role": "demographic"}},
    )


# 작은 자료 + 작업 몇 개의 스냅숏 해시 (Windows·Linux CI 가 같아야 함)
PINNED_RAW_HASH = "bebaae2f5ff62a2c4e354ab27d7258d0d02a2702784a348ac072dffe7993c67e"
PINNED_SNAPSHOT_HASH = "0eec024a78e7cc12cdfe212abb93d0aa19ea2c0f742152e258517d6617e4c88a"


def _tiny_log(base: Dataset | None = None) -> ChangeLog:
    log = ChangeLog(base, operator="검토자")
    log.set_role("a01", "item")
    log.set_scale("a01", 1, 5)
    log.set_reverse("a01", True, reason="역문항")
    log.set_value(2, "a02", None, 3, reason="원자료 확인")
    log.exclude_row(3, "불성실 응답")
    log.set_label("메모", "자유 응답")
    return log


def test_canonical_number_and_string_rules():
    assert canonical_bytes([3.0, -0.0, 2.5, 0.1, 1e20, 1e-7, 7, None, True, "가"]) == (
        '[3,0,2.5,0.1,100000000000000000000,1e-07,7,null,true,"가"]'.encode()
    )
    assert canonical_bytes({"b": 1, "a": "가"}) == '{"a":"가","b":1}'.encode()
    with pytest.raises(ValueError):
        canonical_bytes(float("nan"))
    with pytest.raises(ValueError):
        canonical_bytes({1: 2})


def test_canonical_serialization_layout():
    text = dataset_canonical_bytes(tiny()).decode("utf-8")
    obj = json.loads(text)
    assert obj["format"] == "dataprep.snapshot.v1"
    assert [c["name"] for c in obj["columns"]] == ["a01", "a02", "성별", "메모"]
    assert obj["columns"][0]["values"] == [1, 2, 3]
    assert '"values":[1,2,3]' in text  # 정수인 float 는 정수 표기
    assert '"values":[2.5,null,4]' in text
    assert obj["row_ids"] == [1, 2, 3]
    assert obj["codebook"][2]["value_labels"] == {"1": "남", "2": "여"}


def test_pinned_hashes():
    raw = tiny()
    snap = apply(raw, _tiny_log())
    assert snapshot_hash(raw) == PINNED_RAW_HASH
    assert snap.snapshot_hash == PINNED_SNAPSHOT_HASH
    assert snap.base_hash == PINNED_RAW_HASH


def test_nfc_input_gives_same_hash():
    nfd = Dataset({"a01": [1.0], "성별": ["가"]})
    nfc = Dataset({"a01": [1.0], "성별": ["가"]})
    assert snapshot_hash(nfd) == snapshot_hash(nfc)


def test_replay_determinism_and_raw_untouched():
    raw = tiny()
    before = dataset_canonical_bytes(raw)
    log = _tiny_log(raw)
    s1 = apply(raw, log)
    s2 = apply(raw.copy(), log.to_list())
    s3 = apply(raw, ChangeLog.from_list(json.loads(json.dumps(log.to_list()))))
    assert s1.snapshot_hash == s2.snapshot_hash == s3.snapshot_hash
    assert dataset_canonical_bytes(raw) == before  # 원자료는 바뀌지 않음
    assert log.current == s1.dataset
    ds = s1.dataset
    assert ds.cell(2, "a02") == 3.0
    assert ds.excluded == {3: "불성실 응답"}
    assert ds.row_ids == [1, 2, 3]  # 제외해도 다시 매기지 않음
    assert ds.included_row_ids == [1, 2]
    meta = ds.meta("a01")
    assert (meta.role, meta.scale_min, meta.scale_max, meta.reverse) == ("item", 1.0, 5.0, True)


def test_reverse_flag_does_not_change_data():
    raw = tiny()
    log = ChangeLog(raw)
    log.set_role("a01", "item")
    log.set_scale("a01", 1, 5)
    without = apply(raw, log)
    log.set_reverse("a01", True)
    with_flag = apply(raw, log)
    assert with_flag.dataset.column("a01") == without.dataset.column("a01") == [1.0, 2.0, 3.0]
    assert with_flag.dataset.included_row_ids == without.dataset.included_row_ids


def test_entries_format():
    log = _tiny_log()
    entries = log.entries
    assert [e["seq"] for e in entries] == [1, 2, 3, 4, 5, 6]
    assert entries[3] == {
        "seq": 4,
        "op": "set_value",
        "operator": "검토자",
        "reason": "원자료 확인",
        "params": {"row_id": 2, "column": "a02", "old": None, "new": 3.0},
    }
    assert entries[4]["reason"] == "불성실 응답"
    entries[0]["op"] = "고침"  # 복사본이므로 기록에 영향 없음
    assert log.entries[0]["op"] == "set_role"
    json.dumps(log.to_list())  # JSON 직렬화 가능


def test_old_value_mismatch_is_error():
    raw = tiny()
    log = ChangeLog(raw)
    with pytest.raises(DataprepError) as e:
        log.set_value(1, "a01", 9, 4)
    assert e.value.code == "old_value_mismatch"
    assert e.value.details["current"] == 1.0 and e.value.details["old"] == 9.0
    assert len(log) == 0  # 실패한 작업은 덧붙이지 않음

    # base 없이 기록한 뒤 apply 할 때도 같은 오류 (조용히 덮어쓰지 않음)
    free = ChangeLog()
    free.set_value(1, "a01", 1, 4)
    free.set_value(1, "a01", 1, 5)  # 이미 4 로 바뀐 칸
    with pytest.raises(DataprepError) as e:
        apply(raw, free)
    assert e.value.code == "old_value_mismatch" and e.value.details["seq"] == 2
    # 타입도 맞아야 함: 1.0 과 '1' 은 다름
    with pytest.raises(DataprepError) as e:
        ChangeLog(raw).set_value(1, "a01", "1", 4)
    assert e.value.code == "old_value_mismatch"


def test_undo_is_compensating_entry():
    raw = tiny()
    log = ChangeLog(raw, operator="a")
    log.set_value(1, "a01", 1, 4)
    log.exclude_row(2, "중복")
    log.set_role("a02", "item")
    log.undo(1, reason="잘못 고침")
    assert len(log) == 4 and log.entries[3]["op"] == "undo" and log.entries[3]["params"] == {"target": 1}
    assert log.entries[0]["op"] == "set_value"  # 기록은 고쳐 쓰지 않음
    snap = apply(raw, log)
    assert snap.dataset.cell(1, "a01") == 1.0
    assert snap.dataset.excluded == {2: "중복"}
    log.undo(2)
    log.undo(3)
    snap = apply(raw, log)
    assert snap.dataset.excluded == {}
    assert snap.dataset.meta("a02").role == "other"
    assert snap.snapshot_hash == snapshot_hash(raw)  # 모두 취소하면 원자료와 같은 상태
    # undo 의 undo = 다시 적용
    log.undo(4)
    assert apply(raw, log).dataset.cell(1, "a01") == 4.0
    with pytest.raises(DataprepError) as e:
        log.undo(4)
    assert e.value.code == "already_undone"
    with pytest.raises(DataprepError) as e:
        log.undo(99)
    assert e.value.code == "invalid_operation"


def test_undo_conflict_when_later_op_changed_same_cell():
    raw = tiny()
    log = ChangeLog(raw)
    log.set_value(1, "a01", 1, 4)
    log.set_value(1, "a01", 4, 5)
    with pytest.raises(DataprepError) as e:
        log.undo(1)
    assert e.value.code == "undo_conflict"
    assert len(log) == 2


def test_replace_values_and_undo():
    raw = Dataset({"q": [1.0, 2.0, 9.0, "모름", None, 9.0]})
    log = ChangeLog(raw)
    log.replace_values("q", {9: None, "모름": None, 1: 2, 2: 1}, reason="무응답 코드")
    snap = apply(raw, log)
    assert snap.dataset.column("q") == [2.0, 1.0, None, None, None, None]  # 연쇄 치환 없음
    log.undo(1)
    assert apply(raw, log).dataset.column("q") == raw.column("q")


def test_recode_to_new_column_keeps_source():
    raw = tiny()
    log = ChangeLog(raw)
    log.recode_to_new_column("성별", "성별2", {2: 1}, {1: "전체"}, reason="작은 집단 합침")
    snap = apply(raw, log)
    ds = snap.dataset
    assert ds.names == ["a01", "a02", "성별", "메모", "성별2"]
    assert ds.column("성별") == [1.0, 2.0, 1.0]
    assert ds.column("성별2") == [1.0, 1.0, 1.0]
    assert ds.meta("성별2").value_labels == {"1": "전체"}
    assert ds.meta("성별2").role == "demographic"
    with pytest.raises(DataprepError) as e:
        log.recode_to_new_column("a01", "성별2", {1: 2})
    assert e.value.code == "column_exists"
    with pytest.raises(DataprepError) as e:
        log.recode_to_new_column("a01", "a02", {1: 2})
    assert e.value.code == "column_exists"
    log.undo(1)
    assert apply(raw, log).dataset.names == raw.names


def test_independent_op_order_and_hash():
    raw = tiny()
    a = ChangeLog(raw)
    a.set_role("a01", "item")
    a.set_label("메모", "x")
    b = ChangeLog(raw)
    b.set_label("메모", "x")
    b.set_role("a01", "item")
    # 해시는 상태만 덮으므로 같은 상태면 같다
    assert apply(raw, a).snapshot_hash == apply(raw, b).snapshot_hash
    # 새 열 두 개는 순서가 열 순서에 남으므로 해시가 다르다
    c = ChangeLog(raw)
    c.recode_to_new_column("a01", "n1", {1: 0})
    c.recode_to_new_column("a01", "n2", {1: 0})
    d = ChangeLog(raw)
    d.recode_to_new_column("a01", "n2", {1: 0})
    d.recode_to_new_column("a01", "n1", {1: 0})
    assert apply(raw, c).snapshot_hash != apply(raw, d).snapshot_hash


def test_exclude_restore_rules():
    raw = tiny()
    log = ChangeLog(raw)
    with pytest.raises(DataprepError) as e:
        log.exclude_row(1, "  ")
    assert e.value.code == "reason_required"
    with pytest.raises(DataprepError) as e:
        log.exclude_row(7, "없는 행")
    assert e.value.code == "unknown_row"
    log.exclude_row(1, "사유")
    with pytest.raises(DataprepError) as e:
        log.exclude_row(1, "또")
    assert e.value.code == "already_excluded"
    log.restore_row(1)
    with pytest.raises(DataprepError) as e:
        log.restore_row(1)
    assert e.value.code == "not_excluded"
    assert apply(raw, log).dataset.excluded == {}


@pytest.mark.parametrize(
    "call",
    [
        lambda log: log.set_role("a01", "문항"),
        lambda log: log.set_scale("a01", 5, 1),
        lambda log: log.set_scale("a01", 1, float("inf")),
        lambda log: log.set_reverse("a01", 1),
        lambda log: log.set_value(1, "a01", 1, float("nan")),
        lambda log: log.set_value(True, "a01", 1, 2),
        lambda log: log.replace_values("a01", {}),
        lambda log: log.replace_values("a01", [(1, 2), (1.0, 3)]),
        lambda log: log.set_value_labels("a01", {1: 2}),
        lambda log: log.set_label("a01", 3),
    ],
)
def test_invalid_operations_rejected(call):
    log = ChangeLog(tiny())
    with pytest.raises(DataprepError) as e:
        call(log)
    assert e.value.code == "invalid_operation"
    assert len(log) == 0


def test_unknown_column_and_base_mismatch():
    raw = tiny()
    log = ChangeLog(raw)
    with pytest.raises(DataprepError) as e:
        log.set_role("없음", "item")
    assert e.value.code == "unknown_column"
    log.set_role("a01", "item")
    other = Dataset({"a01": [5.0]})
    with pytest.raises(DataprepError) as e:
        apply(other, log)
    assert e.value.code == "base_mismatch"


def test_from_list_rejects_broken_sequences():
    good = _tiny_log().to_list()
    bad = [dict(good[0]), dict(good[2], seq=3)]
    with pytest.raises(DataprepError):
        ChangeLog.from_list(bad)
    with pytest.raises(DataprepError):
        apply(tiny(), [dict(good[0], op="drop_table")])


def test_snapshot_from_csv_reader():
    raw_upload, ds = read_csv_bytes("a01,성별\n1,남\n2,여\n".encode())
    log = ChangeLog(ds)
    log.replace_values("성별", {"남": 1, "여": 2})
    snap = apply(ds, log)
    assert snap.dataset.column("성별") == [1.0, 2.0]
    assert snap.n_ops == 1
