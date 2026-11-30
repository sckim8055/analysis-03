// F8: 범주 병합 다시 정의 — 지금 정의(서버 derived_definitions)에서 새 정의 전체(mapping + 값 라벨)를 만든다.
// 통계 계산이 아니라 "어느 원래 코드가 어느 병합 코드로 가는가"의 표를 고치는 일이다. 코드·라벨은 서버 값 그대로.
// - mapping 에는 바뀌는 코드만 넣는다 (병합하지 않은 범주는 dataprep 규칙대로 제 코드를 그대로 가짐).
// - 값 라벨은 새 열의 모든 코드에 대해 보낸다: 묶음은 지금 라벨(새 묶음은 입력한 이름), 병합하지 않은 범주는 새 열의
//   지금 라벨 → 없으면 원래 열의 라벨.
// - 새 묶음의 코드는 서버가 준 원래 열의 다음 빈 코드부터, 남은 묶음이 쓰지 않는 첫 코드.
import type { Cell, ChangeOperation } from '../../../api/types';
import { codeKey } from '../../../lib/cells';

export type Pair = [Cell, Cell];

export interface MergeGroup {
  /** 병합 뒤 코드 */
  code: Cell;
  /** 이 코드로 가는 원래 코드 (원래 값 순서) */
  sources: Cell[];
}

/** 원래 코드 → 병합 뒤 코드 (mapping 에 없는 코드는 그대로). */
function finals(sourceCodes: readonly Cell[], mapping: readonly Pair[]): Map<string, Cell> {
  const m = new Map(mapping.map(([a, b]) => [codeKey(a), b] as const));
  return new Map(sourceCodes.map((c) => [codeKey(c), m.has(codeKey(c)) ? m.get(codeKey(c))! : c] as const));
}

function sortCodes(a: Cell, b: Cell): number {
  return typeof a === 'number' && typeof b === 'number' ? a - b : codeKey(a).localeCompare(codeKey(b));
}

/** 묶음: 원래 코드가 둘 이상 모이거나 다른 코드로 옮겨 간 병합 뒤 코드. */
function groupsFrom(sourceCodes: readonly Cell[], fin: Map<string, Cell>): MergeGroup[] {
  const byCode = new Map<string, MergeGroup>();
  for (const c of sourceCodes) {
    const t = fin.get(codeKey(c))!;
    const g = byCode.get(codeKey(t)) ?? { code: t, sources: [] };
    g.sources.push(c);
    byCode.set(codeKey(t), g);
  }
  const out = [...byCode.values()].filter(
    (g) => g.sources.length > 1 || codeKey(g.sources[0]!) !== codeKey(g.code),
  );
  out.sort((a, b) => sortCodes(a.code, b.code));
  return out;
}

/** 지금 정의의 묶음들 (병합 뒤 코드 순서). */
export function groupsOf(sourceCodes: readonly Cell[], mapping: readonly Pair[]): MergeGroup[] {
  return groupsFrom(sourceCodes, finals(sourceCodes, mapping));
}

export interface PlanInput {
  source: string;
  column: string;
  /** 원래 열의 범주 값 (서버 범주 목록) */
  sourceCodes: readonly Cell[];
  sourceLabels: Readonly<Record<string, string>>;
  /** 새 열이 있으면 그 지금 값 라벨 (없으면 {}) */
  derivedLabels: Readonly<Record<string, string>>;
  /** 지금 정의 (새 열이 없으면 []) */
  current: readonly Pair[];
  /** 서버가 정한 원래 열의 다음 빈 코드 */
  nextCode: number;
  /** 새 열이 이미 있는가 (있으면 다시 정의, 없으면 새로 만듦) */
  exists: boolean;
}

export interface Plan {
  mapping: Pair[];
  labels: Record<string, string>;
  /** 새 묶음의 코드 (merge 일 때) */
  newCode: Cell | null;
  operation: ChangeOperation;
}

