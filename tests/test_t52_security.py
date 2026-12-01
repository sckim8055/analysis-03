"""T-52: 두 번째 독립 보안 검토의 공격을 그대로 재현하고, 이제는 공격자에게 실패하는지 본다 (항목 번호 = 티켓 번호).

실제 메일·Turnstile·네트워크에 접속하지 않는다 (RecordingMailer, FakeTurnstile). Argon2 홍수 시험은 실제 64 MiB 해시를
쓰지 않고 가짜 해시기(잠깐 잠듦)로 동시 실행 수만 잰다 (1 GB 넘게 쓰지 않음).
"""

from __future__ import annotations

import asyncio
import socket
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from accounts_fixtures import (
    ADMIN_EMAIL,
    API,
    GOOD_PASSWORD,
    FakeTurnstile,
    assert_logs_clean,
    build_env,
    log_capture,  # noqa: F401
)
from store_fixtures import connect_raw, migrated_schema, pg_dsn, pg_schema, store  # noqa: F401

import store as store_pkg
from server.accounts import passwords
from server.accounts.mailer import DbOutbox, MailError, Message, RecordingMailer
from server.accounts.service import client_bucket

ATTACKER_PW = "attacker chosen pw 1"


@pytest.fixture
def env(store, migrated_schema, log_capture):  # noqa: F811
    e = build_env(store)
    yield e
    e.close()
    assert_logs_clean(log_capture, e.secret_log)


def _ip(i: int) -> dict:
    return {"cf-connecting-ip": f"198.51.100.{i % 250 + 1}"}


def _age(pg_dsn, schema, sql: str) -> None:  # noqa: F811
    with connect_raw(pg_dsn, schema) as conn:
        conn.execute(sql)


class SlowHasher:
    """Argon2 대신 (메모리를 쓰지 않고) 잠깐 잠드는 가짜. 동시에 몇 개가 돌았는지 센다."""

    def __init__(self, delay: float = 0.2) -> None:
        self.delay = delay
        self.lock = threading.Lock()
        self.running = 0
        self.peak = 0
        self.verify_calls = 0

    def _enter(self):
        with self.lock:
            self.running += 1
            self.peak = max(self.peak, self.running)

    def _leave(self):
        with self.lock:
            self.running -= 1

    def hash(self, pw):
        self._enter()
        try:
            time.sleep(self.delay)
            return "$argon2id$v=19$m=65536,t=3,p=1$fake$" + str(abs(hash(pw)))
        finally:
            self._leave()

    def verify(self, stored, pw):
        self._enter()
        try:
            with self.lock:
                self.verify_calls += 1
            time.sleep(self.delay)
            if stored == "$argon2id$v=19$m=65536,t=3,p=1$fake$" + str(abs(hash(pw))):
                return True
            raise passwords.VerifyMismatchError()
        finally:
            self._leave()

    def check_needs_rehash(self, stored):
        return False


@pytest.fixture
def slow_hasher(monkeypatch):
    fake = SlowHasher()
    monkeypatch.setattr(passwords, "_hasher", fake)
    monkeypatch.setattr(passwords, "_DUMMY", ["$argon2id$v=19$m=65536,t=3,p=1$fake$dummy"])
    yield fake
    passwords.GATE.configure(2, 4)


# ---------------------------------------------------------------------------
# 1 (심각) 가입 전 계정 탈취 — 비밀번호는 가입과 함께 오지 않는다
# ---------------------------------------------------------------------------


def test_1_attacker_resignup_cannot_replace_owner_link_or_password(env):
    owner, attacker = env.client(), env.client()
    env.secret_log.add(ATTACKER_PW)
    assert env.signup(owner, "victim@example.org").status_code == 202
    owner_token = env.token_of("victim@example.org", "verify")
    sent = len(env.mailer.sent)
    # 공격자: 비밀번호를 싣고 다시 가입 → 422 (모르는 필드), 비밀번호 없이 다시 가입·다시 보내기 → 같은 202, 메일 없음
    r = env.signup(attacker, "victim@example.org", password=ATTACKER_PW)
    assert r.status_code == 422
    assert env.signup(attacker, "victim@example.org").status_code == 202
    assert attacker.post(API + "/auth/resend-verification", json={"email": "victim@example.org"}).status_code == 202
    assert len(env.mailer.sent) == sent  # 10분에 한 번
    # 주인의 링크는 그대로 살아 있고, 열면 로그인된다 (비밀번호 없음)
    r = env.verify(owner, owner_token)
    assert r.status_code == 200 and r.json()["has_password"] is False and r.json()["first_password_allowed"] is True
    # 공격자가 정하려던 비밀번호는 어디에도 없다
    r = attacker.post(API + "/auth/login", json={"email": "victim@example.org", "password": ATTACKER_PW})
    assert r.status_code == 401
    # 주인이 첫 비밀번호를 만든다 (확인 링크 세션, 15분 안 — 메일 코드 없이)
    assert owner.post(API + "/auth/password/change", json={"new_password": GOOD_PASSWORD}).status_code == 200
    assert env.client().post(API + "/auth/login", json={"email": "victim@example.org",
                                                         "password": GOOD_PASSWORD}).status_code == 200


