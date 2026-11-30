// 문서(변수 매핑·측정 모형)·분석 실행·작업·결과 표·요인분석 제안 응답 타입.
// 바탕은 생성된 schema.d.ts 의 응답 스키마이고, `additionalProperties: true` 로만 적힌 안쪽 필드는
// 서버 응답 함수(server.app, planner.efa, planner.measurement, reporting.screens)에 맞춰 좁힌다.
import type { components } from './schema';
import type { Conforms, ThresholdKey } from './types-workspace';

type S = components['schemas'];

// ---- 변수 매핑 문서 (server.schemas.MappingDoc) ----
export const VARIABLE_TYPES = [
  'independent',
  'mediator',
  'moderator',
  'dependent',
  'control',
  'other',
] as const;
export type VariableType = (typeof VARIABLE_TYPES)[number];

export interface MappingItemDoc {
  name: string;
  reverse: boolean;
}

export interface MappingSubFactorDoc {
  name: string;
  label?: string | null;
  items: MappingItemDoc[];
}

export interface MappingVariableDoc {
  name: string;
  label?: string | null;
  type: VariableType;
  sub_factors: MappingSubFactorDoc[];
}

export interface MappingDoc {
  sample_snapshot_id: string;
  variables: MappingVariableDoc[];
}

export type StoredDoc<B> = S['Doc'] & { body: B };
export type DocPutResult<B> = S['DocPutResult'] & { body: B };

export interface DocVersionInfo {
  version: number;
  sha256: string;
  created_at: string;
}

// ---- 측정 모형 문서 (planner.measurement) ----
export type Thresholds = Record<ThresholdKey, number>;

export interface MeasurementScope {
  mode: 'pooled' | 'variable';
  variables: string[] | null;
}

export type MeasurementExtraction =
  { rule: 'eigen'; min_eigenvalue: number } | { rule: 'fixed'; n_factors: number };

export interface ItemCountSub {
  sub_factor: string;
  initial: number;
  final: number;
  excluded: string[];
}

export interface ItemCount {
  variable: string;
  type: VariableType | null;
  initial: number;
  final: number;
  sub_factors: ItemCountSub[];
}

export interface MeasurementDocIn {
  sample_snapshot_id: string;
  mapping_version: number;
  scope: MeasurementScope;
  extraction: MeasurementExtraction;
  thresholds: Partial<Thresholds>;
  excluded: { item: string; reason: string }[];
  efa_run_ids: string[];
  reliability_run_ids: string[];
}

export interface MeasurementDoc extends MeasurementDocIn {
  thresholds: Thresholds;
  /** 서버가 계산해 붙인 최초 → 최종 문항 수 */
  item_counts: ItemCount[];
}

// ---- 분석 실행·작업 ----
export interface AnalysisRequest {
  type: string;
  [key: string]: unknown;
}

export type AnalysisSubmit = S['AnalysisSubmit'];
export type SubmitResult = S['SubmitResult'];
export type JobStatus = 'queued' | 'running' | 'done' | 'failed' | 'cancelled';
export type Job = S['Job'] & { status: JobStatus };

// ---- 결과 표 (GET P/runs/{rid}/tables) ----
export interface VerificationMark {
  status?: 'verified' | 'partial' | 'unverified' | string;
  reason?: string | null;
  reasons?: (string | null)[];
  basis?: string;
  n_unverified_cells?: number;
  n_cells?: number;
}

export interface RenderedCell {
  text: string;
  /** 셀 주소 "<표>/<행>/<열>" (서버가 정한 출처; 이름표 칸은 null) */
  source: string | null;
  verification?: VerificationMark;
}

export interface RenderedTable {
  title: string;
  columns: string[];
  rows: RenderedCell[][];
  notes: string[];
  verification: VerificationMark;
  blocks: string[];
}

export interface Paragraph {
  text: string;
  italic: [number, number][];
}

export interface RunVerification {
  level?: string;
  status?: string;
  reason?: string | null;
  basis?: string;
}

export interface RunTables {
  run_id: string;
  analysis_type: string;
  result_status: string;
  tables: RenderedTable[];
  paragraphs: Paragraph[];
  verification: RunVerification | null;
  spss_layout: boolean;
}

// ---- 요인분석 문항 제거 제안 (planner.efa_suggestion) ----
export type EfaRule = 'low_communality' | 'low_loading' | 'cross_loading' | 'wrong_factor';

export interface EfaEvidence {
  address: string;
  factor?: string;
}

export interface EfaItemDiag {
  item: string;
  variable: string;
  designed: string;
  communality_cell: string;
  loading_cells: Record<string, string>;
  max_factor: string;
  max_factor_sub_factor: string | null;
  flags: Record<EfaRule, boolean>;
  /** 작은 계수 숨김 기준보다 작은 적재값의 요인 번호 (서버 판정) */
  hidden_loadings: string[];
}

export interface EfaWarning {
  code:
    | 'factor_count_differs'
    | 'items_grouped_with_other_construct'
    | 'ambiguous_factor'
    | 'cumulative_variance_low'
    | string;
  extracted?: number;
  designed?: number;
  designed_sub_factors?: string[];
  items?: ({ item: string; designed: string; factor: string; grouped_with: string | null } | string)[];
  factors?: string[];
}

export interface EfaSuggestion {
  run_id: string;
  mapping_version: number;
  status: string;
  n_factors: number;
  loading_table: string;
  designed_structure_differs: boolean;
  applied: boolean;
  thresholds: Thresholds;
  suggestion: {
    item: string;
    rule: EfaRule;
    priority: number;
    designed: string;
    variable: string;
    evidence: EfaEvidence[];
  } | null;
  items: EfaItemDiag[];
  warnings: EfaWarning[];
  cumulative_variance: { address: string; ok: boolean };
}

// ---- 생성 타입과의 일치 검사 (컴파일 때만) ----
export type ConformChecks = [
  Conforms<RenderedTable, S['RenderedTable']>,
  Conforms<RunTables, Pick<S['RunTables'], 'run_id' | 'analysis_type' | 'result_status' | 'spss_layout'>>,
  Conforms<
    EfaSuggestion,
    Pick<
      S['EfaSuggestion'],
      | 'run_id'
      | 'mapping_version'
      | 'status'
      | 'n_factors'
      | 'loading_table'
      | 'designed_structure_differs'
      | 'applied'
    >
  >,
];
