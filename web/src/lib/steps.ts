// 9단계 상태 계산 (스냅숏·문서 버전에서 끌어냄; 화면 밖 상태를 새로 만들지 않음).
//
// - 1 업로드 / 2 클린징: 완료 표시(StepMark) 때의 작업 목록 앞부분이 지금 head 의 같은 길이 앞부분과
//   같으면 완료, 다르면(되돌리기·새 업로드로 앞 기록이 바뀜) "재실행 필요".
// - 3 인구통계·분석 표본: 확정한 표본의 스냅숏 해시 = head 해시이면 완료, 다르면 "재실행 필요".
// - 4 변수 매핑: mapping 문서가 있으면 완료. 문서의 sample_snapshot_id 가 확정 표본과 다르면 "재실행 필요".
// - 6 연구모형 / 7 가설: model / hypotheses 문서가 있으면 완료. 앞 문서가 더 나중에 바뀌었으면 "재실행 필요".
// - 5, 8, 9: 아직 상태를 알려 주는 API 가 없어 언제나 시작 전 (뒤 작업에서 이 표를 채운다).
// - 앞 단계가 "재실행 필요"이면 그 뒤의 완료 단계도 "재실행 필요".
// - 잠김: 2·3 단계는 자료가 있어야, 4~9 단계는 분석 표본이 확정(완료)되어야 열린다.
import type { DocRecord, DocVersions, SnapshotDetail } from '../api/types';
import { opsDigest, type StepMark, type WorkspaceState } from './workspace';

export type StepStatus = 'not_started' | 'done' | 'stale';

export interface StepState {
  n: number;
  status: StepStatus;
  locked: boolean;
}

export interface DocsState {
  mapping?: { versions: DocVersions['versions']; latest?: DocRecord | null };
  model?: { versions: DocVersions['versions'] };
  hypotheses?: { versions: DocVersions['versions'] };
}

export const STEP_COUNT = 9;

function markStatus(mark: StepMark | undefined, head: SnapshotDetail | undefined): StepStatus {
  if (mark === undefined || head === undefined) return 'not_started';
  if (mark.baseId !== head.base_snapshot_id) return 'stale';
  if (head.changes.length < mark.nOps) return 'stale';
  return opsDigest(head.changes, mark.nOps) === mark.digest ? 'done' : 'stale';
}

function latestTime(versions: DocVersions['versions'] | undefined): string | null {
  if (!versions || versions.length === 0) return null;
  return versions.reduce((a, v) => (v.created_at > a ? v.created_at : a), versions[0]!.created_at);
}

function sampleSnapshotOf(doc: DocRecord | null | undefined): string | null {
  const body = doc?.body;
  if (typeof body === 'object' && body !== null && 'sample_snapshot_id' in body) {
    const v = (body as { sample_snapshot_id: unknown }).sample_snapshot_id;
    return typeof v === 'string' ? v : null;
  }
  return null;
}

export function computeSteps(
  head: SnapshotDetail | undefined,
  ws: WorkspaceState,
  docs: DocsState = {},
): StepState[] {
  const status: StepStatus[] = new Array<StepStatus>(STEP_COUNT).fill('not_started');
  status[0] = markStatus(ws.marks[1], head);
  status[1] = markStatus(ws.marks[2], head);
  if (ws.sample && head) status[2] = ws.sample.snapshotHash === head.hash ? 'done' : 'stale';
  else if (ws.sample) status[2] = 'stale';

  const mappingTime = latestTime(docs.mapping?.versions);
  if (mappingTime !== null) {
    const docSample = sampleSnapshotOf(docs.mapping?.latest);
    status[3] = ws.sample && docSample === ws.sample.snapshotId ? 'done' : 'stale';
  }
  const modelTime = latestTime(docs.model?.versions);
  if (modelTime !== null) status[5] = mappingTime !== null && mappingTime > modelTime ? 'stale' : 'done';
  const hypTime = latestTime(docs.hypotheses?.versions);
  if (hypTime !== null) status[6] = modelTime !== null && modelTime > hypTime ? 'stale' : 'done';

  // 앞 단계가 재실행 필요이면 뒤의 완료 단계도 재실행 필요
  let staleBefore = false;
  for (let i = 0; i < STEP_COUNT; i += 1) {
    if (staleBefore && status[i] === 'done') status[i] = 'stale';
    if (status[i] === 'stale') staleBefore = true;
  }

  const hasData = head !== undefined;
  const sampleReady = status[2] === 'done';
  return status.map((s, i) => ({
    n: i + 1,
    status: s,
    locked: i === 0 ? false : i <= 2 ? !hasData : !sampleReady,
  }));
}

export function doneCount(steps: readonly StepState[]): number {
  return steps.filter((s) => s.status === 'done').length;
}