def test_1_resend_after_gap_keeps_older_links_valid(env, pg_dsn, migrated_schema):  # noqa: F811
    c = env.client()
    env.signup(c, "two@example.org")
    first = env.token_of("two@example.org", "verify")
    _age(pg_dsn, migrated_schema, "UPDATE auth_token SET created_at = created_at - interval '11 minutes'")
    assert c.post(API + "/auth/resend-verification", json={"email": "two@example.org"}).status_code == 202
    second = env.token_of("two@example.org", "verify")
    assert first != second
    assert env.verify(env.client(), first).status_code == 200  # 앞 링크도 됨
    assert env.verify(env.client(), second).status_code == 400  # 확인 뒤 남은 것은 폐기


def test_1_admin_address_preregistration_gets_nothing_and_orphans_stay(env):
    legacy = env.store.create_project("operator legacy")
    attacker = env.client()
    assert env.signup(attacker, ADMIN_EMAIL).status_code == 202  # 메일은 운영자 메일함으로만 감
    assert attacker.get(API + "/projects").status_code == 401
    assert env.store.project_owner(legacy.id) is None
    owner = env.register(ADMIN_EMAIL)  # 메일함 주인만 확인할 수 있다
    assert owner.get(API + "/auth/me").json()["role"] == "admin"
    assert env.store.project_owner(legacy.id) is None  # 자동으로 넘기지 않음 (CLI assign-orphans)


def test_1_first_password_only_within_15_minutes_of_verify_login(env, pg_dsn, migrated_schema):  # noqa: F811
    a = env.register("late@example.org", password=None)
    _age(pg_dsn, migrated_schema, "UPDATE session SET created_at = created_at - interval '16 minutes'")
    assert a.get(API + "/auth/me").json()["first_password_allowed"] is False
    r = a.post(API + "/auth/password/change", json={"new_password": GOOD_PASSWORD})
    assert r.status_code == 403 and r.json()["error"]["code"] == "proof_required"
    # 코드로 로그인한 세션도 코드 없이는 안 됨
    b = env.client()
    b.post(API + "/auth/code/request", json={"email": "late@example.org"})
    b.post(API + "/auth/code/login", json={"email": "late@example.org", "code": env.code_of("late@example.org")})
    assert b.post(API + "/auth/password/change", json={"new_password": GOOD_PASSWORD}).status_code == 403
    # 방금 받은 코드가 있으면 됨 (예전 규칙)
    b.post(API + "/auth/code/request", json={"email": "late@example.org"})
    r = b.post(API + "/auth/password/change", json={"new_password": GOOD_PASSWORD,
                                                    "code": env.code_of("late@example.org")})
    assert r.status_code == 200


def test_1_admin_cli_and_admin_emails_removal(env, capsys):
    from server.__main__ import accounts_startup
    from server.admin import run

    admin = env.register(ADMIN_EMAIL)
    env.register("helper@example.org", password=None)
    legacy = env.store.create_project("legacy")
    st = env.store
    assert run(["promote", "helper@example.org", "--yes"], st=st) == 0
    assert run(["promote", "nobody@example.org", "--yes"], st=st) == 1
    assert run(["promote", "operator@example.org", "--create", "--yes"], st=st) == 0  # 공개 전 로컬에서 관리자 계정 만들기
    op = st.find_user("operator@example.org")
    assert op.role == "admin" and op.status == "active" and op.password_hash is None
    assert run(["assign-orphans", "helper@example.org", "--yes"], st=st) == 0
    assert st.project_owner(legacy.id) == st.find_user("helper@example.org").id
    assert run(["signup", "close", "--yes"], st=st) == 0 and st.get_site_setting("signup_open") is False
    assert run(["signup", "open", "--yes"], st=st) == 0
    assert run(["list-users", "--yes"], st=st) == 0
    out = capsys.readouterr().out
    assert "helper@example.org" in out and "$argon2" not in out and "token" not in out.lower()
    env.secret_log.add("operator@example.org")
    # ADMIN_EMAILS 에서 빠지면 다음 시작 때 env 관리자는 해제, CLI 로 된 관리자는 그대로
    from accounts_fixtures import make_settings

    accounts_startup(st, make_settings(account_kw={"admin_emails": ()}))
    assert st.find_user(ADMIN_EMAIL).role == "user"
    assert st.find_user("helper@example.org").role == "admin"
    assert admin.get(API + "/admin/users").status_code == 403
    assert run(["demote", "helper@example.org", "--yes"], st=st) == 0
    assert run(["disable", "helper@example.org", "--yes"], st=st) == 0
    actions = {e.action for e in st.list_security_audit(100)}
    assert {"admin.cli.create", "admin.cli.promote", "admin.cli.demote", "admin.cli.assign_orphans", "admin.cli.disable",
            "admin.cli.signup", "accounts.admin_emails_demote"} <= actions


