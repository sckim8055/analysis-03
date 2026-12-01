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
    assert find_env_file(deep) == tmp_path / ".env"
    from store.envfile import ACCOUNT_NAMES  # T-50: 계정 모드 설정 이름 (파일의 값만 ANALYSIS03_ 이름으로)

    assert set(ALIASES.values()) <= {"ANALYSIS03_DSN", "ANALYSIS03_PORT", "ANALYSIS03_PG_BIN", "ANALYSIS03_KEYSTORE",
                                     "ANALYSIS03_BACKUP_PASSPHRASE", "ANALYSIS03_WEB_DIST",
                                     *("ANALYSIS03_" + n for n in ACCOUNT_NAMES)}
