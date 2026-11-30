// 변수 매핑 보드의 상태와 순수 함수 (통계 계산 없음: 이름과 위치만 다룬다).
// 변수 종류 → 변수 → 하위요인 → 문항. 문항은 한 곳에만 있을 수 있다 (풀 = 어디에도 매핑되지 않음).
import type { MappingColumnType, MappingDoc, VariableType } from '../../../api/types-analysis';

export interface DraftItem {
  name: string;
  reverse: boolean;
}

export interface DraftSub {
  id: string;
  name: string;
  items: DraftItem[];
}

export interface DraftVar {
  id: string;
  name: string;
  type: VariableType;
  subs: DraftSub[];
}

/** 열 변수 (인구통계 열 하나; 문항 없음) */
export interface DraftColumn {
  name: string;
  type: MappingColumnType;
  label: string | null;
}

export interface Draft {
  vars: DraftVar[];
  columns: DraftColumn[];
  /** 새 id 를 만들 때 쓰는 일련번호 */
  seq: number;
}

/** 문항이 있는 곳: 하위요인 id, 또는 POOL */
export const POOL = 'pool';
export type Place = string;

export function emptyDraft(): Draft {
  return { vars: [], columns: [], seq: 0 };
}

function nextId(d: Draft, prefix: string): [string, Draft] {
  const seq = d.seq + 1;
  return [`${prefix}${seq}`, { ...d, seq }];
}

export function fromDoc(doc: MappingDoc): Draft {
  let seq = 0;
  const vars = doc.variables.map((v) => {
    seq += 1;
    const id = `v${seq}`;
    const subs = v.sub_factors.map((sf) => {
      seq += 1;
      return {
        id: `s${seq}`,
        name: sf.name,
        items: sf.items.map((i) => ({ name: i.name, reverse: i.reverse })),
      };
    });
    return { id, name: v.name, type: v.type, subs };
  });
  const columns = (doc.columns ?? []).map((c) => ({ name: c.name, type: c.type, label: c.label ?? null }));
  return { vars, columns, seq };
}

/** 열 변수 하나를 정한다 (type null = 쓰지 않음). */
export function setColumn(d: Draft, name: string, type: MappingColumnType | null): Draft {
  const rest = d.columns.filter((c) => c.name !== name);
  if (type === null) return { ...d, columns: rest };
  const old = d.columns.find((c) => c.name === name);
  const next = { name, type, label: old?.label ?? null };
  const at = d.columns.findIndex((c) => c.name === name);
  const columns = at < 0 ? [...d.columns, next] : d.columns.map((c) => (c.name === name ? next : c));
  return { ...d, columns };
}

/** 저장할 문서 본문 (보드의 변수 순서 그대로). */
export function toDoc(d: Draft, sampleSnapshotId: string): MappingDoc {
  return {
    sample_snapshot_id: sampleSnapshotId,
    variables: d.vars.map((v) => ({
      name: v.name,
      type: v.type,
      sub_factors: v.subs.map((s) => ({
        name: s.name,
        items: s.items.map((i) => ({ name: i.name, reverse: i.reverse })),
      })),
    })),
    // 열 변수가 있을 때만 (없으면 서버 기본값 = 빈 목록)
    ...(d.columns.length > 0
      ? {
          columns: d.columns.map((c) => ({
            kind: 'column' as const,
            name: c.name,
            label: c.label,
            type: c.type,
          })),
        }
      : {}),
  };
}

/** 문항 → 있는 곳들 (정상이면 한 곳). */
export function placesOf(d: Draft): Map<string, string[]> {
  const out = new Map<string, string[]>();
  for (const v of d.vars) {
    for (const s of v.subs) {
      for (const i of s.items) out.set(i.name, [...(out.get(i.name) ?? []), s.id]);
    }
  }
  return out;
}

/** 두 곳 이상에 들어간 문항 (불러온 문서에서만 생길 수 있음; 저장을 막는다). */
export function duplicateItems(d: Draft): string[] {
  return [...placesOf(d)].filter(([, p]) => p.length > 1).map(([n]) => n);
}