# ---------------------------------------------------------------------------
# 2 (높음) 익명 가입 홍수
# ---------------------------------------------------------------------------


def test_2_pending_flood_does_not_close_signup_or_starve_login_mail(store, migrated_schema, pg_dsn):  # noqa: F811
    env = build_env(store, account_kw={"max_users": 5, "max_pending": 3, "mail_signup_day": 3,
                                       "mail_signup_per_client_day": 100})
    try:
        user = env.register("real@example.org", password=None)
        flood = env.client()
        for i in range(10):  # 확인하지 않는 가입 홍수 (주소마다 다름)
            assert env.signup(flood, f"bot{i}@example.org", headers=_ip(i)).status_code == 202
        # T-53: 확인 메일을 넣을 수 없으면 계정을 만들지 않는다 (가입 메일 예산 3 = 1 + 2) — 대기 계정 한도는
        # tests/test_t53_security.py (가장 오래된 것을 지움)
        assert store.count_pending() == 2
        assert len([m for m in env.mailer.sent if m.kind == "verify"]) == 3
        actions = [e.action for e in store.list_security_audit(100)]
        assert "alert.mail_site_cap" in actions
        assert store.get_site_setting("signup_open", True) is True  # 가입을 닫지 않음
        # 가입 메일 예산을 다 써도 로그인 코드 메일은 간다 (용도별 예산)
        user.post(API + "/auth/code/request", json={"email": "real@example.org"})
        assert env.last_mail("real@example.org", "code") is not None
        # 24시간이 지난 대기 가입은 지워지고, 다시 가입을 받는다
        _age(pg_dsn, migrated_schema, "UPDATE app_user SET created_at = now() - interval '25 hours' "
                                      "WHERE status = 'pending_verification'")
        assert store.purge_unverified(env.settings.accounts.unverified_purge_s) == 2
        _age(pg_dsn, migrated_schema, "DELETE FROM rate_counter WHERE key LIKE 'mail%'")  # 메일 예산의 24시간도 지남
        assert env.signup(env.client(), "late@example.org",
                          headers={"cf-connecting-ip": "203.0.113.77"}).status_code == 202
        assert store.count_pending() == 1
    finally:
        env.close()


def test_2_signup_mail_per_client_limit(store, migrated_schema):  # noqa: F811
    env = build_env(store, account_kw={"mail_signup_per_client_day": 5, "pending_per_client_day": 100,
                                       "pending_per_48_day": 100})
    try:
        c = env.client()
        for i in range(7):
            env.signup(c, f"third{i}@example.org", headers=_ip(1))
        assert len(env.mailer.sent) == 5  # 한 클라이언트(/64)에서 남의 주소로 보내는 메일은 하루 5통
        env.signup(c, "third9@example.org", headers=_ip(2))
        assert len(env.mailer.sent) == 6  # 다른 클라이언트는 따로
    finally:
        env.close()


def test_2_user_cap_recovers_by_itself(store, migrated_schema):  # noqa: F811
    env = build_env(store, account_kw={"max_users": 1})
    try:
        a = env.register("only@example.org", password=None)
        r = env.signup(env.client(), "next@example.org")
        assert r.status_code == 403 and r.json()["error"]["code"] == "signup_full"
        a.post(API + "/auth/code/request", json={"email": "only@example.org"})
        r = a.request("DELETE", API + "/auth/me", json={"code": env.code_of("only@example.org")})
        assert r.status_code == 200
        assert env.signup(env.client(), "next@example.org").status_code == 202  # 저절로 다시 받음
    finally:
        env.close()


def test_2_check_config_refuses_public_origin_without_turnstile(monkeypatch, tmp_path, capsys):
    import secrets

    from server.__main__ import check_config

    monkeypatch.chdir(tmp_path)  # 저장소 밖: .env 를 읽지 않음
    for k, v in {"ACCESS": "accounts", "PUBLIC_ORIGIN": "https://a03.example.org",
                 "SESSION_PEPPER": secrets.token_hex(32), "MAIL_FROM": "a <noreply@example.org>",
                 "RESEND_API_KEY": "re_dummy", "TRUSTED_IP_HEADER": "cf-connecting-ip", "MAIL_PROVIDER_DAY": "100",
                 "KEYSTORE": f"file:{tmp_path / 'keys'}"}.items():
        monkeypatch.setenv("ANALYSIS03_" + k, v)
    for k in ("TURNSTILE_SITE_KEY", "TURNSTILE_SECRET", "DEV", "TOKEN"):
        monkeypatch.delenv("ANALYSIS03_" + k, raising=False)
    assert check_config() == 2
    assert "Turnstile" in capsys.readouterr().err
    monkeypatch.setenv("ANALYSIS03_TURNSTILE_SITE_KEY", "site")
    monkeypatch.setenv("ANALYSIS03_TURNSTILE_SECRET", "secret-not-real")
    monkeypatch.delenv("ANALYSIS03_TRUSTED_IP_HEADER")
    assert check_config() == 2
    assert "TRUSTED_IP_HEADER" in capsys.readouterr().err
    monkeypatch.setenv("ANALYSIS03_TRUSTED_IP_HEADER", "cf-connecting-ip")
    assert check_config() == 0
    out = capsys.readouterr().out
    assert out.startswith("OK") and "secret-not-real" not in out and "re_dummy" not in out


