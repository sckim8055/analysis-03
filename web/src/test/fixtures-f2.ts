// F2 고정 응답: 실제 로컬 서버에 합성 자료(golden/synthetic/s1/syn_a.sav)를 올려 기록한 응답
// (scripts/record-fixtures-f2.mjs; 파일 이름 f2_*.json). 본문 타입은 src/api/types*.ts.
import type {
  ChangesResult,
  ConfirmResult,
  Project,
  SnapshotDetail,
  SnapshotList,
  UploadResult,
} from '../api/types';
import type {
  DocPutResult,
  DocVersionInfo,
  EfaSuggestion,
  Job,
  MappingDoc,
  MeasurementDoc,
  MeasurementDraft,
  RunTables,
  StoredDoc,
  SubmitResult,
} from '../api/types-analysis';
import type {
  CategoryList,
  CodeSuggestion,
  Meta,
  ProfilePage,
  UploadDetail,
  UploadList,
  Workspace,
} from '../api/types-workspace';
import type { components } from '../api/schema';
import type { Recorded } from './fixtures';
import cancelJobQueued from './fixtures/f2_cancel_job_queued.json';
import cancelSubmit from './fixtures/f2_cancel_submit.json';
import categoriesFixed from './fixtures/f2_categories_fixed.json';
import categoriesMerged from './fixtures/f2_categories_merged.json';
import categoriesMergedT15 from './fixtures/f2_categories_merged_t15.json';
import categoriesSample from './fixtures/f2_categories_sample.json';
import categoriesText from './fixtures/f2_categories_text.json';
import changesCleansing from './fixtures/f2_changes_cleansing.json';
import changesFixed from './fixtures/f2_changes_fixed.json';
import changesMerged from './fixtures/f2_changes_merged.json';
import changesRoles from './fixtures/f2_changes_roles.json';
import changesText from './fixtures/f2_changes_text.json';
import codeSuggestionNumeric from './fixtures/f2_code_suggestion_numeric.json';
import codeSuggestionText from './fixtures/f2_code_suggestion_text.json';
import confirmOk from './fixtures/f2_confirm_ok.json';
import confirmRefused from './fixtures/f2_confirm_refused.json';
import docMappingMissing from './fixtures/f2_doc_mapping_missing.json';
import efaMJobDone from './fixtures/f2_efa_m_job_done.json';
import efaMSubmit from './fixtures/f2_efa_m_submit.json';
import efaMSuggest from './fixtures/f2_efa_m_suggest.json';
import efaMTables from './fixtures/f2_efa_m_tables.json';
import efaWJobDone from './fixtures/f2_efa_w_job_done.json';
import efaWSubmit from './fixtures/f2_efa_w_submit.json';
import efaWSuggest from './fixtures/f2_efa_w_suggest.json';
import efaWTables from './fixtures/f2_efa_w_tables.json';
import efaXExJobDone from './fixtures/f2_efa_x_ex_job_done.json';
import efaXExSubmit from './fixtures/f2_efa_x_ex_submit.json';
import efaXExSuggest from './fixtures/f2_efa_x_ex_suggest.json';
import efaXExTables from './fixtures/f2_efa_x_ex_tables.json';
import efaXJobDone from './fixtures/f2_efa_x_job_done.json';
import efaXJobQueued from './fixtures/f2_efa_x_job_queued.json';
import efaXK2JobDone from './fixtures/f2_efa_x_k2_job_done.json';
import efaXK2Submit from './fixtures/f2_efa_x_k2_submit.json';
import efaXK2Suggest from './fixtures/f2_efa_x_k2_suggest.json';
import efaXK2Tables from './fixtures/f2_efa_x_k2_tables.json';
import efaXResubmit from './fixtures/f2_efa_x_resubmit.json';
import efaXSubmit from './fixtures/f2_efa_x_submit.json';
import efaXSuggest from './fixtures/f2_efa_x_suggest.json';
import efaXSuggestError from './fixtures/f2_efa_x_suggest_error.json';
import efaXSuggestStrict from './fixtures/f2_efa_x_suggest_strict.json';
import efaXTables from './fixtures/f2_efa_x_tables.json';
import efaYJobDone from './fixtures/f2_efa_y_job_done.json';
import efaYSubmit from './fixtures/f2_efa_y_submit.json';
import efaYSuggest from './fixtures/f2_efa_y_suggest.json';
import efaYTables from './fixtures/f2_efa_y_tables.json';
import harmanJobDone from './fixtures/f2_harman_job_done.json';
import harmanSubmit from './fixtures/f2_harman_submit.json';
import harmanTables from './fixtures/f2_harman_tables.json';
import jobCancel from './fixtures/f2_job_cancel.json';
import mappingDoc from './fixtures/f2_mapping_doc.json';
import measurementDraftDoc from './fixtures/f2_measurement_draft_doc.json';
import measurementDraftMissing from './fixtures/f2_measurement_draft_missing.json';
import measurementDraftPut from './fixtures/f2_measurement_draft_put.json';
import mappingDocColumns from './fixtures/f2_mapping_doc_columns.json';
import mappingExport from './fixtures/f2_mapping_export.json';
import mappingPutColumns from './fixtures/f2_mapping_put_columns.json';
import mappingSuggest from './fixtures/f2_mapping_suggest.json';
import planMissing from './fixtures/f2_plan_missing.json';
import mappingDocV1 from './fixtures/f2_mapping_doc_v1.json';
import mappingErrorDuplicateScore from './fixtures/f2_mapping_error_duplicate_score.json';
import mappingErrorInvalid from './fixtures/f2_mapping_error_invalid.json';
import mappingErrorNotItem from './fixtures/f2_mapping_error_not_item.json';
import mappingPut from './fixtures/f2_mapping_put.json';
import mappingPutDuplicateItem from './fixtures/f2_mapping_put_duplicate_item.json';
import mappingPutV1 from './fixtures/f2_mapping_put_v1.json';
import mappingVersions from './fixtures/f2_mapping_versions.json';
import mappingVersionsEmpty from './fixtures/f2_mapping_versions_empty.json';
import measurementDoc from './fixtures/f2_measurement_doc.json';
import measurementErrorItem from './fixtures/f2_measurement_error_item.json';
import measurementErrorRun from './fixtures/f2_measurement_error_run.json';
import measurementPut from './fixtures/f2_measurement_put.json';
import measurementVersionsEmpty from './fixtures/f2_measurement_versions_empty.json';
import meta from './fixtures/f2_meta.json';
import profileGender from './fixtures/f2_profile_gender.json';
import profileGenderCleansing from './fixtures/f2_profile_gender_cleansing.json';
import profileXa1 from './fixtures/f2_profile_xa1.json';
import profilePageCleansing from './fixtures/f2_profile_page_cleansing.json';
import profilePageFixed from './fixtures/f2_profile_page_fixed.json';
import profilePageMerged from './fixtures/f2_profile_page_merged.json';
import project from './fixtures/f2_project.json';
import relMJobDone from './fixtures/f2_rel_m_job_done.json';
import relMSubmit from './fixtures/f2_rel_m_submit.json';
import relMTables from './fixtures/f2_rel_m_tables.json';
import relWJobDone from './fixtures/f2_rel_w_job_done.json';
import relWSubmit from './fixtures/f2_rel_w_submit.json';
import relWTables from './fixtures/f2_rel_w_tables.json';
import relXExJobDone from './fixtures/f2_rel_x_ex_job_done.json';
import relXExSubmit from './fixtures/f2_rel_x_ex_submit.json';
import relXExTables from './fixtures/f2_rel_x_ex_tables.json';
import relXJobDone from './fixtures/f2_rel_x_job_done.json';
import relXSubmit from './fixtures/f2_rel_x_submit.json';
import relXTables from './fixtures/f2_rel_x_tables.json';
import relXaJobDone from './fixtures/f2_rel_xa_job_done.json';
import relXaSubmit from './fixtures/f2_rel_xa_submit.json';
import relXaTables from './fixtures/f2_rel_xa_tables.json';
import relXbJobDone from './fixtures/f2_rel_xb_job_done.json';
import relXbSubmit from './fixtures/f2_rel_xb_submit.json';
import relXbTables from './fixtures/f2_rel_xb_tables.json';
import relXcExJobDone from './fixtures/f2_rel_xc_ex_job_done.json';
import relXcExSubmit from './fixtures/f2_rel_xc_ex_submit.json';
import relXcExTables from './fixtures/f2_rel_xc_ex_tables.json';
import relXcJobDone from './fixtures/f2_rel_xc_job_done.json';
import relXcSubmit from './fixtures/f2_rel_xc_submit.json';
import relXcTables from './fixtures/f2_rel_xc_tables.json';
import relYJobDone from './fixtures/f2_rel_y_job_done.json';
import relYSubmit from './fixtures/f2_rel_y_submit.json';
import relYTables from './fixtures/f2_rel_y_tables.json';
import snapshotCleansing from './fixtures/f2_snapshot_cleansing.json';
import snapshotFixed from './fixtures/f2_snapshot_fixed.json';
import snapshotMerged from './fixtures/f2_snapshot_merged.json';
import snapshotRaw from './fixtures/f2_snapshot_raw.json';
import snapshotRoles from './fixtures/f2_snapshot_roles.json';
import snapshotText from './fixtures/f2_snapshot_text.json';
import snapshots from './fixtures/f2_snapshots.json';
import upload from './fixtures/f2_upload.json';
import uploadDetail from './fixtures/f2_upload_detail.json';
import uploads from './fixtures/f2_uploads.json';
import wsCleansing from './fixtures/f2_ws_cleansing.json';
import wsConfirmed from './fixtures/f2_ws_confirmed.json';
import wsEmpty from './fixtures/f2_ws_empty.json';
import wsMapped from './fixtures/f2_ws_mapped.json';
import wsMeasured from './fixtures/f2_ws_measured.json';
import wsPutCurrent from './fixtures/f2_ws_put_current.json';
import wsPutStep1 from './fixtures/f2_ws_put_step1.json';
import wsPutStep2 from './fixtures/f2_ws_put_step2.json';
import wsRemarked from './fixtures/f2_ws_remarked.json';
import wsText from './fixtures/f2_ws_text.json';
import wsUploaded from './fixtures/f2_ws_uploaded.json';

