import { describe, expect, it } from 'vitest';
import { groupsOf, planDrop, planMerge, planUngroup, type PlanInput } from './remerge';

const base: PlanInput = {
  source: 'region',
  column: 'region_r',
  sourceCodes: [1, 2, 3, 4],
  sourceLabels: { '1': '권역1', '2': '권역2', '3': '권역3', '4': '권역4' },
  derivedLabels: {},
  current: [],
  nextCode: 5,
  exists: false,
};

const merged: PlanInput = {
  ...base,
  exists: true,
  current: [
    [3, 5],
    [4, 5],
  ],
  derivedLabels: { '1': '권역1', '2': '권역2', '5': '권역3·4' },
};

describe('F8 병합 정의 만들기 (remerge)', () => {
  it('처음 병합: 새 열 만들기 — 바뀌는 코드만 mapping, 값 라벨은 새 열의 모든 코드', () => {
    const plan = planMerge(base, [3, 4], '권역3·4')!;
    expect(plan.operation).toEqual({
      op: 'recode_to_new_column',
      params: {
        source: 'region',
        new_name: 'region_r',
        mapping: [
          [3, 5],
          [4, 5],
        ],
        labels: { '1': '권역1', '2': '권역2', '5': '권역3·4' },
      },
      reason: '',
    });
  });

  it('다시 정의: 지금 묶음은 두고 새 묶음은 비어 있는 다음 코드 — {3,4}→5 와 {1,2}→6 을 한 열에 (전체 정의를 보냄)', () => {
    const plan = planMerge(merged, [1, 2], '권역1·2')!;
    expect(plan.newCode).toBe(6);
    expect(plan.operation).toEqual({
      op: 'redefine_derived_column',
      params: {
        column: 'region_r',
        source: 'region',
        mapping: [
          [1, 6],
          [2, 6],
          [3, 5],
          [4, 5],
        ],
        labels: { '5': '권역3·4', '6': '권역1·2' },
      },
      reason: '',
    });
    expect(groupsOf(merged.sourceCodes, plan.mapping)).toEqual([
      { code: 5, sources: [3, 4] },
      { code: 6, sources: [1, 2] },
    ]);
  });

  it('고른 범주가 다른 묶음에 있으면 빼고, 하나만 남은 묶음은 풀어 원래 코드·라벨로; 빈 코드는 다시 씀', () => {
    // {3,4}→5 에서 {2,3} 을 고르면 4 는 혼자 남아 4 로 돌아가고, 5 는 비므로 새 묶음이 5
    const plan = planMerge(merged, [2, 3], '권역2·3')!;
    expect(plan.mapping).toEqual([
      [2, 5],
      [3, 5],
    ]);
    expect(plan.labels).toEqual({ '1': '권역1', '4': '권역4', '5': '권역2·3' });
  });

  it('F7 때 정의 (병합 코드가 원래 코드 중 하나: [[3,3],[4,3]]) 도 묶음으로 읽고, 풀면 원래 라벨', () => {
    const f7: PlanInput = {
      ...merged,
      current: [
        [3, 3],
        [4, 3],
      ],
      derivedLabels: { '1': '권역1', '2': '권역2', '3': '권역3·4' },
    };
    expect(groupsOf(f7.sourceCodes, f7.current)).toEqual([{ code: 3, sources: [3, 4] }]);
    expect(planUngroup(f7, 3)!.operation).toEqual(planDrop('region_r'));
    const plan = planMerge(f7, [1, 2], '권역1·2')!;
    expect(plan.mapping).toEqual([
      [1, 5],
      [2, 5],
      [4, 3],
    ]);
    expect(plan.labels).toEqual({ '3': '권역3·4', '5': '권역1·2' });
  });

  it('묶음 하나 풀기: 남은 묶음이 있으면 다시 정의, 없으면 병합 풀기(열 지우기)', () => {
    const two: PlanInput = {
      ...merged,
      current: [
        [1, 6],
        [2, 6],
        [3, 5],
        [4, 5],
      ],
      derivedLabels: { '5': '권역3·4', '6': '권역1·2' },
    };
    const plan = planUngroup(two, 6)!;
    expect(plan.operation).toEqual({
      op: 'redefine_derived_column',
      params: {
        column: 'region_r',
        source: 'region',
        mapping: [
          [3, 5],
          [4, 5],
        ],
        labels: { '1': '권역1', '2': '권역2', '5': '권역3·4' },
      },
      reason: '',
    });
    expect(planUngroup(merged, 5)!.operation).toEqual({
      op: 'drop_derived_column',
      params: { column: 'region_r' },
      reason: '',
    });
    expect(planUngroup(base, 5)).toBeNull(); // 새 열이 없으면 풀 것이 없음
  });
});
