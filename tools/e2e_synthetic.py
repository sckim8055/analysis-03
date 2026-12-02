"""연기 시험(web/e2e)용 합성 자료와 기대값 (T-56). 실제 자료 없음 — 저장소의 합성 골든셋 syn_a.sav 에서 만든다.

사용법 (저장소 루트에서; 결과 파일은 저장소 밖 폴더에 — .sav 는 golden/synthetic/ 밖에 커밋할 수 없음):
    uv run python tools/e2e_synthetic.py spec golden/synthetic/s1/syn_a.sav OUT.e2e.json
    uv run python tools/e2e_synthetic.py wide OUT_DIR      # OUT_DIR/syn_wide.sav (320 × 80) + syn_wide.sav.e2e.json

- ``spec``: 자료에서 연기 시험의 기대값을 계산해 JSON 으로 쓴다 — 행 수, 문항(이름 = 접두어 + 숫자, 값이 1~7 의 정수인
  열) 수와 척도(접두어) 목록, 역코딩 후보 (같은 척도의 나머지 문항 평균과 Pearson 상관이 음수인 문항; dataprep.detect 와
  같은 규칙), 작은 집단 (범주형 열의 범주 가운데 30 명 미만; 서버 기본 SMALL_GROUP_DEFAULT).
- ``wide``: syn_a 의 32 열에 합성 열 48 개를 더해 320 × 80 자료를 만든다 — 연속형 보조 변수 ``aux01..aux30`` (정규 난수),
  1~5 리커트 척도 ``z1..z12`` (한 요인 + 잡음; 역문항 없음), 범주형 ``dept`` (5 범주, 모두 30 명 이상), 연속형
  ``score1..score5``. 시드 고정 (같은 파일). 값 이름표·변수 이름표는 syn_a 의 것을 그대로 둔다.

웹 연기 시험은 ``ANALYSIS03_E2E_SAV=<파일>`` 이면 ``<파일>.e2e.json`` 의 기대값을 쓴다 (web/e2e/flowSteps.ts).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np

ITEM_RE = re.compile(r"^([a-z]+)(\d+)$")
SMALL_GROUP = 30
CATEGORICAL_MAX_LEVELS = 10


def _items(data: dict) -> dict[str, list[str]]:
    scales: dict[str, list[str]] = {}
    for name, values in data.items():
        m = ITEM_RE.match(name)
        if m is None:
            continue
        arr = np.asarray([np.nan if v is None else v for v in values], dtype=float)
        ok = arr[~np.isnan(arr)]
        if ok.size and np.all(ok == np.round(ok)) and ok.min() >= 1 and ok.max() <= 7:
            scales.setdefault(m.group(1), []).append(name)
    return {k: v for k, v in scales.items() if len(v) >= 2}


def spec_of(data: dict, meta=None) -> dict:
    n = len(next(iter(data.values())))
    scales = _items(data)
    reverse: list[str] = []
    for items in scales.values():
        x = np.asarray([data[i] for i in items], dtype=float)
        for k, name in enumerate(items):
            rest = np.delete(x, k, axis=0).mean(axis=0)
            if np.corrcoef(x[k], rest)[0, 1] < 0:
                reverse.append(name)
    small: dict[str, int] = {}
    item_names = {i for v in scales.values() for i in v}
    for name, values in data.items():
        if name in item_names or name == "id":
            continue
        arr = [v for v in values if v is not None]
        levels = set(arr)
        if 2 <= len(levels) <= CATEGORICAL_MAX_LEVELS and all(float(v).is_integer() for v in levels):
            counts = [arr.count(v) for v in levels]
            k = sum(1 for c in counts if c < SMALL_GROUP)
            if k:
                small[name] = k
    return {"rows": n, "columns": len(data), "items": sum(len(v) for v in scales.values()),
            "scales": sorted(scales), "reverse": reverse, "small_groups": small}


def _read(path: str):
    import pyreadstat

    return pyreadstat.read_sav(path, output_format="dict")


def make_wide(src: str) -> tuple[dict, object]:
    data, meta = _read(src)
    n = len(data["id"])
    rng = np.random.default_rng(56)
    out = dict(data)
    for j in range(1, 31):
        out[f"aux{j:02d}"] = list(np.round(rng.normal(50, 10, n), 3))
    factor = rng.normal(0, 1, n)
    for j in range(1, 13):
        raw = 3 + 0.9 * factor + rng.normal(0, 0.8, n)
        out[f"z{j}"] = list(np.clip(np.round(raw), 1, 5).astype(float))
    out["dept"] = list(rng.permutation(np.repeat(np.arange(1, 6, dtype=float), n // 5)))
    for j in range(1, 6):
        out[f"score{j}"] = list(np.round(rng.normal(100, 15, n), 2))
    assert len(out) == 80, len(out)
    return out, meta


def write_sav(data: dict, meta, path: str) -> None:
    import pandas as pd  # pyreadstat 의 쓰기는 DataFrame 을 받는다 (pyreadstat 의 의존성; 이 도구만 씀)
    import pyreadstat

    df = pd.DataFrame({k: pd.Series(v, dtype="float64") for k, v in data.items()})
    labels = [meta.column_names_to_labels.get(c) if c in meta.column_names_to_labels else None for c in df.columns]
    pyreadstat.write_sav(df, path, column_labels=labels,
                         variable_value_labels=dict(meta.variable_value_labels))


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[0] == "spec":
        data, meta = _read(argv[1])
        Path(argv[2]).write_text(json.dumps(spec_of(data, meta), ensure_ascii=False, indent=2) + "\n", "utf-8")
        return 0
    if len(argv) == 2 and argv[0] == "wide":
        out_dir = Path(argv[1])
        out_dir.mkdir(parents=True, exist_ok=True)
        src = str(Path(__file__).resolve().parents[1] / "golden" / "synthetic" / "s1" / "syn_a.sav")
        data, meta = make_wide(src)
        sav = out_dir / "syn_wide.sav"
        write_sav(data, meta, str(sav))
        back, _ = _read(str(sav))
        Path(str(sav) + ".e2e.json").write_text(json.dumps(spec_of(back), ensure_ascii=False, indent=2) + "\n",
                                                "utf-8")
        print(sav)
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
