"""T-05 분석 표본 확정, statcore 연결(골든 알파 끝에서 끝까지), 단계 내보내기 모델 테스트.

골든 대상 표 (S1, golden_s1.sps 의 RELIABILITY 4개)
- reliability#<i>/reliability_statistics#1, reliability#<i>/item_total_statistics#1: 모든 셀 대조
  (uncovered_expected 로 빈 셀이 없음을 확인, EXCLUDED 없음).
- reliability#<i>/case_processing_summary#1: cronbach_alpha 결과에 없는 표라 대조 대상이 아니다.
  다만 유효 케이스 N 은 표본의 n 과 직접 비교한다.
- 그 밖의 S1·S2 기대 표: 이 티켓의 대상이 아님 (각 통계 티켓의 테스트가 대조).
"""

from __future__ import annotations

import json

import numpy as np
import pytest

from dataprep import (
    AnalysisSample,
    ChangeLog,
    DataprepError,
    Dataset,
    SampleRefusal,
    apply,
    read_sav,
    step_export,
    suggest_roles,
)
from golden_runner import SYN, assert_golden, assert_valid_result, expected_cell, load_expected, uncovered_expected
from statcore.context import make_context
from statcore.reliability import cronbach_alpha

SYN_A = SYN / "s1" / "syn_a.sav"


def _syn_a():
    upload, raw = read_sav(SYN_A)
    log = ChangeLog(raw, operator="test")
    for name, sug in suggest_roles(raw).items():
        if sug["role"] != "other":
            log.set_role(name, sug["role"])
        if sug["role"] == "item":
            log.set_scale(name, sug["scale_min"], sug["scale_max"])
    log.set_reverse("xa3", True, reason="역문항")
    log.set_reverse("m4", True, reason="역문항")
    return upload, raw, log


# (기대 표 번호, 문항, 결과 행 이름 → 기대 행 이름, reverse 를 쓸지)
GOLDEN_RUNS = [
    (1, ["xa1", "xa2", "xa3", "xa4"], {"xa3": "xa3r"}, True),
    (2, ["xa1", "xa2", "xa3", "xa4"], {}, False),  # 역문항을 뒤집지 않은 원값
    (3, ["xc1", "xc2", "xc3"], {}, True),
    (4, ["m1", "m2", "m3", "m4", "m5"], {"m4": "m4r"}, True),
]
ITEM_COLS = {
    "scale_mean_if_deleted": "항목 삭제 시 척도 평균",
    "scale_variance_if_deleted": "항목 삭제 시 척도 분산",
    "corrected_item_total_r": "수정된 항목 총계 상관",
    "alpha_if_deleted": "항목 삭제 시 Cronbach의 알파",
}
EXCLUDED: list = []  # 대상 표에서 제외한 셀 없음


@pytest.mark.parametrize("index, names, rename, use_reverse", GOLDEN_RUNS)
def test_item_matrix_feeds_cronbach_alpha_golden(index, names, rename, use_reverse):
    expected = load_expected("s1")
    _, raw, log = _syn_a()
    snap = apply(raw, log)
    sample = AnalysisSample.confirm(snap)
    assert sample.ok
    assert sample.n == expected_cell(
        expected, f"reliability#{index}/case_processing_summary#1", ["케이스", "유효함"], ["N"]
    )
    m = sample.item_matrix(names)
    assert m.values.shape == (320, len(names))
    lo, hi = m.common_scale()
    reverse = m.reverse if use_reverse else ()
    result = cronbach_alpha(
        make_context(sample.n, sample_hash=sample.sample_hash),
        m.as_dict(),
        reverse=reverse,
        scale_min=lo,
        scale_max=hi,
    )
    assert_valid_result(result)
    assert result["status"] == "ok"
    assert result["inputs"]["sample_hash"] == sample.sample_hash

    stats = f"reliability#{index}/reliability_statistics#1"
    items = f"reliability#{index}/item_total_statistics#1"
    mapping = [
        (("reliability", ["scale"], "alpha"), (stats, [], ["Cronbach의 알파"])),
        (("reliability", ["scale"], "n_items"), (stats, [], ["항목의 N"])),
    ]
    for name in names:
        for col, exp_col in ITEM_COLS.items():
            mapping.append((("item_total", [name], col), (items, [rename.get(name, name)], [exp_col])))
    assert_golden(result, mapping, expected)
    assert uncovered_expected(expected, [stats, items], mapping) == EXCLUDED
    assert len(mapping) == 2 + 4 * len(names)