/** 풀(어디에도 매핑되지 않은 문항): 문항 열 순서대로. */
export function unmappedItems(d: Draft, itemColumns: readonly string[]): string[] {
  const placed = placesOf(d);
  return itemColumns.filter((c) => !placed.has(c));
}

/** 표본의 문항 열이 아닌데 매핑에 들어 있는 이름 (예: 옛 표본의 매핑을 불러온 경우). */
export function foreignItems(d: Draft, itemColumns: readonly string[]): string[] {
  const known = new Set(itemColumns);
  return [...placesOf(d).keys()].filter((n) => !known.has(n));
}

export function findSub(d: Draft, subId: string): { v: DraftVar; s: DraftSub } | undefined {
  for (const v of d.vars) {
    const s = v.subs.find((x) => x.id === subId);
    if (s) return { v, s };
  }
  return undefined;
}

export function addVariable(d: Draft, type: VariableType, name: string): Draft {
  const [vid, d1] = nextId(d, 'v');
  const [sid, d2] = nextId(d1, 's');
  // 새 변수는 변수 이름과 같은 하위요인 하나로 시작한다 (하위요인이 하나면 변수 점수만 만든다)
  return { ...d2, vars: [...d2.vars, { id: vid, name, type, subs: [{ id: sid, name, items: [] }] }] };
}

export function renameVariable(d: Draft, varId: string, name: string): Draft {
  return {
    ...d,
    vars: d.vars.map((v) => {
      if (v.id !== varId) return v;
      // 하위요인이 하나이고 그 이름이 변수 이름과 같았으면 함께 바꾼다
      const subs = v.subs.length === 1 && v.subs[0]!.name === v.name ? [{ ...v.subs[0]!, name }] : v.subs;
      return { ...v, name, subs };
    }),
  };
}

export function setVariableType(d: Draft, varId: string, type: VariableType): Draft {
  return { ...d, vars: d.vars.map((v) => (v.id === varId ? { ...v, type } : v)) };
}

/** 변수를 지운다 (문항은 풀로 돌아감). */
export function deleteVariable(d: Draft, varId: string): Draft {
  return { ...d, vars: d.vars.filter((v) => v.id !== varId) };
}

export function addSubFactor(d: Draft, varId: string, name: string): Draft {
  const [sid, d1] = nextId(d, 's');
  return {
    ...d1,
    vars: d1.vars.map((v) =>
      v.id === varId ? { ...v, subs: [...v.subs, { id: sid, name, items: [] }] } : v,
    ),
  };
}

export function renameSubFactor(d: Draft, subId: string, name: string): Draft {
  return {
    ...d,
    vars: d.vars.map((v) => ({ ...v, subs: v.subs.map((s) => (s.id === subId ? { ...s, name } : s)) })),
  };
}

/** 하위요인을 지운다 (문항은 풀로 돌아감). */
export function deleteSubFactor(d: Draft, subId: string): Draft {
  return { ...d, vars: d.vars.map((v) => ({ ...v, subs: v.subs.filter((s) => s.id !== subId) })) };
}

export function setReverse(d: Draft, subId: string, item: string, reverse: boolean): Draft {
  return {
    ...d,
    vars: d.vars.map((v) => ({
      ...v,
      subs: v.subs.map((s) =>
        s.id === subId ? { ...s, items: s.items.map((i) => (i.name === item ? { ...i, reverse } : i)) } : s,
      ),
    })),
  };
}

export type MoveResult = { ok: true; draft: Draft } | { ok: false; blocked: string[] };

/**
 * 문항을 옮긴다 (to = 하위요인 id 또는 POOL). 옮기는 문항은 원래 있던 곳에서 빠지므로 두 곳에 들어가지 않는다.
 * 두 곳 이상에 있는 문항(불러온 문서의 중복)은 어느 곳에서 옮길지 알 수 없어 막는다.
 * 풀에서 오는 문항의 역문항 표시는 reverseOf(코드북)로 정한다.
 */
