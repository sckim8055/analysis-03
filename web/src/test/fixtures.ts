// 실제 로컬 서버에서 합성 자료(golden/synthetic/s1/syn_a.sav)로 기록한 응답 (scripts/record-fixtures.mjs).
import type {
  ChangesResult,
  ConfirmResult,
  DeleteResult,
  Project,
  ProjectList,
  RowsPage,
  SnapshotDetail,
  SnapshotList,
  UploadResult,
} from '../api/types';
import type { components } from '../api/schema';
import changesCleansing from './fixtures/changes_cleansing.json';
import changesFixed from './fixtures/changes_fixed.json';
import changesMerged from './fixtures/changes_merged.json';
import changesRoles from './fixtures/changes_roles.json';
import confirmOk from './fixtures/confirm_ok.json';
import confirmRefused from './fixtures/confirm_refused.json';
import docMappingMissing from './fixtures/doc_mapping_missing.json';
import docVersionsMapping from './fixtures/doc_versions_mapping.json';
import errorNotFound from './fixtures/error_not_found.json';
import errorReasonRequired from './fixtures/error_reason_required.json';
import errorUnauthorized from './fixtures/error_unauthorized.json';
import health from './fixtures/health.json';
import projectCreate from './fixtures/project_create.json';
import projectDelete from './fixtures/project_delete.json';
import projectRename from './fixtures/project_rename.json';
import projectsList from './fixtures/projects_list.json';
import rowsCleansing from './fixtures/rows_cleansing.json';
import rowsMerged from './fixtures/rows_merged.json';
import rowsRoles from './fixtures/rows_roles.json';
import snapshotCleansing from './fixtures/snapshot_cleansing.json';
import snapshotMerged from './fixtures/snapshot_merged.json';
import snapshotRaw from './fixtures/snapshot_raw.json';
import snapshotRoles from './fixtures/snapshot_roles.json';
import snapshotsList from './fixtures/snapshots_list.json';
import upload from './fixtures/upload.json';

export interface Recorded<T> {
  status: number;
  body: T;
}

type ErrorBody = { error: { code: string; message: string; detail: unknown } };

const r = <T>(x: unknown) => x as Recorded<T>;

export const fx = {
  health: r<{ status: string; version: string }>(health),
  errorUnauthorized: r<ErrorBody>(errorUnauthorized),
  errorNotFound: r<ErrorBody>(errorNotFound),
  errorReasonRequired: r<ErrorBody>(errorReasonRequired),
  projectCreate: r<Project>(projectCreate),
  projectRename: r<Project>(projectRename),
  projectDelete: r<DeleteResult>(projectDelete),
  projectsList: r<ProjectList>(projectsList),
  upload: r<UploadResult>(upload),
  snapshotRaw: r<SnapshotDetail>(snapshotRaw),
  snapshotRoles: r<SnapshotDetail>(snapshotRoles),
  snapshotCleansing: r<SnapshotDetail>(snapshotCleansing),
  snapshotMerged: r<SnapshotDetail>(snapshotMerged),
  snapshotsList: r<SnapshotList>(snapshotsList),
  rowsRoles: r<RowsPage>(rowsRoles),
  rowsCleansing: r<RowsPage>(rowsCleansing),
  rowsMerged: r<RowsPage>(rowsMerged),
  changesRoles: r<ChangesResult>(changesRoles),
  changesCleansing: r<ChangesResult>(changesCleansing),
  changesFixed: r<ChangesResult>(changesFixed),
  changesMerged: r<ChangesResult>(changesMerged),
  confirmRefused: r<ConfirmResult>(confirmRefused),
  confirmOk: r<ConfirmResult>(confirmOk),
  docVersionsMapping: r<components['schemas']['DocVersions']>(docVersionsMapping),
  docMappingMissing: r<ErrorBody>(docMappingMissing),
};

/** 기록한 프로젝트 (업로드·스냅숏이 이 프로젝트 것) */
export const PROJECT = fx.projectCreate.body;
export const IDS = {
  project: PROJECT.id,
  raw: fx.snapshotRaw.body.snapshot.id,
  roles: fx.snapshotRoles.body.snapshot.id,
  cleansing: fx.snapshotCleansing.body.snapshot.id,
  fixed: fx.changesFixed.body.snapshot_id,
  merged: fx.snapshotMerged.body.snapshot.id,
};
