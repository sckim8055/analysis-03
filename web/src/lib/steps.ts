// 9단계 상태: 서버 작업 상태(GET P/workspace 의 steps)를 그대로 쓴다. 화면은 상태를 따로 계산하지 않는다.
// - status: 서버 state (not_started / done / stale = "재실행 필요"), reasons: 서버 사유 코드
// - 잠김(화면 규칙): 2·3 단계는 지금 스냅숏이 있어야, 4~9 단계는 확정한 분석 표본이 지금 스냅숏의 것이어야 열린다.
//   (서버가 앞 단계 때문에 "재실행 필요"로 표시한 단계도 잠그지 않는다 — 사용자가 다시 할 수 있어야 하므로.)
import type { Workspace } from '../api/types-workspace';
import { sampleIsCurrent } from './workspace';

export type StepStatus = 'not_started' | 'done' | 'stale';

export interface StepState {
  n: number;
  status: StepStatus;
  locked: boolean;
  /** 서버 사유 코드 (예: snapshot_changed, earlier_step_2) */
  reasons: string[];
  /** 사용자가 완료로 표시했는지 (서버 marked_done) */
  markedDone: boolean;
}

export const STEP_COUNT = 9;

function statusOf(state: string | undefined): StepStatus {
  return state === 'done' || state === 'stale' ? state : 'not_started';
}

export function computeSteps(ws: Workspace | undefined): StepState[] {
  const hasData = ws?.current_snapshot_id != null;
  const sampleReady = sampleIsCurrent(ws);
  const out: StepState[] = [];
  for (let i = 0; i < STEP_COUNT; i += 1) {
    const s = ws?.steps.find((x) => x.step === i + 1);
    out.push({
      n: i + 1,
      status: statusOf(s?.state),
      locked: i === 0 ? false : i <= 2 ? !hasData : !sampleReady,
      reasons: s?.reasons ?? [],
      markedDone: s?.marked_done ?? false,
    });
  }
  return out;
}

export function doneCount(steps: readonly StepState[]): number {
  return steps.filter((s) => s.status === 'done').length;
}
