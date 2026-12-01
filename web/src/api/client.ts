// 모든 API 호출이 지나가는 단 하나의 클라이언트.
// - 서버의 한 가지 오류 형식 {"error": {code, message, detail}} 을 ApiError 로 바꾼다.
// - 한국어 문구는 코드로 고른다 (모르는 코드는 코드를 그대로 보여 줌).
// - 토큰은 Authorization 머리글로만 보내고, 오류 객체·메시지에 넣지 않는다.
// - F10 계정 모드(src/api/access.ts)에서는 토큰을 붙이지 않고 세션 쿠키(HttpOnly)를 같은 출처로만 보낸다
//   (credentials: 'same-origin') + 모든 요청에 X-Requested-With: a03 (CSRF).
// - 업로드는 크기 한도를 먼저 확인하고 File 을 그대로 본문(FormData)으로 흘려보낸다.
import { RETRY_MAX_TRIES, retryAfterSeconds, retryable, waitForRetry } from './retry';
import { errorMessage, ko } from '../i18n/ko';
import { formatBytes, MAX_UPLOAD_BYTES } from '../lib/counts';
import { isAccountsMode, notifyLoginRequired } from './access';
import { limited } from './limit';
import { getToken } from './token';
import type { components } from './schema';
import type {
  ChangeImpact,
  ChangeOperation,
  ChangesResult,
  ConfirmResult,
  DeleteResult,
  DocKind,
  Project,
  ProjectList,
  RowsPage,
  SnapshotDetail,
  SnapshotList,
  UploadResult,
} from './types';
import type {
  AnalysisRequest,
  DocPutResult,
  DocVersionInfo,
  EfaSuggestion,
  Job,
  RunTables,
  StoredDoc,
  SubmitResult,
  Thresholds,
} from './types-analysis';
import type {
  Graph,
  HypothesesRequest,
  HypothesesResponse,
  MatchRequest,
  MatchResponse,
  TemplateCatalog,
} from './types-model';
import type {
  Evaluation,
  PlanDoc,
  GroupTables,
  PlanRunHistory,
  PlanRunRequest,
  PlanRunResult,
  PlanSettingsBody,
  PlanStatus,
  ReportRequest,
  RunDetail,
  SpssLayoutResponse,
} from './types-results';
import type {
  CategoryList,
  CodeSuggestion,
  Meta,
  ProfilePage,
  UploadAccepted,
  UploadDetail,
  UploadList,
  Workspace,
  WorkspacePut,
} from './types-workspace';

export const API_PREFIX = '/api/v1';
export const UPLOAD_EXTENSIONS = ['csv', 'xlsx', 'sav'] as const;
export type UploadExtension = (typeof UPLOAD_EXTENSIONS)[number];

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  /** 서버가 보낸 메시지 (서버 문자열, 그대로 텍스트로만 보여 줌) */
  readonly serverMessage: string;
  readonly detail: unknown;

  constructor(status: number, code: string, serverMessage = '', detail: unknown = {}) {
    super(errorMessage(code, detail));
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.serverMessage = serverMessage;
    this.detail = detail;
  }

  /** 화면에 보여 줄 한국어 문구 */
  get userMessage(): string {
    return this.message;
  }

  get isUnauthorized(): boolean {
    return this.status === 401 || this.code === 'unauthorized';
  }
}

function isErrorBody(x: unknown): x is { error: { code: string; message?: unknown; detail?: unknown } } {
  if (typeof x !== 'object' || x === null || !('error' in x)) return false;
  const e = (x as { error: unknown }).error;
  return typeof e === 'object' && e !== null && typeof (e as { code?: unknown }).code === 'string';
}

async function toApiError(res: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  if (isErrorBody(body)) {
    const { code, message, detail } = body.error;
    return new ApiError(res.status, code, typeof message === 'string' ? message : '', detail ?? {});
  }
  return new ApiError(res.status, `http_${res.status}`);
}

