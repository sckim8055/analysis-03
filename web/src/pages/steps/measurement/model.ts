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
  MeasurementDraft,
  ExtractionRule,
  MeasurementExtraction,
  MeasurementScope,
  Thresholds,
  VariableType,
} from '../../../api/types-analysis';

export const EFA_TYPES: VariableType[] = ['independent', 'mediator', 'moderator', 'dependent', 'control'];
export const MIN_EFA_ITEMS = 3;
export const MIN_RELIABILITY_ITEMS = 2;
/** F7: 서버 범위 0~5 (GET /meta efa_eigenvalue 가 있으면 그것) */
export const EIGEN_RANGE = { min: 0, max: 5, step: 0.1, default: 1.0 };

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
  /** 고정 요인 수 (서버 블록 id → k). 없으면 설계한 하위요인 수 */
  fixedK: Record<string, number>;
  thresholds: Thresholds;
  excluded: Excluded[];
}

export interface EfaGroup {
  key: string;
  /** 서버 측정 모형 문서의 블록 id (planner.measurement.efa_blocks: 종류 / selected / 변수 이름) */
  blockId: string;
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
  blockId: string,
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
    blockId,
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
    return names.length === 0
      ? []
      : [groupOf(mapping, names, 'chosen', 'selected', names.join(', '), 'chosen', drop)];
  }
  if (s.scope === 'variable') {
    return eligible.map((v, i) =>
      groupOf(mapping, [v.name], `var${i + 1}`, v.name, v.name, 'variable', drop, v.type),
    );
  }
  const out: EfaGroup[] = [];
  for (const t of EFA_TYPES) {
    const names = eligible.filter((v) => v.type === t).map((v) => v.name);
    if (names.length > 0) out.push(groupOf(mapping, names, `type-${t}`, t, typeLabel(t), 'type', drop, t));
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
    factors: s.fixedK[g.blockId] ?? s.fixedK[ALL_GROUPS] ?? Math.max(1, Math.min(g.designed, g.items.length)),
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

/**
 * 측정 모형 문서의 추출 기준. 고유값 기준은 기본 규칙 하나 (서버가 모든 블록에 채움), 요인 수 고정은 블록마다
 * 자기 요인 수 (T-41 extraction.blocks; 기본 규칙은 가장 작은 k).
 */
export function extractionDoc(
  groups: readonly EfaGroup[],
  s: Pick<Settings, 'rule' | 'minEigen' | 'fixedK'>,
): MeasurementExtraction {
  if (s.rule === 'eigen') return { rule: 'eigen', min_eigenvalue: s.minEigen };
  const blocks: Record<string, ExtractionRule> = {};
  for (const g of groups) {
    blocks[g.blockId] = { rule: 'fixed', n_factors: (factorsFor(g, s) as { factors: number }).factors };
  }
  const ks = Object.values(blocks).map((b) => (b as { n_factors: number }).n_factors);
  return { rule: 'fixed', n_factors: ks.length > 0 ? Math.min(...ks) : 1, blocks };
}

/** 블록마다 실제로 쓰이는 규칙 (blocks 가 없으면 기본 규칙) — 확정한 문서와 지금 설정을 비교할 때. */
export function effectiveBlocks(
  ext: MeasurementExtraction,
  groups: readonly EfaGroup[],
): Record<string, ExtractionRule> {
  const base: ExtractionRule =
    ext.rule === 'eigen'
      ? { rule: 'eigen', min_eigenvalue: ext.min_eigenvalue }
      : { rule: 'fixed', n_factors: ext.n_factors };
  const out: Record<string, ExtractionRule> = {};
  for (const g of groups) out[g.blockId] = ext.blocks?.[g.blockId] ?? base;
  return out;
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
    fixedK:
      doc.extraction.rule === 'fixed'
        ? {
            [ALL_GROUPS]: doc.extraction.n_factors,
            ...Object.fromEntries(
              Object.entries(doc.extraction.blocks ?? {}).flatMap(([id, r]) =>
                r.rule === 'fixed' ? [[id, r.n_factors]] : [],
              ),
            ),
          }
        : {},
    thresholds: { ...fallback.thresholds, ...doc.thresholds },
    excluded: doc.excluded.map((e) => ({ item: e.item, reason: e.reason })),
  };
}

/** 분석 id (서버 규칙 ^[A-Za-z0-9_-]{1,32}$). */
export function analysisId(prefix: string, key: string): string {
  return `${prefix}-${key}`.replace(/[^A-Za-z0-9_-]/g, '_').slice(0, 32);
}

/** 화면 설정 → 확정 전 작업 상태 문서 (measurement_draft; 실행 id 없음). */
export function draftDoc(args: {
  sampleSnapshotId: string | null;
  mappingVersion: number;
  settings: Settings;
  defaultReason: string;
}): MeasurementDraft {
  const { settings: s } = args;
  return {
    sample_snapshot_id: args.sampleSnapshotId,
    mapping_version: args.mappingVersion,
    scope: scopeDoc(s),
    extraction:
      s.rule === 'eigen'
        ? { rule: 'eigen', min_eigenvalue: s.minEigen }
        : {
            rule: 'fixed',
            n_factors: Object.values(s.fixedK).length > 0 ? Math.min(...Object.values(s.fixedK)) : 1,
            blocks: Object.fromEntries(
              Object.entries(s.fixedK)
                .filter(([k]) => k !== ALL_GROUPS)
                .map(([k, n]) => [k, { rule: 'fixed' as const, n_factors: n }]),
            ),
          },
    thresholds: { ...s.thresholds },
    excluded: s.excluded.map((e) => ({
      item: e.item,
      reason: e.reason.trim() === '' ? args.defaultReason : e.reason.trim(),
    })),
  };
}

/** 작업 상태 문서 → 화면 설정 (없는 칸은 기본값). */
export function settingsFromDraft(d: MeasurementDraft, fallback: Settings): Settings {
  return settingsFromDoc(
    {
      sample_snapshot_id: d.sample_snapshot_id ?? '',
      mapping_version: d.mapping_version ?? 0,
      scope: d.scope ?? scopeDoc(fallback),
      extraction: d.extraction ?? { rule: 'eigen', min_eigenvalue: fallback.minEigen },
      thresholds: { ...fallback.thresholds, ...d.thresholds },
      excluded: d.excluded,
      efa_run_ids: [],
      reliability_run_ids: [],
      item_counts: [],
    },
    fallback,
  );
}
