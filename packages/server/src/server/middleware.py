"""보안 미들웨어 (순수 ASGI; 요청 본문을 흘려 읽는 도중에 크기 한도를 건다).

요청마다 순서대로
1. Host 머리글 허용 목록 (``127.0.0.1:<포트>``, ``localhost:<포트>``) — 아니면 400 (DNS 재바인딩 방어)
2. ``/api/`` 요청의 로컬 토큰 (``Authorization: Bearer <토큰>``, ``hmac.compare_digest``) — 아니면 401.
   ``/api/v1/health`` 와 ``/api/v1/session`` (일회용 실행 코드를 토큰으로 바꿈; T-43) 만 토큰 없이 받는다. 교차 출처 사전 요청(OPTIONS)은 CORS 미들웨어가 답하도록
   토큰 검사 없이 넘긴다 (실제 요청은 다시 토큰이 필요하다).
3. 상태를 바꾸는 요청(POST, PUT, PATCH, DELETE)은 ``Content-Type`` 이 ``application/json`` 또는
   ``multipart/form-data`` 여야 함 — 아니면 415 (단순 양식 CSRF 차단)
4. 본문 크기: 업로드 경로는 ``max_upload_bytes`` + multipart 여유, 그 밖은 ``max_json_bytes``.
   Content-Length 가 한도를 넘으면 본문을 읽지 않고 413. 길이를 알리지 않은 본문은 받으면서 세고
   한도를 넘는 순간 더 읽지 않고 413.
모든 응답에 ``X-Content-Type-Options: nosniff``, ``Cache-Control: no-store``, 제한적인
``Content-Security-Policy``, ``Referrer-Policy: no-referrer`` 를 붙인다. 토큰은 로그에 쓰지 않는다.

계정 모드 (T-50; ``ACCESS=accounts``) 에서는 2 대신
- 클라이언트 주소 = TRUSTED_IP_HEADER (설정했고 Host 가 공개 호스트일 때만) 또는 소켓 상대 주소. 주소마다 분당 요청 수
  (기본 600) 와 인증 정보를 받는 끝점(가입·로그인·코드·재설정·확인·재인증·비밀번호 변경·계정 삭제) 분당 요청 수 (기본 30)
  를 넘으면 429 + Retry-After (인증 없는 모든 경로 포함).
- ``Authorization`` 머리글이 있으면 401 ``bearer_not_accepted`` (Bearer 토큰을 받지 않음). ``/api/v1/session`` (실행 코드·
  로컬 세션) 은 403 ``launch_disabled``.
- 상태를 바꾸는 요청: ``X-Requested-With: a03`` 필수, ``Origin`` 이 있으면 PUBLIC_ORIGIN (로컬 Host 면 ``http://<Host>``)
  과 같아야 함, ``Sec-Fetch-Site: cross-site`` 는 거부 — 아니면 403 ``csrf_failed``.
- ``/api/`` 의 공개 경로 (``/health``, ``/legal``, 가입·로그인 등 server.accounts.routes.PUBLIC_AUTH_PATHS) 말고는 세션
  쿠키 ``__Host-a03_session`` 이 가리키는 쓸 수 있는 세션이 있어야 함 — 아니면 401 ``login_required``. 찾은 세션은
  server.accounts.context 로 처리기에 넘긴다.
- 공개 호스트의 응답에 HSTS (``max-age=31536000``; includeSubDomains 없음 — 운영자의 다른 하위 도메인에 영향을 주지
  않게). 본문을 받는 동안 조각 하나를 ``BODY_CHUNK_TIMEOUT_S`` 초 넘게 기다리면 408 (느린 본문 공격).

T-52 (두 번째 보안 검토)
- launch·local 모드: 프록시·터널 머리글 (``PROXY_HEADERS``: cf-connecting-ip, cf-ray, x-forwarded-for, x-forwarded-host,
  forwarded, x-real-ip) 이 하나라도 있으면 모든 요청을 403 ``proxied_request`` — Host 를 바꿔 주는 터널을 붙여도 로컬
  세션·실행 코드를 얻을 수 없다.
- 계정 모드: 주소마다 세는 단위는 /64 (IPv6). ``/api/v1/auth/*`` 의 처리 중 요청 수 한도 (AUTH_INFLIGHT, 기본 32; 넘으면
  429 ``busy``). 공개 인증 끝점(POST)은 요청 시작부터 ``auth_floor_s`` (기본 0.25초) 가 지난 뒤에 답한다 — 이벤트 루프에서
  비동기로 기다리므로 작업 스레드를 붙잡지 않는다 (있는·없는 계정의 처리 시간 차이를 가림).
- 무거운 동기 끝점 (``HEAVY_ROUTES``: 스냅숏 프로필·범주·행·변경·영향·내보내기, 표 그리기, 요인분석 제안, 보고서 …):
  사용자마다 동시에 ``heavy_per_user`` (2) 개 — 넘으면 바로 429 ``busy``. 전체 동시 ``heavy_global`` (3) 개 — 자리가 날
  때까지 ``heavy_wait_s`` (3초) 기다리고 못 얻으면 429 ``busy``. 가벼운 요청(인증, health, 목록 등)은 이 자리를 쓰지
  않으므로 스레드 풀(40)이 무거운 요청으로 차지 않는다. 응답 시간 한도 ``heavy_timeout_s`` (20초): 넘으면 503
  ``heavy_timeout`` 으로 먼저 답한다. 이미 돌고 있는 계산(스레드)은 강제로 끝낼 수 없으므로 끝날 때까지 그 사용자·전체
  자리를 계속 차지한다 (그래서 한 사용자가 시간 초과를 되풀이해 일을 쌓을 수 없다). docs/accounts.md 의 남은 위험 참고.

T-53 (세 번째 보안 검토) — "보호 장치가 곧 잠금이 되는" 일을 막는다: 전체 한도 앞에 언제나 클라이언트·사용자 한도.
- 처리 중 요청 수 (본문을 읽는 동안 포함): 클라이언트(/64)마다 ``client_inflight`` (16), 로그인한 사용자마다
  ``user_inflight`` (8), 인증 끝점은 클라이언트마다 ``auth_client_inflight`` (4) — 차 있으면 ``inflight_wait_s`` (5초)
  동안 비동기로 기다리고 (스레드·본문을 잡지 않음; 화면의 요청 묶음은 차례로 처리) 그래도 차 있으면 429 ``busy``. 인증 끝점의
  전체 한도 ``auth_inflight`` (32) 는 본문을 **다 읽은 뒤에만** 센다 (느린 본문이 전체 자리를 붙잡지 못함).
  ``GET /auth/config``·``GET /auth/me`` 는 인증 한도에서 뺀다.
- 본문 전체 시간 한도 (조각마다가 아니라 요청 하나 전체; 넘으면 408): 인증 끝점 ``auth_body_s`` (5초, 본문 최대
  ``auth_body_bytes`` 16 KiB — 넘으면 413), 그 밖은 선언한 길이(없으면 크기 한도)의 MiB 마다 ``body_s_per_mib`` (60초),
  적어도 ``body_min_s`` (10초). 인증 끝점의 본문은 미들웨어가 먼저 다 읽은 뒤 처리기에 넘긴다.
- 분당 요청 수는 /64 와 /48 (IPv4 /24) 두 단계 (``requests_per_minute_48``, ``auth_per_minute_48``).
- 믿는 주소 머리글(TRUSTED_IP_HEADER)이 여러 번·목록·주소 아님 → 400 ``bad_client_header``.
- 무거운 끝점: 사용자마다 동시 1 (그 사용자의 다음 요청은 heavy_wait_s 동안 기다림). ``heavy_pool`` (server.heavy.HeavyPool) 이 있으면 본문을 다 읽은 뒤 하위 프로세스에서
  실행하고, 시간 한도를 넘으면 그 프로세스를 죽여 자리를 바로 돌려준다 (503 ``heavy_timeout``). 계산을 죽인 사용자는
  ``heavy_cooldown_s`` (30초) 동안 무거운 요청을 못 한다 (429 busy) — 죽이고 다시 띄우는 동안 새 프로세스를 곧바로 다시
  차지해 남을 굶기지 못하게.
- launch·local 모드에서 거부하는 프록시 머리글에 true-client-ip, cdn-loop, cf-visitor, x-forwarded-proto 를 더함.
T-54 (네 번째 보안 검토)
- 무거운 경로 = server.routeclass 의 분류 (모든 경로를 light·heavy 로 적은 표; 표에 없으면 heavy). light 요청에는 표시를
  남겨 그 안에서 스냅숏을 풀면 server.data 가 거절한다.
- 기다림은 묶는다: 처리 중 한도가 차 있을 때 기다릴 수 있는 요청은 클라이언트·사용자마다 ``client_waiters``·
  ``user_waiters`` (4), 전체 ``global_waiters`` (32) — 그다음은 바로 429. 처리 중 요청 전체 ``global_inflight`` (150; /health 와
  GET /auth/* 는 빼고 셈 — 그 몫은 늘 남음)가 차면 기다리지 않고 429.
- 무거운 계산 자리 (HeavyGate): 사용자마다 FIFO 줄, 자리는 사용자 사이를 돌아가며 (폴링 경쟁 없음); 기다리는 수는 사용자마다
  4·전체 16. 계산을 죽인 사용자는 5분 안에 두 번째일 때만 쉬고, 쉬는 동안의 429 는 실제 남은 시간을 알린다.
T-55 (다섯 번째 보안 검토; F2) — 읽지 않는 클라이언트가 응답을 부모 메모리에 붙잡던 일
- 계정 모드의 모든 응답은 ``_Pacer`` 를 거친다: 본문을 64 KiB 조각으로 나눠 하나씩 보내고 (uvicorn 의 쓰기 흐름 제어로
  클라이언트가 읽는 만큼만 — 연결마다 부모 메모리는 조각 몇 개), 응답 전체 보내기 시간 한도 (JSON ``json_send_s`` 60초,
  내려받기 ``download_send_s`` 300초) 가 지나면 나머지를 버리고 연결을 닫는다 (uvicorn 이 끝나지 않은 응답을 닫음).
- 처리 중 수(클라이언트·사용자·전체)는 본문을 **다 보낸 뒤**(또는 시간 한도·끊김) 에야 돌려준다. 내려받기(.xlsx·.docx·
  .zip)는 사용자마다 동시에 ``user_downloads`` (2) 개 — 넘으면 바로 429 busy.
- 무거운 계산 하위 프로세스의 큰 응답(> 256 KiB)은 암호화한 임시 파일로 받아 조각씩 풀어 보낸다 (server.heavy).
- 모든 JSON 응답은 ``MAX_JSON_RESPONSE_BYTES`` (8 MiB) 까지 (``ResponseCap``; 모든 모드) — 넘으면 413
  ``response_too_large`` (쪽을 나누거나 범위를 좁히라는 안내).
uvicorn ``limit_concurrency`` (python -m server; 400) 는 연결·작업 수 전체의 마지막 안전망이다 — 위 한도로 한 클라이언트는
16 개 (인증 4 개) 를 넘게 붙잡을 수 없으므로 25 개가 넘는 서로 다른 /64 가 동시에 꽉 채워야 닿는다 (그 규모는 Cloudflare
WAF 의 몫; docs/accounts.md).
"""