function apiUrl(path: string, query?: Record<string, string | number>): string {
  const url = new URL(API_PREFIX + path, window.location.origin);
  for (const [k, v] of Object.entries(query ?? {})) url.searchParams.set(k, String(v));
  return url.toString();
}

interface RequestOptions {
  json?: unknown;
  form?: FormData;
  query?: Record<string, string | number>;
  signal?: AbortSignal;
  /** 토큰을 붙이지 않는다 (POST /session: 실행 코드 교환) */
  anonymous?: boolean;
}

export async function send(method: string, path: string, opts: RequestOptions = {}): Promise<Response> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  const accounts = isAccountsMode();
  const token = opts.anonymous === true || accounts ? null : getToken();
  if (token !== null) headers.Authorization = `Bearer ${token}`;
  if (accounts) headers['X-Requested-With'] = 'a03';
  let body: BodyInit | undefined;
  if (opts.form !== undefined) {
    body = opts.form; // 브라우저가 multipart 경계를 정한다
  } else if (opts.json !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(opts.json);
  } else if (method !== 'GET') {
    // 서버는 상태를 바꾸는 요청에 JSON 또는 multipart Content-Type 을 요구한다 (본문이 없어도).
    headers['Content-Type'] = 'application/json';
  }
  let res: Response;
  const doFetch = () =>
    fetch(apiUrl(path, opts.query), {
      method,
      headers,
      body,
      signal: opts.signal,
      credentials: accounts ? 'same-origin' : 'omit',
      cache: 'no-store',
      referrerPolicy: 'no-referrer',
    });
  try {
    // T-54 (N3): 계정 모드에서는 요청 묶음을 차례로 (src/api/limit.ts)
    res = accounts ? await limited(method, path, doFetch) : await doFetch();
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err;
    throw new ApiError(0, 'network_error');
  }
  // T-55 (F4): 429 busy·heavy_budget 는 서버가 알려 준 시간만큼 기다렸다가 다시 (GET·PUT·DELETE 만; 모두 3번까지)
  for (let tries = 1; !res.ok && accounts && tries < RETRY_MAX_TRIES; tries++) {
    const err = await toApiError(res);
    if (!retryable(method, res.status, err.code)) {
      if (err.code === 'login_required') notifyLoginRequired(); // F10: 로그인 화면으로
      throw err;
    }
    await waitForRetry(retryAfterSeconds(err.detail, res.headers.get('Retry-After')), opts.signal);
    try {
      res = await limited(method, path, doFetch);
    } catch (e) {
      if (e instanceof DOMException && e.name === 'AbortError') throw e;
      throw new ApiError(0, 'network_error');
    }
  }
  if (!res.ok) {
    const err = await toApiError(res);
    if (accounts && err.code === 'login_required') notifyLoginRequired(); // F10: 로그인 화면으로
    throw err;
  }
  return res;
}

export async function requestJson<T>(method: string, path: string, opts?: RequestOptions): Promise<T> {
  const res = await send(method, path, opts);
  try {
    return (await res.json()) as T;
  } catch {
    throw new ApiError(res.status, 'invalid_response');
  }
}

export interface Download {
  blob: Blob;
  filename: string;
}

export function filenameFrom(res: Response, fallback: string): string {
  const cd = res.headers.get('Content-Disposition') ?? '';
  const m = /filename="([^"]+)"/.exec(cd);
  const name = m?.[1] ?? fallback;
  // 경로 구분자·제어 문자는 쓰지 않는다 (파일 이름은 텍스트로만 다룸).
  return [...name].map((ch) => (ch === '/' || ch === '\\' || ch.charCodeAt(0) < 0x20 ? '_' : ch)).join('');
}

async function requestDownload(path: string, fallback: string): Promise<Download> {
  const res = await send('GET', path);
  return { blob: await res.blob(), filename: filenameFrom(res, fallback) };
}

