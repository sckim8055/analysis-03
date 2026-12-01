// F7: 변수 프로파일을 쪽으로 나눠 읽는다 (GET P/snapshots/{sid}/profile?offset=&limit=). 변수가 100개를 넘어도
// 한 번에 한 쪽(PROFILE_PAGE 개)씩 서버가 계산하고, 화면은 받은 프로파일을 그대로 쓴다 (세지 않음).
import { keepPreviousData, useQueries, useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';
import { requestJson } from '../../../api/client';
import type { ColumnProfile, ProfilePage } from '../../../api/types-workspace';

// T-55: 서버의 한 쪽 최대 열 수 (PROFILE_MAX_COLUMNS) 와 같게
export const PROFILE_PAGE = 50;

function fetchPage(pid: string, sid: string, offset: number): Promise<ProfilePage> {
  return requestJson<ProfilePage>(
    'GET',
    `/projects/${encodeURIComponent(pid)}/snapshots/${encodeURIComponent(sid)}/profile`,
    { query: { offset, limit: PROFILE_PAGE } },
  );
}

const key = (pid: string, sid: string, offset: number) => ['profilePage', pid, sid, offset] as const;

export interface ProfilesState {
  /** 열 이름 → 프로파일 (받은 쪽만) */
  byColumn: Map<string, ColumnProfile>;
  total: number | undefined;
  loading: boolean;
  error: unknown;
}

/** 지금 스냅숏의 모든 열 프로파일 (첫 쪽을 받은 뒤 나머지 쪽을 함께 받음; 새 스냅숏을 읽는 동안 앞 것을 둠). */
export function useProfilePages(pid: string, sid: string | undefined): ProfilesState {
  const first = useQuery({
    queryKey: key(pid, sid ?? '', 0),
    queryFn: () => fetchPage(pid, sid!, 0),
    enabled: sid !== undefined,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  });
  const total = first.data?.total_columns;
  const offsets = useMemo(() => {
    const out: number[] = [];
    for (let o = PROFILE_PAGE; total !== undefined && o < total; o += PROFILE_PAGE) out.push(o);
    return out;
  }, [total]);
  const rest = useQueries({
    queries: offsets.map((o) => ({
      queryKey: key(pid, sid ?? '', o),
      queryFn: () => fetchPage(pid, sid!, o),
      enabled: sid !== undefined,
      staleTime: Infinity,
      placeholderData: keepPreviousData,
    })),
  });
  const pages = [first, ...rest];
  const data = pages.map((q) => q.data);
  // 쪽 묶음이 바뀔 때만 다시 모은다 (쪽 수가 바뀌어도 의존성 길이는 하나)
  const stamp = data.map((d) => (d ? `${d.snapshot_id}:${d.offset}` : '-')).join(',');
  const byColumn = useMemo(() => {
    const m = new Map<string, ColumnProfile>();
    for (const page of data) for (const p of page?.profiles ?? []) m.set(p.column, p);
    return m;
  }, [stamp]);
  return {
    byColumn,
    total,
    loading: pages.some((q) => q.isLoading),
    error: pages.find((q) => q.error)?.error ?? null,
  };
}
