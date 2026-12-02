"""T-56 N5 (중간): 69 계정으로 사이트 전체 507 — 확인한 지 7일이 안 된 계정은 저장 50 MiB (QUOTA_NEW_STORED_BYTES),
그 뒤 300 MiB; 사이트 보호가 켜지면 관리자 알림에 저장 바이트 상위 10 사용자 (관리 화면 + ``python -m server.admin usage``).

DSN 은 ``ANALYSIS03_TEST_DSN`` 에서만.
"""

from __future__ import annotations

import io
import os

import pytest
import store as store_pkg
from accounts_fixtures import ADMIN_EMAIL, API, build_env
from server.settings import Quotas
from store.storage import StoragePolicy
from store_fixtures import (  # noqa: F401
    connect_raw,
    migrated_schema,
    pg_dsn,
    pg_schema,
    store,
)

MIB = 1024 * 1024


@pytest.fixture
def env(store):  # noqa: F811
    e = build_env(store, account_kw={"quotas": Quotas(stored_bytes=3 * MIB), "new_stored_bytes": 1 * MIB})
    yield e
    e.close()


def _draft(n_items: int) -> dict:
    """measurement_draft 형식의 큰 문서 (압축이 잘 안 되는 사유 문자열)."""
    return {"excluded": [{"item": f"i{i}", "reason": os.urandom(240).hex()} for i in range(n_items)]}


def _age_verified(pg_dsn, schema, email_user_id, days):  # noqa: F811
    with connect_raw(pg_dsn, schema) as conn:
        conn.execute("UPDATE app_user SET verified_at = now() - make_interval(days => %s) WHERE id = %s",
                     (days, email_user_id))


def test_new_accounts_get_smaller_storage_then_full(env, pg_dsn, migrated_schema):  # noqa: F811
    u = env.register("fresh@example.org")
    me = u.get(API + "/auth/me").json()
    assert me["quotas"]["stored_bytes"] == 1 * MIB and me["daily_write_bytes"] == 3 * MIB
    st = env.store
    pid = u.post(API + "/projects", json={"name": "p"}).json()["id"]
    codes = []
    for _ in range(6):
        codes.append(u.put(f"{API}/projects/{pid}/docs/measurement_draft", json={"body": _draft(600)}).status_code)
    assert 413 in codes, codes
    used = u.get(API + "/auth/me").json()["usage"]["stored_bytes"]
    assert used <= 1 * MIB
    # 7일 뒤: 기본 한도 (3 MiB)
    _age_verified(pg_dsn, migrated_schema, me["id"], 8)
    st._policy_cache = None
    assert u.get(API + "/auth/me").json()["quotas"]["stored_bytes"] == 3 * MIB
    r = u.put(f"{API}/projects/{pid}/docs/measurement_draft", json={"body": _draft(600)})
    assert r.status_code == 200, r.text


def test_policy_owner_limit_rules():
    p = StoragePolicy(300 * MIB, 20 * 1024 * MIB, 0, None, 50 * MIB, 7 * 86400)
    assert p.owner_limit(None, None) == 50 * MIB  # 확인 전
    assert p.owner_limit(None, 3600.0) == 50 * MIB
    assert p.owner_limit(None, 8 * 86400.0) == 300 * MIB
    assert p.owner_limit(10 * MIB, 8 * 86400.0) == 10 * MIB  # 관리자 재정의가 우선
    assert StoragePolicy.from_json(p.to_json()) == p


def test_site_guard_alert_lists_top_users_and_admin_views(env, pg_dsn, migrated_schema):  # noqa: F811
    admin = env.register(ADMIN_EMAIL)
    users = [env.register(f"heavy{i}@example.org") for i in range(3)]
    for i, c in enumerate(users):
        pid = c.post(API + "/projects", json={"name": "p"}).json()["id"]
        r = c.put(f"{API}/projects/{pid}/docs/measurement_draft", json={"body": _draft(100 * (i + 1))})
        assert r.status_code == 200, r.text
    st = env.store
    top = st.top_users_by_storage(10)
    assert [r["stored_bytes"] for r in top] == sorted((r["stored_bytes"] for r in top), reverse=True)
    heaviest = users[2].get(API + "/auth/me").json()["id"]
    assert top[0]["user_id"] == heaviest
    # 사이트 보호를 켬 → 쓰기 507 + 알림 감사 기록에 상위 사용자
    pol = st.storage_policy()
    st.set_storage_policy(StoragePolicy(pol.owner_bytes, 1, 0, None, pol.new_owner_bytes, pol.new_account_s))
    st._site_cache = None
    pid = users[0].post(API + "/projects", json={"name": "q"})
    assert pid.status_code == 507
    alerts = [e for e in st.list_security_audit(100) if e.action == "alert.site_storage"]
    assert alerts and alerts[0].detail["top_users"][0][0] == heaviest
    # 관리 화면
    assert admin.post(API + "/auth/reauth", json={"password": "correct horse battery staple 7"}).status_code == 200
    body = admin.get(API + "/admin/usage").json()
    assert body["storage"]["low"] is True and body["top_users"][0]["user_id"] == heaviest
    assert body["top_users"][0]["email"] == "heavy2@example.org"
    # CLI
    from server.admin import run

    out, err = io.StringIO(), io.StringIO()
    assert run(["usage"], st=st, out=out, err=err) == 0
    text = out.getvalue()
    assert "보호 중: 예" in text and "heavy2@example.org" in text
    with pytest.raises(store_pkg.QuotaExceeded):
        st.create_project("x", owner_id=heaviest)
