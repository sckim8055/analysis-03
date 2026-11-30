// F8 고정 응답 기록 (범주 병합 다시 정의: 지금 병합 → 영향 목록 → 다시 정의 → 재실행 필요, 병합 풀기, 되돌리기).
// 합성 자료 golden/synthetic/s1/syn_a.sav 만 쓴다. 파일 이름은 f8_ 로 시작한다 (다른 기록 세트는 건드리지 않음).
// 분석을 끝까지 돌리므로 워커도 띄워야 한다.
//
// 사용: 서버(python -m server)와 워커(python -m server.worker)를 띄운 셸에서
//   ANALYSIS03_LAUNCH_URL='<서버가 출력한 주소 전체>' node scripts/record-fixtures-f8.mjs
// (npm run fixtures:record 가 마지막에 이 스크립트도 부른다 — 그때는 이미 바꾼 토큰 ANALYSIS03_TOKEN 을 쓴다.)
// 코드·토큰은 환경 변수와 메모리에만 두고 파일에 쓰지 않는다. 기록 후 응답 본문에 토큰·코드가 없는지 검사하고,
// 만든 프로젝트는 지운다.
//
// 화면이 보낼 작업(변경 목록)은 여기서 손으로 적는다. 화면 시험은 화면이 만든 요청 본문이 이 기록의 요청 본문과
// 같은지 확인한다 (기록 파일의 request 필드).
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { obtainToken } from './session.mjs';

const BASE = (process.env.ANALYSIS03_API || 'http://127.0.0.1:8765') + '/api/v1';
let TOKEN = process.env.ANALYSIS03_TOKEN || '';
let CODE = null;
if (!TOKEN) {
  try {
    ({ token: TOKEN, code: CODE } = await obtainToken(BASE));
  } catch (err) {
    console.error(String(err.message));
    process.exit(2);
  }
}
const SAV = new URL('../../golden/synthetic/s1/syn_a.sav', import.meta.url);
const OUT = new URL('../src/test/fixtures/', import.meta.url);
const written = [];

async function call(method, path, body) {
  const headers = { Authorization: `Bearer ${TOKEN}` };
  let payload;
  if (body instanceof FormData) {
    payload = body;
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  } else if (method !== 'GET') {
    headers['Content-Type'] = 'application/json';
  }
  const res = await fetch(BASE + path, { method, headers, body: payload });
  return { status: res.status, body: await res.json() };
}

async function save(name, rec) {
  const text = JSON.stringify(rec, null, 2) + '\n';
  if (text.includes(TOKEN)) throw new Error(`토큰이 고정 응답에 들어감: ${name}`);
  if (CODE && text.includes(CODE)) throw new Error(`실행 코드가 고정 응답에 들어감: ${name}`);
  await writeFile(new URL(`f8_${name}.json`, OUT), text, 'utf8');
  written.push(name);
  return rec.body;
}

