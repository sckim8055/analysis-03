"""F10 (C3·C4): Turnstile 이 설정된 계정 모드에서만 정적 UI 의 CSP 가 Turnstile 출처 하나를 허용하는지, 재현 패키지의
작업 폴더 명령(CD) 안내가 README 와 analysis.sps 맨 앞에 같은 꼴로 있는지.

계정 모드 앱은 테스트 PostgreSQL 이 있어야 만든다 (``ANALYSIS03_TEST_DSN``; 없으면 그 시험만 건너뜀).
"""

from __future__ import annotations

import secrets

import pytest
from accounts_fixtures import PUBLIC, account_settings
from fastapi.testclient import TestClient
from server_fixtures import BASE
from store_fixtures import migrated_schema, pg_dsn, pg_schema, store  # noqa: F401
from test_repro_package import ANALYSES, SCORES
from repro_fixtures import small_sample

from repro import build_files, validate_syntax
from repro.readme import CD_FORM, CD_RULE
from server.app import create_app
from server.settings import Settings
from server.static import STATIC_CSP, TURNSTILE_ORIGIN, static_csp

INDEX = b"<!doctype html><title>analysis-03</title>"


@pytest.fixture
def dist(tmp_path):
    root = tmp_path / "dist"
    root.mkdir()
    (root / "index.html").write_bytes(INDEX)
    return root


def _directives(csp: str) -> dict[str, list[str]]:
    out = {}
    for part in csp.split(";"):
        words = part.split()
        if words:
            out[words[0]] = words[1:]
    return out


def test_static_csp_without_turnstile_is_unchanged():
    assert static_csp(False) == STATIC_CSP
    assert "cloudflare" not in STATIC_CSP and "frame-src" not in STATIC_CSP


def test_static_csp_with_turnstile_adds_exactly_one_origin():
    d = _directives(static_csp(True))
    assert d["script-src"] == ["'self'", TURNSTILE_ORIGIN]
    assert d["frame-src"] == [TURNSTILE_ORIGIN]
    assert d["connect-src"] == ["'self'"] and d["frame-ancestors"] == ["'none'"]
    assert d["default-src"] == ["'self'"]
    base = _directives(STATIC_CSP)
    for k, v in base.items():  # 나머지는 그대로
        if k != "script-src":
            assert d[k] == v, k


def test_launch_mode_ui_has_no_turnstile_origin(dist):
    settings = Settings(token=secrets.token_urlsafe(32), port=8765, web_dist=dist)
    with TestClient(create_app(settings, store=None), base_url=BASE) as c:
        assert c.get("/").headers["content-security-policy"] == STATIC_CSP


@pytest.mark.parametrize("turnstile", [False, True])
def test_accounts_mode_ui_csp_follows_turnstile_setting(store, migrated_schema, dist, turnstile):  # noqa: F811
    from server.accounts.mailer import Outbox, RecordingMailer

    # T-52: 공개 주소에서는 Turnstile 이 반드시 있다 — Turnstile 없는 경우는 루프백(로컬 시험) 주소에서만
    base = PUBLIC if turnstile else "http://localhost:8765"
    kw = {"turnstile_site_key": "site-key", "turnstile_secret": "secret-x"} if turnstile else {
        "public_origin": base, "trusted_ip_header": None, "turnstile_site_key": None, "turnstile_secret": None}
    settings = Settings(token=secrets.token_urlsafe(32), port=8765, access="accounts",
                        accounts=account_settings(**kw), web_dist=dist)
    app = create_app(settings, store, outbox=Outbox(RecordingMailer(), sync=True))
    with TestClient(app, base_url=base) as c:
        r = c.get("/")
        assert r.status_code == 200 and r.content == INDEX
        assert r.headers["content-security-policy"] == static_csp(turnstile)
        # API 응답의 CSP 는 그대로 (외부 출처 없음)
        api_csp = c.get("/api/v1/auth/config").headers["content-security-policy"]
        assert "cloudflare" not in api_csp


def test_repro_cd_instruction_is_first_and_exact():
    files = build_files(small_sample(), analyses=ANALYSES, scores=SCORES, engine_version="0.1.0",
                        generated_at="2026-11-29T09:30:00+09:00")
    sps = files["analysis.sps"].decode("utf-8-sig")
    lines = sps.splitlines()
    assert lines[0] == "* Encoding: UTF-8."  # SPSS 가 첫 줄에서 읽는 인코딩 표시
    assert CD_FORM == "CD 'C:\\폴더 경로'."
    assert lines[1].startswith("* 먼저 할 일") and "CD 명령" in lines[1]
    assert lines[2] == "* " + CD_FORM
    assert lines[3] == "* " + CD_RULE + "."
    assert CD_RULE == "작은따옴표와 마지막 마침표가 꼭 있어야 합니다 (경로에 공백·한글이 있어도 됩니다)"
    validate_syntax(sps)  # 안전 검사 통과
    readme = files["README.txt"].decode("utf-8-sig").splitlines()
    assert "       " + CD_FORM in readme  # 따로 한 줄 (들여쓰기만)
    assert "   " + CD_RULE + "." in readme
    assert readme.index("       " + CD_FORM) < readme.index("   " + CD_RULE + ".")
