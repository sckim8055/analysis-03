// 시험 전용 도우미 (시험 파일에서만 가져온다): jsdom 에 없는 브라우저 API 를 @xyflow/react 가 쓸 수 있게
// 최소한으로 채우고, 모형 상태를 만드는 동작 묶음을 제공한다.
import { apply, initialHistory, type Action, type ModelState } from './graphState';
import type { Graph, Role } from '../../../api/types-model';

export function installFlowStubs(): void {
  const g = globalThis as Record<string, unknown>;
  if (!('ResizeObserver' in g)) {
    g.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
  }
  if (!('DOMMatrixReadOnly' in g)) {
    g.DOMMatrixReadOnly = class {
      m22 = 1;
      constructor(_t?: string) {
        void _t;
      }
    };
  }
}

/** 합성 매핑(기록 스크립트와 같은 변수)의 라벨 */
export const LABELS: Record<string, [Role, string]> = {
  xab: ['X', '신뢰성'],
  xc: ['X', '전문성'],
  med1: ['M', '몰입'],
  med2: ['M', '만족'],
  wv: ['W', '지지'],
  yv: ['Y', '성과'],
  ctl: ['COV', '경력'],
  yv2: ['Y', '충성'],
};

export function node(v: string): Action {
  const [role, label] = LABELS[v]!;
  return { type: 'addNode', variable: v, role, label };
}

export const path = (source: string, target: string): Action => ({ type: 'addPath', source, target });
export const mod = (moderator: string, source: string, target: string): Action => ({
  type: 'addModeration',
  moderator,
  source,
  target,
});

/** 기록 스크립트의 모형 4·6·7·14·59 를 캔버스 동작으로 만드는 순서 */
export const BUILD: Record<'m4' | 'm6' | 'm7' | 'm14' | 'm59', Action[]> = {
  m4: [
    node('xab'),
    node('med1'),
    node('yv'),
    node('ctl'),
    path('xab', 'med1'),
    path('med1', 'yv'),
    path('xab', 'yv'),
  ],
  m6: [
    node('xab'),
    node('med1'),
    node('med2'),
    node('yv'),
    path('xab', 'med1'),
    path('med1', 'med2'),
    path('med2', 'yv'),
    path('xab', 'med2'),
    path('med1', 'yv'),
    path('xab', 'yv'),
  ],
  m7: [
    node('xab'),
    node('med1'),
    node('wv'),
    node('yv'),
    path('xab', 'med1'),
    path('med1', 'yv'),
    path('xab', 'yv'),
    mod('wv', 'xab', 'med1'),
  ],
  m14: [
    node('xab'),
    node('med1'),
    node('wv'),
    node('yv'),
    path('xab', 'med1'),
    path('med1', 'yv'),
    path('xab', 'yv'),
    mod('wv', 'med1', 'yv'),
  ],
  m59: [
    node('xab'),
    node('med1'),
    node('wv'),
    node('yv'),
    path('xab', 'med1'),
    path('med1', 'yv'),
    path('xab', 'yv'),
    mod('wv', 'xab', 'med1'),
    mod('wv', 'med1', 'yv'),
    mod('wv', 'xab', 'yv'),
  ],
};

export function build(actions: readonly Action[]): ModelState {
  return actions.reduce(apply, initialHistory().present);
}

export function bodyGraph(rec: { body: unknown }): Graph {
  return (rec.body as { body: Graph }).body;
}