function must(rec, status, what) {
  if (rec.status !== status) throw new Error(`${what}: HTTP ${rec.status} ${JSON.stringify(rec.body)}`);
  return rec.body;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function drain(P) {
  for (let i = 0; i < 600; i += 1) {
    const st = must(await call('GET', `${P}/plan/status`), 200, 'plan status');
    if (st.analyses.every((a) => ['done', 'failed', 'not_run'].includes(a.status))) return st;
    await sleep(500);
  }
  throw new Error('분석이 끝나지 않음');
}

await mkdir(OUT, { recursive: true });
const project = must(await call('POST', '/projects', { name: '합성 예제 F8 (syn_a)' }), 201, 'create');
await save('project', { status: 201, body: project });
const pid = project.id;
const P = `/projects/${pid}`;

// ---- 1~2. 업로드·역할 (제안 그대로) + region 값 라벨 (합성 이름) ----
const form = new FormData();
form.append('file', new Blob([await readFile(SAV)]), 'syn_a.sav');
const up = must(await call('POST', `${P}/uploads`, form), 201, 'upload');
const ops = [];
for (const [column, s] of Object.entries(up.structure.suggested_roles)) {
  ops.push({ op: 'set_role', params: { column, role: s.role } });
  if (s.role === 'item') {
    ops.push({ op: 'set_scale', params: { column, scale_min: s.scale_min, scale_max: s.scale_max } });
  }
}
ops.push({
  op: 'set_value_labels',
  params: { column: 'region', labels: { 1: '권역1', 2: '권역2', 3: '권역3', 4: '권역4' } },
});
const s1 = must(
  await call('POST', `${P}/snapshots/${up.snapshot.id}/changes`, { operations: ops }),
  201,
  'roles',
).snapshot_id;
await call('PUT', `${P}/workspace`, { steps: { 1: { done: true }, 2: { done: true } } });

// ---- 3. 처음 병합 (화면: 3·4 고르고 "권역3·4") → 표본 확정 ----
const MERGE1 = {
  op: 'recode_to_new_column',
  params: {
    source: 'region',
    new_name: 'region_r',
    mapping: [
      [3, 5],
      [4, 5],
    ],
    labels: { 1: '권역1', 2: '권역2', 5: '권역3·4' },
  },
  reason: '',
};
const merged = must(
  await call('POST', `${P}/snapshots/${s1}/changes`, { operations: [MERGE1] }),
  201,
  'merge',
);
const s2 = merged.snapshot_id;
must(await call('POST', `${P}/snapshots/${s2}/confirm-sample`), 200, 'confirm');

// ---- 4·6·7·8. region_r 를 열 변수(W)·모형 7 의 W·비교 집단으로 쓰고 실행 ----
const it = (names, rev = []) => names.map((name) => ({ name, reverse: rev.includes(name) }));
const variables = [
  {
    name: 'xa',
    type: 'independent',
    sub_factors: [{ name: 'xa', items: it(['xa1', 'xa2', 'xa3', 'xa4'], ['xa3']) }],
  },
  { name: 'yv', type: 'dependent', sub_factors: [{ name: 'yv', items: it(['y1', 'y2', 'y3', 'y4', 'y5']) }] },
];
const columns = [{ kind: 'column', name: 'region_r', label: '권역(병합)', type: 'W' }];
must(
  await call('PUT', `${P}/docs/mapping`, { body: { sample_snapshot_id: s2, variables, columns } }),
  200,
  'mapping',
);
const graph = {
  nodes: [
    { id: 'x', role: 'X', variable: 'xa' },
    { id: 'w', role: 'W', variable: 'region_r' },
    { id: 'y', role: 'Y', variable: 'yv' },
  ],
  paths: [{ source: 'x', target: 'y' }],
  moderations: [{ moderator: 'w', source: 'x', target: 'y' }],
};
must(await call('PUT', `${P}/docs/model`, { body: graph }), 200, 'model');
const hyp = must(await call('POST', `${P}/model/hypotheses`, { graph }), 200, 'hypotheses');
must(await call('PUT', `${P}/docs/hypotheses`, { body: { hypotheses: hyp.hypotheses } }), 200, 'hyp put');
must(
  await call('POST', `${P}/plan`, { settings: { boot: 1000, comparison_group: 'region_r' } }),
  200,
  'plan',
);
must(await call('POST', `${P}/plan/run`, { sample_snapshot_id: s2, which: 'all' }), 202, 'run');
await drain(P);
await save('ws_used', await call('GET', `${P}/workspace`));
await save('snapshot_merged', await call('GET', `${P}/snapshots/${s2}`));
await save('categories_merged', await call('GET', `${P}/snapshots/${s2}/categories?threshold=30`));
await save('categories_merged_default', await call('GET', `${P}/snapshots/${s2}/categories`));
await save('snapshots_merged', await call('GET', `${P}/snapshots`));
await save('plan_get', await call('GET', `${P}/plan`));

// ---- 다시 정의 (화면: 1·2 고르고 "권역1·2" → {3,4}→5 는 그대로, {1,2}→6) ----
const REDEFINE = {
  op: 'redefine_derived_column',
  params: {
    column: 'region_r',
    source: 'region',
    mapping: [
      [1, 6],
      [2, 6],
      [3, 5],
      [4, 5],
    ],
    labels: { 5: '권역3·4', 6: '권역1·2' },
  },
  reason: '',
};
const impactReq = { operations: [REDEFINE] };
await save('impact_redefine', {
  ...(await call('POST', `${P}/snapshots/${s2}/changes/impact`, impactReq)),
  request: impactReq,
});
const redefined = must(await call('POST', `${P}/snapshots/${s2}/changes`, impactReq), 201, 'redefine');
await save('changes_redefined', { status: 201, body: redefined, request: impactReq });
const s3 = redefined.snapshot_id;
await save('snapshot_redefined', await call('GET', `${P}/snapshots/${s3}`));
await save('categories_redefined', await call('GET', `${P}/snapshots/${s3}/categories?threshold=30`));
await save('ws_redefined', await call('GET', `${P}/workspace`));
await save('snapshots_redefined', await call('GET', `${P}/snapshots`));

// ---- 병합 풀기 (화면: "병합 풀기") ----
const DROP = { op: 'drop_derived_column', params: { column: 'region_r' }, reason: '' };
const dropReq = { operations: [DROP] };
await save('impact_drop', {
  ...(await call('POST', `${P}/snapshots/${s3}/changes/impact`, dropReq)),
  request: dropReq,
});
const dropped = must(await call('POST', `${P}/snapshots/${s3}/changes`, dropReq), 201, 'drop');
await save('changes_dropped', { status: 201, body: dropped, request: dropReq });
const s4 = dropped.snapshot_id;
await save('snapshot_dropped', await call('GET', `${P}/snapshots/${s4}`));
await save('categories_dropped', await call('GET', `${P}/snapshots/${s4}/categories?threshold=30`));
await save('ws_dropped', await call('GET', `${P}/workspace`));

// ---- 되돌리기 (2단계 변경 기록: 다시 정의를 뺀 목록을 원자료에 다시 적용 → 첫 정의의 스냅숏으로 합쳐짐) ----
const detail = must(await call('GET', `${P}/snapshots/${s3}`), 200, 'detail');
const keep = detail.changes.filter((e) => e.op !== 'redefine_derived_column');
const replay = { operations: keep.map((e) => ({ op: e.op, params: e.params, reason: e.reason })) };
must(await call('PUT', `${P}/workspace`, { current_snapshot_id: s3 }), 200, 'back to s3');
const undone = must(
  await call('POST', `${P}/snapshots/${detail.base_snapshot_id}/changes`, replay),
  201,
  'undo',
);
if (undone.snapshot_id !== s2 || undone.snapshot_created) throw new Error('되돌린 스냅숏이 첫 정의와 다름');
await save('changes_undone', { status: 201, body: undone, request: replay });
await save('snapshot_undone', await call('GET', `${P}/snapshots/${s2}`));
await save('ws_undone', await call('GET', `${P}/workspace`));

await call('DELETE', `${P}`);
console.log(`F8 기록: ${written.length}개 (${written.join(', ')})`);