export function moveItems(
  d: Draft,
  names: readonly string[],
  to: Place,
  reverseOf: (item: string) => boolean,
): MoveResult {
  const places = placesOf(d);
  const blocked = names.filter((n) => (places.get(n)?.length ?? 0) > 1);
  if (blocked.length > 0) return { ok: false, blocked };
  if (to !== POOL && !findSub(d, to)) return { ok: false, blocked: [...names] };
  const moving = new Set(names);
  const carried = new Map<string, DraftItem>();
  const vars = d.vars.map((v) => ({
    ...v,
    subs: v.subs.map((s) => {
      const keep: DraftItem[] = [];
      for (const i of s.items) {
        if (moving.has(i.name) && s.id !== to) carried.set(i.name, i);
        else keep.push(i);
      }
      return { ...s, items: keep };
    }),
  }));
  if (to === POOL) return { ok: true, draft: { ...d, vars } };
  const already = new Set(findSub({ ...d, vars }, to)!.s.items.map((i) => i.name));
  const add = names
    .filter((n) => !already.has(n))
    .map((n) => carried.get(n) ?? { name: n, reverse: reverseOf(n) });
  return {
    ok: true,
    draft: {
      ...d,
      vars: vars.map((v) => ({
        ...v,
        subs: v.subs.map((s) => (s.id === to ? { ...s, items: [...s.items, ...add] } : s)),
      })),
    },
  };
}

/**
 * 제안된 변수 하나를 보드에 넣는다. 이미 다른 곳에 있는 문항은 넣지 않고 blocked 로 돌려준다
 * (한 문항은 한 곳에만). 같은 이름의 변수가 있으면 이름 뒤에 _2, _3 … 을 붙인다.
 */
export function addProposedVariable(
  d: Draft,
  proposal: { name: string; type: VariableType; subs: { name: string; items: string[] }[] },
  reverseOf: (item: string) => boolean,
): { draft: Draft; blocked: string[] } {
  const placed = placesOf(d);
  const blocked: string[] = [];
  const names = new Set(d.vars.map((v) => v.name));
  let name = proposal.name;
  for (let k = 2; names.has(name); k += 1) name = `${proposal.name}_${k}`;
  let next = d;
  const [vid, d1] = nextId(next, 'v');
  next = d1;
  const subs: DraftSub[] = [];
  for (const sp of proposal.subs) {
    const items: DraftItem[] = [];
    for (const it of sp.items) {
      if (placed.has(it)) blocked.push(it);
      else items.push({ name: it, reverse: reverseOf(it) });
    }
    if (items.length === 0) continue;
    const [sid, dn] = nextId(next, 's');
    next = dn;
    const subName = proposal.subs.length === 1 ? name : sp.name;
    subs.push({ id: sid, name: subName, items });
  }
  if (subs.length === 0) return { draft: d, blocked };
  return { draft: { ...next, vars: [...next.vars, { id: vid, name, type: proposal.type, subs }] }, blocked };
}

/** 같은 그릇(풀 또는 하위요인) 안에서 a 와 b 사이(양 끝 포함)의 문항. */
export function rangeBetween(order: readonly string[], a: string, b: string): string[] {
  const i = order.indexOf(a);
  const j = order.indexOf(b);
  if (i < 0 || j < 0) return [b];
  return order.slice(Math.min(i, j), Math.max(i, j) + 1);
}

// ---- 서버 검사 오류 → 보드의 요소 ----
export interface ElementErrors {
  /** 변수 id → 문구 */
  vars: Record<string, string[]>;
  /** 하위요인 id → 문구 */
  subs: Record<string, string[]>;
  /** 문항 이름 → 문구 */
  items: Record<string, string[]>;
  /** 요소에 붙일 수 없는 오류 */
  general: string[];
}

export function noErrors(): ElementErrors {
  return { vars: {}, subs: {}, items: {}, general: [] };
}

function push(map: Record<string, string[]>, key: string, msg: string) {
  map[key] = [...(map[key] ?? []), msg];
}

