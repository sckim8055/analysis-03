"""계정 모드 저장소 (T-50): ``Store`` 에 섞는 메서드 (``AccountsMixin``).

규칙 (repository 와 같음)
- 공개 메서드 하나 = 트랜잭션 하나. SQL 은 이 파일의 고정 문자열이고 값은 모두 ``%s`` 자리표시자다.
- 이메일과 표시 이름은 개인 정보라 서버 키(키 저장소의 ``__server__``; store.keystore.SERVER_KEY_NAME)로 AES-256-GCM
  봉투에 담는다 (AAD = ``__server__|app_user|<id>|<열>``). 이메일로 계정을 찾을 때는 같은 키에서 유도한 HMAC
  (``email_hmac``) 만 쓴다. 이메일은 SQL 문자열에 들어가지 않는다 (자리표시자 값도 HMAC 뿐).
- 서버 키는 처음 쓸 때 만들고 그 키 id 를 ``site_setting.server_key_id`` 에 적는다. 계정이 이미 있는데 키가 없거나
  키 id 가 다르면 ``ServerKeyUnavailable`` (새 키를 만들면 이메일 조회가 조용히 깨지고 같은 주소로 중복 가입이 생기므로).
- 토큰·코드·세션 토큰은 이 패키지에 오지 않는다. 서버가 HMAC(pepper) 를 계산해 16진수로 넘긴다.
- 개인 정보·토큰은 로그·오류 메시지·감사 기록에 넣지 않는다 (감사 기록에는 사용자 id 와 이메일 HMAC 만).
"""

from __future__ import annotations

import hmac
import json
import re
import threading
import uuid
from dataclasses import dataclass
from typing import Any

from store.canonical import canonical_json
from store.crypto import DataKey, aad, new_key_bytes
from store.errors import (
    InvalidArgument,
    KeyUnavailable,
    NotFound,
    QuotaExceeded,
    ServerKeyUnavailable,
    StoreError,
)
from store.keystore import SERVER_KEY_NAME, KeyExists
from store.models import TOKEN_PURPOSES, USER_ROLES, Session, User

SERVER_KEY_SETTING = "server_key_id"
# 서버 키로 암호화하는 열 (표, 열)
SERVER_ENCRYPTED_COLUMNS = (("app_user", "email_enc"), ("app_user", "display_name_enc"))
MAC_EMAIL = "account-email"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_SETTING_KEY = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
_RATE_KEY = re.compile(r"^[a-z0-9_.:\-]{1,200}$")
MAX_EMAIL_LEN = 254
MAX_DISPLAY_NAME_LEN = 100
_OWNER_LOCK_CLASS = 0x0A03_0051
_USERS_LOCK_KEY = 0x0A03_0052
SECURITY_AUDIT_PREFIXES = ["auth", "account", "admin", "alert", "accounts"]

# ---------------------------------------------------------------------------
# SQL (고정 문자열)
# ---------------------------------------------------------------------------


_SITE_GET = "SELECT value FROM site_setting WHERE key = %s"
_SITE_PUT = """
INSERT INTO site_setting (key, value, updated_at) VALUES (%s, %s::jsonb, now())
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()
"""
_SITE_PUT_IF_ABSENT = "INSERT INTO site_setting (key, value) VALUES (%s, %s::jsonb) ON CONFLICT (key) DO NOTHING"
_USER_ANY = "SELECT 1 FROM app_user LIMIT 1"
# T-52: 사용자 수 한도는 확인한(verified) 계정만 센다 (확인하지 않은 가입이 가입을 막지 못하게)
_USER_COUNT = "SELECT count(*) FROM app_user WHERE verified_at IS NOT NULL AND status IN ('active', 'disabled')"
_PENDING_COUNT = "SELECT count(*) FROM app_user WHERE status = 'pending_verification'"
_USERS_LOCK = "SELECT pg_advisory_xact_lock(%s)"

_USER_INSERT = """
INSERT INTO app_user (id, email_hmac, email_enc, display_name_enc, password_hash, terms_version, terms_accepted_at)
VALUES (%s, %s, %s, %s, %s, %s, CASE WHEN %s::text IS NULL THEN NULL ELSE now() END)
ON CONFLICT (email_hmac) DO NOTHING
RETURNING id
"""
_USER_GET = """
SELECT id, email_enc, display_name_enc, password_hash, status, role, terms_version, terms_accepted_at,
       quota_overrides, created_at, verified_at, last_login_at
FROM app_user WHERE id = %s
"""
_USER_BY_HMAC = """
SELECT id, email_enc, display_name_enc, password_hash, status, role, terms_version, terms_accepted_at,
       quota_overrides, created_at, verified_at, last_login_at
FROM app_user WHERE email_hmac = %s
"""
_USER_LIST = """
SELECT id, email_enc, display_name_enc, password_hash, status, role, terms_version, terms_accepted_at,
       quota_overrides, created_at, verified_at, last_login_at
FROM app_user ORDER BY created_at, id
"""
_USER_HMAC_OF = "SELECT email_hmac FROM app_user WHERE id = %s"
_USER_ACTIVATE = """
UPDATE app_user SET status = 'active', verified_at = COALESCE(verified_at, now()), updated_at = now(),
    role = CASE WHEN %s THEN 'admin' ELSE role END,
    admin_source = CASE WHEN %s THEN 'env' ELSE admin_source END
WHERE id = %s AND status = 'pending_verification'
RETURNING id
"""
_USER_STATUS_OF = "SELECT status FROM app_user WHERE id = %s FOR UPDATE"
_USER_SET_ROLE = """
UPDATE app_user SET role = %s, admin_source = %s, updated_at = now() WHERE id = %s AND role <> %s RETURNING id
"""
_ENV_ADMINS = "SELECT id, email_enc, display_name_enc, password_hash, status, role, terms_version, terms_accepted_at, " \
    "quota_overrides, created_at, verified_at, last_login_at FROM app_user WHERE role = 'admin' AND admin_source = 'env'"
_VERIFY_TOKENS_RETIRE = """
UPDATE auth_token SET consumed_at = clock_timestamp()
WHERE user_id = %s AND purpose = 'verify_email' AND consumed_at IS NULL
"""
_VERIFY_FIND = """
SELECT id, user_id FROM auth_token
WHERE token_hmac = %s AND purpose = 'verify_email' AND consumed_at IS NULL AND expires_at > clock_timestamp()
FOR UPDATE
"""
_TOKEN_CONSUME_ID = "UPDATE auth_token SET consumed_at = clock_timestamp() WHERE id = %s"
_USER_SET_PASSWORD = "UPDATE app_user SET password_hash = %s, updated_at = now() WHERE id = %s RETURNING id"
_USER_SET_NAME = "UPDATE app_user SET display_name_enc = %s, updated_at = now() WHERE id = %s RETURNING id"
_USER_SET_STATUS = """
UPDATE app_user SET status = %s, updated_at = now()
WHERE id = %s AND status = %s
RETURNING id
"""
_USER_SET_QUOTAS = "UPDATE app_user SET quota_overrides = %s::jsonb, updated_at = now() WHERE id = %s RETURNING id"
_USER_TOUCH_LOGIN = "UPDATE app_user SET last_login_at = now() WHERE id = %s"
_USER_DELETE = "DELETE FROM app_user WHERE id = %s RETURNING email_hmac"
_USER_PURGE_PENDING = """
DELETE FROM app_user u
WHERE u.status = 'pending_verification' AND u.created_at < now() - make_interval(secs => %s)
  AND NOT EXISTS (SELECT 1 FROM project p WHERE p.owner_id = u.id)
RETURNING u.id
"""
# T-53: 확인하지 않은 가입이 한도에 닿으면 가장 오래된 것을 지우고 새 가입을 받는다 (홍수가 가입을 막지 못하게)
_USER_EVICT_OLDEST_PENDING = """
DELETE FROM app_user WHERE id = (
    SELECT u.id FROM app_user u
    WHERE u.status = 'pending_verification' AND NOT EXISTS (SELECT 1 FROM project p WHERE p.owner_id = u.id)
    ORDER BY u.created_at, u.id LIMIT 1 FOR UPDATE SKIP LOCKED)
RETURNING id
"""
# T-53: 확인할 때 (확인 화면에서) 약관 동의와 표시 이름을 기록한다 — 가입 때 적은 표시 이름은 쓰지 않는다
_USER_CONFIRM_TERMS = """
UPDATE app_user SET terms_version = %s, terms_accepted_at = now(), display_name_enc = %s, updated_at = now()
WHERE id = %s
"""
_ASSIGN_ORPHANS = "UPDATE project SET owner_id = %s WHERE owner_id IS NULL RETURNING id"
_ORPHAN_COUNT = "SELECT count(*) FROM project WHERE owner_id IS NULL"

