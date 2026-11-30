// 8·9단계 응답 타입. 겉 모양은 생성된 schema.d.ts 의 타입을 그대로 쓰고, 생성 타입이 `unknown` 객체로만
// 적는 안쪽 모양(표 칸, 문단, 판정 등)은 서버 코드(server.app, reporting.screens, interpret.catalog,
// planner.evaluate)에서 옮겨 적어 좁힌다. 통계 수는 언제나 서버 문자열(text)로만 다룬다.
import type { components } from './schema';
import type { Paragraph, Verdict } from './types-analysis';
import type { HypothesisKind } from './types-model';

// 결과 표·문단·판정 타입은 5단계와 함께 쓰므로 types-analysis 에 있다 (8·9단계 화면은 여기서 함께 가져감).
export type {
  EvidenceRef,
  OutputBlock,
  Paragraph,
  RenderedCell,
  RenderedTable,
  RunTables,
  Verdict,
  VerificationMark,
} from './types-analysis';

type S = components['schemas'];

/** 생성 타입의 `& { [key: string]: unknown }` (추가 필드 허용) 을 떼어 이름 있는 필드만 남긴다. */
type Known<T> = {
  [K in keyof T as string extends K ? never : number extends K ? never : K]: T[K];
};

export type PlanSettingsBody = S['PlanSettingsBody'];
export type PlanRequest = S['PlanRequest'];
export type PlanRunRequest = S['PlanRunRequest'];
export type PlanRunResult = S['PlanRunResult'];
/** 같은 분석 id 의 끝난 실행 기록 (GET P/plan/runs?analysis_id=) */
export type PlanRunHistory = S['PlanRunHistory'];
/** 비교 집단 표 배치 (GET P/plan/analyses/{id}/tables?layout=) */
export type GroupTables = S['GroupTables'];
export type GroupArrangement = S['GroupArrangement'];
export type OverrideRequest = S['OverrideRequest'];
export type ReportRequest = S['ReportRequest'];
export type ReportSection = NonNullable<ReportRequest['sections']>[number];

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
  level: 'error' | 'warning' | 'info';
  detail: Record<string, unknown>;
}

/** 가설 ↔ 분석 연결 (planner.Plan.links) */
export interface PlanLink {
  hypothesis: string;
  parent: string | null;
  kind: HypothesisKind;
  analysis: string | null;
  criterion: string | null;
  multi_index_rule: string;
  separately_estimated: boolean;
  method: string | null;
  model: number | null;
  decision: Record<string, unknown> | null;
}

export interface PlanBody {
  format: string;
  hash: string;
  settings: Record<string, unknown>;
  analyses: PlanAnalysis[];
  links: PlanLink[];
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

/** SPSS 배치 칸 (생성 타입: address, value = 전체 정밀도, text = 서버 표시 문자열, decimals) */
export type SpssLayoutCell = Known<S['SpssLayoutCell']>;

export type SpssLayout = Omit<Known<S['SpssLayout']>, 'correspondence' | 'rows'> & {
  rows: { labels: string[]; cells: (SpssLayoutCell | null)[] }[];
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
};

export type SpssLayoutResponse = Omit<Known<S['SpssLayoutResponse']>, 'layouts'> & { layouts: SpssLayout[] };

export interface HypothesisResultChild {
  id: string;
  /** 서버 표시 번호 (T-41) */
  display_number?: string | null;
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
  /** 서버 표시 번호 (T-41) */
  display_number?: string | null;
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

/** 프로젝트 설정 문서 (server.schemas.SettingsDoc; 기본값은 GET /meta settings_defaults) */
export interface SettingsBody {
  display: { p_mode: 'A' | 'B' | 'C'; decimals: Record<string, number>; star_target: 'statistic' | 'beta' };
  alpha: number;
  small_group_threshold: number;
  efa_thresholds: Record<
    'communality' | 'loading' | 'cross_loading' | 'cumulative_variance' | 'hide_below',
    number
  >;
  harman_threshold: number;
  report: { font_name: string; font_size: number };
  boot: number;
  conf: number;
}
