// 연구모형 캔버스의 모형 상태 (그래프 + 노드 위치)와 되돌리기 기록.
// 캔버스(끌어 놓기)와 "구조 편집" 양식(키보드)이 같은 reducer 를 쓴다. 통계를 계산하지 않으며,
// 구조가 맞는지는 서버(POST /model/match)가 판정한다. 여기서는 같은 변수를 두 번 놓거나 같은 간선을
// 두 번 긋는 것만 막는다.
import type { Graph, GraphNode, ModerationEdge, PathEdge, Role } from '../../../api/types-model';

export interface Pos {
  x: number;
  y: number;
}

export interface ModelState {
  graph: Graph;
  positions: Record<string, Pos>;
}

export interface History {
  past: ModelState[];
  present: ModelState;
  future: ModelState[];
}

export const HISTORY_LIMIT = 100;
export const NODE_W = 150;
export const NODE_H = 52;
export const ANCHOR_SIZE = 14;
const COL_W = 270;
const ROW = 120;

export type Action =
  | { type: 'addNode'; variable: string; role: Role; label: string | null; position?: Pos }
  | { type: 'removeNode'; id: string }
  | { type: 'setRole'; id: string; role: Role }
  | { type: 'addPath'; source: string; target: string }
  | { type: 'removePath'; source: string; target: string }
  | { type: 'addModeration'; moderator: string; source: string; target: string; co_moderator?: string | null }
  | { type: 'removeModeration'; moderation: ModerationEdge }
  /**
   * F7: 캔버스에서 두 번째 조절변수(Z)를 2원 조절 화살표(W)에 이어 3원 조절을 만든다. API 그래프 모형대로
   * W×Z 조절 하나를 더하고, Z 의 2원 조절이 없으면 함께 더한다 (PROCESS 모형 3 = W, Z, W×Z).
   */
  | { type: 'addThreeWay'; moderation: ModerationEdge; co_moderator: string }
  | { type: 'removeElements'; ids: string[] }
  | { type: 'move'; id: string; position: Pos }
  | { type: 'checkpoint' }
  | { type: 'autoLayout' }
  | { type: 'load'; graph: Graph; positions?: Record<string, Pos>; record: boolean }
  | { type: 'undo' }
  | { type: 'redo' };

export function emptyGraph(): Graph {
  return { nodes: [], paths: [], moderations: [], options: { cov_scope: 'all' }, decisions: [] };
}

export function initialHistory(graph: Graph = emptyGraph()): History {
  return { past: [], present: { graph, positions: autoLayout(graph) }, future: [] };
}

// ---- 간선·노드 id (캔버스 요소 id) ----
const enc = encodeURIComponent;

export function pathId(source: string, target: string): string {
  return `p:${enc(source)}>${enc(target)}`;
}

export function anchorId(source: string, target: string): string {
  return `a:${enc(source)}>${enc(target)}`;
}

export function moderationId(
  m: Pick<ModerationEdge, 'moderator' | 'co_moderator' | 'source' | 'target'>,
): string {
  return `m:${enc(m.moderator)}+${enc(m.co_moderator ?? '')}|${enc(m.source)}>${enc(m.target)}`;
}

/** 3원 상호작용의 두 번째 조절변수 선 (그리기 전용; 지우면 그 조절 전체가 지워진다). */
export function coModerationId(m: ModerationEdge): string {
  return `c:${moderationId(m).slice(2)}`;
}

/** F7: 조절 화살표 가운데의 놓는 점 (두 번째 조절변수를 이으면 3원 조절). */
export function modAnchorId(m: ModerationEdge): string {
  return `ma:${moderationId(m).slice(2)}`;
}

export function parseModAnchorId(id: string, moderations: readonly ModerationEdge[]): ModerationEdge | null {
  if (!id.startsWith('ma:')) return null;
  return moderations.find((m) => modAnchorId(m) === id) ?? null;
}

export function parseAnchorId(id: string): PathEdge | null {
  if (!id.startsWith('a:')) return null;
  const [s, t] = id.slice(2).split('>');
  if (s === undefined || t === undefined) return null;
  return { source: decodeURIComponent(s), target: decodeURIComponent(t) };
}

export function isCanvasNode(n: GraphNode): boolean {
  return n.role !== 'COV';
}

function sameModeration(a: ModerationEdge, b: ModerationEdge): boolean {
  const ma = new Set([a.moderator, a.co_moderator ?? '']);
  const mb = new Set([b.moderator, b.co_moderator ?? '']);
  return (
    a.source === b.source && a.target === b.target && ma.size === mb.size && [...ma].every((x) => mb.has(x))
  );
}

