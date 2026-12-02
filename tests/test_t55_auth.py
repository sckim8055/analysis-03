"""T-55 F3+F5+F6 (높음): 인증 메일과 비밀번호 추측 — 모델을 단순하게.

(a) 가입은 확인 화면에서 비밀번호를 정해야 끝난다 (코드만 쓰는 계정 없음 — tests/test_t50_auth_api 의
    test_password_rules·test_passwordless_account_must_set_password_through_reset_link 도).
(b) 인증 메일 사이트 예산을 몫으로: 알려진 기기 25 · 익명 25 · 관리자 10. 익명 요청은 다른 몫을 쓸 수 없고 /48 하루 6.
    몫이 바닥나면 /auth/config 의 auth_mail_available 이 알린다.
(c) 받는 주소 상한 뒤에도 한 시간에 한 통 (Turnstile 을 통과한 요청).
(d) 알려진 기기가 아닌 요청의 비밀번호 실패는 계정마다 24시간 50 번 — 그 뒤 그런 기기의 비밀번호 방법만 닫힘, 주인에게
    하루 한 통 알림 (관리자 몫).

DSN 은 ``ANALYSIS03_TEST_DSN`` 에서만. Argon2 는 가짜 해시 (메모리 1 GB 아래).
"""

from __future__ import annotations

import pytest
from accounts_fixtures import ADMIN_EMAIL, API, GOOD_PASSWORD, build_env
from store_fixtures import connect_raw, migrated_schema, pg_dsn, pg_schema, store  # noqa: F401
from test_t52_security import SlowHasher
from test_t53_security import ip4

from server.accounts import passwords
from server.accounts.service import DEVICE_COOKIE
from server.middleware import SecurityMiddleware
from server.settings import SettingsError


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


def _auth_mails(env, to=None):
    return [m for m in env.mailer.sent if m.kind in ("code", "reset") and (to is None or m.to == to)]


def _age_rate(pg_dsn, schema, prefix: str, hours: int) -> None:  # noqa: F811
    with connect_raw(pg_dsn, schema) as conn:
        conn.execute("UPDATE rate_counter SET window_start = window_start - make_interval(hours => %s), "
                     "last_at = last_at - make_interval(hours => %s) WHERE key LIKE %s", (hours, hours, prefix + "%"))


# ---------------------------------------------------------------------------
# (a) 가입은 비밀번호와 함께
# ---------------------------------------------------------------------------


def test_a_signup_completes_only_with_password(env):
    c = env.client()
    assert env.signup(c, "pwreq@example.org").status_code == 202
    token = env.token_of("pwreq@example.org", "verify")
    r = env.verify(c, token, password=None)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"
    r = env.verify(c, token, password="short")
    assert r.status_code == 422 and r.json()["error"]["code"] == "password_too_short"
    r = env.verify(c, token)  # 토큰은 앞의 실패로 쓰이지 않았음
    assert r.status_code == 200 and r.json()["has_password"] is True
    assert env.client().post(API + "/auth/login", json={"email": "pwreq@example.org",
                                                         "password": GOOD_PASSWORD}).status_code == 200


# ---------------------------------------------------------------------------
# (b) 몫: 익명 요청은 알려진 기기·관리자 몫을 쓸 수 없다
# ---------------------------------------------------------------------------