from __future__ import annotations

import asyncio
import collections
import hmac
import json
import re
import threading
import time

import anyio

from server.accounts import context as account_context
from server.data import mark_light_request, reset_light_request
from server.errors import BodyTimeout, BodyTooLarge, error_body
from server.settings import MULTIPART_OVERHEAD_BYTES, Settings

ACCOUNT_PUBLIC_PATHS = frozenset({"/api/v1/health", "/api/v1/legal"})
AUTH_PREFIX = "/api/v1/auth/"
# 인증 정보(비밀번호·코드·토큰)를 받는 경로: 공개 인증 경로 + 아래 + DELETE /auth/me — 주소마다 분당 auth_per_minute
CREDENTIAL_PATHS = frozenset({"/api/v1/auth/reauth", "/api/v1/auth/password/change"})
HSTS = (b"strict-transport-security", b"max-age=31536000")
BODY_CHUNK_TIMEOUT_S = 30.0
MIB = 1024 * 1024
LIGHT_JSON_BYTES = 64 * 1024  # T-55 (F1) 1 MiB → T-56 (N3) 64 KiB (light 경로의 JSON 은 부모 이벤트 루프에서 풂)
# T-56 (N3): JSON 모양 한도 (pydantic 전에) — 중첩 32, 원소 20,000. 사용자마다 처리 중 요청 본문 바이트 2 MiB (업로드 제외)
JSON_MAX_DEPTH = 32
JSON_MAX_ELEMENTS = 20_000
# light 경로 (부모 이벤트 루프에서 풂) 는 더 좁게 — 그 경로들의 본문은 이름·설정 몇 개뿐 (인증·프로젝트·가설 판정·관리)
LIGHT_JSON_MAX_ELEMENTS = 2_000
USER_BODY_INFLIGHT_BYTES = 2 * MIB
_JSON_STRING = re.compile(rb'"[^"\\]*(?:\\.[^"\\]*)*"')  # 풀어 쓴 반복 (문자마다 갈림 없음 — 빠름)
_JSON_BRACKETS = re.compile(rb"[\[\]{}]")


def json_shape_error(body: bytes, max_elements: int = JSON_MAX_ELEMENTS) -> str | None:
    """T-56 (N3): JSON 본문의 중첩 깊이·원소 수를 파싱 전에 본다 (문자열을 지우는 정규식 + 괄호만 훑기 — C 속도 위주,
    파이썬 반복은 괄호 수 ≤ 원소 한도). 넘으면 이유 문자열, 아니면 None. 잘못된 JSON 은 여기서 판단하지 않는다 (파서가)."""
    stripped = _JSON_STRING.sub(b'""', body)
    opens = stripped.count(b"[") + stripped.count(b"{")
    elements = opens + stripped.count(b",")
    if elements > max_elements:
        return "elements"
    depth = 0
    for b in _JSON_BRACKETS.findall(stripped):
        if b in (b"[", b"{"):
            depth += 1
            if depth > JSON_MAX_DEPTH:
                return "depth"
        else:
            depth -= 1
    return None
# T-55 (F2): 응답 보내기
MAX_JSON_RESPONSE_BYTES = 8 * MIB
SEND_CHUNK = 64 * 1024
DOWNLOAD_SUFFIXES = (".xlsx", ".docx", ".zip")
# T-55 (F4): GET …/workspace 응답을 부모 프로세스에 기억 (프로젝트 상태 지문이 같으면 무거운 계산 없이)
_WORKSPACE_RE = re.compile(r"^/api/v1/projects/([0-9a-fA-F-]{36})/workspace$")
WORKSPACE_CACHE_ENTRIES = 256
WORKSPACE_CACHE_MAX_BYTES = 256 * 1024
# T-53: 인증 한도(클라이언트별·전체)에서 빼는 가벼운 인증 요청 (화면이 그리는 데 쓰는 것)
AUTH_CAP_EXEMPT = frozenset({("GET", "/api/v1/auth/config"), ("GET", "/api/v1/auth/me")})
# T-52·T-53: launch·local 모드에서 거부하는 프록시·터널 머리글
PROXY_HEADERS = frozenset({b"cf-connecting-ip", b"cf-ray", b"x-forwarded-for", b"x-forwarded-host", b"forwarded",
                           b"x-real-ip", b"true-client-ip", b"cdn-loop", b"cf-visitor", b"x-forwarded-proto"})