// ---- 자동 정렬 (결정적) ----
// X 왼쪽, M 가운데 (직렬은 M→M 경로 순서대로 왼쪽→오른쪽, 병렬은 위아래로 쌓음), Y 오른쪽,
// W 는 자기가 조절하는 (첫) 경로의 위, Z 는 아래. 공변량은 캔버스가 아니라 칩 목록에 둔다.
function mediatorLevels(graph: Graph): Map<string, number> {
  const ms = graph.nodes.filter((n) => n.role === 'M').map((n) => n.id);
  const mset = new Set(ms);
  const level = new Map<string, number>(ms.map((m) => [m, 0]));
  // M→M 경로의 가장 긴 앞 사슬 길이 (순환이 있어도 끝나도록 반복 횟수를 제한)
  for (let i = 0; i < ms.length; i += 1) {
    let changed = false;
    for (const p of graph.paths) {
      if (mset.has(p.source) && mset.has(p.target) && p.source !== p.target) {
        const want = (level.get(p.source) ?? 0) + 1;
        if (want > (level.get(p.target) ?? 0) && want < ms.length) {
          level.set(p.target, want);
          changed = true;
        }
      }
    }
    if (!changed) break;
  }
  return level;
}

function stack(ids: string[], cx: number, cy: number, gap: number, out: Map<string, Pos>) {
  ids.forEach((id, i) => out.set(id, { x: cx, y: cy + (i - (ids.length - 1) / 2) * gap }));
}

/** 노드 중심 좌표 → 왼쪽 위 좌표 (캔버스 위치). */
function topLeft(c: Pos): Pos {
  return { x: c.x - NODE_W / 2, y: c.y - NODE_H / 2 };
}

/** 경로 간선의 가운데 (출발 노드 오른쪽 끝 ↔ 도착 노드 왼쪽 끝의 중점). 위치는 왼쪽 위 좌표. */
export function pathMidpoint(source: Pos, target: Pos): Pos {
  return {
    x: (source.x + NODE_W + target.x) / 2,
    y: (source.y + target.y) / 2 + NODE_H / 2,
  };
}

export function autoLayout(graph: Graph): Record<string, Pos> {
  const centers = new Map<string, Pos>();
  const nodes = graph.nodes.filter(isCanvasNode);
  const byRole = (r: Role) => nodes.filter((n) => n.role === r).map((n) => n.id);
  const levels = mediatorLevels(graph);
  const nLevels = levels.size === 0 ? 0 : Math.max(...levels.values()) + 1;
  stack(byRole('X'), 0, 0, ROW * 1.3, centers);
  for (let l = 0; l < nLevels; l += 1) {
    const ms = byRole('M').filter((m) => levels.get(m) === l);
    if (ms.length === 1) centers.set(ms[0]!, { x: (l + 1) * COL_W, y: -ROW });
    else stack(ms, (l + 1) * COL_W, 0, ROW * 2, centers);
  }
  stack(byRole('Y'), (Math.max(nLevels, 1) + 1) * COL_W, 0, ROW * 1.3, centers);
  // 조절변수: 조절하는 첫 경로(정렬 순서)의 가운데 위(W)·아래(Z)
  const sortedMods = [...graph.moderations].sort((a, b) =>
    `${a.source}>${a.target}`.localeCompare(`${b.source}>${b.target}`),
  );
  let free = 0;
  for (const id of [...byRole('W'), ...byRole('Z')]) {
    const role = nodes.find((n) => n.id === id)!.role;
    const m = sortedMods.find((x) => x.moderator === id || x.co_moderator === id);
    const s = m ? centers.get(m.source) : undefined;
    const t = m ? centers.get(m.target) : undefined;
    if (s && t) {
      const cx = (s.x + t.x) / 2;
      const cy = (s.y + t.y) / 2;
      centers.set(id, { x: cx, y: role === 'W' ? cy - ROW * 1.25 : cy + ROW * 1.1 });
    } else {
      centers.set(id, { x: COL_W * (1 + free), y: role === 'W' ? -ROW * 2.6 : ROW * 2.2 });
      free += 1;
    }
  }
  // 나머지 (역할을 알 수 없는 노드)는 아래 줄
  let rest = 0;
  for (const n of nodes) {
    if (!centers.has(n.id)) {
      centers.set(n.id, { x: rest * COL_W, y: ROW * 3.2 });
      rest += 1;
    }
  }
  const out: Record<string, Pos> = {};
  for (const n of nodes) out[n.id] = topLeft(centers.get(n.id)!);
  return out;
}

