"""T-56 N2 (높음): 알려진 사용자가 처음 쓰는 기기에서 계속 잠기는 사슬 (비밀번호 50번 실패 → password_locked, 받는 주소
메일 상한, 브라우저에 묶인 코드) 을 끊는다.

- 받는 주소마다 하루 3통 뒤의 인증 메일과 잠금 알림에는 어느 브라우저에서나 쓸 수 있는 재설정 링크 (주소 전체 입력은
  그대로). 재설정을 마치면 그 기기는 바로 알려진 기기, password_locked 는 풀림.
- 상한 뒤 "한 시간에 한 통" 자리는 그 주소로 오늘 이미 3통 이상 보내게 한 곳(/48, IPv4 /24)에는 주지 않음.
- 상한 때문에 보내지 않으면 202 에 정직한 안내 (``mail_limited``) — 없는 주소도 같은 수에서 같은 답.
- password_locked 의 retry_after 는 움직이는 창의 실제 값. 잠금 알림은 자기 몫 (5/일), 관리자 몫이 아님.
- 알려진 기기 쿠키는 비밀번호 변경·재설정으로 무효 (계정 시대).

DSN 은 ``ANALYSIS03_TEST_DSN`` 에서만. Argon2 는 가짜 해시.
"""

from __future__ import annotations

import re

import pytest
from accounts_fixtures import API, GOOD_PASSWORD, build_env
from server.accounts import passwords
from server.accounts.service import DEVICE_COOKIE, MAIL_LIMITED_MESSAGE
from store_fixtures import (  # noqa: F401
    connect_raw,
    migrated_schema,
    pg_dsn,
    pg_schema,
    store,
)
from test_t52_security import SlowHasher
from test_t53_security import ip4

VICTIM = "victim@example.org"
NEW_PASSWORD = "a brand new long passphrase 42"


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


def net6(i: int, host: int = 7) -> dict:
    """서로 다른 /48 (2001:db8:<c000+i>::/48)."""
    return {"cf-connecting-ip": f"2001:db8:{0xC000 + i:x}:{i:x}::{host:x}"}


def _mails(env, to):
    return [m for m in env.mailer.sent if m.to == to]


def _link_token(text: str) -> str | None:
    m = re.search(r"#/reset\?token=([A-Za-z0-9_\-]+)", text)
    return None if m is None else m.group(1)