function finish(input: PlanInput, fin: Map<string, Cell>, newLabel: [Cell, string] | null): Plan | null {
  const mapping: Pair[] = [];
  for (const c of input.sourceCodes) {
    const t = fin.get(codeKey(c))!;
    if (codeKey(t) !== codeKey(c)) mapping.push([c, t]);
  }
  if (mapping.length === 0) {
    if (!input.exists) return null;
    return { mapping, labels: {}, newCode: null, operation: planDrop(input.column) };
  }
  const before = new Set(groupsOf(input.sourceCodes, input.current).map((g) => codeKey(g.code)));
  const after = new Set(groupsFrom(input.sourceCodes, fin).map((g) => codeKey(g.code)));
  const labels: Record<string, string> = {};
  const codes = [...new Map([...fin.values()].map((v) => [codeKey(v), v] as const)).values()].sort(sortCodes);
  for (const code of codes) {
    const k = codeKey(code);
    let l: string | undefined;
    if (newLabel !== null && codeKey(newLabel[0]) === k) l = newLabel[1];
    else if (after.has(k) || !before.has(k)) l = input.derivedLabels[k] ?? input.sourceLabels[k];
    else l = input.sourceLabels[k]; // 묶음이었다가 풀린 코드: 묶음 이름 대신 원래 라벨
    if (l) labels[k] = l;
  }
  const operation: ChangeOperation = input.exists
    ? {
        op: 'redefine_derived_column',
        params: { column: input.column, source: input.source, mapping, labels },
        reason: '',
      }
    : {
        op: 'recode_to_new_column',
        params: { source: input.source, new_name: input.column, mapping, labels },
        reason: '',
      };
  return { mapping, labels, newCode: newLabel === null ? null : newLabel[0], operation };
}

/** 하나만 남은 묶음(옮겨 간 코드 하나)은 풀어 원래 코드로. skip 의 코드는 건드리지 않는다. */
function dissolveSingles(sourceCodes: readonly Cell[], fin: Map<string, Cell>, skip: Set<string>): void {
  const members = new Map<string, Cell[]>();
  for (const c of sourceCodes) {
    if (skip.has(codeKey(c))) continue;
    const t = codeKey(fin.get(codeKey(c))!);
    members.set(t, [...(members.get(t) ?? []), c]);
  }
  for (const [t, srcs] of members) {
    if (srcs.length === 1 && codeKey(srcs[0]!) !== t) fin.set(codeKey(srcs[0]!), srcs[0]!);
  }
}

/** 고른 범주들을 한 묶음(새 이름)으로 합친 새 정의. 고른 범주가 이미 다른 묶음에 있었으면 그 묶음에서 뺀다. */
export function planMerge(input: PlanInput, picked: readonly Cell[], name: string): Plan | null {
  const fin = finals(input.sourceCodes, input.current);
  const pickedKeys = new Set(picked.map(codeKey));
  dissolveSingles(input.sourceCodes, fin, pickedKeys);
  const used = new Set<string>();
  for (const c of input.sourceCodes) {
    used.add(codeKey(c));
    if (!pickedKeys.has(codeKey(c))) used.add(codeKey(fin.get(codeKey(c))!));
  }
  let code = input.nextCode;
  while (used.has(String(code))) code += 1;
  for (const c of picked) fin.set(codeKey(c), code);
  return finish(input, fin, [code, name]);
}

/** 묶음 하나를 푼 새 정의 (묶음이 하나도 남지 않으면 병합 풀기 = 열 지우기). */
export function planUngroup(input: PlanInput, groupCode: Cell): Plan | null {
  const fin = finals(input.sourceCodes, input.current);
  for (const c of input.sourceCodes)
    if (codeKey(fin.get(codeKey(c))!) === codeKey(groupCode)) fin.set(codeKey(c), c);
  return finish(input, fin, null);
}

/** 병합 풀기: 새 열을 지운다. */
export function planDrop(column: string): ChangeOperation {
  return { op: 'drop_derived_column', params: { column }, reason: '' };
}