// ---- 상태 바꾸기 (순수 함수) ----
function withGraph(state: ModelState, graph: Graph, positions = state.positions): ModelState {
  return { graph, positions };
}

function defaultPosition(state: ModelState): Pos {
  const n = Object.keys(state.positions).length;
  return { x: (n % 4) * COL_W, y: ROW * 3 + Math.floor(n / 4) * ROW };
}

function removeIds(state: ModelState, ids: string[]): ModelState {
  const set = new Set(ids);
  const nodeIds = new Set(state.graph.nodes.filter((n) => set.has(n.id)).map((n) => n.id));
  let s = state;
  for (const id of nodeIds) s = apply(s, { type: 'removeNode', id });
  for (const p of state.graph.paths) {
    if (set.has(pathId(p.source, p.target))) s = apply(s, { type: 'removePath', ...p });
  }
  for (const m of state.graph.moderations) {
    if (set.has(moderationId(m)) || set.has(coModerationId(m))) {
      s = apply(s, { type: 'removeModeration', moderation: m });
    }
  }
  return s;
}

/** 기록 없이 상태에 동작 하나를 적용한다. */
export function apply(state: ModelState, action: Action): ModelState {
  const g = state.graph;
  switch (action.type) {
    case 'addNode': {
      if (g.nodes.some((n) => n.id === action.variable || n.variable === action.variable)) return state;
      const node: GraphNode = {
        id: action.variable,
        role: action.role,
        variable: action.variable,
        label: action.label,
      };
      const positions =
        action.role === 'COV'
          ? state.positions
          : { ...state.positions, [node.id]: action.position ?? defaultPosition(state) };
      return withGraph(state, { ...g, nodes: [...g.nodes, node] }, positions);
    }
    case 'removeNode': {
      if (!g.nodes.some((n) => n.id === action.id)) return state;
      const id = action.id;
      const { [id]: _gone, ...positions } = state.positions;
      void _gone;
      return withGraph(
        state,
        {
          ...g,
          nodes: g.nodes.filter((n) => n.id !== id),
          paths: g.paths.filter((p) => p.source !== id && p.target !== id),
          moderations: g.moderations.filter(
            (m) => m.moderator !== id && m.co_moderator !== id && m.source !== id && m.target !== id,
          ),
        },
        positions,
      );
    }
    case 'setRole': {
      const node = g.nodes.find((n) => n.id === action.id);
      if (!node || node.role === action.role) return state;
      const nodes = g.nodes.map((n) => (n.id === action.id ? { ...n, role: action.role } : n));
      let positions = state.positions;
      if (action.role === 'COV') {
        const { [action.id]: _gone, ...rest } = positions;
        void _gone;
        positions = rest;
      } else if (!(action.id in positions)) {
        positions = { ...positions, [action.id]: defaultPosition(state) };
      }
      return withGraph(state, { ...g, nodes }, positions);
    }
    case 'addPath': {
      const { source, target } = action;
      if (source === target) return state;
      if (!g.nodes.some((n) => n.id === source) || !g.nodes.some((n) => n.id === target)) return state;
      if (g.paths.some((p) => p.source === source && p.target === target)) return state;
      return withGraph(state, { ...g, paths: [...g.paths, { source, target }] });
    }
    case 'removePath': {
      const { source, target } = action;
      if (!g.paths.some((p) => p.source === source && p.target === target)) return state;
      return withGraph(state, {
        ...g,
        paths: g.paths.filter((p) => !(p.source === source && p.target === target)),
        // 경로가 없어지면 그 경로를 가리키던 조절 화살표도 지운다
        moderations: g.moderations.filter((m) => !(m.source === source && m.target === target)),
      });
    }
    case 'addModeration': {
      const m: ModerationEdge = {
        moderator: action.moderator,
        source: action.source,
        target: action.target,
        co_moderator: action.co_moderator ?? null,
      };
      if (m.co_moderator === m.moderator) return state;
      const ends = [m.moderator, m.source, m.target, ...(m.co_moderator === null ? [] : [m.co_moderator])];
      if (!ends.every((id) => g.nodes.some((n) => n.id === id))) return state;
      if (!g.paths.some((p) => p.source === m.source && p.target === m.target)) return state;
      if (g.moderations.some((x) => sameModeration(x, m))) return state;
      return withGraph(state, { ...g, moderations: [...g.moderations, m] });
    }
    case 'addThreeWay': {
      const cur = g.moderations.find((x) => sameModeration(x, action.moderation));
      const co = action.co_moderator;
      if (!cur || cur.co_moderator !== null) return state;
      if ([cur.moderator, cur.source, cur.target].includes(co)) return state;
      if (!g.nodes.some((n) => n.id === co)) return state;
      const three: ModerationEdge = { ...cur, co_moderator: co };
      const two: ModerationEdge = {
        moderator: co,
        source: cur.source,
        target: cur.target,
        co_moderator: null,
      };
      const add = [three, two].filter((m) => !g.moderations.some((x) => sameModeration(x, m)));
      if (add.length === 0) return state;
      return withGraph(state, { ...g, moderations: [...g.moderations, ...add] });
    }
    case 'removeModeration': {
      const next = g.moderations.filter((x) => !sameModeration(x, action.moderation));
      if (next.length === g.moderations.length) return state;
      return withGraph(state, { ...g, moderations: next });
    }
    case 'removeElements':
      return removeIds(state, action.ids);
    case 'move':
      if (!(action.id in state.positions)) return state;
      return { ...state, positions: { ...state.positions, [action.id]: action.position } };
    case 'autoLayout':
      return { ...state, positions: autoLayout(g) };
    case 'load':
      return { graph: action.graph, positions: action.positions ?? autoLayout(action.graph) };
    default:
      return state;
  }
}

