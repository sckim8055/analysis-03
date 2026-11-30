"""구글 시트 공유 링크 → CSV 내보내기 URL, 그리고 안전한 내려받기.

- ``google_sheet_csv_url(share_url)``: 순수 함수. ``https://docs.google.com/spreadsheets/d/<id>/…``
  만 받는다 (사용자 정보 '@', 포트, 다른 호스트, http, 웹 게시 링크 ``/d/e/…`` 는 ValueError).
  gid 는 쿼리(?gid=) 또는 조각(#gid=)에서 숫자만 받는다.
- ``fetch_google_sheet(url, opener=…)``: 위 함수로 만든 내보내기 URL 만 연다. 리디렉트는
  자동으로 따라가지 않고 최대 5번까지 하나씩 다시 검사한다 (허용 호스트:
  ``docs.google.com`` 과, 리디렉트일 때만 ``*.googleusercontent.com``). 20 MB 상한,
  15초 제한(요청마다 시간 제한을 넘기고, 전체 경과 시간도 검사).
- opener 는 ``opener(url, timeout) -> 응답`` 이며 응답은 ``status`` (int), ``headers``
  (``get(name)`` 가능), ``read(n)``, (선택) ``close()`` 를 가진다. 기본 opener 는 urllib 로
  리디렉트를 따라가지 않게 만든 것이다. 테스트는 가짜 opener 를 넘긴다.
"""

from __future__ import annotations

import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from urllib.parse import parse_qs, urljoin, urlsplit

from dataprep import limits
from dataprep.errors import DataprepError

GOOGLE_HOST = "docs.google.com"
REDIRECT_HOST_SUFFIX = ".googleusercontent.com"
_ID_RE = re.compile(r"[A-Za-z0-9_-]{20,}")
_PATH_RE = re.compile(r"/spreadsheets/d/([^/]+)(?:/.*)?")
_GID_RE = re.compile(r"\d{1,20}")
_BAD_CHARS = re.compile(r"[\s\\\x00-\x1f\x7f]")

Opener = Callable[[str, float], object]


def _split_checked(url: str):
    """https, 사용자 정보 없음, 포트 없음(또는 443)인지 검사한 urlsplit 결과."""
    if not isinstance(url, str):
        raise ValueError("URL 은 문자열이어야 함")
    if _BAD_CHARS.search(url) or not url.isascii():
        raise ValueError("URL 에 공백·제어 문자·역슬래시·비ASCII 문자가 있음")
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise ValueError("https URL 만 허용")
    if "@" in parts.netloc or parts.username is not None or parts.password is not None:
        raise ValueError("사용자 정보(@)가 있는 URL 은 허용하지 않음")
    try:
        port = parts.port
    except ValueError:
        raise ValueError("포트가 올바르지 않음") from None
    if port not in (None, 443) or parts.netloc.endswith(":"):
        raise ValueError("다른 포트는 허용하지 않음")
    if not parts.hostname:
        raise ValueError("호스트가 없음")
    return parts


def google_sheet_csv_url(share_url: str) -> str:
    """구글 시트 공유 링크를 CSV 내보내기 URL 로 바꾼다. 허용하지 않는 링크는 ValueError."""
    parts = _split_checked(share_url.strip() if isinstance(share_url, str) else share_url)
    if parts.hostname != GOOGLE_HOST:
        raise ValueError(f"{GOOGLE_HOST} 링크만 허용")
    m = _PATH_RE.fullmatch(parts.path)
    if not m or not _ID_RE.fullmatch(m.group(1)):
        raise ValueError("https://docs.google.com/spreadsheets/d/<문서 id>/… 꼴이 아님")
    sheet_id = m.group(1)
    gids: list[str] = []
    try:
        query = parse_qs(parts.query, strict_parsing=False)
        frag = parse_qs(parts.fragment, strict_parsing=False)
    except ValueError:
        raise ValueError("쿼리를 해석할 수 없음") from None
    gids += query.get("gid", [])
    gids += frag.get("gid", [])
    gids = list(dict.fromkeys(gids))
    if len(gids) > 1:
        raise ValueError("gid 가 서로 다름")
    url = f"https://{GOOGLE_HOST}/spreadsheets/d/{sheet_id}/export?format=csv"
    if gids:
        if not _GID_RE.fullmatch(gids[0]):
            raise ValueError("gid 는 숫자여야 함")
        url += f"&gid={gids[0]}"
    return url


def _check_redirect_target(url: str) -> None:
    try:
        parts = _split_checked(url)
    except ValueError as exc:
        raise DataprepError("redirect_not_allowed", f"허용하지 않는 리디렉트: {exc}", {}) from None
    host = parts.hostname
    if host != GOOGLE_HOST and not (
        host.endswith(REDIRECT_HOST_SUFFIX) and len(host) > len(REDIRECT_HOST_SUFFIX)
    ):
        raise DataprepError(
            "redirect_not_allowed",
            "허용하지 않는 호스트로 리디렉트됨 (시트가 '링크가 있는 모든 사용자'에게 공개인지 확인하세요)",
            {"host": host},
        )


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


