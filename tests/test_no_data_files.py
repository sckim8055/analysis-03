"""tools/check_no_data.py 검사기 테스트 (git 없이 순수 함수로 검증)."""

import importlib.util
from pathlib import Path

import pytest

_CHECKER_PATH = Path(__file__).resolve().parents[1] / "tools" / "check_no_data.py"
_spec = importlib.util.spec_from_file_location("check_no_data", _CHECKER_PATH)
check_no_data = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_no_data)

find_violations = check_no_data.find_violations
main = check_no_data.main


@pytest.mark.parametrize(
    "path",
    [
        # (a) 일반 위치의 .sav
        "data/x.sav",
        "data\\x.sav",
        # (b) 대문자 확장자
        "X.XLSX",
        "sub\\X.XLSX",
        # (d) golden/real/ 은 추적되면 거부
        "golden/real/x.sav",
        "golden\\real\\x.sav",
        # 그 밖의 금지 확장자
        "a.zsav",
        "a.por",
        "a.xls",
        "a.csv",
        "a.tsv",
        "out/result.SPV",
        # 허용 위치를 흉내 낸 경로
        "other/golden/synthetic/x.csv",
        "golden/synthetic_x/x.csv",
    ],
)
def test_rejected(path):
    assert find_violations([path]) == [path]


@pytest.mark.parametrize(
    "path",
    [
        # (c) 합성 골든셋은 허용
        "golden/synthetic/syn_a.sav",
        "golden\\synthetic\\syn_a.sav",
        "./golden/synthetic/sub/syn_b.CSV",
        # (e) 코드·문서·SPSS 신택스는 허용
        "tools/check_no_data.py",
        "tools\\check_no_data.py",
        "README.md",
        "docs\\tickets\\T-01.md",
        "syntax/analysis.sps",
        "syntax\\analysis.sps",
        # 확장자가 아닌 이름 일부에만 포함된 경우
        "notes.sav.md",
        "csv_reader.py",
    ],
)
def test_allowed(path):
    assert find_violations([path]) == []


def test_mixed_list_keeps_order():
    paths = ["README.md", "data/x.sav", "golden/synthetic/syn_a.sav", "X.XLSX"]
    assert find_violations(paths) == ["data/x.sav", "X.XLSX"]


def test_main_exit_codes(capsys):
    assert main(["README.md", "golden/synthetic/syn_a.sav"]) == 0
    assert main(["README.md", "data\\x.sav"]) == 1
    err = capsys.readouterr().err
    assert "data\\x.sav" in err
