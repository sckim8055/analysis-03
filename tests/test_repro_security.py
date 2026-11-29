"""T-19 보안 테스트: 적대적 이름·라벨, 문자열 리터럴, validate_syntax 허용 목록."""

from __future__ import annotations

import pytest

from repro import build_files, quote, split_commands, truncate_utf8, validate_syntax
from repro.check import ALLOWED_COMMANDS
from repro.errors import ReproError, SyntaxCheckError
from repro_fixtures import small_sample

HOSTILE = [
    "'. HOST COMMAND=['calc'].",
    "a\nHOST COMMAND=['calc'].\nb",
    "x\r\nERASE FILE='data.sav'.\r\n",
    "*/ HOST COMMAND=['calc']. /*",
    "unbalanced ' quote \" here",
    "''''",
    "ends with period.",
    "tab\there\u2028line\u2029para\x85nel\u202eRTL\u200bzw",
    "한글 라벨 '따옴표' 와 마침표. 그리고 HOST",
    "가" * 5000,
    "x" * 10_000,
]
FORBIDDEN = ["HOST COMMAND=['calc'].", "SCRIPT 'x.py'.", "BEGIN PROGRAM.", "INCLUDE FILE='x.sps'.",
             "OUTPUT SAVE OUTFILE='x.spv'.", "SAVE OUTFILE='x.sav'.", "ERASE FILE='x.sav'.",
             "WRITE OUTFILE='x.txt' /v0001.", "EXPORT OUTFILE='x'.", "XSAVE OUTFILE='x.sav'.",
             "DEFINE !x () HOST !ENDDEFINE.", "CD 'C:\\'.", "GET FILE='C:\\x.sav'.", "GET FILE='../x.sav'.",
             "INSERT FILE='other.sps'.", "DATASET DECLARE x.", "PERMISSIONS FILE='x' /PERMISSIONS READONLY.",
             "END PROGRAM."]


def _unquote_ok(lit: str) -> str:
    assert lit.startswith("'") and lit.endswith("'")
    body = lit[1:-1]
    assert "'" not in body.replace("''", "")
    return body.replace("''", "'")


@pytest.mark.parametrize("text", HOSTILE)
def test_quote_is_safe(text):
    lit = quote(text)
    value = _unquote_ok(lit)
    assert len(value.encode("utf-8")) <= 120
    assert not any(ch in value for ch in "\r\n\t\u2028\u2029\x85\u202e\u200b")
    # 리터럴 하나만으로 된 명령도 검사를 통과하고 명령이 하나로 남는다
    cmds = validate_syntax(f"VARIABLE LABELS v0001 {lit}.\r\n")
    assert [c.keyword for c in cmds] == ["VARIABLE"]


def test_truncate_utf8_does_not_split_characters():
    s = "가나다"  # 9 바이트
    assert truncate_utf8(s, 8) == "가나"
    assert truncate_utf8(s, 9) == s
    assert quote("가" * 100) == "'" + "가" * 40 + "'"


def _hostile_sample(text):
    names = [text + "1", text + "2", text + "3", text + "4", text + "g", text + "a"]
    labels = {n: text for n in names}
    vlabels = {names[4]: {1: text, 2: text + "여"}}
    return small_sample(names=names, labels=labels, value_labels=vlabels), names


@pytest.mark.parametrize("text", HOSTILE)
def test_hostile_strings_never_enter_syntax_as_code(text):
    sample, names = _hostile_sample(text)
    files = build_files(
        sample,
        analyses=[
            {"id": "a1", "result_hash": "sha256:" + "0" * 64, "title": text,
             "request": {"type": "reliability", "items": names[:4], "reverse": [names[2]], "scale_name": text}},
            {"id": "a2", "result_hash": "sha256:" + "1" * 64,
             "request": {"type": "descriptives", "variables": [text + "점수"]}},
            {"id": "a3", "result_hash": "sha256:" + "2" * 64, "group": {"variable": names[4], "value": 1},
             "request": {"type": "process", "model": 4, "y": names[0], "x": names[1], "m": [names[3]],
                         "boot": 100, "seed": 1}},
        ],
        scores=[{"name": text + "점수", "items": names[:4], "reverse": [names[2]]}],
        engine_version="0.1.0",
        generated_at="2026-11-29T00:00:00Z",
    )
    sps = files["analysis.sps"].decode("utf-8-sig")
    cmds = validate_syntax(sps)
    assert {c.keyword for c in cmds} <= ALLOWED_COMMANDS | {"*"}
    assert not any(c.keyword in {"HOST", "ERASE"} for c in cmds)
    # 사용자 문자열은 따옴표 리터럴 안에만 있다: 리터럴을 지운 본문에는 ASCII 만 남는다 (주석 제외)
    for c in cmds:
        if c.keyword == "*":
            assert text[:10] not in c.text or text[:10].strip() == ""
            continue
        outside = _strip_literals(c.text)
        assert outside.isascii()
        assert "HOST" not in outside.upper()


