import { describe, expect, it } from 'vitest';
import { fx2 } from '../../../test/fixtures-f2';
import { guessType, numberRuns, parseItemName, suggestMapping } from './suggest';

describe('매핑 자동 제안 (이름 규칙만)', () => {
  it('합성 자료 S1 문항 이름: x 접두어 묶음 → 하위요인 xa·xb·xc, m·w·y 는 변수 하나씩', () => {
    const snap = fx2.snapshotMerged.body;
    const items = snap.columns.filter((c) => snap.codebook[c]?.role === 'item');
    const s = suggestMapping(items);
    expect(s.skipped).toEqual([]);
    expect(s.variables.map((v) => [v.name, v.type, v.subs.map((x) => x.name)])).toEqual([
      ['x', 'independent', ['xa', 'xb', 'xc']],
      ['m', 'mediator', ['m']],
      ['w', 'moderator', ['w']],
      ['y', 'dependent', ['y']],
    ]);
    expect(s.variables[0]!.subs[2]!.items).toEqual(['xc1', 'xc2', 'xc3']);
  });

  it('번호가 끊긴 곳에서 하위요인 후보를 나눈다', () => {
    const s = suggestMapping(['a01', 'a02', 'a03', 'a05', 'a06', 'b1', 'b2', 'q', 'note_x']);
    expect(s.variables[0]).toEqual({
      name: 'a',
      type: 'other',
      subs: [
        { name: 'a_1_3', items: ['a01', 'a02', 'a03'] },
        { name: 'a_5_6', items: ['a05', 'a06'] },
      ],
    });
    expect(s.variables[1]).toEqual({ name: 'b', type: 'other', subs: [{ name: 'b', items: ['b1', 'b2'] }] });
    expect(s.skipped).toEqual(['q', 'note_x']);
  });

  it('공통 접두어가 그 자체로 접두어이면 묶지 않는다; 뒤 글자(역문항 r)는 허용', () => {
    const s = suggestMapping(['m1', 'm2', 'ma1', 'mb1', 'm4r']);
    expect(s.variables.map((v) => v.name)).toEqual(['m', 'ma', 'mb']);
    // m4r 의 번호 4 는 1·2 와 이어지지 않아 따로 (역문항 표시 r 은 이름의 뒤 글자)
    expect(s.variables[0]!.subs).toEqual([
      { name: 'm_1_2', items: ['m1', 'm2'] },
      { name: 'm_4_4', items: ['m4r'] },
    ]);
  });

  it('도우미', () => {
    expect(parseItemName('xa3r')).toEqual({ name: 'xa3r', prefix: 'xa', num: 3 });
    expect(parseItemName('Q_12')).toEqual({ name: 'Q_12', prefix: 'Q', num: 12 });
    expect(parseItemName('id')).toBeNull();
    expect(guessType('cov')).toBe('control');
    expect(guessType('z')).toBe('moderator');
    expect(
      numberRuns([1, 2, 4].map((num) => ({ name: `a${num}`, prefix: 'a', num }))).map((r) => r.length),
    ).toEqual([2, 1]);
  });
});
