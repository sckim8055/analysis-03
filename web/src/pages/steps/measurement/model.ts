// 5단계 요인분석·신뢰도: 매핑 문서에서 분석 요청(문항 목록)을 만드는 순수 함수.
// 통계는 계산하지 않는다 — 어느 문항을 어느 분석에 넣을지(이름 목록)만 정하고, 계산·판정은 서버가 한다.
// 묶는 규칙은 planner.standard_analyses 와 같다: 변수 종류별(독립·매개·조절·종속·통제; "기타" 제외),
// 문항이 3개 미만이면 요인분석을 하지 않음, 신뢰도는 변수마다(하위요인이 둘 이상이면 하위요인마다도),
// 문항이 2개 미만이면 신뢰도를 하지 않음. 제외한 문항은 요청에서 완전히 빠진다.
import type {
  AnalysisRequest,
  MappingDoc,
  MeasurementDoc,
  MeasurementDocIn,
  MeasurementExtraction,
  MeasurementScope,
  Thresholds,
  VariableType,
} from '../../../api/types-analysis';

export const EFA_TYPES: VariableType[] = ['independent', 'mediator', 'moderator', 'dependent', 'control'];
export const MIN_EFA_ITEMS = 3;
export const MIN_RELIABILITY_ITEMS = 2;
export const EIGEN_RANGE = { min: 0.5, max: 2.0, step: 0.1, default: 1.0 };

/** fixedK 의 모든 묶음 공통 값 키 (저장된 측정 모형을 불러올 때) */
export const ALL_GROUPS = '*';

/** 화면의 범위 선택: 종류별 묶음(기본) / 고른 변수 묶음 / 변수별 */
export type ScopeChoice = 'type' | 'chosen' | 'variable';

export interface Excluded {
  item: string;
  /** 사용자가 적은 사유 (비어 있으면 저장할 때 기본 사유를 쓴다) */
  reason: string;
}

export interface Settings {
  scope: ScopeChoice;
  chosen: string[];
  rule: 'eigen' | 'fixed';
  minEigen: number;
  /** 고정 요인 수 (묶음 key → k). 없으면 설계한 하위요인 수 */
  fixedK: Record<string, number>;
  thresholds: Thresholds;
  excluded: Excluded[];
}

export interface EfaGroup {
  key: string;
  /** 화면 이름 (종류 이름 또는 변수 이름들) */
  label: string;
  kind: 'type' | 'chosen' | 'variable';
  type?: VariableType;
  variables: string[];
  items: string[];
  reverse: string[];
  /** 설계한 하위요인 수 (남은 문항이 있는 하위요인) */
  designed: number;
  tooFew: boolean;
}

export interface ReliabilityScale {
  key: string;
  name: string;
  variable: string;
  items: string[];
  reverse: string[];
  tooFew: boolean;
}

function dropSet(excluded: readonly Excluded[]): Set<string> {
  return new Set(excluded.map((e) => e.item));
}

function groupOf(
  mapping: MappingDoc,
  names: string[],
  key: string,
  label: string,
  kind: EfaGroup['kind'],
  drop: Set<string>,
  type?: VariableType,
): EfaGroup {
  const vars = mapping.variables.filter((v) => names.includes(v.name));
  const items: string[] = [];
  const reverse: string[] = [];
  let designed = 0;
  for (const v of vars) {
    for (const sf of v.sub_factors) {
      const kept = sf.items.filter((i) => !drop.has(i.name));
      if (kept.length > 0) designed += 1;
      for (const i of kept) {
        items.push(i.name);
        if (i.reverse) reverse.push(i.name);
      }
    }
  }
  return {
    key,
    label,
    kind,
    type,
    variables: vars.map((v) => v.name),
    items,
    reverse,
    designed,
    tooFew: items.length < MIN_EFA_ITEMS,
  };
}

/** 요인분석 묶음 (범위 선택에 따라). typeLabel 은 종류 이름 문구. */
export function efaGroups(
  mapping: MappingDoc,
  s: Pick<Settings, 'scope' | 'chosen' | 'excluded'>,
  typeLabel: (t: VariableType) => string,
): EfaGroup[] {
  const drop = dropSet(s.excluded);
  const eligible = mapping.variables.filter((v) => EFA_TYPES.includes(v.type));
  if (s.scope === 'chosen') {
    const names = eligible.filter((v) => s.chosen.includes(v.name)).map((v) => v.name);
    return names.length === 0 ? [] : [groupOf(mapping, names, 'chosen', names.join(', '), 'chosen', drop)];
  }
  if (s.scope === 'variable') {
    return eligible.map((v, i) =>
      groupOf(mapping, [v.name], `var${i + 1}`, v.name, 'variable', drop, v.type),
    );
  }
  const out: EfaGroup[] = [];
  for (const t of EFA_TYPES) {
    const names = eligible.filter((v) => v.type === t).map((v) => v.name);
    if (names.length > 0) out.push(groupOf(mapping, names, `type-${t}`, typeLabel(t), 'type', drop, t));
  }
  return out;
}

/** 묶음의 요인 추출 요청 값 (고정이면 묶음별 k, 없으면 설계한 하위요인 수). */
export function factorsFor(
  g: EfaGroup,
  s: Pick<Settings, 'rule' | 'minEigen' | 'fixedK'>,
): { mineigen: number } | { factors: number } {
  if (s.rule === 'eigen') return { mineigen: s.minEigen };
  return {
    factors: s.fixedK[g.key] ?? s.fixedK[ALL_GROUPS] ?? Math.max(1, Math.min(g.designed, g.items.length)),
  };
}

