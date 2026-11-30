// msw 처리기: 기록한 응답으로 서버를 흉내 낸다. 시험마다 server.use(...) 로 덮어쓸 수 있다.
import { http, HttpResponse, type JsonBodyType } from 'msw';
import { setupServer } from 'msw/node';
import type { RowsPage, SnapshotDetail } from '../api/types';
import { f4Handlers } from './f4-handlers';
import { fx, IDS, PROJECT, type Recorded } from './fixtures';
import { f2Handlers } from './handlers-f2';

export const API = 'http://localhost:3000/api/v1';

export function reply<T extends JsonBodyType>(rec: Recorded<T>) {
  return HttpResponse.json(rec.body, { status: rec.status });
}

export const SNAPSHOTS: Record<string, SnapshotDetail> = {
  [IDS.raw]: fx.snapshotRaw.body,
  [IDS.roles]: fx.snapshotRoles.body,
  [IDS.cleansing]: fx.snapshotCleansing.body,
  [IDS.merged]: fx.snapshotMerged.body,
};

export const ROWS: Record<string, RowsPage> = {
  [IDS.raw]: fx.rowsRoles.body,
  [IDS.roles]: fx.rowsRoles.body,
  [IDS.cleansing]: fx.rowsCleansing.body,
  [IDS.merged]: fx.rowsMerged.body,
};

/** 서버 rows_page 와 같은 규칙으로 한 쪽을 자른다. */
export function slice(all: RowsPage, offset: number, limit: number): RowsPage {
  return {
    total: all.total,
    offset,
    limit,
    columns: all.columns,
    rows: all.rows.slice(offset, offset + limit),
  };
}

const NEXT_CHANGES: Record<string, Recorded<unknown>> = {
  [IDS.raw]: fx.changesRoles,
  [IDS.roles]: fx.changesCleansing,
  [IDS.cleansing]: fx.changesFixed,
  [IDS.fixed]: fx.changesMerged,
};

function notFound() {
  return reply(fx.errorNotFound);
}

function authorized(request: Request): boolean {
  return (request.headers.get('Authorization') ?? '').startsWith('Bearer ');
}

export const handlers = [
  http.all(`${API}/*`, ({ request }) => {
    if (!authorized(request)) return reply(fx.errorUnauthorized);
    return undefined;
  }),
  ...f2Handlers, // F2 기록 세트 (F2 프로젝트 요청만; 나머지는 아래 F1 처리기로)
  http.get(`${API}/projects`, () => reply(fx.projectsList)),
  http.post(`${API}/projects`, () => reply(fx.projectCreate)),
  http.get(`${API}/projects/:pid`, ({ params }) =>
    params.pid === PROJECT.id ? HttpResponse.json(PROJECT) : notFound(),
  ),
  http.patch(`${API}/projects/:pid`, () => reply(fx.projectRename)),
  http.delete(`${API}/projects/:pid`, () => reply(fx.projectDelete)),
  http.post(`${API}/projects/:pid/uploads`, () => reply(fx.upload)),
  http.get(`${API}/projects/:pid/snapshots`, () => reply(fx.snapshotsList)),
  http.get(`${API}/projects/:pid/snapshots/:sid`, ({ params }) => {
    const s = SNAPSHOTS[String(params.sid)];
    return s ? HttpResponse.json(s) : notFound();
  }),
  http.get(`${API}/projects/:pid/snapshots/:sid/rows`, ({ params, request }) => {
    const all = ROWS[String(params.sid)];
    if (!all) return notFound();
    const url = new URL(request.url);
    const offset = Number(url.searchParams.get('offset') ?? '0');
    const limit = Number(url.searchParams.get('limit') ?? '100');
    return HttpResponse.json(slice(all, offset, limit));
  }),
  http.post(`${API}/projects/:pid/snapshots/:sid/changes`, ({ params }) => {
    const next = NEXT_CHANGES[String(params.sid)] ?? fx.changesMerged;
    return reply(next as Recorded<JsonBodyType>);
  }),
  http.post(`${API}/projects/:pid/snapshots/:sid/confirm-sample`, ({ params }) =>
    reply(params.sid === IDS.cleansing ? fx.confirmRefused : fx.confirmOk),
  ),
  http.get(`${API}/projects/:pid/docs/:kind/versions`, ({ params }) =>
    HttpResponse.json({ ...fx.docVersionsMapping.body, kind: params.kind }),
  ),
  ...f4Handlers,
  http.get(`${API}/projects/:pid/docs/:kind`, () => reply(fx.docMappingMissing)),
];

export const server = setupServer(...handlers);