def test_b_anonymous_flood_cannot_consume_known_or_admin_share(env):
    admin = env.register(ADMIN_EMAIL)
    victim = env.register("known@example.org")  # 로그인한 브라우저 = 알려진 기기
    targets = [f"t{i}@example.org" for i in range(8)]
    for e in targets:
        env.register(e)
    cfg = env.settings.accounts
    assert (cfg.mail_auth_known_day, cfg.mail_auth_anonymous_day, cfg.mail_admin_reserve, cfg.mail_auth_per_48_day) \
        == (25, 25, 10, 6)
    # 한 /24 는 하루 6 통에서 멈춤 (익명 몫 25 보다 한참 아래)
    for i in range(20):
        env.client().post(API + "/auth/code/request", json={"email": targets[i % 8]}, headers=ip4(500))
    assert len(_auth_mails(env)) == 6
    # 공격자가 /24 를 여럿 쓰면 익명 몫(25)까지만
    sent = 0
    for net in range(40):
        for k in range(3):
            env.client().post(API + "/auth/password/reset-request", json={"email": targets[(net + k) % 8]},
                              headers=ip4(600 + net))
    sent = len(_auth_mails(env))
    assert sent == 25, sent
    cfgs = env.client().get(API + "/auth/config").json()
    assert cfgs["auth_mail_available"] == {"known": True, "anonymous": False}
    st = env.store
    assert st.rate_state_moving("mail_share:known").current == 0 and st.rate_state_moving("mail_share:admin").current == 0
    # 알려진 기기의 주인은 받는다 (그 주소의 알려진 기기 쿠키)
    assert victim.post(API + "/auth/code/request", json={"email": "known@example.org"},
                       headers=ip4(700)).status_code == 202
    assert len(_auth_mails(env, "known@example.org")) == 1
    # 같은 기기 쿠키라도 다른 주소에 쓰면 알려진 기기가 아님 → 익명 몫 (바닥) → 보내지 않음
    victim.post(API + "/auth/code/request", json={"email": targets[0]}, headers=ip4(701))
    assert len(_auth_mails(env)) == 26
    # 관리자 계정은 관리자 몫 (알려진 기기 없이도)
    env.client().post(API + "/auth/code/request", json={"email": ADMIN_EMAIL}, headers=ip4(702))
    assert len(_auth_mails(env, ADMIN_EMAIL)) == 1
    assert admin.get(API + "/auth/me").status_code == 200


def test_b_settings_shares_must_fit_auth_budget():
    from accounts_fixtures import account_settings

    with pytest.raises(SettingsError, match="MAIL_AUTH_KNOWN_DAY"):
        account_settings(mail_auth_known_day=40)
    with pytest.raises(SettingsError, match="MAIL_AUTH_PER_48_DAY"):
        account_settings(mail_auth_per_48_day=25)


# ---------------------------------------------------------------------------
# (c) 받는 주소 상한 뒤 한 시간에 한 통
# ---------------------------------------------------------------------------


def test_c_recipient_ceiling_then_one_per_hour(env, pg_dsn, migrated_schema):  # noqa: F811
    env.register("ceil@example.org")
    for net in range(20):  # 서로 다른 /24 20 곳에서 (주소, /24) 마다 5 → 받는 주소 전체 15
        for _ in range(2):
            env.client().post(API + "/auth/code/request", json={"email": "ceil@example.org"}, headers=ip4(net))
    assert len(_auth_mails(env, "ceil@example.org")) == 16  # 15 + 상한 뒤 이번 시간의 한 통
    victim = env.client()
    victim.post(API + "/auth/password/reset-request", json={"email": "ceil@example.org"}, headers=ip4(900))
    assert len(_auth_mails(env, "ceil@example.org")) == 16  # 이 시간의 한 통은 이미 씀
    _age_rate(pg_dsn, migrated_schema, "mail_rcpt_hour:", 1)  # 한 시간 뒤
    victim.post(API + "/auth/password/reset-request", json={"email": "ceil@example.org"}, headers=ip4(900))
    assert len(_auth_mails(env, "ceil@example.org")) == 17
    assert env.last_mail("ceil@example.org", "reset") is not None


# ---------------------------------------------------------------------------
# (d) 비밀번호 추측: 알려지지 않은 기기는 계정마다 24시간 50 번
# ---------------------------------------------------------------------------


