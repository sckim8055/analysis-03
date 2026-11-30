// 프로젝트 작업 공간 상태. 모두 서버에서 온다 (GET/PUT P/workspace — 지금 스냅숏, 확정한 표본,
// 단계 상태와 "재실행 필요" 사유). 브라우저에는 작업 상태를 저장하지 않는다.
// 다른 단계 화면은 useWorkspace() 로만 읽는다 (아래 WorkspaceApi 의 이름은 F1 과 같게 유지).
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useMemo, type ReactNode } from 'react';
import { api } from '../api/client';
import { qk, useMeta, useSnapshots } from '../api/hooks';
import type {
  ChangeOperation,
  ChangesResult,
  ConfirmResult,
  Project,
  SnapshotDetail,
  SnapshotInfo,
  UploadResult,
} from '../api/types';
import type { Meta, Workspace } from '../api/types-workspace';
import { computeSteps, type StepState } from '../lib/steps';
import { workspaceState, type WorkspaceState } from '../lib/workspace';

export interface WorkspaceApi {
  project: Project;
  /** 서버 작업 상태의 요약 (지금 스냅숏, 업로드, 확정한 표본) */
  ws: WorkspaceState;
  /** 서버 작업 상태 원본 (GET P/workspace) */
  workspace: Workspace | undefined;
  workspaceError: unknown;
  headId: string | undefined;
  head: SnapshotDetail | undefined;
  headLoading: boolean;
  snapshots: SnapshotInfo[];
  steps: StepState[];
  /** 서버 한도·기준값 (GET /meta) */
  meta: Meta | undefined;
  /** 지금 스냅숏에 작업을 덧붙여 새 스냅숏을 만든다 (서버가 지금 스냅숏으로 삼음). */
  applyChanges: (ops: ChangeOperation[]) => Promise<ChangesResult>;
  /** 원자료 스냅숏에 작업 목록을 처음부터 다시 적용한다 (되돌리기). 빈 목록이면 원자료가 지금 스냅숏. */
  replayFromBase: (ops: ChangeOperation[]) => Promise<void>;
  /** 업로드가 끝났음을 알린다 (서버가 새 원자료를 지금 스냅숏으로 삼았으므로 다시 읽음). */
  adoptUpload: (result: UploadResult) => void;
  /** 단계 완료 표시 (서버 PUT P/workspace steps; 지금 스냅숏 기준으로 서버가 기록). */
  markStep: (step: number, done?: boolean) => Promise<void>;
  confirmSample: () => Promise<ConfirmResult>;
  /** 작업 상태를 서버에서 다시 읽는다 (문서 저장 뒤 등). */
  refreshWorkspace: () => Promise<void>;
}

const Ctx = createContext<WorkspaceApi | null>(null);

export function useWorkspaceQuery(pid: string) {
  return useQuery({ queryKey: qk.workspace(pid), queryFn: () => api.getWorkspace(pid) });
}

export function WorkspaceProvider({ project, children }: { project: Project; children: ReactNode }) {
  const pid = project.id;
  const qc = useQueryClient();
  const wsQ = useWorkspaceQuery(pid);
  const meta = useMeta();
  const snapshotsQ = useSnapshots(pid);
  const snapshots = useMemo(() => snapshotsQ.data?.snapshots ?? [], [snapshotsQ.data]);
  const workspace = wsQ.data;
  const ws = useMemo(() => workspaceState(workspace), [workspace]);
  const headId = ws.headSnapshotId;
  // F7: 변경 뒤 새 스냅숏을 읽는 동안 앞 스냅숏을 그대로 둔다 (단계 화면이 "불러오는 중"으로 바뀌며 입력 위치·펼침
  // 상태를 잃지 않게). 스냅숏은 바뀌지 않으므로 키와 캐시는 useSnapshot 과 같다.
  const headQ = useQuery({
    queryKey: qk.snapshot(pid, headId ?? ''),
    queryFn: () => api.getSnapshot(pid, headId!),
    enabled: headId !== undefined,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  });
  const steps = useMemo(() => computeSteps(workspace), [workspace]);

  const setWorkspace = useCallback((next: Workspace) => qc.setQueryData(qk.workspace(pid), next), [qc, pid]);

  const refreshWorkspace = useCallback(async () => {
    await qc.invalidateQueries({ queryKey: qk.workspace(pid) });
  }, [qc, pid]);

  const afterSnapshotChange = useCallback(async () => {
    await Promise.all([
      qc.invalidateQueries({ queryKey: qk.workspace(pid) }),
      qc.invalidateQueries({ queryKey: qk.snapshots(pid) }),
    ]);
  }, [qc, pid]);

  const applyChanges = useCallback(
    async (ops: ChangeOperation[]) => {
      if (headId === undefined) throw new Error('지금 스냅숏이 없음');
      const res = await api.postChanges(pid, headId, ops);
      // F8: 같은 내용의 스냅숏으로 합쳐지면 (예: 되돌려 앞 정의로) 서버는 방금 기록으로 다시 푼다 — 화면도 다시 읽기
      if (!res.snapshot_created) await qc.invalidateQueries({ queryKey: qk.snapshot(pid, res.snapshot_id) });
      await afterSnapshotChange();
      return res;
    },
    [headId, pid, afterSnapshotChange, qc],
  );

  const replayFromBase = useCallback(
    async (ops: ChangeOperation[]) => {
      const head = headQ.data;
      if (head === undefined) throw new Error('지금 스냅숏이 없음');
      const base = head.base_snapshot_id;
      if (ops.length === 0) {
        setWorkspace(await api.putWorkspace(pid, { current_snapshot_id: base }));
        return;
      }
      const res = await api.postChanges(pid, base, ops);
      if (!res.snapshot_created) await qc.invalidateQueries({ queryKey: qk.snapshot(pid, res.snapshot_id) });
      await afterSnapshotChange();
    },
    [headQ.data, pid, setWorkspace, afterSnapshotChange, qc],
  );

  const adoptUpload = useCallback(() => {
    void afterSnapshotChange();
    void qc.invalidateQueries({ queryKey: qk.uploads(pid) });
  }, [afterSnapshotChange, qc, pid]);

  const markStep = useCallback(
    async (step: number, done = true) => {
      setWorkspace(await api.putWorkspace(pid, { steps: { [String(step)]: { done } } }));
    },
    [pid, setWorkspace],
  );

  const confirmSample = useCallback(async () => {
    if (headId === undefined) throw new Error('지금 스냅숏이 없음');
    const res = await api.confirmSample(pid, headId);
    await refreshWorkspace();
    return res;
  }, [headId, pid, refreshWorkspace]);

  const value: WorkspaceApi = {
    project,
    ws,
    workspace,
    workspaceError: wsQ.error,
    headId,
    head: headQ.data,
    headLoading: wsQ.isLoading || (headId !== undefined && headQ.isLoading),
    snapshots,
    steps,
    meta: meta.data,
    applyChanges,
    replayFromBase,
    adoptUpload,
    markStep,
    confirmSample,
    refreshWorkspace,
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useWorkspace(): WorkspaceApi {
  const v = useContext(Ctx);
  if (!v) throw new Error('WorkspaceProvider 밖에서 useWorkspace 를 씀');
  return v;
}
