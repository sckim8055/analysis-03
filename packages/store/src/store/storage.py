"""저장 용량 회계 (T-55 F1): 사용자 탓으로 돌릴 수 있는 바이트를 쓰는 모든 저장소 메서드가 거치는 **한 함수**
``StorageMixin._account``.

규칙
- 프로젝트에 딸린 행(프로젝트·업로드·스냅숏·변경 기록·문서·분석 실행·작업·감사 기록)을 넣거나 키우는 메서드는 같은
  트랜잭션에서 쓰기 **전에** ``_account(cur, project_id, 더할 바이트)`` 를 부른다. 소유자별 권고 잠금 아래에서 그 소유자의
  지금 사용량을 데이터베이스에서 재고 (``_USAGE_OWNER``), 사용량 + 더할 바이트가 한도를 넘으면 ``QuotaExceeded
  ("storage_quota")`` — 서버는 413. 잠금은 트랜잭션이 끝날 때까지 쥐므로 동시에 써도 한도를 넘지 않는다.
- 사용량 = 소유자의 행마다 (가변 길이 열의 ``pg_column_size`` 합 + 행마다 ``ROW_OVERHEAD_BYTES``). ``pg_column_size`` 는
  실제로 저장된 크기(압축·TOAST 뒤)이며 값을 풀지 않고 잰다. 내 계정 화면의 사용량도 같은 쿼리다 (보이는 값 = 막는 값).
- ``soft=True``: 크기가 묶인 시스템 쓰기 (작업·실행 오류 ≤ ``SOFT_WRITE_MAX``, 감사 기록) — 사용량에는 들어가지만
  한도로 거절하지 않는다 (한도를 넘은 사용자의 작업이 실패로 끝나지 못하고 "실행 중" 에 머무는 일이 없게).
- 정책 (``StoragePolicy``) 은 데이터베이스의 사이트 설정 ``storage_policy`` 에 있다 (서버가 계정 모드로 시작할 때 쓰고,
  launch·local 모드로 시작하면 지운다). 그래서 API·무거운 계산 하위 프로세스·워커·작업 하위 프로세스가 모두 같은 규칙을
  따른다 (프로세스마다 넘겨 주는 것을 잊을 수 없음). 정책이 없거나 소유자가 없는 프로젝트(로컬 모드)는 한도 없음.
- T-56 (N4) 하루 쓰기 예산: 업로드·스냅숏·변경 기록·문서 쓰기 (``daily=True``) 는 소유자마다 움직이는 24시간에 쓴 바이트를
  (지운 자료도 그대로) ``rate_counter`` 의 ``write_day:<소유자>`` 에 KiB 단위로 센다. 합 + 더할 바이트가 저장 한도 ×
  ``WRITE_BUDGET_FACTOR`` (3) 를 넘으면 ``QuotaExceeded("daily_write_quota")`` (413, ``retry_after``·``reset_at``) —
  올리고 지우기를 되풀이해 데이터베이스를 잠깐씩 키우는 일(초당 40 MB)을 하루 몫으로 묶는다.
- T-56 (N1) 계정 수준 행 (project_id 없는 감사 기록): 사용자가 일으키는 계정 감사 기록은 모두 ``_audit_account`` 한
  곳을 지난다 (Store.append_audit 의 project_id 없는 길 = audit_user). 주체(사용자 id, 없으면 이메일 HMAC, 둘 다 없으면
  "anon") × 종류(action) 마다 움직이는 24시간에 ``AUDIT_KIND_DAY`` (20) 행까지 새로 쓰고, 넘는 것은 그 주체·종류의
  "되풀이" 행 하나 (detail ``{"repeated": n}``) 의 수만 올린다 (거절하지 않음 — 로그인 실패 같은 보안 기록도 사라지지
  않고 세어짐). 사용자 id 가 없는 기록은 종류마다 사이트 전체 하루 ``AUDIT_ANON_KIND_DAY`` (2,000) 행 뒤로 사이트 전체
  되풀이 행 하나에 모은다. 사이트 저장 보호가 켜져 있으면 (507 상태) 새 행을 쓰지 않고 모두 되풀이 행으로.
  계정 수준 표(감사 기록 전체·세션·토큰·횟수·초대·메일 대기열·계정)도 사이트 사용량 (``_USAGE_SITE``) 에 든다.
  모든 표의 규칙: ``TABLE_RULES`` (표 → 규칙; 시험이 스키마의 모든 표가 여기 있는지 봄).
- 사이트 보호: DB 볼륨의 여유 공간이 ``min_free_bytes`` 아래이거나 사이트 전체 저장 바이트가 ``site_bytes`` 를 넘으면
  모든 (soft 가 아닌) 쓰기를 ``QuotaExceeded("site_storage_low")`` (서버 507) 로 거절하고, 한 시간에 한 번 감사 기록
  ``alert.site_storage`` 를 남긴다. 두 값은 프로세스마다 ``SITE_CHECK_S`` 초 동안 기억한다 (매 쓰기마다 전체를 재지 않음).
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any

from store.errors import InvalidArgument, QuotaExceeded

log = logging.getLogger("store")

STORAGE_POLICY_SETTING = "storage_policy"
ROW_OVERHEAD_BYTES = 100  # 행마다 더하는 고정 크기 (머리글·고정 길이 열 몫; 아래 SQL 의 100 과 같아야 함)
SOFT_WRITE_MAX = 64 * 1024  # soft 쓰기 하나의 최대 크기 (이보다 크면 보통 쓰기처럼 한도를 본다)
POLICY_CACHE_S = 5.0
SITE_CHECK_S = 10.0
GIB = 1024 ** 3

# 프로젝트에 딸린 표 (사용량을 세는 표). project_id 열이 있는 표가 여기 없으면 시험이 실패한다.
ACCOUNTED_TABLES = ("project", "upload", "snapshot", "change_log", "doc", "analysis_run", "job", "audit")
# T-56 (N1): 사이트 사용량에 더하는 계정 수준 표 (행 전체 크기)
ACCOUNT_LEVEL_TABLES = ("app_user", "session", "auth_token", "rate_counter", "invite", "mail_outbox")
WRITE_BUDGET_FACTOR = 3  # T-56 (N4): 하루 쓰기 예산 = 저장 한도 × 3
AUDIT_KIND_DAY = 20  # 주체·종류마다 움직이는 24시간에 새로 쓰는 계정 감사 기록 행 수
AUDIT_ANON_KIND_DAY = 2000  # 사용자 id 없는 계정 감사 기록: 종류마다 사이트 전체 하루 행 수
AUDIT_CAP_EXEMPT = ("admin.", "invite.")  # 관리자만 일으키는 기록 (관리자 = 믿는 사람) 은 모으지 않음

# T-56 (N1 c): 스키마의 모든 표 → 규칙. owner = 소유자마다 회계 (storage_quota 한도), cap = 사용자마다 명시한 상한,
# retention = 보존 기간 + 전역 비율로 묶임, site = 사이트 설정 (운영자). 새 표를 더하면 여기 없을 때 시험이 실패한다.
TABLE_RULES: dict[str, tuple[str, str]] = {
    "project": ("owner", "_USAGE_OWNER (프로젝트 수 한도 + 저장 한도)"),
    "upload": ("owner", "_USAGE_OWNER"),
    "snapshot": ("owner", "_USAGE_OWNER"),
    "change_log": ("owner", "_USAGE_OWNER (스냅숏마다 500 연산)"),
    "doc": ("owner", "_USAGE_OWNER (종류마다 판 20개)"),
    "analysis_run": ("owner", "_USAGE_OWNER"),
    "job": ("owner", "_USAGE_OWNER (+ 하루 작업 수)"),
    "audit": ("cap", "프로젝트 행은 _USAGE_OWNER; 계정 행은 _audit_account — 주체·종류마다 하루 20 + 되풀이 행 1, "
                     "익명은 종류마다 사이트 하루 2,000 + 1; 180일 보존"),
    "app_user": ("cap", "확인한 계정 SITE_MAX_USERS, 확인 대기 SITE_MAX_PENDING (24시간 뒤 지움)"),
    "session": ("cap", "사용자마다 활성 MAX_SESSIONS (20) — 만들 때 넘는 것·폐기된 것을 지움; 만료 하루 뒤 지움"),
    "auth_token": ("cap", "메일 한도로 묶임 (받는 주소 하루 15 + 시간당 1, 가입 3) — 만료 하루 뒤 지움"),
    "rate_counter": ("retention", "키마다 (조각마다) 한 행, 3일 뒤 지움; 새 키는 요청 수(클라이언트 한도·Turnstile)에 묶임"),
    "invite": ("site", "관리자만 만듦"),
    "mail_outbox": ("retention", "메일 예산(하루 95)에 묶이고 하루 뒤 지움"),
    "site_setting": ("site", "고정 키 몇 개 (운영자·관리자)"),
    "worker_heartbeat": ("site", "워커마다 한 행"),
    "schema_migrations": ("site", "이전(migration) 번호"),
}

_OWNER_LOCK = "SELECT pg_advisory_xact_lock(%s, hashtext(%s))"
_OWNER_LOCK_CLASS = 0x0A03_0051  # store.accounts 와 같은 잠금 (프로젝트 수·작업 수 검사와 한 줄로)
_OWNER_OF_PROJECT = "SELECT owner_id FROM project WHERE id = %s"
_SITE_GET = "SELECT value FROM site_setting WHERE key = %s"
_SITE_PUT = """
INSERT INTO site_setting (key, value) VALUES (%s, %s::jsonb)
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()
"""
_SITE_DELETE = "DELETE FROM site_setting WHERE key = %s"
_OWNERS = "SELECT DISTINCT owner_id FROM project WHERE owner_id IS NOT NULL"
_DATA_DIRECTORY = "SELECT current_setting('data_directory')"

# 소유자의 (프로젝트 수, 사용 바이트, 관리자가 정한 저장 한도 또는 NULL)
_USAGE_OWNER = """
WITH ps AS (SELECT id FROM project WHERE owner_id = %s)
SELECT (SELECT count(*) FROM ps)::bigint,
 (COALESCE((SELECT sum(COALESCE(pg_column_size(x.name), 0) + COALESCE(pg_column_size(x.settings), 0) + 100)
            FROM project x JOIN ps ON ps.id = x.id), 0)
+ COALESCE((SELECT sum(COALESCE(pg_column_size(x.content), 0) + COALESCE(pg_column_size(x.original_name), 0)
                     + COALESCE(pg_column_size(x.meta), 0) + COALESCE(pg_column_size(x.sha256_sealed), 0) + 100)
            FROM upload x JOIN ps ON ps.id = x.project_id), 0)
+ COALESCE((SELECT sum(COALESCE(pg_column_size(x.payload), 0) + COALESCE(pg_column_size(x.sha256_sealed), 0) + 100)
            FROM snapshot x JOIN ps ON ps.id = x.project_id), 0)
+ COALESCE((SELECT sum(COALESCE(pg_column_size(x.entries), 0) + 100)
            FROM change_log x JOIN ps ON ps.id = x.project_id), 0)
+ COALESCE((SELECT sum(COALESCE(pg_column_size(x.body), 0) + 100)
            FROM doc x JOIN ps ON ps.id = x.project_id), 0)
+ COALESCE((SELECT sum(COALESCE(pg_column_size(x.request), 0) + COALESCE(pg_column_size(x.result), 0)
                     + COALESCE(pg_column_size(x.error), 0) + COALESCE(pg_column_size(x.sample_sha256_sealed), 0) + 100)
            FROM analysis_run x JOIN ps ON ps.id = x.project_id), 0)
+ COALESCE((SELECT sum(COALESCE(pg_column_size(x.payload), 0) + COALESCE(pg_column_size(x.result), 0)
                     + COALESCE(pg_column_size(x.error), 0) + 100)
            FROM job x JOIN ps ON ps.id = x.project_id), 0)
+ COALESCE((SELECT sum(COALESCE(pg_column_size(x.detail), 0) + 100)
            FROM audit x JOIN ps ON ps.id = x.project_id), 0))::bigint,
 (SELECT (u.quota_overrides->>'stored_bytes')::bigint FROM app_user u WHERE u.id = %s),
 (SELECT extract(epoch FROM (now() - u.verified_at))::float8 FROM app_user u WHERE u.id = %s)