def test_d_password_guessing_bounded_for_unknown_devices(env, fake_hash, pg_dsn, migrated_schema):  # noqa: F811
    owner = env.register("guess@example.org")
    device = owner.cookies.get(DEVICE_COOKIE)
    assert device
    owner.post(API + "/auth/logout", json={})
    attacker = env.client()
    codes: dict = {}
    calls_before = fake_hash.verify_calls
    for i in range(60):
        r = attacker.post(API + "/auth/login", json={"email": "guess@example.org", "password": f"guess {i}",
                                                     "turnstile": "t"}, headers=ip4(1000 + i))
        key = r.status_code if r.status_code != 429 else r.json()["error"]["code"]
        codes[key] = codes.get(key, 0) + 1
    verified = fake_hash.verify_calls - calls_before
    assert codes == {401: 50, "password_locked": 10}, codes
    assert verified == 50  # 닫힌 뒤에는 해시조차 하지 않음
    r = attacker.post(API + "/auth/login", json={"email": "guess@example.org", "password": GOOD_PASSWORD,
                                                 "turnstile": "t"}, headers=ip4(1100))
    assert r.status_code == 429 and r.json()["error"]["detail"]["alternatives"] == ["code_login", "password_reset"]
    # 주인에게 알림 메일 한 통 (T-56 N2: 알림 몫 — 관리자 몫이 아님)
    notices = [m for m in env.mailer.sent if m.kind == "notice" and m.to == "guess@example.org"]
    assert len(notices) == 1 and env.store.rate_state_moving("mail_share:notice").current == 1
    assert env.store.rate_state_moving("mail_share:admin").current == 0
    # 없는 주소도 같은 규칙 (계정이 있는지 알려 주지 않음)
    for i in range(51):
        r = attacker.post(API + "/auth/login", json={"email": "nobody@example.org", "password": f"g {i}",
                                                     "turnstile": "t"}, headers=ip4(1200 + i))
    assert r.status_code == 429 and r.json()["error"]["code"] == "password_locked"
    # 주인: 알려진 기기에서는 비밀번호로 됨 (계정 물러서기는 Turnstile 로 통과)
    me = env.client()
    me.cookies.set(DEVICE_COOKIE, device, domain="a03.example.org")
    r = me.post(API + "/auth/login", json={"email": "guess@example.org", "password": GOOD_PASSWORD, "turnstile": "t"},
                headers=ip4(1300))
    assert r.status_code == 200, r.text
    # 코드 로그인과 재설정도 열려 있음 (새 기기에서도)
    other = env.client()
    assert other.post(API + "/auth/code/request", json={"email": "guess@example.org"},
                      headers=ip4(1301)).status_code == 202
    r = other.post(API + "/auth/code/login", json={"email": "guess@example.org", "code": env.code_of("guess@example.org")},
                   headers=ip4(1301))
    assert r.status_code == 200
    # 하루 뒤에는 다시 50 번
    _age_rate(pg_dsn, migrated_schema, "pw_unknown:", 25)
    r = env.client().post(API + "/auth/login", json={"email": "guess@example.org", "password": GOOD_PASSWORD,
                                                     "turnstile": "t"}, headers=ip4(1302))
    assert r.status_code == 200
    print(f"\n[F3d measured] unknown-device password attempts per account per 24h: {codes[401]} verified, "
          f"{codes['password_locked']} refused before hashing; notices sent {len(notices)}")


# ---------------------------------------------------------------------------
# F7: 초대 방식이면 IPv4 클라이언트의 인증 처리 중 한도 4 → 8
# ---------------------------------------------------------------------------


def test_f7_invite_mode_doubles_ipv4_auth_inflight(store):  # noqa: F811
    from accounts_fixtures import make_settings

    open_mw = SecurityMiddleware(None, make_settings(), auth_service=object())
    invite_mw = SecurityMiddleware(None, make_settings(account_kw={"signup_mode": "invite"}), auth_service=object())
    assert open_mw._auth_client_cap("203.0.113.5") == 4
    assert invite_mw._auth_client_cap("203.0.113.5") == 8
    assert invite_mw._auth_client_cap("2001:db8:1:2::/64") == 4
