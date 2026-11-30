// F2 기록 세트의 경로 표 (처리기는 src/test/routes.ts 가 한 벌로 만든다). 응답은 모두 실제 서버에서 기록한
// 것이고, 여기서는 요청에 맞는 기록을 고르기만 한다.
// - F2 프로젝트(IDS2.project) 요청만 여기로 온다.
// - 작업 상태·문서처럼 시험마다 다른 상태는 f2State 로 정하고, 보낸 요청은 f2Calls 에 모은다.
import { HttpResponse, type JsonBodyType } from 'msw';
import type { RowsPage } from '../api/types';
import type { AnalysisRequest } from '../api/types-analysis';
import type { Workspace } from '../api/types-workspace';
import { fx, type Recorded } from './fixtures';
import { fx2, IDS2 } from './fixtures-f2';
import { route, type RecordedSet } from './routes';

const P = '/projects/:pid';

const reply = (rec: Recorded<unknown>) => HttpResponse.json(rec.body as JsonBodyType, { status: rec.status });
const notFound = () => reply(fx.errorNotFound);

export interface F2State {
  workspace: Recorded<Workspace>;
  mappingDoc: Recorded<unknown>;
  mappingVersions: Recorded<unknown>;
  mappingPut: Recorded<unknown>;
  measurementDoc: Recorded<unknown>;
  measurementPut: Recorded<unknown>;
  /** 확정 전 작업 상태 (measurement_draft) */
  draftDoc: Recorded<unknown>;
  /** 같은 요청을 두 번째로 넣을 때의 응답 (작업 없이 끝난 실행) — 기록한 efa_x 만 */
  resubmit: boolean;
}

export interface F2Calls {
  workspacePut: unknown[];
  changes: { sid: string; body: unknown }[];
  docPut: { kind: string; body: unknown }[];
  analyses: { id: string; request: AnalysisRequest }[];
  suggest: { run_id: string; thresholds?: Record<string, number> }[];
  cancel: string[];
  jobGets: string[];
}

function initialState(): F2State {
  return {
    workspace: fx2.wsRemarked,
    mappingDoc: fx2.docMappingMissing,
    mappingVersions: fx2.mappingVersionsEmpty,
    mappingPut: fx2.mappingPut,
    measurementDoc: fx2.docMappingMissing,
    measurementPut: fx2.measurementPut,
    draftDoc: fx2.measurementDraftMissing,
    resubmit: false,
  };
}

function emptyCalls(): F2Calls {
  return { workspacePut: [], changes: [], docPut: [], analyses: [], suggest: [], cancel: [], jobGets: [] };
}

export const f2State: F2State = initialState();
export const f2Calls: F2Calls = emptyCalls();

/** 시험마다 처음 상태로 (setup.ts 의 afterEach). */
export function resetF2(): void {
  Object.assign(f2State, initialState());
  Object.assign(f2Calls, emptyCalls());
}

export function useF2(patch: Partial<F2State>): void {
  Object.assign(f2State, patch);
}

const SNAPSHOTS: Record<string, Recorded<unknown>> = {
  [IDS2.raw]: fx2.snapshotRaw,
  [IDS2.roles]: fx2.snapshotRoles,
  [IDS2.cleansing]: fx2.snapshotCleansing,
  [IDS2.fixed]: fx2.snapshotFixed,
  [IDS2.merged]: fx2.snapshotMerged,
  [IDS2.text]: fx2.snapshotText,
};

/**
 * 행: F2 스냅숏과 내용 해시가 같은 F1 기록 행을 쓴다 (같은 자료·같은 작업; 해시 일치는 시험으로 확인).
 * (행 기록 ~170KB 를 다시 싣지 않으려고)
 */
export const ROWS2: Record<string, RowsPage> = {
  [IDS2.raw]: fx.rowsRoles.body,
  [IDS2.roles]: fx.rowsRoles.body,
  [IDS2.cleansing]: fx.rowsCleansing.body,
  [IDS2.merged]: fx.rowsMerged.body,
};

const NEXT_CHANGES: Record<string, Recorded<unknown>> = {
  [IDS2.raw]: fx2.changesRoles,
  [IDS2.roles]: fx2.changesCleansing,
  [IDS2.cleansing]: fx2.changesFixed,
  [IDS2.fixed]: fx2.changesMerged,
  [IDS2.merged]: fx2.changesText,
};

const PROFILES: Record<string, Recorded<unknown>> = {
  [`${IDS2.cleansing}|xa1`]: fx2.profileXa1,
  [`${IDS2.cleansing}|gender`]: fx2.profileGenderCleansing,
  [`${IDS2.merged}|gender`]: fx2.profileGender,
};