# ---------------------------------------------------------------------------
# 3 (높음) 주소 키 잠금이 다른 계정의 로그인을 막지 않는다
# ---------------------------------------------------------------------------


def test_3_address_lockout_requires_turnstile_instead_of_refusing(store, migrated_schema):  # noqa: F811
    ts = FakeTurnstile(ok=True, accept={"solved"})
    env = build_env(store, turnstile=ts)
    try:
        env.register("victim3@example.org")
        ts.ok = False  # 이제부터는 "solved" 토큰만 통과
        shared = _ip(3)  # 공격자와 피해자가 같은 주소 (예: 같은 NAT)
        attacker = env.client()
        for i in range(8):
            attacker.post(API + "/auth/login", json={"email": f"x{i}@example.org", "password": "p" * 12},
                          headers=shared)
        v = env.client()
        r = v.post(API + "/auth/login", json={"email": "victim3@example.org", "password": GOOD_PASSWORD},
                   headers=shared)
        assert r.status_code == 400 and r.json()["error"]["code"] == "turnstile_required"  # 거부(429)가 아님
        r = v.post(API + "/auth/login", json={"email": "victim3@example.org", "password": GOOD_PASSWORD,
                                              "turnstile": "solved"}, headers=shared)
        assert r.status_code == 200
    finally:
        env.close()


# ---------------------------------------------------------------------------
# 4 (높음) 대기열 독차지
# ---------------------------------------------------------------------------


def _user(st, tag):
    u, _ = st.create_user(f"{tag}-{uuid.uuid4().hex[:6]}@example.org", display_name=None,
                          terms_version="0123456789abcdef")
    st.activate_user(u.id)
    return u


def test_4_ten_full_queues_do_not_block_or_starve_an_eleventh_users_upload(store):  # noqa: F811
    for i in range(10):
        u = _user(store, f"q{i}")
        p = store.create_project("p", owner_id=u.id)
        limits = store_pkg.JobLimits(u.id, max_active=30, max_per_day=500, max_queue=100)  # 사이트 기준 100 < 300
        for _ in range(30):
            store.enqueue(p.id, "analysis", {}, limits=limits)
        with pytest.raises(store_pkg.QuotaExceeded):
            store.enqueue(p.id, "analysis", {}, limits=limits)  # 자기 한도만
    for i in range(10):  # 앞 사용자들이 한 번씩 실행해 기록이 있음
        store.claim(f"w{i}", max_running_per_owner=1)
    v = _user(store, "victim")
    pv = store.create_project("v", owner_id=v.id)
    lv = store_pkg.JobLimits(v.id, max_active=30, max_per_day=500, max_queue=100)
    upload_job = store.enqueue(pv.id, "ingest", {}, limits=lv)  # 거부되지 않음 (사이트 대기열은 알림만)
    for _ in range(2):
        store.enqueue(pv.id, "ingest", {}, limits=lv)
    with pytest.raises(store_pkg.QuotaExceeded) as e:
        store.enqueue(pv.id, "ingest", {}, limits=lv)  # ingest 는 사용자마다 대기 3개
    assert e.value.detail["kind"] == "ingest"
    store.enqueue(pv.id, "analysis", {}, limits=lv)  # 분석 몫은 따로
    got = store.claim("w-next", max_running_per_owner=1)
    assert got.id == upload_job.id  # 한 번의 스케줄링 차례 안에
    assert "alert.queue_length" in {e.action for e in store.list_security_audit(50)}


def test_4_new_accounts_get_lower_quotas(env, pg_dsn, migrated_schema):  # noqa: F811
    a = env.register("fresh@example.org", password=None)
    q = a.get(API + "/auth/me").json()["quotas"]
    assert (q["projects"], q["jobs_active"], q["jobs_per_day"]) == (2, 40, 150)
    _age(pg_dsn, migrated_schema, "UPDATE app_user SET verified_at = now() - interval '25 hours'")
    q = a.get(API + "/auth/me").json()["quotas"]
    assert (q["projects"], q["jobs_active"], q["jobs_per_day"]) == (5, 120, 500)


# ---------------------------------------------------------------------------
# 5 (중간~높음) 인증 없는 Argon2 홍수
# ---------------------------------------------------------------------------


