"""골든 테스트용 합성 데이터 읽기와 척도 점수 계산 (golden_s1.sps, golden_s2.sps 와 같게).

.sav 는 pyreadstat 로 dict 형식으로 읽는다 (pandas 없음).
"""

from __future__ import annotations

from functools import cache

import numpy as np
import pyreadstat

from golden_runner import SYN
from statcore.scores import scale_score

SAV = {"s1": SYN / "s1" / "syn_a.sav", "s2": SYN / "s2" / "syn_b.sav"}

# .sps 의 COMPUTE … MEAN(…) 정의. (문항 목록, 역문항, 척도 최소, 척도 최대)
# S1: COMPUTE xa3r = 8 - xa3. / COMPUTE m4r = 8 - m4. (7점 척도: 1 + 7 - x)
SCORES = {
    "s1": {
        "xa": (("xa1", "xa2", "xa3", "xa4"), ("xa3",), 1, 7),
        "xb": (("xb1", "xb2", "xb3", "xb4"), (), 1, 7),
        "xc": (("xc1", "xc2", "xc3"), (), 1, 7),
        "med": (("m1", "m2", "m3", "m4", "m5"), ("m4",), 1, 7),
        "wv": (("w1", "w2", "w3", "w4"), (), 1, 7),
        "yv": (("y1", "y2", "y3", "y4", "y5"), (), 1, 7),
    },
    "s2": {
        "pv": (("p1", "p2", "p3", "p4"), (), 1, 5),
        "qv": (("q1", "q2", "q3", "q4"), (), 1, 5),
        "ybv": (("yb1", "yb2", "yb3"), (), 1, 5),
    },
}


@cache
def _raw(set_name: str) -> dict[str, np.ndarray]:
    data, _meta = pyreadstat.read_sav(str(SAV[set_name]), output_format="dict")
    return {name: np.asarray(values, dtype=np.float64) for name, values in data.items()}


def raw(set_name: str) -> dict[str, np.ndarray]:
    """원자료 {변수: float64 배열} (호출마다 복사본)."""
    return {name: arr.copy() for name, arr in _raw(set_name).items()}


def scores(set_name: str) -> dict[str, np.ndarray]:
    """.sps 와 같은 정의로 계산한 척도 점수 (DESCRIPTIVES 순서)."""
    data = raw(set_name)
    out = {}
    for name, (items, reverse, lo, hi) in SCORES[set_name].items():
        out[name] = scale_score({i: data[i] for i in items}, reverse, lo, hi)
    return out