// F7: 클린징 카드 격자의 프로파일 쪽 (offset 만 봄; 화면의 쪽 크기 60 으로 기록)
const PROFILE_PAGES: Record<string, Recorded<unknown>> = {
  [`${IDS2.cleansing}|0`]: fx2.profilePageCleansing,
  [`${IDS2.fixed}|0`]: fx2.profilePageFixed,
  [`${IDS2.merged}|0`]: fx2.profilePageMerged,
};

const CATEGORIES: Record<string, Recorded<unknown>> = {
  [`${IDS2.fixed}|30`]: fx2.categoriesFixed,
  [`${IDS2.merged}|30`]: fx2.categoriesMerged,
  [`${IDS2.merged}|15`]: fx2.categoriesMergedT15,
  [`${IDS2.text}|30`]: fx2.categoriesText,
  // 기준 없이 (서버 기본값) — 위 막대의 비교 집단 선택기
  [`${IDS2.merged}|`]: fx2.categoriesSample,
};

const CODES: Record<string, Recorded<unknown>> = {
  [`${IDS2.text}|agegrp`]: fx2.codeSuggestionText,
  [`${IDS2.merged}|gender`]: fx2.codeSuggestionNumeric,
};

// ---- 분석: 요청 내용 → 기록 이름 ----
interface RunFixtures {
  submit: Recorded<unknown>;
  tables: Recorded<unknown>;
  jobs: Recorded<unknown>[];
  suggest?: Recorded<unknown>;
}

const RUNS: Record<string, RunFixtures> = {
  efa_x: {
    submit: fx2.efaXSubmit,
    tables: fx2.efaXTables,
    jobs: [fx2.efaXJobQueued, fx2.efaXJobDone],
    suggest: fx2.efaXSuggest,
  },
  efa_x_ex: {
    submit: fx2.efaXExSubmit,
    tables: fx2.efaXExTables,
    jobs: [fx2.efaXExJobDone],
    suggest: fx2.efaXExSuggest,
  },
  efa_x_k2: {
    submit: fx2.efaXK2Submit,
    tables: fx2.efaXK2Tables,
    jobs: [fx2.efaXK2JobDone],
    suggest: fx2.efaXK2Suggest,
  },
  efa_m: {
    submit: fx2.efaMSubmit,
    tables: fx2.efaMTables,
    jobs: [fx2.efaMJobDone],
    suggest: fx2.efaMSuggest,
  },
  efa_w: {
    submit: fx2.efaWSubmit,
    tables: fx2.efaWTables,
    jobs: [fx2.efaWJobDone],
    suggest: fx2.efaWSuggest,
  },
  efa_y: {
    submit: fx2.efaYSubmit,
    tables: fx2.efaYTables,
    jobs: [fx2.efaYJobDone],
    suggest: fx2.efaYSuggest,
  },
  cancel: { submit: fx2.cancelSubmit, tables: fx.errorNotFound, jobs: [fx2.cancelJobQueued] },
  rel_xa: { submit: fx2.relXaSubmit, tables: fx2.relXaTables, jobs: [fx2.relXaJobDone] },
  rel_xb: { submit: fx2.relXbSubmit, tables: fx2.relXbTables, jobs: [fx2.relXbJobDone] },
  rel_xc: { submit: fx2.relXcSubmit, tables: fx2.relXcTables, jobs: [fx2.relXcJobDone] },
  rel_xc_ex: { submit: fx2.relXcExSubmit, tables: fx2.relXcExTables, jobs: [fx2.relXcExJobDone] },
  rel_x: { submit: fx2.relXSubmit, tables: fx2.relXTables, jobs: [fx2.relXJobDone] },
  rel_x_ex: { submit: fx2.relXExSubmit, tables: fx2.relXExTables, jobs: [fx2.relXExJobDone] },
  rel_m: { submit: fx2.relMSubmit, tables: fx2.relMTables, jobs: [fx2.relMJobDone] },
  rel_w: { submit: fx2.relWSubmit, tables: fx2.relWTables, jobs: [fx2.relWJobDone] },
  rel_y: { submit: fx2.relYSubmit, tables: fx2.relYTables, jobs: [fx2.relYJobDone] },
  harman: { submit: fx2.harmanSubmit, tables: fx2.harmanTables, jobs: [fx2.harmanJobDone] },
};

const X_ITEMS = ['xa1', 'xa2', 'xa3', 'xa4', 'xb1', 'xb2', 'xb3', 'xb4', 'xc1', 'xc2', 'xc3'];

