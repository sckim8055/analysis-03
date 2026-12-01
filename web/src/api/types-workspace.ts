// 작업 상태·메타·업로드 목록·프로파일·범주 응답 타입.
// 바탕은 생성된 schema.d.ts (packages/server/openapi.json) 의 응답 스키마이다. 스키마가
// `additionalProperties: true` 객체로만 적은 안쪽 필드는 서버 응답 함수(server.app)에 맞춰 좁히고,
// 좁힌 타입이 생성된 타입에 들어맞는지 맨 아래 Conforms 검사로 컴파일 때 확인한다.
import type { components } from './schema';
import type { Cell, Structure } from './types';

type S = components['schemas'];
/** 생성 타입에서 `[key: string]: unknown` (additionalProperties) 를 걷어낸 알려진 필드만. */
type Known<T> = T extends readonly (infer U)[]
  ? Known<U>[]
  : T extends object
    ? { [K in keyof T as string extends K ? never : K]: Known<T[K]> }
    : T;
/** 좁힌 타입 A 가 생성된 타입 B 의 알려진 필드에 대입 가능해야 한다 (아니면 컴파일 오류). */
export type Conforms<A extends Known<B>, B> = A;

export interface Range {
  default: number;
  min: number;
  max: number;
}

export type ThresholdKey = 'communality' | 'loading' | 'cross_loading' | 'cumulative_variance' | 'hide_below';

export type Meta = S['Meta'] & {
  small_group_threshold: Range;
  efa_thresholds: Record<ThresholdKey, Range>;
  /** F7: 고유값 기준 범위 */
  efa_eigenvalue: Range;
};

/** 서버가 정하는 단계 상태 (GET P/workspace). label 은 서버 문구 ("재실행 필요"). */
export type ServerStepState = S['StepState'] & { state: 'not_started' | 'done' | 'stale' };

export interface ConfirmedSampleInfo {
  snapshot_id: string;
  sample_hash: string;
  n: number;
  confirmed_at: string;
}

export interface WorkspaceDocRef {
  version: number;
  sha256: string;
}

export interface WorkspaceMark {
  done: boolean;
  snapshot_id?: string | null;
  at?: string;
}

export interface Workspace {
  version: number | null;
  current_snapshot_id: string | null;
  upload_id: string | null;
  measurement_effective: boolean;
  plan_version: number | null;
  confirmed_sample: ConfirmedSampleInfo | null;
  steps: ServerStepState[];
  marks: Record<string, WorkspaceMark>;
  docs: {
    mapping: WorkspaceDocRef | null;
    model: WorkspaceDocRef | null;
    hypotheses: WorkspaceDocRef | null;
    measurement: WorkspaceDocRef | null;
  };
}

export type WorkspacePut = S['WorkspacePut'];

export type UploadListItem = S['UploadListItem'];
export interface UploadList {
  uploads: UploadListItem[];
}
/** 업로드 읽기 상태 (T-43: 워커의 작업 ingest). missing = 읽기 작업도 예전 기록도 없음. */
export type UploadStatus = 'queued' | 'running' | 'done' | 'failed' | 'cancelled' | 'missing';
/** POST P/uploads 의 202 (읽기가 아직 끝나지 않음; status_url 을 GET 으로 확인) */
export type UploadAccepted = S['UploadAccepted'];
type Fields<T> = { [K in keyof T as string extends K ? never : K]: T[K] };
/**
 * GET P/uploads/{id}: 읽기 상태. done 이면 snapshot·structure 가 있고, failed·cancelled 이면 error.
 * 생성 타입이 `{[key]: unknown}` 으로만 적은 structure 만 좁힌다.
 */
export type UploadDetail = Omit<Fields<S['UploadDetail']>, 'structure'> & { structure: Structure | null };

export interface FrequencyRow {
  value: Cell;
  count: number;
  numeric: boolean;
  label: string | null;
  /** 척도 밖 값인지 (서버 점검) */
  out_of_range: boolean;
}

export interface ColumnProfile {
  column: string;
  role: string;
  n: number;
  missing: number;
  numeric_count: number;
  text_count: number;
  has_text: boolean;
  label: string | null;
  scale_min: number | null;
  scale_max: number | null;
  reverse: boolean;
  min: number | null;
  max: number | null;
  /** T-55: 많은 순 상위 50개 (truncated 이면 일부) */
  frequencies: FrequencyRow[];
  /** T-55: 앞 50개 (전체 수는 out_of_range_count) */
  out_of_range: { row_id: number; value: Cell }[];
  /** T-55: 서로 다른 값 수 (서버) */
  distinct: number;
  /** T-55: frequencies 가 상위 50개만인지 */
  truncated: boolean;
  /** T-55: 척도 밖 셀 전체 수 */
  out_of_range_count: number;
  /** F7: 역문항 계산 미리보기 (원값 → 분석 때 값; 서버 문자열). 정수 척도 문항만, 아니면 null */
  reverse_preview: { from: string; to: string }[] | null;
}

export interface ProfilePage {
  snapshot_id: string;
  total_columns: number;
  offset: number;
  profiles: ColumnProfile[];
}

export interface Category {
  value: Cell;
  count: number;
  numeric: boolean;
  label: string | null;
  /** 빈도가 기준 미만 (서버 판정) */
  small: boolean;
}

export interface CategoryVariable {
  column: string;
  threshold: number;
  n: number;
  missing: number;
  categories: Category[];
  /** F7: 범주 병합에 쓸 다음 빈 숫자 코드 (서버) */
  next_code: number;
}

export interface CategoryList {
  snapshot_id: string;
  threshold: number;
  variables: CategoryVariable[];
}

export interface CodeSuggestion {
  snapshot_id: string;
  column: string;
  /** 제안 순서의 근거 (natural, first_appearance 등) */
  basis: string;
  suggestion: { value: Cell; count: number; code: number }[];
  numeric_values: number;
  applied: boolean;
}

// ---- 생성 타입과의 일치 검사 (컴파일 때만) ----
export type ConformChecks = [
  Conforms<Workspace, S['Workspace']>,
  Conforms<UploadList, S['UploadList']>,
  Conforms<ProfilePage, S['ProfilePage']>,
  Conforms<CategoryList, S['CategoryList']>,
  Conforms<CodeSuggestion, S['CodeSuggestion']>,
];
