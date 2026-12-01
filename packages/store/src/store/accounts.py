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
_USER_COUNT = "SELECT count(*) FROM app_user WHERE status <> 'deleted'"
_USERS_LOCK = "SELECT pg_advisory_xact_lock(%s)"

_USER_INSERT = """
INSERT INTO app_user (id, email_hmac, email_enc, display_name_enc, password_hash, terms_version, terms_accepted_at)
VALUES (%s, %s, %s, %s, %s, %s, now())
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
    role = CASE WHEN %s THEN 'admin' ELSE role END
WHERE id = %s AND status = 'pending_verification'
RETURNING id
"""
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
_FIRST_ADMIN = """
SELECT id FROM app_user WHERE role = 'admin' AND status = 'active'
ORDER BY verified_at NULLS LAST, created_at, id LIMIT 1
"""
_ASSIGN_ORPHANS = "UPDATE project SET owner_id = %s WHERE owner_id IS NULL RETURNING id"

_TOKEN_RETIRE = """
UPDATE auth_token SET consumed_at = clock_timestamp()
WHERE user_id = %s AND purpose = %s AND consumed_at IS NULL
"""
_TOKEN_INSERT = """
INSERT INTO auth_token (id, user_id, purpose, token_hmac, expires_at, password_hash)
VALUES (%s, %s, %s, %s, clock_timestamp() + make_interval(secs => %s), %s)
"""
_VERIFY_CONSUME = """
UPDATE auth_token SET consumed_at = clock_timestamp()
WHERE token_hmac = %s AND purpose = 'verify_email' AND consumed_at IS NULL AND expires_at > clock_timestamp()
RETURNING user_id, password_hash
"""
_USER_SET_PASSWORD_IF_PENDING = """
UPDATE app_user SET password_hash = %s, updated_at = now() WHERE id = %s AND status = 'pending_verification'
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
_CODE_LATEST = """
SELECT id, token_hmac, attempts FROM auth_token
WHERE user_id = %s AND purpose = 'login_code' AND consumed_at IS NULL AND expires_at > clock_timestamp()
ORDER BY created_at DESC LIMIT 1
FOR UPDATE
"""
_CODE_OK = "UPDATE auth_token SET consumed_at = clock_timestamp(), attempts = attempts + 1 WHERE id = %s"
_CODE_BAD = """
UPDATE auth_token SET attempts = attempts + 1,
    consumed_at = CASE WHEN attempts + 1 >= %s THEN clock_timestamp() ELSE consumed_at END
WHERE id = %s
"""
_TOKEN_PURGE = "DELETE FROM auth_token WHERE expires_at < now() - interval '1 day'"

_SESSION_INSERT = """
INSERT INTO session (id, user_id, token_hmac, expires_at, ua_hash)
VALUES (%s, %s, %s, clock_timestamp() + make_interval(secs => %s), %s)
RETURNING id, user_id, created_at, last_seen_at, expires_at, auth_at
"""
# 쓸 수 있는 세션이면 last_seen_at 을 지금으로 (유휴 시간 제한) — 만료·폐기·유휴 초과면 0 행.
_SESSION_LOOKUP = """
UPDATE session s SET last_seen_at = clock_timestamp()
WHERE s.token_hmac = %s AND s.revoked_at IS NULL AND s.expires_at > clock_timestamp()
  AND s.last_seen_at > clock_timestamp() - make_interval(secs => %s)
RETURNING s.id, s.user_id, s.created_at, s.last_seen_at, s.expires_at, s.auth_at
"""
_SESSION_REVOKE = "UPDATE session SET revoked_at = clock_timestamp() WHERE id = %s AND revoked_at IS NULL"
_SESSION_REVOKE_USER = """
UPDATE session SET revoked_at = clock_timestamp()
WHERE user_id = %s AND revoked_at IS NULL AND (%s::uuid IS NULL OR id <> %s::uuid)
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
_RATE_PURGE = "DELETE FROM rate_counter WHERE window_start < now() - interval '3 days'"

