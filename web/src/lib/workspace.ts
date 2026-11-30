// 작업 상태는 서버가 가진다 (GET/PUT P/workspace). 여기에는 서버 응답에서 화면 상태를 끌어내는
// 순수 함수만 둔다 — 브라우저 저장소(localStorage)에 작업 상태를 두지 않는다.
// (F1 의 localStorage 작업 상태는 없앴다. 남아 있을 수 있는 옛 항목은 forgetWorkspace 로 지운다.)
import type { ConfirmedSampleInfo, Workspace } from '../api/types-workspace';

/** 화면이 읽는 작업 상태 요약 (useWorkspace().ws). 모두 서버 작업 상태에서 끌어낸다. */
export interface WorkspaceState {
  /** 지금 스냅숏 (서버 current_snapshot_id) */
  headSnapshotId?: string;
  /** 지금 스냅숏의 업로드 (서버 upload_id) */
  uploadId?: string;
  /** 확정한 분석 표본 (서버 confirmed_sample) */
  sample?: ConfirmedSample;
}

export interface ConfirmedSample {
  snapshotId: string;
  n: number;
  sampleHash: string;
  confirmedAt: string;
}

export function emptyWorkspace(): WorkspaceState {
  return {};
}

function sampleOf(c: ConfirmedSampleInfo | null): ConfirmedSample | undefined {
  if (c === null) return undefined;
  return { snapshotId: c.snapshot_id, n: c.n, sampleHash: c.sample_hash, confirmedAt: c.confirmed_at };
}

export function workspaceState(ws: Workspace | undefined): WorkspaceState {
  if (ws === undefined) return emptyWorkspace();
  return {
    headSnapshotId: ws.current_snapshot_id ?? undefined,
    uploadId: ws.upload_id ?? undefined,
    sample: sampleOf(ws.confirmed_sample),
  };
}

/** 확정한 표본이 지금 스냅숏의 것인지 (4~9단계를 여는 조건). */
export function sampleIsCurrent(ws: Workspace | undefined): boolean {
  return (
    ws !== undefined &&
    ws.confirmed_sample !== null &&
    ws.current_snapshot_id !== null &&
    ws.confirmed_sample.snapshot_id === ws.current_snapshot_id
  );
}

const LEGACY_PREFIX = 'analysis03.ws.';

/** F1 이 localStorage 에 남겼을 수 있는 옛 작업 상태 항목을 지운다 (프로젝트 삭제·열기 때). */
export function forgetWorkspace(projectId: string, storage?: Storage): void {
  try {
    (storage ?? window.localStorage).removeItem(LEGACY_PREFIX + projectId);
  } catch {
    // 무시
  }
}
