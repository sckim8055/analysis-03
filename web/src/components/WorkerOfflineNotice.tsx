// F9: 분석 워커가 꺼져 있을 때의 안내. 서버와 워커를 서비스 관리 프로그램에 따로 등록하면 서버는 워커 없이도 돌기
// 때문에, 작업이 큐에서 오래 기다리면 사용자가 워커를 켜야 한다.
// - waiting: 이 화면의 작업 중 하나가 아직 큐에서 기다리는 중 (queued; 실행 중이 아님).
// - waitMs (기본 10초) 넘게 기다리면 GET /health 를 pollMs 마다 읽는다. 서버가 감독하는 워커가 "down" 이거나, 따로
//   띄운 워커("external")의 마지막 생존 기록(worker_seen_s)이 없거나 seenLimitS (기본 15초) 보다 오래되었으면 알린다.
// 화면은 서버가 준 상태·초를 비교만 한다 (통계 아님; 표시하지 않음).
import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { components } from '../api/schema';
import { ko } from '../i18n/ko';

type Health = components['schemas']['Health'];

export const WORKER_WAIT_MS = 10000;
export const WORKER_SEEN_LIMIT_S = 15;
export const WORKER_POLL_MS = 5000;

export function workerLooksOff(h: Health | undefined, seenLimitS = WORKER_SEEN_LIMIT_S): boolean {
  if (h === undefined) return false;
  if (h.worker === 'down') return true;
  if (h.worker === 'up') return false;
  const seen = h.worker_seen_s ?? null;
  return seen === null || seen > seenLimitS;
}

export function WorkerOfflineNotice({
  waiting,
  waitMs = WORKER_WAIT_MS,
  pollMs = WORKER_POLL_MS,
  seenLimitS = WORKER_SEEN_LIMIT_S,
}: {
  waiting: boolean;
  waitMs?: number;
  pollMs?: number;
  seenLimitS?: number;
}) {
  const [long, setLong] = useState(false);
  useEffect(() => {
    if (!waiting) {
      setLong(false);
      return undefined;
    }
    const t = setTimeout(() => setLong(true), waitMs);
    return () => clearTimeout(t);
  }, [waiting, waitMs]);
  const active = waiting && long;
  const health = useQuery({
    queryKey: ['health', 'worker'],
    queryFn: api.health,
    enabled: active,
    refetchInterval: active ? pollMs : false,
    staleTime: 0,
  });
  if (!active || !workerLooksOff(health.data, seenLimitS)) return null;
  return (
    <p className="notice notice-warn" role="alert" data-testid="worker-offline">
      {ko.serviceAccess.workerOff}
    </p>
  );
}