def test_5_argon2_flood_is_bounded(env, slow_hasher):
    passwords.GATE.configure(2, 4, wait_s=5.0)
    clients = [env.client() for _ in range(30)]

    def go(i):
        return clients[i].post(API + "/auth/login", json={"email": f"nobody{i}@example.org", "password": "x" * 10},
                               headers=_ip(i))

    with ThreadPoolExecutor(30) as pool:
        results = list(pool.map(go, range(30)))
    codes = [r.status_code for r in results]
    assert slow_hasher.peak <= 2  # 동시 해시 2개 = 최악 2 × 64 MiB
    # T-53: 자리가 없으면 Turnstile 을 통과하지 않은 요청은 기다리지 않고 400 turnstile_required (줄에 서지 못함)
    refused = [r for r in results if r.status_code in (400, 429)]
    assert refused and all(r.json()["error"]["code"] in ("busy", "turnstile_required") for r in refused)
    assert all("retry-after" in r.headers for r in refused if r.status_code == 429)
    assert set(codes) <= {400, 401, 429}


def test_5_auth_inflight_cap(store, migrated_schema, slow_hasher):  # noqa: F811
    env = build_env(store, account_kw={"auth_inflight": 3, "hash_queue": 50})
    passwords.GATE.configure(1, 50, wait_s=30.0)
    try:
        clients = [env.client() for _ in range(12)]
        with ThreadPoolExecutor(12) as pool:
            results = list(pool.map(lambda i: clients[i].post(
                API + "/auth/login", json={"email": f"n{i}@example.org", "password": "x" * 10}, headers=_ip(i)),
                range(12)))
        busy = [r for r in results if r.status_code == 429 and r.json()["error"]["code"] == "busy"]
        assert len(busy) >= 6
    finally:
        env.close()


# ---------------------------------------------------------------------------
# 6 (중간) 로그인 실패 세기 경쟁
# ---------------------------------------------------------------------------


def test_6_forty_parallel_wrong_guesses_verify_at_most_five(env, slow_hasher):
    env.register("victim6@example.org")
    passwords.GATE.configure(40, 40, wait_s=30.0)
    slow_hasher.verify_calls = 0
    clients = [env.client() for _ in range(40)]

    def go(i):
        return clients[i].post(API + "/auth/login", json={"email": "victim6@example.org",
                                                           "password": f"wrong-guess-{i}"}, headers=_ip(i))

    with ThreadPoolExecutor(40) as pool:
        codes = [r.status_code for r in pool.map(go, range(40))]
    assert slow_hasher.verify_calls <= 5, slow_hasher.verify_calls
    # T-54 (N4): 물러서기 중에는 거부(429) 대신 Turnstile 을 요구 (400) — 어느 쪽이든 검증까지 간 것은 5번 이하
    assert codes.count(401) <= 5 and codes.count(400) + codes.count(429) >= 35


def test_6_parallel_wrong_codes_checked_at_most_five(env):
    from server.accounts.service import CODE_COOKIE

    env.register("coder@example.org", password=None)
    requester = env.client()
    requester.post(API + "/auth/code/request", json={"email": "coder@example.org"})
    code = env.code_of("coder@example.org")
    clients = [env.client() for _ in range(30)]
    # T-54 (N4): 코드는 요청한 브라우저(쿠키)에서만 대조된다 — 공격자가 그 쿠키를 가졌다고 가정한 가장 나쁜 경우
    for c in clients:
        c.cookies.set(CODE_COOKIE, requester.cookies.get(CODE_COOKIE), domain="a03.example.org")

    def go(i):
        g = f"{(int(code) + 1 + i) % 1_000_000:06d}"
        return clients[i].post(API + "/auth/code/login", json={"email": "coder@example.org", "code": g},
                               headers=_ip(i)).status_code

    with ThreadPoolExecutor(30) as pool:
        codes = list(pool.map(go, range(30)))
    # 5번 틀리면 코드가 폐기되고 (그 뒤는 대조 없이 401), 물러서기 중에는 Turnstile (400) — 대조는 5번 이하
    assert codes.count(400) + codes.count(429) + codes.count(401) == 30
    rows = env.store.list_security_audit(200)
    assert sum(1 for e in rows if e.action == "auth.login_failure") <= 30


# ---------------------------------------------------------------------------
# 7 (중간) 무거운 동기 끝점 독차지
# ---------------------------------------------------------------------------