export interface ExportResult extends Download {
  /** 머리글 X-Report-Missing: 보고서·재현 패키지에서 빠진(끝나지 않았거나 낡은) 분석 수 (서버 문자열) */
  missing: string | null;
}

async function postDownload(path: string, json: unknown, fallback: string): Promise<ExportResult> {
  const res = await send('POST', path, json === undefined ? {} : { json });
  return {
    blob: await res.blob(),
    filename: filenameFrom(res, fallback),
    missing: res.headers.get('X-Report-Missing'),
  };
}

export function extensionOf(name: string): string {
  const i = name.lastIndexOf('.');
  return i < 0 ? '' : name.slice(i + 1).toLowerCase();
}

/** 업로드 전에 브라우저에서 확인한다 (크기 한도·확장자). 문제가 없으면 null. */
export function checkUploadFile(
  file: Pick<File, 'name' | 'size'>,
  maxBytes = MAX_UPLOAD_BYTES,
): ApiError | null {
  if (!(UPLOAD_EXTENSIONS as readonly string[]).includes(extensionOf(file.name))) {
    return new ApiError(0, 'unsupported_file_type');
  }
  if (file.size > maxBytes) {
    const err = new ApiError(0, 'payload_too_large', '', { max_bytes: maxBytes });
    err.message = ko.errorUi.fileTooLarge(formatBytes(maxBytes));
    return err;
  }
  return null;
}

export interface UploadOptions {
  sheet?: string;
  encoding?: string;
  signal?: AbortSignal;
  /** 서버 한도 (GET /meta 의 max_upload_bytes) */
  maxBytes?: number;
  /**
   * 읽기가 끝나기를 서버가 기다릴 시간 (초, 쿼리 wait). 주지 않으면 서버가 정한다 (작은 파일은 기다리고 큰 파일은
   * 곧바로 202).
   */
  wait?: number;
}

/** POST P/uploads 의 결과: 기다림 시간 안에 읽기가 끝났으면 done(201), 아니면 accepted(202, 상태를 GET 으로 확인). */
export type UploadOutcome = { kind: 'done'; body: UploadResult } | { kind: 'accepted'; body: UploadAccepted };

async function uploadRequest(path: string, opts: RequestOptions): Promise<UploadOutcome> {
  const res = await send('POST', path, opts);
  let body: unknown;
  try {
    body = await res.json();
  } catch {
    throw new ApiError(res.status, 'invalid_response');
  }
  return res.status === 202
    ? { kind: 'accepted', body: body as UploadAccepted }
    : { kind: 'done', body: body as UploadResult };
}

const p = encodeURIComponent;

