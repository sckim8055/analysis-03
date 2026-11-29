"""생성한 신택스의 마지막 안전 검사 ``validate_syntax(text)``.

신택스를 명령 단위로 나누고(마침표로 끝남, 따옴표 문자열 안은 건너뜀) 모든 명령의 첫 키워드가
허용 목록에 있는지 확인한다. 하나라도 어긋나면 ``SyntaxCheckError`` 를 던진다
(패키지 생성기는 이 검사를 통과한 뒤에만 파일을 만든다).

나누는 규칙 (SPSS 대화형 신택스 규칙을 보수적으로 따름)
- 줄 끝(뒤에 공백만 있음)에 있는, 따옴표 밖의 마침표가 명령을 끝낸다.
- 따옴표 밖에서 마침표 뒤에 공백이 오고 같은 줄에 글자가 더 있으면 거부한다
  (``* P. PROCESS …`` 처럼 SPSS 가 명령을 중간에 끝내고 남은 단어를 명령으로 읽는 함정).
- 새 명령은 1열에서 시작해야 하고, 이어지는 줄은 공백으로 시작해야 한다.
- 문자열은 한 줄 안에서 닫혀야 한다. 문자열 값(겹친 따옴표를 푼 값)은 120 바이트 이하.
- 따옴표 밖에서는 ASCII 인쇄 문자만 허용한다 (주석 제외). ``/*`` 주석은 허용하지 않는다.
- ``*`` 주석은 한 줄이며 끝의 마침표 말고는 마침표를 쓸 수 없다.
- 제어 문자(CR·LF 제외), 서식 문자, 줄 구분자는 어디에도 쓸 수 없다. 한 줄은 256 바이트 이하.

명령별 추가 규칙
- ``GET`` 은 ``GET FILE='<영문·숫자·_·->.sav'`` 꼴만, ``INSERT`` 는 ``INSERT FILE='process.sps'`` 만.
- ``DATASET`` 은 NAME, COPY, ACTIVATE, CLOSE 만.
- ``CD`` 는 생성하지 않으므로 허용 목록에 없다 (사용자가 직접 입력해 실행한다).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from repro.errors import SyntaxCheckError
from repro.literals import LITERAL_MAX_BYTES

ALLOWED_COMMANDS = frozenset(
    {
        "GET", "DATASET", "SPLIT", "FILTER", "USE", "WEIGHT", "SET", "SHOW", "INSERT",
        "COMPUTE", "RECODE", "EXECUTE", "AGGREGATE", "VARIABLE", "VALUE",
        "FREQUENCIES", "DESCRIPTIVES", "CORRELATIONS", "RELIABILITY", "EXAMINE", "T-TEST",
        "ONEWAY", "CROSSTABS", "REGRESSION", "FACTOR", "PROCESS", "SELECT", "TEMPORARY",
    }
)
DATASET_SUBCOMMANDS = frozenset({"NAME", "COPY", "ACTIVATE", "CLOSE"})
MAX_LINE_BYTES = 256

_KEYWORD_RE = re.compile(r"[A-Za-z][A-Za-z-]*")
_GET_RE = re.compile(r"GET\s+FILE\s*=\s*'[A-Za-z0-9_-]{1,64}\.sav'\s*\.", re.IGNORECASE)
_INSERT_RE = re.compile(r"INSERT\s+FILE\s*=\s*'process\.sps'\s*\.", re.IGNORECASE)
_DATASET_RE = re.compile(r"DATASET\s+([A-Za-z]+)", re.IGNORECASE)
_BAD_CATEGORIES = frozenset({"Cc", "Cf", "Zl", "Zp", "Cs", "Co", "Cn"})


@dataclass(frozen=True)
class Command:
    """나눈 명령 하나. keyword 는 대문자 첫 키워드 (주석은 '*')."""

    keyword: str
    text: str
    line: int  # 시작 줄 번호 (1부터)


def _fail(code: str, message: str, line: int | None = None, **details) -> SyntaxCheckError:
    if line is not None:
        details["line"] = line
    return SyntaxCheckError(code, message, details)


def _check_characters(text: str) -> None:
    for i, ch in enumerate(text):
        if ch in "\r\n":
            continue
        if i == 0 and ch == "﻿":
            continue
        if unicodedata.category(ch) in _BAD_CATEGORIES:
            raise _fail("bad_character", f"쓸 수 없는 문자 U+{ord(ch):04X}", position=i)


def _split_lines(text: str) -> list[str]:
    if text.startswith("﻿"):
        text = text[1:]
    # CRLF 또는 LF 만 줄바꿈으로 인정한다. 짝 없는 CR 은 거부한다.
    body = text.replace("\r\n", "\n")
    if "\r" in body:
        raise _fail("bad_line_break", "짝 없는 CR")
    lines = body.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _scan_line(line: str, lineno: int, is_comment: bool) -> bool:
    """한 줄을 훑어 명령이 이 줄에서 끝나면 True. 규칙 위반은 SyntaxCheckError."""
    quote: str | None = None
    literal: list[str] = []
    i, n = 0, len(line)
    while i < n:
        ch = line[i]
        if quote is not None:
            if ch == quote:
                if i + 1 < n and line[i + 1] == quote:
                    literal.append(ch)
                    i += 2
                    continue
                if len("".join(literal).encode("utf-8")) > LITERAL_MAX_BYTES:
                    raise _fail("literal_too_long", "문자열 값이 120 바이트를 넘음", lineno)
                quote = None
                literal = []
            else:
                literal.append(ch)
            i += 1
            continue
        if ch in "'\"":
            quote = ch
            i += 1
            continue
        if not is_comment and not (" " <= ch <= "~" or ch == "\t"):
            raise _fail("non_ascii_code", "따옴표 밖에 ASCII 가 아닌 문자가 있음", lineno, char=ch)
        if ch == "/" and i + 1 < n and line[i + 1] == "*":
            raise _fail("block_comment", "'/*' 주석은 허용하지 않음", lineno)
        if ch == ".":
            rest = line[i + 1:]
            if rest.strip() == "":
                return True
            if rest[0] in " \t":
                raise _fail("period_mid_line", "따옴표 밖 마침표 뒤에 공백과 글자가 더 있음", lineno)
            if is_comment:
                raise _fail("period_in_comment", "주석 안에 마침표가 있음", lineno)
        i += 1
    if quote is not None:
        raise _fail("unclosed_literal", "문자열이 줄 안에서 닫히지 않음", lineno)
    return False


def split_commands(text: str) -> list[Command]:
    """신택스를 명령 목록으로 나눈다 (규칙 위반은 SyntaxCheckError)."""
    if not isinstance(text, str):
        raise _fail("not_text", "신택스가 문자열이 아님")
    _check_characters(text)
    commands: list[Command] = []
    current: list[str] = []
    start = 0
    is_comment = False
    for lineno, line in enumerate(_split_lines(text), start=1):
        if len(line.encode("utf-8")) > MAX_LINE_BYTES:
            raise _fail("line_too_long", "한 줄이 256 바이트를 넘음", lineno)
        if not current:
            if line.strip() == "":
                continue
            if line[0] in " \t":
                raise _fail("indented_command", "명령이 1열에서 시작하지 않음", lineno)
            start = lineno
            is_comment = line.startswith("*")
        elif line.strip() == "" or line[0] not in " \t":
            raise _fail("bad_continuation", "이어지는 줄은 공백으로 시작해야 함", lineno)
        ended = _scan_line(line, lineno, is_comment)
        current.append(line)
        if is_comment and not ended:
            raise _fail("multiline_comment", "주석은 한 줄이어야 함", lineno)
        if ended:
            body = "\n".join(current)
            if is_comment:
                keyword = "*"
            else:
                match = _KEYWORD_RE.match(body)
                if match is None:
                    raise _fail("no_keyword", "명령 키워드가 없음", start)
                keyword = match.group(0).upper()
            commands.append(Command(keyword, body, start))
            current = []
    if current:
        raise _fail("unterminated", "마침표로 끝나지 않은 명령", start)
    return commands


def _check_command(cmd: Command) -> None:
    if cmd.keyword == "*":
        return
    if cmd.keyword not in ALLOWED_COMMANDS:
        raise _fail("forbidden_command", f"허용되지 않은 명령: {cmd.keyword}", cmd.line, keyword=cmd.keyword)
    flat = " ".join(cmd.text.split())
    if cmd.keyword == "GET" and not _GET_RE.fullmatch(flat):
        raise _fail("forbidden_get", "GET 은 GET FILE='<이름>.sav' 꼴만 허용", cmd.line)
    if cmd.keyword == "INSERT" and not _INSERT_RE.fullmatch(flat):
        raise _fail("forbidden_insert", "INSERT 는 INSERT FILE='process.sps' 만 허용", cmd.line)
    if cmd.keyword == "DATASET":
        match = _DATASET_RE.match(flat)
        if match is None or match.group(1).upper() not in DATASET_SUBCOMMANDS:
            raise _fail("forbidden_dataset", "DATASET 은 NAME/COPY/ACTIVATE/CLOSE 만 허용", cmd.line)


def validate_syntax(text: str) -> list[Command]:
    """신택스 전체를 검사하고 명령 목록을 돌려준다. 하나라도 어긋나면 SyntaxCheckError."""
    commands = split_commands(text)
    for cmd in commands:
        _check_command(cmd)
    return commands
