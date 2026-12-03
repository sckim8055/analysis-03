"""`.env` 읽기: 형식, 공통 이름 옮기기, 셸 값 우선, 값이 밖으로 새지 않음."""

from __future__ import annotations

import pytest

from store.envfile import ALIASES, EnvFileError, find_env_file, load_env_file, parse_env_text


def test_parse_format():
    text = '\ufeff# 설명\n\nA=1\nB = "x y"\nC=\'q\'\nD=\nE=a=b # 뒤는 값의 일부\n'
    assert parse_env_text(text) == {"A": "1", "B": "x y", "C": "q", "D": "", "E": "a=b # 뒤는 값의 일부"}


@pytest.mark.parametrize("bad", ["no_equals_sign secretvalue", "=secretvalue", "1A=secretvalue", "A B=secretvalue"])
def test_bad_line_names_line_number_only(bad):
    with pytest.raises(EnvFileError) as exc:
        parse_env_text("OK=1\n" + bad + "\n")
    assert "2번째 줄" in str(exc.value) and "secretvalue" not in str(exc.value)


def test_aliases_shell_wins_and_only_names_returned(tmp_path):
    f = tmp_path / ".env"
    f.write_text('DATABASE_URL=postgres://u:pw@localhost:5433/db\nPORT=9001\nPG_BIN="C:\\pg\\bin"\nKEYSTORE=windows\n'
                 "EMPTY=\nOTHER=1\n", encoding="utf-8")
    env = {"ANALYSIS03_PORT": "7000"}
    applied = load_env_file(f, environ=env)
    assert env["ANALYSIS03_DSN"] == "postgres://u:pw@localhost:5433/db"
    assert env["ANALYSIS03_PORT"] == "7000"  # 셸에서 준 값이 우선
    assert env["ANALYSIS03_PG_BIN"] == "C:\\pg\\bin" and env["ANALYSIS03_KEYSTORE"] == "windows"
    assert "EMPTY" not in env and env["OTHER"] == "1"
    assert "PORT" not in env and "DATABASE_URL" not in env  # 흔한 이름은 환경에 남기지 않음
    assert sorted(applied) == ["ANALYSIS03_DSN", "ANALYSIS03_KEYSTORE", "ANALYSIS03_PG_BIN", "OTHER"]
    assert all("pw" not in name for name in applied)


def test_direct_name_in_file_beats_alias(tmp_path):
    f = tmp_path / ".env"
    f.write_text("DATABASE_URL=postgres://a/x\nANALYSIS03_DSN=dbname=direct\n", encoding="utf-8")
    env: dict = {}
    load_env_file(f, environ=env)
    assert env["ANALYSIS03_DSN"] == "dbname=direct"


def test_ambient_common_names_are_not_picked_up(tmp_path):
    f = tmp_path / ".env"
    f.write_text("KEYSTORE=windows\n", encoding="utf-8")
    env = {"PORT": "1234", "DATABASE_URL": "postgres://elsewhere/x"}
    load_env_file(f, environ=env)
    assert "ANALYSIS03_PORT" not in env and "ANALYSIS03_DSN" not in env


def test_missing_file_is_noop_and_find_walks_up(tmp_path):
    assert load_env_file(tmp_path / "none.env", environ={}) == []
    (tmp_path / ".env").write_text("A=1\n", encoding="utf-8")
    deep = tmp_path / "a" / "b"
    deep.mkdir(parents=True)
    # T-52: 저장소 루트 (루트 pyproject.toml — [tool.uv.workspace]) 의 .env 만. 루트가 없으면 읽지 않는다.
    assert find_env_file(deep) is None
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n\n[tool.uv.workspace]\nmembers=[]\n",
                                             encoding="utf-8")
    assert find_env_file(deep) == tmp_path / ".env"


def test_env_lookup_never_goes_above_repo_root(tmp_path):
    """T-52: 저장소 루트 위 폴더(사용자 폴더 등)의 .env 는 쓰지 않는다 (루트에 .env 가 없어도)."""
    (tmp_path / ".env").write_text("A=1\n", encoding="utf-8")  # 저장소 밖 (위)
    repo = tmp_path / "repo"
    (repo / "packages" / "p").mkdir(parents=True)
    (repo / "pyproject.toml").write_text("[tool.uv.workspace]\nmembers=[]\n", encoding="utf-8")
    (repo / "packages" / "p" / "pyproject.toml").write_text("[project]\nname='p'\n", encoding="utf-8")
    (repo / "packages" / "p" / ".env").write_text("B=1\n", encoding="utf-8")  # 하위 폴더의 .env 도 아님
    assert find_env_file(repo / "packages" / "p") is None
    (repo / ".env").write_text("C=1\n", encoding="utf-8")
    assert find_env_file(repo / "packages" / "p") == repo / ".env"
    from store.envfile import ACCOUNT_NAMES  # T-50: 계정 모드 설정 이름 (파일의 값만 ANALYSIS03_ 이름으로)

    assert set(ALIASES.values()) <= {"ANALYSIS03_ACCESS", "ANALYSIS03_DSN", "ANALYSIS03_PORT", "ANALYSIS03_PG_BIN", "ANALYSIS03_KEYSTORE",
                                     "ANALYSIS03_BACKUP_PASSPHRASE", "ANALYSIS03_WEB_DIST",
                                     *("ANALYSIS03_" + n for n in ACCOUNT_NAMES)}


def test_unlisted_names_are_prefixed_and_example_names_all_reach_settings(tmp_path):
    """목록(ACCOUNT_NAMES)에 없는 이름도 ANALYSIS03_ 로 옮긴다 — 예전에는 .env 의 SIGNUP_MODE=invite 가 소리 없이 무시됐다."""
    import re
    from pathlib import Path

    from store.envfile import load_env_file

    f = tmp_path / ".env"
    f.write_text("SIGNUP_MODE=invite\nMAIL_PROVIDER_DAY=100\nANALYSIS03_PORT=1\nPORT=2\n", encoding="utf-8")
    env: dict = {}
    load_env_file(f, environ=env)
    assert env["ANALYSIS03_SIGNUP_MODE"] == "invite" and env["ANALYSIS03_MAIL_PROVIDER_DAY"] == "100"
    assert env["ANALYSIS03_PORT"] == "1"  # 파일에 직접 적은 ANALYSIS03_* 가 우선
    # .env.example 의 모든 이름: 서버 설정 코드가 읽는 이름이어야 한다 (오타·빠진 설정을 잡음)
    root = Path(__file__).resolve().parents[1]
    names = re.findall(r"^([A-Z][A-Z0-9_]*)=", (root / ".env.example").read_text(encoding="utf-8"), re.M)
    src = (root / "packages/server/src/server/settings.py").read_text(encoding="utf-8")
    src += (root / "packages/store/src/store/envfile.py").read_text(encoding="utf-8")
    src += "".join(p.read_text(encoding="utf-8") for p in (root / "packages").rglob("*.py") if "ANALYSIS03_" in p.read_text(encoding="utf-8"))
    from server.settings import QUOTA_NAMES

    quota = {"QUOTA_" + n.upper() for n in QUOTA_NAMES} | {"QUOTA_NEW_" + n.upper() for n in QUOTA_NAMES}
    missing = [n for n in names if n not in quota and n not in src]
    assert not missing, missing
