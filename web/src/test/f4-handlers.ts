// F4 기록 세트(8·9단계)의 경로 표: 실제 로컬 서버에서 합성 자료로 기록한 응답 (scripts/record-fixtures-f4.mjs,
// f4_*.json). F4 프로젝트(f4_project.json) 요청만 여기로 온다 (처리기는 src/test/routes.ts 가 한 벌로 만든다).
// 시험마다 setF4(...) 로 계획 상태 등 "지금 서버 상태" 를 고른다.
import { HttpResponse, type JsonBodyType } from 'msw';
import type { Project } from '../api/types';
import type { Recorded } from './fixtures';
import { notRecorded, route, type RecordedSet } from './routes';

const files = import.meta.glob<Recorded<JsonBodyType>>('./fixtures/f4_*.json', {
  eager: true,
  import: 'default',
});

/** 기록 이름("plan_status_done") → 기록 */
export const f4fx: Record<string, Recorded<JsonBodyType>> = Object.fromEntries(
  Object.entries(files).map(([path, rec]) => [path.replace(/^.*\/f4_/, '').replace(/\.json$/, ''), rec]),
);

export function f4(name: string): Recorded<JsonBodyType> {
  const r = f4fx[name];
  if (!r) throw new Error(`기록 없음: ${name}`);
  return r;
}

export function f4body<T>(name: string): T {
  return f4(name).body as T;
}

function reply(rec: Recorded<JsonBodyType>) {
  return HttpResponse.json(rec.body, { status: rec.status });
}

/** run_id → 기록 이름 (tables_*, run_*, spss_*) */
function byRunId(prefix: string): Map<string, Recorded<JsonBodyType>> {
  const out = new Map<string, Recorded<JsonBodyType>>();
  for (const [name, rec] of Object.entries(f4fx)) {
    if (!name.startsWith(prefix) || name.endsWith('_compare') || rec.status !== 200) continue;
    const body = rec.body as { run_id?: string; run?: { id: string } };
    const rid = body.run_id ?? body.run?.id;
    if (rid) out.set(rid, rec);
  }
  return out;
}

const TABLES = byRunId('tables_');
const RUNS = byRunId('run_');
const SPSS = byRunId('spss_');

export interface F4State {
  workspace: string;
  plan: string;
  status: string;
  evaluate: string;
  settings: string;
  /** report.docx 내려받기 기록 */
  report: string;
}

const DEFAULT_STATE: F4State = {
  workspace: 'workspace_done',
  plan: 'plan_get',
  status: 'plan_status_done',
  evaluate: 'evaluate',
  settings: 'settings_missing',
  report: 'export_report_docx',
};

let state: F4State = { ...DEFAULT_STATE };

/** 지금 서버 상태 고르기 (시험 사이에 resetF4 로 되돌림). */
export function setF4(next: Partial<F4State>): void {
  state = { ...state, ...next };
}

export function resetF4(): void {
  state = { ...DEFAULT_STATE };
}

/** 기록한 머리글로 내려받기 응답을 만든다 (본문은 작은 가짜 바이트; 기록은 크기·머리글만 남김). */
function download(name: string) {
  const rec = f4(name) as Recorded<JsonBodyType> & { headers?: Record<string, string | null> };
  if (rec.status !== 200) return reply(rec);
  const headers: Record<string, string> = {};
  for (const [k, v] of Object.entries(rec.headers ?? {})) if (v !== null) headers[k] = v;
  return new HttpResponse(new Uint8Array([0x50, 0x4b, 0x03, 0x04]), { status: 200, headers });
}

/** F4 가 기록한 프로젝트 */
export const PROJECT4 = f4body<Project>('project');

const P = '/projects/:pid';
/** F4 의 확정 표본 스냅숏 (= 지금 스냅숏) */
const SAMPLE_ID = f4body<{ snapshot: { id: string } }>('snapshot_sample').snapshot.id;

