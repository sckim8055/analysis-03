// 서버가 돌려준 구조 오류·대응 차이·계획 문제를 한국어 문장과 캔버스 요소 id 로 바꾼다
// (판정은 서버가 하고, 여기서는 서버 결과의 코드·노드 id 를 사람이 읽는 말로 옮길 뿐이다).
import { ko } from '../../../i18n/ko';
import { moderationId, nodeName, pathId } from './graphState';
import type { EdgeDiff, Graph, GraphError, HypothesisItem } from '../../../api/types-model';
import type { PlanIssue } from '../../../api/types-results';

function str(x: unknown): string | null {
  return typeof x === 'string' ? x : null;
}

function edgeOf(detail: Record<string, unknown>): Record<string, unknown> | null {
  const e = detail.edge;
  return typeof e === 'object' && e !== null ? (e as Record<string, unknown>) : null;
}

/** 오류가 가리키는 캔버스 요소 id 들 (노드·경로·조절). */
export function errorTargets(err: GraphError): string[] {
  const d = err.detail ?? {};
  const out: string[] = [];
  const node = str(d.node);
  if (node) out.push(node);
  if (Array.isArray(d.nodes)) for (const n of d.nodes) if (typeof n === 'string') out.push(n);
  const e = edgeOf(d);
  if (e) {
    const s = str(e.source);
    const t = str(e.target);
    const m = str(e.moderator);
    if (s && t && m) {
      out.push(moderationId({ moderator: m, co_moderator: str(e.co_moderator), source: s, target: t }));
    } else if (s && t) {
      out.push(pathId(s, t));
    }
  }
  return out;
}

/** 오류 문장 (노드 이름은 그래프의 라벨). */
export function describeError(err: GraphError, graph: Graph): string {
  const d = err.detail ?? {};
  const name = (id: unknown) => (typeof id === 'string' ? nodeName(graph, id) : '');
  let subject = '';
  const e = edgeOf(d);
  if (e) {
    const m = str(e.moderator);
    const co = str(e.co_moderator);
    const path = `${name(e.source)} → ${name(e.target)}`;
    subject = m ? `${[m, co].filter(Boolean).map(name).join(' × ')} → (${path})` : path;
  } else if (str(d.node)) {
    subject = name(d.node);
  } else if (Array.isArray(d.nodes)) {
    subject = d.nodes.map(name).join(err.code === 'cycle' ? ' → ' : ', ');
  } else if (typeof d.count === 'number' && typeof d.max === 'number') {
    subject = `${String(d.count)} / ${String(d.max)}`;
  }
  const fn = ko.model.errorCodes[err.code];
  return fn ? fn(subject) : ko.model.unknownCode(err.code);
}

/** 오류를 요소 id 별로 모은다 (요소 옆에 보여 주기 위해). */
export function errorsByElement(errors: readonly GraphError[], graph: Graph): Map<string, string[]> {
  const out = new Map<string, string[]>();
  for (const err of errors) {
    const text = describeError(err, graph);
    for (const id of errorTargets(err)) out.set(id, [...(out.get(id) ?? []), text]);
  }
  return out;
}

export function describeDiff(d: EdgeDiff, missing: boolean): string {
  if (d.kind === 'moderation') {
    return missing ? ko.model.match.missingModeration(d.text) : ko.model.match.extraModeration(d.text);
  }
  return missing ? ko.model.match.missingPath(d.text) : ko.model.match.extraPath(d.text);
}

export function describeIssue(issue: PlanIssue): string {
  return ko.hypotheses.issueCodes[issue.code] ?? ko.hypotheses.unknownIssue(issue.code);
}

const MOD_ROLES = new Set(['W', 'Z']);

/** 가설 항목이 그래프에서 가리키는 요소 (노드·경로·조절) id. */
export function hypothesisElements(item: HypothesisItem, graph: Graph): string[] {
  const chain = item.nodes.filter((_n, i) => !MOD_ROLES.has(item.roles[i] ?? ''));
  const mods = item.nodes.filter((_n, i) => MOD_ROLES.has(item.roles[i] ?? ''));
  const segs: [string, string][] = [];
  for (let i = 0; i + 1 < chain.length; i += 1) segs.push([chain[i]!, chain[i + 1]!]);
  const out = new Set<string>(item.nodes);
  if (item.kind !== 'moderation') for (const [s, t] of segs) out.add(pathId(s, t));
  if (item.kind === 'moderation' || item.kind === 'moderated_mediation') {
    const modSet = new Set(mods);
    for (const m of graph.moderations) {
      const ms = [m.moderator, m.co_moderator].filter((x): x is string => x !== null);
      const onSeg = segs.some(([s, t]) => s === m.source && t === m.target);
      if (!onSeg) continue;
      const same =
        item.kind === 'moderation'
          ? ms.length === modSet.size && ms.every((x) => modSet.has(x))
          : ms.every((x) => modSet.has(x));
      if (same) out.add(moderationId(m));
    }
  }
  return [...out];
}

/** 경로·조절 선의 라벨: 그 선 하나에 해당하는 가설(직접효과·조절) 번호. */
export function edgeLabels(items: readonly HypothesisItem[], graph: Graph): Map<string, string> {
  const out = new Map<string, string[]>();
  for (const it of items) {
    if (it.kind !== 'direct' && it.kind !== 'moderation') continue;
    for (const id of hypothesisElements(it, graph)) {
      if (id.startsWith('p:') || id.startsWith('m:')) out.set(id, [...(out.get(id) ?? []), it.id]);
    }
  }
  return new Map([...out].map(([k, v]) => [k, v.join(' · ')]));
}