/** 기록 스크립트가 넣은 요청과 같은 요청이면 그 기록 이름. */
export function runNameFor(req: AnalysisRequest): string | null {
  const items = (req.items as string[] | undefined) ?? [];
  const k = items.join(',');
  if (req.type === 'factor') {
    if (k === X_ITEMS.join(',')) {
      if (req.mineigen === 1) return 'efa_x';
      if (req.mineigen === 1.5) return 'cancel';
      if (req.factors === 2) return 'efa_x_k2';
      return null;
    }
    if (k === X_ITEMS.filter((i) => i !== 'xc3').join(',') && req.mineigen === 1) return 'efa_x_ex';
    if (k === 'm1,m2,m3,m4,m5' && req.mineigen === 1) return 'efa_m';
    if (k === 'w1,w2,w3,w4' && req.mineigen === 1) return 'efa_w';
    if (k === 'y1,y2,y3,y4,y5' && req.mineigen === 1) return 'efa_y';
    return null;
  }
  if (req.type === 'reliability') {
    const name = String(req.scale_name);
    const base = `rel_${name.toLowerCase()}`;
    const ex = !items.includes('xc3') && (name === 'xc' || name === 'X');
    return `${base}${ex ? '_ex' : ''}` in RUNS ? `${base}${ex ? '_ex' : ''}` : null;
  }
  if (req.type === 'harman') return 'harman';
  return null;
}

const byRun = new Map<string, RunFixtures>();
const byJob = new Map<string, RunFixtures>();
for (const f of Object.values(RUNS)) {
  const s = f.submit.body as { run_id: string; job_id: string | null };
  byRun.set(s.run_id, f);
  if (s.job_id) byJob.set(s.job_id, f);
}
const jobPolls = new Map<string, number>();

