"""runner 테스트 공통 도구 (T-34).

- golden_sample(set_name): 골든 .sav 파일에서 시작하는 분석 표본
  (dataprep.read_sav → suggest_roles 로 역할·척도 → ChangeLog → AnalysisSample.confirm).
  S2 는 .sps 의 ``RECODE g3 (1=1) (ELSE=2) INTO g2`` 를 dataprep 의 recode_to_new_column 으로 만든다.
- SCORES: .sps 의 COMPUTE … MEAN(…) 과 같은 점수 정의 (repro 와 같은 목록 형식).
- ALIASES: 별칭이 골든 신택스의 이름과 같은 AliasMap (역문항 xa3 → xa3r, m4 → m4r).
- part_view(result, i, rename): 결과에서 i 번째 부분(표 id 앞의 ``p<i>_``)만 꺼내 접두어를 뗀 보기.
  i 가 None 이면 접두어 없는 결과 전체. rename 은 행 이름 바꾸기 (우리 이름 → 골든 이름).
  기존 엔진 테스트의 mapping 함수(우리 표 id 가 접두어 없는 이름)를 그대로 쓰기 위한 것.
"""

from __future__ import annotations

from functools import cache

from dataprep import AnalysisSample, ChangeLog, apply, read_sav, suggest_roles
from golden_runner import SYN
from repro.aliases import AliasMap
from repro_fixtures import GOLDEN_S1, GOLDEN_S2, golden_commands, normalize

SAV = {"s1": SYN / "s1" / "syn_a.sav", "s2": SYN / "s2" / "syn_b.sav"}
GOLDEN_SPS = {"s1": GOLDEN_S1, "s2": GOLDEN_S2}

SCORES = {
    "s1": [
        {"name": "xa", "items": ["xa1", "xa2", "xa3", "xa4"], "reverse": ["xa3"]},
        {"name": "xb", "items": ["xb1", "xb2", "xb3", "xb4"], "reverse": []},
        {"name": "xc", "items": ["xc1", "xc2", "xc3"], "reverse": []},
        {"name": "med", "items": ["m1", "m2", "m3", "m4", "m5"], "reverse": ["m4"]},
        {"name": "wv", "items": ["w1", "w2", "w3", "w4"], "reverse": []},
        {"name": "yv", "items": ["y1", "y2", "y3", "y4", "y5"], "reverse": []},
        {"name": "xall", "items": ["xa1", "xa2", "xa3", "xa4", "xb1", "xb2", "xb3", "xb4", "xc1", "xc2", "xc3"],
         "reverse": ["xa3"]},
    ],
    "s2": [
        {"name": "pv", "items": ["p1", "p2", "p3", "p4"], "reverse": []},
        {"name": "qv", "items": ["q1", "q2", "q3", "q4"], "reverse": []},
        {"name": "ybv", "items": ["yb1", "yb2", "yb3"], "reverse": []},
    ],
}
REVERSED_ALIAS = {"s1": {"xa3": "xa3r", "m4": "m4r"}, "s2": {}}


@cache
def golden_sample(set_name: str) -> AnalysisSample:
    _upload, raw = read_sav(SAV[set_name])
    log = ChangeLog(raw, operator="test")
    for name, sug in suggest_roles(raw).items():
        if sug["role"] != "other":
            log.set_role(name, sug["role"])
        if sug["role"] == "item":
            log.set_scale(name, sug["scale_min"], sug["scale_max"])
    if set_name == "s2":
        # RECODE g3 (1=1) (ELSE=2) INTO g2. (g3 의 값은 1, 2, 3)
        log.recode_to_new_column("g3", "g2", {1.0: 1.0, 2.0: 2.0, 3.0: 2.0}, {})
    sample = AnalysisSample.confirm(apply(raw, log))
    assert sample.ok, sample
    return sample


@cache
def aliases(set_name: str) -> AliasMap:
    sample = golden_sample(set_name)
    return AliasMap({c: c for c in sample.names}, REVERSED_ALIAS[set_name],
                    {s["name"]: s["name"] for s in SCORES[set_name]})


@cache
def golden_syntax(set_name: str) -> tuple[str, ...]:
    return tuple(normalize(c) for c in golden_commands(GOLDEN_SPS[set_name]))


def part_view(result: dict, index: int | None = None, rename: dict | None = None) -> dict:
    """index 번째 부분의 표만 담은 결과 보기 (get_cell·mapping 함수에 넘길 수 있는 dict)."""
    rename = rename or {}
    prefix = "" if index is None else f"p{index}_"
    tables = []
    for table in result["tables"]:
        if index is not None and not table["id"].startswith(prefix):
            continue
        if index is None and table["id"].startswith("p") and "_" in table["id"] and table["id"].split("_")[0][1:].isdigit():
            raise AssertionError(f"부분 결과에 index 없이 접근: {table['id']}")
        cells = [{**c, "row": [rename.get(x, x) for x in c["row"]]} for c in table["cells"]]
        tables.append({**table, "id": table["id"][len(prefix):], "cells": cells})
    assert tables, f"부분 {index} 의 표가 없음"
    return {**result, "tables": tables}