# T-54 (N1): 무거운 경로 = server.routeclass 의 분류 (모든 경로를 light·heavy 로 적은 표; 표에 없으면 heavy)


def is_heavy_path(path: str, method: str = "GET") -> bool:
    from server.routeclass import is_heavy

    return is_heavy(method, path)


class HeavyGate:
    """무거운 요청 자리. 사용자 몫·전체 몫이 차 있으면 wait_s 동안 줄에서 기다리고 못 얻으면 거절. T-54: 줄은 사용자마다
    FIFO, 자리는 사용자 사이를 돌아가며 (N7), 기다리는 수는 사용자마다·전체로 묶음 (N3). 여러 이벤트 루프(시험 클라이언트)
    에서 써도 되도록 잠금 + call_soon_threadsafe 로 넘긴다."""

    def __init__(self, per_user: int, total: int, wait_s: float, cooldown_s: float = 0.0,
                 kills_for_cooldown: int = 2, kill_window_s: float = 300.0) -> None:
        self.per_user = per_user
        self.total = total
        self.wait_s = wait_s
        self.cooldown_s = cooldown_s
        self.kills_for_cooldown = kills_for_cooldown
        self.kill_window_s = kill_window_s
        self.users: dict[str, int] = {}
        self.penalty: dict[str, float] = {}  # T-53: 사용자 → 이 시각(monotonic)까지 무거운 요청 거절
        self.kills: dict[str, list[float]] = {}  # T-54: 사용자 → 최근 계산을 죽인 시각들
        # T-54 (N3): 자리를 기다리는 요청 수 — 사용자마다 max_user_waiters, 전체 max_waiters (넘으면 바로 거절)
        self.max_user_waiters = 4
        self.max_waiters = 16
        self.waiting_total = 0
        self._lock = threading.Lock()
        self._queues: dict[str, collections.deque] = {}
        self._order: collections.deque = collections.deque()
        self.served: collections.deque = collections.deque(maxlen=1000)  # 시험·감시용: 자리를 받은 차례
        self.running = 0
        self.peak = 0
        self.priority = None  # T-55 (F4): user → bool (예산 절반 아래면 True — 먼저 받음)

    def penalize(self, user: str) -> float:
        """시간 한도를 넘겨 (또는 프로세스가 죽어) 계산을 죽인 일을 기록한다. T-54 (N2): 한 번의 시간 초과로 정직한 사용자를
        쉬게 하지 않는다 — ``kill_window_s`` (5분) 안에 ``kills_for_cooldown`` (2) 번째일 때만 ``cooldown_s`` 동안 무거운
        요청을 못 함 (죽이고 다시 띄우는 동안 새 프로세스를 곧바로 다시 차지해 남을 굶기지 못하게). 반환: 쉬는 초 (없으면 0)."""
        if self.cooldown_s <= 0:
            return 0.0
        now = time.monotonic()
        recent = [t for t in self.kills.get(user, []) if now - t < self.kill_window_s] + [now]
        self.kills[user] = recent
        if len(recent) < self.kills_for_cooldown:
            return 0.0
        self.kills.pop(user, None)
        self.penalty[user] = now + self.cooldown_s
        return self.cooldown_s

    def cooling(self, user: str) -> float:
        until = self.penalty.get(user)
        if until is None:
            return 0.0
        left = until - time.monotonic()
        if left <= 0:
            self.penalty.pop(user, None)
            return 0.0
        return left

    async def acquire(self, user: str) -> bool:
        """T-54 (N7): 자리가 없으면 사용자마다 줄(FIFO)에 서고, 자리가 나면 사용자 사이를 돌아가며(round-robin) 준다
        (폴링 경쟁 없음). 기다리는 수는 사용자마다 max_user_waiters, 전체 max_waiters (N3; 넘으면 바로 거절)."""
        if self.cooling(user):
            return False
        loop = asyncio.get_running_loop()
        with self._lock:
            if not self._waiters_total() and self._can_take(user):
                self._take(user)
                return True
            queue = self._queues.setdefault(user, collections.deque())
            if len(queue) >= self.max_user_waiters or self._waiters_total() >= self.max_waiters:
                if not queue:
                    self._queues.pop(user, None)
                return False
            fut = loop.create_future()
            queue.append((loop, fut))
            if user not in self._order:
                self._order.append(user)
            self.waiting_total = self._waiters_total()
            self._dispatch()  # 다른 사용자의 자리가 비어 있으면 바로
        try:
            done, _ = await asyncio.wait({fut}, timeout=self.wait_s)
        except asyncio.CancelledError:
            if self._abandon(user, loop, fut):  # 그새 자리를 받았는데 요청이 끊김: 돌려줌
                self.release(user)
            raise
        if done:
            return True
        return self._abandon(user, loop, fut)

    def _abandon(self, user: str, loop, fut) -> bool:
        """기다림을 그만둔다. 줄에 아직 있으면 빼고 False. 이미 자리를 받았으면 (경쟁) True."""
        with self._lock:
            queue = self._queues.get(user)
            if queue is not None and (loop, fut) in queue:
                queue.remove((loop, fut))
                if not queue:
                    self._queues.pop(user, None)
                    self._order.remove(user)
                self.waiting_total = self._waiters_total()
                fut.cancel()
                return False
        return True  # _dispatch 가 이미 자리를 주었다 (_grant 가 곧 결과를 넣음)

    def _waiters_total(self) -> int:
        return sum(len(q) for q in self._queues.values())

    def _can_take(self, user: str) -> bool:
        return self.users.get(user, 0) < self.per_user and self.running < self.total

    def _take(self, user: str) -> None:
        self.users[user] = self.users.get(user, 0) + 1
        self.running += 1
        self.peak = max(self.peak, self.running)

    def _dispatch(self) -> None:
        """(잠금 아래) 빈 자리를 사용자 사이를 돌아가며 각 사용자 줄의 맨 앞 요청에 준다."""
        while self.running < self.total:
            pick = None
            # T-55 (F4): 예산 절반 아래인 사용자를 먼저 (그 안에서는 돌아가며), 없으면 아무나 (돌아가며)
            for preferred in ((True, False) if self.priority is not None else (False,)):
                for i in range(len(self._order)):
                    user = self._order[i]
                    if self._queues.get(user) and self.users.get(user, 0) < self.per_user \
                            and (not preferred or self.priority(user)):
                        pick = user
                        self._order.remove(user)
                        self._order.append(user)  # 받은 사용자는 뒤로 (돌아가며)
                        break
                if pick is not None:
                    break
            if pick is None:
                break
            queue = self._queues[pick]
            loop, fut = queue.popleft()
            if not queue:
                self._queues.pop(pick, None)
                self._order.remove(pick)
            self._take(pick)
            self.served.append(pick)
            loop.call_soon_threadsafe(self._grant, pick, fut)
        self.waiting_total = self._waiters_total()

    def _grant(self, user: str, fut) -> None:
        if fut.done():  # 그새 그만둔 요청: 자리를 돌려줌
            self.release(user)
        else:
            fut.set_result(True)

    def release(self, user: str) -> None:
        with self._lock:
            n = self.users.get(user, 0) - 1
            if n <= 0:
                self.users.pop(user, None)
            else:
                self.users[user] = n
            self.running = max(0, self.running - 1)
            self._dispatch()


