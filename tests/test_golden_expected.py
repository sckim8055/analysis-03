"""골든 기대값 JSON(golden/synthetic/s*/expected_*.json) 검사.

tools/golden/extract_spv.py 가 .spv 에서 뽑아 커밋한 JSON 만 읽는다.
pspp-output 이나 .spv 파일은 필요 없다 (CI 에서도 실행됨).

- 파일 존재, JSON 파싱, schema 태그, 표 id 유일, 모든 숫자 유한
- 개인 정보(개인 폴더 경로·이름) 문자열 없음
- PROCESS 실행 수와 리뷰어가 출력에서 읽은 기준값(앵커)
- display 가 있는 SPSS 셀: value 를 display 의 소수 자릿수로 반올림하면 display 와
  마지막 자리 1 단위 안에서 같아야 함 (전체 정밀도 값이 맞는 셀에 붙었는지 독립 확인)
"""

import json
import math
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SYN = ROOT / "golden" / "synthetic"
SETS = ("s1", "s2")

SPSS_FILES = {s: SYN / s / "expected_spss.json" for s in SETS}
PROCESS_FILES = {s: SYN / s / "expected_process.json" for s in SETS}
ALL_FILES = list(SPSS_FILES.values()) + list(PROCESS_FILES.values())

# .spv 의 로그·노트 표에 들어 있는 개인 폴더 경로의 조각 (JSON 에 있으면 안 됨).
# 사람 이름은 저장소에 적지 않는다(코드 포인트로도). 경로의 일반 표지와 Windows 경로 패턴만 검사한다.
_PRIVATE_CODEPOINTS = (
    (0xB0B4, 0x20, 0xB4DC, 0xB77C, 0xC774, 0xBE0C),
    (0x50, 0x61, 0x70, 0x65, 0x72, 0x73),
    (0x73, 0x76, 0x75),
    (0x47, 0x3A, 0x5C),
    (0x4F, 0x74, 0x68, 0x65, 0x72, 0x73, 0x5C),
)
PRIVATE_STRINGS = tuple("".join(map(chr, cps)) for cps in _PRIVATE_CODEPOINTS)
# 드라이브 문자로 시작하는 Windows 경로 (예: C:\...)
WINDOWS_PATH_RE = re.compile(r"\b[A-Za-z]:\\")

DECIMAL_RE = re.compile(r"-?(?:\d+\.?\d*|\.\d+)")


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def spss() -> dict[str, dict]:
    return {s: _load(p) for s, p in SPSS_FILES.items()}


@pytest.fixture(scope="module")
def process() -> dict[str, dict]:
    return {s: _load(p) for s, p in PROCESS_FILES.items()}


