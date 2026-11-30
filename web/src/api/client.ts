// 모든 API 호출이 지나가는 단 하나의 클라이언트.
// - 서버의 한 가지 오류 형식 {"error": {code, message, detail}} 을 ApiError 로 바꾼다.
// - 한국어 문구는 코드로 고른다 (모르는 코드는 코드를 그대로 보여 줌).
// - 토큰은 Authorization 머리글로만 보내고, 오류 객체·메시지에 넣지 않는다.
// - 업로드는 크기 한도를 먼저 확인하고 File 을 그대로 본문(FormData)으로 흘려보낸다.
import { errorText, ko } from '../i18n/ko';
import { formatBytes, MAX_UPLOAD_BYTES } from '../lib/counts';
import { getToken } from './token';
import type {
  ChangeOperation,
  ChangesResult,
  ConfirmResult,
  DeleteResult,
  DocKind,
  DocRecord,
  DocVersions,
  Project,
  ProjectList,
  RowsPage,
  SnapshotDetail,
  SnapshotList,
  UploadResult,
} from './types';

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
    super(errorText(code));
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
}

export async function send(method: string, path: string, opts: RequestOptions = {}): Promise<Response> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  const token = getToken();
  if (token !== null) headers.Authorization = `Bearer ${token}`;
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
  try {
    res = await fetch(apiUrl(path, opts.query), {
      method,
      headers,
      body,
      signal: opts.signal,
      credentials: 'omit',
      cache: 'no-store',
      referrerPolicy: 'no-referrer',
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err;
    throw new ApiError(0, 'network_error');
  }
  if (!res.ok) throw await toApiError(res);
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
}

const p = encodeURIComponent;

export const api = {
  health: () => requestJson<{ status: string; version: string }>('GET', '/health'),

  listProjects: () => requestJson<ProjectList>('GET', '/projects'),
  createProject: (name: string) => requestJson<Project>('POST', '/projects', { json: { name } }),
  getProject: (id: string) => requestJson<Project>('GET', `/projects/${p(id)}`),
  renameProject: (id: string, name: string) =>
    requestJson<Project>('PATCH', `/projects/${p(id)}`, { json: { name } }),
  deleteProject: (id: string) => requestJson<DeleteResult>('DELETE', `/projects/${p(id)}`),

  uploadFile: async (projectId: string, file: File, opts: UploadOptions = {}): Promise<UploadResult> => {
    const problem = checkUploadFile(file);
    if (problem !== null) throw problem;
    const form = new FormData();
    form.append('file', file, file.name);
    if (opts.sheet) form.append('sheet', opts.sheet);
    if (opts.encoding) form.append('encoding', opts.encoding);
    return requestJson<UploadResult>('POST', `/projects/${p(projectId)}/uploads`, {
      form,
      signal: opts.signal,
    });
  },
  uploadGoogleSheet: (projectId: string, url: string) =>
    requestJson<UploadResult>('POST', `/projects/${p(projectId)}/uploads`, {
      json: { google_sheet_url: url },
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
  confirmSample: (projectId: string, snapshotId: string) =>
    requestJson<ConfirmResult>('POST', `/projects/${p(projectId)}/snapshots/${p(snapshotId)}/confirm-sample`),
  exportSnapshot: (projectId: string, snapshotId: string) =>
    requestDownload(
      `/projects/${p(projectId)}/snapshots/${p(snapshotId)}/export.xlsx`,
      'analysis03-snapshot.xlsx',
    ),

  docVersions: (projectId: string, kind: DocKind) =>
    requestJson<DocVersions>('GET', `/projects/${p(projectId)}/docs/${p(kind)}/versions`),
  getDoc: (projectId: string, kind: DocKind) =>
    requestJson<DocRecord>('GET', `/projects/${p(projectId)}/docs/${p(kind)}`),
};

export type Api = typeof api;
