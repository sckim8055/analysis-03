"""회귀·매개 골든 테스트 도우미 (T-10/T-11).

- golden_s1.sps 의 COMPUTE/AGGREGATE 와 같게 만든 중심화 변수, 곱항, 더미.
- PROCESS 기대값(expected_process.json) 읽기와 PROCESS 식 4자리 표시 ``process_fmt``.
"""

from __future__ import annotations

import json
import math
from functools import cache

import numpy as np

from golden_data import raw, scores
from golden_runner import SYN


def _center(x: np.ndarray) -> np.ndarray:
    # AGGREGATE /BREAK=one /m=MEAN(x) 후 COMPUTE cx = x - m.
    return x - x.sum() / x.shape[0]


def s1_moderation_variables() -> dict[str, np.ndarray]:
    """S1 조절 위계적 회귀용 변수 (.sps 의 E 절)::

        COMPUTE cxa = xa - mxa.   COMPUTE cwv = wv - mwv.   COMPUTE cmed = med - mmed.
        COMPUTE cmedwv = cmed * cwv.   COMPUTE gdum = gender - 1.   COMPUTE cxag = cxa * gdum.
    """
    sc = scores("s1")
    gender = raw("s1")["gender"]
    cxa = _center(sc["xa"])
    cwv = _center(sc["wv"])
    cmed = _center(sc["med"])
    gdum = gender - 1.0
    return {
        "cxa": cxa,
        "cwv": cwv,
        "cmed": cmed,
        "cmedwv": cmed * cwv,
        "gdum": gdum,
        "cxag": cxa * gdum,
        "yv": sc["yv"],
        "med": sc["med"],
    }


# ---------------------------------------------------------------------------
# PROCESS
# ---------------------------------------------------------------------------


@cache
def _process(set_name: str) -> dict:
    path = SYN / set_name / "expected_process.json"
    return json.loads(path.read_text(encoding="utf-8"))


def process_run(set_name: str, index: int) -> dict:
    """PROCESS 실행 (index 는 .sps 의 process 명령 순서, 1부터)."""
    runs = [r for r in _process(set_name)["runs"] if r["index"] == index]
    assert len(runs) == 1, (set_name, index)
    return runs[0]


def process_block(run: dict, section: str, heading: str, occurrence: int = 1) -> dict:
    blocks = [
        b
        for b in run["blocks"]
        if b["section"] == section and b["heading"] == heading and b["occurrence"] == occurrence
    ]
    assert len(blocks) == 1, (run["index"], section, heading, occurrence)
    return blocks[0]


def process_text(block: dict, label: str | None, col: str) -> str:
    """블록에서 (행 라벨, 열) 의 출력 토큰."""
    rows = [r for r in block["rows"] if r["label"] == label]
    assert len(rows) == 1, (block["heading"], label)
    return rows[0]["text"][block["header"].index(col)]


def process_fmt(x: float) -> str:
    """PROCESS 출력처럼 소수 넷째 자리까지, 정수부 0 은 생략 (``.0252``, ``-.0015``, ``3.9643``)."""
    x = float(x)
    if not math.isfinite(x):
        raise ValueError(f"유한한 수가 아님: {x!r}")
    text = f"{x:.4f}"
    if text.startswith("0."):
        return text[1:]
    if text.startswith("-0."):
        return "-" + text[2:]
    return text
