// 프로젝트 작업 공간 상태: 지금 스냅숏(head), 단계 상태, 변경 저장 도우미.
import { useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react';
import { api } from '../api/client';
import { qk, useDocsState, useSnapshot, useSnapshots } from '../api/hooks';
import type {
  ChangeOperation,
  ChangesResult,
  ConfirmResult,
  Project,
  SnapshotDetail,
  SnapshotInfo,
  UploadResult,
} from '../api/types';
import { computeSteps, type StepState } from '../lib/steps';
import { loadWorkspace, markFor, saveWorkspace, type WorkspaceState } from '../lib/workspace';

export interface WorkspaceApi {
  project: Project;
  ws: WorkspaceState;
  headId: string | undefined;
  head: SnapshotDetail | undefined;
  headLoading: boolean;
  snapshots: SnapshotInfo[];
  steps: StepState[];
  /** head 에 작업을 덧붙여 새 스냅숏을 만들고 head 로 삼는다. */
  applyChanges: (ops: ChangeOperation[]) => Promise<ChangesResult>;
  /** 원자료 스냅숏에 작업 목록을 처음부터 다시 적용한다 (되돌리기). 빈 목록이면 원자료가 head. */
  replayFromBase: (ops: ChangeOperation[]) => Promise<void>;
  /** 업로드 결과를 받아 새 원자료를 head 로 삼는다. */
  adoptUpload: (result: UploadResult) => void;
  /** 단계 완료 표시 (snapshotId 를 주면 그 스냅숏 기준, 없으면 지금 head 기준). */
  markStep: (step: 1 | 2, snapshotId?: string) => Promise<void>;
  confirmSample: () => Promise<ConfirmResult>;
}

const Ctx = createContext<WorkspaceApi | null>(null);

function latestSnapshot(list: SnapshotInfo[]): SnapshotInfo | undefined {
  return list.reduce<SnapshotInfo | undefined>(
    (a, s) => (a === undefined || s.created_at > a.created_at ? s : a),
    undefined,
  );
}

export function WorkspaceProvider({ project, children }: { project: Project; children: ReactNode }) {
  const pid = project.id;
  const qc = useQueryClient();
  const [ws, setWs] = useState<WorkspaceState>(() => loadWorkspace(pid));
  const snapshotsQ = useSnapshots(pid);
  const snapshots = useMemo(() => snapshotsQ.data?.snapshots ?? [], [snapshotsQ.data]);

  const headId = useMemo(() => {
    if (
      ws.headSnapshotId &&
      (snapshotsQ.data === undefined || snapshots.some((s) => s.id === ws.headSnapshotId))
    ) {
      return ws.headSnapshotId;
    }
    return latestSnapshot(snapshots)?.id;
  }, [ws.headSnapshotId, snapshots, snapshotsQ.data]);

  const headQ = useSnapshot(pid, headId);
  const head = headQ.data;
  const sampleReady = ws.sample !== undefined && head !== undefined && ws.sample.snapshotHash === head.hash;
  const docsQ = useDocsState(pid, sampleReady);
  const steps = useMemo(() => computeSteps(head, ws, docsQ.data), [head, ws, docsQ.data]);

  const update = useCallback(
    (fn: (prev: WorkspaceState) => WorkspaceState) => {
      setWs((prev) => {
        const next = fn(prev);
        saveWorkspace(pid, next);
        return next;
      });
    },
    [pid],
  );

  const refreshSnapshots = useCallback(
    () => qc.invalidateQueries({ queryKey: qk.snapshots(pid) }),
    [qc, pid],
  );

  const applyChanges = useCallback(
    async (ops: ChangeOperation[]) => {
      if (headId === undefined) throw new Error('head 스냅숏이 없음');
      const res = await api.postChanges(pid, headId, ops);
      update((prev) => ({
        ...prev,
        headSnapshotId: res.snapshot_id,
        checks: { snapshotId: res.snapshot_id, issues: res.issues, small_groups: res.small_groups },
      }));
      await refreshSnapshots();
      return res;
    },
    [headId, pid, update, refreshSnapshots],
  );

  const replayFromBase = useCallback(
    async (ops: ChangeOperation[]) => {
      if (head === undefined) throw new Error('head 스냅숏이 없음');
      const base = head.base_snapshot_id;
      if (ops.length === 0) {
        update((prev) => ({ ...prev, headSnapshotId: base, checks: undefined }));
        return;
      }
      const res = await api.postChanges(pid, base, ops);
      update((prev) => ({
        ...prev,
        headSnapshotId: res.snapshot_id,
        checks: { snapshotId: res.snapshot_id, issues: res.issues, small_groups: res.small_groups },
      }));
      await refreshSnapshots();
    },
    [head, pid, update, refreshSnapshots],
  );

  const adoptUpload = useCallback(
    (r: UploadResult) => {
      update((prev) => ({
        ...prev,
        headSnapshotId: r.snapshot.id,
        upload: { ...r.upload, encoding: r.encoding, baseSnapshotId: r.snapshot.id },
        suggestedRoles: r.structure.suggested_roles,
        checks: {
          snapshotId: r.snapshot.id,
          issues: r.structure.issues,
          small_groups: r.structure.small_groups,
        },
      }));
      void refreshSnapshots();
    },
    [update, refreshSnapshots],
  );

  const markStep = useCallback(
    async (step: 1 | 2, snapshotId?: string) => {
      const detail =
        snapshotId === undefined
          ? head
          : await qc.fetchQuery({
              queryKey: qk.snapshot(pid, snapshotId),
              queryFn: () => api.getSnapshot(pid, snapshotId),
              staleTime: Infinity,
            });
      if (detail === undefined) return;
      update((prev) => ({
        ...prev,
        marks: { ...prev.marks, [step]: markFor(detail.base_snapshot_id, detail.changes) },
      }));
    },
    [head, pid, qc, update],
  );

  const confirmSample = useCallback(async () => {
    if (headId === undefined) throw new Error('head 스냅숏이 없음');
    const res = await api.confirmSample(pid, headId);
    if (res.confirmed) {
      update((prev) => ({
        ...prev,
        sample: {
          snapshotId: res.snapshot_id,
          n: res.n,
          sampleHash: res.sample_hash,
          snapshotHash: res.snapshot_hash,
        },
      }));
      void qc.invalidateQueries({ queryKey: qk.docs(pid) });
    }
    return res;
  }, [headId, pid, update, qc]);

  const value: WorkspaceApi = {
    project,
    ws,
    headId,
    head,
    headLoading: snapshotsQ.isLoading || (headId !== undefined && headQ.isLoading),
    snapshots,
    steps,
    applyChanges,
    replayFromBase,
    adoptUpload,
    markStep,
    confirmSample,
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useWorkspace(): WorkspaceApi {
  const v = useContext(Ctx);
  if (!v) throw new Error('WorkspaceProvider 밖에서 useWorkspace 를 씀');
  return v;
}
