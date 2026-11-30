// F6 (T-43 보안 변경 따라가기) 시험의 고정 응답: scripts/record-fixtures.mjs 가 실제 로컬 서버(개발 모드 아님)에서
// 합성 자료로 기록한 것 — 시작 흐름(session_*), 범주 수 한도(limit_*), 비동기 업로드(upload_*; 따로 만든 프로젝트,
// 기록 뒤 지움). 업로드 세트의 프로젝트 id 는 시험의 다른 세트와 다르므로 시험은 server.use 로 이 본문을 돌려준다.
import type { components } from '../api/schema';
import type { UploadAccepted, UploadDetail } from '../api/types-workspace';
import type { Recorded } from './fixtures';
import limitCrosstabs from './fixtures/limit_crosstabs.json';
import limitFrequencies from './fixtures/limit_frequencies.json';
import limitOneway from './fixtures/limit_oneway.json';
import sessionInvalid from './fixtures/session_invalid.json';
import sessionReused from './fixtures/session_reused.json';
import uploadAccepted from './fixtures/upload_accepted.json';
import uploadCancelAccepted from './fixtures/upload_cancel_accepted.json';
import uploadCancelJob from './fixtures/upload_cancel_job.json';
import uploadCellsAccepted from './fixtures/upload_cells_accepted.json';
import uploadDoctype from './fixtures/upload_doctype.json';
import uploadHeaderControl from './fixtures/upload_header_control.json';
import uploadStatusCancelled from './fixtures/upload_status_cancelled.json';
import uploadStatusDone from './fixtures/upload_status_done.json';
import uploadStatusFailed from './fixtures/upload_status_failed.json';
import uploadStatusPending from './fixtures/upload_status_pending.json';
import uploadTooManyColumns from './fixtures/upload_too_many_columns.json';

type ErrorBody = components['schemas']['ErrorResponse'];
const r = <T>(x: unknown) => x as Recorded<T>;

export const fx6 = {
  sessionInvalid: r<ErrorBody>(sessionInvalid),
  sessionReused: r<ErrorBody>(sessionReused),
  limitFrequencies: r<ErrorBody>(limitFrequencies),
  limitCrosstabs: r<ErrorBody>(limitCrosstabs),
  limitOneway: r<ErrorBody>(limitOneway),
  uploadAccepted: r<UploadAccepted>(uploadAccepted),
  uploadStatusPending: r<UploadDetail>(uploadStatusPending),
  uploadStatusDone: r<UploadDetail>(uploadStatusDone),
  uploadCellsAccepted: r<UploadAccepted>(uploadCellsAccepted),
  uploadStatusFailed: r<UploadDetail>(uploadStatusFailed),
  uploadCancelAccepted: r<UploadAccepted>(uploadCancelAccepted),
  uploadCancelJob: r<components['schemas']['Job']>(uploadCancelJob),
  uploadStatusCancelled: r<UploadDetail>(uploadStatusCancelled),
  uploadHeaderControl: r<ErrorBody>(uploadHeaderControl),
  uploadDoctype: r<ErrorBody>(uploadDoctype),
  uploadTooManyColumns: r<ErrorBody>(uploadTooManyColumns),
};
