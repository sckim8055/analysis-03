"""메일 보내기 (T-50): ``Mailer`` 인터페이스, ``ResendMailer`` (Resend HTTPS API, SDK 없음), ``LogMailer`` (개발용),
한국어 메일 본문, 보내기 대기열(``Outbox``).

- ResendMailer: ``POST https://api.resend.com/emails`` (JSON; ``Authorization: Bearer <RESEND_API_KEY>``), 시간 제한 10초,
  리디렉션을 따라가지 않는다 (3xx 는 실패). 실패하면 로그에 HTTP 상태 코드(또는 예외 형식)만 쓴다 — 응답 본문, 받는
  주소, API 키는 쓰지 않는다.
- LogMailer (``MAIL_BACKEND=log``): 받는 사람 없이 링크·코드를 서버 로그에 쓴다. PUBLIC_ORIGIN 이 localhost·127.0.0.1
  일 때만 쓸 수 있다 (server.settings 가 거부).
- 본문: 제목 + 일반 텍스트 + 최소한의 HTML (원격 이미지·글꼴·스크립트 없음; 값은 HTML 이스케이프).
- Outbox: 요청 처리 시간이 메일 발송에 따라 달라지지 않도록 (있는 주소·없는 주소의 응답 시간을 같게) 메일은 대기열에
  넣고 스레드 하나가 보낸다. 대기열이 차면 버리고 경고만 남긴다 (주소 없이).
- T-53: 대기열 행마다 Resend ``Idempotency-Key`` (= 행 id) — 보낸 뒤 "보냄" 을 기록하기 전에 서버가 죽어 같은 행을 다시
  보내도 Resend 가 24시간 안에는 한 번만 보낸다. 남는 것: 그 24시간이 지난 뒤의 재시도, LogMailer, Resend 가 키를 받기 전의
  네트워크 오류 — 적어도 한 번(at-least-once) 이다 (docs/accounts.md).
- T-52 ``DbOutbox``: 대기열을 데이터베이스(``mail_outbox``; 주소·본문은 서버 키로 암호화)에 둔다. 요청은 넣기만 하고,
  서버의 배경 스레드가 ``poll_s`` 마다 꺼내 보낸다. 실패하면 30초·60초·… 뒤 다시 (``max_attempts`` 번까지; 그 뒤 지우고
  감사 기록 alert.mail_failed). 서버가 다시 시작해도 메일이 사라지지 않는다. 한도(용도별·주소별·클라이언트별)는 넣을 때
  센다 (server.accounts.service.AuthService.queue_mail).
"""

from __future__ import annotations

import html
import json
import logging
import queue
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field

log = logging.getLogger("server.accounts.mail")

RESEND_URL = "https://api.resend.com/emails"
TIMEOUT_S = 10.0
OUTBOX_MAX = 500


@dataclass(frozen=True)
class Message:
    to: str = field(repr=False)
    subject: str
    text: str = field(repr=False)
    html: str = field(repr=False)
    kind: str = "mail"  # verify | reset | code | notice (로그·시험용; 개인 정보 아님)
    idempotency_key: str | None = None  # T-53: 대기열 행 id (같은 행을 다시 보내도 Resend 가 한 번만 보냄)


class MailError(Exception):
    """메일을 보내지 못함 (메시지에 주소·키·응답 본문 없음)."""


class Mailer:
    def send(self, message: Message) -> None:  # pragma: no cover - 인터페이스
        raise NotImplementedError


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None  # 따라가지 않음 → HTTPError(3xx)


def https_opener() -> urllib.request.OpenerDirector:
    """리디렉션을 따르지 않는 HTTPS 전용 opener (Resend·Turnstile 공통)."""
    return urllib.request.build_opener(_NoRedirect())


