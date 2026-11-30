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

/** 열 변수의 종류 (T-41): X(이분형 예측변수), W·Z(조절), COV(통제), G(집단) */
export type MappingColumnType = 'X' | 'W' | 'Z' | 'COV' | 'G';
export const MAPPING_COLUMN_TYPES: readonly MappingColumnType[] = ['X', 'W', 'Z', 'COV', 'G'];

/** 서버가 표본에서 정한 열 변수 정보 (보낸 값은 무시하고 덮어씀) */
export interface ColumnDerived {
  codes: number[];
  n_codes: number;
  moderator_kind: 'dichotomous' | 'multicategorical' | 'continuous';
  reference_code: number | null;
}

/** 인구통계 열 변수 (자료 열 하나, 문항 없음; T-41 mapping.columns) */
export interface MappingColumnDoc {
  kind?: 'column';
  name: string;
  label?: string | null;
  type: MappingColumnType;
  derived?: ColumnDerived | null;
}

export interface MappingDoc {
  sample_snapshot_id: string;
  variables: MappingVariableDoc[];
  columns?: MappingColumnDoc[];
}

export type StoredDoc<B = unknown> = S['Doc'] & { body: B };
export type DocPutResult<B = unknown> = S['DocPutResult'] & { body: B };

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

export type ExtractionRule = { rule: 'eigen'; min_eigenvalue: number } | { rule: 'fixed'; n_factors: number };

/**
 * 추출 기준: 기본 규칙 + (T-41) 요인분석 블록마다 자기 규칙. 블록 id = 묶어서 범위는 변수 종류, 고른 변수는
 * "selected", 변수별은 변수 이름 (planner.measurement.efa_blocks). 서버는 저장할 때 모든 블록의 규칙을 채운다.
 */
export type MeasurementExtraction = ExtractionRule & { blocks?: Record<string, ExtractionRule> };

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

/** 확정 전 작업 상태 (T-41 doc 종류 measurement_draft; 분석·계획에는 쓰지 않음) */
export interface MeasurementDraft {
  sample_snapshot_id: string | null;
  mapping_version: number | null;
  scope: MeasurementScope | null;
  extraction: MeasurementExtraction | null;
  thresholds: Partial<Thresholds>;
  excluded: { item: string; reason: string }[];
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

// ---- 결과 표 (GET P/runs/{rid}/tables; 5·8·9단계가 함께 씀) ----
/** 생성 타입의 `& { [key: string]: unknown }` (추가 필드 허용) 을 떼어 이름 있는 필드만 남긴다. */
type KnownFields<T> = {
  [K in keyof T as string extends K ? never : number extends K ? never : K]: T[K];
};

/** 검증 표시 (결과·표·칸). status: verified / partial / unverified. */
export interface VerificationMark {
  status: string;
  level?: string;
  reason?: string | null;
  reasons?: (string | null)[];
  basis?: string | null;
  golden?: string[];
  n_unverified_cells?: number;
  n_cells?: number;
}

export interface RenderedCell {
  /** ?compare_to= 로 읽었을 때: 비교한 실행의 같은 칸과 서버가 렌더링한 글자가 다른지 (서버 문자열 비교) */
  changed?: boolean | null;
  /** 서버가 만든 표시 문자열 (그대로 보여 줌) */
  text: string;
  /** 결과 셀 주소 "표/행/열" (근거 연결용) 또는 null */
  source: string | null;
  verification?: VerificationMark;
}

export type RenderedTable = Omit<KnownFields<S['RenderedTable']>, 'rows' | 'verification'> & {
  rows: RenderedCell[][];
  verification: VerificationMark;
};

/** 실행 전체의 검증 표시 (5단계 이름) */
export type RunVerification = VerificationMark;

export interface EvidenceRef {
  address: string;
  /** [시작, 끝) 문자(코드 포인트) 위치 */
  span: [number, number];
  fmt?: string;
  source?: string | null;
}

export interface Paragraph {
  text: string;
  italic: [number, number][];
  evidence: EvidenceRef[];
  statements?: { span: [number, number]; role: string; verdict: Verdict }[];
}

export interface OutputBlock {
  block: string;
  tables: string[];
}

export type RunTables = Omit<
  KnownFields<S['RunTables']>,
  'tables' | 'paragraphs' | 'output_blocks' | 'verification' | 'result_tables'
> & {
  tables: RenderedTable[];
  paragraphs: Paragraph[];
  output_blocks: OutputBlock[];
  verification: VerificationMark | null;
  result_tables: { id: string; spss_table: string | null; verification: VerificationMark }[];
};

/** interpret.catalog.verdict_dict */
export interface Verdict {
  claim_id?: string;
  id?: string;
  kind?: string;
  status: string;
  auto_status: string;
  reason: string | null;
  evidence: string[];
  notes?: string[];
  override_reason?: string | null;
  decided_by?: string;
  decision: string;
  type: 'leaf' | 'hypothesis';
  criterion?: string | null;
  significant_rows?: string[];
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
