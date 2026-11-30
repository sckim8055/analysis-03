import { describe, expect, it } from 'vitest';
import { fx67 } from '../../../test/fixtures-model';
import {
  apply,
  autoLayout,
  coModerationId,
  graphKey,
  historyReducer,
  initialHistory,
  moderationId,
  normalizeGraph,
  pathId,
  toApiGraph,
  type History,
} from './graphState';
import { BUILD, bodyGraph, build, mod, node, path } from './testSupport';
import type { Graph } from '../../../api/types-model';

const SAVED = {
  m4: fx67.putModelM4,
  m6: fx67.putModelM6,
  m7: fx67.putModelM7,
  m14: fx67.putModelM14,
  m59: fx67.putModelM59,
};

describe('모형 상태 reducer: 모형 4·6·7·14·59 만들기', () => {
  it.each(Object.keys(BUILD) as (keyof typeof BUILD)[])(
    '%s: 서버가 저장한 연구모형 문서와 같은 그래프',
    (m) => {
      const state = build(BUILD[m]);
      const saved = normalizeGraph(bodyGraph(SAVED[m]));
      expect(SAVED[m].status).toBe(200);
      expect(graphKey(toApiGraph(state))).toBe(graphKey(saved));
    },
  );

  it('API 그래프: 노드는 놓은 순서, 옵션 cov_scope all, decisions 빈 목록', () => {
    const g = toApiGraph(build(BUILD.m6));
    expect(g.nodes.map((n) => n.id)).toEqual(['xab', 'med1', 'med2', 'yv']);
    expect(g.options).toEqual({ cov_scope: 'all' });
    expect(g.decisions).toEqual([]);
    expect(g.nodes[0]).toEqual({ id: 'xab', role: 'X', variable: 'xab', label: '신뢰성' });
  });
});

describe('모형 상태 reducer: 편집 규칙', () => {
  it('변수는 한 번만, 같은 경로·조절은 한 번만, 자기 자신 경로는 무시', () => {
    let s = build([
      node('xab'),
      node('xab'),
      node('yv'),
      path('xab', 'yv'),
      path('xab', 'yv'),
      path('yv', 'yv'),
    ]);
    expect(s.graph.nodes).toHaveLength(2);
    expect(s.graph.paths).toHaveLength(1);
    s = apply(apply(s, node('wv')), mod('wv', 'xab', 'yv'));
    expect(apply(s, mod('wv', 'xab', 'yv'))).toBe(s);
    // 없는 경로에는 조절을 달지 않는다
    expect(apply(s, mod('wv', 'yv', 'xab'))).toBe(s);
  });

  it('노드를 지우면 그 노드의 경로·조절도 지워지고, 경로를 지우면 그 경로의 조절도 지워진다', () => {
    const s = build(BUILD.m59);
    const noW = apply(s, { type: 'removeNode', id: 'wv' });
    expect(noW.graph.moderations).toEqual([]);
    expect(noW.positions.wv).toBeUndefined();
    const noPath = apply(s, { type: 'removePath', source: 'xab', target: 'med1' });
    expect(noPath.graph.moderations.map((m) => `${m.source}>${m.target}`).sort()).toEqual([
      'med1>yv',
      'xab>yv',
    ]);
  });

  it('캔버스 요소 id 로 지우기 (노드·경로·조절, 3원 조절의 점선도 그 조절 전체)', () => {
    const s = build(BUILD.m7);
    const m = s.graph.moderations[0]!;
    expect(apply(s, { type: 'removeElements', ids: [moderationId(m)] }).graph.moderations).toEqual([]);
    expect(apply(s, { type: 'removeElements', ids: [pathId('xab', 'yv')] }).graph.paths).toHaveLength(2);
    const three = build([
      node('xab'),
      node('yv'),
      node('wv'),
      { type: 'addNode', variable: 'zv', role: 'Z', label: null },
      path('xab', 'yv'),
      { type: 'addModeration', moderator: 'wv', source: 'xab', target: 'yv', co_moderator: 'zv' },
    ]);
    const tm = three.graph.moderations[0]!;
    expect(tm.co_moderator).toBe('zv');
    expect(apply(three, { type: 'removeElements', ids: [coModerationId(tm)] }).graph.moderations).toEqual([]);
  });

  it('공변량은 캔버스 위치가 없다 (칩 목록); 역할을 바꾸면 위치가 생기거나 사라진다', () => {
    const s = build(BUILD.m4);
    expect(s.positions.ctl).toBeUndefined();
    expect(s.graph.nodes.find((n) => n.id === 'ctl')?.role).toBe('COV');
    const w = apply(s, { type: 'setRole', id: 'ctl', role: 'W' });
    expect(w.positions.ctl).toBeDefined();
    expect(apply(w, { type: 'setRole', id: 'ctl', role: 'COV' }).positions.ctl).toBeUndefined();
  });

  it('되돌리기·다시 하기 (끌기는 checkpoint 한 번 + move 여러 번 = 되돌리기 한 번)', () => {
    let h: History = initialHistory();
    for (const a of BUILD.m4) h = historyReducer(h, a);
    expect(h.past).toHaveLength(BUILD.m4.length);
    const before = h.present;
    h = historyReducer(h, { type: 'checkpoint' });
    h = historyReducer(h, { type: 'move', id: 'xab', position: { x: 1, y: 1 } });
    h = historyReducer(h, { type: 'move', id: 'xab', position: { x: 5, y: 9 } });
    expect(h.present.positions.xab).toEqual({ x: 5, y: 9 });
    h = historyReducer(h, { type: 'undo' });
    expect(h.present).toBe(before);
    h = historyReducer(h, { type: 'redo' });
    expect(h.present.positions.xab).toEqual({ x: 5, y: 9 });
    h = historyReducer(h, { type: 'undo' });
    h = historyReducer(h, { type: 'undo' });
    expect(h.present.graph.paths).toHaveLength(2);
    expect(h.future).toHaveLength(2);
    // 새 동작은 다시 하기 기록을 지운다
    h = historyReducer(h, path('xab', 'yv'));
    expect(h.future).toEqual([]);
    // 바뀌지 않는 동작은 기록하지 않는다
    const same = historyReducer(h, path('xab', 'yv'));
    expect(same).toBe(h);
  });

  it('템플릿으로 바꾸기는 되돌릴 수 있다 (load record)', () => {
    let h: History = initialHistory();
    for (const a of BUILD.m4) h = historyReducer(h, a);
    const g7 = normalizeGraph(bodyGraph(fx67.putModelM7));
    h = historyReducer(h, { type: 'load', graph: g7, record: true });
    expect(graphKey(h.present.graph)).toBe(graphKey(g7));
    h = historyReducer(h, { type: 'undo' });
    expect(h.present.graph.nodes.map((n) => n.id)).toContain('ctl');
  });
});