def test_reverse_flag_is_metadata_only():
    _, raw, log = _syn_a()
    snap = apply(raw, log)
    sample = AnalysisSample.confirm(snap)
    m = sample.item_matrix(["xa1", "xa3"])
    assert m.reverse == ("xa3",)
    assert np.array_equal(m.values[:, 1], np.asarray(raw.column("xa3")))  # 원값 그대로
    # reverse 를 켜기 전과 표본(포함 행)이 같다
    kept = [e for e in log.to_list() if e["op"] != "set_reverse"]
    log2 = ChangeLog.from_list([e | {"seq": i} for i, e in enumerate(kept, start=1)], raw)
    sample2 = AnalysisSample.confirm(apply(raw, log2))
    assert sample2.row_ids == sample.row_ids
    assert np.array_equal(sample2.item_matrix(["xa1", "xa3"]).values, m.values)


def test_sample_is_frozen_and_returns_copies():
    _, raw, log = _syn_a()
    sample = AnalysisSample.confirm(apply(raw, log))
    col = sample.column("gender")
    col[:] = 0
    assert sample.column("gender")[0] != 0
    m = sample.item_matrix(["xa1"])
    with pytest.raises(ValueError):
        m.values[0, 0] = 99
    assert sample.column("nrm1").shape == (320,)  # role other 도 숫자이면 읽을 수 있음
    with pytest.raises(DataprepError) as e:
        sample.item_matrix(["gender"])
    assert e.value.code == "not_item"


def test_sample_hash_depends_on_rows_and_snapshot():
    _, raw, log = _syn_a()
    s1 = AnalysisSample.confirm(apply(raw, log))
    s1b = AnalysisSample.confirm(apply(raw, ChangeLog.from_list(log.to_list())))
    assert s1.sample_hash == s1b.sample_hash
    log.exclude_row(5, "불성실 응답")
    s2 = AnalysisSample.confirm(apply(raw, log))
    assert s2.n == 319 and 5 not in s2.row_ids and s2.sample_hash != s1.sample_hash


def small() -> Dataset:
    return Dataset(
        {
            "a1": [1.0, 2.0, 6.0, None, 3.0],
            "a2": [1.0, "x", 2.0, 2.0, 3.0],
            "a3": [1.0, 2.0, 3.0, 4.0, 5.0],
            "g": [1.0, 2.0, None, 1.0, 2.0],
            "memo": [None, None, None, None, "자유"],
        },
        codebook={
            "a1": {"role": "item", "scale_min": 1, "scale_max": 5},
            "a2": {"role": "item", "scale_min": 1, "scale_max": 5},
            "a3": {"role": "item"},  # 척도 없음
            "g": {"role": "demographic"},
        },
    )


def test_confirm_refuses_with_precise_list():
    raw = small()
    refusal = AnalysisSample.confirm(apply(raw, ChangeLog(raw)))
    assert isinstance(refusal, SampleRefusal) and not refusal.ok
    assert list(refusal.offenses) == [
        {"problem": "out_of_range", "column": "a1", "row_id": 3, "value": 6.0},
        {"problem": "missing", "column": "a1", "row_id": 4, "value": None},
        {"problem": "non_numeric", "column": "a2", "row_id": 2, "value": "x"},
        {"problem": "item_without_scale", "column": "a3", "row_id": None, "value": None},
        {"problem": "missing", "column": "g", "row_id": 3, "value": None},
    ]