def test_n2_full_chain_from_twenty_networks_victim_recovers_with_attacker_triggered_mail(env, fake_hash):
    victim_known = env.register(VICTIM)
    old_device = victim_known.cookies.get(DEVICE_COOKIE)
    victim_known.post(API + "/auth/logout", json={})
    ts = env.turnstile
    svc = env.app.fastapi.state.auth_service
    st = env.store
    mac = st.email_hmac(VICTIM)
    assert svc.device_ok(old_device, mac)

    # 1단계: 서로 다른 /48 에서 틀린 비밀번호 60 번 (알려지지 않은 기기)
    t0 = len(ts.calls)
    codes: dict = {}
    for i in range(60):
        c = env.client()
        r = c.post(API + "/auth/login", json={"email": VICTIM, "password": f"wrong guess {i}"}, headers=net6(i // 5))
        if r.status_code == 400 and r.json()["error"]["code"] == "turnstile_required":
            r = c.post(API + "/auth/login", json={"email": VICTIM, "password": f"wrong guess {i}", "turnstile": "t"},
                       headers=net6(i // 5))
        key = r.status_code if r.status_code != 429 else r.json()["error"]["code"]
        codes[key] = codes.get(key, 0) + 1
    phase1_ts = len(ts.calls) - t0
    assert codes.get(401) == 50 and codes.get("password_locked") == 10, codes

    # 잠금 알림: 알림 몫 (관리자 몫이 아님) + 재설정 링크
    notices = [m for m in _mails(env, VICTIM) if m.kind == "notice"]
    assert len(notices) == 1 and _link_token(notices[0].text)
    assert st.rate_state_moving("mail_share:notice").current == 1
    assert st.rate_state_moving("mail_share:admin").current == 0

    # 피해자의 새 기기: password_locked, retry_after 는 실제 남은 시간 (실패는 모두 지금 조각 → 23~24시간)
    fresh = env.client()
    r = fresh.post(API + "/auth/login", json={"email": VICTIM, "password": GOOD_PASSWORD, "turnstile": "t"},
                   headers=net6(900))
    assert r.status_code == 429 and r.json()["error"]["code"] == "password_locked"
    retry = r.json()["error"]["detail"]["retry_after"]
    assert 23 * 3600 - 5 <= retry <= 24 * 3600 and r.headers["retry-after"] == str(retry), retry

    # 2단계: 공격자가 20 개 /48 에서 코드 요청 (받는 주소 상한·익명 몫을 써 버리려고)
    t1 = len(ts.calls)
    n0 = len(_mails(env, VICTIM))
    limited = 0
    for i in range(40):
        r = env.client().post(API + "/auth/code/request", json={"email": VICTIM, "turnstile": "t"},
                              headers=net6(100 + i % 20, host=i))
        assert r.status_code == 202
        limited += bool(r.json().get("mail_limited"))
    phase2_ts = len(ts.calls) - t1
    attacker_mails = _mails(env, VICTIM)[n0:]
    codes_sent = [m for m in attacker_mails if m.kind == "code"]
    # 받는 주소 상한 15 (+ 한 시간 한 통; 공격자의 각 /48 은 2통씩만 써서 그 자리를 얻을 수 있음 — 남은 위험)
    assert 15 <= len(codes_sent) <= 16, len(codes_sent)
    # 첫 3통 뒤의 메일에는 모두 재설정 링크
    assert all(_link_token(m.text) is None for m in codes_sent[:3])
    assert all(_link_token(m.text) for m in codes_sent[3:])
    assert limited >= 20

    # 피해자의 새 기기에서 스스로 요청 → 정직한 안내 (상한)
    r = fresh.post(API + "/auth/code/request", json={"email": VICTIM, "turnstile": "t"}, headers=net6(900))
    assert r.status_code == 202 and r.json()["mail_limited"] is True and r.json()["message"] == MAIL_LIMITED_MESSAGE

    # 피해자가 공격자가 부른 마지막 메일의 링크로 (처음 쓰는 브라우저에서) 되찾음 — 메일 한 통
    token = _link_token(codes_sent[-1].text)
    brand_new = env.client()
    peek = brand_new.post(API + "/auth/password/reset/peek", json={"token": token}, headers=net6(901))
    assert peek.status_code == 200
    r = brand_new.post(API + "/auth/password/reset", json={"token": token, "new_password": NEW_PASSWORD,
                                                           "email": VICTIM}, headers=net6(901))
    assert r.status_code == 200, r.text
    new_device = brand_new.cookies.get(DEVICE_COOKIE)
    assert svc.device_ok(new_device, mac)
    # 재설정한 기기는 알려진 기기 → 로그아웃 뒤 비밀번호 로그인이 바로 됨
    brand_new.post(API + "/auth/logout", json={})
    r = brand_new.post(API + "/auth/login", json={"email": VICTIM, "password": NEW_PASSWORD, "turnstile": "t"},
                       headers=net6(901))
    assert r.status_code == 200, r.text
    # password_locked 도 풀림 → 또 다른 새 기기에서도 됨
    r = env.client().post(API + "/auth/login", json={"email": VICTIM, "password": NEW_PASSWORD, "turnstile": "t"},
                          headers=net6(902))
    assert r.status_code == 200, r.text
    # 예전 알려진 기기 쿠키는 재설정으로 무효 (N7)
    assert not svc.device_ok(old_device, mac)
    # 남은 재설정 링크도 끝
    other = _link_token(codes_sent[-2].text)
    r = env.client().post(API + "/auth/password/reset/peek", json={"token": other}, headers=net6(903))
    assert r.status_code == 400
    print(f"\n[N2 measured] attacker: phase1 {phase1_ts} Turnstiles (60 guesses, 50 verified), phase2 {phase2_ts} "
          f"Turnstiles ({len(codes_sent)} code mails reached the victim, {len(codes_sent) - 3} with a reset link); "
          f"victim: regained access with 1 attacker-triggered mail; password_locked retry_after {retry}s")


def test_n2_hour_slot_not_given_to_a_network_that_already_used_three(env, pg_dsn, migrated_schema):  # noqa: F811
    env.register("slot@example.org")
    # 공격자 /24 하나가 5통 (그 곳의 하루 한도) → 나머지 /24 5곳이 2통씩 → 15 (상한)
    for k in range(5):  # 코드 요청은 (주소, 클라이언트) 15분 3번 → 나머지는 재설정 요청
        path = "/auth/code/request" if k < 3 else "/auth/password/reset-request"
        env.client().post(API + path, json={"email": "slot@example.org"}, headers=ip4(10))
    for net in range(5):
        for _ in range(2):
            env.client().post(API + "/auth/code/request", json={"email": "slot@example.org"}, headers=ip4(20 + net))
    sent = len([m for m in _mails(env, "slot@example.org") if m.kind in ("code", "reset")])
    assert sent == 15
    # 3통 이상 쓴 곳(ip4(10)·ip4(20) 은 2통이라 해당 안 됨)은 한 시간 자리를 얻지 못함
    r = env.client().post(API + "/auth/password/reset-request", json={"email": "slot@example.org"}, headers=ip4(10))
    assert r.json().get("mail_limited") is True
    assert len([m for m in _mails(env, "slot@example.org") if m.kind in ("code", "reset")]) == 15
    # 처음 보는 곳(주인)은 그 자리를 얻음
    r = env.client().post(API + "/auth/password/reset-request", json={"email": "slot@example.org"}, headers=ip4(99))
    assert r.status_code == 202 and not r.json().get("mail_limited")
    assert env.last_mail("slot@example.org", "reset") is not None
    # 같은 시간 안의 다음 요청은 상한 안내
    r = env.client().post(API + "/auth/password/reset-request", json={"email": "slot@example.org"}, headers=ip4(98))
    assert r.json().get("mail_limited") is True


def test_n2_ceiling_notice_reveals_nothing_about_account_existence(env):
    env.register("exists@example.org")
    seq_real, seq_none = [], []
    for net in range(12):
        for k in range(2):
            for email, seq, base in (("exists@example.org", seq_real, 200), ("nobody-x@example.org", seq_none, 400)):
                path = "/auth/code/request" if k == 0 else "/auth/password/reset-request"
                r = env.client().post(API + path, json={"email": email}, headers=ip4(base + net))
                seq.append((r.status_code, r.json()))
    assert seq_real == seq_none
    assert any(b.get("mail_limited") for _s, b in seq_real)
    # 몫이 바닥난 뒤에도 같음 (있는 계정은 몫이 바닥이면 받는 주소 수를 돌려주고, 없는 주소도 똑같이)
    st = env.store
    st.rate_add_moving("mail_share:anonymous", n=100)
    a = env.client().post(API + "/auth/code/request", json={"email": "exists@example.org"}, headers=ip4(700))
    b = env.client().post(API + "/auth/code/request", json={"email": "nobody-x@example.org"}, headers=ip4(701))
    assert a.json() == b.json()


def test_n2_password_change_invalidates_other_device_cookies(env):
    a = env.register("epoch@example.org")
    svc = env.app.fastapi.state.auth_service
    mac = env.store.email_hmac("epoch@example.org")
    first = a.cookies.get(DEVICE_COOKIE)
    b = env.client()
    assert b.post(API + "/auth/login", json={"email": "epoch@example.org", "password": GOOD_PASSWORD},
                  headers=ip4(5)).status_code == 200
    second = b.cookies.get(DEVICE_COOKIE)
    assert svc.device_ok(first, mac) and svc.device_ok(second, mac)
    r = b.post(API + "/auth/password/change", json={"current_password": GOOD_PASSWORD, "new_password": NEW_PASSWORD},
               headers=ip4(5))
    assert r.status_code == 200, r.text
    assert not svc.device_ok(first, mac) and not svc.device_ok(second, mac)
    assert svc.device_ok(b.cookies.get(DEVICE_COOKIE), mac)  # 바꾼 기기는 새 쿠키


def test_n2_retry_after_follows_the_moving_window(env, pg_dsn, migrated_schema):  # noqa: F811
    st = env.store
    key = "pw_unknown:retrytest"
    st.rate_add_moving(key, n=30)
    with connect_raw(pg_dsn, migrated_schema) as conn:  # 30 번은 20시간 전 조각으로
        conn.execute("UPDATE rate_counter SET window_start = window_start - interval '20 hours' WHERE key = %s", (key,))
    st.rate_add_moving(key, n=25)
    # 합 55 ≥ 50; 20시간 전 조각이 빠지면 25 < 50 → 약 4시간 뒤
    left = st.rate_moving_retry(key, 50)
    assert 3 * 3600 - 5 <= left <= 4 * 3600 + 1, left
    assert st.rate_moving_retry(key, 100) == 0