/** 점수 이름(변수 또는 하위요인 이름) → 요소 id 목록 */
function byScoreName(d: Draft, name: string): { vars: string[]; subs: string[] } {
  const vars: string[] = [];
  const subs: string[] = [];
  for (const v of d.vars) {
    if (v.name === name) vars.push(v.id);
    for (const s of v.subs) if (s.name === name && !(v.subs.length === 1 && v.name === name)) subs.push(s.id);
  }
  return { vars, subs };
}

export interface ServerError {
  code: string;
  detail: unknown;
  message: string;
}

/**
 * 서버 오류(PUT P/docs/mapping) 를 보드 요소에 붙인다. text(code) 는 한국어 문구.
 * - invalid_document: detail[].loc = ["variables", i, "sub_factors", j, "items", k, …] (toDoc 의 순서)
 * - not_item / unknown_variable: detail.name = 문항, detail.score = 점수 이름
 * - duplicate_score_name: detail.names / score_name_clash: detail.name / invalid_score: detail.score
 * - item_mapped_twice: detail.item = 문항, detail.places = 서버가 찾은 자리 ("변수/하위요인")
 */
export function errorsFromServer(d: Draft, err: ServerError, text: (code: string) => string): ElementErrors {
  const out = noErrors();
  const detail = (err.detail ?? {}) as Record<string, unknown>;
  const str = (x: unknown) => (typeof x === 'string' ? x : null);
  if (err.code === 'invalid_document' && Array.isArray(err.detail)) {
    for (const e of err.detail as { loc?: unknown[]; msg?: string; type?: string }[]) {
      const loc = (e.loc ?? []).map(String);
      const msg = text(`doc:${e.type ?? ''}`);
      const vi = loc[0] === 'variables' ? Number(loc[1]) : NaN;
      const v = Number.isInteger(vi) ? d.vars[vi] : undefined;
      if (!v) {
        out.general.push(msg);
        continue;
      }
      if (loc[2] === 'sub_factors' && loc.length > 3) {
        const s = v.subs[Number(loc[3])];
        if (s && loc[4] === 'items' && loc.length > 5) {
          const item = s.items[Number(loc[5])];
          if (item) push(out.items, item.name, msg);
          else push(out.subs, s.id, msg);
        } else if (s) push(out.subs, s.id, msg);
        else push(out.vars, v.id, msg);
      } else if (loc[2] === 'sub_factors' && loc.length === 3 && v.subs.length === 0) {
        push(out.vars, v.id, text('doc:no_sub_factors'));
      } else push(out.vars, v.id, msg);
    }
    return out;
  }
  const msg = text(err.code);
  const item = str(detail.name);
  const score = str(detail.score);
  const twice = err.code === 'item_mapped_twice' ? str(detail.item) : null;
  if (twice !== null) {
    const places = Array.isArray(detail.places) ? (detail.places as unknown[]).map(String).join(', ') : '';
    const full = places === '' ? msg : `${msg}: ${places}`;
    if (placesOf(d).has(twice)) push(out.items, twice, full);
    out.general.push(`${twice}: ${full}`);
    return out;
  }
  if ((err.code === 'not_item' || err.code === 'unknown_variable') && item !== null) {
    if (placesOf(d).has(item)) push(out.items, item, msg);
    else out.general.push(`${item}: ${msg}`);
    return out;
  }
  const names: string[] =
    err.code === 'duplicate_score_name' && Array.isArray(detail.names)
      ? (detail.names as unknown[]).map(String)
      : err.code === 'score_name_clash' && item !== null
        ? [item]
        : score !== null
          ? [score]
          : [];
  let attached = false;
  for (const n of names) {
    const hit = byScoreName(d, n);
    for (const id of hit.vars) push(out.vars, id, msg);
    for (const id of hit.subs) push(out.subs, id, msg);
    attached = attached || hit.vars.length + hit.subs.length > 0;
  }
  if (!attached) out.general.push(msg);
  return out;
}