export const api = {
  health: () => requestJson<components['schemas']['Health']>('GET', '/health'),
  /** 일회용 실행 코드 → 세션 토큰 (토큰 없이; 본문에만 코드를 담음 — 쿼리 문자열에 넣지 않음) */
  createSession: (code: string) =>
    requestJson<components['schemas']['SessionToken']>('POST', '/session', {
      json: { code } satisfies components['schemas']['SessionRequest'],
      anonymous: true,
    }),
  /**
   * F9 로컬 접속 방식: 실행 코드 없이 세션 토큰을 받는다 (토큰 없이). 서버가 local 방식이 아니면 403
   * local_access_off, 같은 출처가 아니면 403 local_access_denied. 브라우저가 Origin·Sec-Fetch-Site 를 붙인다.
   */
  createLocalSession: () =>
    requestJson<components['schemas']['SessionToken']>('POST', '/session', {
      json: { mode: 'local' } satisfies components['schemas']['SessionRequest'],
      anonymous: true,
    }),

  listProjects: () => requestJson<ProjectList>('GET', '/projects'),
  createProject: (name: string) => requestJson<Project>('POST', '/projects', { json: { name } }),
  getProject: (id: string) => requestJson<Project>('GET', `/projects/${p(id)}`),
  renameProject: (id: string, name: string) =>
    requestJson<Project>('PATCH', `/projects/${p(id)}`, { json: { name } }),
  deleteProject: (id: string) => requestJson<DeleteResult>('DELETE', `/projects/${p(id)}`),

  uploadFile: async (projectId: string, file: File, opts: UploadOptions = {}): Promise<UploadOutcome> => {
    const problem = checkUploadFile(file, opts.maxBytes);
    if (problem !== null) throw problem;
    const form = new FormData();
    form.append('file', file, file.name);
    if (opts.sheet) form.append('sheet', opts.sheet);
    if (opts.encoding) form.append('encoding', opts.encoding);
    return uploadRequest(`/projects/${p(projectId)}/uploads`, {
      form,
      signal: opts.signal,
      query: opts.wait === undefined ? undefined : { wait: opts.wait },
    });
  },
  uploadGoogleSheet: (projectId: string, url: string, wait?: number) =>
    uploadRequest(`/projects/${p(projectId)}/uploads`, {
      json: { google_sheet_url: url },
      query: wait === undefined ? undefined : { wait },
    }),

  listSnapshots: (projectId: string) =>
    requestJson<SnapshotList>('GET', `/projects/${p(projectId)}/snapshots`),
  getSnapshot: (projectId: string, snapshotId: string) =>
    requestJson<SnapshotDetail>('GET', `/projects/${p(projectId)}/snapshots/${p(snapshotId)}`),
  getRows: (projectId: string, snapshotId: string, offset: number, limit: number, signal?: AbortSignal) =>
    requestJson<RowsPage>('GET', `/projects/${p(projectId)}/snapshots/${p(snapshotId)}/rows`, {
      query: { offset, limit },
      signal,
    }),
  postChanges: (projectId: string, snapshotId: string, operations: ChangeOperation[]) =>
    requestJson<ChangesResult>('POST', `/projects/${p(projectId)}/snapshots/${p(snapshotId)}/changes`, {
      json: { operations },
    }),
  /** F8: 작업을 적용하면 무엇이 바뀌고 낡는지 (저장하지 않음; 본문은 postChanges 와 같음) */
  changeImpact: (projectId: string, snapshotId: string, operations: ChangeOperation[]) =>
    requestJson<ChangeImpact>('POST', `/projects/${p(projectId)}/snapshots/${p(snapshotId)}/changes/impact`, {
      json: { operations },
    }),
  confirmSample: (projectId: string, snapshotId: string) =>
    requestJson<ConfirmResult>('POST', `/projects/${p(projectId)}/snapshots/${p(snapshotId)}/confirm-sample`),
  exportSnapshot: (projectId: string, snapshotId: string) =>
    requestDownload(
      `/projects/${p(projectId)}/snapshots/${p(snapshotId)}/export.xlsx`,
      'analysis03-snapshot.xlsx',
    ),

  // ---- F2: 작업 상태, 메타, 업로드 목록, 프로파일·범주·코드 제안, 문서 저장, 분석 실행 ----
  meta: () => requestJson<Meta>('GET', '/meta'),
  getWorkspace: (projectId: string) => requestJson<Workspace>('GET', `/projects/${p(projectId)}/workspace`),
  putWorkspace: (projectId: string, body: WorkspacePut) =>
    requestJson<Workspace>('PUT', `/projects/${p(projectId)}/workspace`, { json: body }),
  listUploads: (projectId: string) => requestJson<UploadList>('GET', `/projects/${p(projectId)}/uploads`),
  getUpload: (projectId: string, uploadId: string, signal?: AbortSignal) =>
    requestJson<UploadDetail>('GET', `/projects/${p(projectId)}/uploads/${p(uploadId)}`, { signal }),
  getProfile: (projectId: string, snapshotId: string, column: string) =>
    requestJson<ProfilePage>('GET', `/projects/${p(projectId)}/snapshots/${p(snapshotId)}/profile`, {
      query: { column },
    }),
  /** threshold 를 주지 않으면 서버 기본값 (프로젝트 설정의 소수 집단 기준) */
  getCategories: (projectId: string, snapshotId: string, threshold?: number) =>
    requestJson<CategoryList>('GET', `/projects/${p(projectId)}/snapshots/${p(snapshotId)}/categories`, {
      query: threshold === undefined ? {} : { threshold },
    }),
  getCodeSuggestion: (projectId: string, snapshotId: string, column: string) =>
    requestJson<CodeSuggestion>(
      'GET',
      `/projects/${p(projectId)}/snapshots/${p(snapshotId)}/code-suggestion`,
      { query: { column } },
    ),
  getDocBody: <B>(projectId: string, kind: DocKind, version?: number) =>
    requestJson<StoredDoc<B>>('GET', `/projects/${p(projectId)}/docs/${p(kind)}`, {
      query: version === undefined ? {} : { version },
    }),
  docVersionList: (projectId: string, kind: DocKind) =>
    requestJson<{ kind: string; versions: DocVersionInfo[] }>(
      'GET',
      `/projects/${p(projectId)}/docs/${p(kind)}/versions`,
    ),
  putDoc: <B>(projectId: string, kind: DocKind, body: unknown) =>
    requestJson<DocPutResult<B>>('PUT', `/projects/${p(projectId)}/docs/${p(kind)}`, { json: { body } }),
  submitAnalysis: (projectId: string, sampleSnapshotId: string, id: string, request: AnalysisRequest) =>
    requestJson<SubmitResult>('POST', `/projects/${p(projectId)}/analyses`, {
      json: { sample_snapshot_id: sampleSnapshotId, analysis: { id, request } },
    }),
  getJob: (projectId: string, jobId: string, signal?: AbortSignal) =>
    requestJson<Job>('GET', `/projects/${p(projectId)}/jobs/${p(jobId)}`, { signal }),
  cancelJob: (projectId: string, jobId: string) =>
    requestJson<Job>('POST', `/projects/${p(projectId)}/jobs/${p(jobId)}/cancel`),
  getRunTables: (projectId: string, runId: string) =>
    requestJson<RunTables>('GET', `/projects/${p(projectId)}/runs/${p(runId)}/tables`),
  efaSuggest: (projectId: string, runId: string, thresholds?: Partial<Thresholds>) =>
    requestJson<EfaSuggestion>('POST', `/projects/${p(projectId)}/efa/suggest`, {
      json: thresholds === undefined ? { run_id: runId } : { run_id: runId, thresholds },
    }),

  /** 저장된 매핑표 (서버가 만든 xlsx; version 이 없으면 최신) */
  exportMapping: (projectId: string, version?: number) =>
    requestDownload(
      `/projects/${p(projectId)}/docs/mapping/export.xlsx${version === undefined ? '' : `?version=${version}`}`,
      'analysis03-mapping.xlsx',
    ),
  /** 문항 이름 규칙으로 만든 매핑 제안 (서버; 화면은 확인 뒤 적용) */
  suggestMapping: (projectId: string, items: string[]) =>
    requestJson<components['schemas']['MappingSuggestion']>(
      'POST',
      `/projects/${p(projectId)}/mapping/suggest`,
      {
        json: { items },
      },
    ),

  // ---- 6·7단계: 템플릿, 모형 판정, 가설 목록 ----
  templates: () => requestJson<TemplateCatalog>('GET', '/templates'),
  matchModel: (projectId: string, graph: Graph) => {
    const body: MatchRequest = { graph, others_as_cov: true };
    return requestJson<MatchResponse>('POST', `/projects/${p(projectId)}/model/match`, { json: body });
  },
  modelHypotheses: (projectId: string, graph: Graph) => {
    const body: HypothesesRequest = { graph };
    return requestJson<HypothesesResponse>('POST', `/projects/${p(projectId)}/model/hypotheses`, {
      json: body,
    });
  },

  // ---- 7·8·9단계: 분석 계획, 실행, 결과, 판정, 내보내기 ----
  getPlan: (projectId: string) => requestJson<PlanDoc>('GET', `/projects/${p(projectId)}/plan`),
  makePlan: (projectId: string, settings: Partial<PlanSettingsBody>) =>
    requestJson<DocPutResult & PlanDoc>('POST', `/projects/${p(projectId)}/plan`, { json: { settings } }),
  runPlan: (projectId: string, body: PlanRunRequest) =>
    requestJson<PlanRunResult>('POST', `/projects/${p(projectId)}/plan/run`, { json: body }),
  planStatus: (projectId: string) => requestJson<PlanStatus>('GET', `/projects/${p(projectId)}/plan/status`),
  getRun: (projectId: string, runId: string) =>
    requestJson<RunDetail>('GET', `/projects/${p(projectId)}/runs/${p(runId)}`),
  getRunTablesCompared: (projectId: string, runId: string, compareTo: string) =>
    requestJson<RunTables>('GET', `/projects/${p(projectId)}/runs/${p(runId)}/tables`, {
      query: { compare_to: compareTo },
    }),
  groupTables: (projectId: string, analysisId: string, layout: 'side_by_side' | 'stacked') =>
    requestJson<GroupTables>('GET', `/projects/${p(projectId)}/plan/analyses/${p(analysisId)}/tables`, {
      query: { layout },
    }),
  planRuns: (projectId: string, analysisId: string) =>
    requestJson<PlanRunHistory>('GET', `/projects/${p(projectId)}/plan/runs`, {
      query: { analysis_id: analysisId },
    }),
  getSpssLayout: (projectId: string, runId: string) =>
    requestJson<SpssLayoutResponse>('GET', `/projects/${p(projectId)}/runs/${p(runId)}/spss-layout`),
  exportSpssLayout: (projectId: string, runId: string) =>
    requestDownload(
      `/projects/${p(projectId)}/runs/${p(runId)}/spss-layout.xlsx`,
      'analysis03-spss-layout.xlsx',
    ),
  evaluateHypotheses: (projectId: string) =>
    requestJson<Evaluation>('POST', `/projects/${p(projectId)}/hypotheses/evaluate`, { json: {} }),
  /** 가설 하나의 판정 기준 (verdicts 문서; 실행을 낡게 하지 않음 — 요청을 바꾸는 기준은 계획 상태에 나타남) */
  setHypothesisCriterion: (
    projectId: string,
    hypothesisId: string,
    criterion: components['schemas']['CriterionRequest'],
  ) =>
    requestJson<components['schemas']['VerdictsDocPutResult']>(
      'POST',
      `/projects/${p(projectId)}/hypotheses/${p(hypothesisId)}/criterion`,
      { json: criterion },
    ),
  overrideHypothesis: (projectId: string, hypothesisId: string, status: string, reason: string) =>
    requestJson<DocPutResult>('POST', `/projects/${p(projectId)}/hypotheses/${p(hypothesisId)}/override`, {
      json: { status, reason },
    }),
  exportReport: (projectId: string, format: 'docx' | 'xlsx', body: ReportRequest) =>
    postDownload(`/projects/${p(projectId)}/exports/report.${format}`, body, `analysis03-report.${format}`),
  exportTables: (projectId: string, format: 'docx' | 'xlsx', runIds: string[]) =>
    postDownload(
      `/projects/${p(projectId)}/exports/tables.${format}`,
      { run_ids: runIds },
      `analysis03-tables.${format}`,
    ),
  exportRepro: (projectId: string, runIds: string[]) =>
    postDownload(`/projects/${p(projectId)}/exports/repro.zip`, { run_ids: runIds }, 'analysis03-repro.zip'),
  exportPlanRepro: (projectId: string) =>
    postDownload(`/projects/${p(projectId)}/exports/plan-repro.zip`, undefined, 'analysis03-plan-repro.zip'),
};

export type Api = typeof api;
