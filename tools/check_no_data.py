"""응답 데이터 파일 커밋 차단 검사기 (표준 라이브러리만 사용).

사용법:
    python tools/check_no_data.py            # git 이 추적 중인 파일 전체 검사 (git ls-files)
    python tools/check_no_data.py --staged   # 스테이징된 파일만 검사 (pre-commit 훅용)
    python tools/check_no_data.py a.sav b.py # 인자로 받은 경로만 검사

금지 확장자(.sav .zsav .por .xlsx .xls .csv .tsv .spv, 대소문자 무시) 파일이
golden/synthetic/ 밖에 있으면 목록을 출력하고 종료 코드 1, 아니면 0 을 반환한다.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterable

# 응답 데이터로 간주하는 확장자 (소문자로 비교)
BLOCKED_EXTENSIONS: tuple[str, ...] = (
    ".sav",
    ".zsav",
    ".por",
    ".xlsx",
    ".xls",
    ".csv",
    ".tsv",
    ".spv",
)

# 커밋이 허용되는 위치 (합성 골든셋)
ALLOWED_PREFIX = "golden/synthetic/"


def normalize_path(path: str) -> str:
    """구분자를 '/' 로 통일하고 앞의 './' 를 제거한다."""
    normalized = path.strip().replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def is_blocked(path: str) -> bool:
    """경로 하나가 금지 대상이면 True."""
    normalized = normalize_path(path)
    if not normalized:
        return False
    if not normalized.lower().endswith(BLOCKED_EXTENSIONS):
        return False
    # 허용 위치 판정은 대소문자를 구분한다 (golden/synthetic/ 만 허용).
    return not normalized.startswith(ALLOWED_PREFIX)


def find_violations(paths: Iterable[str]) -> list[str]:
    """금지 대상 경로 목록을 입력 순서대로 반환하는 순수 함수 (git 불필요)."""
    return [p for p in paths if is_blocked(p)]


def _git_paths(args: list[str]) -> list[str]:
    """git 명령을 실행해 NUL 구분 경로 목록을 얻는다."""
    result = subprocess.run(
        ["git", *args, "-z"],
        check=True,
        capture_output=True,
    )
    raw = result.stdout.decode("utf-8", errors="surrogateescape")
    return [p for p in raw.split("\0") if p]


def tracked_files() -> list[str]:
    """git 이 추적 중인 파일 목록 (git ls-files)."""
    return _git_paths(["ls-files"])


def staged_files() -> list[str]:
    """스테이징된(추가·복사·수정·이름변경) 파일 목록. 삭제는 제외한다."""
    return _git_paths(["diff", "--cached", "--name-only", "--diff-filter=ACMR"])


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    if args and args[0] in ("-h", "--help"):
        print(__doc__)
        return 0

    if args == ["--staged"]:
        paths = staged_files()
    elif "--staged" in args:
        print("오류: --staged 는 다른 인자와 함께 쓸 수 없습니다.", file=sys.stderr)
        return 2
    elif args:
        paths = args
    else:
        paths = tracked_files()

    violations = find_violations(paths)
    if violations:
        print(
            "응답 데이터 파일은 커밋할 수 없습니다 "
            f"(허용 위치: {ALLOWED_PREFIX}):",
            file=sys.stderr,
        )
        for path in violations:
            print(f"  {path}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
