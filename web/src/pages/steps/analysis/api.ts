// 8·9단계 API 호출 (모두 src/api/client.ts 의 send/requestJson 을 지난다: 토큰 머리글·오류 형식 한 곳).
import { filenameFrom, requestJson, send, type Download } from '../../../api/client';
import type { DocKind } from '../../../api/types';
import type {
  CategoryList,
  Doc,
  DocPutResult,
  Evaluation,
  Job,
  Meta,
  PlanDoc,
  PlanRunRequest,
  PlanRunResult,
  PlanSettingsBody,
  PlanStatus,
  ReportRequest,
  RunDetail,
  RunTables,
  ServerWorkspace,
  SettingsBody,
  SpssLayoutResponse,
} from './types';

const p = encodeURIComponent;
const P = (pid: string) => `/projects/${p(pid)}`;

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

export const f4api = {
  meta: () => requestJson<Meta>('GET', '/meta'),
  workspace: (pid: string) => requestJson<ServerWorkspace>('GET', `${P(pid)}/workspace`),
  markStep: (pid: string, step: string, done: boolean) =>
    requestJson<ServerWorkspace>('PUT', `${P(pid)}/workspace`, { json: { steps: { [step]: { done } } } }),
  categories: (pid: string, sid: string) =>
    requestJson<CategoryList>('GET', `${P(pid)}/snapshots/${p(sid)}/categories`),

  getPlan: (pid: string) => requestJson<PlanDoc>('GET', `${P(pid)}/plan`),
  makePlan: (pid: string, settings: Partial<PlanSettingsBody>) =>
    requestJson<DocPutResult & PlanDoc>('POST', `${P(pid)}/plan`, { json: { settings } }),
  runPlan: (pid: string, body: PlanRunRequest) =>
    requestJson<PlanRunResult>('POST', `${P(pid)}/plan/run`, { json: body }),
  planStatus: (pid: string) => requestJson<PlanStatus>('GET', `${P(pid)}/plan/status`),
  cancelJob: (pid: string, jobId: string) => requestJson<Job>('POST', `${P(pid)}/jobs/${p(jobId)}/cancel`),

  run: (pid: string, rid: string) => requestJson<RunDetail>('GET', `${P(pid)}/runs/${p(rid)}`),
  runTables: (pid: string, rid: string) => requestJson<RunTables>('GET', `${P(pid)}/runs/${p(rid)}/tables`),
  spssLayout: (pid: string, rid: string) =>
    requestJson<SpssLayoutResponse>('GET', `${P(pid)}/runs/${p(rid)}/spss-layout`),

  evaluate: (pid: string) => requestJson<Evaluation>('POST', `${P(pid)}/hypotheses/evaluate`, { json: {} }),
  override: (pid: string, hid: string, status: string, reason: string) =>
    requestJson<DocPutResult>('POST', `${P(pid)}/hypotheses/${p(hid)}/override`, {
      json: { status, reason },
    }),

  getDoc: (pid: string, kind: DocKind) => requestJson<Doc>('GET', `${P(pid)}/docs/${p(kind)}`),
  putSettings: (pid: string, body: SettingsBody) =>
    requestJson<DocPutResult>('PUT', `${P(pid)}/docs/settings`, { json: { body } }),

  exportReport: (pid: string, format: 'docx' | 'xlsx', body: ReportRequest) =>
    postDownload(`${P(pid)}/exports/report.${format}`, body, `analysis03-report.${format}`),
  exportTables: (pid: string, format: 'docx' | 'xlsx', runIds: string[]) =>
    postDownload(`${P(pid)}/exports/tables.${format}`, { run_ids: runIds }, `analysis03-tables.${format}`),
  exportRepro: (pid: string, runIds: string[]) =>
    postDownload(`${P(pid)}/exports/repro.zip`, { run_ids: runIds }, 'analysis03-repro.zip'),
  exportPlanRepro: (pid: string) =>
    postDownload(`${P(pid)}/exports/plan-repro.zip`, undefined, 'analysis03-plan-repro.zip'),
};