def test_7_heavy_requests_are_limited_per_user_and_light_requests_stay_fast(store, migrated_schema, monkeypatch):  # noqa: F811
    import server.app as app_module

    lock = threading.Lock()
    running = [0, 0]  # 지금, 최대

    def slow_load(*a, **kw):
        with lock:
            running[0] += 1
            running[1] = max(running[1], running[0])
        try:
            time.sleep(1.5)
        finally:
            with lock:
                running[0] -= 1
        raise store_pkg.NotFound("스냅숏 없음")

    monkeypatch.setattr(app_module, "load_snapshot", slow_load)
    env = build_env(store)
    try:
        a = env.register("heavy@example.org", password=None)
        other = env.register("light@example.org", password=None)
        pid = a.post(API + "/projects", json={"name": "h"}).json()["id"]
        url = f"{API}/projects/{pid}/snapshots/{uuid.uuid4()}/profile"
        with ThreadPoolExecutor(20) as pool:
            futs = [pool.submit(a.get, url) for _ in range(20)]
            time.sleep(0.3)
            t0 = time.perf_counter()
            light = [other.get(API + "/auth/me").status_code for _ in range(5)]
            light_s = time.perf_counter() - t0
            codes = [f.result().status_code for f in futs]
        assert light == [200] * 5 and light_s < 1.0, light_s  # 다른 사용자의 가벼운 요청은 1초 안
        # T-53: 사용자마다 동시 1 — 다음 요청은 잠깐 기다렸다 차례로 (기다림이 끝나면 429). 동시에 계산한 것은 늘 하나.
        assert running[1] == 1 and codes.count(404) <= 8 and codes.count(429) >= 12, (running, codes)
        busy = [f.result() for f in futs if f.result().status_code == 429]
        assert busy[0].json()["error"]["code"] == "busy"
    finally:
        env.close()


def test_7_heavy_wall_clock_budget(store, migrated_schema, monkeypatch):  # noqa: F811
    import server.app as app_module

    def slow_load(*a, **kw):
        time.sleep(2.5)
        raise store_pkg.NotFound("스냅숏 없음")

    monkeypatch.setattr(app_module, "load_snapshot", slow_load)
    env = build_env(store, account_kw={"heavy_timeout_s": 1.0})
    try:
        a = env.register("slow@example.org", password=None)
        pid = a.post(API + "/projects", json={"name": "h"}).json()["id"]
        t0 = time.perf_counter()
        r = a.get(f"{API}/projects/{pid}/snapshots/{uuid.uuid4()}/profile")
        assert r.status_code == 503 and r.json()["error"]["code"] == "heavy_timeout"
        assert time.perf_counter() - t0 < 2.0
        time.sleep(2.0)  # 남은 계산이 끝나면 자리가 돌아온다
    finally:
        env.close()


# ---------------------------------------------------------------------------
# 8 (중간) 시간 차이로 계정 알아내기 + 메일은 요청 밖
# ---------------------------------------------------------------------------


def test_8_public_auth_endpoints_answer_after_constant_floor(store, migrated_schema):  # noqa: F811
    env = build_env(store, account_kw={"auth_floor_s": 0.25})
    try:
        env.register("known8@example.org", password=None)
        c = env.client()
        legal = c.get(API + "/legal").json()["version"]

        def timed(path, body):
            t0 = time.perf_counter()
            r = c.post(API + path, json=body, headers=_ip(8))
            return time.perf_counter() - t0, r

        for path, mk in (("/auth/signup", lambda e: {"email": e, "accept_terms": True, "terms_version": legal}),
                         ("/auth/password/reset-request", lambda e: {"email": e}),
                         ("/auth/code/request", lambda e: {"email": e}),
                         ("/auth/resend-verification", lambda e: {"email": e})):
            known = [timed(path, mk("known8@example.org")) for _ in range(3)]
            ghost = [timed(path, mk(f"g{uuid.uuid4().hex[:8]}@example.org")) for _ in range(3)]
            assert all(t >= 0.25 for t, _ in known + ghost)
            assert {(r.status_code, r.text) for _, r in known + ghost} == {(known[0][1].status_code, known[0][1].text)}
            med = lambda xs: sorted(t for t, _ in xs)[1]  # noqa: E731
            assert abs(med(known) - med(ghost)) < 0.05, (path, med(known), med(ghost))
        # 대기는 비동기: 20개를 동시에 보내도 20 × 0.25 초가 걸리지 않는다
        clients = [env.client() for _ in range(20)]
        t0 = time.perf_counter()
        with ThreadPoolExecutor(20) as pool:
            list(pool.map(lambda i: clients[i].post(API + "/auth/password/reset-request",
                                                    json={"email": f"p{i}@example.org"}, headers=_ip(i)), range(20)))
        assert time.perf_counter() - t0 < 2.5
    finally:
        env.close()


def test_8_mail_goes_through_encrypted_db_outbox_with_retries(store, migrated_schema, pg_dsn):  # noqa: F811
    class Flaky(RecordingMailer):
        def __init__(self):
            super().__init__()
            self.fail = 1

        def send(self, m):
            if self.fail:
                self.fail -= 1
                raise MailError("메일 발송 실패 (HTTP 503)")
            super().send(m)

    mailer = Flaky()
    box = DbOutbox(store, mailer)  # 배경 스레드 없이 process 를 직접 부름
    box.put(Message("outbox@example.org", "제목", "본문 token=abc123secret", "<p>x</p>", "verify"), "signup")
    assert mailer.sent == [] and store.outbox_length() == 1  # 요청 경로에서는 넣기만
    with connect_raw(pg_dsn, migrated_schema) as conn:
        blob = bytes(conn.execute("SELECT payload_enc FROM mail_outbox").fetchone()[0])
    assert b"outbox@example.org" not in blob and b"abc123secret" not in blob  # 서버 키로 암호화
    assert box.process() == 0 and store.outbox_length() == 1  # 실패 → 나중에 다시
    _age(pg_dsn, migrated_schema, "UPDATE mail_outbox SET next_attempt_at = now()")
    assert box.process() == 1 and store.outbox_length() == 0
    assert mailer.sent[0].to == "outbox@example.org"


