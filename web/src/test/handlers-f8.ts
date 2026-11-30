// F8 기록 세트 (범주 병합 다시 정의): 실제 로컬 서버에서 합성 자료로 기록한 응답 (scripts/record-fixtures-f8.mjs,
// f8_*.json). F8 프로젝트(f8_project.json) 요청만 여기로 온다 (처리기는 src/test/routes.ts 가 한 벌로 만든다).
// 서버 상태(지금 스냅숏·작업 상태)는 받은 변경 요청에 따라 기록 순서대로 바뀐다:
//   used(첫 병합·확정·실행 끝) → 다시 정의 → redefined(재실행 필요) → 병합 풀기 → dropped
//   redefined 에서 되돌리기(원자료에 다시 정의를 뺀 목록) → undone(첫 정의로)
import { HttpResponse, type JsonBodyType } from 'msw';
import type { ChangeImpact, Project, SnapshotDetail } from '../api/types';
import type { Workspace } from '../api/types-workspace';
import { fx, type Recorded } from './fixtures';
import { notRecorded, route, type RecordedSet } from './routes';

const files = import.meta.glob<Recorded<JsonBodyType> & { request?: unknown }>('./fixtures/f8_*.json', {
  eager: true,
  import: 'default',
});

/** 기록 이름("impact_redefine") → 기록 (request = 기록할 때 보낸 요청 본문) */
export const f8fx: Record<string, Recorded<JsonBodyType> & { request?: unknown }> = Object.fromEntries(
  Object.entries(files).map(([path, rec]) => [path.replace(/^.*\/f8_/, '').replace(/\.json$/, ''), rec]),
);

export function f8(name: string): Recorded<JsonBodyType> & { request?: unknown } {
  const r = f8fx[name];
  if (!r) throw new Error(`기록 없음: ${name}`);
  return r;
}

export const PROJECT8 = f8('project').body as unknown as Project;
const snap = (name: string) => f8(name).body as unknown as SnapshotDetail;
export const IDS8 = {
  project: PROJECT8.id,
  merged: snap('snapshot_merged').snapshot.id,
  redefined: snap('snapshot_redefined').snapshot.id,
  dropped: snap('snapshot_dropped').snapshot.id,
  base: snap('snapshot_merged').base_snapshot_id,
};
export const impactOf = (name: string) => f8(name).body as unknown as ChangeImpact;

type Stage = 'used' | 'redefined' | 'dropped' | 'undone';
const STAGE: Record<Stage, { ws: string; snapshot: string; snapshots: string }> = {
  used: { ws: 'ws_used', snapshot: 'snapshot_merged', snapshots: 'snapshots_merged' },
  redefined: { ws: 'ws_redefined', snapshot: 'snapshot_redefined', snapshots: 'snapshots_redefined' },
  dropped: { ws: 'ws_dropped', snapshot: 'snapshot_dropped', snapshots: 'snapshots_redefined' },
  undone: { ws: 'ws_undone', snapshot: 'snapshot_undone', snapshots: 'snapshots_redefined' },
};

export interface F8Calls {
  impact: { sid: string; body: unknown }[];
  changes: { sid: string; body: unknown }[];
}

export const f8State: { stage: Stage } = { stage: 'used' };
export const f8Calls: F8Calls = { impact: [], changes: [] };

export function resetF8(): void {
  f8State.stage = 'used';
  f8Calls.impact = [];
  f8Calls.changes = [];
}

export function setF8Stage(stage: Stage): void {
  f8State.stage = stage;
}

const reply = (rec: Recorded<JsonBodyType>) => HttpResponse.json(rec.body, { status: rec.status });
const notFound = () => reply(fx.errorNotFound as Recorded<JsonBodyType>);

/** 같은 요청 본문인가 (기록할 때 보낸 것과) — 다르면 기록이 없는 요청 */
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

const SNAPSHOTS: Record<string, string> = {};
const CATEGORIES: Record<string, string> = {};

function index(): void {
  if (Object.keys(SNAPSHOTS).length > 0) return;
  // 스냅숏 id → 기록 (되돌린 뒤의 첫 정의 스냅숏은 merged 와 같은 id: 지금 단계로 고름)
  SNAPSHOTS[IDS8.redefined] = 'snapshot_redefined';
  SNAPSHOTS[IDS8.dropped] = 'snapshot_dropped';
  CATEGORIES[`${IDS8.merged}|30`] = 'categories_merged';
  CATEGORIES[`${IDS8.merged}|`] = 'categories_merged_default';
  CATEGORIES[`${IDS8.redefined}|30`] = 'categories_redefined';
  CATEGORIES[`${IDS8.dropped}|30`] = 'categories_dropped';
}

const P = '/projects/:pid';

const f8Routes = [
  route.get(P, () => reply(f8('project'))),
  route.get(`${P}/workspace`, () => reply(f8(STAGE[f8State.stage].ws))),
  route.get(`${P}/snapshots`, () => reply(f8(STAGE[f8State.stage].snapshots))),
  route.get(`${P}/snapshots/:sid`, ({ params }) => {
    index();
    const sid = String(params.sid);
    if (sid === IDS8.merged)
      return reply(f8(f8State.stage === 'undone' ? 'snapshot_undone' : 'snapshot_merged'));
    const name = SNAPSHOTS[sid];
    return name ? reply(f8(name)) : notFound();
  }),
  route.get(`${P}/snapshots/:sid/categories`, ({ params, request }) => {
    index();
    const t = new URL(request.url).searchParams.get('threshold');
    const name = CATEGORIES[`${String(params.sid)}|${t ?? ''}`];
    return name ? reply(f8(name)) : notFound();
  }),
  route.post(`${P}/snapshots/:sid/changes/impact`, async ({ params, request }) => {
    const sid = String(params.sid);
    const body = await request.json();
    f8Calls.impact.push({ sid, body });
    for (const name of ['impact_redefine', 'impact_drop']) {
      const rec = f8(name);
      const at = name === 'impact_redefine' ? IDS8.merged : IDS8.redefined;
      if (sid === at && same(body, rec.request)) return reply(rec);
    }
    return notRecorded('F8', `POST impact ${JSON.stringify(body)}`);
  }),
  route.post(`${P}/snapshots/:sid/changes`, async ({ params, request }) => {
    const sid = String(params.sid);
    const body = await request.json();
    f8Calls.changes.push({ sid, body });
    const steps: [string, string, Stage][] = [
      ['changes_redefined', IDS8.merged, 'redefined'],
      ['changes_dropped', IDS8.redefined, 'dropped'],
      ['changes_undone', IDS8.base, 'undone'],
    ];
    for (const [name, at, next] of steps) {
      const rec = f8(name);
      if (sid === at && same(body, rec.request)) {
        f8State.stage = next;
        return reply(rec);
      }
    }
    return notRecorded('F8', `POST changes ${JSON.stringify(body)}`);
  }),
  route.get(`${P}/plan`, () => reply(f8('plan_get'))),
];

/** F8 기록 세트 (F8 프로젝트 하나) */
export const f8Set: RecordedSet = { name: 'F8', projects: [IDS8.project], routes: f8Routes };

export function workspaceOf(stage: Stage): Workspace {
  return f8(STAGE[stage].ws).body as unknown as Workspace;
}
