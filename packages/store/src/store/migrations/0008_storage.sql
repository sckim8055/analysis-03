-- 0008: 다섯 번째 보안 검토 반영 (T-55 F1) — 저장 용량을 저장소 층의 한 함수에서 센다.
-- 1) 변경 기록을 덧붙여 저장한다: 새 행의 entries 는 그 변경에서 새로 붙인 작업만 두고, prev_id 가 바로 앞 변경 기록
--    행을 가리킨다 (원자료부터의 전체 목록 = prev_id 를 따라 거슬러 올라가 이어 붙인 것). 예전 행(prev_id 없음)은 예전처럼
--    원자료부터의 전체 목록이므로 그대로 읽힌다. 저장 바이트가 작업 수에 비례 (예전: 변경마다 전체 목록 → 제곱).
ALTER TABLE change_log ADD COLUMN prev_id uuid NULL REFERENCES change_log(id) ON DELETE CASCADE;
CREATE INDEX change_log_to_idx ON change_log (project_id, to_snapshot, created_at);
-- 2) 문서 버전: 종류마다 최근 20개만 둔다 (store.Store.put_doc 가 같은 트랜잭션에서 오래된 것을 지움). 이 이전에 쌓인
--    버전은 다음에 그 종류를 저장할 때 지운다 (여기서는 지우지 않음 — 이전 자료를 건드리지 않는다).