_TOKEN_RETIRE = """
UPDATE auth_token SET consumed_at = clock_timestamp()
WHERE user_id = %s AND purpose = %s AND consumed_at IS NULL
"""
_TOKEN_INSERT = """
INSERT INTO auth_token (id, user_id, purpose, token_hmac, expires_at, password_hash, challenge_hmac)
VALUES (%s, %s, %s, %s, clock_timestamp() + make_interval(secs => %s), %s, %s)
"""
_TOKEN_CONSUME = """
UPDATE auth_token SET consumed_at = clock_timestamp()
WHERE token_hmac = %s AND purpose = %s AND consumed_at IS NULL AND expires_at > clock_timestamp()
RETURNING user_id
"""
_TOKEN_PEEK = """
SELECT user_id FROM auth_token
WHERE token_hmac = %s AND purpose = %s AND consumed_at IS NULL AND expires_at > clock_timestamp()
"""
# T-53: 쓸 수 있는 가장 최근 코드 3개 (새 코드를 요청해도 앞선 코드를 없애지 않음 — 남이 요청해 주인의 코드를 못 쓰게
# 하지 못하게). 코드마다 시도 5번.
_CODE_LATEST = """
SELECT id, token_hmac, attempts FROM auth_token
WHERE user_id = %s AND purpose = 'login_code' AND consumed_at IS NULL AND expires_at > clock_timestamp()
  AND attempts < %s
ORDER BY created_at DESC, id LIMIT %s
FOR UPDATE
"""
# T-54 (N4): 요청한 브라우저의 쿠키(challenge)가 맞는 코드만
_CODE_LATEST_CHAL = """
SELECT id, token_hmac, attempts FROM auth_token
WHERE user_id = %s AND purpose = 'login_code' AND consumed_at IS NULL AND expires_at > clock_timestamp()
  AND attempts < %s AND challenge_hmac = %s
ORDER BY created_at DESC, id LIMIT %s
FOR UPDATE
"""
_CODE_HAS_CHAL = """
SELECT 1 FROM auth_token
WHERE user_id = %s AND purpose = 'login_code' AND consumed_at IS NULL AND expires_at > clock_timestamp()
  AND attempts < %s AND challenge_hmac = %s
LIMIT 1
"""
_INVITE_INSERT = """
INSERT INTO invite (id, token_hmac, expires_at, max_uses, created_by, note)
VALUES (%s, %s, clock_timestamp() + make_interval(secs => %s), %s, %s, %s)
"""
_INVITE_USE = """
UPDATE invite SET used = used + 1
WHERE token_hmac = %s AND used < max_uses AND expires_at > clock_timestamp() AND revoked_at IS NULL
RETURNING id
"""
_INVITE_PEEK = """
SELECT id FROM invite
WHERE token_hmac = %s AND used < max_uses AND expires_at > clock_timestamp() AND revoked_at IS NULL
"""
_INVITE_RELEASE = "UPDATE invite SET used = GREATEST(used - 1, 0) WHERE id = %s"
_INVITE_LIST = """
SELECT id, created_at, expires_at, max_uses, used, note, revoked_at FROM invite ORDER BY created_at DESC LIMIT 200
"""
_INVITE_REVOKE = "UPDATE invite SET revoked_at = clock_timestamp() WHERE id = %s AND revoked_at IS NULL"
_CODE_OK = "UPDATE auth_token SET consumed_at = clock_timestamp(), attempts = attempts + 1 WHERE id = %s"
_CODE_BAD = """
UPDATE auth_token SET attempts = attempts + 1,
    consumed_at = CASE WHEN attempts + 1 >= %s THEN clock_timestamp() ELSE consumed_at END
WHERE id = %s
"""
_TOKEN_PURGE = "DELETE FROM auth_token WHERE expires_at < now() - interval '1 day'"
# T-56 (N2): 알려진 기기 쿠키의 계정 시대(epoch) — 비밀번호 해시가 바뀌면 (변경·재설정) 앞서 준 쿠키가 모두 무효
_USER_PW_BY_HMAC = "SELECT password_hash FROM app_user WHERE email_hmac = %s"
# T-56 (N2): 움직이는 창의 조각마다 (그 조각이 창에서 빠지기까지 남은 초, 수) — 가장 오래된 것부터
_RATE_BUCKETS_SINCE = """
SELECT extract(epoch FROM (window_start + make_interval(secs => %s) - clock_timestamp()))::float8, count
FROM rate_counter
WHERE key = %s AND window_start > to_timestamp(floor(extract(epoch FROM clock_timestamp()) / %s) * %s)
                                   - make_interval(secs => %s)
ORDER BY window_start
"""
# T-52: 아직 쓸 수 있는 같은 용도 토큰 수와 가장 최근 토큰 시각 (확인 메일 10분에 한 번)
_TOKEN_RECENT = """
SELECT count(*) FILTER (WHERE consumed_at IS NULL AND expires_at > clock_timestamp()),
       extract(epoch FROM (clock_timestamp() - max(created_at)))::float8
FROM auth_token WHERE user_id = %s AND purpose = %s
"""

_SESSION_INSERT = """
INSERT INTO session (id, user_id, token_hmac, expires_at, ua_hash, created_via)
VALUES (%s, %s, %s, clock_timestamp() + make_interval(secs => %s), %s, %s)
RETURNING id, user_id, created_at, last_seen_at, expires_at, auth_at, created_via
"""
# 쓸 수 있는 세션이면 last_seen_at 을 지금으로 (유휴 시간 제한) — 만료·폐기·유휴 초과면 0 행.
_SESSION_LOOKUP = """
UPDATE session s SET last_seen_at = clock_timestamp()
WHERE s.token_hmac = %s AND s.revoked_at IS NULL AND s.expires_at > clock_timestamp()
  AND s.last_seen_at > clock_timestamp() - make_interval(secs => %s)
RETURNING s.id, s.user_id, s.created_at, s.last_seen_at, s.expires_at, s.auth_at, s.created_via
"""
_SESSION_REVOKE = "UPDATE session SET revoked_at = clock_timestamp() WHERE id = %s AND revoked_at IS NULL"
_SESSION_REVOKE_USER = """
UPDATE session SET revoked_at = clock_timestamp()
WHERE user_id = %s AND revoked_at IS NULL AND (%s::uuid IS NULL OR id <> %s::uuid)
"""
# T-53: 사용자마다 활성 세션은 가장 최근 N 개 — 넘는 것과 이미 폐기된 것은 지운다 (로그인을 되풀이해도 행이 끝없이
# 늘지 않음)
_SESSION_TRIM_USER = """
DELETE FROM session WHERE user_id = %s AND (revoked_at IS NOT NULL OR expires_at < clock_timestamp() OR id IN (
    SELECT id FROM session WHERE user_id = %s AND revoked_at IS NULL
    ORDER BY created_at DESC, id DESC OFFSET %s))
"""
_SESSION_REAUTH = "UPDATE session SET auth_at = clock_timestamp() WHERE id = %s AND revoked_at IS NULL"
_SESSION_PURGE = """
DELETE FROM session WHERE expires_at < now() - interval '1 day'
   OR (revoked_at IS NOT NULL AND revoked_at < now() - interval '1 day')
"""

# 고정 창 횟수 세기: 창 시작 = floor(epoch / 창) * 창 (DB 시계)
_RATE_ADD = """
INSERT INTO rate_counter (key, window_start, count, last_at)
VALUES (%s, to_timestamp(floor(extract(epoch FROM clock_timestamp()) / %s) * %s), %s, clock_timestamp())
ON CONFLICT (key, window_start) DO UPDATE
SET count = rate_counter.count + EXCLUDED.count, last_at = clock_timestamp()
"""
_RATE_STATE = """
SELECT
    COALESCE(sum(count) FILTER (
        WHERE window_start = to_timestamp(floor(extract(epoch FROM clock_timestamp()) / %s) * %s)), 0)::int,
    COALESCE(sum(count), 0)::int,
    max(last_at),
    extract(epoch FROM (clock_timestamp() - max(last_at)))::float8
FROM rate_counter
WHERE key = %s AND window_start >= to_timestamp(floor(extract(epoch FROM clock_timestamp()) / %s) * %s)
                                   - make_interval(secs => %s)
"""
_RATE_RESET = "DELETE FROM rate_counter WHERE key = %s"
_RATE_KEY_LOCK = "SELECT pg_advisory_xact_lock(%s, hashtext(%s))"
_RATE_LOCK_CLASS = 0x0A03_0053
# 예약 돌려주기: 가장 최근 창의 수를 하나 줄인다 (0 아래로는 안 감)
# T-53: UPDATE 자체에도 ``count > 0`` (동시에 돌려주면 하위 질의는 같은 행을 고르지만, 행 잠금 뒤 다시 확인하는 조건이
# 0 아래로 내려가는 것을 막음 — 예전에는 음수 → CHECK 위반 → 500)
_RATE_RELEASE = """
UPDATE rate_counter SET count = count - 1
WHERE (key, window_start) = (SELECT key, window_start FROM rate_counter WHERE key = %s AND count > 0
                             ORDER BY window_start DESC LIMIT 1)
  AND count > 0
"""
# T-53: 움직이는 창 (예: 하루 = 지금부터 24시간 전까지). 조각(bucket) 창으로 더하고, 창 시작이 (지금 조각 - 범위 + 조각)
# 이후인 조각을 모두 더한다 — 자정에 한꺼번에 풀리지 않는다.
_RATE_SUM_SINCE = """
SELECT COALESCE(sum(count), 0)::int,
       extract(epoch FROM (clock_timestamp() - max(last_at)))::float8
FROM rate_counter
WHERE key = %s AND window_start > to_timestamp(floor(extract(epoch FROM clock_timestamp()) / %s) * %s)
                                   - make_interval(secs => %s)
"""
_RATE_PURGE = "DELETE FROM rate_counter WHERE window_start < now() - interval '3 days'"
# T-52 보존 기간: 계정·보안 감사 기록 (project_id 없음) 은 180일
_AUDIT_RETENTION = """
DELETE FROM audit WHERE project_id IS NULL AND at < now() - make_interval(days => %s)
  AND split_part(action, '.', 1) = ANY(%s::text[])
"""
# 계정을 지우면 그 계정의 감사 기록에서 사용자 id 와 이메일 HMAC 을 지운다 (익명화)
_AUDIT_ANONYMISE = """
UPDATE audit SET user_id = NULL, detail = detail - 'email_hmac'
WHERE project_id IS NULL AND (user_id = %s OR detail->>'email_hmac' = %s)
"""
_OUTBOX_INSERT = """
INSERT INTO mail_outbox (id, purpose, kind, payload_enc) VALUES (%s, %s, %s, %s)
"""
_OUTBOX_CLAIM = """
UPDATE mail_outbox SET locked_until = clock_timestamp() + make_interval(secs => %s)
WHERE id IN (SELECT id FROM mail_outbox
             WHERE next_attempt_at <= clock_timestamp() AND (locked_until IS NULL OR locked_until < clock_timestamp())
             ORDER BY next_attempt_at, created_at FOR UPDATE SKIP LOCKED LIMIT %s)
RETURNING id, purpose, kind, payload_enc, attempts
"""
_OUTBOX_DONE = "DELETE FROM mail_outbox WHERE id = %s"
_OUTBOX_RETRY = """
UPDATE mail_outbox SET attempts = attempts + 1, locked_until = NULL, last_error = %s,
    next_attempt_at = clock_timestamp() + make_interval(secs => %s)
WHERE id = %s
RETURNING attempts
"""
_OUTBOX_PURGE = "DELETE FROM mail_outbox WHERE created_at < now() - interval '1 day'"
_OUTBOX_COUNT = "SELECT count(*) FROM mail_outbox"

