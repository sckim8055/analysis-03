"""T-56 N6·N7 (낮음): 새 계정의 무거운 계산 예산은 절반; 큰 응답 임시 폴더 SPOOL_DIR (기본 file: 키 저장소 폴더 옆,
여유 공간 확인, 시작할 때마다 죽은 프로세스의 폴더는 나이와 관계없이 지움); 공개 주소의 계정 모드는 DB 볼륨 여유 공간을
잴 수 없으면 (SITE_DB_VOLUME) 시작하지 않음 — ``--check-config`` 가 알림.

DSN 은 ``ANALYSIS03_TEST_DSN`` 에서만.
"""

from __future__ import annotations

import asyncio
import os
import secrets
import time
import uuid

import pytest
from accounts_fixtures import API, account_settings, build_env
from store_fixtures import connect_raw, migrated_schema, pg_dsn, pg_schema, store  # noqa: F401
from test_t55_responses import _security

from server import heavy as heavy_mod
from server.heavy import SPOOL_PREFIX, HeavyRequest, make_spool_dir, pid_alive, spool_space_ok
from server.middleware import HeavyBudget
from server.settings import SettingsError, default_spool_dir


# ---------------------------------------------------------------------------
# N6: 새 계정 예산 절반
# ---------------------------------------------------------------------------


def test_budget_per_user_limit_unit():
    t = [0.0]
    b = HeavyBudget(10.0, 60.0, clock=lambda: t[0])
    b.set_limit("new", 5.0)
    b.record("new", 5.0)
    b.record("old", 5.0)
    assert b.over("new") and not b.over("old")
    assert not b.under_half("new") and b.under_half("old") is False  # old: 5 of 10 = 절반 (양보 시작)
    assert b.retry_after("new") == 60
    b.set_limit("new", 10.0)
    assert not b.over("new") and b.limit("new") == 10.0


def test_new_account_gets_half_heavy_budget(store, pg_dsn, migrated_schema):  # noqa: F811
    env = build_env(store)
    try:
        u = env.register("budget-new@example.org")
        uid = u.get(API + "/auth/me").json()["id"]
        pid = u.post(API + "/projects", json={"name": "p"}).json()["id"]
        assert u.get(f"{API}/projects/{pid}/workspace").status_code == 200  # 무거운 경로
        sec = _security(env.app)
        full = env.settings.accounts.heavy_budget_s
        assert sec.budget.limit(uid) == full / 2
        with connect_raw(pg_dsn, migrated_schema) as conn:  # 확인한 지 이틀
            conn.execute("UPDATE app_user SET verified_at = now() - interval '2 days' WHERE id = %s", (uuid.UUID(uid),))
        sec.workspace_cache.clear()  # 상태가 같으면 기억한 응답 (예산 검사 전) — 지우고 다시
        u.get(f"{API}/projects/{pid}/workspace")
        assert sec.budget.limit(uid) == full
        sec.budget.set_limit(uid, full / 2)
        sec.budget.record(uid, full)  # 예산을 다 씀 → 429 heavy_budget 의 budget_s 는 그 사용자의 값
        sec.workspace_cache.clear()
        with connect_raw(pg_dsn, migrated_schema) as conn:
            conn.execute("UPDATE app_user SET verified_at = now() WHERE id = %s", (uuid.UUID(uid),))
        r = u.get(f"{API}/projects/{pid}/workspace")
        assert r.status_code == 429 and r.json()["error"]["detail"]["budget_s"] == full / 2
    finally:
        env.close()


# ---------------------------------------------------------------------------
# N7: 임시 폴더
# ---------------------------------------------------------------------------


