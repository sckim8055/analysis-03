"""pre-commit 훅 설치 스크립트 (표준 라이브러리만 사용).

사용법 (저장소 안에서):
    uv run python tools/install_hooks.py

.git/hooks/pre-commit 을 작성한다. 훅은 sh 스크립트이므로
Linux 와 Windows(Git for Windows 는 훅을 sh 로 실행) 모두에서 동작한다.
기존 pre-commit 훅이 있으면 덮어쓰기 전에 pre-commit.bak 으로 보관한다.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

MARKER = "# analysis-03 check_no_data hook"

# 훅 본문. CRLF 가 섞이면 sh 가 실패하므로 LF 로만 기록한다.
HOOK_SCRIPT = f"""#!/bin/sh
{MARKER}
# 스테이징된 파일 중 응답 데이터 파일이 있으면 커밋을 거부한다.
repo_root="$(git rev-parse --show-toplevel)" || exit 1
cd "$repo_root" || exit 1

# 사용할 파이썬 선택: 저장소 .venv -> python3 -> python -> py
if [ -x ".venv/Scripts/python.exe" ]; then
    py=".venv/Scripts/python.exe"
elif [ -x ".venv/bin/python" ]; then
    py=".venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
    py="python3"
elif command -v python >/dev/null 2>&1; then
    py="python"
elif command -v py >/dev/null 2>&1; then
    py="py"
else
    echo "pre-commit: 파이썬을 찾을 수 없어 데이터 파일 검사를 할 수 없습니다." >&2
    exit 1
fi

exec "$py" tools/check_no_data.py --staged
"""


def hooks_dir() -> Path:
    """git 이 실제로 사용하는 hooks 디렉터리 경로를 구한다."""
    result = subprocess.run(
        ["git", "rev-parse", "--git-path", "hooks"],
        check=True,
        capture_output=True,
        text=True,
    )
    return Path(result.stdout.strip()).resolve()


def install() -> Path:
    directory = hooks_dir()
    directory.mkdir(parents=True, exist_ok=True)
    hook_path = directory / "pre-commit"

    if hook_path.exists():
        existing = hook_path.read_text(encoding="utf-8", errors="replace")
        if MARKER not in existing:
            backup = hook_path.with_name("pre-commit.bak")
            hook_path.replace(backup)
            print(f"기존 훅을 {backup.name} 으로 보관했습니다.")

    # newline="\n" 으로 Windows 에서도 LF 를 유지한다.
    with open(hook_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(HOOK_SCRIPT)
    hook_path.chmod(0o755)
    return hook_path


def main() -> int:
    try:
        path = install()
    except subprocess.CalledProcessError:
        print("오류: git 저장소 안에서 실행하세요.", file=sys.stderr)
        return 1
    print(f"pre-commit 훅을 설치했습니다: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
