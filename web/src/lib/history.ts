// 변경 기록 되돌리기: 지울 작업 하나를 뺀 나머지 목록을 원자료 스냅숏에 처음부터 다시 적용한다.
// (서버 POST …/changes 는 지정한 스냅숏의 기록 뒤에 덧붙이므로, 원자료 스냅숏에 보내면 새 기록이 된다.)
// 남은 목록에 undo 작업이 있으면 순번(target)을 새 번호로 고치고, 지운 작업을 대상으로 한 undo 는 함께 뺀다.
import type { ChangeEntry, ChangeOperation } from '../api/types';

export interface ReplayPlan {
  /** 원자료에 다시 적용할 작업 (비어 있으면 원자료 스냅숏 그대로) */
  operations: ChangeOperation[];
  /** 함께 빠진 순번 (지운 작업 + 그 작업을 대상으로 한 undo) */
  removed: number[];
}

export function planWithout(entries: readonly ChangeEntry[], seq: number): ReplayPlan {
  const removed = new Set<number>([seq]);
  // undo → 대상이 빠졌으면 그 undo 도 뺀다 (undo 의 undo 까지 따라감)
  let grew = true;
  while (grew) {
    grew = false;
    for (const e of entries) {
      if (e.op !== 'undo' || removed.has(e.seq)) continue;
      const target = (e.params as { target?: unknown }).target;
      if (typeof target === 'number' && removed.has(target)) {
        removed.add(e.seq);
        grew = true;
      }
    }
  }
  const kept = entries.filter((e) => !removed.has(e.seq));
  const renumber = new Map<number, number>();
  kept.forEach((e, i) => renumber.set(e.seq, i + 1));
  const operations: ChangeOperation[] = kept.map((e) => {
    if (e.op === 'undo') {
      const target = (e.params as { target: number }).target;
      return { op: e.op, params: { target: renumber.get(target) ?? target }, reason: e.reason };
    }
    return { op: e.op, params: e.params, reason: e.reason };
  });
  return { operations, removed: [...removed].sort((a, b) => a - b) };
}
