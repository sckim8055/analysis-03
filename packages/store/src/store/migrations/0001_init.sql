-- 0001: 스키마 v1 (프로젝트, 업로드, 스냅숏, 변경 기록, 문서, 분석 실행, 작업, 감사 기록)
-- 모든 id 는 Python 에서 만든 uuid 이다. 시각은 timestamptz.
-- 프로젝트에 딸린 표는 모두 project_id 를 갖고 project 삭제 시 함께 지워진다 (ON DELETE CASCADE).
-- 해시 열은 소문자 16진수 SHA-256 (64자).

CREATE TABLE project (
    id           uuid PRIMARY KEY,
    name         text        NOT NULL CHECK (length(name) > 0),
    settings     jsonb       NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(settings) = 'object'),
    project_seed bigint      NOT NULL CHECK (project_seed >= 0),
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);

-- 원본 업로드 파일 (불변). original_name 은 받은 그대로 저장만 하고 경로를 만드는 데 쓰지 않는다.
CREATE TABLE upload (
    id            uuid PRIMARY KEY,
    project_id    uuid        NOT NULL REFERENCES project(id) ON DELETE CASCADE,
    kind          text        NOT NULL CHECK (kind IN ('sav', 'xlsx', 'csv', 'gsheet', 'other')),
    original_name text        NOT NULL,
    sha256        text        NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    size_bytes    bigint      NOT NULL CHECK (size_bytes >= 0),
    content       bytea       NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX upload_project_idx ON upload (project_id);

-- 정규 자료 바이트 (불변). payload 는 zlib 압축본, sha256 은 압축 전 바이트의 해시.
CREATE TABLE snapshot (
    id         uuid PRIMARY KEY,
    project_id uuid        NOT NULL REFERENCES project(id) ON DELETE CASCADE,
    step       integer     NOT NULL CHECK (step >= 0),
    parent_id  uuid        NULL REFERENCES snapshot(id) ON DELETE CASCADE,
    sha256     text        NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    payload    bytea       NOT NULL,
    n_rows     integer     NOT NULL CHECK (n_rows >= 0),
    n_cols     integer     NOT NULL CHECK (n_cols >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (project_id, sha256)
);

CREATE TABLE change_log (
    id            uuid PRIMARY KEY,
    project_id    uuid        NOT NULL REFERENCES project(id) ON DELETE CASCADE,
    from_snapshot uuid        NULL REFERENCES snapshot(id) ON DELETE CASCADE,
    to_snapshot   uuid        NOT NULL REFERENCES snapshot(id) ON DELETE CASCADE,
    entries       jsonb       NOT NULL CHECK (jsonb_typeof(entries) = 'array'),
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX change_log_project_idx ON change_log (project_id);

-- 버전이 붙는 JSON 문서 (추가만 한다).
CREATE TABLE doc (
    project_id uuid        NOT NULL REFERENCES project(id) ON DELETE CASCADE,
    kind       text        NOT NULL CHECK (kind ~ '^[a-z][a-z0-9_]{0,62}$'),
    version    integer     NOT NULL CHECK (version >= 1),
    body       jsonb       NOT NULL,
    sha256     text        NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, kind, version)
);

-- 분석 실행. 같은 입력(표본, 요청, 엔진 버전, 시드)은 같은 행이 된다.
-- seed_key 는 NULL 시드를 서로 같은 값으로 비교하기 위한 생성 열이다.
CREATE TABLE analysis_run (
    id             uuid PRIMARY KEY,
    project_id     uuid        NOT NULL REFERENCES project(id) ON DELETE CASCADE,
    sample_sha256  text        NOT NULL CHECK (sample_sha256 ~ '^[0-9a-f]{64}$'),
    request        jsonb       NOT NULL,
    request_sha256 text        NOT NULL CHECK (request_sha256 ~ '^[0-9a-f]{64}$'),
    seed           bigint      NULL,
    seed_key       text        GENERATED ALWAYS AS (COALESCE('s' || seed::text, 'none')) STORED,
    engine_version text        NOT NULL CHECK (length(engine_version) > 0),
    status         text        NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done', 'failed')),
    result         bytea       NULL,
    result_sha256  text        NULL CHECK (result_sha256 ~ '^[0-9a-f]{64}$'),
    error          jsonb       NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    finished_at    timestamptz NULL,
    UNIQUE (project_id, sample_sha256, request_sha256, engine_version, seed_key),
    CHECK ((status = 'done') = (result IS NOT NULL AND result_sha256 IS NOT NULL)),
    CHECK ((status = 'failed') = (error IS NOT NULL)),
    CHECK ((status = 'pending') = (finished_at IS NULL))
);

-- 작업 큐.
CREATE TABLE job (
    id               uuid PRIMARY KEY,
    project_id       uuid        NOT NULL REFERENCES project(id) ON DELETE CASCADE,
    kind             text        NOT NULL CHECK (kind ~ '^[a-z][a-z0-9_.]{0,62}$'),
    payload          jsonb       NOT NULL,
    status           text        NOT NULL DEFAULT 'queued'
                     CHECK (status IN ('queued', 'running', 'done', 'failed', 'cancelled')),
    progress         integer     NOT NULL DEFAULT 0 CHECK (progress >= 0),
    total            integer     NULL CHECK (total >= 0),
    attempts         integer     NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts     integer     NOT NULL DEFAULT 2 CHECK (max_attempts >= 1),
    locked_by        text        NULL,
    locked_at        timestamptz NULL,
    heartbeat_at     timestamptz NULL,
    cancel_requested boolean     NOT NULL DEFAULT false,
    error            jsonb       NULL,
    result           jsonb       NULL,
    run_id           uuid        NULL REFERENCES analysis_run(id) ON DELETE SET NULL,
    created_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
    started_at       timestamptz NULL,
    finished_at      timestamptz NULL,
    CHECK (status <> 'running' OR (locked_by IS NOT NULL AND heartbeat_at IS NOT NULL)),
    CHECK (status <> 'queued' OR locked_by IS NULL),
    CHECK ((status IN ('done', 'failed', 'cancelled')) = (finished_at IS NOT NULL))
);
CREATE INDEX job_queued_idx ON job (created_at, id) WHERE status = 'queued';
CREATE INDEX job_running_idx ON job (heartbeat_at) WHERE status = 'running';
CREATE INDEX job_project_idx ON job (project_id);

-- 감사 기록 (추가만 한다). detail 에 자료 값을 넣지 않는다.
CREATE TABLE audit (
    id         uuid PRIMARY KEY,
    project_id uuid        NULL REFERENCES project(id) ON DELETE CASCADE,
    at         timestamptz NOT NULL DEFAULT clock_timestamp(),
    action     text        NOT NULL CHECK (action ~ '^[a-z][a-z0-9_.]{0,62}$'),
    detail     jsonb       NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(detail) = 'object')
);
CREATE INDEX audit_project_idx ON audit (project_id);