export function efaRequest(g: EfaGroup, s: Pick<Settings, 'rule' | 'minEigen' | 'fixedK'>): AnalysisRequest {
  return { type: 'factor', items: [...g.items], reverse: [...g.reverse], ...factorsFor(g, s) };
}

export function reliabilityScales(mapping: MappingDoc, excluded: readonly Excluded[]): ReliabilityScale[] {
  const drop = dropSet(excluded);
  const out: ReliabilityScale[] = [];
  const add = (name: string, variable: string, its: { name: string; reverse: boolean }[]) => {
    const kept = its.filter((i) => !drop.has(i.name));
    out.push({
      key: `rel${out.length + 1}`,
      name,
      variable,
      items: kept.map((i) => i.name),
      reverse: kept.filter((i) => i.reverse).map((i) => i.name),
      tooFew: kept.length < MIN_RELIABILITY_ITEMS,
    });
  };
  for (const v of mapping.variables) {
    if (v.sub_factors.length > 1) for (const sf of v.sub_factors) add(sf.name, v.name, sf.items);
    add(
      v.name,
      v.name,
      v.sub_factors.flatMap((sf) => sf.items),
    );
  }
  return out;
}

export function reliabilityRequest(r: ReliabilityScale): AnalysisRequest {
  return { type: 'reliability', items: [...r.items], reverse: [...r.reverse], scale_name: r.name };
}

/** Harman 단일요인 검정: 쓰는 문항 전부 (제외 문항 뺌). */
export function harmanRequest(mapping: MappingDoc, excluded: readonly Excluded[]): AnalysisRequest {
  const drop = dropSet(excluded);
  const all = mapping.variables
    .flatMap((v) => v.sub_factors.flatMap((sf) => sf.items))
    .filter((i) => !drop.has(i.name));
  return {
    type: 'harman',
    items: all.map((i) => i.name),
    reverse: all.filter((i) => i.reverse).map((i) => i.name),
  };
}

export function mappingItems(mapping: MappingDoc): string[] {
  return mapping.variables.flatMap((v) => v.sub_factors.flatMap((sf) => sf.items.map((i) => i.name)));
}

export function scopeDoc(s: Pick<Settings, 'scope' | 'chosen'>): MeasurementScope {
  if (s.scope === 'variable') return { mode: 'variable', variables: null };
  if (s.scope === 'chosen') return { mode: 'pooled', variables: [...s.chosen] };
  return { mode: 'pooled', variables: null };
}

export type ExtractionDoc = { ok: true; extraction: MeasurementExtraction } | { ok: false; ks: number[] };

/**
 * 측정 모형 문서의 추출 기준. 문서는 요인 수를 하나만 적을 수 있으므로, 고정 요인 수가 묶음마다 다르면
 * 문서로 만들 수 없다 (ok: false; 화면은 확정을 막고 이유를 보여 준다).
 */
export function extractionDoc(
  groups: readonly EfaGroup[],
  s: Pick<Settings, 'rule' | 'minEigen' | 'fixedK'>,
): ExtractionDoc {
  if (s.rule === 'eigen') return { ok: true, extraction: { rule: 'eigen', min_eigenvalue: s.minEigen } };
  const ks = [
    ...new Set(groups.filter((g) => !g.tooFew).map((g) => (factorsFor(g, s) as { factors: number }).factors)),
  ];
  if (ks.length !== 1) return { ok: false, ks };
  return { ok: true, extraction: { rule: 'fixed', n_factors: ks[0]! } };
}

export function measurementBody(args: {
  sampleSnapshotId: string;
  mappingVersion: number;
  settings: Settings;
  extraction: MeasurementExtraction;
  efaRunIds: string[];
  reliabilityRunIds: string[];
  defaultReason: string;
}): MeasurementDocIn {
  const { settings: s } = args;
  return {
    sample_snapshot_id: args.sampleSnapshotId,
    mapping_version: args.mappingVersion,
    scope: scopeDoc(s),
    extraction: args.extraction,
    thresholds: { ...s.thresholds },
    excluded: s.excluded.map((e) => ({
      item: e.item,
      reason: e.reason.trim() === '' ? args.defaultReason : e.reason.trim(),
    })),
    efa_run_ids: [...args.efaRunIds],
    reliability_run_ids: [...args.reliabilityRunIds],
  };
}

/** 저장된 측정 모형 → 화면 설정 (같은 mapping 버전일 때만 쓰임). */
export function settingsFromDoc(doc: MeasurementDoc, fallback: Settings): Settings {
  const scope: ScopeChoice =
    doc.scope.mode === 'variable' ? 'variable' : doc.scope.variables ? 'chosen' : 'type';
  return {
    ...fallback,
    scope,
    chosen: doc.scope.variables ?? [],
    rule: doc.extraction.rule,
    minEigen: doc.extraction.rule === 'eigen' ? doc.extraction.min_eigenvalue : fallback.minEigen,
    fixedK: doc.extraction.rule === 'fixed' ? { [ALL_GROUPS]: doc.extraction.n_factors } : {},
    thresholds: { ...fallback.thresholds, ...doc.thresholds },
    excluded: doc.excluded.map((e) => ({ item: e.item, reason: e.reason })),
  };
}

/** 분석 id (서버 규칙 ^[A-Za-z0-9_-]{1,32}$). */
export function analysisId(prefix: string, key: string): string {
  return `${prefix}-${key}`.replace(/[^A-Za-z0-9_-]/g, '_').slice(0, 32);
}