def test_spool_dir_cleanup_dead_pids_regardless_of_age(tmp_path):
    base = tmp_path / "spool"
    base.mkdir()
    dead = base / f"{SPOOL_PREFIX}999999-dead"
    mine = base / f"{SPOOL_PREFIX}{os.getpid()}-alive"
    old_unknown = base / f"{SPOOL_PREFIX}legacy"
    for d in (dead, mine, old_unknown):
        d.mkdir()
        (d / "r-x").write_bytes(b"x")
    past = time.time() - 2 * 86400
    os.utime(old_unknown, (past, past))
    assert pid_alive(999999) is False and pid_alive(os.getpid()) is True
    new = make_spool_dir(str(base))
    names = set(os.listdir(base))
    assert dead.name not in names and old_unknown.name not in names and mine.name in names
    assert os.path.basename(new).startswith(f"{SPOOL_PREFIX}{os.getpid()}-")
    assert (os.stat(new).st_mode & 0o777) == 0o700


def test_default_spool_dir_beside_key_folder(tmp_path):
    keys = tmp_path / "keys"
    assert default_spool_dir(f"file:{keys}") == str(tmp_path / "a03-spool")
    assert default_spool_dir("windows") is None and default_spool_dir(None) is None
    cfg = account_settings(spool_dir=str(tmp_path / "s"))
    assert cfg.spool_dir == str(tmp_path / "s")


def test_spool_free_space_checked(tmp_path, monkeypatch):
    assert spool_space_ok(str(tmp_path), 1024)
    assert not spool_space_ok(str(tmp_path), 10 ** 18)
    assert not spool_space_ok(str(tmp_path / "missing"), 1)
    big = b"x" * (heavy_mod.SPOOL_MIN_BYTES + 10)

    async def app(scope, receive, send):
        await receive()
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": big})

    req = HeavyRequest("GET", "/x", b"/x", b"", [], b"", None, None)
    monkeypatch.setattr(heavy_mod, "spool_space_ok", lambda d, n: False)
    resp = asyncio.run(heavy_mod._call(app, req, str(tmp_path)))
    assert resp.status == 507 and resp.spool is None and b"site_storage_low" in resp.body
    assert os.listdir(tmp_path) == []
    monkeypatch.setattr(heavy_mod, "spool_space_ok", lambda d, n: True)
    resp = asyncio.run(heavy_mod._call(app, req, str(tmp_path)))
    assert resp.status == 200 and resp.spool is not None


def test_public_accounts_mode_requires_measurable_db_volume(tmp_path, monkeypatch, capsys):
    with pytest.raises(SettingsError, match="SITE_DB_VOLUME"):
        account_settings(site_db_volume=None)
    with pytest.raises(SettingsError, match="SITE_DB_VOLUME"):
        account_settings(site_db_volume=str(tmp_path / "nope"))
    assert account_settings(site_db_volume=str(tmp_path)).site_db_volume == str(tmp_path)
    # 루프백 (로컬 시험) 은 필요 없음
    account_settings(public_origin="http://127.0.0.1:8765", site_db_volume=None, turnstile_site_key=None,
                     turnstile_secret=None, trusted_ip_header=None)
    from server.__main__ import check_config

    monkeypatch.chdir(tmp_path)
    for k, v in {"ACCESS": "accounts", "PUBLIC_ORIGIN": "https://a03.example.org",
                 "SESSION_PEPPER": secrets.token_hex(32), "MAIL_FROM": "a <noreply@example.org>",
                 "RESEND_API_KEY": "re_dummy", "TRUSTED_IP_HEADER": "cf-connecting-ip",
                 "TURNSTILE_SITE_KEY": "site", "TURNSTILE_SECRET": "secret-not-real",
                 "KEYSTORE": f"file:{tmp_path / 'keys'}", "MAIL_PROVIDER_DAY": "100"}.items():
        monkeypatch.setenv("ANALYSIS03_" + k, v)
    for k in ("DEV", "TOKEN", "MAIL_SIGNUP_DAY", "MAIL_AUTH_DAY", "MAIL_PROVIDER_MONTH", "SITE_DB_VOLUME"):
        monkeypatch.delenv("ANALYSIS03_" + k, raising=False)
    assert check_config() == 2
    assert "SITE_DB_VOLUME" in capsys.readouterr().err
    monkeypatch.setenv("ANALYSIS03_SITE_DB_VOLUME", str(tmp_path))
    assert check_config() == 0
