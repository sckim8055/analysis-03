-- 0006: 두 번째 보안 검토 반영 (T-52).
-- 1) 세션이 어떻게 만들어졌는지 (created_via): 이메일 확인 링크로 만든 세션은 15분 동안 메일 코드 없이 첫 비밀번호를
--    만들 수 있다 (server.accounts.routes). 값: verify_email | password | code | reset | password_change | reauth.
ALTER TABLE session ADD COLUMN created_via text NULL CHECK (created_via IS NULL OR created_via ~ '^[a-z_]{1,32}$');

-- 2) 관리자 권한의 출처: env = ADMIN_EMAILS (그 목록에서 빠지면 다음 시작 때 해제), cli = python -m server.admin promote.
--    T-50 에서 관리자가 된 계정은 모두 ADMIN_EMAILS 로 된 것이므로 env.
ALTER TABLE app_user ADD COLUMN admin_source text NULL CHECK (admin_source IS NULL OR admin_source IN ('env', 'cli'));
UPDATE app_user SET admin_source = 'env' WHERE role = 'admin';

-- 3) 메일 보내기 대기열 (요청 처리 밖에서 서버의 배경 작업이 보냄; 실패하면 다시 시도). 받는 주소·본문(링크·코드 포함)은
--    서버 키로 AES-256-GCM 봉투에 담는다 (AAD = __server__|mail_outbox|<id>|payload). purpose = signup | auth.
CREATE TABLE mail_outbox (
    id              uuid PRIMARY KEY,
    purpose         text        NOT NULL CHECK (purpose IN ('signup', 'auth', 'notice')),
    kind            text        NOT NULL CHECK (kind ~ '^[a-z_]{1,32}$'),
    payload_enc     bytea       NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    next_attempt_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    locked_until    timestamptz NULL,
    attempts        integer     NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    last_error      text        NULL CHECK (last_error IS NULL OR length(last_error) <= 64)
);
CREATE INDEX mail_outbox_due_idx ON mail_outbox (next_attempt_at);

-- 4) 확인하지 않은 가입 수 세기·정리, 확인한 계정 수 세기
CREATE INDEX app_user_verified_idx ON app_user (verified_at) WHERE verified_at IS NOT NULL;