function push(h: History, next: ModelState): History {
  if (next === h.present) return h;
  return { past: [...h.past, h.present].slice(-HISTORY_LIMIT), present: next, future: [] };
}

/** 되돌리기 기록을 가진 reducer. move 는 기록하지 않는다 (끌기 시작에 checkpoint 를 남김). */
export function historyReducer(h: History, action: Action): History {
  switch (action.type) {
    case 'undo': {
      const prev = h.past[h.past.length - 1];
      if (!prev) return h;
      return { past: h.past.slice(0, -1), present: prev, future: [h.present, ...h.future] };
    }
    case 'redo': {
      const [next, ...rest] = h.future;
      if (!next) return h;
      return { past: [...h.past, h.present].slice(-HISTORY_LIMIT), present: next, future: rest };
    }
    case 'checkpoint':
      return { past: [...h.past, h.present].slice(-HISTORY_LIMIT), present: h.present, future: [] };
    case 'move':
      return { ...h, present: apply(h.present, action) };
    case 'load':
      return action.record
        ? push(h, apply(h.present, action))
        : { past: [], present: apply(h.present, action), future: [] };
    default:
      return push(h, apply(h.present, action));
  }
}

/** API 로 보낼 그래프 (노드는 놓은 순서 = 병렬 매개변수 순서). */
export function toApiGraph(state: ModelState): Graph {
  const g = state.graph;
  return {
    nodes: g.nodes.map((n) => ({ ...n })),
    paths: g.paths.map((p) => ({ ...p })),
    moderations: g.moderations.map((m) => ({ ...m })),
    options: { cov_scope: 'all' },
    decisions: [],
  };
}

/** 키 순서·간선 순서에 상관없는 그래프 비교용 문자열 (서버의 정규 JSON 처럼 간선을 정렬). */
export function graphKey(g: Graph): string {
  const nodes = g.nodes.map((n) => [n.id, n.role, n.variable, n.label]);
  const paths = g.paths.map((p) => `${p.source}>${p.target}`).sort();
  const mods = g.moderations
    .map((m) => `${m.moderator}+${m.co_moderator ?? ''}|${m.source}>${m.target}`)
    .sort();
  return JSON.stringify([nodes, paths, mods]);
}

/** 서버 문서의 그래프를 화면 그래프로 (모르는 키는 버리고 빠진 키는 채움). */
export function normalizeGraph(raw: Graph): Graph {
  return {
    nodes: (raw.nodes ?? []).map((n) => ({
      id: n.id,
      role: n.role,
      variable: n.variable ?? null,
      label: n.label ?? null,
    })),
    paths: (raw.paths ?? []).map((p) => ({ source: p.source, target: p.target })),
    moderations: (raw.moderations ?? []).map((m) => ({
      moderator: m.moderator,
      source: m.source,
      target: m.target,
      co_moderator: m.co_moderator ?? null,
    })),
    options: { cov_scope: 'all' },
    decisions: [],
  };
}

export function nodeName(g: Graph, id: string): string {
  const n = g.nodes.find((x) => x.id === id);
  return n ? (n.label ?? n.variable ?? n.id) : id;
}
