"""T-04 구글 시트 링크 검사와 내려받기 (네트워크 없음: 가짜 opener)."""

from __future__ import annotations

import pytest

from dataprep import DataprepError, fetch_google_sheet, google_sheet_csv_url, limits, read_google_sheet
from dataprep_fixtures import FakeOpener, FakeResponse

SID = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abc"
EXPORT = f"https://docs.google.com/spreadsheets/d/{SID}/export?format=csv"


@pytest.mark.parametrize(
    "url, expected",
    [
        (f"https://docs.google.com/spreadsheets/d/{SID}/edit?usp=sharing", EXPORT),
        (f"https://docs.google.com/spreadsheets/d/{SID}", EXPORT),
        (f"https://docs.google.com/spreadsheets/d/{SID}/", EXPORT),
        (f"https://docs.google.com/spreadsheets/d/{SID}/edit#gid=123", EXPORT + "&gid=123"),
        (f"https://docs.google.com/spreadsheets/d/{SID}/edit?gid=0#gid=0", EXPORT + "&gid=0"),
        (f"  https://DOCS.google.com/spreadsheets/d/{SID}/edit  ", EXPORT),
        (f"https://docs.google.com:443/spreadsheets/d/{SID}/edit", EXPORT),
        (EXPORT + "&gid=7", EXPORT + "&gid=7"),
    ],
)
def test_share_url_accepted(url, expected):
    assert google_sheet_csv_url(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        f"http://docs.google.com/spreadsheets/d/{SID}/edit",  # https 아님
        f"ftp://docs.google.com/spreadsheets/d/{SID}/edit",
        f"//docs.google.com/spreadsheets/d/{SID}/edit",
        f"https://evil.com/spreadsheets/d/{SID}/edit",  # 다른 호스트
        f"https://docs.google.com.evil.com/spreadsheets/d/{SID}/edit",
        f"https://evildocs.google.com/spreadsheets/d/{SID}/edit",
        f"https://sheets.googleusercontent.com/spreadsheets/d/{SID}/edit",  # 리디렉트 전용 호스트
        f"https://docs.google.com@evil.com/spreadsheets/d/{SID}/edit",  # '@' 속임수
        f"https://user:pw@docs.google.com/spreadsheets/d/{SID}/edit",
        f"https://evil.com@docs.google.com/spreadsheets/d/{SID}/edit",
        f"https://evil.com\\@docs.google.com/spreadsheets/d/{SID}/edit",
        f"https://docs.google.com:8443/spreadsheets/d/{SID}/edit",  # 다른 포트
        f"https://docs.google.com:/spreadsheets/d/{SID}/edit",
        f"https://docs.google.com./spreadsheets/d/{SID}/edit",
        f"https://docs.google.com/document/d/{SID}/edit",  # 시트가 아님
        "https://docs.google.com/spreadsheets/d/e/2PACX-1vQ/pubhtml",  # 웹 게시 링크
        "https://docs.google.com/spreadsheets/d/short/edit",
        f"https://docs.google.com/spreadsheets/d/{SID}%2F..%2F/edit",
        f"https://docs.google.com/spreadsheets/d/{SID}/edit?gid=1;drop",
        f"https://docs.google.com/spreadsheets/d/{SID}/edit?gid=1#gid=2",
        f"https://docs.google.com/spreadsheets/d/{SID}/ed it",
        f"https://docs.google.com/spreadsheets/d/{SID}/ed\nit",  # 가운데 줄바꿈 (앞뒤 공백은 잘라 냄)
        f"https://docs.google.com/spreadsheets/d/{SID}/edit\x00",
        f"https://docs.google.com/spreadsheets/d/{SID}/편집",
        f"javascript:alert(1)//docs.google.com/spreadsheets/d/{SID}",
        "file:///etc/passwd",
        "",
    ],
)
def test_share_url_rejected(url):
    with pytest.raises(ValueError):
        google_sheet_csv_url(url)


def test_share_url_rejects_non_string():
    with pytest.raises(ValueError):
        google_sheet_csv_url(None)  # type: ignore[arg-type]


CSV = "번호,a01\n1,3\n2,4\n".encode("utf-8")


def test_fetch_direct():
    opener = FakeOpener({EXPORT: FakeResponse(200, {"Content-Type": "text/csv"}, CSV, chunk=5)})
    assert fetch_google_sheet(f"https://docs.google.com/spreadsheets/d/{SID}/edit", opener) == CSV
    assert opener.calls[0][0] == EXPORT
    assert 0 < opener.calls[0][1] <= 15.0
    assert opener.responses[EXPORT].closed


