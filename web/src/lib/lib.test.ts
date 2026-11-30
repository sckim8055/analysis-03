import { describe, expect, it } from 'vitest';
import type { ChangeEntry } from '../api/types';
import { fx } from '../test/fixtures';
import { fx2, IDS2 } from '../test/fixtures-f2';
import {
  byValueOrder,
  codeKey,
  columnKind,
  displayCell,
  parseCellInput,
  parseRowIds,
  parseStrictNumber,
  shortHash,
} from './cells';
import { formatBytes, formatCount, percent } from './counts';
import { planWithout } from './history';
import { computeSteps } from './steps';
import { purgeLegacyStorage, sampleIsCurrent, workspaceState } from './workspace';

describe('counts', () => {
  it('개수·크기·진행률', () => {
    expect(formatCount(1234567)).toBe('1,234,567');
    expect(formatBytes(83934)).toBe('82 KB');
    expect(formatBytes(50 * 1024 * 1024)).toBe('50 MB');
    expect(formatBytes(512)).toBe('512 B');
    expect(percent(1, 9)).toBe(11);
    expect(percent(0, 0)).toBe(0);
  });
});

describe('cells', () => {
  it('셀 표시는 서버 값 그대로', () => {
    expect(displayCell(null)).toBe('(결측)');
    expect(displayCell(37.78)).toBe('37.78');
    expect(displayCell(-0.5908892848504718)).toBe('-0.5908892848504718');
    expect(displayCell('남자')).toBe('남자');
    expect(shortHash('52954d5f3c6a63fc241bc07a')).toBe('52954d5f3c6a');
  });

  it('엄격한 숫자 해석 (dataprep 규칙)', () => {
    expect(parseStrictNumber(' 3 ')).toBe(3);
    expect(parseStrictNumber('1e3')).toBe(1000);
    expect(parseStrictNumber('.5')).toBe(0.5);
    for (const bad of ['1,000', 'nan', 'inf', '1_000', '', '0x10', '3.2.1'])
      expect(parseStrictNumber(bad)).toBeNull();
    expect(parseCellInput('9', 'number')).toBe(9);
    expect(parseCellInput('9', 'text')).toBe('9');
    expect(parseCellInput('a', 'number')).toBeUndefined();
    expect(columnKind([1, null, 2])).toBe('number');
    expect(columnKind([1, '남'])).toBe('text');
    expect(codeKey(3)).toBe('3');
    expect(parseRowIds('3, 5,3')).toEqual([3, 5]);
    expect(parseRowIds('0')).toBeNull();
    expect(parseRowIds('a')).toBeNull();
  });

  it('서버 빈도 행을 값 순서로 (값은 그대로, 글자는 서버 순서)', () => {
    const rows = fx2.profileXa1.body.profiles[0]!.frequencies;
    expect(byValueOrder(rows).map((r) => r.value)).toEqual([1, 2, 3, 4, 5, 6, 7, 9]);
    expect(
      byValueOrder([{ value: '나' }, { value: 2 }, { value: '가' }, { value: 1 }]).map((r) => r.value),
    ).toEqual([1, 2, '나', '가']);
  });
});

describe('workspace: 서버 작업 상태에서 끌어냄', () => {
  it('지금 스냅숏·업로드·확정 표본', () => {
    const ws = workspaceState(fx2.wsConfirmed.body);
    expect(ws.headSnapshotId).toBe(IDS2.merged);
    expect(ws.uploadId).toBe(IDS2.upload);
    expect(ws.sample).toMatchObject({ snapshotId: IDS2.merged, n: 319 });
    expect(workspaceState(fx2.wsEmpty.body)).toEqual({
      headSnapshotId: undefined,
      uploadId: undefined,
      sample: undefined,
    });
    expect(sampleIsCurrent(fx2.wsConfirmed.body)).toBe(true);
    expect(sampleIsCurrent(fx2.wsText.body)).toBe(false);
    expect(sampleIsCurrent(undefined)).toBe(false);
  });

  it('시작 때 F1 이 남긴 옛 localStorage 항목(analysis03.ws.*)을 모두 지우고 다른 항목은 둔다', () => {
    window.localStorage.setItem('analysis03.ws.p', '{"issues":[1]}');
    window.localStorage.setItem('analysis03.ws.q', '{}');
    window.localStorage.setItem('other.app', 'x');
    expect(purgeLegacyStorage()).toBe(2);
    expect(window.localStorage.getItem('analysis03.ws.p')).toBeNull();
    expect(window.localStorage.getItem('analysis03.ws.q')).toBeNull();
    expect(window.localStorage.getItem('other.app')).toBe('x');
    expect(purgeLegacyStorage()).toBe(0);
  });
});