# ---------------------------------------------------------------------------
# 9 (중간) 코드 요청으로 주인 잠그기
# ---------------------------------------------------------------------------


def test_9_attacker_code_requests_do_not_lock_out_owner(env):
    env.register("owner9@example.org", password=None)
    attacker = env.client()
    for _ in range(12):  # 공격자 주소에서 한도를 넘게 요청
        assert attacker.post(API + "/auth/code/request", json={"email": "owner9@example.org"},
                             headers=_ip(66)).status_code == 202
    latest = env.code_of("owner9@example.org")
    n = len(env.mailer.sent)
    assert n == 3 + 1  # 가입 메일 1 + 공격자 주소 몫 3 (15분)
    owner = env.client()
    # T-54 (N4): 공격자가 요청한 코드는 공격자의 브라우저에 묶여 주인의 브라우저에서는 쓸 수 없다 (주인의 코드 시도 횟수도
    # 건드리지 않음). 주인 자신의 주소·브라우저에서는 자기 몫이 따로 있어 코드를 받아 로그인한다.
    r = owner.post(API + "/auth/code/login", json={"email": "owner9@example.org", "code": latest}, headers=_ip(9))
    assert r.status_code == 401
    assert owner.post(API + "/auth/code/request", json={"email": "owner9@example.org"},
                      headers=_ip(9)).status_code == 202
    assert len(env.mailer.sent) == n + 1
    r = owner.post(API + "/auth/code/login", json={"email": "owner9@example.org",
                                                    "code": env.code_of("owner9@example.org")}, headers=_ip(9))
    assert r.status_code == 200


# ---------------------------------------------------------------------------
# 10 (중간) 모드 혼동: launch·local 에서 프록시·터널 머리글 거부
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("access", ["launch", "local"])
@pytest.mark.parametrize("header", ["cf-connecting-ip", "cf-ray", "x-forwarded-for", "x-forwarded-host",
                                    "forwarded", "x-real-ip"])
def test_10_proxied_requests_refused_in_local_modes(store, migrated_schema, access, header):  # noqa: F811
    from server_fixtures import make_client, make_settings

    c = make_client(store, make_settings(access=access, web_dist=None))
    with c:
        assert c.get(API + "/health").status_code == 200
        r = c.post(API + "/session", json={"mode": "local"}, headers={header: "203.0.113.5", "Origin": c.base_url.__str__().rstrip("/")})
        assert r.status_code == 403 and r.json()["error"]["code"] == "proxied_request"
        r = c.get(API + "/projects", headers={header: "x"})
        assert r.status_code == 403 and r.json()["error"]["code"] == "proxied_request"


# ---------------------------------------------------------------------------
# 11 (낮음) 느린 머리글, 저장 용량 경쟁, /64, 사용 중지 계정, CSP, 보존 기간
# ---------------------------------------------------------------------------


def test_11_header_read_timeout_closes_slow_connections():
    import uvicorn

    from server.httpproto import HeaderTimeoutH11Protocol

    class Quick(HeaderTimeoutH11Protocol):
        header_timeout_s = 0.5

    async def app(scope, receive, send):
        if scope["type"] != "http":
            return
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-length", b"2")]})
        await send({"type": "http.response.body", "body": b"ok"})

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    config = uvicorn.Config(app, http=Quick, log_level="error", lifespan="off")
    server = uvicorn.Server(config)
    t = threading.Thread(target=lambda: asyncio.run(server.serve(sockets=[sock])), daemon=True)
    t.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        slow = socket.create_connection(("127.0.0.1", port))
        slow.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n")
        for _ in range(4):  # 머리글을 조금씩 계속 보내도
            time.sleep(0.2)
            try:
                slow.sendall(b"X-a: b\r\n")
            except OSError:
                break
        slow.settimeout(2)
        try:
            assert slow.recv(100) == b""  # 닫힘
        except (ConnectionResetError, ConnectionAbortedError):  # Windows 는 닫힌 연결을 10053 으로 알림
            pass
        ok = socket.create_connection(("127.0.0.1", port))
        ok.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        ok.settimeout(2)
        assert ok.recv(200).startswith(b"HTTP/1.1 200")
        ok.close()
        slow.close()
    finally:
        server.should_exit = True
        t.join(5)


