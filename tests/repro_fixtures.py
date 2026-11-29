"""repro 테스트 공통 도구 (T-19).

- golden_commands(path): 골든 .sps 를 명령 목록으로 (주석 줄은 버림, 줄 끝 마침표로 끝냄).
  골든 파일의 주석은 '* A1. …' 처럼 마침표를 담고 있어 repro.check 의 엄격한 분할기로는
  읽을 수 없으므로 여기서 따로 단순하게 나눈다.
- normalize(cmd): 공백 접기, 줄바꿈 무시, 따옴표 밖 대문자화 (키워드 대소문자 무시).
- small_sample(...): 메모리에서 만든 작은 분석 표본 (한글 라벨·값 라벨 포함).
"""

from __future__ import annotations

from pathlib import Path

from dataprep import AnalysisSample, Dataset, apply

ROOT = Path(__file__).resolve().parents[1]
GOLDEN_S1 = ROOT / "golden" / "synthetic" / "s1" / "golden_s1.sps"
GOLDEN_S2 = ROOT / "golden" / "synthetic" / "s2" / "golden_s2.sps"


def golden_commands(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8-sig")
    commands: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        if not current and (line.strip() == "" or line.lstrip().startswith("*")):
            continue
        current.append(line)
        if line.rstrip().endswith("."):
            commands.append("\n".join(current))
            current = []
    assert not current, current
    return commands


def normalize(cmd: str) -> str:
    out: list[str] = []
    quote = None
    for ch in " ".join(cmd.split()):
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
            out.append(ch)
        else:
            out.append(ch.upper())
    return "".join(out)


def small_sample(names=None, labels=None, value_labels=None, n=6):
    """문항 4개(1~5점, q3 역문항), 성별(1/2), 연령대(1~3), 점수용 열 하나의 작은 표본."""
    names = names or ["q1", "q2", "q3", "q4", "gender", "age"]
    q = [
        [1.0, 2.0, 3.0, 4.0, 5.0, 3.0],
        [2.0, 2.0, 4.0, 5.0, 4.0, 1.0],
        [5.0, 4.0, 2.0, 1.0, 2.0, 3.0],
        [1.0, 3.0, 3.0, 5.0, 4.0, 2.0],
    ]
    gender = [1.0, 2.0, 1.0, 2.0, 1.0, 2.0]
    age = [1.0, 2.0, 3.0, 1.0, 2.0, 3.0]
    cols = dict(zip(names, [*q, gender, age]))
    labels = labels or {}
    value_labels = value_labels or {}
    codebook = {}
    for i, name in enumerate(names):
        if i < 4:
            codebook[name] = {"role": "item", "scale_min": 1.0, "scale_max": 5.0, "reverse": i == 2,
                              "label": labels.get(name), "value_labels": value_labels.get(name, {})}
        else:
            codebook[name] = {"role": "demographic", "label": labels.get(name),
                              "value_labels": value_labels.get(name, {})}
    ds = Dataset(cols, codebook=codebook)
    sample = AnalysisSample.confirm(apply(ds, []))
    assert sample.ok
    return sample
