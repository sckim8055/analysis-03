// msw 처리기 한 벌: 기록한 응답으로 서버를 흉내 낸다. 시험마다 server.use(...) 로 덮어쓸 수 있다.
// 기록 세트 셋 (모두 scripts/record-fixtures.mjs 한 번 실행으로 다시 기록):
//   F1·F3 = 1~3단계와 6·7단계 (fixtures.ts, fixtures-model.ts; F1 프로젝트)
//   F2    = 작업 상태·4·5단계 (fixtures-f2.ts, handlers-f2.ts; F2 프로젝트)
//   F4    = 8·9단계 (f4-handlers.ts; F4 프로젝트)
// 경로마다 처리기는 하나이고, 요청은 경로의 프로젝트 id 로 그 프로젝트를 기록한 세트에 간다 (routes.ts).
import { http, HttpResponse, type JsonBodyType } from 'msw';
import { setupServer } from 'msw/node';
import type { RowsPage, SnapshotDetail } from '../api/types';
import { f4Set } from './f4-handlers';
import { fx, IDS, PROJECT, type Recorded } from './fixtures';
import { fx67 } from './fixtures-model';
import { f2Set } from './handlers-f2';
import { f8Set } from './handlers-f8';
import { buildHandlers, route, type RecordedSet } from './routes';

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

const P = '/projects/:pid';

/** F1·F3 기록 세트 (F1 프로젝트; 6·7단계 기록도 같은 프로젝트에서 이어 기록함) */
const f1Set: RecordedSet = {
  name: 'F1·F3',
  projects: [PROJECT.id],
  routes: [
    route.get('/projects', () => reply(fx.projectsList)),
    route.post('/projects', () => reply(fx.projectCreate)),
    route.get('/templates', () => reply(fx67.templates as Recorded<JsonBodyType>)),
    route.get(P, () => HttpResponse.json(PROJECT)),
    route.patch(P, () => reply(fx.projectRename)),
    route.delete(P, () => reply(fx.projectDelete)),
    // 6·7단계 기록이 끝난 때의 작업 상태 (분석 표본 확정; 4~9단계 열림)
    route.get(`${P}/workspace`, () => reply(fx67.workspace as Recorded<JsonBodyType>)),
    route.post(`${P}/uploads`, () => reply(fx.upload)),
    route.get(`${P}/snapshots`, () => reply(fx.snapshotsList)),
    route.get(`${P}/snapshots/:sid`, ({ params }) => {
      const s = SNAPSHOTS[String(params.sid)];
      return s ? HttpResponse.json(s) : notFound();
    }),
    route.get(`${P}/snapshots/:sid/rows`, ({ params, request }) => {
      const all = ROWS[String(params.sid)];
      if (!all) return notFound();
      const url = new URL(request.url);
      const offset = Number(url.searchParams.get('offset') ?? '0');
      const limit = Number(url.searchParams.get('limit') ?? '100');
      return HttpResponse.json(slice(all, offset, limit));
    }),
    route.post(`${P}/snapshots/:sid/changes`, ({ params }) => {
      const next = NEXT_CHANGES[String(params.sid)] ?? fx.changesMerged;
      return reply(next as Recorded<JsonBodyType>);
    }),
    route.post(`${P}/snapshots/:sid/confirm-sample`, ({ params }) =>
      reply(params.sid === IDS.cleansing ? fx.confirmRefused : fx.confirmOk),
    ),
    route.get(`${P}/docs/:kind/versions`, ({ params }) =>
      HttpResponse.json({ ...fx.docVersionsMapping.body, kind: params.kind }),
    ),
    route.get(`${P}/docs/:kind`, () => reply(fx.docMappingMissing)),
    // 위 막대(비교 집단 선택기): 기록 끝의 계획과 확정 표본의 범주 빈도
    route.get(`${P}/plan`, () => reply(fx67.planGet as Recorded<JsonBodyType>)),
    route.get(`${P}/snapshots/:sid/categories`, ({ params }) =>
      params.sid === IDS.merged ? reply(fx67.categoriesSample as Recorded<JsonBodyType>) : notFound(),
    ),
  ],
};

export const handlers = [
  http.all(`${API}/*`, ({ request }) => {
    if (!authorized(request)) return reply(fx.errorUnauthorized);
    return undefined;
  }),
  ...buildHandlers(API, [f1Set, f2Set, f4Set, f8Set], notFound),
];

export const server = setupServer(...handlers);