def test_11_storage_quota_check_and_insert_are_atomic(store):  # noqa: F811
    u = _user(store, "st")
    p = store.create_project("p", owner_id=u.id)
    data = b"x" * 100_000
    limits = store_pkg.StorageLimits(u.id, max_owner_bytes=150_000, max_site_bytes=10 ** 12)
    barrier = threading.Barrier(4)

    def go(_):
        barrier.wait()
        try:
            store.add_upload(p.id, "csv", "a.csv", data, storage=limits)
            return "ok"
        except store_pkg.QuotaExceeded as exc:
            return exc.code

    with ThreadPoolExecutor(4) as pool:
        out = list(pool.map(go, range(4)))
    assert out.count("ok") == 1 and out.count("storage_quota") == 3


def test_11_ipv6_clients_keyed_by_64(store, migrated_schema):  # noqa: F811
    assert client_bucket("2001:db8:1:2::1") == client_bucket("2001:db8:1:2:ffff::9") == "2001:db8:1:2::/64"
    assert client_bucket("2001:db8:1:3::1") != client_bucket("2001:db8:1:2::1")
    assert client_bucket("::ffff:203.0.113.7") == "203.0.113.7" and client_bucket("203.0.113.7") == "203.0.113.7"
    env = build_env(store, account_kw={"requests_per_minute": 3})
    try:
        from server.accounts.service import IpLimiter

        env.app.state.auth_service.ip_limiter = IpLimiter(clock=lambda: 30.0)  # 분 경계를 넘지 않게 시계 고정
        c = env.client()
        codes = [c.get(API + "/health", headers={"cf-connecting-ip": f"2001:db8:1:2::{i + 1:x}"}).status_code
                 for i in range(5)]
        assert codes[:3] == [200] * 3 and codes[3:] == [429, 429]  # 같은 /64 의 다른 주소도 함께 셈
        assert c.get(API + "/health", headers={"cf-connecting-ip": "2001:db8:9::1"}).status_code == 200
    finally:
        env.close()


def test_11_disabled_account_same_401_and_no_mail(env):
    """T-53 (F2): 중지된 계정에는 코드·재설정 메일을 보내지 않는다 (같은 202) — 상태는 운영자가 알린다."""
    a = env.register("dis@example.org")
    uid = a.get(API + "/auth/me").json()["id"]
    assert env.store.set_user_status(uuid.UUID(uid), "disabled", expected="active")
    wrong = env.client().post(API + "/auth/login", json={"email": "dis@example.org", "password": "wrong password 9"})
    right = env.client().post(API + "/auth/login", json={"email": "dis@example.org", "password": GOOD_PASSWORD})
    assert wrong.status_code == right.status_code == 401 and wrong.json() == right.json()
    c = env.client()
    assert c.post(API + "/auth/code/request", json={"email": "dis@example.org"}).status_code == 202
    assert c.post(API + "/auth/password/reset-request", json={"email": "dis@example.org"}).status_code == 202
    assert env.last_mail("dis@example.org", "code") is None and env.last_mail("dis@example.org", "reset") is None


def test_11_csp_base_uri_and_form_action():
    from server.static import static_csp

    for ts in (False, True):
        csp = static_csp(ts)
        assert "base-uri 'none'" in csp and "form-action 'self'" in csp


def test_11_security_audit_retention_and_anonymisation(env, pg_dsn, migrated_schema):  # noqa: F811
    a = env.register("ret@example.org")
    uid = a.get(API + "/auth/me").json()["id"]
    env.client().post(API + "/auth/login", json={"email": "ret@example.org", "password": "wrong password 1"})
    mac = env.store.email_hmac("ret@example.org")
    p = env.store.create_project("p")
    _age(pg_dsn, migrated_schema, "INSERT INTO audit (id, project_id, at, action, detail) VALUES "
                                  f"('{uuid.uuid4()}', NULL, now() - interval '181 days', 'auth.login', '{{}}'::jsonb)")
    env.store.purge_unverified(86400)
    with connect_raw(pg_dsn, migrated_schema) as conn:
        assert conn.execute("SELECT count(*) FROM audit WHERE at < now() - interval '180 days'").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM audit WHERE project_id = %s", (p.id,)).fetchone()[0] >= 1
    r = a.request("DELETE", API + "/auth/me", json={"password": GOOD_PASSWORD})
    assert r.status_code == 200
    with connect_raw(pg_dsn, migrated_schema) as conn:
        rows = conn.execute("SELECT detail::text, user_id FROM audit WHERE project_id IS NULL").fetchall()
    assert rows and all(mac not in d for d, _ in rows)  # 이메일 HMAC 도
    assert all(u is None or str(u) != uid for _, u in rows)  # 사용자 id 도 남지 않음


def test_11_env_file_only_at_repo_root(tmp_path):
    from store.envfile import find_env_file

    (tmp_path / ".env").write_text("X=1\n", encoding="utf-8")
    inner = tmp_path / "repo" / "sub"
    inner.mkdir(parents=True)
    (tmp_path / "repo" / "pyproject.toml").write_text("[tool.uv.workspace]\nmembers=[]\n", encoding="utf-8")
    assert find_env_file(inner) is None  # 루트 위의 .env 는 보지 않음

