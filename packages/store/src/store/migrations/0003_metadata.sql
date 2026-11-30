-- 0003: 평문 메타데이터 줄이기 (T-43)
-- 1) project.name 을 bytea 로 바꾼다 (값은 AES-256-GCM 봉투; AAD = project_id|project|id|name).
-- 2) 업로드·스냅숏의 sha256, 분석 실행의 sample_sha256 열에는 이제 평문 SHA-256 대신 프로젝트 키로 만든
--    HMAC-SHA-256 (16진수 64자) 을 둔다 (store.crypto.DataKey.mac). 같은 프로젝트 안에서는 같은 내용 → 같은 값이라
--    UNIQUE·조회가 그대로 쓰이지만, 키 없이 "이 파일이 이 데이터베이스에 있는가" 를 확인할 수 없다.
--    평문 해시는 암호화한 ``*_sealed`` 열에 두고 (API 가 재현성 확인용으로 보여 줌), 읽을 때 복호화한 평문 해시로
--    HMAC 와 내용을 모두 검증한다.
-- 3) upload.meta: 업로드 요청의 시트·인코딩 같은 부가 정보 (암호화한 JSON; 시트 이름은 audit.detail 에 두지 않음).
--
-- 이 SQL 은 형식만 바꾼다. 기존 행은 이어지는 Python 단계(store.encryption.encrypt_existing)가 프로젝트마다 한
-- 트랜잭션으로 바꾼다: 프로젝트 이름 암호화, ``*_sealed IS NULL`` 인 행의 해시 → HMAC + 봉인, audit.detail 의 평문
-- 해시 → HMAC, upload.ingest 감사 기록의 시트 이름 → upload.meta (재개 가능, 멱등).

ALTER TABLE project DROP CONSTRAINT project_name_check;
ALTER TABLE project ALTER COLUMN name TYPE bytea USING convert_to(name, 'UTF8');
ALTER TABLE project ADD CONSTRAINT project_name_check CHECK (length(name) > 0);

ALTER TABLE upload ADD COLUMN sha256_sealed bytea NULL;
ALTER TABLE upload ADD COLUMN meta bytea NULL;
ALTER TABLE snapshot ADD COLUMN sha256_sealed bytea NULL;
ALTER TABLE analysis_run ADD COLUMN sample_sha256_sealed bytea NULL;