def _walk_numbers(obj):
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _walk_numbers(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_numbers(v)


# ----------------------------------------------------------------------
# 형식
# ----------------------------------------------------------------------


@pytest.mark.parametrize("path", ALL_FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_file_exists_and_parses(path: Path) -> None:
    assert path.is_file(), f"{path} 가 없습니다"
    raw = path.read_bytes()
    assert raw.endswith(b"\n") and not raw.endswith(b"\n\n"), "끝 줄바꿈은 하나여야 합니다"
    assert b"\r\n" not in raw
    # NaN/Infinity 같은 비표준 토큰이 있으면 여기서 실패한다.
    json.loads(raw.decode("utf-8"), parse_constant=lambda c: pytest.fail(f"비표준 숫자 {c}"))


def test_schema_tags(spss, process) -> None:
    for s in SETS:
        assert spss[s]["schema"] == "golden-spss/1"
        assert process[s]["schema"] == "golden-process/1"
        assert spss[s]["source"] == f"golden_{s}_result.spv"
        assert process[s]["source"] == f"golden_{s}_result.spv"


def test_spss_ids_unique_and_well_formed(spss) -> None:
    for s in SETS:
        ids = [t["id"] for t in spss[s]["tables"]]
        assert len(ids) == len(set(ids)), f"{s}: 표 id 중복"
        for t in spss[s]["tables"]:
            assert re.fullmatch(r"[0-9a-z_]+#\d+/[0-9a-z_]+#\d+", t["id"]), t["id"]
            assert t["command_index"] >= 1 and t["subtype_index"] >= 1
            for c in t["cells"]:
                assert set(c) >= {"row", "col", "layer", "value", "exact"}
                assert all(isinstance(x, str) for x in c["row"] + c["col"] + c["layer"])
                assert isinstance(c["value"], (int, float)) and not isinstance(c["value"], bool)


def test_all_numbers_finite(spss, process) -> None:
    for s in SETS:
        for data in (spss[s], process[s]):
            for x in _walk_numbers(data):
                assert math.isfinite(x)


def test_process_blocks_well_formed(process) -> None:
    for s in SETS:
        for run in process[s]["runs"]:
            seen = set()
            for b in run["blocks"]:
                key = (b["section"], b["heading"], b["occurrence"])
                assert key not in seen, f"{s} run {run['index']}: {key} 중복"
                seen.add(key)
                assert b["rows"], "행이 없는 블록"
                for row in b["rows"]:
                    assert len(row["values"]) == len(row["text"]) == len(b["header"])
                    assert row["values"] == [float(t) for t in row["text"]]
                boot = any(h in ("BootSE", "BootLLCI", "BootULCI") for h in b["header"])
                assert b.get("bootstrap", False) == boot


def test_process_no_unparsed_numeric_lines(process) -> None:
    """파싱 못 한 줄에 4자리 소수가 있으면 안 된다."""
    for s in SETS:
        for run in process[s]["runs"]:
            for line in run.get("unparsed", []):
                assert not re.search(r"\.\d{4}\b", line), f"{s} run {run['index']}: {line!r}"


# ----------------------------------------------------------------------
# 개인 정보
# ----------------------------------------------------------------------


@pytest.mark.parametrize("path", ALL_FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_no_private_strings(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    for s in PRIVATE_STRINGS:
        assert s not in text, f"{path.name} 에 개인 정보 문자열 {s!r} 가 있습니다"
    # JSON 안에서 역슬래시는 '\\' 로 쓰이므로 해석한 문자열 값도 검사한다.
    def strings(obj):
        if isinstance(obj, str):
            yield obj
        elif isinstance(obj, dict):
            for k, v in obj.items():
                yield k
                yield from strings(v)
        elif isinstance(obj, list):
            for v in obj:
                yield from strings(v)

    for value in strings(json.loads(text)):
        for s in PRIVATE_STRINGS:
            assert s not in value, f"{path.name}: {value!r}"
        assert not WINDOWS_PATH_RE.search(value), f"{path.name}: 파일 경로 {value!r}"


# ----------------------------------------------------------------------
# PROCESS 앵커
# ----------------------------------------------------------------------


def _run(process, s: str, index: int) -> dict:
    runs = process[s]["runs"]
    assert runs[index - 1]["index"] == index
    return runs[index - 1]


def _blocks(run: dict, section: str, heading: str) -> list[dict]:
    return [b for b in run["blocks"] if b["section"] == section and b["heading"] == heading]


def _row(block: dict, label) -> dict:
    rows = [r for r in block["rows"] if r["label"] == label]
    assert len(rows) == 1, f"행 {label!r} 가 {len(rows)}개"
    return rows[0]


def _cell(block: dict, label, column: str) -> str:
    return _row(block, label)["text"][block["header"].index(column)]


def test_process_run_counts(process) -> None:
    assert len(process["s1"]["runs"]) == 26
    assert len(process["s2"]["runs"]) == 4
    for s in SETS:
        assert [r["index"] for r in process[s]["runs"]] == list(range(1, len(process[s]["runs"]) + 1))


def test_process_commands_match_sps(process) -> None:
    for s in SETS:
        sps = (SYN / s / f"golden_{s}.sps").read_text(encoding="utf-8-sig")
        flat = " ".join(sps.split())
        for run in process[s]["runs"]:
            assert run["command"].lower().startswith("process ")
            assert run["command"] in flat
            assert f"/model={run['model']}" in run["command"]


def test_s1_run1_anchors(process) -> None:
    run = _run(process, "s1", 1)
    assert run["model"] == 4 and run["n"] == 320
    assert run["command"] == (
        "process y=yv /x=xa /m=med /cov=xb xc /model=4 /total=1 /normal=1 /stand=1 "
        "/boot=5000 /seed=20261129."
    )
    (model,) = _blocks(run, "OUTCOME VARIABLE: med", "Model")
    assert _cell(model, "xa", "coeff") == ".3902"
    assert _cell(model, "xa", "se") == ".0490"
    assert _cell(model, "xa", "t") == "7.9617"
    assert _row(model, "xa")["values"][:3] == [0.3902, 0.0490, 7.9617]
    (summary,) = _blocks(run, "OUTCOME VARIABLE: med", "Model Summary")
    assert summary["occurrence"] == 1
    assert _cell(summary, None, "R") == ".5489"
    assert _cell(summary, None, "R-sq") == ".3012"
    assert _cell(summary, None, "F") == "45.4094"

    section = "TOTAL, DIRECT, AND INDIRECT EFFECTS OF X ON Y"
    (ind,) = _blocks(run, section, "Indirect effect(s) of X on Y:")
    assert ind.get("bootstrap") is True
    assert [_cell(ind, "med", c) for c in ("Effect", "BootSE", "BootLLCI", "BootULCI")] == [
        ".0997",
        ".0237",
        ".0554",
        ".1474",
    ]
    (normal,) = _blocks(run, section, "Normal theory test for indirect effect(s):")
    assert "bootstrap" not in normal
    assert _cell(normal, "med", "Z") == "3.9643"
    assert any(n.startswith("Level of confidence for all confidence intervals in output: 95.0000")
               for n in run["notes"])


def test_s1_run24_boot0_anchors(process) -> None:
    run = _run(process, "s1", 24)
    assert "/boot=0" in run["command"]
    assert run["model"] == 4
    assert not any(b.get("bootstrap") for b in run["blocks"])
    (ind,) = _blocks(run, "TOTAL, DIRECT, AND INDIRECT EFFECTS OF X ON Y",
                     "Indirect effect(s) of X on Y:")
    assert ind["header"] == ["Effect"]
    assert _cell(ind, "med", "Effect") == ".1440"


def test_s2_run1_anchor(process) -> None:
    run = _run(process, "s2", 1)
    (model,) = _blocks(run, "OUTCOME VARIABLE: ybv", "Model")
    assert _cell(model, "constant", "LLCI") == ".6566"


# ----------------------------------------------------------------------
# SPSS 앵커
# ----------------------------------------------------------------------


def _tables(data: dict, command: str, subtype: str) -> list[dict]:
    return [t for t in data["tables"] if t["command"] == command and t["subtype"] == subtype]


def _cells(table: dict, row=None, col=None) -> list[dict]:
    return [
        c
        for c in table["cells"]
        if (row is None or c["row"] == row) and (col is None or c["col"] == col)
    ]


def test_s2_regression_model_summary(spss) -> None:
    found = False
    for t in _tables(spss["s2"], "Regression", "Model Summary"):
        dw = [c for c in t["cells"] if c["col"] and c["col"][-1] == "Durbin-Watson"]
        if any(c.get("display") == "1.618" for c in dw):
            found = True
            (r2,) = _cells(t, row=["2"], col=["R"])
            assert r2["display"] == ".605"
            (dw2,) = [c for c in dw if c["row"] == ["2"]]
            assert dw2["display"] == "1.618"
    assert found


def test_s1_tests_of_normality(spss) -> None:
    tables = _tables(spss["s1"], "Explore", "Tests of Normality")
    t = next(t for t in tables if _cells(t, row=["nrm1"]))
    (ks,) = _cells(t, row=["nrm1"], col=["Kolmogorov-Smirnov", "통계"])
    assert ks["display"] == ".028"
    (sw,) = _cells(t, row=["nrm1"], col=["Shapiro-Wilk", "유의수준"])
    assert sw["display"] == ".396"


def test_s1_frequencies_region(spss) -> None:
    (t,) = [t for t in _tables(spss["s1"], "Frequencies", "Frequencies") if t["title"] == "region"]
    valid = [c["value"] for c in t["cells"] if c["col"] == ["올바른 퍼센트"] and c["row"][-1] != "총계"]
    counts = [c["value"] for c in t["cells"] if c["col"] == ["빈도"] and c["row"][-1] != "총계"]
    assert valid == [46.25, 43.75, 6.25, 3.75]
    assert counts == [148, 140, 20, 12]


def test_s1_factor_analysis_2(spss) -> None:
    fa = [t for t in spss["s1"]["tables"] if t["command"] == "Factor Analysis" and t["command_index"] == 2]
    (comm,) = [t for t in fa if t["subtype"] == "Communalities"]
    assert len({tuple(c["row"]) for c in comm["cells"]}) == 11
    (tve,) = [t for t in fa if t["subtype"] == "Total Variance Explained"]
    extracted = {tuple(c["row"]) for c in tve["cells"] if c["col"][0] == "추출 제곱합 로딩"}
    assert len(extracted) == 3
    (rot,) = [t for t in fa if t["subtype"] == "Rotated Factor Matrix"]
    assert len({tuple(c["row"]) for c in rot["cells"]}) == 11
    assert len({tuple(c["col"]) for c in rot["cells"]}) == 3


# ----------------------------------------------------------------------
# value ↔ display 독립 확인
# ----------------------------------------------------------------------


def _check_display(value: float, display: str) -> bool | None:
    """display 가 숫자면 반올림 일치 여부, 숫자가 아니면 None."""
    text = display.strip().replace(",", "")
    if text.endswith("%"):
        text = text[:-1]
    if not DECIMAL_RE.fullmatch(text):
        return None
    decimals = len(text.split(".", 1)[1]) if "." in text else 0
    unit = 10.0**-decimals
    return abs(round(value, decimals) - float(text)) <= unit * (1 + 1e-9)


def test_value_matches_display(spss) -> None:
    checked = 0
    failures = []
    for s in SETS:
        for t in spss[s]["tables"]:
            for c in t["cells"]:
                if "display" not in c:
                    continue
                ok = _check_display(c["value"], c["display"])
                if ok is None:
                    continue
                checked += 1
                if not ok:
                    failures.append((s, t["id"], c["row"], c["col"], c["value"], c["display"]))
    print(f"\nvalue↔display 확인 셀 {checked}개, 실패 {len(failures)}개")
    assert checked > 5000
    assert not failures, failures[:10]
