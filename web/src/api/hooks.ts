// react-query 훅 (서버 상태). 키는 qk 한 곳에서 만든다.
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback } from 'react';
import { ApiError, api } from './client';
import type { DocKind, RowRecord, RowsPage } from './types';
import type { DocPutResult } from './types-analysis';
import type { PlanDoc } from './types-results';

function isNotFound(err: unknown): boolean {
  return err instanceof ApiError && err.status === 404;
}

export const qk = {
  projects: ['projects'] as const,
  project: (id: string) => ['project', id] as const,
  snapshots: (pid: string) => ['snapshots', pid] as const,
  snapshot: (pid: string, sid: string) => ['snapshot', pid, sid] as const,
  rowsAll: (pid: string, sid: string) => ['rows-all', pid, sid] as const,
  rowsEdge: (pid: string, sid: string) => ['rows-edge', pid, sid] as const,
  docs: (pid: string) => ['docs', pid] as const,
  // F2
  meta: ['meta'] as const,
  workspace: (pid: string) => ['workspace', pid] as const,
  uploads: (pid: string) => ['uploads', pid] as const,
  upload: (pid: string, uid: string) => ['upload', pid, uid] as const,
  profile: (pid: string, sid: string, column: string) => ['profile', pid, sid, column] as const,
  categories: (pid: string, sid: string, threshold: number) => ['categories', pid, sid, threshold] as const,
  codeSuggestion: (pid: string, sid: string, column: string) =>
    ['code-suggestion', pid, sid, column] as const,
  docVersions: (pid: string, kind: DocKind) => ['doc-versions', pid, kind] as const,
  doc: (pid: string, kind: DocKind, version: number | 'latest') => ['doc', pid, kind, version] as const,
  runTables: (pid: string, rid: string) => ['run-tables', pid, rid] as const,
  runTablesAll: (pid: string) => ['run-tables', pid] as const,
  runTablesCompared: (pid: string, rid: string, to: string) =>
    ['run-tables', pid, rid, 'compare', to] as const,
  planRuns: (pid: string, analysisId: string) => ['plan-runs', pid, analysisId] as const,
  groupTables: (pid: string, analysisId: string) => ['run-tables', pid, 'group', analysisId] as const,
  // 6~9단계
  templates: ['templates'] as const,
  plan: (pid: string) => ['plan', pid] as const,
  planStatus: (pid: string) => ['plan-status', pid] as const,
  evaluation: (pid: string) => ['evaluation', pid] as const,
  run: (pid: string, rid: string) => ['run', pid, rid] as const,
  spss: (pid: string, rid: string) => ['spss', pid, rid] as const,
  spssAll: (pid: string) => ['spss', pid] as const,
};

export const ALL_ROWS_PAGE = 500;

export function useProjects() {
  return useQuery({ queryKey: qk.projects, queryFn: api.listProjects });
}

export function useProject(id: string) {
  return useQuery({ queryKey: qk.project(id), queryFn: () => api.getProject(id) });
}

export function useSnapshots(pid: string) {
  return useQuery({ queryKey: qk.snapshots(pid), queryFn: () => api.listSnapshots(pid) });
}

export function useSnapshot(pid: string, sid: string | undefined) {
  return useQuery({
    queryKey: qk.snapshot(pid, sid ?? ''),
    queryFn: () => api.getSnapshot(pid, sid!),
    enabled: sid !== undefined,
    staleTime: Infinity, // 스냅숏은 바뀌지 않는다
  });
}

/** 스냅숏의 모든 행 (프로파일·빈도표용; 500행씩 차례로). */
export async function fetchAllRows(pid: string, sid: string, signal?: AbortSignal): Promise<RowsPage> {
  const firstPage = await api.getRows(pid, sid, 0, ALL_ROWS_PAGE, signal);
  const rows: RowRecord[] = [...firstPage.rows];
  while (rows.length < firstPage.total) {
    const page = await api.getRows(pid, sid, rows.length, ALL_ROWS_PAGE, signal);
    if (page.rows.length === 0) break;
    rows.push(...page.rows);
  }
  return { ...firstPage, offset: 0, limit: rows.length, rows };
}

export function useAllRows(pid: string, sid: string | undefined) {
  return useQuery({
    queryKey: qk.rowsAll(pid, sid ?? ''),
    queryFn: ({ signal }) => fetchAllRows(pid, sid!, signal),
    enabled: sid !== undefined,
    staleTime: Infinity,
  });
}

/** 앞 5행·뒤 5행 */
export function useEdgeRows(pid: string, sid: string | undefined, n: number, total: number | undefined) {
  return useQuery({
    queryKey: [...qk.rowsEdge(pid, sid ?? ''), n, total],
    queryFn: async () => {
      const head = await api.getRows(pid, sid!, 0, n);
      const start = Math.max(0, head.total - n);
      const tail = start === 0 ? head : await api.getRows(pid, sid!, start, n);
      return { head, tail };
    },
    enabled: sid !== undefined,
    staleTime: Infinity,
  });
}

// ---- F2 ----
export function useMeta() {
  return useQuery({ queryKey: qk.meta, queryFn: api.meta, staleTime: Infinity });
}

export function useUploads(pid: string) {
  return useQuery({ queryKey: qk.uploads(pid), queryFn: () => api.listUploads(pid) });
}

