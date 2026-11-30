// API 응답 모양 (packages/server/src/server/app.py 의 응답 함수에서 옮겨 적음).
// openapi.json 은 응답을 `additionalProperties: true` 객체로만 적으므로 응답 타입은 여기서 정한다.
// 요청 본문 타입은 생성된 schema.d.ts 에서 가져온다.
import type { components } from './schema';

export type ChangeOperation = components['schemas']['ChangeOperation'];
export type ChangeRequest = components['schemas']['ChangeRequest'];
export type ProjectCreate = components['schemas']['ProjectCreate'];
export type ProjectRename = components['schemas']['ProjectRename'];

/** 셀 값: 숫자(float), 문자열, 결측(null). */
export type Cell = number | string | null;

export type Role = 'item' | 'demographic' | 'other';

export interface Project {
  id: string;
  name: string;
  project_seed: string;
  created_at: string;
  updated_at: string;
}

export interface ProjectList {
  projects: Project[];
}

export interface DeleteResult {
  /** 표 이름 → 지운 행 수 */
  deleted: Record<string, number>;
}

export interface SnapshotInfo {
  id: string;
  step: number;
  parent_id: string | null;
  sha256: string;
  n_rows: number;
  n_cols: number;
  created_at: string;
}

export interface UploadInfo {
  id: string;
  kind: 'csv' | 'xlsx' | 'sav' | 'gsheet';
  original_name: string;
  sha256: string;
  size_bytes: number;
  created_at: string;
}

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

export interface UploadResult {
  upload: UploadInfo;
  snapshot: SnapshotInfo;
  snapshot_created: boolean;
  encoding: string | null;
  structure: Structure;
}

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
}

export interface SnapshotList {
  snapshots: SnapshotInfo[];
}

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

export interface ChangesResult {
  snapshot_id: string;
  snapshot: SnapshotInfo;
  snapshot_created: boolean;
  change_log_id: string;
  n_operations: number;
  issues: Issues;
  small_groups: SmallGroups;
}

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

export interface DocVersions {
  kind: DocKind;
  versions: { version: number; sha256: string; created_at: string }[];
}

export interface DocRecord {
  kind: DocKind;
  version: number;
  sha256: string;
  created_at: string;
  body: unknown;
}

export interface ApiErrorBody {
  error: { code: string; message: string; detail: unknown };
}