_PROJECT_COUNT_OWNER = "SELECT count(*) FROM project WHERE owner_id = %s"
_OWNER_LOCK = "SELECT pg_advisory_xact_lock(%s, hashtext(%s))"
_OWNER_OF_PROJECT = "SELECT owner_id FROM project WHERE id = %s"
_JOBS_ACTIVE_OWNER = """
SELECT count(*) FILTER (WHERE j.status IN ('queued', 'running')), count(*) FILTER (WHERE j.status = 'running')
FROM job j JOIN project p ON p.id = j.project_id
WHERE p.owner_id = %s AND j.status IN ('queued', 'running')
"""
_QUEUE_LENGTH = "SELECT count(*) FROM job WHERE status = 'queued'"
# F10: 사용자 한도는 대기(queued) 작업 수로 센다 (실행 중 수는 claim 의 jobs_running 이 따로 막는다)
_JOBS_QUEUED_OWNER = """
SELECT count(*) FROM job j JOIN project p ON p.id = j.project_id
WHERE p.owner_id = %s AND j.status = 'queued'
"""

# 저장 바이트: 프로젝트에 딸린 큰 열들의 (암호화된) 바이트 합
_STORAGE_OWNER = """
WITH ps AS (SELECT id FROM project WHERE owner_id = %s)
SELECT (SELECT count(*) FROM ps)::bigint,
       (COALESCE((SELECT sum(octet_length(x.content)) FROM upload x JOIN ps ON ps.id = x.project_id), 0)
      + COALESCE((SELECT sum(octet_length(x.payload)) FROM snapshot x JOIN ps ON ps.id = x.project_id), 0)
      + COALESCE((SELECT sum(COALESCE(octet_length(x.result), 0) + octet_length(x.request))
                  FROM analysis_run x JOIN ps ON ps.id = x.project_id), 0)
      + COALESCE((SELECT sum(octet_length(x.body)) FROM doc x JOIN ps ON ps.id = x.project_id), 0)
      + COALESCE((SELECT sum(octet_length(x.entries)) FROM change_log x JOIN ps ON ps.id = x.project_id), 0)
      + COALESCE((SELECT sum(octet_length(x.result)) FROM job x JOIN ps ON ps.id = x.project_id), 0))::bigint
"""
_STORAGE_SITE = """
SELECT (COALESCE((SELECT sum(octet_length(content)) FROM upload), 0)
      + COALESCE((SELECT sum(octet_length(payload)) FROM snapshot), 0)
      + COALESCE((SELECT sum(COALESCE(octet_length(result), 0) + octet_length(request)) FROM analysis_run), 0)
      + COALESCE((SELECT sum(octet_length(body)) FROM doc), 0)
      + COALESCE((SELECT sum(octet_length(entries)) FROM change_log), 0)
      + COALESCE((SELECT sum(octet_length(result)) FROM job), 0))::bigint
"""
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
    max_queue: int | None = None  # 사이트 전체 대기열 길이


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

    def create_user(self, email: str, *, password_hash: str | None, display_name: str | None,
                    terms_version: str, max_users: int | None = None) -> tuple[User, bool]:
        """대기(pending_verification) 계정을 만든다. 같은 이메일이 이미 있으면 (그 계정, False) — 아무것도 바꾸지 않는다.
        ``max_users`` 를 주면 계정 수가 이미 그만큼이면 QuotaExceeded("site_user_cap")."""
        email = check_email(email)
        name = _check_display_name(display_name)
        if password_hash is not None and (not isinstance(password_hash, str) or not password_hash.startswith("$argon2id$")):
            raise InvalidArgument("password_hash 는 Argon2id 해시여야 함")
        if not isinstance(terms_version, str) or re.match(r"^[0-9a-f]{16}$", terms_version) is None:
            raise InvalidArgument("terms_version 형식이 올바르지 않음")
        uid = uuid.uuid4()
        with self._tx() as cur:
            key = self._server_key(cur)
            mac = key.mac(MAC_EMAIL, email)
            cur.execute(_USER_BY_HMAC, (mac,))
            row = cur.fetchone()
            if row is not None:
                return self._user_from_row(cur, row), False
            if max_users is not None:
                cur.execute(_USERS_LOCK, (_USERS_LOCK_KEY,))
                cur.execute(_USER_COUNT)
                n = int(cur.fetchone()[0])
                if n >= max_users:
                    raise QuotaExceeded("site_user_cap", {"limit": max_users})
            cur.execute(_USER_INSERT, (uid, mac, self._seal_user(key, uid, "email", email),
                                       None if name is None else self._seal_user(key, uid, "display_name", name),
                                       password_hash, terms_version))
            if cur.fetchone() is None:  # 동시에 같은 주소로 가입: 먼저 들어간 계정
                cur.execute(_USER_BY_HMAC, (mac,))
                return self._user_from_row(cur, cur.fetchone()), False
            self._audit(cur, None, "account.signup", {"email_hmac": mac}, uid)
            cur.execute(_USER_GET, (uid,))
            return self._user_from_row(cur, cur.fetchone()), True

    def count_users(self) -> int:
        with self._tx() as cur:
            cur.execute(_USER_COUNT)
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

    def activate_user(self, user_id: Any, *, make_admin: bool = False) -> tuple[User, int]:
        """대기 계정을 활성으로 (이미 활성이면 그대로). make_admin 이면 관리자로. 관리자가 되면 소유자 없는 기존
        프로젝트를 이 관리자에게 넘긴다 (같은 트랜잭션; 멱등). 반환 (계정, 넘긴 프로젝트 수)."""
        uid = _uuid(user_id, "user_id")
        with self._tx() as cur:
            cur.execute(_USER_ACTIVATE, (bool(make_admin), uid))
            changed = cur.fetchone() is not None
            cur.execute(_USER_GET, (uid,))
            row = cur.fetchone()
            if row is None:
                raise NotFound("계정 없음")
            account = self._user_from_row(cur, row)
            moved = 0
            if changed:
                self._audit(cur, None, "account.verify", {"role": account.role}, uid)
            if account.role == "admin" and account.status == "active":
                moved = self._assign_orphans(cur, uid)
            return account, moved

    def _assign_orphans(self, cur, admin_id: uuid.UUID) -> int:
        cur.execute(_ASSIGN_ORPHANS, (admin_id,))
        moved = len(cur.fetchall())
        if moved:
            self._audit(cur, None, "accounts.assign_orphans", {"projects": moved}, admin_id)
        return moved

    def assign_orphan_projects(self) -> tuple[uuid.UUID | None, int]:
        """소유자 없는 프로젝트(launch·local 시절)를 첫 관리자에게 넘긴다 (멱등; 관리자가 아직 없으면 (None, 0))."""
        with self._tx() as cur:
            cur.execute(_FIRST_ADMIN)
            row = cur.fetchone()
            if row is None:
                return None, 0
            return row[0], self._assign_orphans(cur, row[0])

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
            self._audit(cur, None, "account.delete", {"email_hmac": row[0]}, uid)
            return row[0]

    def purge_unverified(self, max_age_s: float) -> int:
        """확인하지 않은 채 max_age_s 초가 지난 대기 계정을 지운다 (프로젝트는 만들 수 없으므로 없음)."""
        age = _seconds(max_age_s, "max_age_s")
        with self._tx() as cur:
            cur.execute(_USER_PURGE_PENDING, (age,))
            n = len(cur.fetchall())
            if n:
                self._audit(cur, None, "accounts.purge_unverified", {"accounts": n})
            cur.execute(_TOKEN_PURGE)
            cur.execute(_SESSION_PURGE)
            cur.execute(_RATE_PURGE)
            return n

    # -- 일회용 토큰·코드 ---------------------------------------------------------

    def create_token(self, user_id: Any, purpose: str, token_hmac: str, ttl_s: float, *,
                     token_id: uuid.UUID | None = None, password_hash: str | None = None) -> uuid.UUID:
        """새 토큰 (같은 용도의 앞선 토큰은 못 쓰게 됨). token_hmac 은 서버가 만든 HMAC(pepper) 16진수.
        password_hash: verify_email 토큰에만 — 그 토큰으로 확인할 때 계정에 들어갈 비밀번호 해시."""
        uid = _uuid(user_id, "user_id")
        if purpose not in TOKEN_PURPOSES:
            raise InvalidArgument("purpose 가 올바르지 않음")
        if password_hash is not None and (purpose != "verify_email" or not isinstance(password_hash, str)
                                          or not password_hash.startswith("$argon2id$")):
            raise InvalidArgument("password_hash 는 verify_email 토큰의 Argon2id 해시만")
        tid = token_id or uuid.uuid4()
        with self._tx() as cur:
            cur.execute(_TOKEN_RETIRE, (uid, purpose))
            cur.execute(_TOKEN_INSERT, (tid, uid, purpose, _hex64(token_hmac, "token_hmac"), _seconds(ttl_s, "ttl_s"),
                                        password_hash))
        return tid

    def consume_token(self, purpose: str, token_hmac: str) -> uuid.UUID | None:
        """맞고 만료되지 않았고 아직 쓰지 않은 토큰이면 쓴 것으로 표시하고 사용자 id (한 번만). 아니면 None."""
        if purpose not in ("verify_email", "reset_password"):
            raise InvalidArgument("purpose 가 올바르지 않음")
        with self._tx() as cur:
            cur.execute(_TOKEN_CONSUME, (_hex64(token_hmac, "token_hmac"), purpose))
            row = cur.fetchone()
        return None if row is None else row[0]

    def consume_verify_token(self, token_hmac: str) -> uuid.UUID | None:
        """이메일 확인 토큰을 쓴다 (한 번만). 토큰에 가입 때의 비밀번호 해시가 있으면 (계정이 아직 대기일 때) 그 해시를
        계정에 넣는다 (같은 트랜잭션). 반환: 사용자 id 또는 None."""
        with self._tx() as cur:
            cur.execute(_VERIFY_CONSUME, (_hex64(token_hmac, "token_hmac"),))
            row = cur.fetchone()
            if row is None:
                return None
            cur.execute(_USER_SET_PASSWORD_IF_PENDING, (row[1], row[0]))
            return row[0]

    def peek_token(self, purpose: str, token_hmac: str) -> uuid.UUID | None:
        """consume_token 과 같은 조건으로 사용자 id 만 본다 (쓰지 않음; 새 비밀번호 검사 뒤 consume)."""
        if purpose not in ("verify_email", "reset_password"):
            raise InvalidArgument("purpose 가 올바르지 않음")
        with self._tx() as cur:
            cur.execute(_TOKEN_PEEK, (_hex64(token_hmac, "token_hmac"), purpose))
            row = cur.fetchone()
        return None if row is None else row[0]

    def check_login_code(self, user_id: Any, code_hmac_of, max_attempts: int) -> bool:
        """사용자의 가장 최근 로그인 코드와 대조한다. ``code_hmac_of(token_id) -> 16진수`` 는 서버가 그 토큰 id 로
        계산한 HMAC. 맞으면 코드를 쓴 것으로 하고 True. 틀리면 시도 횟수 +1 (max_attempts 에 닿으면 코드 폐기)."""
        uid = _uuid(user_id, "user_id")
        with self._tx() as cur:
            cur.execute(_CODE_LATEST, (uid,))
            row = cur.fetchone()
            if row is None or row[2] >= max_attempts:
                return False
            ok = hmac.compare_digest(code_hmac_of(row[0]), row[1])
            if ok:
                cur.execute(_CODE_OK, (row[0],))
            else:
                cur.execute(_CODE_BAD, (max_attempts, row[0]))
            return ok

    # -- 세션 ----------------------------------------------------------------------

    def create_session(self, user_id: Any, token_hmac: str, absolute_s: float, ua_hash: str | None) -> Session:
        uid = _uuid(user_id, "user_id")
        with self._tx() as cur:
            cur.execute(_SESSION_INSERT, (uuid.uuid4(), uid, _hex64(token_hmac, "token_hmac"),
                                          _seconds(absolute_s, "absolute_s"),
                                          None if ua_hash is None else _hex64(ua_hash, "ua_hash")))
            return Session(*cur.fetchone())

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
    def _check_queued(cur, limits: JobLimits, n_new: int) -> None:
        """F10: 사용자의 대기 작업 수 + 새로 넣을 수 ≤ 한도 (넘으면 job_quota; detail 에 한도·지금 대기·요청 수)."""
        cur.execute(_JOBS_QUEUED_OWNER, (limits.owner_id,))
        queued = int(cur.fetchone()[0])
        if queued + n_new > limits.max_active:
            raise QuotaExceeded("job_quota", {"limit": limits.max_active, "queued": queued, "requested": n_new})

    def _check_job_limits(self, cur, project_id: uuid.UUID, limits: JobLimits, n_new: int) -> None:
        cur.execute(_OWNER_OF_PROJECT, (project_id,))
        row = cur.fetchone()
        if row is None or row[0] != limits.owner_id:
            raise NotFound(f"프로젝트 없음: {project_id}")
        self._lock_owner(cur, limits.owner_id)
        self._check_queued(cur, limits, n_new)
        day_key = f"jobs_day:{limits.owner_id}"
        state = self._rate_state(cur, day_key, 86400)
        if state.current + n_new > limits.max_per_day:
            raise QuotaExceeded("job_day_quota", {"limit": limits.max_per_day, "used": state.current})
        if limits.max_queue is not None:
            cur.execute(_QUEUE_LENGTH)
            queued = int(cur.fetchone()[0])
            if queued + n_new > limits.max_queue:
                raise QuotaExceeded("queue_full", {"limit": limits.max_queue})
        cur.execute(_RATE_ADD, (day_key, 86400, 86400, n_new))

    def check_job_capacity(self, project_id: Any, limits: JobLimits, n_new: int) -> None:
        """작업 n_new 개를 넣을 수 있는지 미리 본다 (넣지 않음; 계획 실행이 한꺼번에 넣기 전에). 넘으면 QuotaExceeded.
        오늘 작업 수는 세지 않는다 (실제로 넣는 enqueue 가 센다)."""
        pid = _uuid(project_id, "project_id")
        with self._tx() as cur:
            cur.execute(_OWNER_OF_PROJECT, (pid,))
            row = cur.fetchone()
            if row is None or row[0] != limits.owner_id:
                raise NotFound(f"프로젝트 없음: {pid}")
            self._check_queued(cur, limits, n_new)
            state = self._rate_state(cur, f"jobs_day:{limits.owner_id}", 86400)
            if state.current + n_new > limits.max_per_day:
                raise QuotaExceeded("job_day_quota", {"limit": limits.max_per_day, "used": state.current})

    def user_usage(self, user_id: Any) -> dict[str, int]:
        """사용자의 사용량: projects, stored_bytes (암호화된 저장 바이트), jobs_active (대기 + 실행 중), jobs_queued (F10:
        대기 — 한도 quotas.jobs_active 와 비교하는 수), jobs_running, jobs_today."""
        uid = _uuid(user_id, "user_id")
        with self._tx() as cur:
            cur.execute(_STORAGE_OWNER, (uid,))
            projects, stored = cur.fetchone()
            cur.execute(_JOBS_ACTIVE_OWNER, (uid,))
            active, running = cur.fetchone()
            day = self._rate_state(cur, f"jobs_day:{uid}", 86400)
            exports = self._rate_state(cur, f"exports:{uid}", 3600)
        return {"projects": int(projects), "stored_bytes": int(stored), "jobs_active": int(active),
                "jobs_queued": int(active) - int(running), "jobs_running": int(running), "jobs_today": day.current, "exports_this_hour": exports.current}

    def site_storage_bytes(self) -> int:
        with self._tx() as cur:
            cur.execute(_STORAGE_SITE)
            return int(cur.fetchone()[0])

    def site_usage(self) -> dict[str, int]:
        with self._tx() as cur:
            cur.execute(_SITE_COUNTS)
            active, pending, disabled, projects, jobs_day, queued, running = cur.fetchone()
            cur.execute(_STORAGE_SITE)
            storage = int(cur.fetchone()[0])
            mail = self._rate_state(cur, "mail_site_day", 86400)
        return {"users_active": active, "users_pending": pending, "users_disabled": disabled, "projects": projects,
                "storage_bytes": storage, "jobs_last_24h": jobs_day, "jobs_queued": queued, "jobs_running": running,
                "mail_today": mail.current}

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