_PROJECT_COUNT_OWNER = "SELECT count(*) FROM project WHERE owner_id = %s"
_OWNER_LOCK = "SELECT pg_advisory_xact_lock(%s, hashtext(%s))"
_OWNER_OF_PROJECT = "SELECT owner_id FROM project WHERE id = %s"
_JOBS_ACTIVE_OWNER = """
SELECT count(*) FILTER (WHERE j.status IN ('queued', 'running')), count(*) FILTER (WHERE j.status = 'running')
FROM job j JOIN project p ON p.id = j.project_id
WHERE p.owner_id = %s AND j.status IN ('queued', 'running')
"""
_QUEUE_LENGTH = "SELECT count(*) FROM job WHERE status = 'queued'"
# T-55 (F7): 소유자의 지난 24시간 작업 실행 시간 합 (초; 실행 중이면 지금까지)
_JOB_RUNTIME_OWNER = """
SELECT COALESCE(sum(extract(epoch FROM (COALESCE(j.finished_at, now()) - j.started_at))), 0)::float8
FROM job j JOIN project p ON p.id = j.project_id
WHERE p.owner_id = %s AND j.started_at IS NOT NULL AND COALESCE(j.finished_at, now()) > now() - interval '1 day'
"""
# F10: 사용자 한도는 대기(queued) 작업 수로 센다 (실행 중 수는 claim 의 jobs_running 이 따로 막는다).
# T-52: 업로드 읽기(ingest) 작업은 따로 센다 — (ingest 대기 수, 그 밖의 대기 수).
_JOBS_QUEUED_OWNER = """
SELECT count(*) FILTER (WHERE j.kind = %s), count(*) FILTER (WHERE j.kind <> %s)
FROM job j JOIN project p ON p.id = j.project_id
WHERE p.owner_id = %s AND j.status = 'queued'
"""
INGEST_KIND = "ingest"  # server.data.INGEST_JOB 과 같은 이름
QUEUE_ALERT = "alert.queue_length"

# 저장 바이트: store.storage 의 _USAGE_OWNER·_USAGE_SITE (T-55: 회계 함수 하나와 같은 쿼리)
_SITE_COUNTS = """
SELECT (SELECT count(*) FROM app_user WHERE status = 'active')::int,
       (SELECT count(*) FROM app_user WHERE status = 'pending_verification')::int,
       (SELECT count(*) FROM app_user WHERE status = 'disabled')::int,
       (SELECT count(*) FROM project)::int,
       (SELECT count(*) FROM job WHERE created_at > now() - interval '1 day')::int,
       (SELECT count(*) FROM job WHERE status = 'queued')::int,
       (SELECT count(*) FROM job WHERE status = 'running')::int
"""
_AUDIT_SECURITY = """
SELECT id, project_id, at, action, detail, user_id FROM audit
WHERE project_id IS NULL AND split_part(action, '.', 1) = ANY(%s::text[])
ORDER BY at DESC, id DESC LIMIT %s
"""
_AUDIT_INSERT_USER = """
INSERT INTO audit (id, project_id, action, detail, user_id) VALUES (%s, NULL, %s, %s::jsonb, %s)
"""


# ---------------------------------------------------------------------------
# 보조
# ---------------------------------------------------------------------------


def _uuid(value: Any, what: str) -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    if isinstance(value, str):
        try:
            return uuid.UUID(value)
        except ValueError:
            pass
    raise InvalidArgument(f"{what} 는 uuid 여야 함")


def _hex64(value: Any, what: str) -> str:
    if not isinstance(value, str) or _HEX64.match(value) is None:
        raise InvalidArgument(f"{what} 는 16진수 64자여야 함")
    return value