describe('자동 정렬 (결정적)', () => {
  const center = (g: Graph, id: string) => {
    const p = autoLayout(g)[id]!;
    return { x: p.x + 75, y: p.y + 26 };
  };

  it('X 왼쪽 · M 가운데 · Y 오른쪽, 직렬 M 은 왼쪽→오른쪽', () => {
    const g = build(BUILD.m6).graph;
    expect(autoLayout(g)).toEqual(autoLayout(structuredClone(g)));
    const [x, m1, m2, y] = ['xab', 'med1', 'med2', 'yv'].map((id) => center(g, id).x);
    expect(x).toBeLessThan(m1!);
    expect(m1).toBeLessThan(m2!);
    expect(m2).toBeLessThan(y!);
  });

  it('병렬 M 은 같은 열에 위아래로 쌓는다', () => {
    const g = build([
      node('xab'),
      node('med1'),
      node('med2'),
      node('yv'),
      path('xab', 'med1'),
      path('xab', 'med2'),
      path('med1', 'yv'),
      path('med2', 'yv'),
    ]).graph;
    const a = center(g, 'med1');
    const b = center(g, 'med2');
    expect(a.x).toBe(b.x);
    expect(a.y).not.toBe(b.y);
  });

  it('W 는 자기 경로 위, Z 는 아래', () => {
    const g = build([
      node('xab'),
      node('yv'),
      node('wv'),
      { type: 'addNode', variable: 'zv', role: 'Z', label: null },
      path('xab', 'yv'),
      mod('wv', 'xab', 'yv'),
      { type: 'addModeration', moderator: 'zv', source: 'xab', target: 'yv' },
    ]).graph;
    const lineY = center(g, 'xab').y;
    expect(center(g, 'wv').y).toBeLessThan(lineY);
    expect(center(g, 'zv').y).toBeGreaterThan(lineY);
    const midX = (center(g, 'xab').x + center(g, 'yv').x) / 2;
    expect(center(g, 'wv').x).toBe(midX);
  });
});
