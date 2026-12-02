// F11 (2): 열 역할 묶음 함수 — 앞붙이·번호 무늬(0 채움 포함), 역할·척도가 다른 열, 낱 열, 순서가 섞인 경우.
import { describe, expect, it } from 'vitest';
import { differing, groupColumns, groupRange, namePattern, roleCounts, type RoleValue } from './roleGroups';

const item = (min = '1', max = '5'): RoleValue => ({ role: 'item', min, max });
const demo: RoleValue = { role: 'demographic', min: '', max: '' };
const other: RoleValue = { role: 'other', min: '', max: '' };

function shape(columns: string[], initial: Record<string, RoleValue>) {
  return groupColumns(columns, initial).map((e) => (e.kind === 'group' ? e.columns : e.column));
}

function all(columns: string[], v: RoleValue): Record<string, RoleValue> {
  return Object.fromEntries(columns.map((c) => [c, v]));
}

describe('namePattern', () => {
  it('앞붙이 + 번호, 0 채움은 번호 글자 그대로', () => {
    expect(namePattern('a01')).toEqual({ prefix: 'a', digits: '01', value: 1 });
    expect(namePattern('q12_3')).toEqual({ prefix: 'q12_', digits: '3', value: 3 });
    expect(namePattern('문항7')).toEqual({ prefix: '문항', digits: '7', value: 7 });
    expect(namePattern('123')).toBeNull();
    expect(namePattern('gender')).toBeNull();
  });
});

describe('groupColumns', () => {
  it('0 채움 번호(a01–a10)는 한 묶음, 묶음 이름표는 첫 열–끝 열', () => {
    const cols = ['a01', 'a02', 'a03', 'a04', 'a05', 'a06', 'a07', 'a08', 'a09', 'a10'];
    const entries = groupColumns(cols, all(cols, item()));
    expect(entries).toHaveLength(1);
    expect(entries[0]!.kind).toBe('group');
    if (entries[0]!.kind === 'group') {
      expect(entries[0]!.prefix).toBe('a');
      expect(groupRange(entries[0]!)).toBe('a01–a10');
    }
  });

  it('0 채움이 없는 번호는 자릿수가 바뀌어도 이어지고 (b9 → b10), 0 채움과 섞이면 끊긴다', () => {
    const b = ['b8', 'b9', 'b10', 'b11'];
    expect(shape(b, all(b, item()))).toEqual([b]);
    const mixed = ['c1', 'c2', 'c03', 'c04'];
    expect(shape(mixed, all(mixed, item()))).toEqual([
      ['c1', 'c2'],
      ['c03', 'c04'],
    ]);
  });

  it('역할 또는 척도가 다르면 묶지 않는다 (같은 앞붙이라도)', () => {
    const cols = ['x1', 'x2', 'x3', 'x4', 'x5'];
    const init = { x1: item(), x2: item(), x3: item('1', '7'), x4: item('1', '7'), x5: demo };
    expect(shape(cols, init)).toEqual([['x1', 'x2'], ['x3', 'x4'], 'x5']);
  });

  it('번호 없는 열·혼자인 열은 낱 열, 묶음 사이 다른 앞붙이도 낱 열', () => {
    const cols = ['id', 'a1', 'a2', 'a3', 'gender', 'b1', 'age', 'n1', 'n2'];
    const init = {
      id: other,
      a1: item(),
      a2: item(),
      a3: item(),
      gender: demo,
      b1: item(),
      age: demo,
      n1: other,
      n2: other,
    };
    expect(shape(cols, init)).toEqual(['id', ['a1', 'a2', 'a3'], 'gender', 'b1', 'age', ['n1', 'n2']]);
  });

  it('순서가 섞이면 이웃한 것만 묶는다 (번호가 거꾸로 가거나 다른 앞붙이가 끼면 끊김)', () => {
    const cols = ['a01', 'a02', 'b01', 'a03', 'a04', 'a06', 'a05'];
    expect(shape(cols, all(cols, item()))).toEqual([['a01', 'a02'], 'b01', ['a03', 'a04', 'a06'], 'a05']);
  });

  it('500열도 한 번에 (앞붙이 50개 × 10열)', () => {
    const cols: string[] = [];
    for (let p = 0; p < 50; p += 1)
      for (let i = 1; i <= 10; i += 1) cols.push(`s${String(p)}_${String(i).padStart(2, '0')}`);
    const entries = groupColumns(cols, all(cols, item()));
    expect(entries).toHaveLength(50);
    expect(entries.every((e) => e.kind === 'group' && e.columns.length === 10)).toBe(true);
  });
});

describe('differing · roleCounts', () => {
  it('묶음 값과 다르게 고친 열만', () => {
    const cols = ['a1', 'a2', 'a3'];
    const [g] = groupColumns(cols, all(cols, item()));
    if (g?.kind !== 'group') throw new Error('묶음이어야 함');
    expect(differing(g, item(), { a1: item(), a2: { ...item(), max: '7' }, a3: item() })).toEqual(['a2']);
  });

  it('역할별 열 수 (역할 순서대로, 없는 역할은 0)', () => {
    expect(roleCounts(['item', 'demographic', 'other'], { a: item(), b: item(), c: demo })).toEqual([
      { role: 'item', n: 2 },
      { role: 'demographic', n: 1 },
      { role: 'other', n: 0 },
    ]);
  });
});