class ResendMailer(Mailer):
    def __init__(self, api_key: str, sender: str, *, opener=None, url: str = RESEND_URL,
                 timeout_s: float = TIMEOUT_S) -> None:
        if not url.startswith("https://"):
            raise ValueError("Resend 주소는 https 여야 함")
        self._key = api_key
        self._sender = sender
        self._opener = opener or https_opener()
        self._url = url
        self._timeout = timeout_s

    def __repr__(self) -> str:
        return "<ResendMailer>"

    def send(self, message: Message) -> None:
        body = json.dumps({"from": self._sender, "to": [message.to], "subject": message.subject,
                           "text": message.text, "html": message.html}, ensure_ascii=False).encode("utf-8")
        headers = {"Authorization": "Bearer " + self._key, "Content-Type": "application/json",
                   "User-Agent": "analysis-03-mailer"}
        if message.idempotency_key:  # T-53: Resend 의 Idempotency-Key (24시간 안에 같은 키는 한 번만 보냄)
            headers["Idempotency-Key"] = "a03-outbox-" + message.idempotency_key
        req = urllib.request.Request(self._url, data=body, method="POST", headers=headers)
        try:
            with self._opener.open(req, timeout=self._timeout) as resp:
                status = getattr(resp, "status", 200)
                resp.read(4096)  # 본문은 쓰지 않는다 (기록하지 않음)
        except urllib.error.HTTPError as exc:
            log.warning("메일 발송 실패: HTTP %s", exc.code)
            raise MailError(f"메일 발송 실패 (HTTP {exc.code})") from None
        except Exception as exc:  # noqa: BLE001 — 네트워크·시간 초과: 형식만
            log.warning("메일 발송 실패: %s", type(exc).__name__)
            raise MailError(f"메일 발송 실패 ({type(exc).__name__})") from None
        if not 200 <= int(status) < 300:
            log.warning("메일 발송 실패: HTTP %s", status)
            raise MailError(f"메일 발송 실패 (HTTP {status})")


class NullMailer(Mailer):
    """MAIL_BACKEND=none: 메일을 보내지 않는다. 서비스가 넣기 전에 막으므로 (AuthService.mail_off) 여기까지 오지 않아야 함."""

    def send(self, message: Message) -> None:
        raise MailError("메일을 보내지 않는 설정 (MAIL_BACKEND=none)")


class LogMailer(Mailer):
    """개발용: 받는 사람 없이 제목과 본문(링크·코드)을 로그에 쓴다."""

    def send(self, message: Message) -> None:
        logging.getLogger("server.accounts.devmail").warning("[개발용 메일 — 보내지 않음] %s\n%s", message.subject,
                                                             message.text)


class RecordingMailer(Mailer):
    """시험용: 보낸 메일을 메모리에 모은다."""

    def __init__(self) -> None:
        self.sent: list[Message] = []
        self._lock = threading.Lock()

    def send(self, message: Message) -> None:
        with self._lock:
            self.sent.append(message)


class Outbox:
    """메일 대기열 + 보내는 스레드 하나. ``sync=True`` 이면 대기열 없이 바로 보낸다 (시험)."""

    def __init__(self, mailer: Mailer, *, sync: bool = False, maxsize: int = OUTBOX_MAX) -> None:
        self.mailer = mailer
        self.sync = sync
        self._q: queue.Queue[Message | None] = queue.Queue(maxsize=maxsize)
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def put(self, message: Message) -> None:
        if self.sync:
            self._send(message)
            return
        self._ensure_thread()
        try:
            self._q.put_nowait(message)
        except queue.Full:
            log.warning("메일 대기열이 가득 차 메일 하나를 버림 (%s)", message.kind)

    def _send(self, message: Message) -> None:
        try:
            self.mailer.send(message)
        except MailError:
            pass
        except Exception as exc:  # noqa: BLE001
            log.warning("메일 발송 오류: %s", type(exc).__name__)

    def _ensure_thread(self) -> None:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="mail-outbox", daemon=True)
                self._thread.start()

    def _run(self) -> None:
        while True:
            message = self._q.get()
            try:
                if message is None:
                    return
                self._send(message)
            finally:
                self._q.task_done()

    def drain(self, timeout_s: float = 10.0) -> None:
        """대기열의 메일을 다 보낼 때까지 기다린다 (시험·종료)."""
        if self.sync or self._thread is None:
            return
        done = threading.Event()

        def wait():
            self._q.join()
            done.set()

        threading.Thread(target=wait, daemon=True).start()
        done.wait(timeout_s)


