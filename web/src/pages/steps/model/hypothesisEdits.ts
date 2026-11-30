// 가설 목록 편집 (화면 상태). 서버가 만든 목록(POST /model/hypotheses, 저장 문서와 병합됨) 위에
// 사용자가 고친 문장·기대 방향·판정 기준을 구조 식별자(key)로 얹는다 (판정 기준은 verdicts 문서로 보냄). 구조를 바꿔 목록을 다시 받아도
// 같은 key 의 편집은 남는다. 기본 문장은 서버가 만든다 (화면에서 문장을 짓지 않음).
import type {
  Criterion,
  Expected,
  HypothesisItem,
  HypothesisList,
  HypothesesDocBody,
  NumberSpec,
} from '../../../api/types-model';

export interface ItemEdit {
  text?: string;
  expected?: Expected;
}

export type Edits = Record<string, ItemEdit>;
export type CriteriaByKey = Record<string, Criterion>;

export function* walk(items: readonly HypothesisItem[]): Generator<HypothesisItem> {
  for (const it of items) {
    yield it;
    yield* walk(it.children);
  }
}

function editItem(it: HypothesisItem, edits: Edits): HypothesisItem {
  const e = edits[it.key];
  let next: HypothesisItem = { ...it, children: it.children.map((c) => editItem(c, edits)) };
  if (e?.expected !== undefined) next = { ...next, expected: e.expected };
  if (e?.text !== undefined) next = { ...next, text: e.text, text_edited: true };
  return next;
}

export function applyEdits(list: HypothesisList, edits: Edits): HypothesisList {
  return { ...list, items: list.items.map((it) => editItem(it, edits)) };
}

/** 저장 문서의 판정 기준(id 별) → key 별 (지금 목록에 있는 id 만). */
export function criteriaFromDoc(
  list: HypothesisList,
  byId: Record<string, Criterion> | undefined,
): CriteriaByKey {
  const out: CriteriaByKey = {};
  if (!byId) return out;
  for (const it of walk(list.items)) {
    const c = byId[it.id];
    if (c) out[it.key] = { method: c.method ?? null, multi_index_rule: c.multi_index_rule ?? 'any' };
  }
  return out;
}

const DEFAULT_CRITERION: Criterion = { method: null, multi_index_rule: 'any' };

/**
 * verdicts 문서에 보낼 판정 기준 (id 별): 화면에서 정한 기준(key 별)이 이미 저장된 기준(id 별, 없으면 기본값)과
 * 다른 것만. 매개 가설이 아니면 method 는 null.
 */
export function criteriaToSend(
  list: HypothesisList,
  byKey: CriteriaByKey,
  saved: Record<string, Criterion>,
): Record<string, Criterion> {
  const out: Record<string, Criterion> = {};
  for (const it of walk(list.items)) {
    const c = byKey[it.key];
    if (!c) continue;
    const want: Criterion = {
      method: it.kind === 'mediation' ? c.method : null,
      multi_index_rule: c.multi_index_rule,
    };
    const have = saved[it.id] ?? DEFAULT_CRITERION;
    if ((have.method ?? null) === want.method && (have.multi_index_rule ?? 'any') === want.multi_index_rule)
      continue;
    out[it.id] = want;
  }
  return out;
}

export type Numbers = Record<string, NumberSpec>;

/** 서버 기본 순서와 같은 규칙: 종류 묶음(직접 → 매개 → 조절 → 조절된 매개) 안에서 목록 순서 (modelspec.default_order). */
const KIND_RANK: Record<string, number> = { direct: 0, mediation: 1, moderation: 2, moderated_mediation: 3 };

export function defaultOrder(list: HypothesisList): string[] {
  return list.items
    .map((it, i) => ({ id: it.id, r: KIND_RANK[it.kind] ?? 4, i }))
    .sort((a, b) => a.r - b.r || a.i - b.i)
    .map((x) => x.id);
}

/** 저장된 순서에서 없는 id 는 빼고 빠진 id 는 기본 순서로 뒤에 (modelspec.resolve_order). */
export function resolveOrder(list: HypothesisList, order: readonly string[] | null | undefined): string[] {
  const base = defaultOrder(list);
  if (!order) return base;
  const ids = new Set(base);
  const out = [...new Set(order)].filter((x) => ids.has(x));
  return [...out, ...base.filter((x) => !out.includes(x))];
}

/** id 를 to 자리로 옮긴 새 순서. */
export function moveTo(order: readonly string[], id: string, to: number): string[] {
  const from = order.indexOf(id);
  if (from < 0) return [...order];
  const next = order.filter((x) => x !== id);
  next.splice(Math.max(0, Math.min(to, next.length)), 0, id);
  return next;
}

/**
 * 가설 문서 본문. order 는 기본 순서와 다를 때만 보낸다 (같으면 서버가 "순서를 바꾸지 않음"으로 보고
 * 새 항목을 자기 종류 묶음 끝에 붙임). numbers 는 잠근 번호만. 판정 기준은 넣지 않는다 (verdicts 문서).
 */
export function docBody(
  list: HypothesisList,
  overrides: HypothesesDocBody['overrides'] = {},
  order: readonly string[] | null = null,
  numbers: Numbers = {},
): HypothesesDocBody {
  const out: HypothesesDocBody = { hypotheses: list, criteria: {}, overrides };
  const ord = order === null ? null : resolveOrder(list, order);
  if (ord !== null && ord.join('\u0000') !== defaultOrder(list).join('\u0000')) out.order = ord;
  const locked = Object.fromEntries(Object.entries(numbers).filter(([, n]) => n.locked));
  if (Object.keys(locked).length > 0) out.numbers = locked;
  return out;
}

/** 비어 있는 문장 (저장 전에 막음). */
export function emptyTexts(list: HypothesisList): string[] {
  return [...walk(list.items)].filter((it) => it.text.trim() === '').map((it) => it.id);
}

function stripItem(it: HypothesisItem): HypothesisItem {
  const { display_number: _n, ...rest } = it;
  void _n;
  return { ...rest, children: it.children.map(stripItem) };
}

/** 서버 표시 번호를 뺀 목록 (번호는 순서에서 서버가 다시 매기므로 문장·구조 비교에서 뺀다). */
export function withoutNumbers(list: HypothesisList): HypothesisList {
  return { ...list, items: list.items.map(stripItem) };
}
