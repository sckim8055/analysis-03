import { describe, expect, it } from 'vitest';
import { fx67 } from '../../../test/fixtures-model';
import { graphKey } from './graphState';
import {
  checkFill,
  fillTemplate,
  isPlaceholder,
  roleForType,
  slotsOf,
  thumbnailGraph,
  type Fill,
} from './templates';
import type { MappedVariable, TemplateCard } from '../../../api/types-model';

const catalog = fx67.templates.body;

/** 자리마다 그 종류의 합성 변수 하나 (이름 = 자리 이름 소문자 + "_v"). */
function variablesFor(card: TemplateCard): { fill: Fill; vars: MappedVariable[] } {
  const fill: Fill = {};
  const vars: MappedVariable[] = [];
  for (const s of slotsOf(card)) {
    const name = `${s.label.toLowerCase()}_v`;
    fill[s.nodeId] = [name];
    vars.push({ name, label: `${s.label}변수`, type: s.type, sub_factors: [] });
  }
  return { fill, vars };
}

/** 템플릿 그래프의 노드 id 를 채운 변수로 바꾼 구조 (비교용) */
function substituted(card: TemplateCard, fill: Fill) {
  const id = (x: string | null) => (x === null ? null : (fill[x]?.[0] ?? x));
  return graphKey({
    nodes: card.graph.nodes.map((n) => ({
      id: id(n.id)!,
      role: n.role,
      variable: id(n.id),
      label: `${n.label}변수`,
    })),
    paths: card.graph.paths.map((p) => ({ source: id(p.source)!, target: id(p.target)! })),
    moderations: card.graph.moderations.map((m) => ({
      moderator: id(m.moderator)!,
      co_moderator: id(m.co_moderator),
      source: id(m.source)!,
      target: id(m.target)!,
    })),
    options: { cov_scope: 'all' },
    decisions: [],
  });
}

describe('템플릿 카드 → 그래프 (기록한 템플릿 목록의 모든 카드)', () => {
  it('목록: 네 묶음에 카드 24개 + 빈 캔버스', () => {
    expect(fx67.templates.status).toBe(200);
    expect(catalog.groups.map((g) => g.id)).toEqual([
      'mediation',
      'moderation',
      'moderated_mediation',
      'regression',
    ]);
    expect(catalog.templates).toHaveLength(24);
    expect(catalog.templates.map((c) => c.number)).toEqual(Array.from({ length: 24 }, (_x, i) => i + 1));
    expect(catalog.blank.graph.nodes).toEqual([]);
  });

  it.each(catalog.templates.map((c) => [c.number, c.title, c] as const))(
    '카드 %i %s: 자리마다 변수 하나를 채우면 카드 그래프와 같은 구조',
    (_n, _t, card) => {
      const slots = slotsOf(card);
      expect(slots.length).toBe(card.graph.nodes.filter(isPlaceholder).length);
      for (const s of slots) expect(s.multi).toBe(s.role === 'X' || s.role === 'Y');
      const { fill, vars } = variablesFor(card);
      expect(checkFill(slots, fill, [])).toEqual([]);
      const g = fillTemplate(card, fill, vars);
      expect(graphKey(g)).toBe(substituted(card, fill));
      expect(g.options).toEqual({ cov_scope: 'all' });
      // 썸네일 그래프는 자리 이름을 라벨로 그린다
      expect(thumbnailGraph(card).nodes.map((n) => n.label)).toEqual(card.graph.nodes.map((n) => n.label));
    },
  );

  it('빈 캔버스 카드는 빈 그래프', () => {
    expect(fillTemplate(catalog.blank, {}, []).nodes).toEqual([]);
  });

  it('X 를 여럿 고르면 X 의 간선을 변수마다 복제 (서버의 다중 X 분리 대상)', () => {
    const card = catalog.templates.find((c) => c.id === 'm7_group_w')!;
    const vars: MappedVariable[] = [
      { name: 'xab', label: '신뢰성', type: 'independent', sub_factors: [] },
      { name: 'xc', label: '전문성', type: 'independent', sub_factors: [] },
      { name: 'med1', label: '몰입', type: 'mediator', sub_factors: [] },
      { name: 'wv', label: '지지', type: 'moderator', sub_factors: [] },
      { name: 'yv', label: '성과', type: 'dependent', sub_factors: [] },
      { name: 'ctl', label: '경력', type: 'control', sub_factors: [] },
    ];
    const g = fillTemplate(card, { x: ['xab', 'xc'], m1: ['med1'], w: ['wv'], y: ['yv'] }, vars, ['ctl']);
    expect(g.nodes.map((n) => [n.id, n.role, n.label])).toEqual([
      ['xab', 'X', '신뢰성'],
      ['xc', 'X', '전문성'],
      ['med1', 'M', '몰입'],
      ['wv', 'W', '지지'],
      ['yv', 'Y', '성과'],
      ['ctl', 'COV', '경력'],
    ]);
    expect(g.paths.map((p) => `${p.source}>${p.target}`).sort()).toEqual(
      ['med1>yv', 'xab>med1', 'xab>yv', 'xc>med1', 'xc>yv'].sort(),
    );
    expect(g.moderations.map((m) => `${m.moderator}|${m.source}>${m.target}`).sort()).toEqual([
      'wv|xab>med1',
      'wv|xc>med1',
    ]);
  });

  it('3원 조절(모형 3): co_moderator 를 그대로 옮긴다', () => {
    const card = catalog.templates.find((c) => c.id === 'm3_three_way')!;
    const { fill, vars } = variablesFor(card);
    const g = fillTemplate(card, fill, vars);
    expect(g.moderations.filter((m) => m.co_moderator !== null)).toEqual([
      { moderator: 'w_v', co_moderator: 'z_v', source: 'x_v', target: 'y_v' },
    ]);
  });

  it('채우기 검사: 빈 자리, 한 자리에 여럿(X·Y 제외), 같은 변수 두 번', () => {
    const card = catalog.templates.find((c) => c.id === 'm4_simple')!;
    const slots = slotsOf(card);
    expect(checkFill(slots, { x: ['a'], m1: [], y: ['b'] }, [])).toEqual([{ kind: 'empty', slot: 'm1' }]);
    expect(checkFill(slots, { x: ['a'], m1: ['m', 'n'], y: ['b'] }, [])).toEqual([
      { kind: 'too_many', slot: 'm1' },
    ]);
    expect(checkFill(slots, { x: ['a', 'c'], m1: ['m'], y: ['b', 'd'] }, [])).toEqual([]);
    expect(checkFill(slots, { x: ['a'], m1: ['m'], y: ['b'] }, ['a'])).toEqual([
      { kind: 'duplicate', variable: 'a' },
    ]);
  });

  it('변수 종류 → 놓을 때의 역할 (조절변수: W, 이미 W 가 있으면 Z)', () => {
    expect(roleForType('independent', [])).toBe('X');
    expect(roleForType('moderator', [])).toBe('W');
    expect(roleForType('moderator', [{ id: 'w', role: 'W', variable: 'w', label: null }])).toBe('Z');
    expect(roleForType('control', [])).toBe('COV');
    expect(roleForType('other', [])).toBeNull();
  });
});
