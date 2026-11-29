"""T-04 역할 제안, 자료 점검, 작은 집단 찾기 테스트."""

from __future__ import annotations

import pytest

from dataprep import ChangeLog, Dataset, apply, detect_issues, read_csv_bytes, read_sav, small_groups, suggest_roles
from golden_runner import SYN

SYN_A = SYN / "s1" / "syn_a.sav"
SYN_A_ITEMS = (
    [f"xa{i}" for i in range(1, 5)]
    + [f"xb{i}" for i in range(1, 5)]
    + [f"xc{i}" for i in range(1, 4)]
    + [f"m{i}" for i in range(1, 6)]
    + [f"w{i}" for i in range(1, 5)]
    + [f"y{i}" for i in range(1, 6)]
)


def test_suggest_roles_rules():
    text = (
        "타임스탬프,a01,b2,xb3,q01,score,성별,연령,id,Timestamp\n"
        "2026-11-01 9:00,1,0,1,1,1.5,남,20,1,x\n"
        "2026-11-01 9:01,3,4,6,2,2.5,여,30,2,y\n"
        "2026-11-01 9:02,4,2,7,12,3.5,남,40,3,z\n"
    )
    _, ds = read_csv_bytes(text.encode())
    s = suggest_roles(ds)
    assert s["타임스탬프"]["role"] == "other" and s["Timestamp"]["role"] == "other"
    assert (s["a01"]["role"], s["a01"]["scale_min"], s["a01"]["scale_max"]) == ("item", 1.0, 5.0)
    assert (s["b2"]["role"], s["b2"]["scale_min"], s["b2"]["scale_max"]) == ("item", 0.0, 4.0)  # 0 시작은 넓히지 않음
    assert (s["xb3"]["scale_min"], s["xb3"]["scale_max"]) == (1.0, 7.0)
    assert s["q01"]["role"] == "item" and (s["q01"]["scale_min"], s["q01"]["scale_max"]) == (1.0, 12.0)
    assert s["score"]["role"] == "demographic"  # 정수가 아님, 값 3개 ≤ 12
    assert s["성별"]["role"] == "demographic"
    assert s["연령"]["role"] == "demographic"  # 이름이 영문+숫자 꼴이 아님
    assert s["id"]["role"] == "demographic"  # 3행뿐이라 값 ≤ 12
    assert ds.meta("a01").role == "other"  # 제안만 하고 적용하지 않음


def test_suggest_roles_many_values_and_negative():
    _, ds = read_csv_bytes(("v1,neg1\n" + "".join(f"{i},{i - 3}\n" for i in range(13))).encode())
    s = suggest_roles(ds)
    assert s["v1"]["role"] == "other"  # 값 13개
    assert s["neg1"]["role"] == "other"  # 음수 → 문항 아님, 값 13개


def _syn_a_snapshot(with_reverse: bool):
    _, raw = read_sav(SYN_A)
    log = ChangeLog(raw, operator="test")
    for name, sug in suggest_roles(raw).items():
        if sug["role"] != "other":
            log.set_role(name, sug["role"])
        if sug["role"] == "item":
            log.set_scale(name, sug["scale_min"], sug["scale_max"])
    if with_reverse:
        log.set_reverse("xa3", True)
        log.set_reverse("m4", True)
    return raw, apply(raw, log)


def test_syn_a_roles():
    _, raw = read_sav(SYN_A)
    s = suggest_roles(raw)
    assert [n for n, v in s.items() if v["role"] == "item"] == SYN_A_ITEMS
    assert all((s[n]["scale_min"], s[n]["scale_max"]) == (1.0, 7.0) for n in SYN_A_ITEMS)
    assert [n for n, v in s.items() if v["role"] == "demographic"] == ["gender", "agegrp", "region"]
    assert [n for n, v in s.items() if v["role"] == "other"] == ["id", "nrm1", "nrm2", "nrm3"]