def test_confirm_after_fixes():
    raw = small()
    log = ChangeLog(raw, operator="검토자")
    log.exclude_row(3, "척도 밖 값")
    log.exclude_row(4, "결측")
    log.set_value(2, "a2", "x", 2, reason="원 설문지 확인")
    log.set_scale("a3", 1, 5)
    sample = AnalysisSample.confirm(apply(raw, log))
    assert sample.ok and sample.row_ids == (1, 2, 5) and sample.n == 3
    assert sample.column("a2").tolist() == [1.0, 2.0, 3.0]
    assert sample.column("g").tolist() == [1.0, 2.0, 2.0]
    with pytest.raises(DataprepError) as e:
        sample.column("memo")  # role other, 결측이 있음
    assert e.value.code == "column_not_numeric"
    assert [c["row_id"] for c in e.value.details["cells"]] == [1, 2, 5]  # 결측 2개 + '자유' 
    with pytest.raises(DataprepError) as e:
        sample.item_matrix(["a1", "a3", "a1"])
    assert e.value.code == "duplicate_items"


def test_confirm_numeric_text_and_empty():
    ds = Dataset({"a1": ["1", "2"]}, codebook={"a1": {"role": "item", "scale_min": 1, "scale_max": 5}})
    sample = AnalysisSample.confirm(apply(ds, []))
    assert sample.column("a1").tolist() == [1.0, 2.0]
    log = ChangeLog(ds)
    log.exclude_row(1, "x")
    log.exclude_row(2, "y")
    refusal = AnalysisSample.confirm(apply(ds, log))
    assert refusal.offenses[0]["problem"] == "empty_sample"


def test_mixed_scales():
    ds = Dataset(
        {"a1": [1.0, 2.0], "b1": [1.0, 7.0]},
        codebook={"a1": {"role": "item", "scale_min": 1, "scale_max": 5},
                  "b1": {"role": "item", "scale_min": 1, "scale_max": 7}},
    )
    m = AnalysisSample.confirm(apply(ds, [])).item_matrix(["a1", "b1"])
    with pytest.raises(DataprepError) as e:
        m.common_scale()
    assert e.value.code == "mixed_scales"


def test_step_export_sheets():
    upload, raw, log = _syn_a()
    log.exclude_row(2, "중복 응답")
    snap = apply(raw, log)
    sample = AnalysisSample.confirm(snap)
    sheets = step_export(
        snap, log,
        {"raw_sha256": upload.sha256, "sample_hash": sample.sample_hash, "created_at": "2026-11-29T00:00:00Z"},
    )
    assert list(sheets) == ["data", "codebook", "changelog", "meta"]
    data = sheets["data"]
    assert data[0][:3] == ["row_id", "제외 사유", "id"] and len(data) == 321
    assert data[2][:3] == [2, "중복 응답", 2.0]
    cb = sheets["codebook"]
    assert cb[0][0] == "변수" and len(cb) == 33
    assert cb[[r[0] for r in cb].index("xa3")][2:6] == ["item", 1.0, 7.0, True]
    lg = sheets["changelog"]
    assert len(lg) == len(log) + 1 and lg[-1][1] == "exclude_row" and lg[-1][3] == "중복 응답"
    assert json.loads(lg[-1][4]) == {"row_id": 2}
    meta = dict(sheets["meta"][1:])
    assert meta["snapshot_hash"] == snap.snapshot_hash
    assert meta["raw_sha256"] == upload.sha256 and meta["created_at"] == "2026-11-29T00:00:00Z"
    assert meta["excluded_rows"] == 1 and meta["rows"] == 320
    json.dumps(sheets, ensure_ascii=False)  # 일반 리스트·값만 있음
    with pytest.raises(DataprepError) as e:
        step_export(snap, log, {"snapshot_hash": "x"})
    assert e.value.code == "meta_key_conflict"
    with pytest.raises(DataprepError) as e:
        step_export(snap, log.to_list()[:-1])
    assert e.value.code == "changelog_mismatch"