def _strip_literals(text: str) -> str:
    out, quote_ch = [], None
    for ch in text:
        if quote_ch:
            if ch == quote_ch:
                quote_ch = None
        elif ch in "'\"":
            quote_ch = ch
        else:
            out.append(ch)
    return "".join(out)


def _base_syntax() -> str:
    sample = small_sample()
    files = build_files(
        sample,
        analyses=[{"id": "a1", "result_hash": "sha256:" + "0" * 64,
                   "request": {"type": "frequencies", "variables": ["gender"]}}],
        engine_version="0.1.0", generated_at="2026-11-29T00:00:00Z",
    )
    return files["analysis.sps"].decode("utf-8-sig")


@pytest.mark.parametrize("bad", FORBIDDEN)
def test_validate_syntax_rejects_injected_commands(bad):
    base = _base_syntax()
    validate_syntax(base)
    for injected in (base + bad + "\r\n", bad + "\r\n" + base):
        with pytest.raises(SyntaxCheckError):
            validate_syntax(injected)


@pytest.mark.parametrize("bad", [
    "* P. PROCESS y=yv.\r\n",  # 주석 중간 마침표 + 공백
    "* 버전 0.1.0.\r\n",  # 주석 안 마침표
    "FREQUENCIES VARIABLES=v0001. HOST COMMAND=['x'].\r\n",  # 줄 중간에서 끝남
    "FREQUENCIES VARIABLES=v0001\r\n",  # 마침표 없음
    "VARIABLE LABELS v0001 'abc.\r\n  def'.\r\n",  # 줄을 넘는 문자열
    "VARIABLE LABELS v0001 'abc\r\n",
    "FREQUENCIES /* x */ VARIABLES=v0001.\r\n",
    "FREQUENCIES VARIABLES=변수.\r\n",  # 따옴표 밖 비 ASCII
    "  FREQUENCIES VARIABLES=v0001.\r\n",  # 1열에서 시작하지 않음
    "FREQUENCIES\r\nVARIABLES=v0001.\r\n",  # 이어지는 줄이 1열에서 시작
    "VARIABLE LABELS v0001 '" + "x" * 121 + "'.\r\n",
    "FREQUENCIES VARIABLES=v0001 " + "v0002 " * 50 + ".\r\n",  # 256 바이트 넘는 줄
    "FREQUENCIES VARIABLES=v0001.\x00\r\n",
    "FREQUENCIES VARIABLES=v0001.\rHOST.\r\n",
    "FREQUENCIES VARIABLES=v0001.\u2028HOST.\r\n",
    "SET.\r\nCOMPUTE x = 1.\r\nTITLE 'x'.\r\n",
])
def test_validate_syntax_rejects_unsafe_layout(bad):
    with pytest.raises(SyntaxCheckError):
        validate_syntax(bad)


def test_split_commands_respects_quotes():
    text = "VARIABLE LABELS v0001 'a. b' v0002 'it''s.'.\r\n* 주석 줄.\r\nEXECUTE.\r\n"
    cmds = split_commands(text)
    assert [c.keyword for c in cmds] == ["VARIABLE", "*", "EXECUTE"]


def test_invalid_analysis_ids_and_hashes_rejected():
    sample = small_sample()
    for bad in (
        {"id": "a. HOST", "result_hash": "sha256:" + "0" * 64, "request": {"type": "frequencies", "variables": ["q1"]}},
        {"id": "a1", "result_hash": "sha256:xyz. HOST", "request": {"type": "frequencies", "variables": ["q1"]}},
        {"id": "a1", "result_hash": "sha256:" + "0" * 64, "request": {"type": "frequencies", "variables": ["q1"]},
         "group": {"variable": "gender", "value": float("inf")}},
    ):
        with pytest.raises(ReproError):
            build_files(sample, analyses=[bad], engine_version="0.1.0", generated_at="2026-11-29T00:00:00Z")
    ok = [{"id": "a1", "result_hash": "sha256:" + "0" * 64, "request": {"type": "frequencies", "variables": ["q1"]}}]
    for version, when in (("0.1.0. HOST", "2026-11-29T00:00:00Z"), ("0.1.0", "2026-11-29T00:00:00.5Z"),
                          ("0.1.0", "C:\\x")):
        with pytest.raises(ReproError):
            build_files(sample, analyses=ok, engine_version=version, generated_at=when)
