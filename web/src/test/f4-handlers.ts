// 8·9단계 msw 처리기: 실제 로컬 서버에서 합성 자료로 기록한 응답 (scripts/record-fixtures-f4.mjs, f4_*.json).
// 기록한 프로젝트 id 와 F1 고정 응답의 프로젝트 id 가 달라 경로의 프로젝트 id 는 보지 않는다.
// 시험마다 setF4(...) 로 계획 상태 등 "지금 서버 상태" 를 고른다.
import { http, HttpResponse, type JsonBodyType } from 'msw';
import type { Recorded } from './fixtures';

// src/test/server.ts 의 API 와 같은 주소 (server.ts 가 이 파일을 가져오므로 순환을 피해 따로 적음)
const API = 'http://localhost:3000/api/v1';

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
    if (!name.startsWith(prefix) || rec.status !== 200) continue;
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

export const f4Handlers = [
  http.get(`${API}/meta`, () => reply(f4('meta'))),
  http.get(`${API}/projects/:pid/workspace`, () => reply(f4(state.workspace))),
  http.put(`${API}/projects/:pid/workspace`, () => reply(f4(state.workspace))),
  http.get(`${API}/projects/:pid/snapshots/:sid/categories`, () => reply(f4('categories'))),
  http.get(`${API}/projects/:pid/plan`, () => reply(f4(state.plan))),
  http.post(`${API}/projects/:pid/plan`, () => reply(f4('plan_made'))),
  http.post(`${API}/projects/:pid/plan/run`, () => reply(f4('plan_run'))),
  http.get(`${API}/projects/:pid/plan/status`, () => reply(f4(state.status))),
  http.post(`${API}/projects/:pid/jobs/:jid/cancel`, () => reply(f4('job_cancel'))),
  http.get(`${API}/projects/:pid/runs/:rid/tables`, ({ params }) => {
    const rec = TABLES.get(String(params.rid));
    return rec
      ? reply(rec)
      : HttpResponse.json({ error: { code: 'not_found', message: '', detail: {} } }, { status: 404 });
  }),
  http.get(`${API}/projects/:pid/runs/:rid/spss-layout`, ({ params }) => {
    const rec = SPSS.get(String(params.rid));
    return rec ? reply(rec) : reply(f4('spss_missing'));
  }),
  http.get(`${API}/projects/:pid/runs/:rid`, ({ params }) => {
    const rec = RUNS.get(String(params.rid));
    return rec
      ? reply(rec)
      : HttpResponse.json({ error: { code: 'not_found', message: '', detail: {} } }, { status: 404 });
  }),
  http.post(`${API}/projects/:pid/hypotheses/evaluate`, () => reply(f4(state.evaluate))),
  http.post(`${API}/projects/:pid/hypotheses/:hid/override`, async ({ request }) => {
    const body = (await request.json()) as { reason?: string };
    return reply(f4((body.reason ?? '').trim() === '' ? 'override_reason_required' : 'override_ok'));
  }),
  http.get(`${API}/projects/:pid/docs/settings`, () => reply(f4(state.settings))),
  http.put(`${API}/projects/:pid/docs/settings`, () => reply(f4('settings_put'))),
  http.post(`${API}/projects/:pid/exports/report.docx`, () => download(state.report)),
  http.post(`${API}/projects/:pid/exports/report.xlsx`, () => download('export_report_xlsx')),
  http.post(`${API}/projects/:pid/exports/tables.docx`, () => download('export_tables_docx')),
  http.post(`${API}/projects/:pid/exports/tables.xlsx`, () => download('export_tables_xlsx')),
  http.post(`${API}/projects/:pid/exports/repro.zip`, () => download('export_repro')),
  http.get(`${API}/projects/:pid/snapshots/:sid/export.xlsx`, () => download('export_step_data')),
  http.post(`${API}/projects/:pid/exports/plan-repro.zip`, () => download('export_plan_repro')),
];
