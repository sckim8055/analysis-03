"""합성 골든 세트(golden/synthetic/) 검사.

- 파일 존재, .sps 의 BOM·CRLF, 개인 경로 흔적 없음
- .sav 의 행 수·열 이름·척도 범위·결측 없음
- generate.py 로 다시 만든 값이 커밋된 .sav 와 정확히 같음
- tools/check_no_data.py 가 저장소에서 0 으로 끝남
- (있다면) .spv 안에 개인 경로 문자열이 없음
"""

import importlib.util
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
SYN = ROOT / "golden" / "synthetic"

_spec = importlib.util.spec_from_file_location("golden_generate", SYN / "generate.py")
generate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(generate)

BOM = b"\xef\xbb\xbf"

# 개인 로컬 경로의 흔적 (있으면 안 됨)
# 사람 이름은 저장소에 적지 않는다. 경로에 흔히 들어가는 일반 표지만 검사한다.
PRIVATE_STRINGS = ("내 드라이브", "Papers", "Users\\", "G:\\")

SPS_FILES = [
    SYN / "s1" / "golden_s1.sps",
    SYN / "s2" / "golden_s2.sps",
    SYN / "s3" / "golden_s3.sps",
]
EXPECTED_FILES = [
    SYN / "README.md",
    SYN / "generate.py",
    SYN / "s1" / "syn_a.sav",
    SYN / "s2" / "syn_b.sav",
    *SPS_FILES,
]

S1_ITEMS = (
    [f"xa{i}" for i in range(1, 5)]
    + [f"xb{i}" for i in range(1, 5)]
    + [f"xc{i}" for i in range(1, 4)]
    + [f"m{i}" for i in range(1, 6)]
    + [f"w{i}" for i in range(1, 5)]
    + [f"y{i}" for i in range(1, 6)]
)
S1_COLUMNS = ["id", *S1_ITEMS, "gender", "agegrp", "region", "nrm1", "nrm2", "nrm3"]

S2_ITEMS = (
    [f"p{i}" for i in range(1, 5)]
    + [f"q{i}" for i in range(1, 5)]
    + [f"yb{i}" for i in range(1, 4)]
)
S2_COLUMNS = ["id", *S2_ITEMS, "grp", "g3"]

# (파일, 행 수, 열 이름, 문항, 척도 최댓값)
SAV_SPECS = [
    pytest.param(SYN / "s1" / "syn_a.sav", 320, S1_COLUMNS, S1_ITEMS, 7, id="syn_a"),
    pytest.param(SYN / "s2" / "syn_b.sav", 60, S2_COLUMNS, S2_ITEMS, 5, id="syn_b"),
]


@pytest.mark.parametrize("path", EXPECTED_FILES, ids=lambda p: p.relative_to(SYN).as_posix())
def test_expected_file_exists(path):
    assert path.is_file()


@pytest.mark.parametrize("path", SPS_FILES, ids=lambda p: p.name)
def test_sps_bom_and_crlf(path):
    data = path.read_bytes()
    assert data.startswith(BOM)
    assert data.endswith(b"\r\n")
    # 모든 LF 앞에 CR 이 있어야 하고, 홀로 쓰인 CR 도 없어야 한다.
    assert data.count(b"\n") == data.count(b"\r\n")
    assert data.count(b"\r") == data.count(b"\r\n")


@pytest.mark.parametrize("path", SPS_FILES, ids=lambda p: p.name)
def test_sps_has_no_private_path(path):
    text = path.read_bytes().decode("utf-8-sig")
    for s in PRIVATE_STRINGS:
        assert s not in text
    # CD 줄은 중립 자리표시자 하나뿐이어야 한다.
    cd_lines = [line for line in text.splitlines() if line.upper().startswith("CD ")]
    assert cd_lines == ["CD 'C:\\golden'."]


@pytest.mark.parametrize("path, n_rows, columns, item_names, scale_max", SAV_SPECS)
def test_sav_shape_range_and_no_missing(path, n_rows, columns, item_names, scale_max):
    data = generate.read_sav_columns(path)
    assert list(data) == columns
    for name, values in data.items():
        assert values.shape == (n_rows,), name
        assert not np.isnan(values).any(), name
    for name in item_names:
        values = data[name]
        assert values.min() >= 1 and values.max() <= scale_max, name
        assert np.array_equal(values, np.rint(values)), name
    assert np.array_equal(data["id"], np.arange(1, n_rows + 1))


@pytest.mark.parametrize(
    "key, func",
    [("syn_a", generate.generate_s1), ("syn_b", generate.generate_s2)],
)
def test_regenerated_data_equals_committed(key, func):
    committed = generate.read_sav_columns(generate.COMMITTED[key])
    assert generate.compare(func(), committed) == []


def test_generate_check_mode_exits_zero():
    assert generate.main(["--check"]) == 0


def test_check_no_data_passes_on_repo():
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "check_no_data.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def _spv_files():
    return sorted(SYN.rglob("*.spv"))


@pytest.mark.parametrize("path", _spv_files(), ids=lambda p: p.name)
def test_spv_has_no_private_path(path):
    # .spv 는 zip 묶음이다. 해석하지 않고 각 구성 파일의 바이트만 검색한다.
    needles = [s.encode(enc) for s in PRIVATE_STRINGS for enc in ("utf-8", "utf-16-le")]
    with zipfile.ZipFile(path) as archive:
        for member in archive.namelist():
            data = archive.read(member)
            for needle in needles:
                assert needle not in data, member