type ErrorBody = { error: { code: string; message: string; detail: unknown } };
type DocVersionList = { kind: string; versions: DocVersionInfo[] };
const r = <T>(x: unknown) => x as Recorded<T>;

export const fx2 = {
  cancelJobQueued: r<Job>(cancelJobQueued),
  cancelSubmit: r<SubmitResult>(cancelSubmit),
  categoriesFixed: r<CategoryList>(categoriesFixed),
  categoriesMerged: r<CategoryList>(categoriesMerged),
  categoriesMergedT15: r<CategoryList>(categoriesMergedT15),
  planMissing: r<{ error: { code: string; message: string; detail: unknown } }>(planMissing),
  categoriesSample: r<CategoryList>(categoriesSample),
  categoriesText: r<CategoryList>(categoriesText),
  changesCleansing: r<ChangesResult>(changesCleansing),
  changesFixed: r<ChangesResult>(changesFixed),
  changesMerged: r<ChangesResult>(changesMerged),
  changesRoles: r<ChangesResult>(changesRoles),
  changesText: r<ChangesResult>(changesText),
  codeSuggestionNumeric: r<CodeSuggestion>(codeSuggestionNumeric),
  codeSuggestionText: r<CodeSuggestion>(codeSuggestionText),
  confirmOk: r<ConfirmResult>(confirmOk),
  confirmRefused: r<ConfirmResult>(confirmRefused),
  docMappingMissing: r<ErrorBody>(docMappingMissing),
  efaMJobDone: r<Job>(efaMJobDone),
  efaMSubmit: r<SubmitResult>(efaMSubmit),
  efaMSuggest: r<EfaSuggestion>(efaMSuggest),
  efaMTables: r<RunTables>(efaMTables),
  efaWJobDone: r<Job>(efaWJobDone),
  efaWSubmit: r<SubmitResult>(efaWSubmit),
  efaWSuggest: r<EfaSuggestion>(efaWSuggest),
  efaWTables: r<RunTables>(efaWTables),
  efaXExJobDone: r<Job>(efaXExJobDone),
  efaXExSubmit: r<SubmitResult>(efaXExSubmit),
  efaXExSuggest: r<EfaSuggestion>(efaXExSuggest),
  efaXExTables: r<RunTables>(efaXExTables),
  efaXJobDone: r<Job>(efaXJobDone),
  efaXJobQueued: r<Job>(efaXJobQueued),
  efaXK2JobDone: r<Job>(efaXK2JobDone),
  efaXK2Submit: r<SubmitResult>(efaXK2Submit),
  efaXK2Suggest: r<EfaSuggestion>(efaXK2Suggest),
  efaXK2Tables: r<RunTables>(efaXK2Tables),
  efaXResubmit: r<SubmitResult>(efaXResubmit),
  efaXSubmit: r<SubmitResult>(efaXSubmit),
  efaXSuggest: r<EfaSuggestion>(efaXSuggest),
  efaXSuggestError: r<ErrorBody>(efaXSuggestError),
  efaXSuggestStrict: r<EfaSuggestion>(efaXSuggestStrict),
  efaXTables: r<RunTables>(efaXTables),
  efaYJobDone: r<Job>(efaYJobDone),
  efaYSubmit: r<SubmitResult>(efaYSubmit),
  efaYSuggest: r<EfaSuggestion>(efaYSuggest),
  efaYTables: r<RunTables>(efaYTables),
  harmanJobDone: r<Job>(harmanJobDone),
  harmanSubmit: r<SubmitResult>(harmanSubmit),
  harmanTables: r<RunTables>(harmanTables),
  jobCancel: r<Job>(jobCancel),
  mappingDoc: r<StoredDoc<MappingDoc>>(mappingDoc),
  mappingDocV1: r<StoredDoc<MappingDoc>>(mappingDocV1),
  mappingErrorDuplicateScore: r<ErrorBody>(mappingErrorDuplicateScore),
  mappingErrorInvalid: r<ErrorBody>(mappingErrorInvalid),
  mappingErrorNotItem: r<ErrorBody>(mappingErrorNotItem),
  mappingPut: r<DocPutResult<MappingDoc>>(mappingPut),
  mappingPutDuplicateItem: r<ErrorBody>(mappingPutDuplicateItem),
  measurementDraftDoc: r<StoredDoc<MeasurementDraft>>(measurementDraftDoc),
  measurementDraftMissing: r<ErrorBody>(measurementDraftMissing),
  measurementDraftPut: r<DocPutResult<MeasurementDraft>>(measurementDraftPut),
  mappingDocColumns: r<StoredDoc<MappingDoc>>(mappingDocColumns),
  mappingPutColumns: r<DocPutResult<MappingDoc>>(mappingPutColumns),
  mappingExport: mappingExport as Recorded<null> & { headers: Record<string, string | null> },
  mappingSuggest: r<components['schemas']['MappingSuggestion']>(mappingSuggest),
  mappingPutV1: r<DocPutResult<MappingDoc>>(mappingPutV1),
  mappingVersions: r<DocVersionList>(mappingVersions),
  mappingVersionsEmpty: r<DocVersionList>(mappingVersionsEmpty),
  measurementDoc: r<StoredDoc<MeasurementDoc>>(measurementDoc),
  measurementErrorItem: r<ErrorBody>(measurementErrorItem),
  measurementErrorRun: r<ErrorBody>(measurementErrorRun),
  measurementPut: r<DocPutResult<MeasurementDoc>>(measurementPut),
  measurementVersionsEmpty: r<DocVersionList>(measurementVersionsEmpty),
  meta: r<Meta>(meta),
  profileGender: r<ProfilePage>(profileGender),
  profileGenderCleansing: r<ProfilePage>(profileGenderCleansing),
  profileXa1: r<ProfilePage>(profileXa1),
  profilePageCleansing: r<ProfilePage>(profilePageCleansing),
  profilePageFixed: r<ProfilePage>(profilePageFixed),
  profilePageMerged: r<ProfilePage>(profilePageMerged),
  project: r<Project>(project),
  relMJobDone: r<Job>(relMJobDone),
  relMSubmit: r<SubmitResult>(relMSubmit),
  relMTables: r<RunTables>(relMTables),
  relWJobDone: r<Job>(relWJobDone),
  relWSubmit: r<SubmitResult>(relWSubmit),
  relWTables: r<RunTables>(relWTables),
  relXExJobDone: r<Job>(relXExJobDone),
  relXExSubmit: r<SubmitResult>(relXExSubmit),
  relXExTables: r<RunTables>(relXExTables),
  relXJobDone: r<Job>(relXJobDone),
  relXSubmit: r<SubmitResult>(relXSubmit),
  relXTables: r<RunTables>(relXTables),
  relXaJobDone: r<Job>(relXaJobDone),
  relXaSubmit: r<SubmitResult>(relXaSubmit),
  relXaTables: r<RunTables>(relXaTables),
  relXbJobDone: r<Job>(relXbJobDone),
  relXbSubmit: r<SubmitResult>(relXbSubmit),
  relXbTables: r<RunTables>(relXbTables),
  relXcExJobDone: r<Job>(relXcExJobDone),
  relXcExSubmit: r<SubmitResult>(relXcExSubmit),
  relXcExTables: r<RunTables>(relXcExTables),
  relXcJobDone: r<Job>(relXcJobDone),
  relXcSubmit: r<SubmitResult>(relXcSubmit),
  relXcTables: r<RunTables>(relXcTables),
  relYJobDone: r<Job>(relYJobDone),
  relYSubmit: r<SubmitResult>(relYSubmit),
  relYTables: r<RunTables>(relYTables),
  snapshotCleansing: r<SnapshotDetail>(snapshotCleansing),
  snapshotFixed: r<SnapshotDetail>(snapshotFixed),
  snapshotMerged: r<SnapshotDetail>(snapshotMerged),
  snapshotRaw: r<SnapshotDetail>(snapshotRaw),
  snapshotRoles: r<SnapshotDetail>(snapshotRoles),
  snapshotText: r<SnapshotDetail>(snapshotText),
  snapshots: r<SnapshotList>(snapshots),
  upload: r<UploadResult>(upload),
  uploadDetail: r<UploadDetail>(uploadDetail),
  uploads: r<UploadList>(uploads),
  wsCleansing: r<Workspace>(wsCleansing),
  wsConfirmed: r<Workspace>(wsConfirmed),
  wsEmpty: r<Workspace>(wsEmpty),
  wsMapped: r<Workspace>(wsMapped),
  wsMeasured: r<Workspace>(wsMeasured),
  wsPutCurrent: r<Workspace>(wsPutCurrent),
  wsPutStep1: r<Workspace>(wsPutStep1),
  wsPutStep2: r<Workspace>(wsPutStep2),
  wsRemarked: r<Workspace>(wsRemarked),
  wsText: r<Workspace>(wsText),
  wsUploaded: r<Workspace>(wsUploaded),
};

/** 기록한 프로젝트와 스냅숏 id (F2 기록) */
export const PROJECT2 = fx2.project.body;
export const IDS2 = {
  project: PROJECT2.id,
  raw: fx2.snapshotRaw.body.snapshot.id,
  roles: fx2.snapshotRoles.body.snapshot.id,
  cleansing: fx2.snapshotCleansing.body.snapshot.id,
  fixed: fx2.snapshotFixed.body.snapshot.id,
  merged: fx2.snapshotMerged.body.snapshot.id,
  text: fx2.snapshotText.body.snapshot.id,
  upload: fx2.upload.body.upload.id,
};