"""
# 사이트 전체 (이 스키마의 모든 프로젝트 행; 소유자 없는 프로젝트 포함)
_USAGE_SITE = """
SELECT (COALESCE((SELECT sum(COALESCE(pg_column_size(name), 0) + COALESCE(pg_column_size(settings), 0) + 100)
                  FROM project), 0)
      + COALESCE((SELECT sum(COALESCE(pg_column_size(content), 0) + COALESCE(pg_column_size(original_name), 0)
                           + COALESCE(pg_column_size(meta), 0) + COALESCE(pg_column_size(sha256_sealed), 0) + 100)
                  FROM upload), 0)
      + COALESCE((SELECT sum(COALESCE(pg_column_size(payload), 0) + COALESCE(pg_column_size(sha256_sealed), 0) + 100)
                  FROM snapshot), 0)
      + COALESCE((SELECT sum(COALESCE(pg_column_size(entries), 0) + 100) FROM change_log), 0)
      + COALESCE((SELECT sum(COALESCE(pg_column_size(body), 0) + 100) FROM doc), 0)
      + COALESCE((SELECT sum(COALESCE(pg_column_size(request), 0) + COALESCE(pg_column_size(result), 0)
                           + COALESCE(pg_column_size(error), 0) + COALESCE(pg_column_size(sample_sha256_sealed), 0)
                           + 100) FROM analysis_run), 0)
      + COALESCE((SELECT sum(COALESCE(pg_column_size(payload), 0) + COALESCE(pg_column_size(result), 0)
                           + COALESCE(pg_column_size(error), 0) + 100) FROM job), 0)
      + COALESCE((SELECT sum(COALESCE(pg_column_size(detail), 0) + 100) FROM audit WHERE project_id IS NOT NULL),
                 0)
      -- T-56 (N1): 계정 수준 행 (행 전체 크기)
      + COALESCE((SELECT sum(pg_column_size(x.*)) FROM audit x WHERE x.project_id IS NULL), 0)
      + COALESCE((SELECT sum(pg_column_size(x.*)) FROM app_user x), 0)
      + COALESCE((SELECT sum(pg_column_size(x.*)) FROM session x), 0)
      + COALESCE((SELECT sum(pg_column_size(x.*)) FROM auth_token x), 0)
      + COALESCE((SELECT sum(pg_column_size(x.*)) FROM rate_counter x), 0)
      + COALESCE((SELECT sum(pg_column_size(x.*)) FROM invite x), 0)
      + COALESCE((SELECT sum(pg_column_size(x.*)) FROM mail_outbox x), 0))::bigint