class DbOutbox:
    """T-52: 데이터베이스 메일 대기열 + 배경 스레드. ``sync=True`` 이면 넣자마자 같은 스레드에서 보낸다 (시험)."""

    def __init__(self, st, mailer: Mailer, *, sync: bool = False, poll_s: float = 2.0, max_attempts: int = 5,
                 on_tick=None) -> None:
        self.st = st
        self.mailer = mailer
        self.sync = sync
        self.poll_s = poll_s
        self.max_attempts = max_attempts
        self.on_tick = on_tick
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        return "<DbOutbox>"

    def put(self, message: Message, purpose: str) -> None:
        self.st.outbox_put(purpose, message.kind, {"to": message.to, "subject": message.subject, "text": message.text,
                                                   "html": message.html, "kind": message.kind})
        if self.sync:
            self.process()
        else:
            self._wake.set()

    def process(self, limit: int = 20) -> int:
        """보낼 때가 된 메일을 보낸다. 보낸 수를 돌려준다 (실패는 다시 시도하도록 기록)."""
        sent = 0
        for mid, kind, data, attempts in self.st.outbox_claim(limit):
            try:
                message = Message(data["to"], data["subject"], data["text"], data["html"], data.get("kind", kind),
                                  idempotency_key=str(mid))
                self.mailer.send(message)
            except Exception as exc:  # noqa: BLE001 — 형식만 기록 (주소·본문 없음)
                err = str(exc) if isinstance(exc, MailError) else type(exc).__name__
                if not isinstance(exc, MailError):
                    log.warning("메일 발송 오류: %s", type(exc).__name__)
                self.st.outbox_retry(mid, err, 30 * 2 ** min(attempts, 6), self.max_attempts)
                continue
            self.st.outbox_done(mid)
            sent += 1
        return sent

    def start(self) -> None:
        with self._lock:
            if self.sync or (self._thread is not None and self._thread.is_alive()):
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="mail-outbox-db", daemon=True)
            self._thread.start()

    def stop(self, timeout_s: float = 5.0) -> None:
        self._stop.set()
        self._wake.set()
        t = self._thread
        if t is not None:
            t.join(timeout_s)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                while self.process():
                    if self._stop.is_set():
                        return
                if self.on_tick is not None:
                    self.on_tick()
            except Exception as exc:  # noqa: BLE001 — 저장소 오류 등: 형식만, 다음 차례에 다시
                log.warning("메일 대기열 처리 실패: %s", type(exc).__name__)
            self._wake.wait(self.poll_s)
            self._wake.clear()

    def drain(self, timeout_s: float = 10.0) -> None:
        import time

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline and self.process():
            pass


# ---------------------------------------------------------------------------
# 본문 (한국어)
# ---------------------------------------------------------------------------

_FOOTER = "이 메일을 요청하지 않았다면 무시하세요. 이 메일에 답장하지 마세요."


def _html(paragraphs: list[str], link: str | None = None, code: str | None = None) -> str:
    parts = ["<!DOCTYPE html><html lang=\"ko\"><head><meta charset=\"utf-8\"></head><body>"]
    for p in paragraphs:
        parts.append(f"<p>{html.escape(p)}</p>")
    if code is not None:
        parts.append(f"<p style=\"font-size:24px;font-family:monospace;letter-spacing:4px\"><b>{html.escape(code)}</b></p>")
    if link is not None:
        safe = html.escape(link, quote=True)
        parts.append(f"<p><a href=\"{safe}\">{safe}</a></p>")
    parts.append(f"<p style=\"color:#666\">{html.escape(_FOOTER)}</p></body></html>")
    return "".join(parts)


