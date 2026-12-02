"""T-56 N1 (높음): 계정 수준 감사 기록이 끝없이 늘고 회계·507 보호를 비켜 감 (``PATCH /auth/me`` 되풀이).

(a) 바뀌는 것이 없는 프로필 PATCH 는 쓰지도 기록하지도 않는다.
(b) 계정 감사 기록은 한 곳 (store.storage.StorageMixin._audit_account) — 주체·종류마다 하루 20 행, 넘으면 되풀이 행
    하나의 수만 (거절하지 않음; 로그인 실패도 세어짐). 표시 이름 바꾸기는 하루 20 번 뒤 429. 계정 수준 표는 사이트
    사용량에 들고, 사이트 보호 중에는 새 감사 행 없이 수만, 프로필 쓰기는 507.
(c) 스키마의 모든 표가 규칙 표 (store.storage.TABLE_RULES) 에 있어야 한다.

DSN 은 ``ANALYSIS03_TEST_DSN`` 에서만.
"""

from __future__ import annotations

import threading

import pytest
from accounts_fixtures import API, GOOD_PASSWORD, build_env
from server.accounts import passwords
from store import storage as storage_mod
from store.storage import AUDIT_KIND_DAY, TABLE_RULES, StoragePolicy
from store_fixtures import (  # noqa: F401
    migrated_schema,
    pg_dsn,
    pg_schema,
    raw_conn,
    store,
)
from test_t52_security import SlowHasher
from test_t53_security import ip4


@pytest.fixture
def fake_hash(monkeypatch):
    fake = SlowHasher(0.0)
    monkeypatch.setattr(passwords, "_hasher", fake)
    monkeypatch.setattr(passwords, "_DUMMY", ["$argon2id$v=19$m=65536,t=3,p=1$fake$dummy"])
    yield fake
    passwords.GATE.configure(2, 4)


@pytest.fixture
def env(store, fake_hash):  # noqa: F811
    e = build_env(store)
    yield e
    e.close()


def _acct_rows(raw_conn, user_id=None):  # noqa: F811
    if user_id is None:
        sql = "SELECT count(*), COALESCE(sum(pg_column_size(a.*)), 0) FROM audit a WHERE project_id IS NULL"
        return tuple(int(x) for x in raw_conn.execute(sql).fetchone())
    sql = ("SELECT count(*), COALESCE(sum(pg_column_size(a.*)), 0) FROM audit a WHERE project_id IS NULL "
           "AND user_id = %s")
    return tuple(int(x) for x in raw_conn.execute(sql, (user_id,)).fetchone())


def test_a_noop_profile_patch_writes_nothing(env, raw_conn):  # noqa: F811
    a = env.register("noop@example.org")
    uid = a.get(API + "/auth/me").json()["id"]
    assert a.patch(API + "/auth/me", json={"display_name": "같은 이름"}).status_code == 200
    before = _acct_rows(raw_conn, uid)
    for _ in range(50):
        r = a.patch(API + "/auth/me", json={"display_name": " 같은 이름 "})
        assert r.status_code == 200 and r.json()["display_name"] == "같은 이름"
    assert _acct_rows(raw_conn, uid) == before


