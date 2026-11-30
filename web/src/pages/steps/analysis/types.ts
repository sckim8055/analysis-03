// 8·9단계 응답 타입. 겉 모양은 생성된 schema.d.ts 의 타입을 그대로 쓰고, 생성 타입이 `unknown` 객체로만
// 적는 안쪽 모양(표 칸, 문단, 판정 등)은 서버 코드(server.app, reporting.screens, interpret.catalog,
// planner.evaluate)에서 옮겨 적어 좁힌다. 통계 수는 언제나 서버 문자열(text)로만 다룬다.
import type { components } from '../../../api/schema';

type S = components['schemas'];

/** 생성 타입의 `& { [key: string]: unknown }` (추가 필드 허용) 을 떼어 이름 있는 필드만 남긴다. */
type Known<T> = {
  [K in keyof T as string extends K ? never : number extends K ? never : K]: T[K];
};

export type PlanSettingsBody = S['PlanSettingsBody'];
export type PlanRunRequest = S['PlanRunRequest'];
export type PlanRunResult = S['PlanRunResult'];
export type OverrideRequest = S['OverrideRequest'];
export type ReportRequest = S['ReportRequest'];
export type ReportSection = NonNullable<ReportRequest['sections']>[number];
export type Meta = S['Meta'];
export type Job = S['Job'];
export type DocPutResult = S['DocPutResult'];
export type Doc = S['Doc'];
export type CategoryList = S['CategoryList'];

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
  /** 서버가 만든 표시 문자열 (그대로 보여 줌) */
  text: string;
  /** 결과 셀 주소 "표/행/열" (근거 연결용) 또는 null */
  source: string | null;
  verification?: VerificationMark;
}

export type RenderedTable = Omit<Known<S['RenderedTable']>, 'rows' | 'verification'> & {
  rows: RenderedCell[][];
  verification: VerificationMark;
};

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
  Known<S['RunTables']>,
  'tables' | 'paragraphs' | 'output_blocks' | 'verification' | 'result_tables'
> & {
  tables: RenderedTable[];
  paragraphs: Paragraph[];
  output_blocks: OutputBlock[];
  verification: VerificationMark | null;
  result_tables: { id: string; spss_table: string | null; verification: VerificationMark }[];
};

export interface AnalysisGroup {
  variable: string;
  value: number;
}

/** 계획의 분석 하나 (planner.Plan.analyses) */
export interface PlanAnalysis {
  id: string;
  base?: string | null;
  section: 'standard' | 'hypotheses' | string;
  purpose: string;
  group: AnalysisGroup | null;
  request: Record<string, unknown> & { type: string; model?: number };
  request_hash: string;
  separately_estimated?: boolean;
  used_by?: string[];
}

export interface PlanIssue {
  code: string;
  level: 'error' | 'warning' | 'info' | string;
  detail: Record<string, unknown>;
}

export interface PlanBody {
  format: string;
  hash: string;
  settings: Record<string, unknown>;
  analyses: PlanAnalysis[];
  links: Record<string, unknown>[];
  issues: PlanIssue[];
  sources: Record<string, unknown>;
}

export type PlanDoc = Omit<Known<S['Doc']>, 'body'> & { body: PlanBody };

export interface PlanJob {
  id: string;
  status: string;
  progress: number;
  total: number | null;
}

export type PlanStatusItem = Omit<Known<S['PlanStatusItem']>, 'group' | 'job'> & {
  group: AnalysisGroup | null;
  job: PlanJob | null;
};

export type PlanStatus = Omit<Known<S['PlanStatus']>, 'analyses'> & { analyses: PlanStatusItem[] };

export type RunMeta = Omit<Known<S['RunMeta']>, 'request'> & {
  request: {
    analysis?: { id: string; request: Record<string, unknown>; group: AnalysisGroup | null };
    mapping_version?: number | null;
    measurement_version?: number | null;
    sample_snapshot_id?: string;
  };
};

export type RunDetail = Omit<Known<S['RunDetail']>, 'run'> & { run: RunMeta };

export interface SpssLayoutCell {
  address: string;
  /** 결과 JSON 의 정확한 값 (전체 정밀도; 화면은 반올림하지 않고 그대로 글자로 바꿈) */
  value: number | string | null;
}

export interface SpssLayout {
  title: string;
  sheet_name: string;
  label_headers: string[];
  column_headers: string[][];
  header_depth: number;
  rows: { labels: string[]; cells: SpssLayoutCell[] }[];
  correspondence: {
    table: string;
    table_row: number;
    row_label: string;
    column: string;
    text: string;
    source: string;
    layout_row: number | null;
    layout_column: number | null;
    layout_cell: string;
  }[];
}

export type SpssLayoutResponse = Omit<Known<S['SpssLayoutResponse']>, 'layouts'> & { layouts: SpssLayout[] };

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

export interface HypothesisResultChild {
  id: string;
  text: string | null;
  method: string | null;
  verdict: Verdict;
  run_id: string | null;
  analysis_id: string | null;
  separately_estimated: boolean;
  criterion: string | null;
}

export interface HypothesisResult {
  id: string;
  kind: string;
  text: string | null;
  method: string | null;
  multi_index_rule: string;
  verdict: Verdict;
  run_id: string | null;
  analysis_id: string | null;
  separately_estimated: boolean;
  criterion: string | null;
  decision: Record<string, unknown> | null;
  children: HypothesisResultChild[];
  paragraph: Paragraph;
  groups: {
    value: number;
    verdict: Verdict;
    run_id: string | null;
    analysis_id: string | null;
    children: HypothesisResultChild[];
    paragraph: Paragraph;
  }[];
}

export type Evaluation = Omit<Known<S['Evaluation']>, 'results'> & { results: HypothesisResult[] };

export interface SettingsBody {
  display: { p_mode: 'A' | 'B' | 'C'; decimals: Record<string, number>; star_target: 'statistic' | 'beta' };
  alpha: number;
}

export type ServerWorkspace = Omit<Known<S['Workspace']>, 'confirmed_sample'> & {
  confirmed_sample: { snapshot_id: string; sample_hash: string; n: number; confirmed_at: string } | null;
};

export interface CategoryVariable {
  column: string;
  n: number;
  missing: number;
  threshold: number;
  categories: {
    value: number | string;
    count: number;
    numeric: boolean;
    label: string | null;
    small: boolean;
  }[];
}