def verify_message(to: str, link: str) -> Message:
    subject = "[analysis-03] 이메일 주소를 확인해 주세요"
    lines = ["analysis-03 가입을 마치려면 아래 링크를 여세요 (24시간 안에, 한 번만 쓸 수 있음)."]
    text = "\n\n".join([*lines, link, _FOOTER])
    return Message(to, subject, text, _html(lines, link=link), "verify")


def reset_message(to: str, link: str) -> Message:
    subject = "[analysis-03] 비밀번호 재설정"
    lines = ["비밀번호를 새로 정하려면 아래 링크를 여세요 (30분 안에, 한 번만 쓸 수 있음).",
             "재설정하면 이 계정의 모든 로그인이 끊깁니다."]
    text = "\n\n".join([*lines, link, _FOOTER])
    return Message(to, subject, text, _html(lines, link=link), "reset")


def _html_multi(paragraphs: list[str], code: str | None, link_intro: str, link: str) -> str:
    """코드와 링크를 함께 (T-56 N2)."""
    body = _html(paragraphs, code=code)
    safe = html.escape(link, quote=True)
    extra = f"<p>{html.escape(link_intro)}</p><p><a href=\"{safe}\">{safe}</a></p>"
    return body.replace("<p style=\"color:#666\">", extra + "<p style=\"color:#666\">", 1)


RECOVERY_INTRO = ("로그인이 안 되면: 아래 '비밀번호 재설정' 링크는 어느 브라우저에서나 열 수 있습니다 (24시간 안에, 한 번만; "
                  "이 메일을 받은 주소 전체를 입력해야 함). 재설정하면 그 기기는 바로 로그인되고 이 계정의 다른 로그인은 "
                  "모두 끊깁니다.")


def code_message(to: str, code: str, reset_link: str | None = None) -> Message:
    """T-56 (N2): ``reset_link`` 가 있으면 (그 주소로 오늘 4번째 이후 메일) 어느 브라우저에서나 쓸 수 있는 재설정 링크도."""
    subject = "[analysis-03] 로그인 코드"
    lines = ["analysis-03 로그인 코드입니다 (10분 안에, 한 번만 쓸 수 있음; 코드를 요청한 브라우저에서만). 이 코드를 다른 "
             "사람에게 알려 주지 마세요."]
    if reset_link is None:
        text = "\n\n".join([*lines, code, _FOOTER])
        return Message(to, subject, text, _html(lines, code=code), "code")
    text = "\n\n".join([*lines, code, RECOVERY_INTRO, reset_link, _FOOTER])
    return Message(to, subject, text, _html_multi(lines, code, RECOVERY_INTRO, reset_link), "code")


def lock_notice_message(to: str, reset_link: str) -> Message:
    """T-55 (F3d): 알려지지 않은 기기에서 비밀번호가 하루 한도만큼 틀려 그 기기들의 비밀번호 로그인을 닫았다는 알림.
    T-56 (N2): 어느 브라우저에서나 쓸 수 있는 재설정 링크를 함께 (재설정하면 그 기기가 알려진 기기가 되고 잠금이 풀림)."""
    subject = "[analysis-03] 비밀번호 로그인 시도가 많았습니다"
    lines = ["지난 24시간 동안 처음 보는 기기에서 이 계정의 비밀번호가 여러 번 틀렸습니다. 그래서 처음 보는 기기의 비밀번호 "
             "로그인을 잠시 닫았습니다.",
             "전에 로그인한 기기, 이메일 코드 로그인, 비밀번호 재설정은 그대로 쓸 수 있습니다. 직접 한 시도가 아니라면 "
             "비밀번호를 길고 다른 곳에서 쓰지 않는 것으로 바꾸세요.",
             RECOVERY_INTRO]
    text = "\n\n".join([*lines, reset_link, _FOOTER])
    return Message(to, subject, text, _html(lines, link=reset_link), "notice")
