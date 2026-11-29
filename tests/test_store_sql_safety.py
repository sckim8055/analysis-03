"""store 패키지 소스 정적 검사 (DB 불필요).

1. execute()/executemany() 에 넘기는 SQL 이 f-string, %, .format, + 로 만들어지지 않는다.
2. SQL 키워드가 든 문자열을 f-string, %, .format, + 로 조립하는 곳이 없다 (execute 근처가 아니어도).
3. 패키지, store 테스트, CI 설정에 연결 문자열·계정 정보가 없다.
검사기가 실제로 잡아내는지 나쁜 예제로도 확인한다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PKG = REPO / "packages" / "store" / "src" / "store"

_SQL_WORD = re.compile(
    r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|WHERE|VALUES|FROM|SET|INTO|TRUNCATE|GRANT)\b",
    re.IGNORECASE,
)
_EXEC_NAMES = {"execute", "executemany", "copy"}


def _const_strings(node: ast.AST) -> list[str]:
    return [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _looks_sql(node: ast.AST) -> bool:
    return any(_SQL_WORD.search(s) for s in _const_strings(node))


def _is_built_string(node: ast.AST) -> str | None:
    """문자열을 조립하는 식이면 그 종류를 반환한다."""
    if isinstance(node, ast.JoinedStr):
        return "f-string"
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        return "+" if isinstance(node.op, ast.Add) else "%"
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {"format", "join", "replace"}:
        return "." + node.func.attr
    if isinstance(node, ast.Call):
        return "call"
    return None


def scan_source(source: str, filename: str = "<src>") -> list[str]:
    tree = ast.parse(source, filename)
    problems: list[str] = []
    # 이름 → 대입된 식 (모듈 전체에서; 같은 이름이 여러 번 대입되면 모두 검사)
    assigned: dict[str, list[ast.AST]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    assigned.setdefault(t.id, []).append(node.value)
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)) and isinstance(node.target, ast.Name):
            if node.value is not None:
                if isinstance(node, ast.AugAssign):
                    assigned.setdefault(node.target.id, []).append(ast.BinOp(ast.Name(node.target.id), node.op, node.value))
                else:
                    assigned.setdefault(node.target.id, []).append(node.value)

    for node in ast.walk(tree):
        # (1) execute 인자
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _EXEC_NAMES:
            if not node.args:
                continue
            arg = node.args[0]
            kind = _is_built_string(arg)
            if kind is not None:
                problems.append(f"{filename}:{node.lineno}: {node.func.attr}() 의 SQL 이 {kind} 로 만들어짐")
            if isinstance(arg, ast.Name):
                for value in assigned.get(arg.id, []):
                    kind = _is_built_string(value)
                    if kind is not None and kind != "call":
                        problems.append(
                            f"{filename}:{node.lineno}: {node.func.attr}({arg.id}) 의 SQL 이 {kind} 로 만들어짐"
                        )
        # (2) SQL 처럼 보이는 문자열의 조립 (어디서든)
        kind = _is_built_string(node)
        if kind in {"f-string", "+", "%", ".format"} and _looks_sql(node):
            if kind == "f-string":
                # 오류 메시지 f-string 은 SQL 문이 아님: 문장이 SQL 구문으로 시작할 때만 문제로 본다.
                text = "".join(_const_strings(node)).lstrip().upper()
                if not re.match(r"(SELECT|INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|WITH|TRUNCATE)\b", text):
                    continue
            problems.append(f"{filename}:{getattr(node, 'lineno', '?')}: SQL 문자열을 {kind} 로 조립함")
    return problems


def _package_files() -> list[Path]:
    files = sorted(PKG.rglob("*.py"))
    assert files, "store 패키지 소스를 찾지 못함"
    return files


def test_package_builds_no_sql_from_strings():
    problems: list[str] = []
    for path in _package_files():
        problems += scan_source(path.read_text(encoding="utf-8"), path.name)
    assert problems == []


def test_every_execute_in_package_is_checked():
    """검사 대상이 실제로 있다 (execute 호출 수가 0 이면 검사가 무의미)."""
    n = 0
    for path in _package_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        n += sum(
            1
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "execute"
        )
    assert n >= 30


@pytest.mark.parametrize(
    "bad",
    [
        'cur.execute(f"SELECT * FROM t WHERE id = {x}")',
        'cur.execute("SELECT * FROM t WHERE id = " + x)',
        'cur.execute("SELECT * FROM t WHERE id = %s" % x)',
        'cur.execute("SELECT * FROM t WHERE id = {}".format(x))',
        'q = f"DELETE FROM t WHERE id = {x}"\ncur.execute(q)',
        'q = "UPDATE t SET a = 1 WHERE id = " + x\nconn.execute(q)',
        'q = "SELECT 1"\nq += x\ncur.execute(q)',
        'cur.execute(build_sql(x))',
        'TEMPLATE = "INSERT INTO t VALUES ({})".format(x)',
    ],
)
def test_scanner_catches_bad_examples(bad):
    assert scan_source(bad) != []


@pytest.mark.parametrize(
    "good",
    [
        'cur.execute("SELECT * FROM t WHERE id = %s", (x,))',
        'Q = """\nSELECT a FROM t WHERE id = %s\n"""\ncur.execute(Q, (x,))',
        'raise ValueError(f"작업 {jid} 의 상태 확인 실패")',
    ],
)
def test_scanner_accepts_parameterized(good):
    assert scan_source(good) == []


# -- 연결 정보가 저장소에 없음 ----------------------------------------------------

_SECRET_PATTERNS = [
    re.compile(r"postgres(?:ql)?://", re.IGNORECASE),
    re.compile(r"\bpassword\s*=", re.IGNORECASE),
    re.compile(r"\buser\s*=\s*['\"]?\w", re.IGNORECASE),
    re.compile(r"\bPGPASSWORD\b"),
    re.compile(r"\bport\s*=\s*\d{4,5}\b", re.IGNORECASE),
    re.compile(r"\bdbname\s*=\s*\w", re.IGNORECASE),
]


def _files_to_check() -> list[Path]:
    files = list(PKG.rglob("*.py")) + list(PKG.rglob("*.sql"))
    files += [REPO / "packages" / "store" / "pyproject.toml"]
    files += sorted((REPO / "tests").glob("test_store_*.py")) + [REPO / "tests" / "store_fixtures.py"]
    files += sorted((REPO / ".github").rglob("*.yml"))
    return [f for f in files if f.is_file()]


def test_no_connection_strings_or_credentials_in_repo_files():
    hits: list[str] = []
    this = Path(__file__).resolve()
    for path in _files_to_check():
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), 1):
            if path.resolve() == this and "re.compile(" in line:
                continue  # 이 파일의 검사 패턴 자체
            for pat in _SECRET_PATTERNS:
                if pat.search(line):
                    hits.append(f"{path.relative_to(REPO)}:{lineno}: {pat.pattern}")
    assert hits == []