"""
# T-56 (N4): 하루 쓰기 예산 (KiB 단위; 움직이는 24시간, 한 시간 조각)
_WRITE_DAY_ADD = """
INSERT INTO rate_counter (key, window_start, count, last_at)
VALUES (%s, to_timestamp(floor(extract(epoch FROM clock_timestamp()) / 3600) * 3600), %s, clock_timestamp())
ON CONFLICT (key, window_start) DO UPDATE SET count = rate_counter.count + EXCLUDED.count, last_at = clock_timestamp()
"""
_WRITE_DAY_BUCKETS = """
SELECT extract(epoch FROM (window_start + interval '24 hours' - clock_timestamp()))::float8, count
FROM rate_counter
WHERE key = %s AND window_start > to_timestamp(floor(extract(epoch FROM clock_timestamp()) / 3600) * 3600)
                                   - interval '24 hours'
ORDER BY window_start
"""
# T-56 (N1): 계정 감사 기록의 한 곳 (_audit_account)
_AUDIT_CAP_LOCK = "SELECT pg_advisory_xact_lock(%s, hashtext(%s))"
_AUDIT_CAP_LOCK_CLASS = 0x0A03_0056
_AUDIT_CAP_ADD = """
INSERT INTO rate_counter (key, window_start, count, last_at)
VALUES (%s, to_timestamp(floor(extract(epoch FROM clock_timestamp()) / 3600) * 3600), 1, clock_timestamp())
ON CONFLICT (key, window_start) DO UPDATE SET count = rate_counter.count + 1, last_at = clock_timestamp()
"""
_AUDIT_CAP_SUM = """
SELECT COALESCE(sum(count), 0)::int FROM rate_counter
WHERE key = %s AND window_start > to_timestamp(floor(extract(epoch FROM clock_timestamp()) / 3600) * 3600)
                                   - interval '24 hours'