@pytest.mark.parametrize("with_reverse", [False, True])
def test_syn_a_detection(with_reverse):
    _, snap = _syn_a_snapshot(with_reverse)
    found = detect_issues(snap.dataset)
    assert [c["item"] for c in found["reverse_candidates"]] == ["xa3", "m4"]
    assert all(c["r"] < 0 and c["n"] == 320 for c in found["reverse_candidates"])
    assert [c["already_reverse"] for c in found["reverse_candidates"]] == [with_reverse] * 2
    assert found["out_of_range"] == [] and found["non_numeric"] == [] and found["missing"] == []


def test_syn_a_small_groups():
    _, snap = _syn_a_snapshot(False)
    groups = small_groups(snap.dataset)
    assert groups == {
        "region": [{"value": 3.0, "count": 20, "label": None}, {"value": 4.0, "count": 12, "label": None}]
    }
    assert small_groups(snap.dataset, threshold=13) == {"region": [{"value": 4.0, "count": 12, "label": None}]}


def constructed() -> Dataset:
    # row_id 1~7. 문항 i1~i5 (1~5점), 인구학 g. i5 는 역방향으로 만든다.
    return Dataset(
        {
            "i1": [1.0, 2.0, 3.0, 4.0, 5.0, 3.0, 2.0],
            "i2": [1.0, 2.0, 3.0, 4.0, 4.0, 3.0, 2.0],
            "i3": [2.0, 2.0, 3.0, 5.0, 5.0, 3.0, 9.0],
            "i4": [1.0, 2.0, None, 4.0, 5.0, 3.0, 2.0],
            "i5": [5.0, 2.0, "모름", 2.0, 1.0, 3.0, 4.0],
            "g": [1.0, 1.0, 2.0, None, 2.0, 1.0, 1.0],
            "memo": [None, None, None, None, None, None, "x"],
        },
        row_ids=[1, 2, 3, 4, 5, 6, 7],
        codebook={
            **{f"i{k}": {"role": "item", "scale_min": 1, "scale_max": 5} for k in range(1, 6)},
            "g": {"role": "demographic", "value_labels": {1: "가", 2: "나"}},
        },
    )


def test_detection_on_constructed_dataset():
    ds = constructed()
    found = detect_issues(ds)
    assert found["out_of_range"] == [
        {"row_id": 7, "column": "i3", "value": 9.0, "scale_min": 1.0, "scale_max": 5.0}
    ]
    assert found["non_numeric"] == [{"row_id": 3, "column": "i5", "value": "모름"}]
    assert found["missing"] == [{"row_id": 3, "column": "i4"}, {"row_id": 4, "column": "g"}]
    assert found["straight_lining"] == [2, 6]
    assert found["duplicates"] == []
    names = [c["item"] for c in found["reverse_candidates"]]
    assert names == ["i5"]


def test_duplicates_and_exclusion():
    ds = Dataset(
        {"a1": [1.0, 2.0, 1.0, 1.0, 2.0], "g": [1.0, 1.0, 1.0, 2.0, 1.0], "memo": ["a", "b", "c", "d", "e"]},
        codebook={"a1": {"role": "item", "scale_min": 1, "scale_max": 5}, "g": {"role": "demographic"}},
    )
    found = detect_issues(ds)
    assert found["duplicates"] == [[1, 3], [2, 5]]  # 기타 열(memo)은 비교하지 않음
    assert found["straight_lining"] == []  # 문항 5개 미만
    log = ChangeLog(ds)
    log.exclude_row(3, "중복")
    found = detect_issues(apply(ds, log).dataset)
    assert found["duplicates"] == [[2, 5]]  # 제외 행은 점검하지 않음


def test_detection_changes_nothing():
    ds = constructed()
    before = ds.to_dict()
    detect_issues(ds)
    small_groups(ds, threshold=5)
    suggest_roles(ds)
    assert ds.to_dict() == before


def test_small_groups_labels_and_missing():
    groups = small_groups(constructed(), threshold=4)
    assert groups == {"g": [{"value": 2.0, "count": 2, "label": "나"}]}  # 결측은 세지 않음