describe('history: 되돌리기 계획', () => {
  const entries = (ops: [string, Record<string, unknown>][]): ChangeEntry[] =>
    ops.map(([op, params], i) => ({
      seq: i + 1,
      op,
      operator: '',
      reason: op === 'exclude_row' ? '사유' : '',
      params,
    }));

  it('작업 하나를 빼고 나머지를 순서대로 (사유 유지)', () => {
    const es = entries([
      ['set_role', { column: 'a', role: 'item' }],
      ['exclude_row', { row_id: 3 }],
      ['set_reverse', { column: 'a', reverse: true }],
    ]);
    const plan = planWithout(es, 1);
    expect(plan.operations).toEqual([
      { op: 'exclude_row', params: { row_id: 3 }, reason: '사유' },
      { op: 'set_reverse', params: { column: 'a', reverse: true }, reason: '' },
    ]);
    expect(plan.removed).toEqual([1]);
  });

  it('undo 의 대상 번호를 고치고, 뺀 작업을 대상으로 한 undo 는 함께 뺀다', () => {
    const es = entries([
      ['set_role', { column: 'a', role: 'item' }],
      ['exclude_row', { row_id: 3 }],
      ['undo', { target: 2 }],
      ['set_reverse', { column: 'a', reverse: true }],
      ['undo', { target: 4 }],
      ['undo', { target: 3 }],
    ]);
    expect(planWithout(es, 2).removed).toEqual([2, 3, 6]);
    const plan = planWithout(es, 1);
    expect(plan.operations.map((o) => [o.op, o.params])).toEqual([
      ['exclude_row', { row_id: 3 }],
      ['undo', { target: 1 }],
      ['set_reverse', { column: 'a', reverse: true }],
      ['undo', { target: 3 }],
      ['undo', { target: 2 }],
    ]);
  });
});

describe('steps: 서버 단계 상태', () => {
  it('자료가 없으면 1단계만 열림', () => {
    const s = computeSteps(fx2.wsEmpty.body);
    expect(s.map((x) => x.locked)).toEqual([false, true, true, true, true, true, true, true, true]);
    expect(s.every((x) => x.status === 'not_started')).toBe(true);
    expect(computeSteps(undefined).every((x) => x.status === 'not_started')).toBe(true);
  });

  it('서버 state·reasons·marked_done 을 그대로 쓴다 (재실행 필요 = stale)', () => {
    // 클린징 작업(값 바꾸기)이 클린징 완료 뒤에 생기면 서버가 클린징을 "재실행 필요"로
    const t = computeSteps(fx2.wsText.body);
    expect(t[1]).toMatchObject({ status: 'stale', reasons: ['cleansing_changed'], markedDone: true });
    // 인구통계 작업(라벨·병합)은 클린징을 낡게 하지 않는다 (T-41 단계 상태 분류)
    const s = computeSteps(fx2.wsConfirmed.body);
    expect(s.slice(0, 3).map((x) => x.status)).toEqual(['done', 'done', 'done']);
    // 확정한 표본이 지금 스냅숏의 것이면 4~9단계는 열린다
    expect(s.slice(3).every((x) => !x.locked)).toBe(true);
    const done = computeSteps(fx2.wsMeasured.body);
    expect(done.slice(0, 5).map((x) => x.status)).toEqual(['done', 'done', 'done', 'done', 'done']);
  });

  it('지금 스냅숏이 확정 표본과 다르면 4~9단계 잠김', () => {
    const s = computeSteps(fx2.wsText.body);
    expect(s.slice(3).every((x) => x.locked)).toBe(true);
    expect(s[1]!.locked).toBe(false);
  });
});

describe('기록 세트 일치: F2 스냅숏과 F1 행 기록', () => {
  it('내용 해시가 같아 F1 행 기록을 F2 스냅숏의 행으로 쓴다', () => {
    expect(fx2.snapshotRoles.body.hash).toBe(fx.snapshotRoles.body.hash);
    expect(fx2.snapshotCleansing.body.hash).toBe(fx.snapshotCleansing.body.hash);
    expect(fx2.snapshotMerged.body.hash).toBe(fx.snapshotMerged.body.hash);
    expect(fx2.snapshotRaw.body.hash).toBe(fx.snapshotRaw.body.hash);
  });
});
