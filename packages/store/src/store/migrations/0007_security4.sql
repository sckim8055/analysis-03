-- 0007: 네 번째 보안 검토 반영 (T-54).
-- 1) 로그인 코드를 요청한 브라우저에 묶는다: code/request 가 짧게 사는 HttpOnly 쿠키(무작위 값)를 주고, 그 값의 HMAC 을
--    코드 토큰과 함께 둔다. code/login 은 쿠키가 맞는 코드만 대조한다 (쿠키가 없거나 다르면 시도 횟수를 건드리지 않음).
ALTER TABLE auth_token ADD COLUMN challenge_hmac text NULL
    CHECK (challenge_hmac IS NULL OR (purpose = 'login_code' AND challenge_hmac ~ '^[0-9a-f]{64}$'));
CREATE INDEX auth_token_challenge_idx ON auth_token (user_id, challenge_hmac) WHERE challenge_hmac IS NOT NULL;

-- 2) 초대 링크 (python -m server.admin invite, 관리자 화면). token_hmac = HMAC(pepper, 초대 토큰). 가입 수 몫(max_uses)과
--    만료가 있고, 쓴 수(used)를 센다. 초대로 한 가입은 클라이언트별 대기 계정·메일 한도 대신 이 몫을 쓴다.
CREATE TABLE invite (
    id          uuid PRIMARY KEY,
    token_hmac  text        NOT NULL UNIQUE CHECK (token_hmac ~ '^[0-9a-f]{64}$'),
    created_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at  timestamptz NOT NULL,
    max_uses    integer     NOT NULL CHECK (max_uses >= 1 AND max_uses <= 10000),
    used        integer     NOT NULL DEFAULT 0 CHECK (used >= 0),
    created_by  uuid        NULL REFERENCES app_user(id) ON DELETE SET NULL,
    note        text        NULL CHECK (note IS NULL OR length(note) <= 100),
    revoked_at  timestamptz NULL
);
