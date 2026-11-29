// react-query 훅 (서버 상태). 키는 qk 한 곳에서 만든다.
import { useQuery } from '@tanstack/react-query';
import { api } from './client';
import type { RowRecord, RowsPage } from './types';
import type { DocsState } from '../lib/steps';

export const qk = {
  projects: ['projects'] as const,
  project: (id: string) => ['project', id] as const,
  snapshots: (pid: string) => ['snapshots', pid] as const,
  snapshot: (pid: string, sid: string) => ['snapshot', pid, sid] as const,
  rowsAll: (pid: string, sid: string) => ['rows-all', pid, sid] as const,
  rowsEdge: (pid: string, sid: string) => ['rows-edge', pid, sid] as const,
  docs: (pid: string) => ['docs', pid] as const,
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

/** 4~9단계 상태 계산용 문서 버전 (mapping 은 최신 본문까지). */
export function useDocsState(pid: string, enabled: boolean) {
  return useQuery({
    queryKey: qk.docs(pid),
    enabled,
    queryFn: async (): Promise<DocsState> => {
      const [mapping, model, hypotheses] = await Promise.all([
        api.docVersions(pid, 'mapping'),
        api.docVersions(pid, 'model'),
        api.docVersions(pid, 'hypotheses'),
      ]);
      const latest = mapping.versions.length > 0 ? await api.getDoc(pid, 'mapping') : null;
      return {
        mapping: { versions: mapping.versions, latest },
        model: { versions: model.versions },
        hypotheses: { versions: hypotheses.versions },
      };
    },
  });
}