class _Response:
    def __init__(self, status, headers, body):
        self.status = status
        self.headers = headers
        self._body = body

    def read(self, n: int = -1) -> bytes:
        return self._body.read(n)

    def close(self) -> None:
        self._body.close()


def default_opener(url: str, timeout: float) -> _Response:
    """리디렉트를 따라가지 않는 urllib opener (3xx 도 응답으로 돌려준다)."""
    opener = urllib.request.build_opener(_NoRedirect)
    request = urllib.request.Request(url, headers={"User-Agent": "dataprep"})
    try:
        resp = opener.open(request, timeout=timeout)
        return _Response(resp.status, resp.headers, resp)
    except urllib.error.HTTPError as err:
        return _Response(err.code, err.headers, err)


def fetch_google_sheet(
    url: str,
    opener: Opener | None = None,
    *,
    clock: Callable[[], float] = time.monotonic,
) -> bytes:
    """구글 시트 CSV 를 내려받아 바이트로 돌려준다 (read_csv_bytes 로 읽는다).

    오류 코드: ``invalid_url``, ``too_many_redirects``, ``redirect_not_allowed``,
    ``http_error``, ``not_csv`` (HTML 응답 — 대개 로그인 페이지), ``too_large``, ``timeout``.
    """
    try:
        current = google_sheet_csv_url(url)
    except ValueError as exc:
        raise DataprepError("invalid_url", str(exc), {}) from None
    open_fn = opener or default_opener
    timeout = limits.GSHEET_TIMEOUT_SECONDS
    max_bytes = limits.GSHEET_MAX_BYTES
    start = clock()

    def _remaining() -> float:
        left = timeout - (clock() - start)
        if left <= 0:
            raise DataprepError("timeout", "시간 제한을 넘김", {"timeout_seconds": timeout})
        return left

    redirects = 0
    while True:
        resp = open_fn(current, _remaining())
        try:
            status = int(resp.status)
            if status in (301, 302, 303, 307, 308):
                location = resp.headers.get("Location") if resp.headers is not None else None
                if not location:
                    raise DataprepError("http_error", "Location 없는 리디렉트", {"status": status})
                redirects += 1
                if redirects > limits.GSHEET_MAX_REDIRECTS:
                    raise DataprepError(
                        "too_many_redirects", "리디렉트가 너무 많음",
                        {"max_redirects": limits.GSHEET_MAX_REDIRECTS},
                    )
                target = urljoin(current, location)
                _check_redirect_target(target)
                current = target
                continue
            if status != 200:
                raise DataprepError("http_error", f"HTTP {status}", {"status": status})
            ctype = (resp.headers.get("Content-Type") or "") if resp.headers is not None else ""
            if "text/html" in ctype.lower():
                raise DataprepError(
                    "not_csv", "CSV 가 아니라 HTML 을 받음 (공유 설정을 확인하세요)",
                    {"content_type": ctype},
                )
            length = resp.headers.get("Content-Length") if resp.headers is not None else None
            if length is not None and length.strip().isdigit() and int(length) > max_bytes:
                raise DataprepError("too_large", "내려받을 자료가 너무 큼", {"max_bytes": max_bytes})
            chunks: list[bytes] = []
            total = 0
            while True:
                _remaining()
                chunk = resp.read(min(65536, max_bytes + 1 - total))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total > max_bytes:
                    raise DataprepError("too_large", "내려받을 자료가 너무 큼", {"max_bytes": max_bytes})
            return b"".join(chunks)
        finally:
            close = getattr(resp, "close", None)
            if close is not None:
                close()


def google_sheet_file_name(share_url: str) -> str:
    """내려받은 CSV 의 파일 이름 ``google-sheet-<시트 id>.csv`` (T-43: 서버는 내려받기만 하고 읽기는 워커가 한다)."""
    try:
        csv_url = google_sheet_csv_url(share_url)
    except ValueError as exc:
        raise DataprepError("invalid_url", str(exc), {}) from None
    return f"google-sheet-{_PATH_RE.fullmatch(urlsplit(csv_url).path).group(1)}.csv"


def read_google_sheet(share_url: str, opener: Opener | None = None, *, encoding: str | None = None):
    """공유 링크에서 CSV 를 내려받아 (RawUpload, Dataset) 으로 읽는다."""
    from dataprep.readers import read_csv_bytes

    data = fetch_google_sheet(share_url, opener)
    return read_csv_bytes(data, google_sheet_file_name(share_url), encoding=encoding)
