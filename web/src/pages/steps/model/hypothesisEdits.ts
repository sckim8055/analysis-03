// 가설 목록 편집 (화면 상태). 서버가 만든 목록(POST /model/hypotheses, 저장 문서와 병합됨) 위에
// 사용자가 고친 문장·기대 방향·판정 기준을 구조 식별자(key)로 얹는다. 구조를 바꿔 목록을 다시 받아도
// 같은 key 의 편집은 남는다. 기본 문장은 서버가 만든다 (화면에서 문장을 짓지 않음).
import type {
  Criterion,
  Expected,
  HypothesisItem,
  HypothesisList,
  HypothesesDocBody,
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

/** key 별 판정 기준 → 문서의 id 별 (기본값만 있는 항목은 뺀다). */
export function criteriaToDoc(list: HypothesisList, byKey: CriteriaByKey): Record<string, Criterion> {
  const out: Record<string, Criterion> = {};
  for (const it of walk(list.items)) {
    const c = byKey[it.key];
    if (!c) continue;
    const method = it.kind === 'mediation' ? c.method : null;
    if (method === null && c.multi_index_rule === 'any') continue;
    out[it.id] = { method, multi_index_rule: c.multi_index_rule };
  }
  return out;
}

export function docBody(
  list: HypothesisList,
  criteria: Record<string, Criterion>,
  overrides: HypothesesDocBody['overrides'] = {},
): HypothesesDocBody {
  return { hypotheses: list, criteria, overrides };
}

/** 비어 있는 문장 (저장 전에 막음). */
export function emptyTexts(list: HypothesisList): string[] {
  return [...walk(list.items)].filter((it) => it.text.trim() === '').map((it) => it.id);
}