def test_fetch_follows_allowed_redirects_each_checked():
    hop1 = "https://doc-0s-1c-sheets.googleusercontent.com/export/abc?x=1"
    hop2 = "/export/def"  # 상대 경로 리디렉트
    hop2_abs = "https://doc-0s-1c-sheets.googleusercontent.com/export/def"
    opener = FakeOpener(
        {
            EXPORT: FakeResponse(307, {"Location": hop1}),
            hop1: FakeResponse(302, {"Location": hop2}),
            hop2_abs: FakeResponse(200, {"Content-Type": "text/csv; charset=utf-8"}, CSV),
        }
    )
    raw, ds = read_google_sheet(f"https://docs.google.com/spreadsheets/d/{SID}/edit", opener)
    assert [c[0] for c in opener.calls] == [EXPORT, hop1, hop2_abs]
    assert raw.file_name == f"google-sheet-{SID}.csv"
    assert ds.names == ["번호", "a01"] and ds.column("a01") == [3.0, 4.0]


@pytest.mark.parametrize(
    "location",
    [
        "https://accounts.google.com/ServiceLogin",  # 비공개 시트 → 로그인 페이지
        "https://evil.com/x.csv",
        "http://doc-0s.googleusercontent.com/x",  # https 아님
        "https://googleusercontent.com/x",  # 하위 도메인 아님
        "https://evilgoogleusercontent.com/x",
        "https://googleusercontent.com.evil.com/x",
        "https://docs.google.com@evil.com/x",
        "https://x.googleusercontent.com:8080/x",
        "file:///etc/passwd",
        "//evil.com/x",  # 스킴 생략 → 다른 호스트
    ],
)
def test_fetch_rejects_redirect_to_other_hosts(location):
    opener = FakeOpener({EXPORT: FakeResponse(302, {"Location": location})})
    with pytest.raises(DataprepError) as e:
        fetch_google_sheet(EXPORT, opener)
    assert e.value.code == "redirect_not_allowed"
    assert len(opener.calls) == 1  # 허용하지 않는 곳은 열지 않음


def test_fetch_max_redirects():
    hops = [f"https://h{i}.googleusercontent.com/x" for i in range(7)]
    responses = {EXPORT: FakeResponse(302, {"Location": hops[0]})}
    for a, b in zip(hops, hops[1:]):
        responses[a] = FakeResponse(302, {"Location": b})
    opener = FakeOpener(responses)
    with pytest.raises(DataprepError) as e:
        fetch_google_sheet(EXPORT, opener)
    assert e.value.code == "too_many_redirects"
    assert len(opener.calls) == 6  # 처음 + 리디렉트 5번까지 따라감

    # 정확히 5번이면 성공
    responses = {EXPORT: FakeResponse(302, {"Location": hops[0]})}
    for a, b in zip(hops[:4], hops[1:5]):
        responses[a] = FakeResponse(302, {"Location": b})
    responses[hops[4]] = FakeResponse(200, {}, CSV)
    assert fetch_google_sheet(EXPORT, FakeOpener(responses)) == CSV


def test_fetch_size_cap(monkeypatch):
    monkeypatch.setattr(limits, "GSHEET_MAX_BYTES", 10)
    opener = FakeOpener({EXPORT: FakeResponse(200, {}, b"x" * 11, chunk=3)})
    with pytest.raises(DataprepError) as e:
        fetch_google_sheet(EXPORT, opener)
    assert e.value.code == "too_large"
    opener = FakeOpener({EXPORT: FakeResponse(200, {"Content-Length": "11"}, b"")})
    with pytest.raises(DataprepError) as e:
        fetch_google_sheet(EXPORT, opener)
    assert e.value.code == "too_large"
    assert fetch_google_sheet(EXPORT, FakeOpener({EXPORT: FakeResponse(200, {}, b"x" * 10)})) == b"x" * 10


def test_fetch_timeout_overall():
    ticks = iter([0.0, 1.0, 16.0, 17.0, 18.0])
    opener = FakeOpener({EXPORT: FakeResponse(200, {}, CSV, chunk=2)})
    with pytest.raises(DataprepError) as e:
        fetch_google_sheet(EXPORT, opener, clock=lambda: next(ticks))
    assert e.value.code == "timeout"


@pytest.mark.parametrize(
    "response, code",
    [
        (FakeResponse(404, {}, b""), "http_error"),
        (FakeResponse(302, {}, b""), "http_error"),
        (FakeResponse(200, {"Content-Type": "text/html; charset=utf-8"}, b"<html>"), "not_csv"),
    ],
)
def test_fetch_errors(response, code):
    with pytest.raises(DataprepError) as e:
        fetch_google_sheet(EXPORT, FakeOpener({EXPORT: response}))
    assert e.value.code == code


def test_fetch_rejects_bad_url_without_opening():
    opener = FakeOpener({})
    with pytest.raises(DataprepError) as e:
        fetch_google_sheet("https://evil.com/spreadsheets/d/" + SID, opener)
    assert e.value.code == "invalid_url" and opener.calls == []