"""
_AUDIT_ACCOUNT_INSERT = """
INSERT INTO audit (id, project_id, action, detail, user_id) VALUES (%s, NULL, %s, %s::jsonb, %s)
"""
# 그 주체·종류의 지난 24시간 되풀이 행 하나의 수를 올린다 (없으면 0 행)
_AUDIT_REPEAT_BUMP = """
UPDATE audit SET detail = jsonb_set(detail, '{repeated}', to_jsonb((detail->>'repeated')::bigint + 1)),
                 at = clock_timestamp()
WHERE id = (SELECT id FROM audit
            WHERE project_id IS NULL AND action = %s AND user_id IS NOT DISTINCT FROM %s AND detail ? 'repeated'
              AND COALESCE(detail->>'email_hmac', '') = %s AND COALESCE(detail->>'scope', '') = %s
              AND at > clock_timestamp() - interval '24 hours'
            ORDER BY at DESC LIMIT 1)
RETURNING id
"""
_ALERT_ADD = """
INSERT INTO rate_counter (key, window_start, count)
VALUES (%s, to_timestamp(floor(extract(epoch FROM now()) / 3600) * 3600), 1)
ON CONFLICT (key, window_start) DO UPDATE SET count = rate_counter.count + 1
RETURNING count
"""
_ALERT_AUDIT = "INSERT INTO audit (id, project_id, action, detail, user_id) VALUES (%s, NULL, %s, %s::jsonb, NULL)"


@dataclass(frozen=True)
class StoragePolicy:
    """계정 모드의 저장 한도 (서버 설정에서 만든다). 모두 바이트."""

    owner_bytes: int  # 사용자 기본 한도 (QUOTA_STORED_BYTES; app_user.quota_overrides.stored_bytes 가 우선)
    site_bytes: int  # 사이트 전체 저장 바이트 한도 (SITE_MAX_STORED_GB)
    min_free_bytes: int  # DB 볼륨 여유 공간 하한 (SITE_MIN_FREE_GB)
    volume: str | None = None  # 여유 공간을 잴 경로 (DB 데이터 폴더가 있는 볼륨; None 이면 재지 않음)
    # T-56 (N5): 확인한 지 new_account_s (7일) 가 안 된 계정의 저장 한도 (QUOTA_NEW_STORED_BYTES 50 MiB; None = 같음)
    new_owner_bytes: int | None = None
    new_account_s: int = 7 * 86400

    def __post_init__(self) -> None:
        for name in ("owner_bytes", "site_bytes", "min_free_bytes"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise InvalidArgument(f"{name} 는 0 이상의 정수")
        if self.new_owner_bytes is not None and (isinstance(self.new_owner_bytes, bool)
                                                 or not isinstance(self.new_owner_bytes, int)
                                                 or self.new_owner_bytes < 0):
            raise InvalidArgument("new_owner_bytes 는 0 이상의 정수")
        if isinstance(self.new_account_s, bool) or not isinstance(self.new_account_s, int) or self.new_account_s < 0:
            raise InvalidArgument("new_account_s 는 0 이상의 정수")
        if self.volume is not None and (not isinstance(self.volume, str) or not self.volume.strip()
                                        or "\x00" in self.volume or len(self.volume) > 1024):
            raise InvalidArgument("volume 은 경로 문자열")

    def to_json(self) -> dict[str, Any]:
        return {"owner_bytes": self.owner_bytes, "site_bytes": self.site_bytes,
                "min_free_bytes": self.min_free_bytes, "volume": self.volume,
                "new_owner_bytes": self.new_owner_bytes, "new_account_s": self.new_account_s}

    def owner_limit(self, override: int | None, verified_age_s: float | None) -> int:
        """T-56 (N5): 소유자의 저장 한도 — 관리자 재정의 > 새 계정(확인한 지 new_account_s 안; 확인 전 포함) > 기본."""
        if override is not None:
            return int(override)
        if self.new_owner_bytes is not None and (verified_age_s is None or verified_age_s < self.new_account_s):
            return min(self.owner_bytes, self.new_owner_bytes)
        return self.owner_bytes

    @classmethod
    def from_json(cls, value: Any) -> StoragePolicy | None:
        if not isinstance(value, dict):
            return None
        try:
            new = value.get("new_owner_bytes")
            return cls(int(value["owner_bytes"]), int(value["site_bytes"]), int(value["min_free_bytes"]),
                       value.get("volume"), None if new is None else int(new),
                       int(value.get("new_account_s", 7 * 86400)))
        except (KeyError, TypeError, ValueError, InvalidArgument):
            log.warning("저장 정책(site_setting.storage_policy) 형식이 올바르지 않음 — 가장 엄한 값으로")
            return cls(0, 0, 0, None)  # 깨진 정책: 열어 두지 않고 모두 거절 (안전한 쪽)


class StorageMixin:
    """Store 에 섞는다 (self._tx, self._json, self._audit 를 쓴다)."""

    _policy_cache: tuple[float, StoragePolicy | None] | None = None
    _site_cache: tuple[float, dict] | None = None

    def _storage_init(self) -> None:
        self._policy_cache = None
        self._site_cache = None
        self._storage_lock = threading.Lock()

    # -- 정책 ----------------------------------------------------------------------
    def set_storage_policy(self, policy: StoragePolicy | None) -> None:
        """계정 모드 서버가 시작할 때 (None = 지움: launch·local 모드)."""
        with self._tx() as cur:
            if policy is None:
                cur.execute(_SITE_DELETE, (STORAGE_POLICY_SETTING,))
            else:
                if not isinstance(policy, StoragePolicy):
                    raise InvalidArgument("policy 는 StoragePolicy")
                cur.execute(_SITE_PUT, (STORAGE_POLICY_SETTING, self._json(policy.to_json(), "policy")))
        self._policy_cache = (time.monotonic(), policy)
        self._site_cache = None

    def storage_policy(self) -> StoragePolicy | None:
        with self._tx() as cur:
            return self._policy(cur)

    def _policy(self, cur) -> StoragePolicy | None:
        cached = self._policy_cache
        now = time.monotonic()
        if cached is not None and now - cached[0] < POLICY_CACHE_S:
            return cached[1]
        cur.execute(_SITE_GET, (STORAGE_POLICY_SETTING,))
        row = cur.fetchone()
        policy = None if row is None else StoragePolicy.from_json(row[0])
        self._policy_cache = (now, policy)
        return policy

    # -- 한 함수 ---------------------------------------------------------------------
    def _account(self, cur, project_id: uuid.UUID | None, adding: int, *, owner: uuid.UUID | None = None,
                 soft: bool = False, limits=None, daily: bool = False) -> None:
        """쓰기 **전에** 부른다 (같은 트랜잭션). 모듈 설명. ``limits`` (store.accounts.StorageLimits) 를 주면 정책 대신 그
        한도 (예전 add_upload(storage=…) 호환). 한도가 없으면 아무것도 하지 않는다."""
        if isinstance(adding, bool) or not isinstance(adding, int) or adding < 0:
            raise InvalidArgument("adding 은 0 이상의 정수")
        if soft and adding <= SOFT_WRITE_MAX:
            return  # 묶인 시스템 쓰기: 사용량에는 들어가지만 거절하지 않음
        policy = self._policy(cur)
        if policy is None and limits is None:
            return
        if owner is None:
            cur.execute(_OWNER_OF_PROJECT, (project_id,))
            row = cur.fetchone()
            owner = None if row is None else row[0]
        if owner is None:
            return  # 소유자 없는 프로젝트 (launch·local 모드에서 만든 것)
        cur.execute(_OWNER_LOCK, (_OWNER_LOCK_CLASS, str(owner)))
        cur.execute(_USAGE_OWNER, (owner, owner, owner))
        _n, used, override, age = cur.fetchone()
        used = int(used)
        if limits is not None:
            limit = int(limits.max_owner_bytes)
        else:
            limit = policy.owner_limit(override, age)  # T-56 (N5): 새 계정은 작은 한도
        if used + adding > limit:
            raise QuotaExceeded("storage_quota", {"limit_bytes": limit, "used_bytes": used, "adding_bytes": adding})
        if daily:  # T-56 (N4): 하루 쓰기 예산 (지운 자료도 셈)
            self._daily_write(cur, owner, adding, WRITE_BUDGET_FACTOR * limit)
        site_limit = int(limits.max_site_bytes) if limits is not None else policy.site_bytes
        state = self._site_state(cur, policy, site_limit)
        if state["low"] or state["stored_bytes"] + adding > site_limit:
            self._site_alert(state)
            raise QuotaExceeded("site_storage_low", {"reason": state["reason"] or "site_total"})

    def _site_guard(self, cur) -> None:
        """T-56 (N1): 계정 수준의 사용자 쓰기 (표시 이름 등) 도 사이트 저장 보호를 따른다 → QuotaExceeded (507)."""
        policy = self._policy(cur)
        if policy is None:
            return
        state = self._site_state(cur, policy)
        if state["low"]:
            self._site_alert(state)
            raise QuotaExceeded("site_storage_low", {"reason": state["reason"] or "site_total"})

    @staticmethod
    def _daily_write(cur, owner: uuid.UUID, adding: int, day_limit: int) -> None:
        key = f"write_day:{owner}"
        kib = -(-adding // 1024)
        cur.execute(_WRITE_DAY_BUCKETS, (key,))
        rows = [(float(a), int(n)) for a, n in cur.fetchall()]
        used_kib = sum(n for _a, n in rows)
        limit_kib = day_limit // 1024
        if used_kib + kib > limit_kib:
            left, retry = used_kib, 86400
            for secs, n in rows:  # 가장 오래된 조각부터 창에서 빠짐
                left -= n
                if left + kib <= limit_kib:
                    retry = max(1, int(secs) + 1)
                    break
            reset_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + retry))
            raise QuotaExceeded("daily_write_quota", {"limit_bytes": day_limit, "written_bytes": used_kib * 1024,
                                                      "adding_bytes": adding, "retry_after": retry,
                                                      "reset_at": reset_at})
        cur.execute(_WRITE_DAY_ADD, (key, kib))

    def written_today(self, owner: Any) -> int:
        """T-56 (N4): 소유자가 지난 24시간에 쓴 바이트 (업로드·스냅숏·변경 기록·문서; 지운 것 포함; KiB 단위로 올림)."""
        with self._tx() as cur:
            cur.execute(_WRITE_DAY_BUCKETS, (f"write_day:{owner}",))
            return sum(int(n) for _a, n in cur.fetchall()) * 1024

    # -- 계정 감사 기록의 한 곳 (T-56 N1) ---------------------------------------------------
    def _audit_account(self, cur, action: str, detail: dict, detail_json: str, user_id: uuid.UUID | None) -> bool:
        """project_id 없는 감사 기록 한 행을 쓰거나 되풀이 행에 모은다 (모듈 설명). 새 행을 썼으면 True. 거절하지 않는다."""
        from store.canonical import canonical_json

        email = detail.get("email_hmac") if isinstance(detail.get("email_hmac"), str) else ""
        email = email[:64]
        if action.startswith(AUDIT_CAP_EXEMPT):
            cur.execute(_AUDIT_ACCOUNT_INSERT, (uuid.uuid4(), action, detail_json, user_id))
            return True
        subject = f"u:{user_id}" if user_id is not None else (f"e:{email[:40]}" if email else "anon")
        key = f"audit_cap:{action[:80]}:{subject}"
        cur.execute(_AUDIT_CAP_LOCK, (_AUDIT_CAP_LOCK_CLASS, key))
        cur.execute(_AUDIT_CAP_ADD, (key,))
        cur.execute(_AUDIT_CAP_SUM, (key,))
        n = int(cur.fetchone()[0])
        scope = ""
        coalesce = n > AUDIT_KIND_DAY
        if not coalesce and user_id is None:  # 사용자 id 없는 기록: 종류마다 사이트 전체 하루 한도
            gkey = f"audit_cap:{action[:80]}:anon_all"
            cur.execute(_AUDIT_CAP_ADD, (gkey,))
            cur.execute(_AUDIT_CAP_SUM, (gkey,))
            if int(cur.fetchone()[0]) > AUDIT_ANON_KIND_DAY:
                coalesce, scope, email = True, "all", ""
        if not coalesce:
            policy = self._policy(cur)
            if policy is not None and self._site_state(cur, policy)["low"]:
                coalesce = True  # 사이트 저장 보호 중: 새 행 없이 수만 (보안 기록도 사라지지 않음)
        if not coalesce:
            cur.execute(_AUDIT_ACCOUNT_INSERT, (uuid.uuid4(), action, detail_json, user_id))
            return True
        cur.execute(_AUDIT_REPEAT_BUMP, (action, user_id, email, scope))
        if cur.fetchone() is None:
            first: dict[str, Any] = {"repeated": 1}
            if email:
                first["email_hmac"] = email
            if scope:
                first["scope"] = scope
            cur.execute(_AUDIT_ACCOUNT_INSERT, (uuid.uuid4(), action, canonical_json(first), user_id))
        return False

    # -- 사이트 상태 ---------------------------------------------------------------------
    def _site_state(self, cur, policy: StoragePolicy | None, site_limit: int | None = None) -> dict:
        now = time.monotonic()
        cached = self._site_cache
        if cached is not None and now - cached[0] < SITE_CHECK_S:
            return cached[1]
        cur.execute(_USAGE_SITE)
        stored = int(cur.fetchone()[0])
        free = None
        if policy is not None and policy.volume:
            try:
                free = int(shutil.disk_usage(policy.volume).free)
            except OSError:
                free = None
        limit = site_limit if site_limit is not None else (None if policy is None else policy.site_bytes)
        reason = None
        if policy is not None and free is not None and free < policy.min_free_bytes:
            reason = "free_space"
        elif limit is not None and stored > limit:
            reason = "site_total"
        state = {"low": reason is not None, "reason": reason, "stored_bytes": stored, "free_bytes": free,
                 "limit_bytes": limit, "min_free_bytes": None if policy is None else policy.min_free_bytes}
        self._site_cache = (now, state)
        return state

    def db_data_directory(self) -> str | None:
        """PostgreSQL 데이터 폴더 (``SHOW data_directory``; 권한이 없으면 None — 설정 SITE_DB_VOLUME 으로)."""
        try:
            with self._tx() as cur:
                cur.execute(_DATA_DIRECTORY)
                row = cur.fetchone()
        except Exception:  # noqa: BLE001 — 권한 없음 (pg_read_all_settings) 등
            return None
        value = None if row is None else row[0]
        return value if isinstance(value, str) and value.strip() else None

    def storage_state(self) -> dict:
        """사이트 저장 상태 (/health·관리 화면): {"low", "reason", "stored_bytes", "free_bytes", ...}. 정책이 없으면
        {"low": False, ...}."""
        with self._tx() as cur:
            policy = self._policy(cur)
            if policy is None:
                return {"low": False, "reason": None, "stored_bytes": None, "free_bytes": None, "limit_bytes": None,
                        "min_free_bytes": None}
            return dict(self._site_state(cur, policy))

    def _site_alert(self, state: dict) -> None:
        """관리자 알림 (한 시간에 한 번 감사 기록 alert.site_storage). 따로 트랜잭션 (거절로 되돌려지지 않게)."""
        from store.canonical import canonical_json

        try:
            with self._tx() as cur:
                cur.execute(_ALERT_ADD, ("alert:site_storage",))
                if int(cur.fetchone()[0]) == 1:
                    top = []
                    cur.execute(_OWNERS)
                    for (owner,) in cur.fetchall():  # T-56 (N5): 알림에 저장 바이트 상위 10 사용자 (id·수만)
                        cur.execute(_USAGE_OWNER, (owner, owner, owner))
                        top.append([str(owner), int(cur.fetchone()[1])])
                    top.sort(key=lambda r: -r[1])
                    cur.execute(_ALERT_AUDIT, (uuid.uuid4(), "alert.site_storage",
                                               canonical_json({"reason": state.get("reason") or "site_total",
                                                               "stored_bytes": state.get("stored_bytes"),
                                                               "free_bytes": state.get("free_bytes"),
                                                               "top_users": top[:10]})))
        except Exception as exc:  # noqa: BLE001 — 알림 실패가 거절을 바꾸지 않음
            log.warning("저장 공간 알림을 남기지 못함: %s", type(exc).__name__)

    # -- 사용량 ---------------------------------------------------------------------------
    @staticmethod
    def _owner_usage(cur, owner: uuid.UUID) -> tuple[int, int]:
        cur.execute(_USAGE_OWNER, (owner, owner, owner))
        n, used, _override, _age = cur.fetchone()
        return int(n), int(used)

    def top_users_by_storage(self, limit: int = 10) -> list[dict]:
        """T-56 (N5): 저장 바이트가 가장 많은 사용자 (관리 화면·CLI·사이트 보호 알림). 사용자 id 와 수만 (주소 없음)."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise InvalidArgument("limit 은 1~100")
        with self._tx() as cur:
            cur.execute(_OWNERS)
            owners = [r[0] for r in cur.fetchall()]
            rows = []
            for owner in owners:
                cur.execute(_USAGE_OWNER, (owner, owner, owner))
                n, used, _o, _a = cur.fetchone()
                rows.append({"user_id": str(owner), "projects": int(n), "stored_bytes": int(used)})
        rows.sort(key=lambda r: (-r["stored_bytes"], r["user_id"]))
        return rows[:limit]

    @staticmethod
    def _site_usage(cur) -> int:
        cur.execute(_USAGE_SITE)
        return int(cur.fetchone()[0])


__all__ = ["ACCOUNTED_TABLES", "ACCOUNT_LEVEL_TABLES", "AUDIT_ANON_KIND_DAY", "AUDIT_KIND_DAY", "TABLE_RULES", "ROW_OVERHEAD_BYTES", "SOFT_WRITE_MAX", "STORAGE_POLICY_SETTING", "StorageMixin",
           "StoragePolicy"]
