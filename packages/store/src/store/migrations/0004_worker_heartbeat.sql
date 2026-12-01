-- 0004: 분석 워커 생존 기록 (F9). 행은 하나뿐 (id = 1). 살아 있는 워커(python -m server.worker)가 몇 초마다
-- seen_at 을 now() 로 덮어쓴다 (store.Store.touch_worker). 서버의 GET /api/v1/health 가 worker_seen_s (마지막 기록
-- 뒤 지난 초) 로 보여 주고, 화면은 작업이 오래 기다리는데 워커가 보이지 않으면 "워커가 꺼져 있습니다" 를 알린다.
-- 프로젝트와 무관한 운영 정보라 project_id 가 없다 (자료·이름·경로·워커 식별자 없음; 시각 하나).
CREATE TABLE worker_heartbeat (
    id smallint PRIMARY KEY CHECK (id = 1),
    seen_at timestamptz NOT NULL
);