class HeavyBudget:
    """T-55 (F4): 사용자마다 무거운 계산 시간 예산 — 움직이는 ``window_s`` (10분) 동안 계산 자리를 쥔 시간(벽시계) 합이
    ``budget_s`` (90초) 를 넘으면 그 사용자의 무거운 요청은 429 ``heavy_budget`` (retry_after = 예산 아래로 내려가는 때).
    예산의 절반을 넘은 사용자는 자리를 기다리는 줄에서 절반 아래인 사용자에게 양보한다 (HeavyGate._dispatch)."""

    def __init__(self, budget_s: float, window_s: float, clock=time.monotonic) -> None:
        self.budget_s = float(budget_s)
        self.window_s = float(window_s)
        self.clock = clock
        self._spans: dict[str, collections.deque] = {}
        self._lock = threading.Lock()
        self._limits: dict[str, float] = {}  # T-56 (N6): 사용자마다 예산 (새 계정은 절반)

    def set_limit(self, user: str, budget_s: float) -> None:
        """T-56 (N6): 이 사용자의 예산 (요청마다 계정 상태로 정함). 기본과 같으면 기록하지 않음."""
        with self._lock:
            if budget_s == self.budget_s:
                self._limits.pop(user, None)
            else:
                self._limits[user] = float(budget_s)

    def limit(self, user: str) -> float:
        return self._limits.get(user, self.budget_s)

    def _prune(self, user: str, now: float) -> collections.deque:
        q = self._spans.get(user)
        if q is None:
            return collections.deque()
        while q and q[0][0] <= now - self.window_s:
            q.popleft()
        if not q:
            self._spans.pop(user, None)
        return q

    def record(self, user: str, seconds: float) -> None:
        if seconds <= 0:
            return
        with self._lock:
            self._spans.setdefault(user, collections.deque()).append((self.clock(), float(seconds)))

    def used(self, user: str) -> float:
        with self._lock:
            return sum(d for _t, d in self._prune(user, self.clock()))

    def over(self, user: str) -> bool:
        return self.used(user) >= self.limit(user)

    def under_half(self, user: str) -> bool:
        return self.used(user) < self.limit(user) / 2

    def retry_after(self, user: str) -> int:
        """예산 아래로 내려갈 때까지 초 (오래된 기록부터 창 밖으로 나감)."""
        with self._lock:
            now = self.clock()
            q = list(self._prune(user, now))
        total = sum(d for _t, d in q)
        budget = self.limit(user)
        for t_end, d in q:
            if total < budget:
                break
            total -= d
            wait = t_end + self.window_s - now
            if total < budget:
                return max(1, int(wait + 0.999))
        return 1


def _session_cookie(scope, name: str) -> str | None:
    raw = _header(scope, b"cookie")
    if not raw:
        return None
    for part in raw.split(";"):
        k, sep, v = part.strip().partition("=")
        if sep and k == name:
            return v.strip() or None
    return None

STATE_CHANGING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
ALLOWED_CONTENT_TYPES = frozenset({"application/json", "multipart/form-data"})
PUBLIC_PATHS = frozenset({"/api/v1/health", "/api/v1/session"})  # session: 일회용 실행 코드 → 토큰 (T-43)
SECURITY_HEADERS = (
    (b"x-content-type-options", b"nosniff"),
    (b"cache-control", b"no-store"),
    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"),
    (b"referrer-policy", b"no-referrer"),
)


def is_upload_path(path: str) -> bool:
    return path.startswith("/api/v1/projects/") and path.endswith("/uploads")


def _header(scope, name: bytes) -> str | None:
    for k, v in scope.get("headers") or []:
        if k.lower() == name:
            return v.decode("latin-1")
    return None


class _Pacer:
    """T-55 (F2): 응답 보내기 — 64 KiB 조각, 응답 전체 시간 한도 (지나면 나머지를 버림 → uvicorn 이 연결을 닫음)."""

    def __init__(self, send, limit_s: float) -> None:
        self.send = send
        self.limit_s = limit_s
        self.deadline: float | None = None
        self.closed = False  # 시간 한도가 지나 더 보내지 않음
        self.finished = False  # 마지막 조각까지 넘김
        self.sent = 0

    async def __call__(self, message) -> None:
        if self.closed:
            return
        kind = message["type"]
        loop = asyncio.get_running_loop()
        if kind == "http.response.start":
            self.deadline = loop.time() + self.limit_s
            await self._timed(message)
            return
        if kind != "http.response.body":
            await self.send(message)
            return
        body = message.get("body", b"") or b""
        more = bool(message.get("more_body", False))
        if len(body) <= SEND_CHUNK:
            await self._timed(message)
        else:
            view = memoryview(body)
            n = len(body)
            for i in range(0, n, SEND_CHUNK):
                if self.closed:
                    return
                await self._timed({"type": "http.response.body", "body": bytes(view[i:i + SEND_CHUNK]),
                                   "more_body": more or i + SEND_CHUNK < n})
        if not more and not self.closed:
            self.finished = True

    async def _timed(self, message) -> None:
        loop = asyncio.get_running_loop()
        remaining = None if self.deadline is None else self.deadline - loop.time()
        if remaining is not None and remaining <= 0:
            self.closed = True
            return
        try:
            await asyncio.wait_for(self.send(message), remaining)
        except TimeoutError:
            self.closed = True
            return
        self.sent += len(message.get("body", b"") or b"")


class _Capture:
    """T-55 (F4): 보내는 응답을 그대로 넘기면서 (작으면) 기억한다 (GET …/workspace 기억용)."""

    def __init__(self, send) -> None:
        self.send = send
        self.status = None
        self.headers: list = []
        self.parts: list[bytes] = []
        self.size = 0
        self.done = False

    @property
    def closed(self) -> bool:
        return bool(getattr(self.send, "closed", False))

    async def __call__(self, message) -> None:
        if message["type"] == "http.response.start":
            self.status = int(message["status"])
            self.headers = [(bytes(k), bytes(v)) for k, v in message.get("headers", [])
                            if bytes(k).lower() not in (b"set-cookie", b"strict-transport-security")]
        elif message["type"] == "http.response.body":
            part = bytes(message.get("body", b"") or b"")
            self.size += len(part)
            if self.size <= WORKSPACE_CACHE_MAX_BYTES:
                self.parts.append(part)
            if not message.get("more_body", False):
                self.done = True
        await self.send(message)

    def ok(self) -> bool:
        return self.done and self.status == 200 and self.size <= WORKSPACE_CACHE_MAX_BYTES

    def body(self) -> bytes:
        return b"".join(self.parts)


