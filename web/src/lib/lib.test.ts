import { describe, expect, it } from 'vitest';
import type { ChangeEntry, SnapshotDetail } from '../api/types';
import { fx } from '../test/fixtures';
import {
  codeKey,
  columnKind,
  displayCell,
  parseCellInput,
  parseRowIds,
  parseStrictNumber,
  shortHash,
} from './cells';
import { formatBytes, formatCount, percent, profileColumn, sortedFrequencies } from './counts';
import { planWithout } from './history';
import { computeSteps } from './steps';
import { fnv1a, loadWorkspace, markFor, opsDigest, saveWorkspace, stableStringify } from './workspace';

describe('counts', () => {
  it('개수·크기·진행률', () => {
    expect(formatCount(1234567)).toBe('1,234,567');
    expect(formatBytes(83934)).toBe('82 KB');
    expect(formatBytes(50 * 1024 * 1024)).toBe('50 MB');
    expect(formatBytes(512)).toBe('512 B');
    expect(percent(1, 9)).toBe(11);
    expect(percent(0, 0)).toBe(0);
  });

  it('프로파일은 제외되지 않은 행의 셀 값을 센다 (값은 서버 값 그대로)', () => {
    const rows = fx.rowsMerged.body; // 3행 제외
    const i = rows.columns.indexOf('region');
    const p = profileColumn('region', i, rows.rows);
    expect(p.n).toBe(319);
    expect(p.missing).toBe(0);
    const total = p.frequencies.reduce((a, f) => a + f.count, 0);
    expect(total).toBe(319);
    expect(sortedFrequencies(p.frequencies).map((f) => f.value)).toEqual([1, 2, 3, 4]);
    // 서버 small_groups 와 같은 빈도
    const server = fx.changesMerged.body.small_groups.region!;
    for (const g of server) expect(p.frequencies.find((f) => f.value === g.value)?.count).toBe(g.count);
    expect(p.min).toBe(1);
    expect(p.max).toBe(4);
    expect(p.hasText).toBe(false);
  });

  it('결측과 문자 셀', () => {
    const rows = [
      { row_id: 1, excluded: null, values: ['남'] },
      { row_id: 2, excluded: null, values: [null] },
      { row_id: 3, excluded: '사유', values: ['여'] },
      { row_id: 4, excluded: null, values: ['남'] },
    ];
    const p = profileColumn('g', 0, rows);
    expect(p).toMatchObject({ n: 3, missing: 1, hasText: true, min: null, max: null });
    expect(p.frequencies).toEqual([{ value: '남', count: 2 }]);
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
});

describe('workspace', () => {
  it('키 순서와 상관없는 지문', () => {
    expect(stableStringify({ b: 1, a: [1, { d: 2, c: 3 }] })).toBe('{"a":[1,{"c":3,"d":2}],"b":1}');
    expect(fnv1a('')).toBe('811c9dc5');
    const e: ChangeEntry[] = [
      { seq: 1, op: 'set_role', operator: '', reason: '', params: { role: 'item', column: 'a' } },
    ];
    const f: ChangeEntry[] = [
      { seq: 1, op: 'set_role', operator: 'x', reason: '', params: { column: 'a', role: 'item' } },
    ];
    expect(opsDigest(e, 1)).toBe(opsDigest(f, 1));
  });

  it('localStorage 왕복, 깨진 값은 빈 상태', () => {
    saveWorkspace('p', { marks: {}, headSnapshotId: 's' });
    expect(loadWorkspace('p').headSnapshotId).toBe('s');
    window.localStorage.setItem('analysis03.ws.q', '{bad');
    expect(loadWorkspace('q')).toEqual({ marks: {} });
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

describe('steps: 단계 상태', () => {
  const roles = fx.snapshotRoles.body;
  const merged = fx.snapshotMerged.body;

  it('자료가 없으면 1단계만 열림', () => {
    const s = computeSteps(undefined, { marks: {} });
    expect(s.map((x) => x.locked)).toEqual([false, true, true, true, true, true, true, true, true]);
    expect(s.every((x) => x.status === 'not_started')).toBe(true);
  });

  it('완료 표시 뒤에 작업을 덧붙여도 앞 단계는 완료', () => {
    const ws = { marks: { 1: markFor(roles.base_snapshot_id, roles.changes) } };
    expect(computeSteps(roles, ws)[0]!.status).toBe('done');
    expect(computeSteps(merged, ws)[0]!.status).toBe('done');
  });

  it('앞 기록이 바뀌면(되돌리기) 재실행 필요, 뒤 완료 단계도 재실행 필요', () => {
    const changed: SnapshotDetail = { ...merged, changes: merged.changes.slice(1) };
    const ws = {
      marks: { 1: markFor(roles.base_snapshot_id, roles.changes) },
      sample: { snapshotId: merged.snapshot.id, n: 319, sampleHash: 'h', snapshotHash: changed.hash },
    };
    const s = computeSteps(changed, ws);
    expect(s[0]!.status).toBe('stale');
    expect(s[2]!.status).toBe('stale');
  });

  it('표본 확정 = head 해시일 때만 완료, 그때 4~9 단계가 열린다', () => {
    const sample = { snapshotId: merged.snapshot.id, n: 319, sampleHash: 'h', snapshotHash: merged.hash };
    const done = computeSteps(merged, { marks: {}, sample });
    expect(done[2]!.status).toBe('done');
    expect(done.slice(3).every((x) => !x.locked)).toBe(true);
    const stale = computeSteps(roles, { marks: {}, sample });
    expect(stale[2]!.status).toBe('stale');
    expect(stale.slice(3).every((x) => x.locked)).toBe(true);
  });

  it('문서 버전: mapping 의 표본이 다르면 재실행 필요, model 이 mapping 보다 오래되면 재실행 필요', () => {
    const sample = { snapshotId: merged.snapshot.id, n: 319, sampleHash: 'h', snapshotHash: merged.hash };
    const v = (t: string) => [{ version: 1, sha256: 'x', created_at: t }];
    const docs = {
      mapping: {
        versions: v('2026-11-02T00:00:00Z'),
        latest: {
          kind: 'mapping' as const,
          version: 1,
          sha256: 'x',
          created_at: '',
          body: { sample_snapshot_id: merged.snapshot.id },
        },
      },
      model: { versions: v('2026-11-01T00:00:00Z') },
      hypotheses: { versions: v('2026-11-03T00:00:00Z') },
    };
    const s = computeSteps(merged, { marks: {}, sample }, docs);
    expect(s[3]!.status).toBe('done');
    expect(s[5]!.status).toBe('stale');
    expect(s[6]!.status).toBe('stale');
    const other = {
      ...docs,
      mapping: { ...docs.mapping, latest: { ...docs.mapping.latest, body: { sample_snapshot_id: 'other' } } },
    };
    expect(computeSteps(merged, { marks: {}, sample }, other)[3]!.status).toBe('stale');
  });
});