const f4Routes = [
  route.get(P, () => reply(f4('project'))),
  route.get(`${P}/workspace`, () => reply(f4(state.workspace))),
  route.put(`${P}/workspace`, () => reply(f4(state.workspace))),
  route.get(`${P}/snapshots/:sid/categories`, () => reply(f4('categories'))),
  route.get(`${P}/snapshots`, () => reply(f4('snapshots'))),
  route.get(`${P}/snapshots/:sid`, ({ params }) =>
    params.sid === SAMPLE_ID
      ? reply(f4('snapshot_sample'))
      : notRecorded('F4', `snapshot ${String(params.sid)}`),
  ),
  route.get(`${P}/plan`, () => reply(f4(state.plan))),
  route.post(`${P}/plan`, () => reply(f4('plan_made'))),
  route.post(`${P}/plan/run`, () => reply(f4('plan_run'))),
  route.get(`${P}/plan/status`, () => reply(f4(state.status))),
  route.post(`${P}/jobs/:jid/cancel`, () => reply(f4('job_cancel'))),
  route.get(`${P}/plan/analyses/:aid/tables`, ({ params }) => {
    const rec = f4fx[`group_tables_${String(params.aid)}`];
    return rec ? reply(rec) : notRecorded('F4', `group tables ${String(params.aid)}`);
  }),
  route.get(`${P}/plan/runs`, ({ request }) => {
    const id = new URL(request.url).searchParams.get('analysis_id') ?? '';
    const rec = f4fx[`plan_runs_${id}`];
    return rec ? reply(rec) : notRecorded('F4', `plan/runs ${id}`);
  }),
  route.get(`${P}/runs/:rid/spss-layout.xlsx`, () => download('export_spss_xlsx')),
  route.get(`${P}/runs/:rid/tables`, ({ params, request }) => {
    const to = new URL(request.url).searchParams.get('compare_to');
    if (to !== null) {
      const cmp = f4('tables_A001_v2_compare');
      return (cmp.body as { run_id: string }).run_id === String(params.rid)
        ? reply(cmp)
        : notRecorded('F4', `tables compare_to ${to}`);
    }
    const rec = TABLES.get(String(params.rid));
    return rec
      ? reply(rec)
      : HttpResponse.json({ error: { code: 'not_found', message: '', detail: {} } }, { status: 404 });
  }),
  route.get(`${P}/runs/:rid/spss-layout`, ({ params }) => {
    const rec = SPSS.get(String(params.rid));
    return rec ? reply(rec) : reply(f4('spss_missing'));
  }),
  route.get(`${P}/runs/:rid`, ({ params }) => {
    const rec = RUNS.get(String(params.rid));
    return rec
      ? reply(rec)
      : HttpResponse.json({ error: { code: 'not_found', message: '', detail: {} } }, { status: 404 });
  }),
  route.post(`${P}/hypotheses/evaluate`, () => reply(f4(state.evaluate))),
  route.post(`${P}/hypotheses/:hid/override`, async ({ request }) => {
    const body = (await request.json()) as { reason?: string };
    return reply(f4((body.reason ?? '').trim() === '' ? 'override_reason_required' : 'override_ok'));
  }),
  route.get(`${P}/docs/:kind`, ({ params }) =>
    params.kind === 'settings'
      ? reply(f4(state.settings))
      : notRecorded('F4', `GET docs/${String(params.kind)}`),
  ),
  route.put(`${P}/docs/:kind`, ({ params }) =>
    params.kind === 'settings'
      ? reply(f4('settings_put'))
      : notRecorded('F4', `PUT docs/${String(params.kind)}`),
  ),
  route.post(`${P}/exports/report.docx`, () => download(state.report)),
  route.post(`${P}/exports/report.xlsx`, () => download('export_report_xlsx')),
  route.post(`${P}/exports/tables.docx`, () => download('export_tables_docx')),
  route.post(`${P}/exports/tables.xlsx`, () => download('export_tables_xlsx')),
  route.post(`${P}/exports/repro.zip`, () => download('export_repro')),
  route.get(`${P}/snapshots/:sid/export.xlsx`, () => download('export_step_data')),
  route.post(`${P}/exports/plan-repro.zip`, () => download('export_plan_repro')),
];

/** F4 기록 세트 (F4 프로젝트 하나) */
export const f4Set: RecordedSet = { name: 'F4', projects: [PROJECT4.id], routes: f4Routes };
