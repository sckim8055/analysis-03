-- 0002: 저장 암호화 (T-32)
-- 암호화하는 열은 bytea 로 바꾼다. 값은 AES-256-GCM 봉투(버전 ‖ 키 id ‖ nonce ‖ 암호문+태그)이며
-- 키는 데이터베이스 밖(키 저장소)에만 있다. 이 SQL 은 형식만 바꾼다: 기존 평문 행은 여기서 평문 바이트
-- (JSON 은 jsonb 의 텍스트 표현)가 되고, 이어서 Python 단계(store.encryption.encrypt_existing)가 프로젝트마다
-- 트랜잭션 하나로 제자리 암호화한다.
--
-- project.key_id: 프로젝트 데이터 키의 id (키에서 유도한 8바이트, 키를 되돌릴 수 없음). NULL 이면 아직 키가
-- 없는 (0001 시절의) 프로젝트이며 암호화 단계가 키를 만든다.

ALTER TABLE project ADD COLUMN key_id bytea NULL CHECK (key_id IS NULL OR length(key_id) = 8);

ALTER TABLE upload ALTER COLUMN original_name TYPE bytea USING convert_to(original_name, 'UTF8');

ALTER TABLE change_log DROP CONSTRAINT change_log_entries_check;
ALTER TABLE change_log ALTER COLUMN entries TYPE bytea USING convert_to(entries::text, 'UTF8');

ALTER TABLE doc ALTER COLUMN body TYPE bytea USING convert_to(body::text, 'UTF8');

ALTER TABLE analysis_run ALTER COLUMN request TYPE bytea USING convert_to(request::text, 'UTF8');
ALTER TABLE analysis_run ALTER COLUMN error TYPE bytea USING convert_to(error::text, 'UTF8');

ALTER TABLE job ALTER COLUMN result TYPE bytea USING convert_to(result::text, 'UTF8');
ALTER TABLE job ALTER COLUMN error TYPE bytea USING convert_to(error::text, 'UTF8');