class ResponseCap:
    """T-55 (F2): JSON 응답 크기 한도 (모든 모드; 앱 안쪽 미들웨어). 넘으면 본문 대신 413 ``response_too_large``."""

    def __init__(self, app, max_bytes: int = MAX_JSON_RESPONSE_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        blocked = False
        streamed = 0
        is_json = False

        async def capped(message):
            nonlocal blocked, streamed, is_json
            if message["type"] == "http.response.start":
                ctype = clen = None
                for k, v in message.get("headers", []):
                    name = bytes(k).lower()
                    if name == b"content-type":
                        ctype = bytes(v).decode("latin-1").lower()
                    elif name == b"content-length":
                        clen = bytes(v).decode("latin-1")
                is_json = ctype is not None and "json" in ctype
                if is_json and clen is not None and clen.isdigit() and int(clen) > self.max_bytes:
                    blocked = True
                    body = json.dumps(error_body(
                        "response_too_large",
                        f"응답이 너무 큽니다 ({self.max_bytes // MIB} MiB 까지). 쪽을 나누거나 범위를 좁혀 다시 요청하세요",
                        {"max_bytes": self.max_bytes, "bytes": int(clen)}), ensure_ascii=False).encode("utf-8")
                    await send({"type": "http.response.start", "status": 413,
                                "headers": [(b"content-type", b"application/json"),
                                            (b"content-length", str(len(body)).encode())]})
                    await send({"type": "http.response.body", "body": body})
                    return
            elif message["type"] == "http.response.body":
                if blocked:
                    return
                if is_json:
                    streamed += len(message.get("body", b"") or b"")
                    if streamed > self.max_bytes:  # 길이를 알리지 않은 JSON: 더 보내지 않음 (연결을 닫게 됨)
                        blocked = True
                        return
            await send(message)

        await self.app(scope, receive, capped)


class SecurityMiddleware:
    def __init__(self, app, settings: Settings, auth_service=None, heavy_pool=None) -> None:
        self.app = app
        self.settings = settings
        self._token = settings.token.encode("ascii")
        self.auth = auth_service  # T-50: 계정 모드의 server.accounts.service.AuthService
        cfg = settings.accounts
        self.heavy = None if cfg is None else HeavyGate(cfg.heavy_per_user, cfg.heavy_global, cfg.heavy_wait_s,
                                                        cfg.heavy_cooldown_s)
        if self.heavy is not None:
            self.heavy.max_user_waiters = cfg.user_waiters
            self.heavy.max_waiters = max(cfg.user_waiters, cfg.global_waiters // 2)
        self.heavy_pool = heavy_pool  # T-53: server.heavy.HeavyPool (계정 모드)
        self.budget = None if cfg is None else HeavyBudget(cfg.heavy_budget_s, cfg.heavy_budget_window_s)
        if self.heavy is not None:
            self.heavy.priority = self.budget.under_half
        self.auth_inflight = 0
        # T-53: 처리 중 요청 수 (이벤트 루프 안에서만 바꿈; 여러 루프(시험 클라이언트)에서도 정수 연산 하나라 안전)
        self.client_active: dict[str, int] = {}
        # T-54 (N3): 기다리는 요청 수 (클라이언트·사용자·전체)와 처리 중 요청 전체 (/health·GET /auth/* 는 빼고 셈)
        self.client_waiting: dict[str, int] = {}
        self.user_waiting: dict[str, int] = {}
        self.waiting_total = 0
        self.global_active = 0
        self.peak_waiting = 0
        self.user_active: dict[str, int] = {}
        self.auth_client_active: dict[str, int] = {}
        self.user_downloads: dict[str, int] = {}  # T-55 (F2): 사용자마다 보내는 중인 내려받기 수
        self.user_body_bytes: dict[str, int] = {}  # T-56 (N3): 사용자마다 처리 중 요청 본문 바이트 (예약)
        # T-55 (F4): (사용자, 프로젝트) → (지문, 상태, 머리글, 본문) — GET …/workspace 를 열 때마다 계산하지 않게
        self.workspace_cache: collections.OrderedDict = collections.OrderedDict()
        self.workspace_hits = 0
        self.send_timeouts = 0  # 시험·감시용: 보내기 시간 한도로 닫은 응답 수

    def limit_for(self, path: str, method: str = "POST") -> int:
        if is_upload_path(path):
            return self.settings.max_upload_bytes + MULTIPART_OVERHEAD_BYTES
        if not is_heavy_path(path, method):  # T-55 (F1): light 경로의 JSON 본문은 1 MiB 까지 (모든 모드)
            return min(self.settings.max_json_bytes, LIGHT_JSON_BYTES)
        return self.settings.max_json_bytes

    async def _reject(self, send, status: int, code: str, message: str, detail=None, extra=()) -> None:
        body = json.dumps(error_body(code, message, detail), ensure_ascii=False).encode("utf-8")
        headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
        await send({"type": "http.response.start", "status": status,
                    "headers": headers + list(extra) + list(SECURITY_HEADERS)})
        await send({"type": "http.response.body", "body": body})

    async def _accounts_gate(self, scope, send, host: str, path: str, method: str, extra) -> tuple[bool, object, str]:
        """계정 모드 검사. (통과했는지, 찾은 Principal 또는 None, 클라이언트 주소)."""
        from server.accounts.routes import PUBLIC_AUTH_PATHS
        from server.accounts.service import (
            COOKIE_NAME,
            CSRF_HEADER,
            CSRF_VALUE,
            ClientHeaderError,
        )

        auth = self.auth
        cfg = self.settings.accounts
        try:
            ip = auth.client_ip(scope, host)
        except ClientHeaderError:  # T-53: 믿는 머리글이 여러 번·목록·주소 아님
            await self._reject(send, 400, "bad_client_header", "클라이언트 주소 머리글이 올바르지 않음", extra=extra)
            return False, None, None
        bucket = auth.client_bucket(ip)  # T-52: IPv6 은 /64 로 묶어 셈
        wide = auth.client_bucket48(ip)  # T-53: /48 (IPv4 /24)
        ok, wait = auth.ip_limiter.hit("all", bucket, cfg.requests_per_minute)
        if ok:
            ok, wait = auth.ip_limiter.hit("all48", wide, cfg.requests_per_minute_48)
        credential_path = path in PUBLIC_AUTH_PATHS or path in CREDENTIAL_PATHS or (
            path == AUTH_PREFIX + "me" and method == "DELETE")
        if ok and credential_path:
            ok, wait = auth.ip_limiter.hit("auth", bucket, cfg.auth_per_minute)
        if ok and credential_path:
            ok, wait = auth.ip_limiter.hit("auth48", wide, cfg.auth_per_minute_48)
        if not ok:
            await self._reject(send, 429, "too_many_requests", "요청이 너무 많습니다. 잠시 뒤 다시 하세요",
                               {"retry_after": wait}, [*extra, (b"retry-after", str(wait).encode())])
            return False, None, ip
        if _header(scope, b"authorization") is not None:
            await self._reject(send, 401, "bearer_not_accepted", "이 서버는 Bearer 토큰을 받지 않습니다 (로그인 세션 사용)",
                               extra=extra)
            return False, None, ip
        if path == "/api/v1/session":
            await self._reject(send, 403, "launch_disabled", "계정 모드에서는 실행 코드·로컬 세션을 쓰지 않습니다 (로그인)",
                               extra=extra)
            return False, None, ip
        if method in STATE_CHANGING:
            origin = _header(scope, b"origin")
            site = (_header(scope, b"sec-fetch-site") or "").strip().lower()
            expected = cfg.public_origin if host in cfg.public_hosts else f"http://{host}"
            if (_header(scope, b"x-requested-with") or "").strip() != CSRF_VALUE or site == "cross-site" \
                    or (origin is not None and origin.strip().lower() != expected):
                await self._reject(send, 403, "csrf_failed",
                                   f"요청 출처를 확인할 수 없음 ({CSRF_HEADER}: {CSRF_VALUE} 머리글과 같은 출처 필요)",
                                   extra=extra)
                return False, None, ip
        public = not path.startswith("/api/") or path in ACCOUNT_PUBLIC_PATHS or path in PUBLIC_AUTH_PATHS
        token = _session_cookie(scope, COOKIE_NAME)
        found = None
        if token is not None:
            try:
                found = await anyio.to_thread.run_sync(auth.lookup, token, ip)
            except Exception as exc:  # noqa: BLE001 — 저장소 오류: 형식만 (값 없음)
                import logging

                logging.getLogger("server").warning("세션 확인 실패: %s", type(exc).__name__)
                await self._reject(send, 503, "storage_unavailable", "저장소에 연결할 수 없음", extra=extra)
                return False, None, ip
        if found is None and not public:
            await self._reject(send, 401, "login_required", "로그인이 필요합니다", extra=extra)
            return False, None, ip
        return True, found, ip

    def _token_ok(self, scope) -> bool:
        auth = _header(scope, b"authorization") or ""
        scheme, _, value = auth.partition(" ")
        if scheme.lower() != "bearer" or not value:
            return False
        try:
            given = value.strip().encode("ascii")
        except UnicodeEncodeError:
            return False
        return hmac.compare_digest(given, self._token)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        pacer = None
        if self.settings.accounts_mode and self.auth is not None:  # T-55 (F2): 조각·시간 한도
            cfg0 = self.settings.accounts
            download = scope.get("path", "").endswith(DOWNLOAD_SUFFIXES)
            pacer = _Pacer(send, cfg0.download_send_s if download else cfg0.json_send_s)
            send = pacer

        async def send_secure(message):
            if message["type"] == "http.response.start":
                names = {k.lower() for k, _ in message.get("headers", [])}
                extra = [(k, v) for k, v in SECURITY_HEADERS if k not in names]
                message = {**message, "headers": list(message.get("headers", [])) + extra}
            await send(message)

        host = (_header(scope, b"host") or "").strip().lower()
        if host not in self.settings.allowed_hosts:
            await self._reject(send, 400, "invalid_host", "허용하지 않는 Host 머리글")
            return
        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()
        accounts = self.settings.accounts_mode and self.auth is not None
        extra: tuple = ()
        found = None
        ip = None
        if accounts:
            if host in self.settings.accounts.public_hosts:
                extra = (HSTS,)
            passed, found, ip = await self._accounts_gate(scope, send, host, path, method, extra)
            if not passed:
                return
        else:
            if any(k.lower() in PROXY_HEADERS for k, _ in scope.get("headers") or []):  # T-52
                await self._reject(send, 403, "proxied_request",
                                   "이 서버(launch·local 모드)는 프록시·터널을 거친 요청을 받지 않습니다 — 인터넷에 내놓으려면 "
                                   "ACCESS=accounts (docs/accounts.md)")
                return
            preflight = method == "OPTIONS" and _header(scope, b"access-control-request-method") is not None
            if path.startswith("/api/") and path not in PUBLIC_PATHS and not preflight and not self._token_ok(scope):
                await self._reject(send, 401, "unauthorized", "로컬 토큰이 없거나 맞지 않음")
                return
        if method in STATE_CHANGING:
            ctype = (_header(scope, b"content-type") or "").split(";", 1)[0].strip().lower()
            if ctype not in ALLOWED_CONTENT_TYPES:
                await self._reject(send, 415, "unsupported_media_type",
                                   "Content-Type 은 application/json 또는 multipart/form-data 여야 함", extra=extra)
                return
        limit = self.limit_for(path, method)
        length = _header(scope, b"content-length")
        if length is not None:
            try:
                declared = int(length)
            except ValueError:
                await self._reject(send, 400, "bad_request", "Content-Length 가 올바르지 않음", extra=extra)
                return
            if declared > limit:
                await self._reject(send, 413, "payload_too_large", "요청 본문이 크기 한도를 넘음", extra=extra)
                return

        received = 0
        started = False
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        cfg = self.settings.accounts
        auth_path = accounts and path.startswith(AUTH_PREFIX) and (method, path) not in AUTH_CAP_EXEMPT
        if accounts:
            if auth_path:  # T-53: 인증 끝점은 본문 16 KiB, 전체 5초
                limit = min(limit, cfg.auth_body_bytes)
                if length is not None and declared > limit:
                    await self._reject(send, 413, "payload_too_large", "요청 본문이 크기 한도를 넘음", extra=extra)
                    return
                body_s = cfg.auth_body_s
            else:
                size = declared if length is not None else limit
                body_s = max(cfg.body_min_s, cfg.body_s_per_mib * size / MIB)
            body_deadline = t0 + body_s
        else:
            body_deadline = None

        body_error: list = []  # T-53: 본문 한도에 걸림 (FastAPI 가 본문 오류를 400 으로 바꿔도 우리 응답으로 보냄)

        async def limited_receive():
            nonlocal received
            if body_deadline is not None:
                remaining = body_deadline - loop.time()
                try:
                    if remaining <= 0:
                        raise TimeoutError
                    message = await asyncio.wait_for(receive(), min(remaining, BODY_CHUNK_TIMEOUT_S))
                except TimeoutError:
                    body_error.append((408, "request_timeout", "요청 본문을 너무 오래 기다림"))
                    raise BodyTimeout() from None
            else:
                message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    body_error.append((413, "payload_too_large", "요청 본문이 크기 한도를 넘음"))
                    raise BodyTooLarge()
            return message

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                if extra:
                    message = {**message, "headers": list(message.get("headers", [])) + list(extra)}
            await send_secure(message)

        from server.accounts.routes import PUBLIC_AUTH_PATHS

        floor = cfg.auth_floor_s if accounts and method == "POST" and path in PUBLIC_AUTH_PATHS else 0.0
        heavy_user = str(found.user.id) if accounts and found is not None and self.heavy is not None \
            and is_heavy_path(path, method) else None
        timed_out = False

        async def floored_send(message):
            nonlocal timed_out
            if timed_out:
                return  # 시간 초과로 이미 답함: 늦게 나온 응답은 버린다
            if body_error and not started and message["type"] == "http.response.start":
                timed_out = True  # 앱이 본문 오류를 다른 응답(400)으로 바꿨어도 408·413 으로
                status, code, text = body_error[0]
                await self._reject(send, status, code, text, extra=extra)
                return
            if floor and message["type"] == "http.response.start":
                remaining = floor - (loop.time() - t0)
                if remaining > 0:
                    await asyncio.sleep(remaining)  # 비동기 대기 (작업 스레드를 붙잡지 않음)
            await tracking_send(message)

        async def run_app(rcv=limited_receive):
            try:
                await self.app(scope, rcv, floored_send)
            except BodyTooLarge:
                if not started and not timed_out:
                    await self._reject(send, 413, "payload_too_large", "요청 본문이 크기 한도를 넘음", extra=extra)
            except BodyTimeout:
                if not started and not timed_out:
                    await self._reject(send, 408, "request_timeout", "요청 본문을 너무 오래 기다림", extra=extra)

        if not accounts:
            await run_app()
            return

        # ---- 계정 모드: 클라이언트·사용자 한도 → (인증) 본문 다 읽기 → 전체 한도 ----------------------------
        # 한도가 차 있으면 inflight_wait_s 동안 (비동기로; 스레드·본문을 잡지 않고) 기다린 뒤 429 — 화면이 한꺼번에 보내는
        # 요청 묶음(분석 여러 개 등)은 차례로 처리되고, 느린 본문으로 자리를 붙잡는 쪽은 그 수를 넘지 못한다.
        bucket = self.auth.client_bucket(ip)
        user_key = None if found is None else str(found.user.id)
        admit_deadline = loop.time() + cfg.inflight_wait_s
        # T-54 (N3): /health 와 GET /auth/* 는 전체 한도에서 뺀다 (그 몫은 언제나 남음). 한도가 차 있으면 기다릴 수 있는
        # 요청은 클라이언트·사용자마다 CLIENT_WAITERS·USER_WAITERS (4), 전체 GLOBAL_WAITERS (32) 개뿐 — 그다음은 바로 429.
        # 전체 처리 중 한도(GLOBAL_INFLIGHT)가 차 있으면 기다리지 않고 바로 429.
        exempt = (method in ("GET", "HEAD") and (path == "/api/v1/health" or path.startswith(AUTH_PREFIX)))
        waiting = False
        try:
            while True:
                full = None
                if self.client_active.get(bucket, 0) >= cfg.client_inflight:
                    full = "같은 곳의 요청"
                elif user_key is not None and self.user_active.get(user_key, 0) >= cfg.user_inflight:
                    full = "사용자의 요청"
                elif auth_path and self.auth_client_active.get(bucket, 0) >= self._auth_client_cap(bucket):
                    full = "같은 곳의 로그인·가입"
                elif not exempt and self.global_active >= cfg.global_inflight:
                    await self._busy(send, extra, "서버 전체 요청")
                    return
                if full is None:
                    break
                if not waiting:
                    if (self.client_waiting.get(bucket, 0) >= cfg.client_waiters
                            or (user_key is not None and self.user_waiting.get(user_key, 0) >= cfg.user_waiters)
                            or self.waiting_total >= cfg.global_waiters):
                        await self._busy(send, extra, full)
                        return
                    waiting = True
                    _inc(self.client_waiting, bucket)
                    if user_key is not None:
                        _inc(self.user_waiting, user_key)
                    self.waiting_total += 1
                    self.peak_waiting = max(self.peak_waiting, self.waiting_total)
                if loop.time() >= admit_deadline:
                    await self._busy(send, extra, full)
                    return
                await asyncio.sleep(0.02)
        finally:
            if waiting:
                _dec(self.client_waiting, bucket)
                if user_key is not None:
                    _dec(self.user_waiting, user_key)
                self.waiting_total -= 1
        download_user = user_key if user_key is not None and path.endswith(DOWNLOAD_SUFFIXES) else None
        if download_user is not None and self.user_downloads.get(download_user, 0) >= cfg.user_downloads:
            await self._busy(send, extra, "내려받기")  # T-55 (F2): 사용자마다 동시 내려받기 2
            return
        # T-56 (N3): JSON 본문 (업로드 아님) — 사용자마다 처리 중 본문 바이트 USER_BODY_INFLIGHT_BYTES (2 MiB).
        # 선언한 길이 (없으면 경로 한도) 를 받아들일 때 예약하고 끝날 때 돌려준다.
        req_ctype = (_header(scope, b"content-type") or "").split(";", 1)[0].strip().lower()
        is_json = method in STATE_CHANGING and req_ctype == "application/json" and not is_upload_path(path)
        body_reserve = 0
        if user_key is not None and is_json:
            body_reserve = declared if length is not None else limit
            if self.user_body_bytes.get(user_key, 0) + body_reserve > USER_BODY_INFLIGHT_BYTES:
                await self._busy(send, extra, "사용자의 요청 본문")
                return
            self.user_body_bytes[user_key] = self.user_body_bytes.get(user_key, 0) + body_reserve
        if download_user is not None:
            _inc(self.user_downloads, download_user)
        if not exempt:
            self.global_active += 1
        if body_deadline is not None:  # 본문 시간 한도는 받아들인 때부터
            body_deadline += loop.time() - t0
        _inc(self.client_active, bucket)
        if user_key is not None:
            _inc(self.user_active, user_key)
        if auth_path:
            _inc(self.auth_client_active, bucket)
        counted_auth = False
        ws_key = ws_fp = None  # T-55 (F4): GET …/workspace 기억
        p_token = account_context.set_principal(found)
        ip_token = account_context.set_client_ip(ip)
        try:
            receive_fn = limited_receive
            body = b""
            # T-56 (N3): JSON 본문은 모두 먼저 읽어 모양(중첩·원소 수)을 본다 (light 는 64 KiB 까지라 싸다)
            pre_read = auth_path or is_json or (heavy_user is not None and self.heavy_pool is not None)
            if pre_read:  # 본문을 먼저 다 읽는다 (전체 시간 한도 안에서)
                try:
                    body = await _read_body(limited_receive)
                except BodyTooLarge:
                    await self._reject(send, 413, "payload_too_large", "요청 본문이 크기 한도를 넘음", extra=extra)
                    return
                except BodyTimeout:
                    await self._reject(send, 408, "request_timeout", "요청 본문을 너무 오래 기다림", extra=extra)
                    return
                if body is None:  # 클라이언트가 끊음
                    return
                max_el = JSON_MAX_ELEMENTS if is_heavy_path(path, method) else LIGHT_JSON_MAX_ELEMENTS
                shape = json_shape_error(body, max_el) if is_json and body else None
                if shape is not None:  # T-56 (N3): pydantic·json 파서 전에 거절
                    await self._reject(send, 422, "json_too_complex",
                                       f"요청 JSON 이 너무 복잡합니다 (중첩 {JSON_MAX_DEPTH}단계·원소 {max_el:,}개까지)",
                                       {"reason": shape, "max_depth": JSON_MAX_DEPTH, "max_elements": max_el},
                                       extra=extra)
                    return
                receive_fn = _replay(body, receive)
            if auth_path:
                if self.auth_inflight >= cfg.auth_inflight:
                    await self._busy(send, extra, "로그인·가입")
                    return
                self.auth_inflight += 1
                counted_auth = True
            if heavy_user is None:
                # T-54 (N1): light 경로는 스냅숏을 풀 수 없다 (server.data.forbid_in_light_request 가 거절)
                light_token = mark_light_request() if not is_heavy_path(path, method) else None
                try:
                    await run_app(receive_fn)
                finally:
                    if light_token is not None:
                        reset_light_request(light_token)
                return
            ws_match = _WORKSPACE_RE.match(path) if method == "GET" else None
            if ws_match is not None:  # T-55 (F4): 상태가 그대로면 기억한 응답 (무거운 자리·예산을 쓰지 않음)
                ws_key = (heavy_user, ws_match.group(1).lower())
                try:
                    ws_fp = await anyio.to_thread.run_sync(self.auth.st.project_fingerprint, ws_key[1])
                except Exception:  # noqa: BLE001 — 없는 프로젝트·저장소 오류: 기억하지 않고 보통처럼
                    ws_fp = None
                cached = self.workspace_cache.get(ws_key)
                if ws_fp is not None and cached is not None and cached[0] == ws_fp:
                    self.workspace_cache.move_to_end(ws_key)
                    self.workspace_hits += 1
                    await send({"type": "http.response.start", "status": cached[1],
                                "headers": list(cached[2]) + list(extra)})
                    await send({"type": "http.response.body", "body": cached[3]})
                    return
                if ws_fp is not None:
                    capture = _Capture(send)
                    send = capture
            left = self.heavy.cooling(heavy_user)
            if left:  # T-54 (N2): 쉬는 동안은 남은 시간을 정직하게 알린다
                wait = max(1, int(left + 0.999))
                await self._reject(send, 429, "busy",
                                   f"계산이 5분 안에 두 번 시간 한도를 넘어 {wait}초 동안 무거운 요청을 받지 않습니다",
                                   {"retry_after": wait, "reason": "heavy_cooldown"},
                                   [*extra, (b"retry-after", str(wait).encode())])
                return
            # T-56 (N6): 새 계정 (확인한 지 NEW_ACCOUNT_HOURS 안) 은 예산 절반
            self.budget.set_limit(heavy_user, self.budget.budget_s / 2 if self.auth.is_new_account(found.user)
                                  else self.budget.budget_s)
            if self.budget.over(heavy_user):  # T-55 (F4): 사용자마다 10분에 계산 90초
                wait = self.budget.retry_after(heavy_user)
                budget = self.budget.limit(heavy_user)
                await self._reject(send, 429, "heavy_budget",
                                   f"짧은 시간에 계산을 많이 했습니다 ({int(self.budget.window_s // 60)}분에 "
                                   f"{int(budget)}초까지). {wait}초 뒤 다시 하세요",
                                   {"retry_after": wait, "budget_s": budget,
                                    "window_s": self.budget.window_s},
                                   [*extra, (b"retry-after", str(wait).encode())])
                return
            if not await self.heavy.acquire(heavy_user):
                await self._busy(send, extra, "계산")
                return
            released = False
            slot_t0 = loop.time()

            def release_slot() -> None:
                nonlocal released
                if not released:
                    released = True
                    self.budget.record(heavy_user, loop.time() - slot_t0)  # 계산 자리를 쥔 시간
                    self.heavy.release(heavy_user)

            try:
                if self.heavy_pool is not None:
                    # T-55 (F2): 계산 자리는 하위 프로세스가 답을 낸 때 돌려준다 (본문을 보내는 동안 잡지 않음 — 읽지
                    # 않는 클라이언트가 계산 자리를 붙잡지 못하게). 처리 중 수는 다 보낼 때까지 그대로.
                    await self._run_heavy(scope, body, found, ip, send, extra, heavy_user, release_slot)
                    return
                task = asyncio.ensure_future(run_app(receive_fn))
                task.add_done_callback(lambda t, u=heavy_user: (self.budget.record(u, loop.time() - slot_t0),
                                                                 self.heavy.release(u),
                                                                 None if t.cancelled() else t.exception()))
                done, _ = await asyncio.wait({task}, timeout=cfg.heavy_timeout_s)
                if task in done:
                    task.result()
                elif started:  # 이미 답하기 시작함: 끝까지 보낸다
                    await task
                else:
                    timed_out = True
                    rest = self.heavy.penalize(heavy_user)
                    await self._reject(send, 503, "heavy_timeout", _timeout_text(rest),
                                       {"timeout_s": cfg.heavy_timeout_s, "retry_after": max(1, int(rest))},
                                       [*extra, (b"retry-after", str(max(1, int(rest))).encode())])
            finally:
                if self.heavy_pool is not None:
                    release_slot()
        finally:
            if ws_fp is not None and isinstance(send, _Capture) and send.ok():
                self.workspace_cache[ws_key] = (ws_fp, send.status, send.headers, send.body())
                self.workspace_cache.move_to_end(ws_key)
                while len(self.workspace_cache) > WORKSPACE_CACHE_ENTRIES:
                    self.workspace_cache.popitem(last=False)
            if pacer is not None and pacer.closed:
                self.send_timeouts += 1
            if download_user is not None:
                _dec(self.user_downloads, download_user)
            if body_reserve:
                left = self.user_body_bytes.get(user_key, 0) - body_reserve
                if left <= 0:
                    self.user_body_bytes.pop(user_key, None)
                else:
                    self.user_body_bytes[user_key] = left
            if counted_auth:
                self.auth_inflight -= 1
            _dec(self.client_active, bucket)
            if not exempt:
                self.global_active -= 1
            if user_key is not None:
                _dec(self.user_active, user_key)
            if auth_path:
                _dec(self.auth_client_active, bucket)
            account_context.reset_principal(p_token)
            account_context.reset_client_ip(ip_token)

    async def _run_heavy(self, scope, body: bytes, found, ip, send, extra, user: str, release=None) -> bool:
        """T-53: 무거운 요청을 하위 프로세스에서 (server.heavy). 시간 한도를 넘으면 그 프로세스를 죽인다. 계산을 죽였거나
        프로세스가 죽었으면 False. T-54 (N2): 그 사용자는 5분 안에 두 번째일 때만 쉰다 (HeavyGate.penalize) — 응답의
        retry_after 는 실제로 쉬는 시간 (쉬지 않으면 1)."""
        from server.heavy import (
            HeavyCrashed,
            HeavyRequest,
            HeavyTimeout,
            HeavyUnavailable,
        )

        cfg = self.settings.accounts
        req = HeavyRequest(scope["method"], scope.get("path", ""), scope.get("raw_path") or b"",
                           scope.get("query_string") or b"", list(scope.get("headers") or []), body, found, ip,
                           scope.get("scheme", "http"), scope.get("server"), scope.get("http_version", "1.1"))
        try:
            try:
                resp = await self.heavy_pool.run(req, timeout_s=cfg.heavy_timeout_s, wait_s=cfg.heavy_wait_s)
            finally:
                if release is not None:
                    release()
        except HeavyUnavailable:
            await self._busy(send, extra, "계산")
            return True
        except HeavyTimeout:
            rest = max(1, int(self.heavy.penalize(user)))
            await self._reject(send, 503, "heavy_timeout", _timeout_text(rest),
                               {"timeout_s": cfg.heavy_timeout_s, "retry_after": rest},
                               [*extra, (b"retry-after", str(rest).encode())])
            return False
        except HeavyCrashed:
            rest = max(1, int(self.heavy.penalize(user)))
            await self._reject(send, 503, "heavy_crashed", "계산 프로세스가 비정상으로 끝났습니다 (메모리 한도 등). "
                               "자료나 요청을 줄여 다시 하세요", {"retry_after": rest},
                               [*extra, (b"retry-after", str(rest).encode())])
            return False
        names = {k.lower() for k, _ in resp.headers}
        headers = list(resp.headers) + [(k, v) for k, v in SECURITY_HEADERS if k not in names] + list(extra)
        if resp.spool is None:
            await send({"type": "http.response.start", "status": resp.status, "headers": headers})
            await send({"type": "http.response.body", "body": resp.body})
            return True
        # T-55 (F2): 암호화한 임시 파일을 조각씩 풀어 보낸다 (부모 메모리에는 조각 몇 개; 다 보내거나 시간 한도 뒤 지움)
        from server.heavy import _unlink, read_spool

        path, key, _size = resp.spool
        try:
            await send({"type": "http.response.start", "status": resp.status, "headers": headers})
            prev = None
            for part in read_spool(path, key):
                if prev is not None:
                    await send({"type": "http.response.body", "body": prev, "more_body": True})
                    if getattr(send, "closed", False):
                        return True
                prev = part
            await send({"type": "http.response.body", "body": prev or b"", "more_body": False})
        finally:
            _unlink(path)
        return True

    def _auth_client_cap(self, bucket: str) -> int:
        """인증 끝점의 클라이언트마다 처리 중 한도. T-55 (F7): SIGNUP_MODE=invite 이면 IPv4 클라이언트는 2배 (기본 4 → 8;
        교실처럼 한 주소 뒤의 여러 사람이 초대 링크로 함께 가입) — 초대 방식에서는 익명 가입 길이 닫혀 있으므로."""
        cfg = self.settings.accounts
        if cfg.signup_mode == "invite" and ":" not in bucket:
            return cfg.auth_client_inflight * 2
        return cfg.auth_client_inflight

    async def _busy(self, send, extra, what: str) -> None:
        await self._reject(send, 429, "busy", f"서버가 바쁩니다 ({what} 동시 처리 한도). 잠시 뒤 다시 하세요",
                           {"retry_after": 5}, [*extra, (b"retry-after", b"5")])


def _timeout_text(rest: float) -> str:
    if rest > 1:
        return (f"계산이 5분 안에 두 번 시간 한도를 넘었습니다. {int(rest)}초 뒤 다시 하세요 (자료나 요청을 줄이면 "
                "한도 안에 끝납니다)")
    return "계산이 시간 한도를 넘었습니다. 자료나 요청을 줄여 다시 하세요"


def _inc(d: dict, key: str) -> None:
    d[key] = d.get(key, 0) + 1


def _dec(d: dict, key: str) -> None:
    n = d.get(key, 0) - 1
    if n <= 0:
        d.pop(key, None)
    else:
        d[key] = n


async def _read_body(receive) -> bytes | None:
    """본문을 끝까지 읽는다 (receive 가 크기·시간 한도를 건다). 클라이언트가 끊으면 None."""
    parts: list[bytes] = []
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            return None
        if message["type"] == "http.request":
            parts.append(message.get("body", b""))
            if not message.get("more_body", False):
                return b"".join(parts)


def _replay(body: bytes, receive):
    """다 읽은 본문을 한 번 돌려주고, 그 뒤로는 원래 receive (끊김 알림)."""
    done = False

    async def replay():
        nonlocal done
        if not done:
            done = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return replay
