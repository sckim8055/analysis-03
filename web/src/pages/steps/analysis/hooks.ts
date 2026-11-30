// 8·9단계 react-query 훅. 요청 함수는 src/api/client.ts 의 api, 키는 src/api/hooks.ts 의 qk 에 있다
// (계획·결과 표·범주·메타처럼 다른 단계와 같이 쓰는 훅은 src/api/hooks.ts).
import { useQueries, useQuery } from '@tanstack/react-query';
import { useRef } from 'react';
import { ApiError, api } from '../../../api/client';
import { qk, useDoc } from '../../../api/hooks';
import { hasActiveJobs, pollDelay, statusFingerprint } from './logic';
import type { PlanStatus, SettingsBody } from '../../../api/types-results';

function isNotFound(err: unknown): boolean {
  return err instanceof ApiError && err.status === 404;
}

/**
 * 계획 상태. 기다리거나 실행 중인 작업이 있을 때만 다시 읽고, 바뀐 것이 없으면 간격을 늘린다
 * (1초부터 1.6배씩, 최대 15초). 진행 중인 작업이 없으면 다시 읽지 않는다.
 */
export function usePlanStatus(pid: string, enabled = true) {
  const unchanged = useRef(0);
  const last = useRef('');
  const seenAt = useRef(0);
  return useQuery({
    queryKey: qk.planStatus(pid),
    enabled,
    queryFn: async (): Promise<PlanStatus | null> => {
      try {
        return await api.planStatus(pid);
      } catch (err) {
        if (isNotFound(err)) return null;
        throw err;
      }
    },
    refetchInterval: (q) => {
      const data = q.state.data ?? undefined;
      if (!hasActiveJobs(data)) {
        unchanged.current = 0;
        return false;
      }
      if (q.state.dataUpdatedAt !== seenAt.current) {
        // 새 응답마다 한 번만 센다 (같은 응답으로 여러 번 불려도 간격이 늘지 않게)
        seenAt.current = q.state.dataUpdatedAt;
        const fp = statusFingerprint(data);
        unchanged.current = fp === last.current ? unchanged.current + 1 : 0;
        last.current = fp;
      }
      return pollDelay(unchanged.current);
    },
  });
}

export function useRunTablesMany(pid: string, rids: readonly string[]) {
  return useQueries({
    queries: rids.map((rid) => ({
      queryKey: qk.runTables(pid, rid),
      queryFn: () => api.getRunTables(pid, rid),
      staleTime: Infinity,
    })),
  });
}

export function useRunDetail(pid: string, rid: string | null | undefined) {
  return useQuery({
    queryKey: qk.run(pid, rid ?? ''),
    queryFn: () => api.getRun(pid, rid!),
    enabled: typeof rid === 'string',
    staleTime: Infinity, // 끝난 실행은 바뀌지 않는다
  });
}

export function useSpssLayout(pid: string, rid: string | null, enabled: boolean) {
  return useQuery({
    queryKey: qk.spss(pid, rid ?? ''),
    queryFn: () => api.getSpssLayout(pid, rid!),
    enabled: enabled && rid !== null,
    staleTime: Infinity,
  });
}

export function useEvaluation(pid: string, enabled = true) {
  return useQuery({ queryKey: qk.evaluation(pid), queryFn: () => api.evaluateHypotheses(pid), enabled });
}

/** 표시 설정 문서 (없으면 null → 서버 기본값). */
export const useSettingsDoc = (pid: string) => useDoc<SettingsBody>(pid, 'settings');