def _seconds(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 400 * 86400:
        raise InvalidArgument(f"{what} 는 양의 초 (최대 400일) 여야 함")
    return float(value)


def check_email(email: Any) -> str:
    """정규화된 이메일 (서버가 소문자·NFKC·앞뒤 공백 제거를 이미 함) 의 기본 형식 검사."""
    if not isinstance(email, str) or not 3 <= len(email) <= MAX_EMAIL_LEN or email.count("@") != 1 \
            or email != email.strip() or email != email.lower() or any(c.isspace() or ord(c) < 32 for c in email):
        raise InvalidArgument("email 형식이 올바르지 않음")
    return email


def _check_display_name(name: Any) -> str | None:
    if name is None:
        return None
    if not isinstance(name, str) or len(name) > MAX_DISPLAY_NAME_LEN or "\x00" in name:
        raise InvalidArgument(f"display_name 은 {MAX_DISPLAY_NAME_LEN}자 이하의 문자열")
    return name or None


@dataclass(frozen=True)
class JobLimits:
    """작업 넣기 한도 (T-50; 서버가 사용자별 기본값과 관리자 재정의로 계산해 넘긴다)."""

    owner_id: uuid.UUID
    max_active: int  # F10: 대기(queued) 중인 작업 수의 한도 (이름은 예전 그대로; 실행 중 수는 claim 이 따로 막음)
    max_per_day: int
    # T-52: 사이트 전체 대기열 길이는 받아들이는 규칙이 아니다 — 넘으면 관리자 알림(감사 기록 alert.queue_length)만.
    max_queue: int | None = None
    max_ingest_queued: int = 3  # T-52: 업로드 읽기(ingest) 작업의 사용자별 대기 한도 (분석 작업과 따로)
    # T-55 (F7): 사용자마다 움직이는 24시간에 작업 실행 시간 합 (초; 벽시계 — 작업 하위 프로세스 하나가 코어 하나).
    # 넘으면 새 작업을 거부 (job_runtime_quota). None = 한도 없음.
    max_runtime_s_day: int | None = None


@dataclass(frozen=True)
class StorageLimits:
    """업로드 저장 한도 (T-52; 확인과 넣기를 한 트랜잭션·잠금 아래에서)."""

    owner_id: uuid.UUID
    max_owner_bytes: int
    max_site_bytes: int


_SITE_STORAGE_LOCK_KEY = 0x0A03_0054


@dataclass(frozen=True)
class RateState:
    """고정 창 횟수: current = 지금 창, recent = 지금 창 + 바로 앞 창 (보수적인 미끄럼 창 근사), last_age_s = 마지막
    기록 뒤 지난 초 (기록 없음 → None)."""

    current: int
    recent: int
    last_age_s: float | None


class AccountsMixin:
    """Store 에 섞는다 (self._tx, self._json, self._audit, self.keystore 를 쓴다)."""

    _server_key_cache: DataKey | None = None  # Store.__init__ 이 객체마다 None 으로 둔다 (키 저장소마다 다름)
    _server_key_lock = threading.Lock()

    # -- 서버 키 -----------------------------------------------------------------

    def _server_key(self, cur) -> DataKey:
        cached = self._server_key_cache
        if cached is not None:
            return cached
        with self._server_key_lock:
            if self._server_key_cache is not None:
                return self._server_key_cache
            cur.execute(_SITE_GET, (SERVER_KEY_SETTING,))
            row = cur.fetchone()
            recorded = None if row is None else row[0]
            try:
                raw = self.keystore.get(SERVER_KEY_NAME)
            except KeyUnavailable:
                raw = None
            if raw is None:
                if recorded is not None:
                    raise ServerKeyUnavailable("계정 모드의 서버 키(__server__)를 키 저장소에서 찾을 수 없음 — 키 저장소 "
                                               "설정을 확인 (새 키를 만들지 않음: 이메일을 읽을 수도 찾을 수도 없게 됨)")
                cur.execute(_USER_ANY)
                if cur.fetchone() is not None:
                    raise ServerKeyUnavailable("계정이 있는데 서버 키 기록이 없음 (데이터베이스와 키 저장소가 맞지 않음)")
                raw = new_key_bytes()
                try:
                    self.keystore.create(SERVER_KEY_NAME, raw)
                except KeyExists:
                    raw = self.keystore.get(SERVER_KEY_NAME)
            key = DataKey(SERVER_KEY_NAME, raw)  # type: ignore[arg-type]
            if recorded is None:
                cur.execute(_SITE_PUT_IF_ABSENT, (SERVER_KEY_SETTING, json.dumps(key.key_id.hex())))
                cur.execute(_SITE_GET, (SERVER_KEY_SETTING,))
                recorded = cur.fetchone()[0]
            if not isinstance(recorded, str) or not hmac.compare_digest(recorded, key.key_id.hex()):
                raise ServerKeyUnavailable("키 저장소의 서버 키(__server__)가 데이터베이스에 기록된 키와 다름")
            self._server_key_cache = key
            return key

    def check_server_key(self) -> None:
        """계정 모드 시작 검사: 서버 키를 열 수 있는지 (없으면 처음이면 만든다). 못 쓰면 ServerKeyUnavailable."""
        with self._tx() as cur:
            self._server_key(cur)

    def email_hmac(self, email: str) -> str:
        """정규화된 이메일의 조회용 HMAC (16진수 64자). 감사 기록의 사용자 표시에도 쓴다."""
        email = check_email(email)
        with self._tx() as cur:
            return self._server_key(cur).mac(MAC_EMAIL, email)

    def _seal_user(self, key: DataKey, user_id: uuid.UUID, column: str, text: str) -> bytes:
        return key.seal(text.encode("utf-8"), aad(SERVER_KEY_NAME, "app_user", user_id, column))  # type: ignore[arg-type]

    def _open_user(self, key: DataKey, user_id: uuid.UUID, column: str, env: Any) -> str:
        data = key.open(bytes(env), aad(SERVER_KEY_NAME, "app_user", user_id, column),  # type: ignore[arg-type]
                        f"app_user.{column} {user_id}")
        return data.decode("utf-8")

    def _user_from_row(self, cur, row) -> User:
        key = self._server_key(cur)
        uid = row[0]
        email = self._open_user(key, uid, "email", row[1])
        name = None if row[2] is None else self._open_user(key, uid, "display_name", row[2])
        return User(uid, email, name, row[3], row[4], row[5], row[6], row[7], dict(row[8] or {}), row[9], row[10],
                    row[11])

    # -- 사이트 설정 ---------------------------------------------------------------

    def get_site_setting(self, key: str, default: Any = None) -> Any:
        if not isinstance(key, str) or _SETTING_KEY.match(key) is None:
            raise InvalidArgument("설정 이름 형식이 올바르지 않음")
        with self._tx() as cur:
            cur.execute(_SITE_GET, (key,))
            row = cur.fetchone()
        return default if row is None else row[0]

    def set_site_setting(self, key: str, value: Any, *, user_id: Any = None) -> None:
        if not isinstance(key, str) or _SETTING_KEY.match(key) is None or key == SERVER_KEY_SETTING:
            raise InvalidArgument("바꿀 수 없는 설정 이름")
        value_json = self._json(value, "value")
        with self._tx() as cur:
            cur.execute(_SITE_PUT, (key, value_json))
            self._audit(cur, None, "admin.site_setting", {"key": key}, _opt(user_id))

    # -- 사용자 --------------------------------------------------------------------

    def create_user(self, email: str, *, password_hash: str | None = None, display_name: str | None = None,
                    terms_version: str | None = None, max_users: int | None = None,
                    max_pending: int | None = None) -> tuple[User, bool]:
        """대기(pending_verification) 계정을 만든다. 같은 이메일이 이미 있으면 (그 계정, False) — 아무것도 바꾸지 않는다.
        ``max_users`` 를 주면 확인한 계정 수가 이미 그만큼이면 QuotaExceeded("site_user_cap") (T-52: 확인한 계정만 셈).
        ``max_pending`` 을 주면 확인하지 않은 계정 수가 이미 그만큼일 때 T-53: 가장 오래된 대기 계정(프로젝트 없음)을
        지우고 (감사 기록 accounts.pending_evicted) 새 계정을 만든다 — 지울 것이 없으면 QuotaExceeded("pending_cap").
        T-52: API 의 가입은 비밀번호를 받지 않는다 (password_hash 는 백업·시험용으로만 남김). T-53: API 의 가입은 약관
        동의(terms_version)와 표시 이름도 기록하지 않는다 — 확인 화면에서 (``verify_email_token``)."""
        email = check_email(email)
        name = _check_display_name(display_name)
        if password_hash is not None and (not isinstance(password_hash, str) or not password_hash.startswith("$argon2id$")):
            raise InvalidArgument("password_hash 는 Argon2id 해시여야 함")
        if terms_version is not None and (not isinstance(terms_version, str)
                                          or re.match(r"^[0-9a-f]{16}$", terms_version) is None):
            raise InvalidArgument("terms_version 형식이 올바르지 않음")
        uid = uuid.uuid4()
        with self._tx() as cur:
            key = self._server_key(cur)
            mac = key.mac(MAC_EMAIL, email)
            cur.execute(_USER_BY_HMAC, (mac,))
            row = cur.fetchone()
            if row is not None:
                return self._user_from_row(cur, row), False
            if max_users is not None or max_pending is not None:
                cur.execute(_USERS_LOCK, (_USERS_LOCK_KEY,))
            if max_users is not None:
                cur.execute(_USER_COUNT)
                n = int(cur.fetchone()[0])
                if n >= max_users:
                    raise QuotaExceeded("site_user_cap", {"limit": max_users})
            if max_pending is not None:
                cur.execute(_PENDING_COUNT)
                over = int(cur.fetchone()[0]) - max_pending + 1
                evicted = 0
                for _ in range(max(0, over)):
                    cur.execute(_USER_EVICT_OLDEST_PENDING)
                    if cur.fetchone() is None:
                        break
                    evicted += 1
                if evicted < over:
                    raise QuotaExceeded("pending_cap", {"limit": max_pending})
                if evicted:
                    self._audit(cur, None, "accounts.pending_evicted", {"accounts": evicted, "limit": max_pending})
            cur.execute(_USER_INSERT, (uid, mac, self._seal_user(key, uid, "email", email),
                                       None if name is None else self._seal_user(key, uid, "display_name", name),
                                       password_hash, terms_version, terms_version))
            if cur.fetchone() is None:  # 동시에 같은 주소로 가입: 먼저 들어간 계정
                cur.execute(_USER_BY_HMAC, (mac,))
                return self._user_from_row(cur, cur.fetchone()), False
            self._audit(cur, None, "account.signup", {"email_hmac": mac}, uid)
            cur.execute(_USER_GET, (uid,))
            return self._user_from_row(cur, cur.fetchone()), True

    def count_users(self) -> int:
        """확인한 계정 수 (T-52: 사용자 수 한도의 기준)."""
        with self._tx() as cur:
            cur.execute(_USER_COUNT)
            return int(cur.fetchone()[0])

    def count_pending(self) -> int:
        with self._tx() as cur:
            cur.execute(_PENDING_COUNT)
            return int(cur.fetchone()[0])

    def get_user(self, user_id: Any) -> User:
        uid = _uuid(user_id, "user_id")
        with self._tx() as cur:
            cur.execute(_USER_GET, (uid,))
            row = cur.fetchone()
            if row is None:
                raise NotFound("계정 없음")
            return self._user_from_row(cur, row)

    def find_user(self, email: str) -> User | None:
        email = check_email(email)
        with self._tx() as cur:
            cur.execute(_USER_BY_HMAC, (self._server_key(cur).mac(MAC_EMAIL, email),))
            row = cur.fetchone()
            return None if row is None else self._user_from_row(cur, row)

    def list_users(self) -> list[User]:
        with self._tx() as cur:
            cur.execute(_USER_LIST)
            return [self._user_from_row(cur, r) for r in cur.fetchall()]

    def user_hmac(self, user_id: Any) -> str | None:
        uid = _uuid(user_id, "user_id")
        with self._tx() as cur:
            cur.execute(_USER_HMAC_OF, (uid,))
            row = cur.fetchone()
        return None if row is None else row[0]

    def activate_user(self, user_id: Any, *, make_admin: bool = False,
                      max_users: int | None = None) -> tuple[User, bool]:
        """대기 계정을 활성으로 (이미 활성이면 그대로). make_admin 이면 관리자로 (권한 출처 env). 반환 (계정, 바꿨는지).
        T-52: 소유자 없는 기존 프로젝트를 넘기지 않는다 (``python -m server.admin assign-orphans``). ``max_users`` 를 주면
        확인한 계정 수가 이미 그만큼일 때 QuotaExceeded("site_user_cap") (바꾸지 않음). 남은 확인 토큰은 못 쓰게 한다."""
        uid = _uuid(user_id, "user_id")
        with self._tx() as cur:
            return self._activate(cur, uid, make_admin, max_users)

    def _activate(self, cur, uid: uuid.UUID, make_admin: bool, max_users: int | None) -> tuple[User, bool]:
        cur.execute(_USERS_LOCK, (_USERS_LOCK_KEY,))
        cur.execute(_USER_STATUS_OF, (uid,))
        row = cur.fetchone()
        if row is None:
            raise NotFound("계정 없음")
        if row[0] == "pending_verification" and max_users is not None:
            cur.execute(_USER_COUNT)
            if int(cur.fetchone()[0]) >= max_users:
                raise QuotaExceeded("site_user_cap", {"limit": max_users})
        cur.execute(_USER_ACTIVATE, (bool(make_admin), bool(make_admin), uid))
        changed = cur.fetchone() is not None
        cur.execute(_USER_GET, (uid,))
        account = self._user_from_row(cur, cur.fetchone())
        if changed:
            cur.execute(_VERIFY_TOKENS_RETIRE, (uid,))
            self._audit(cur, None, "account.verify", {"role": account.role}, uid)
        return account, changed

    def verify_email_token(self, token_hmac: str, *, is_admin_email=None, max_users: int | None = None,
                           terms_version: str | None = None, display_name: str | None = None,
                           expect_user: Any = None) -> tuple[User, bool] | None:
        """T-52: 이메일 확인 토큰을 쓰고 (한 번만) 대기 계정을 활성으로 — 한 트랜잭션. 맞는 토큰이 없으면 None.
        ``is_admin_email(email) -> bool`` 이 참이면 관리자(env). 사용자 수 한도에 닿았으면 QuotaExceeded("site_user_cap")
        이고 토큰은 쓰지 않은 채로 남는다 (정원이 나면 같은 링크로 다시). 반환 (계정, 이번에 활성이 되었는지).
        T-53: ``terms_version`` 을 주면 확인하는 지금 약관 동의를 기록하고 표시 이름을 ``display_name`` 으로 (None 이면
        지움 — 가입 때 남이 적어 둔 이름을 쓰지 않음). ``expect_user`` 를 주면 토큰의 주인이 그 사용자가 아닐 때 토큰을
        쓰지 않고 None."""
        if terms_version is not None and (not isinstance(terms_version, str)
                                          or re.match(r"^[0-9a-f]{16}$", terms_version) is None):
            raise InvalidArgument("terms_version 형식이 올바르지 않음")
        name = _check_display_name(display_name)
        expect = None if expect_user is None else _uuid(expect_user, "expect_user")
        with self._tx() as cur:
            cur.execute(_VERIFY_FIND, (_hex64(token_hmac, "token_hmac"),))
            row = cur.fetchone()
            if row is None or (expect is not None and row[1] != expect):
                return None
            cur.execute(_USER_GET, (row[1],))
            urow = cur.fetchone()
            if urow is None:
                return None
            pending = self._user_from_row(cur, urow)
            make_admin = pending.status == "pending_verification" and bool(is_admin_email and is_admin_email(pending.email))
            account, changed = self._activate(cur, pending.id, make_admin, max_users)
            cur.execute(_TOKEN_CONSUME_ID, (row[0],))
            if terms_version is not None:
                key = self._server_key(cur)
                cur.execute(_USER_CONFIRM_TERMS, (terms_version, None if name is None else self._seal_user(
                    key, account.id, "display_name", name), account.id))
                self._audit(cur, None, "account.terms_accepted", {"terms_version": terms_version}, account.id)
                cur.execute(_USER_GET, (account.id,))
                account = self._user_from_row(cur, cur.fetchone())
            return account, changed

    def set_user_role(self, user_id: Any, role: str, *, source: str | None, by: Any = None,
                      action: str = "admin.user_role") -> bool:
        """관리자 권한 주기·빼기 (T-52: python -m server.admin, ADMIN_EMAILS 해제). 바뀌었으면 True (감사 기록)."""
        uid = _uuid(user_id, "user_id")
        if role not in USER_ROLES or source not in (None, "env", "cli") or (role == "user") != (source is None):
            raise InvalidArgument("role·source 가 올바르지 않음")
        with self._tx() as cur:
            cur.execute(_USER_SET_ROLE, (role, source, uid, role))
            changed = cur.fetchone() is not None
            if changed:
                self._audit(cur, None, action, {"target": str(uid), "role": role, "source": source}, _opt(by))
            return changed

    def env_admins(self) -> list[User]:
        """ADMIN_EMAILS 로 관리자가 된 계정들 (다음 시작 때 목록에서 빠졌으면 해제)."""
        with self._tx() as cur:
            cur.execute(_ENV_ADMINS)
            return [self._user_from_row(cur, r) for r in cur.fetchall()]

    def count_orphan_projects(self) -> int:
        with self._tx() as cur:
            cur.execute(_ORPHAN_COUNT)
            return int(cur.fetchone()[0])

    def _assign_orphans(self, cur, admin_id: uuid.UUID, by: Any = None) -> int:
        cur.execute(_ASSIGN_ORPHANS, (admin_id,))
        moved = len(cur.fetchall())
        self._audit(cur, None, "accounts.assign_orphans", {"projects": moved, "target": str(admin_id)},
                    _opt(by) or admin_id)
        return moved

    def assign_orphan_projects(self, user_id: Any) -> int:
        """T-52: 소유자 없는 프로젝트(launch·local 시절)를 이 활성 관리자에게 넘긴다 (운영자가 CLI 로만; 감사 기록).
        관리자가 아니거나 활성이 아니면 InvalidArgument. 반환: 넘긴 수."""
        uid = _uuid(user_id, "user_id")
        with self._tx() as cur:
            cur.execute(_USER_GET, (uid,))
            row = cur.fetchone()
            if row is None:
                raise NotFound("계정 없음")
            target = self._user_from_row(cur, row)
            if target.role != "admin" or target.status != "active":
                raise InvalidArgument("소유자 없는 프로젝트는 활성 관리자에게만 넘길 수 있음")
            return self._assign_orphans(cur, uid)

    def set_password_hash(self, user_id: Any, password_hash: str | None) -> None:
        uid = _uuid(user_id, "user_id")
        if password_hash is not None and (not isinstance(password_hash, str) or not password_hash.startswith("$argon2id$")):
            raise InvalidArgument("password_hash 는 Argon2id 해시여야 함")
        with self._tx() as cur:
            cur.execute(_USER_SET_PASSWORD, (password_hash, uid))
            if cur.fetchone() is None:
                raise NotFound("계정 없음")

    def set_display_name(self, user_id: Any, display_name: str | None) -> User:
        uid = _uuid(user_id, "user_id")
        name = _check_display_name(display_name)
        with self._tx() as cur:
            self._site_guard(cur)  # type: ignore[attr-defined]  # T-56 (N1): 507 보호
            key = self._server_key(cur)
            cur.execute(_USER_SET_NAME, (None if name is None else self._seal_user(key, uid, "display_name", name), uid))
            if cur.fetchone() is None:
                raise NotFound("계정 없음")
            cur.execute(_USER_GET, (uid,))
            return self._user_from_row(cur, cur.fetchone())

    def set_user_status(self, user_id: Any, status: str, *, expected: str, by: Any = None) -> bool:
        """status 를 바꾼다 (지금 상태가 expected 일 때만; 바꿨으면 True). 관리자의 사용 중지·재개용."""
        uid = _uuid(user_id, "user_id")
        if status not in ("active", "disabled") or expected not in ("active", "disabled"):
            raise InvalidArgument("status 는 active 또는 disabled")
        with self._tx() as cur:
            cur.execute(_USER_SET_STATUS, (status, uid, expected))
            changed = cur.fetchone() is not None
            if changed:
                self._audit(cur, None, "admin.user_status", {"target": str(uid), "status": status}, _opt(by))
                if status == "disabled":
                    cur.execute(_SESSION_REVOKE_USER, (uid, None, None))
            return changed

    def set_quota_overrides(self, user_id: Any, overrides: dict[str, int], *, by: Any = None) -> None:
        uid = _uuid(user_id, "user_id")
        if not isinstance(overrides, dict) or any(
                not isinstance(k, str) or isinstance(v, bool) or not isinstance(v, int) or v < 0
                for k, v in overrides.items()):
            raise InvalidArgument("quota 재정의는 {이름: 0 이상의 정수}")
        with self._tx() as cur:
            cur.execute(_USER_SET_QUOTAS, (canonical_json(overrides), uid))
            if cur.fetchone() is None:
                raise NotFound("계정 없음")
            self._audit(cur, None, "admin.user_quotas", {"target": str(uid), "keys": sorted(overrides)}, _opt(by))

    def touch_login(self, user_id: Any) -> None:
        with self._tx() as cur:
            cur.execute(_USER_TOUCH_LOGIN, (_uuid(user_id, "user_id"),))

    def delete_user(self, user_id: Any) -> str:
        """계정 행을 지운다 (세션·토큰은 함께 지워짐). 프로젝트가 남아 있으면 거부한다 (먼저 delete_project).
        감사 기록에는 사용자 id 와 이메일 HMAC 만 남는다. 반환: 이메일 HMAC."""
        uid = _uuid(user_id, "user_id")
        with self._tx() as cur:
            cur.execute(_PROJECT_COUNT_OWNER, (uid,))
            if int(cur.fetchone()[0]) > 0:
                raise StoreError("계정에 프로젝트가 남아 있어 지울 수 없음 (프로젝트를 먼저 지움)")
            cur.execute(_USER_DELETE, (uid,))
            row = cur.fetchone()
            if row is None:
                raise NotFound("계정 없음")
            # T-52: 이 계정의 감사 기록을 익명화 (사용자 id·이메일 HMAC 을 지움); 삭제 기록 자체도 식별자 없이
            cur.execute(_AUDIT_ANONYMISE, (uid, row[0]))
            self._audit(cur, None, "account.delete", {})
            return row[0]

    def purge_unverified(self, max_age_s: float, *, audit_days: int = 180) -> int:
        """확인하지 않은 채 max_age_s 초가 지난 대기 계정을 지운다 (프로젝트는 만들 수 없으므로 없음). 함께: 지난 토큰·
        세션·횟수, 하루 넘은 메일 대기열, T-52: audit_days(기본 180)일 지난 계정·보안 감사 기록."""
        age = _seconds(max_age_s, "max_age_s")
        if isinstance(audit_days, bool) or not isinstance(audit_days, int) or audit_days < 1:
            raise InvalidArgument("audit_days 는 1 이상의 정수")
        with self._tx() as cur:
            cur.execute(_USER_PURGE_PENDING, (age,))
            n = len(cur.fetchall())
            if n:
                self._audit(cur, None, "accounts.purge_unverified", {"accounts": n})
            cur.execute(_TOKEN_PURGE)
            cur.execute(_SESSION_PURGE)
            cur.execute(_RATE_PURGE)
            cur.execute(_OUTBOX_PURGE)
            cur.execute(_AUDIT_RETENTION, (audit_days, SECURITY_AUDIT_PREFIXES))
            return n

    # -- 일회용 토큰·코드 ---------------------------------------------------------

    def create_token(self, user_id: Any, purpose: str, token_hmac: str, ttl_s: float, *,
                     token_id: uuid.UUID | None = None, retire: bool = True,
                     challenge_hmac: str | None = None) -> uuid.UUID:
        """새 토큰. token_hmac 은 서버가 만든 HMAC(pepper) 16진수. ``retire`` (기본) 면 같은 용도의 앞선 토큰은 못 쓰게
        된다. T-52: 이메일 확인 토큰은 retire=False — 다시 가입·다시 보내기가 주소 주인이 받은 링크를 없애지 않는다.
        토큰에는 비밀번호를 싣지 않는다 (T-52: 가입은 비밀번호를 받지 않음)."""
        uid = _uuid(user_id, "user_id")
        if purpose not in TOKEN_PURPOSES:
            raise InvalidArgument("purpose 가 올바르지 않음")
        tid = token_id or uuid.uuid4()
        with self._tx() as cur:
            if retire:
                cur.execute(_TOKEN_RETIRE, (uid, purpose))
            cur.execute(_TOKEN_INSERT, (tid, uid, purpose, _hex64(token_hmac, "token_hmac"), _seconds(ttl_s, "ttl_s"),
                                        None, None if challenge_hmac is None else _hex64(challenge_hmac,
                                                                                         "challenge_hmac")))
        return tid

    def token_recent(self, user_id: Any, purpose: str) -> tuple[int, float | None]:
        """(아직 쓸 수 있는 같은 용도 토큰 수, 가장 최근 토큰을 만든 뒤 지난 초 또는 None)."""
        uid = _uuid(user_id, "user_id")
        if purpose not in TOKEN_PURPOSES:
            raise InvalidArgument("purpose 가 올바르지 않음")
        with self._tx() as cur:
            cur.execute(_TOKEN_RECENT, (uid, purpose))
            n, age = cur.fetchone()
        return int(n), None if age is None else max(0.0, float(age))

    def consume_token(self, purpose: str, token_hmac: str) -> uuid.UUID | None:
        """맞고 만료되지 않았고 아직 쓰지 않은 토큰이면 쓴 것으로 표시하고 사용자 id (한 번만). 아니면 None."""
        if purpose not in ("verify_email", "reset_password"):
            raise InvalidArgument("purpose 가 올바르지 않음")
        with self._tx() as cur:
            cur.execute(_TOKEN_CONSUME, (_hex64(token_hmac, "token_hmac"), purpose))
            row = cur.fetchone()
        return None if row is None else row[0]

    def peek_token(self, purpose: str, token_hmac: str) -> uuid.UUID | None:
        """consume_token 과 같은 조건으로 사용자 id 만 본다 (쓰지 않음; 새 비밀번호 검사 뒤 consume)."""
        if purpose not in ("verify_email", "reset_password"):
            raise InvalidArgument("purpose 가 올바르지 않음")
        with self._tx() as cur:
            cur.execute(_TOKEN_PEEK, (_hex64(token_hmac, "token_hmac"), purpose))
            row = cur.fetchone()
        return None if row is None else row[0]

    def check_login_code(self, user_id: Any, code_hmac_of, max_attempts: int, *, latest: int = 3,
                         challenge_hmac: str | None = None) -> bool:
        """사용자의 쓸 수 있는 가장 최근 로그인 코드 ``latest`` (T-53: 3) 개와 대조한다. ``code_hmac_of(token_id) ->
        16진수`` 는 서버가 그 토큰 id 로 계산한 HMAC. 맞는 코드가 있으면 그것을 쓴 것으로 하고 True. 없으면 대조한 코드마다
        시도 횟수 +1 (max_attempts 에 닿은 코드는 폐기)."""
        uid = _uuid(user_id, "user_id")
        if isinstance(latest, bool) or not isinstance(latest, int) or not 1 <= latest <= 10:
            raise InvalidArgument("latest 는 1~10")
        with self._tx() as cur:
            if challenge_hmac is None:
                cur.execute(_CODE_LATEST, (uid, int(max_attempts), latest))
            else:  # T-54 (N4): 그 브라우저의 코드만 (다른 브라우저의 틀린 시도는 주인의 코드를 건드리지 않음)
                cur.execute(_CODE_LATEST_CHAL, (uid, int(max_attempts), _hex64(challenge_hmac, "challenge_hmac"), latest))
            rows = cur.fetchall()
            for row in rows:
                if hmac.compare_digest(code_hmac_of(row[0]), row[1]):
                    cur.execute(_CODE_OK, (row[0],))
                    cur.execute(_TOKEN_RETIRE, (uid, "login_code"))  # 로그인했으면 남은 코드도 못 쓰게
                    return True
            for row in rows:
                cur.execute(_CODE_BAD, (max_attempts, row[0]))
            return False

    def retire_tokens(self, user_id: Any, purpose: str) -> None:
        """T-56 (N2): 사용자의 같은 용도 토큰을 모두 못 쓰게 한다 (재설정을 마친 뒤 남은 재설정 링크)."""
        uid = _uuid(user_id, "user_id")
        if purpose not in TOKEN_PURPOSES:
            raise InvalidArgument("purpose 가 올바르지 않음")
        with self._tx() as cur:
            cur.execute(_TOKEN_RETIRE, (uid, purpose))

    def device_epoch(self, email_hmac: str) -> str:
        """T-56 (N2·N7): 알려진 기기 쿠키에 넣는 계정 시대 — 비밀번호 해시의 SHA-256 앞 16자 (해시가 바뀌면 = 비밀번호
        변경·재설정 → 바뀜). 계정이 없거나 비밀번호가 없으면 ``"-"``. 해시 자체는 밖으로 내지 않는다."""
        import hashlib

        with self._tx() as cur:
            cur.execute(_USER_PW_BY_HMAC, (_hex64(email_hmac, "email_hmac"),))
            row = cur.fetchone()
        if row is None or row[0] is None:
            return "-"
        return hashlib.sha256(row[0].encode("utf-8")).hexdigest()[:16]

    def has_code_challenge(self, user_id: Any, challenge_hmac: str, max_attempts: int) -> bool:
        """T-54 (N4): 이 브라우저(challenge)로 요청한 쓸 수 있는 코드가 있는지 (시도 횟수를 건드리지 않음)."""
        uid = _uuid(user_id, "user_id")
        with self._tx() as cur:
            cur.execute(_CODE_HAS_CHAL, (uid, int(max_attempts), _hex64(challenge_hmac, "challenge_hmac")))
            return cur.fetchone() is not None

    # -- 초대 (T-54 N8) -------------------------------------------------------------
    def create_invite(self, token_hmac: str, max_uses: int, ttl_s: float, created_by: Any = None,
                      note: str | None = None) -> uuid.UUID:
        if isinstance(max_uses, bool) or not isinstance(max_uses, int) or not 1 <= max_uses <= 10000:
            raise InvalidArgument("max_uses 는 1~10000")
        if note is not None and (not isinstance(note, str) or len(note) > 100):
            raise InvalidArgument("note 는 100자까지")
        iid = uuid.uuid4()
        with self._tx() as cur:
            cur.execute(_INVITE_INSERT, (iid, _hex64(token_hmac, "token_hmac"), _seconds(ttl_s, "ttl_s"), max_uses,
                                         None if created_by is None else _uuid(created_by, "created_by"), note))
        self.audit_user("invite.create", {"invite_id": str(iid), "max_uses": max_uses, "ttl_s": int(ttl_s)},
                        created_by)
        return iid

    def use_invite(self, token_hmac: str) -> uuid.UUID | None:
        """쓸 수 있는 초대면 한 번 쓴 것으로 세고 (원자적) id, 아니면 None."""
        with self._tx() as cur:
            cur.execute(_INVITE_USE, (_hex64(token_hmac, "token_hmac"),))
            row = cur.fetchone()
        return None if row is None else row[0]

    def peek_invite(self, token_hmac: str) -> bool:
        with self._tx() as cur:
            cur.execute(_INVITE_PEEK, (_hex64(token_hmac, "token_hmac"),))
            return cur.fetchone() is not None

    def release_invite(self, invite_id: Any) -> None:
        with self._tx() as cur:
            cur.execute(_INVITE_RELEASE, (_uuid(invite_id, "invite_id"),))

    def list_invites(self) -> list[dict]:
        with self._tx() as cur:
            cur.execute(_INVITE_LIST)
            return [{"id": str(r[0]), "created_at": r[1].isoformat(), "expires_at": r[2].isoformat(),
                     "max_uses": r[3], "used": r[4], "note": r[5],
                     "revoked": r[6] is not None} for r in cur.fetchall()]

    def revoke_invite(self, invite_id: Any) -> bool:
        with self._tx() as cur:
            cur.execute(_INVITE_REVOKE, (_uuid(invite_id, "invite_id"),))
            return cur.rowcount == 1

    # -- 세션 ----------------------------------------------------------------------

    def create_session(self, user_id: Any, token_hmac: str, absolute_s: float, ua_hash: str | None,
                       via: str | None = None, *, max_active: int | None = None) -> Session:
        """via (T-52): 세션을 만든 방법 (verify_email | password | code | reset | password_change | reauth).
        max_active (T-53): 주면 이 사용자의 활성 세션을 가장 최근 그 수만 남기고 (더 오래된 것은 지움 = 로그아웃),
        폐기·만료된 세션 행도 지운다 — 로그인을 되풀이해도 세션 행이 끝없이 늘지 않는다."""
        uid = _uuid(user_id, "user_id")
        if via is not None and (not isinstance(via, str) or re.match(r"^[a-z_]{1,32}$", via) is None):
            raise InvalidArgument("via 형식이 올바르지 않음")
        if max_active is not None and (isinstance(max_active, bool) or not isinstance(max_active, int) or max_active < 1):
            raise InvalidArgument("max_active 는 1 이상의 정수")
        with self._tx() as cur:
            cur.execute(_SESSION_INSERT, (uuid.uuid4(), uid, _hex64(token_hmac, "token_hmac"),
                                          _seconds(absolute_s, "absolute_s"),
                                          None if ua_hash is None else _hex64(ua_hash, "ua_hash"), via))
            session = Session(*cur.fetchone())
            if max_active is not None:
                cur.execute(_SESSION_TRIM_USER, (uid, uid, max_active))
            return session

    def count_sessions(self, user_id: Any) -> tuple[int, int]:
        """(활성 세션 수, 이 사용자의 세션 행 수) — 시험·관리용."""
        uid = _uuid(user_id, "user_id")
        with self._tx() as cur:
            cur.execute("SELECT count(*) FILTER (WHERE revoked_at IS NULL AND expires_at > clock_timestamp()), count(*) "
                        "FROM session WHERE user_id = %s", (uid,))
            a, b = cur.fetchone()
        return int(a), int(b)

    def lookup_session(self, token_hmac: str, idle_s: float) -> tuple[Session, User] | None:
        """쓸 수 있는 세션과 그 사용자 (마지막 사용 시각을 지금으로). 만료·폐기·유휴 초과면 None."""
        with self._tx() as cur:
            cur.execute(_SESSION_LOOKUP, (_hex64(token_hmac, "token_hmac"), _seconds(idle_s, "idle_s")))
            row = cur.fetchone()
            if row is None:
                return None
            session = Session(*row)
            cur.execute(_USER_GET, (session.user_id,))
            urow = cur.fetchone()
            if urow is None:
                return None
            return session, self._user_from_row(cur, urow)

    def revoke_session(self, session_id: Any) -> None:
        with self._tx() as cur:
            cur.execute(_SESSION_REVOKE, (_uuid(session_id, "session_id"),))

    def revoke_user_sessions(self, user_id: Any, *, except_session: Any = None) -> int:
        keep = None if except_session is None else _uuid(except_session, "session_id")
        with self._tx() as cur:
            cur.execute(_SESSION_REVOKE_USER, (_uuid(user_id, "user_id"), keep, keep))
            return cur.rowcount

    def mark_reauth(self, session_id: Any) -> None:
        with self._tx() as cur:
            cur.execute(_SESSION_REAUTH, (_uuid(session_id, "session_id"),))

    # -- 횟수 세기 -------------------------------------------------------------------

    def rate_add(self, key: str, window_s: int, n: int = 1) -> RateState:
        """key 의 지금 창에 n 을 더하고 상태를 돌려준다 (한 트랜잭션)."""
        key, window = self._rate_args(key, window_s)
        if isinstance(n, bool) or not isinstance(n, int) or n < 0:
            raise InvalidArgument("n 은 0 이상의 정수")
        with self._tx() as cur:
            cur.execute(_RATE_ADD, (key, window, window, n))
            return self._rate_state(cur, key, window)

    def rate_state(self, key: str, window_s: int) -> RateState:
        key, window = self._rate_args(key, window_s)
        with self._tx() as cur:
            return self._rate_state(cur, key, window)

    def rate_reset(self, key: str) -> None:
        key, _ = self._rate_args(key, 60)
        with self._tx() as cur:
            cur.execute(_RATE_RESET, (key,))

    def rate_reserve(self, keys: list[str], window_s: int, decide) -> Any:
        """T-52: 원자적 확인-예약. 키마다 권고 잠금(정렬한 순서)을 잡고 지금 상태(더하기 전)를 읽어
        ``decide([RateState, ...]) -> (예약할 키 목록, 결과)`` 를 같은 트랜잭션에서 부른 뒤, 돌려준 키들에 1 을 더하고
        결과를 돌려준다. 동시에 들어온 요청들이 같은 상태를 보고 모두 통과하는 일이 없다 (로그인 실패 수의 경쟁)."""
        checked = [self._rate_args(k, window_s)[0] for k in keys]
        window = self._rate_args(checked[0] if checked else "x", window_s)[1]
        with self._tx() as cur:
            for k in sorted(set(checked)):
                cur.execute(_RATE_KEY_LOCK, (_RATE_LOCK_CLASS, k))
            states = [self._rate_state(cur, k, window) for k in checked]
            reserve, result = decide(states)
            for k in reserve:
                if k not in checked:
                    raise InvalidArgument("예약할 키는 keys 안에 있어야 함")
                cur.execute(_RATE_ADD, (k, window, window, 1))
            return result

    def rate_release(self, key: str) -> None:
        """rate_reserve 로 더한 1 을 돌려준다 (가장 최근 창에서; 0 아래로 가지 않음 — T-53: UPDATE 조건에도)."""
        key, _ = self._rate_args(key, 60)
        with self._tx() as cur:
            cur.execute(_RATE_RELEASE, (key,))

    def rate_add_moving(self, key: str, span_s: int = 86400, bucket_s: int = 3600, n: int = 1) -> RateState:
        """T-53: 움직이는 창. key 의 지금 조각(bucket_s)에 n 을 더하고, 지난 span_s 초(조각 단위) 동안의 합을
        ``current`` (= ``recent``) 로 돌려준다. 하루 한도를 자정에 한꺼번에 풀지 않는다."""
        key, bucket = self._rate_args(key, bucket_s)
        if isinstance(n, bool) or not isinstance(n, int) or n < 0:
            raise InvalidArgument("n 은 0 이상의 정수")
        span = self._span(span_s, bucket)
        with self._tx() as cur:
            cur.execute(_RATE_ADD, (key, bucket, bucket, n))
            return self._rate_moving(cur, key, span, bucket)

    def rate_state_moving(self, key: str, span_s: int = 86400, bucket_s: int = 3600) -> RateState:
        key, bucket = self._rate_args(key, bucket_s)
        span = self._span(span_s, bucket)
        with self._tx() as cur:
            return self._rate_moving(cur, key, span, bucket)

    def rate_moving_retry(self, key: str, below: int, span_s: int = 86400, bucket_s: int = 3600) -> int:
        """T-56 (N2): 움직이는 창의 합이 ``below`` 아래로 내려가기까지 남은 초 (지금 이미 아래면 0). 가장 오래된 조각부터
        창에서 빠지는 시각을 따라간다 — ``Retry-After`` 를 실제 값으로."""
        key, bucket = self._rate_args(key, bucket_s)
        span = self._span(span_s, bucket)
        with self._tx() as cur:
            cur.execute(_RATE_BUCKETS_SINCE, (span, key, bucket, bucket, span))
            rows = [(float(a), int(n)) for a, n in cur.fetchall()]
        total = sum(n for _a, n in rows)
        if total < below:
            return 0
        for left, n in rows:
            total -= n
            if total < below:
                return max(1, int(left) + 1)
        return 0

    @staticmethod
    def _span(span_s: Any, bucket: int) -> int:
        if isinstance(span_s, bool) or not isinstance(span_s, int) or not bucket <= span_s <= 7 * 86400 \
                or span_s % bucket:
            raise InvalidArgument("span_s 는 조각 길이의 배수 (최대 7일)")
        return span_s

    @staticmethod
    def _rate_moving(cur, key: str, span: int, bucket: int) -> RateState:
        cur.execute(_RATE_SUM_SINCE, (key, bucket, bucket, span))
        total, age = cur.fetchone()
        return RateState(int(total), int(total), None if age is None else max(0.0, float(age)))

    # -- 메일 대기열 (T-52) -------------------------------------------------------------

    def outbox_put(self, purpose: str, kind: str, message: dict[str, str]) -> uuid.UUID:
        """메일 하나를 대기열에 넣는다. 받는 주소·본문은 서버 키로 봉투에 담는다 (평문으로 두지 않음)."""
        if purpose not in ("signup", "auth", "notice") or not isinstance(kind, str) \
                or re.match(r"^[a-z_]{1,32}$", kind) is None:
            raise InvalidArgument("purpose·kind 가 올바르지 않음")
        if not isinstance(message, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in message.items()):
            raise InvalidArgument("message 는 {문자열: 문자열}")
        mid = uuid.uuid4()
        data = canonical_json(message).encode("utf-8")
        with self._tx() as cur:
            key = self._server_key(cur)
            env = key.seal(data, aad(SERVER_KEY_NAME, "mail_outbox", mid, "payload"))  # type: ignore[arg-type]
            cur.execute(_OUTBOX_INSERT, (mid, purpose, kind, env))
        return mid

    def outbox_claim(self, limit: int = 10, lease_s: int = 120) -> list[tuple[uuid.UUID, str, dict[str, str], int]]:
        """보낼 때가 된 메일을 lease_s 초 동안 잠그고 [(id, kind, 메시지, 앞선 시도 수)] 로 돌려준다."""
        with self._tx() as cur:
            cur.execute(_OUTBOX_CLAIM, (lease_s, limit))
            rows = cur.fetchall()
            key = self._server_key(cur)
            out = []
            for mid, _purpose, kind, env, attempts in rows:
                data = key.open(bytes(env), aad(SERVER_KEY_NAME, "mail_outbox", mid, "payload"),  # type: ignore[arg-type]
                                f"mail_outbox {mid}")
                out.append((mid, kind, json.loads(data.decode("utf-8")), int(attempts)))
            return out

    def outbox_done(self, message_id: Any) -> None:
        with self._tx() as cur:
            cur.execute(_OUTBOX_DONE, (_uuid(message_id, "message_id"),))

    def outbox_retry(self, message_id: Any, error: str, delay_s: int, max_attempts: int) -> bool:
        """실패를 기록하고 delay_s 뒤 다시. max_attempts 에 닿으면 지우고 감사 기록 (False). 다시 할 것이면 True."""
        mid = _uuid(message_id, "message_id")
        err = re.sub(r"[^A-Za-z0-9_ .()-]", "", str(error))[:64]
        with self._tx() as cur:
            cur.execute(_OUTBOX_RETRY, (err, int(delay_s), mid))
            row = cur.fetchone()
            if row is None:
                return False
            if int(row[0]) >= max_attempts:
                cur.execute(_OUTBOX_DONE, (mid,))
                self._audit(cur, None, "alert.mail_failed", {"attempts": int(row[0]), "error": err})
                return False
            return True

    def outbox_length(self) -> int:
        with self._tx() as cur:
            cur.execute(_OUTBOX_COUNT)
            return int(cur.fetchone()[0])

    @staticmethod
    def _rate_args(key: Any, window_s: Any) -> tuple[str, int]:
        if not isinstance(key, str) or _RATE_KEY.match(key) is None:
            raise InvalidArgument("횟수 키 형식이 올바르지 않음")
        if isinstance(window_s, bool) or not isinstance(window_s, int) or not 1 <= window_s <= 7 * 86400:
            raise InvalidArgument("창 길이는 1초~7일의 정수")
        return key, window_s

    @staticmethod
    def _rate_state(cur, key: str, window: int) -> RateState:
        cur.execute(_RATE_STATE, (window, window, key, window, window, window))
        row = cur.fetchone()
        return RateState(int(row[0]), int(row[1]), None if row[3] is None else max(0.0, float(row[3])))

    # -- 한도·사용량 ----------------------------------------------------------------

    @staticmethod
    def _lock_owner(cur, owner: uuid.UUID) -> None:
        cur.execute(_OWNER_LOCK, (_OWNER_LOCK_CLASS, str(owner)))

    @staticmethod
    def _check_queued(cur, limits: JobLimits, n_new: int, kind: str | None = None) -> None:
        """F10: 사용자의 대기 작업 수 + 새로 넣을 수 ≤ 한도 (넘으면 job_quota; detail 에 한도·지금 대기·요청 수).
        T-52: 업로드 읽기(ingest)는 따로 센다 — ingest 는 max_ingest_queued, 그 밖은 max_active."""
        cur.execute(_JOBS_QUEUED_OWNER, (INGEST_KIND, INGEST_KIND, limits.owner_id))
        ingest, other = (int(x) for x in cur.fetchone())
        if kind == INGEST_KIND:
            if ingest + n_new > limits.max_ingest_queued:
                raise QuotaExceeded("job_quota", {"limit": limits.max_ingest_queued, "queued": ingest,
                                                  "requested": n_new, "kind": INGEST_KIND})
        elif other + n_new > limits.max_active:
            raise QuotaExceeded("job_quota", {"limit": limits.max_active, "queued": other, "requested": n_new})

    @staticmethod
    def _day_key(limits: JobLimits, kind: str | None) -> str:
        """오늘 넣은 작업 수의 키 (T-52: ingest 는 따로 — 분석을 많이 한 날에도 업로드는 됨; 한도는 같은 max_per_day)."""
        return f"{'ingest_day' if kind == INGEST_KIND else 'jobs_day'}:{limits.owner_id}"

    def _check_job_limits(self, cur, project_id: uuid.UUID, limits: JobLimits, n_new: int,
                          kind: str | None = None) -> None:
        cur.execute(_OWNER_OF_PROJECT, (project_id,))
        row = cur.fetchone()
        if row is None or row[0] != limits.owner_id:
            raise NotFound(f"프로젝트 없음: {project_id}")
        self._lock_owner(cur, limits.owner_id)
        self._check_queued(cur, limits, n_new, kind)
        day_key = self._day_key(limits, kind)
        state = self._rate_moving(cur, day_key, 86400, 3600)  # T-53: 지난 24시간 (움직이는 창)
        if state.current + n_new > limits.max_per_day:
            raise QuotaExceeded("job_day_quota", {"limit": limits.max_per_day, "used": state.current})
        self._check_runtime(cur, limits)
        if limits.max_queue is not None:
            # T-52: 다른 사용자들이 대기열을 채웠다고 이 사용자의 작업을 거부하지 않는다 — 기준을 넘으면 알림만
            # (한 시간에 한 번 감사 기록 alert.queue_length).
            cur.execute(_QUEUE_LENGTH)
            queued = int(cur.fetchone()[0])
            if queued + n_new > limits.max_queue:
                cur.execute(_RATE_ADD, ("alert:queue_length", 3600, 3600, 1))
                if self._rate_state(cur, "alert:queue_length", 3600).current == 1:
                    self._audit(cur, None, QUEUE_ALERT, {"limit": limits.max_queue, "queued": queued})
        cur.execute(_RATE_ADD, (day_key, 3600, 3600, n_new))

    @staticmethod
    def _check_runtime(cur, limits: JobLimits) -> None:
        """T-55 (F7): 하루 작업 실행 시간 예산 (넘으면 job_runtime_quota — 분·한도만)."""
        if limits.max_runtime_s_day is None:
            return
        cur.execute(_JOB_RUNTIME_OWNER, (limits.owner_id,))
        used = float(cur.fetchone()[0])
        if used >= limits.max_runtime_s_day:
            raise QuotaExceeded("job_runtime_quota", {"limit_s": int(limits.max_runtime_s_day), "used_s": int(used)})

    def check_job_capacity(self, project_id: Any, limits: JobLimits, n_new: int, kind: str | None = None) -> None:
        """작업 n_new 개를 넣을 수 있는지 미리 본다 (넣지 않음; 계획 실행이 한꺼번에 넣기 전에). 넘으면 QuotaExceeded.
        오늘 작업 수는 세지 않는다 (실제로 넣는 enqueue 가 센다)."""
        pid = _uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.execute(_OWNER_OF_PROJECT, (pid,))
            row = cur.fetchone()
            if row is None or row[0] != limits.owner_id:
                raise NotFound(f"프로젝트 없음: {pid}")
            self._check_queued(cur, limits, n_new, kind)
            state = self._rate_moving(cur, self._day_key(limits, kind), 86400, 3600)
            if state.current + n_new > limits.max_per_day:
                raise QuotaExceeded("job_day_quota", {"limit": limits.max_per_day, "used": state.current})
            self._check_runtime(cur, limits)

    def _check_storage(self, cur, project_id: uuid.UUID, limits: StorageLimits, n_bytes: int) -> None:
        """T-55: store.storage.StorageMixin._account 로 (예전 호출 호환; 한도는 주어진 StorageLimits)."""
        cur.execute(_OWNER_OF_PROJECT, (project_id,))
        row = cur.fetchone()
        if row is None or row[0] != limits.owner_id:
            raise NotFound(f"프로젝트 없음: {project_id}")
        self._account(cur, project_id, n_bytes, owner=limits.owner_id, limits=limits)  # type: ignore[attr-defined]

    def user_usage(self, user_id: Any) -> dict[str, int]:
        """사용자의 사용량: projects, stored_bytes (암호화된 저장 바이트), jobs_active (대기 + 실행 중), jobs_queued (F10:
        대기 — 한도 quotas.jobs_active 와 비교하는 수), jobs_running, jobs_today."""
        uid = _uuid(user_id, "user_id")
        with self._tx() as cur:
            projects, stored = self._owner_usage(cur, uid)  # type: ignore[attr-defined]
            cur.execute(_JOBS_ACTIVE_OWNER, (uid,))
            active, running = cur.fetchone()
            day = self._rate_moving(cur, f"jobs_day:{uid}", 86400, 3600)
            exports = self._rate_state(cur, f"exports:{uid}", 3600)
        written = self.written_today(uid)  # type: ignore[attr-defined]  # T-56 (N4)
        return {"projects": int(projects), "stored_bytes": int(stored), "jobs_active": int(active),
                "jobs_queued": int(active) - int(running), "jobs_running": int(running), "jobs_today": day.current,
                "exports_this_hour": exports.current, "written_bytes_today": written}

    def site_storage_bytes(self) -> int:
        with self._tx() as cur:
            return self._site_usage(cur)  # type: ignore[attr-defined]

    def site_usage(self) -> dict[str, int]:
        with self._tx() as cur:
            cur.execute(_SITE_COUNTS)
            active, pending, disabled, projects, jobs_day, queued, running = cur.fetchone()
            storage = self._site_usage(cur)  # type: ignore[attr-defined]
            signup = self._rate_moving(cur, "mail_day:signup", 86400, 3600)
            auth = self._rate_moving(cur, "mail_day:auth", 86400, 3600)
            cur.execute(_OUTBOX_COUNT)
            outbox = int(cur.fetchone()[0])
        return {"users_active": active, "users_pending": pending, "users_disabled": disabled, "projects": projects,
                "storage_bytes": storage, "jobs_last_24h": jobs_day, "jobs_queued": queued, "jobs_running": running,
                "mail_today": signup.current + auth.current, "mail_signup_today": signup.current,
                "mail_auth_today": auth.current, "mail_outbox": outbox}

    # -- 감사 기록 -------------------------------------------------------------------

    def audit_user(self, action: str, detail: dict[str, Any] | None = None, user_id: Any = None) -> None:
        """계정 관련 감사 기록 (project_id 없음). detail 에 이메일·토큰·코드·비밀번호를 넣지 않는다 (호출자 책임;
        이메일 대신 email_hmac)."""
        self.append_audit(action, detail or {}, None, user_id)

    def list_security_audit(self, limit: int = 100) -> list:
        from store.models import AuditEntry

        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise InvalidArgument("limit 은 1~1000")
        with self._tx() as cur:
            cur.execute(_AUDIT_SECURITY, (SECURITY_AUDIT_PREFIXES, limit))
            return [AuditEntry(r[0], r[1], r[2], r[3], r[4], r[5]) for r in cur.fetchall()]


def _opt(value: Any) -> uuid.UUID | None:
    return None if value is None else _uuid(value, "user_id")
