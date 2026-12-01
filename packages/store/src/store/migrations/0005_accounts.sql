-- 0005: 계정 모드 (T-50) — 사용자, 인증 토큰, 세션, 요청 횟수 세기, 사이트 설정, 프로젝트 소유자, 감사 기록의 사용자.
-- 개인 정보(이메일, 표시 이름)는 서버 키(키 저장소의 "__server__")로 AES-256-GCM 봉투에 담는다 (store.accounts).
-- 이메일 조회는 같은 키에서 유도한 HMAC (email_hmac, 소문자로 정규화한 주소의 HMAC-SHA-256 16진수) 로만 한다.
-- 토큰·코드·세션 토큰은 평문으로 두지 않는다: HMAC(SESSION_PEPPER) 16진수만 둔다 (server.accounts).
-- 새 표에는 project_id 열을 두지 않는다 (delete_project 의 표 목록 검사; 계정은 프로젝트에 딸리지 않음).

CREATE TABLE app_user (
    id                 uuid PRIMARY KEY,
    email_hmac         text        NOT NULL UNIQUE CHECK (email_hmac ~ '^[0-9a-f]{64}$'),
    email_enc          bytea       NOT NULL,
    display_name_enc   bytea       NULL,
    password_hash      text        NULL CHECK (password_hash IS NULL OR password_hash LIKE '$argon2id$%'),
    status             text        NOT NULL DEFAULT 'pending_verification'
                       CHECK (status IN ('pending_verification', 'active', 'disabled', 'deleted')),
    role               text        NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    terms_version      text        NULL CHECK (terms_version IS NULL OR terms_version ~ '^[0-9a-f]{16}$'),
    terms_accepted_at  timestamptz NULL,
    quota_overrides    jsonb       NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(quota_overrides) = 'object'),
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    verified_at        timestamptz NULL,
    last_login_at      timestamptz NULL
);
CREATE INDEX app_user_pending_idx ON app_user (created_at) WHERE status = 'pending_verification';

-- 일회용 토큰·코드 (이메일 확인, 비밀번호 재설정, 로그인 코드). token_hmac = HMAC(pepper, 용도 ‖ 토큰) 16진수.
CREATE TABLE auth_token (
    id          uuid PRIMARY KEY,
    user_id     uuid        NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    purpose     text        NOT NULL CHECK (purpose IN ('verify_email', 'reset_password', 'login_code')),
    token_hmac  text        NOT NULL UNIQUE CHECK (token_hmac ~ '^[0-9a-f]{64}$'),
    created_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at  timestamptz NOT NULL,
    consumed_at timestamptz NULL,
    attempts    integer     NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    -- 가입할 때 고른 비밀번호의 해시 (verify_email 토큰에만). 그 토큰으로 확인할 때에만 계정에 들어간다 — 남이 먼저
    -- 같은 주소로 가입해 정해 둔 비밀번호가, 주소 주인이 확인 링크를 눌러 살아나는 일(가입 전 계정 탈취)을 막는다.
    password_hash text      NULL CHECK (password_hash IS NULL OR (purpose = 'verify_email' AND password_hash LIKE '$argon2id$%'))
);
CREATE INDEX auth_token_user_idx ON auth_token (user_id, purpose, created_at);

-- 로그인 세션. token_hmac = HMAC(pepper, 세션 토큰). auth_at = 마지막으로 비밀번호·코드로 본인임을 보인 시각
-- (관리자 기능의 재인증 기준).
CREATE TABLE session (
    id           uuid PRIMARY KEY,
    user_id      uuid        NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    token_hmac   text        NOT NULL UNIQUE CHECK (token_hmac ~ '^[0-9a-f]{64}$'),
    created_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
    last_seen_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at   timestamptz NOT NULL,
    auth_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    ua_hash      text        NULL CHECK (ua_hash IS NULL OR ua_hash ~ '^[0-9a-f]{64}$'),
    revoked_at   timestamptz NULL
);
CREATE INDEX session_user_idx ON session (user_id) WHERE revoked_at IS NULL;

-- 요청 횟수 (고정 창). key 에는 이메일·IP 평문을 넣지 않는다 (HMAC 만).
CREATE TABLE rate_counter (
    key          text        NOT NULL CHECK (length(key) BETWEEN 1 AND 200),
    window_start timestamptz NOT NULL,
    count        integer     NOT NULL DEFAULT 0 CHECK (count >= 0),
    last_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (key, window_start)
);

-- 사이트 설정 (가입 열림·닫힘, 서버 키 id 등). 값은 JSON.
CREATE TABLE site_setting (
    key        text        PRIMARY KEY CHECK (key ~ '^[a-z][a-z0-9_]{0,62}$'),
    value      jsonb       NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- 프로젝트 소유자. 계정 모드에서는 언제나 채운다 (기존 프로젝트는 첫 관리자에게 넘김; store.accounts).
-- 사용자를 지우기 전에 그 사용자의 프로젝트를 모두 지운다 (RESTRICT: 실수로 소유자 없는 프로젝트가 생기지 않게).
ALTER TABLE project ADD COLUMN owner_id uuid NULL REFERENCES app_user(id) ON DELETE RESTRICT;
CREATE INDEX project_owner_idx ON project (owner_id);

-- 감사 기록의 사용자 (외래 키 없음: 계정을 지운 뒤에도 기록은 남고, 남는 것은 id 와 이메일 HMAC 뿐).
ALTER TABLE audit ADD COLUMN user_id uuid NULL;
CREATE INDEX audit_user_idx ON audit (user_id);
CREATE INDEX audit_at_idx ON audit (at);
CREATE INDEX job_started_idx ON job (started_at);
