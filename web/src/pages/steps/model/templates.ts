// 템플릿 카드의 그래프(자리표시 변수 <X> 등)에 매핑한 변수를 채워 캔버스 그래프를 만든다.
// X·Y 는 여러 변수를 고를 수 있다: 서버의 다중 X/Y 분리(expand_multi_x / expand_multi_y)가
// 판정 패널에서 X·Y 마다 나눈 모형을 보여 준다. 그 밖의 자리는 변수 하나.
import type {
  Graph,
  GraphNode,
  MappedVariable,
  Role,
  TemplateCard,
  VariableType,
} from '../../../api/types-model';

/** 역할 → 고를 수 있는 매핑 변수 종류 */
export const ROLE_TYPES: Record<Role, VariableType> = {
  X: 'independent',
  M: 'mediator',
  W: 'moderator',
  Z: 'moderator',
  Y: 'dependent',
  COV: 'control',
};

/** 변수 종류 → 캔버스에 놓을 때의 역할 (조절변수는 W, 이미 W 가 있으면 Z). other 는 놓지 않음. */
export function roleForType(type: VariableType, nodes: readonly GraphNode[]): Role | null {
  switch (type) {
    case 'independent':
      return 'X';
    case 'mediator':
      return 'M';
    case 'moderator':
      return nodes.some((n) => n.role === 'W') && !nodes.some((n) => n.role === 'Z') ? 'Z' : 'W';
    case 'dependent':
      return 'Y';
    case 'control':
      return 'COV';
    default:
      return null;
  }
}

export interface Slot {
  /** 템플릿 노드 id (x, m1, w …) */
  nodeId: string;
  role: Role;
  /** 템플릿의 자리 이름 (X, M1, W …) */
  label: string;
  multi: boolean;
  type: VariableType;
}

export function isPlaceholder(n: GraphNode): boolean {
  return typeof n.variable === 'string' && n.variable.startsWith('<') && n.variable.endsWith('>');
}

export function slotsOf(card: Pick<TemplateCard, 'graph'>): Slot[] {
  return card.graph.nodes.filter(isPlaceholder).map((n) => ({
    nodeId: n.id,
    role: n.role,
    label: n.label ?? n.variable!.slice(1, -1),
    multi: n.role === 'X' || n.role === 'Y',
    type: ROLE_TYPES[n.role],
  }));
}

/** 자리 id → 고른 변수 이름들 */
export type Fill = Record<string, string[]>;

export interface FillProblem {
  kind: 'empty' | 'duplicate' | 'too_many';
  slot?: string;
  variable?: string;
}

export function checkFill(slots: readonly Slot[], fill: Fill, covariates: readonly string[]): FillProblem[] {
  const problems: FillProblem[] = [];
  const seen = new Set<string>();
  for (const s of slots) {
    const vs = fill[s.nodeId] ?? [];
    if (vs.length === 0) problems.push({ kind: 'empty', slot: s.nodeId });
    if (!s.multi && vs.length > 1) problems.push({ kind: 'too_many', slot: s.nodeId });
    for (const v of vs) {
      if (seen.has(v)) problems.push({ kind: 'duplicate', variable: v });
      seen.add(v);
    }
  }
  for (const v of covariates) {
    if (seen.has(v)) problems.push({ kind: 'duplicate', variable: v });
    seen.add(v);
  }
  return problems;
}

function label(vars: readonly MappedVariable[], name: string): string | null {
  return vars.find((v) => v.name === name)?.label ?? null;
}

function product<T>(lists: T[][]): T[][] {
  return lists.reduce<T[][]>((acc, xs) => acc.flatMap((a) => xs.map((x) => [...a, x])), [[]]);
}

/** 템플릿 그래프에 변수를 채운다 (노드 id = 변수 이름; 여러 X·Y 는 같은 간선을 변수마다 복제). */
export function fillTemplate(
  card: Pick<TemplateCard, 'graph'>,
  fill: Fill,
  variables: readonly MappedVariable[],
  covariates: readonly string[] = [],
): Graph {
  const g = card.graph;
  const inst = new Map<string, string[]>();
  const nodes: GraphNode[] = [];
  for (const n of g.nodes) {
    const chosen = isPlaceholder(n) ? (fill[n.id] ?? []) : [n.variable ?? n.id];
    inst.set(n.id, chosen);
    for (const v of chosen) nodes.push({ id: v, role: n.role, variable: v, label: label(variables, v) });
  }
  for (const v of covariates) nodes.push({ id: v, role: 'COV', variable: v, label: label(variables, v) });
  const of = (id: string | null) => (id === null ? [null] : (inst.get(id) ?? []));
  const paths = g.paths.flatMap((p) =>
    product<string>([of(p.source) as string[], of(p.target) as string[]]).map(([source, target]) => ({
      source: source!,
      target: target!,
    })),
  );
  const moderations = g.moderations.flatMap((m) =>
    product<string | null>([of(m.moderator), of(m.co_moderator), of(m.source), of(m.target)]).map(
      ([moderator, co, source, target]) => ({
        moderator: moderator!,
        co_moderator: co ?? null,
        source: source!,
        target: target!,
      }),
    ),
  );
  return { nodes, paths, moderations, options: { cov_scope: 'all' }, decisions: [] };
}

/** 썸네일용: 자리표시 그래프 그대로 (라벨은 자리 이름). */
export function thumbnailGraph(card: Pick<TemplateCard, 'graph'>): Graph {
  return {
    nodes: card.graph.nodes.map((n) => ({ ...n, label: n.label ?? n.variable })),
    paths: card.graph.paths.map((p) => ({ ...p })),
    moderations: card.graph.moderations.map((m) => ({ ...m, co_moderator: m.co_moderator ?? null })),
    options: { cov_scope: 'all' },
    decisions: [],
  };
}
