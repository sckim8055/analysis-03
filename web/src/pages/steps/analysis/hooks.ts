// 8·9단계 react-query 훅. 키는 f4k 한 곳에서 만든다.
import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useSyncExternalStore } from 'react';
import { ApiError } from '../../../api/client';
import { f4api } from './api';
import { hasActiveJobs, pollDelay, statusFingerprint } from './logic';
import type { PlanDoc, PlanStatus, SettingsBody } from './types';

export const f4k = {
  all: (pid: string) => ['f4', pid] as const,
  workspace: (pid: string) => ['f4', pid, 'workspace'] as const,
  plan: (pid: string) => ['f4', pid, 'plan'] as const,
  status: (pid: string) => ['f4', pid, 'plan-status'] as const,
  run: (pid: string, rid: string) => ['f4', pid, 'run', rid] as const,
  tables: (pid: string, rid: string) => ['f4', pid, 'tables', rid] as const,
  spss: (pid: string, rid: string) => ['f4', pid, 'spss', rid] as const,
  evaluation: (pid: string) => ['f4', pid, 'evaluation'] as const,
  settings: (pid: string) => ['f4', pid, 'settings'] as const,
  categories: (pid: string, sid: string) => ['f4', pid, 'categories', sid] as const,
  meta: ['f4-meta'] as const,
};

function isNotFound(err: unknown): boolean {
  return err instanceof ApiError && err.status === 404;
}

/** 서버의 작업 공간 상태 (확정 표본 등; 로컬 저장소가 아님). */
export function useServerWorkspace(pid: string, enabled = true) {
  return useQuery({ queryKey: f4k.workspace(pid), queryFn: () => f4api.workspace(pid), enabled });
}

/** 저장된 계획 (없으면 null). */
export function usePlanDoc(pid: string, enabled = true) {
  return useQuery({
    queryKey: f4k.plan(pid),
    enabled,
    queryFn: async (): Promise<PlanDoc | null> => {
      try {
        return await f4api.getPlan(pid);
      } catch (err) {
        if (isNotFound(err)) return null;
        throw err;
      }
    },
  });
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
    queryKey: f4k.status(pid),
    enabled,
    queryFn: async (): Promise<PlanStatus | null> => {
      try {
        return await f4api.planStatus(pid);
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

export function useMeta() {
  return useQuery({ queryKey: f4k.meta, queryFn: f4api.meta, staleTime: Infinity });
}

export function useCategories(pid: string, sid: string | undefined) {
  return useQuery({
    queryKey: f4k.categories(pid, sid ?? ''),
    queryFn: () => f4api.categories(pid, sid!),
    enabled: sid !== undefined,
    staleTime: Infinity,
  });
}

export function useRunTables(pid: string, rid: string | null | undefined) {
  return useQuery({
    queryKey: f4k.tables(pid, rid ?? ''),
    queryFn: () => f4api.runTables(pid, rid!),
    enabled: typeof rid === 'string',
  });
}

export function useRunTablesMany(pid: string, rids: readonly string[]) {
  return useQueries({
    queries: rids.map((rid) => ({
      queryKey: f4k.tables(pid, rid),
      queryFn: () => f4api.runTables(pid, rid),
    })),
  });
}

export function useRunDetail(pid: string, rid: string | null | undefined) {
  return useQuery({
    queryKey: f4k.run(pid, rid ?? ''),
    queryFn: () => f4api.run(pid, rid!),
    enabled: typeof rid === 'string',
    staleTime: Infinity, // 끝난 실행은 바뀌지 않는다
  });
}

export function useSpssLayout(pid: string, rid: string | null, enabled: boolean) {
  return useQuery({
    queryKey: f4k.spss(pid, rid ?? ''),
    queryFn: () => f4api.spssLayout(pid, rid!),
    enabled: enabled && rid !== null,
    staleTime: Infinity,
  });
}

export function useEvaluation(pid: string, enabled = true) {
  return useQuery({ queryKey: f4k.evaluation(pid), queryFn: () => f4api.evaluate(pid), enabled });
}

/** 표시 설정 문서 (없으면 null → 서버 기본값). */
export function useSettingsDoc(pid: string) {
  return useQuery({
    queryKey: f4k.settings(pid),
    queryFn: async (): Promise<{ version: number; body: SettingsBody } | null> => {
      try {
        const d = await f4api.getDoc(pid, 'settings');
        return { version: d.version, body: d.body as SettingsBody };
      } catch (err) {
        if (isNotFound(err)) return null;
        throw err;
      }
    },
  });
}

/** 계획·실행이 바뀌면 다시 읽을 것들. */
export function useInvalidatePlan(pid: string) {
  const qc = useQueryClient();
  return () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: f4k.plan(pid) }),
      qc.invalidateQueries({ queryKey: f4k.status(pid) }),
      qc.invalidateQueries({ queryKey: f4k.evaluation(pid) }),
      qc.invalidateQueries({ queryKey: f4k.workspace(pid) }),
    ]);
}

// ---------------------------------------------------------------------------
// 같은 분석 id 의 이전 실행 (이 화면을 연 동안 본 실행만; API 에 실행 이력 조회가 없음 — 보고서 참고)
// ---------------------------------------------------------------------------

type History = Map<string, string[]>;
const histories = new Map<string, History>();
const listeners = new Set<() => void>();
let version = 0;

function historyOf(pid: string): History {
  let h = histories.get(pid);
  if (!h) {
    h = new Map();
    histories.set(pid, h);
  }
  return h;
}

/** 계획 상태에서 분석 id → 실행 id 를 기록한다 (새 실행이면 목록 끝에 붙임). */
export function recordRuns(pid: string, status: PlanStatus | null | undefined): void {
  if (!status) return;
  const h = historyOf(pid);
  let changed = false;
  for (const a of status.analyses) {
    if (a.run_id === null || a.status !== 'done') continue;
    const list = h.get(a.id) ?? [];
    if (list[list.length - 1] !== a.run_id) {
      h.set(a.id, [...list.filter((r) => r !== a.run_id), a.run_id]);
      changed = true;
    }
  }
  if (changed) {
    version += 1;
    for (const l of listeners) l();
  }
}

/** 시험용 */
export function resetRunHistory(): void {
  histories.clear();
  version += 1;
  for (const l of listeners) l();
}

/** 이 실행 바로 앞의 같은 분석 id 실행 (없으면 null). */
export function usePreviousRun(pid: string, analysisId: string, runId: string | null): string | null {
  useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => version,
  );
  const list = historyOf(pid).get(analysisId) ?? [];
  const i = runId === null ? -1 : list.indexOf(runId);
  return i > 0 ? list[i - 1]! : null;
}

/** 상태를 받을 때마다 이력에 기록한다. */
export function useRecordRuns(pid: string, status: PlanStatus | null | undefined): void {
  useEffect(() => recordRuns(pid, status), [pid, status]);
}