const f2Routes = [
  route.get(`/meta`, () => reply(fx2.meta)),
  route.get(P, () => reply(fx2.project)),
  route.get(`${P}/workspace`, () => reply(f2State.workspace)),
  route.put(`${P}/workspace`, async ({ request }) => {
    const body = (await request.json()) as { current_snapshot_id?: string; steps?: Record<string, unknown> };
    f2Calls.workspacePut.push(body);
    const rec = body.current_snapshot_id
      ? fx2.wsPutCurrent
      : body.steps?.['1']
        ? fx2.wsPutStep1
        : f2State.workspace.body.confirmed_sample
          ? fx2.wsRemarked
          : fx2.wsPutStep2;
    f2State.workspace = rec;
    return reply(rec);
  }),
  route.get(`${P}/uploads`, () => reply(fx2.uploads)),
  route.get(`${P}/uploads/:uid`, ({ params }) =>
    params.uid === IDS2.upload ? reply(fx2.uploadDetail) : notFound(),
  ),
  route.post(`${P}/uploads`, () => reply(fx2.upload)),
  route.get(`${P}/plan`, () => reply(fx2.planMissing)),
  route.post(`${P}/mapping/suggest`, () => reply(fx2.mappingSuggest)),
  route.get(`${P}/docs/mapping/export.xlsx`, () => {
    const h: Record<string, string> = {};
    for (const [k, v] of Object.entries(fx2.mappingExport.headers)) if (v !== null) h[k] = v;
    return new HttpResponse(new Uint8Array([0x50, 0x4b, 0x03, 0x04]), { status: 200, headers: h });
  }),
  route.get(`${P}/snapshots`, () => reply(fx2.snapshots)),
  route.get(`${P}/snapshots/:sid`, ({ params }) => {
    const s = SNAPSHOTS[String(params.sid)];
    return s ? reply(s) : notFound();
  }),
  route.get(`${P}/snapshots/:sid/rows`, ({ params, request }) => {
    const all = ROWS2[String(params.sid)];
    if (!all) return notFound();
    const url = new URL(request.url);
    const offset = Number(url.searchParams.get('offset') ?? '0');
    const limit = Number(url.searchParams.get('limit') ?? '100');
    return HttpResponse.json({ ...all, offset, limit, rows: all.rows.slice(offset, offset + limit) });
  }),
  route.get(`${P}/snapshots/:sid/profile`, ({ params, request }) => {
    const url = new URL(request.url);
    const col = url.searchParams.get('column');
    const rec =
      col === null
        ? PROFILE_PAGES[`${String(params.sid)}|${url.searchParams.get('offset') ?? '0'}`]
        : PROFILES[`${String(params.sid)}|${col}`];
    return rec ? reply(rec) : notFound();
  }),
  route.get(`${P}/snapshots/:sid/categories`, ({ params, request }) => {
    const t = new URL(request.url).searchParams.get('threshold');
    const rec = CATEGORIES[`${String(params.sid)}|${t ?? ''}`];
    return rec ? reply(rec) : notFound();
  }),
  route.get(`${P}/snapshots/:sid/code-suggestion`, ({ params, request }) => {
    const col = new URL(request.url).searchParams.get('column');
    const rec = CODES[`${String(params.sid)}|${col ?? ''}`];
    return rec ? reply(rec) : notFound();
  }),
  route.post(`${P}/snapshots/:sid/changes`, async ({ params, request }) => {
    const sid = String(params.sid);
    f2Calls.changes.push({ sid, body: await request.json() });
    return reply(NEXT_CHANGES[sid] ?? fx2.changesText);
  }),
  route.post(`${P}/snapshots/:sid/confirm-sample`, ({ params }) =>
    reply(params.sid === IDS2.cleansing ? fx2.confirmRefused : fx2.confirmOk),
  ),
  route.get(`${P}/snapshots/:sid/export.xlsx`, () => new HttpResponse(new Blob(['x']), { status: 200 })),
  // ---- 문서 ----
  route.get(`${P}/docs/:kind/versions`, ({ params }) => {
    const kind = String(params.kind);
    if (kind === 'mapping') return reply(f2State.mappingVersions);
    if (kind === 'measurement') return reply(fx2.measurementVersionsEmpty);
    return notFound();
  }),
  route.get(`${P}/docs/:kind`, ({ params, request }) => {
    const kind = String(params.kind);
    if (kind === 'mapping')
      return new URL(request.url).searchParams.get('version') === '1'
        ? reply(fx2.mappingDocV1)
        : reply(f2State.mappingDoc);
    if (kind === 'measurement') return reply(f2State.measurementDoc);
    if (kind === 'measurement_draft') return reply(f2State.draftDoc);
    return notFound();
  }),
  route.put(`${P}/docs/:kind`, async ({ params, request }) => {
    const kind = String(params.kind);
    f2Calls.docPut.push({ kind, body: ((await request.json()) as { body: unknown }).body });
    const rec =
      kind === 'measurement'
        ? f2State.measurementPut
        : kind === 'measurement_draft'
          ? fx2.measurementDraftPut
          : f2State.mappingPut;
    // 저장이 받아들여지면 그 뒤 GET 은 서버처럼 저장된 문서 (기록한 GET 응답)
    if (rec.status === 200 && kind === 'measurement') f2State.measurementDoc = fx2.measurementDoc;
    if (rec.status === 200 && kind === 'mapping' && rec === fx2.mappingPut)
      f2State.mappingDoc = fx2.mappingDoc;
    if (rec.status === 200 && kind === 'mapping' && rec === fx2.mappingPutColumns)
      f2State.mappingDoc = fx2.mappingDocColumns;
    return reply(rec);
  }),
  // ---- 분석 ----
  route.post(`${P}/analyses`, async ({ request }) => {
    const body = (await request.json()) as { analysis: { id: string; request: AnalysisRequest } };
    f2Calls.analyses.push({ id: body.analysis.id, request: body.analysis.request });
    const name = runNameFor(body.analysis.request);
    if (name === null) return reply(fx.errorNotFound);
    if (name === 'efa_x' && f2State.resubmit) return reply(fx2.efaXResubmit);
    return reply(RUNS[name]!.submit);
  }),
  route.get(`${P}/jobs/:jid`, ({ params }) => {
    const jid = String(params.jid);
    f2Calls.jobGets.push(jid);
    const f = byJob.get(jid);
    if (!f) return notFound();
    const n = jobPolls.get(jid) ?? 0;
    jobPolls.set(jid, n + 1);
    return reply(f.jobs[Math.min(n, f.jobs.length - 1)]!);
  }),
  route.post(`${P}/jobs/:jid/cancel`, ({ params }) => {
    f2Calls.cancel.push(String(params.jid));
    return reply(fx2.jobCancel);
  }),
  route.get(`${P}/runs/:rid/tables`, ({ params }) => {
    const f = byRun.get(String(params.rid));
    return f ? reply(f.tables) : notFound();
  }),
  route.post(`${P}/efa/suggest`, async ({ request }) => {
    const body = (await request.json()) as { run_id: string; thresholds?: Record<string, number> };
    f2Calls.suggest.push(body);
    const f = byRun.get(body.run_id);
    if (!f?.suggest) return notFound();
    const c = body.thresholds?.communality;
    if (f === RUNS.efa_x && c !== undefined && c > 0.7) return reply(fx2.efaXSuggestError);
    if (f === RUNS.efa_x && c === 0.7) return reply(fx2.efaXSuggestStrict);
    return reply(f.suggest);
  }),
];

/** F2 기록 세트 (F2 프로젝트 하나) */
export const f2Set: RecordedSet = { name: 'F2', projects: [IDS2.project], routes: f2Routes };

export function resetJobPolls(): void {
  jobPolls.clear();
}