/** 업로드 정보와 업로드 때의 구조 (역할 제안 포함). */
export function useUploadDetail(pid: string, uid: string | undefined) {
  return useQuery({
    queryKey: qk.upload(pid, uid ?? ''),
    queryFn: () => api.getUpload(pid, uid!),
    enabled: uid !== undefined,
    staleTime: Infinity,
  });
}

/** 변수 프로파일 (서버 dataprep.column_profile). */
export function useProfile(pid: string, sid: string | undefined, column: string) {
  return useQuery({
    queryKey: qk.profile(pid, sid ?? '', column),
    queryFn: () => api.getProfile(pid, sid!, column),
    enabled: sid !== undefined && column !== '',
    staleTime: Infinity,
  });
}

/**
 * 인구통계 범주 빈도와 소수 집단 (서버 dataprep.category_frequencies).
 * threshold: 숫자 = 그 기준, undefined = 서버 기본값, null = 아직 모름 (읽지 않음).
 */
export function useCategories(pid: string, sid: string | undefined, threshold?: number | null) {
  return useQuery({
    queryKey: qk.categories(pid, sid ?? '', threshold ?? -1),
    queryFn: () => api.getCategories(pid, sid!, threshold ?? undefined),
    enabled: sid !== undefined && threshold !== null,
    staleTime: Infinity,
  });
}

export function useCodeSuggestion(pid: string, sid: string, column: string) {
  return useQuery({
    queryKey: qk.codeSuggestion(pid, sid, column),
    queryFn: () => api.getCodeSuggestion(pid, sid, column),
    staleTime: Infinity,
  });
}

export function useDocVersions(pid: string, kind: DocKind) {
  return useQuery({ queryKey: qk.docVersions(pid, kind), queryFn: () => api.docVersionList(pid, kind) });
}

/** 문서 본문 (version 이 없으면 최신; 없으면 null). */
export function useDoc<B>(pid: string, kind: DocKind, version?: number, enabled = true) {
  return useQuery({
    queryKey: qk.doc(pid, kind, version ?? 'latest'),
    enabled,
    queryFn: async () => {
      try {
        return await api.getDocBody<B>(pid, kind, version);
      } catch (err) {
        if (isNotFound(err)) return null;
        throw err;
      }
    },
  });
}

/** 실행 결과 표 (서버가 만든 표시 문자열). 설정이 바뀌면 qk.runTablesAll 로 다시 읽는다. */
export function useRunTables(pid: string, rid: string | null | undefined) {
  return useQuery({
    queryKey: qk.runTables(pid, rid ?? ''),
    queryFn: () => api.getRunTables(pid, rid!),
    enabled: typeof rid === 'string',
    staleTime: Infinity,
  });
}

/** 저장된 분석 계획 (없으면 null). 7·8·9단계와 위 막대가 함께 쓴다. */
export function usePlan(pid: string, enabled = true) {
  return useQuery({
    queryKey: qk.plan(pid),
    enabled,
    queryFn: async (): Promise<PlanDoc | null> => {
      try {
        return await api.getPlan(pid);
      } catch (err) {
        if (isNotFound(err)) return null;
        throw err;
      }
    },
  });
}

/**
 * 계획·실행이 바뀐 뒤 다시 읽을 것들 (계획, 계획 상태, 판정, 작업 상태).
 * made 를 주면 (POST /plan 응답) 계획은 다시 읽지 않고 그 응답을 캐시에 넣는다.
 */
export function useInvalidatePlan(pid: string) {
  const qc = useQueryClient();
  return useCallback(
    (made?: DocPutResult & PlanDoc) => {
      if (made !== undefined) qc.setQueryData(qk.plan(pid), made);
      return Promise.all([
        made === undefined ? qc.invalidateQueries({ queryKey: qk.plan(pid) }) : null,
        qc.invalidateQueries({ queryKey: qk.planStatus(pid) }),
        qc.invalidateQueries({ queryKey: qk.evaluation(pid) }),
        qc.invalidateQueries({ queryKey: qk.workspace(pid) }),
      ]);
    },
    [qc, pid],
  );
}

/** 같은 분석 id 의 끝난 실행 기록 (서버; 새로 고쳐도 남음). */
export function usePlanRuns(pid: string, analysisId: string, enabled = true) {
  return useQuery({
    queryKey: qk.planRuns(pid, analysisId),
    queryFn: () => api.planRuns(pid, analysisId),
    enabled,
  });
}

/** 실행 결과 표를 다른 실행과 비교해 읽는다 (칸마다 서버가 changed 를 붙임). */
export function useRunTablesCompared(pid: string, rid: string | null, compareTo: string | null) {
  return useQuery({
    queryKey: qk.runTablesCompared(pid, rid ?? '', compareTo ?? ''),
    queryFn: () => api.getRunTablesCompared(pid, rid!, compareTo!),
    enabled: rid !== null && compareTo !== null,
    staleTime: Infinity,
  });
}

/** 전체 | 집단별 실행을 서버가 나란히 붙인 표 (넓으면 서버가 차례로 쌓음). */
export function useGroupTables(pid: string, analysisId: string, enabled: boolean) {
  return useQuery({
    queryKey: qk.groupTables(pid, analysisId),
    queryFn: () => api.groupTables(pid, analysisId, 'side_by_side'),
    enabled,
  });
}