def test_b_patch_me_loop_is_bounded(env, raw_conn):  # noqa: F811
    """검토자의 t_patchme: 8 스레드가 PATCH /auth/me 를 되풀이 — 이제 감사 행은 20 + 되풀이 행 0, 21번째부터 429."""
    a = env.register("loop@example.org")
    uid = a.get(API + "/auth/me").json()["id"]
    before = _acct_rows(raw_conn, uid)
    statuses: dict = {}
    lock = threading.Lock()

    def worker(t):
        for i in range(25):
            r = a.patch(API + "/auth/me", json={"display_name": f"n{t}-{i}-" + "x" * 90})
            with lock:
                statuses[r.status_code] = statuses.get(r.status_code, 0) + 1

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    after = _acct_rows(raw_conn, uid)
    assert statuses.get(200) == 20 and statuses.get(429) == 180, statuses
    assert after[0] - before[0] == 20, (before, after)
    r = a.patch(API + "/auth/me", json={"display_name": "또 다른 이름"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    print(f"\n[N1 measured] 200 PATCH /auth/me (8 threads): 20 ok, 180 × 429; audit rows +{after[0] - before[0]}, "
          f"+{after[1] - before[1]} bytes")


def test_b_audit_rows_coalesce_per_subject_and_kind(store, raw_conn, monkeypatch):  # noqa: F811
    u, _ = store.create_user("coal@example.org")
    u, _ = store.activate_user(u.id)
    for _ in range(100):
        store.audit_user("auth.login_failure", {"email_hmac": "a" * 64, "method": "password"}, u.id)
    rows = raw_conn.execute("SELECT detail FROM audit WHERE project_id IS NULL AND user_id = %s "
                            "AND action = 'auth.login_failure'", (u.id,)).fetchall()
    assert len(rows) == AUDIT_KIND_DAY + 1
    assert sorted(r[0].get("repeated", 0) for r in rows)[-1] == 100 - AUDIT_KIND_DAY
    # 사용자 없는 기록 (없는 주소): 주소마다 20 + 1, 종류마다 사이트 전체 한도 뒤로는 사이트 되풀이 행 하나
    monkeypatch.setattr(storage_mod, "AUDIT_ANON_KIND_DAY", 30)
    n0 = _acct_rows(raw_conn)[0]
    for i in range(200):
        store.audit_user("auth.login_failure", {"email_hmac": f"{i:03x}" + "0" * 61, "method": "password"})
    n1 = _acct_rows(raw_conn)[0]
    assert n1 - n0 == 31, n1 - n0
    total = raw_conn.execute("SELECT (detail->>'repeated')::int FROM audit WHERE project_id IS NULL "
                             "AND detail->>'scope' = 'all'").fetchone()[0]
    assert total == 170


def test_b_site_guard_coalesces_audit_and_refuses_profile(env, raw_conn, monkeypatch, tmp_path):  # noqa: F811
    a = env.register("guard@example.org")
    uid = a.get(API + "/auth/me").json()["id"]
    st = env.store
    st.set_storage_policy(StoragePolicy(10 ** 9, 1, 0, None))  # 사이트 한도 1 바이트 → 보호 중
    st._site_cache = None
    r = a.patch(API + "/auth/me", json={"display_name": "새 이름"})
    assert r.status_code == 507 and r.json()["error"]["code"] == "site_storage_low"
    before = _acct_rows(raw_conn, uid)
    for i in range(10):  # 로그인 실패(보안 기록)는 거절되지 않고 되풀이 행으로 세어짐
        env.client().post(API + "/auth/login", json={"email": "guard@example.org", "password": f"wrong {i}",
                                                     "turnstile": "t"}, headers=ip4(300 + i))
    after = _acct_rows(raw_conn, uid)
    assert after[0] - before[0] == 1
    rep = raw_conn.execute("SELECT (detail->>'repeated')::int FROM audit WHERE user_id = %s AND "
                           "action = 'auth.login_failure'", (uid,)).fetchall()
    assert [r[0] for r in rep] == [10]


def test_b_site_usage_counts_account_level_rows(store, raw_conn):  # noqa: F811
    s0 = store.site_storage_bytes()
    for i in range(30):
        store.audit_user("auth.login", {"method": "password", "i": i})
    s1 = store.site_storage_bytes()
    truth = raw_conn.execute("SELECT sum(pg_column_size(a.*)) FROM audit a WHERE project_id IS NULL").fetchone()[0]
    assert s1 - s0 >= 20 * 50 and truth > 0
    assert "FROM rate_counter x" in storage_mod._USAGE_SITE and "FROM session x" in storage_mod._USAGE_SITE


def test_c_every_table_has_a_rule(raw_conn):  # noqa: F811
    tables = {r[0] for r in raw_conn.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema() "
        "AND table_type = 'BASE TABLE'").fetchall()}
    assert {"audit", "session", "rate_counter", "project"} <= tables
    missing = sorted(tables - set(TABLE_RULES))
    assert not missing, f"규칙 표(store.storage.TABLE_RULES)에 없는 표: {missing}"
    for t, (kind, why) in TABLE_RULES.items():
        assert kind in ("owner", "cap", "retention", "site") and why, t
    for t in storage_mod.ACCOUNTED_TABLES:
        assert TABLE_RULES[t][0] in ("owner", "cap")
    for t in storage_mod.ACCOUNT_LEVEL_TABLES:
        assert f"FROM {t} x" in storage_mod._USAGE_SITE, t


def test_c_worst_case_bytes_per_account_per_day(env, raw_conn, fake_hash):  # noqa: F811
    """한 계정이 스스로 일으킬 수 있는 계정 수준 행을 모두 되풀이 — 감사 행은 종류마다 21 을 넘지 않고, 세션 행은
    MAX_SESSIONS 근처에 머문다. 측정한 바이트를 보고한다."""
    a = env.register("worst@example.org")
    uid = a.get(API + "/auth/me").json()["id"]
    b0 = _acct_rows(raw_conn, uid)
    for i in range(60):
        c = env.client()
        c.post(API + "/auth/login", json={"email": "worst@example.org", "password": GOOD_PASSWORD, "turnstile": "t"},
               headers=ip4(10))
        c.post(API + "/auth/reauth", json={"password": f"wrong {i}"}, headers=ip4(10))
        c.post(API + "/auth/reauth", json={"password": GOOD_PASSWORD}, headers=ip4(10))
        c.patch(API + "/auth/me", json={"display_name": f"name {i}"})
        c.post(API + "/auth/logout", json={})
        env.client().post(API + "/auth/login", json={"email": "worst@example.org", "password": f"bad {i}",
                                                     "turnstile": "t"}, headers=ip4(11))
    b1 = _acct_rows(raw_conn, uid)
    kinds = raw_conn.execute("SELECT action, count(*) FROM audit WHERE project_id IS NULL AND user_id = %s "
                             "GROUP BY action", (uid,)).fetchall()
    assert all(n <= AUDIT_KIND_DAY + 1 for _a, n in kinds), kinds
    sess = int(raw_conn.execute("SELECT count(*) FROM session WHERE user_id = %s", (uid,)).fetchone()[0])
    assert sess <= env.settings.accounts.max_sessions + 1, sess
    sess_bytes = int(raw_conn.execute("SELECT COALESCE(sum(pg_column_size(s.*)), 0) FROM session s WHERE user_id = %s",
                                      (uid,)).fetchone()[0])
    per_row = (b1[1] - b0[1]) / max(1, b1[0] - b0[0])
    print(f"\n[N1 measured] one account, 60 rounds of login/reauth(wrong+right)/profile/logout/wrong login: "
          f"audit rows +{b1[0] - b0[0]} (+{b1[1] - b0[1]} bytes, {per_row:.0f} B/row) over {len(kinds)} kinds; "
          f"session rows {sess} ({sess_bytes} bytes)")


def test_c_anonymous_client_rows_measured(env, raw_conn, fake_hash):  # noqa: F811
    """익명 클라이언트 하나 (한 IPv4) 가 없는 주소들로 로그인 실패 100 번 + 코드 요청 30 번 — 새 행 수·바이트를 잰다.
    감사 행은 주소마다 21 을, 종류마다 사이트 하루 AUDIT_ANON_KIND_DAY + 1 을 넘지 않는다."""
    def counts():
        a = raw_conn.execute("SELECT count(*), COALESCE(sum(pg_column_size(x.*)), 0) FROM audit x "
                             "WHERE project_id IS NULL").fetchone()
        r = raw_conn.execute("SELECT count(*), COALESCE(sum(pg_column_size(x.*)), 0) FROM rate_counter x").fetchone()
        return int(a[0]), int(a[1]), int(r[0]), int(r[1])

    c0 = counts()
    cl = env.client()
    for i in range(100):
        cl.post(API + "/auth/login", json={"email": f"ghost{i}@example.org", "password": "x" * 12, "turnstile": "t"},
                headers=ip4(77))
    for i in range(30):
        cl.post(API + "/auth/code/request", json={"email": f"ghost{i}@example.org", "turnstile": "t"}, headers=ip4(77))
    c1 = counts()
    print(f"\n[N1 measured] one anonymous client: 100 failed logins + 30 code requests to non-existent addresses → "
          f"audit +{c1[0] - c0[0]} rows (+{c1[1] - c0[1]} B), rate_counter +{c1[2] - c0[2]} rows (+{c1[3] - c0[3]} B)")
    assert c1[0] - c0[0] <= 100
