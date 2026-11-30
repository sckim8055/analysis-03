// 1~3단계 API 응답 모양. 바탕은 생성된 schema.d.ts 이고 (T-41·T-43 부터 대부분의 응답 모양이 적혀 있음),
// 생성 타입이 `{[key]: unknown}` 으로만 적은 안쪽(코드북, 점검 결과, 행, 변경 기록 등)만 서버 응답 함수
// (server.app, dataprep)에 맞춰 여기서 좁힌다.
import type { components } from './schema';

type KnownFields<T> = {
  [K in keyof T as string extends K ? never : number extends K ? never : K]: T[K];
};

export type ChangeOperation = components['schemas']['ChangeOperation'];
export type ChangeRequest = components['schemas']['ChangeRequest'];
export type ProjectCreate = components['schemas']['ProjectCreate'];
export type ProjectRename = components['schemas']['ProjectRename'];

/** 셀 값: 숫자(float), 문자열, 결측(null). */
export type Cell = number | string | null;

export type Role = 'item' | 'demographic' | 'other';

export type Project = KnownFields<components['schemas']['Project']>;
export type ProjectList = KnownFields<components['schemas']['ProjectList']>;
/** deleted: 표 이름 → 지운 행 수 */
export type DeleteResult = KnownFields<components['schemas']['ProjectDeleted']>;
export type SnapshotInfo = KnownFields<components['schemas']['SnapshotInfo']>;

export interface SuggestedRole {
  role: Role;
  scale_min: number | null;
  scale_max: number | null;
  rule: string;
}

export interface ColumnMeta {
  label: string | null;
  value_labels: Record<string, string>;
  role: Role;
  scale_min: number | null;
  scale_max: number | null;
  reverse: boolean;
}

export type Codebook = Record<string, ColumnMeta>;

export interface CellRef {
  row_id: number;
  column: string;
}

export interface Issues {
  out_of_range: (CellRef & { value: number; scale_min: number; scale_max: number })[];
  non_numeric: (CellRef & { value: string })[];
  missing: CellRef[];
  straight_lining: number[];
  duplicates: number[][];
  /** r 은 정밀 값, r_text 는 서버의 표시 문자열 (화면은 r_text 만 보여 줌) */
  reverse_candidates: { item: string; r: number; r_text: string; n: number; already_reverse: boolean }[];
  notes: string[];
}

export interface SmallGroup {
  value: Cell;
  count: number;
  label: string | null;
}

export type SmallGroups = Record<string, SmallGroup[]>;

export interface Structure {
  columns: string[];
  n_rows: number;
  suggested_roles: Record<string, SuggestedRole>;
  issues: Issues;
  small_groups: SmallGroups;
  codebook: Codebook;
}

/**
 * 읽기가 끝난 업로드 (POST P/uploads 의 201 본문, 생성 타입 UploadIngest). 생성 타입이 `{[key]: unknown}` 으로만
 * 적은 structure 만 좁힌다.
 */
export type UploadResult = Omit<KnownFields<components['schemas']['UploadIngest']>, 'structure'> & {
  structure: Structure;
};

export interface ChangeEntry {
  seq: number;
  op: string;
  operator: string;
  reason: string;
  params: Record<string, unknown>;
}

export interface SnapshotDetail {
  snapshot: SnapshotInfo;
  base_snapshot_id: string;
  hash: string;
  base_hash: string;
  columns: string[];
  codebook: Codebook;
  excluded: { row_id: number; reason: string }[];
  changes: ChangeEntry[];
  /** 이 스냅숏의 서버 점검 결과 (T-40) */
  issues: Issues;
  small_groups: SmallGroups;
  small_group_threshold: number;
  /** F7: 범주 병합 등으로 만든 열과 원래 열 (서버가 변경 기록에서 찾음) */
  derived_columns: { column: string; source: string; seq: number }[];
  /** F8: 파생 열의 지금 정의 (다시 정의·병합 풀기·되돌리기 반영). F8 이전에 기록한 응답에는 없다. */
  derived_definitions?: DerivedDefinition[];
}

/** F8: 파생 열(병합 _r)의 지금 정의. mapping = [원래 값, 새 값] (목록에 없는 값은 그대로), definition = 몇 번째 정의 */
export interface DerivedDefinition {
  column: string;
  source: string;
  seq: number;
  mapping: [Cell, Cell][];
  definition: number;
}

/** F8: POST …/changes/impact (dry-run) 의 응답 — 적용하면 무엇이 "재실행 필요"가 되는지 */
export type ChangeImpact = KnownFields<components['schemas']['ChangeImpact']>;
export type ImpactUsage = KnownFields<components['schemas']['ImpactUsage']>;

export type SnapshotList = KnownFields<components['schemas']['SnapshotList']>;

export interface RowRecord {
  row_id: number;
  /** 제외 사유 (제외되지 않았으면 null) */
  excluded: string | null;
  values: Cell[];
}

export interface RowsPage {
  total: number;
  offset: number;
  limit: number;
  columns: string[];
  rows: RowRecord[];
}

/** 생성 타입 ChangesResult (issues·small_groups 만 좁힘) */
export type ChangesResult = Omit<
  KnownFields<components['schemas']['ChangesResult']>,
  'issues' | 'small_groups'
> & {
  issues: Issues;
  small_groups: SmallGroups;
};

export interface Refusal {
  problem: 'missing' | 'non_numeric' | 'out_of_range' | 'item_without_scale' | 'empty_sample' | string;
  column: string | null;
  row_id: number | null;
  value: Cell;
}

export type ConfirmResult =
  | { confirmed: false; snapshot_id: string; refusals: Refusal[] }
  | {
      confirmed: true;
      snapshot_id: string;
      sample_hash: string;
      n: number;
      snapshot_hash: string;
      columns: string[];
    };

export type DocKind =
  'mapping' | 'model' | 'hypotheses' | 'settings' | 'measurement' | 'verdicts' | 'measurement_draft';
