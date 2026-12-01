// F2 고정 응답 기록 (작업 상태·프로파일·범주·코드 제안·변수 매핑·요인분석·신뢰도·측정 모형).
// 합성 자료 golden/synthetic/s1/syn_a.sav 만 쓴다. 파일 이름은 f2_ 로 시작한다 (F1 고정 응답은 건드리지 않음).
//
// 사용: 서버(python -m server)와 워커(python -m server.worker)를 띄운 셸에서
//   ANALYSIS03_TOKEN=<개발 모드 서버의 고정 토큰> node scripts/record-fixtures-f2.mjs
// (보통은 npm run fixtures:record 가 실행 코드를 바꿔 얻은 토큰을 이 프로세스 환경으로 넘겨 이 스크립트를 부른다.)
// (npm run fixtures:record 는 F1 고정 응답을 기록한 뒤 이 스크립트도 실행한다.)
// 주소는 ANALYSIS03_API (기본 http://127.0.0.1:8765). 토큰은 환경 변수로만 받고 파일에 쓰지 않는다.
// 기록 후 응답 본문에 토큰이 들어 있지 않은지 검사하고, 만든 프로젝트는 지운다.
import { mkdir, readFile, writeFile } from 'node:fs/promises';

const BASE = (process.env.ANALYSIS03_API || 'http://127.0.0.1:8765') + '/api/v1';
const TOKEN = process.env.ANALYSIS03_TOKEN || '';
if (!TOKEN) {
  console.error('ANALYSIS03_TOKEN 환경 변수가 필요함');
  process.exit(2);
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
  const type = res.headers.get('Content-Type') || '';
  if (type.includes('application/json')) return { status: res.status, body: await res.json() };
  // 내려받기: 본문은 기록하지 않고 크기와 머리글만 (시험은 작은 가짜 본문)
  const buf = await res.arrayBuffer();
  return {
    status: res.status,
    body: null,
    headers: { 'content-type': type, 'content-disposition': res.headers.get('Content-Disposition') },
    bytes: buf.byteLength,
  };
}

async function save(name, rec) {
  const text = JSON.stringify(rec, null, 2) + '\n';
  if (text.includes(TOKEN)) throw new Error(`토큰이 고정 응답에 들어감: ${name}`);
  await writeFile(new URL(`f2_${name}.json`, OUT), text, 'utf8');
  written.push(name);
  return rec.body;
}

function must(rec, status, what) {
  if (rec.status !== status) throw new Error(`${what}: HTTP ${rec.status} ${JSON.stringify(rec.body)}`);
  return rec.body;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitJob(pid, jobId) {
  for (let i = 0; i < 240; i += 1) {
    const job = await call('GET', `/projects/${pid}/jobs/${jobId}`);
    if (['done', 'failed', 'cancelled'].includes(job.body.status)) return job;
    await sleep(250);
  }
  throw new Error(`작업이 끝나지 않음: ${jobId}`);
}

await mkdir(OUT, { recursive: true });
await save('meta', await call('GET', '/meta'));

const project = must(await call('POST', '/projects', { name: '합성 예제 F2 (syn_a)' }), 201, 'create');
await save('project', { status: 201, body: project });
const pid = project.id;
const P = `/projects/${pid}`;
await save('ws_empty', await call('GET', `${P}/workspace`));

// ---- 1. 업로드 ----
const form = new FormData();
form.append('file', new Blob([await readFile(SAV)]), 'syn_a.sav');
const up = must(await call('POST', `${P}/uploads`, form), 201, 'upload');
await save('upload', { status: 201, body: up });
const raw = up.snapshot.id;
await save('ws_uploaded', await call('GET', `${P}/workspace`));
await save('uploads', await call('GET', `${P}/uploads`));
await save('upload_detail', await call('GET', `${P}/uploads/${up.upload.id}`));
await save('snapshot_raw', await call('GET', `${P}/snapshots/${raw}`));

// 열 역할 (제안 그대로; F1 기록과 같은 작업)
const roleOps = [];
for (const [column, s] of Object.entries(up.structure.suggested_roles)) {
  roleOps.push({ op: 'set_role', params: { column, role: s.role } });
  if (s.role === 'item') {
    roleOps.push({ op: 'set_scale', params: { column, scale_min: s.scale_min, scale_max: s.scale_max } });
  }
}
const roles = must(
  await call('POST', `${P}/snapshots/${raw}/changes`, { operations: roleOps }),
  201,
  'roles',
);
await save('changes_roles', { status: 201, body: roles });
const s1 = roles.snapshot_id;
await save('snapshot_roles', await call('GET', `${P}/snapshots/${s1}`));
await save('ws_put_step1', await call('PUT', `${P}/workspace`, { steps: { 1: { done: true } } }));

// ---- 2. 클린징 (F1 과 같은 작업: 척도 밖 값 하나, 결측 하나) ----
const rows = (await call('GET', `${P}/snapshots/${s1}/rows?offset=0&limit=10`)).body;
const col = (name) => rows.columns.indexOf(name);
const r3 = rows.rows[2];
const r5 = rows.rows[4];
const bad = must(
  await call('POST', `${P}/snapshots/${s1}/changes`, {
    operations: [
      { op: 'set_value', params: { row_id: r3.row_id, column: 'xa1', old: r3.values[col('xa1')], new: 9 } },
      {
        op: 'set_value',
        params: { row_id: r5.row_id, column: 'gender', old: r5.values[col('gender')], new: null },
      },
    ],
  }),
  201,
  'cleansing',
);
await save('changes_cleansing', { status: 201, body: bad });
const s2 = bad.snapshot_id;
await save('snapshot_cleansing', await call('GET', `${P}/snapshots/${s2}`));
await save('ws_cleansing', await call('GET', `${P}/workspace`));
await save('profile_xa1', await call('GET', `${P}/snapshots/${s2}/profile?column=xa1`));
await save('profile_gender_cleansing', await call('GET', `${P}/snapshots/${s2}/profile?column=gender`));
// F7: 클린징 카드 격자는 프로파일을 쪽으로 읽는다 (offset·limit; 화면의 PROFILE_PAGE = 60)
await save('profile_page_cleansing', await call('GET', `${P}/snapshots/${s2}/profile?offset=0&limit=50`));
await save('confirm_refused', await call('POST', `${P}/snapshots/${s2}/confirm-sample`));

const fixed = must(
  await call('POST', `${P}/snapshots/${s2}/changes`, {
    operations: [
      { op: 'exclude_row', params: { row_id: r3.row_id }, reason: '척도 밖 응답' },
      {
        op: 'set_value',
        params: { row_id: r5.row_id, column: 'gender', old: null, new: r5.values[col('gender')] },
      },
      { op: 'set_reverse', params: { column: 'xa3', reverse: true } },
    ],
  }),
  201,
  'fix',
);
await save('changes_fixed', { status: 201, body: fixed });
const s3 = fixed.snapshot_id;
await save('snapshot_fixed', await call('GET', `${P}/snapshots/${s3}`));
// F7: 역코딩 표시(xa3) 뒤의 프로파일 쪽 — reverse_preview (원값 → 분석 때 값, 서버 문자열)
await save('profile_page_fixed', await call('GET', `${P}/snapshots/${s3}/profile?offset=0&limit=50`));
await save('ws_put_step2', await call('PUT', `${P}/workspace`, { steps: { 2: { done: true } } }));

// ---- 3. 인구통계 (F1 과 같은 작업: 값 라벨 + region 3·4 병합) ----
const merged = must(
  await call('POST', `${P}/snapshots/${s3}/changes`, {
    operations: [
      { op: 'set_value_labels', params: { column: 'gender', labels: { 1: '남', 2: '여' } } },
      {
        op: 'recode_to_new_column',
        params: {
          source: 'region',
          new_name: 'region_r',
          mapping: [
            [3, 3],
            [4, 3],
          ],
          labels: { 1: '권역1', 2: '권역2', 3: '권역3·4' },
        },
      },
    ],
  }),
  201,
  'merge',
);
await save('changes_merged', { status: 201, body: merged });
const s4 = merged.snapshot_id;
await save('snapshot_merged', await call('GET', `${P}/snapshots/${s4}`));
await save('categories_fixed', await call('GET', `${P}/snapshots/${s3}/categories?threshold=30`));
await save('categories_merged', await call('GET', `${P}/snapshots/${s4}/categories?threshold=30`));
await save('categories_merged_t15', await call('GET', `${P}/snapshots/${s4}/categories?threshold=15`));
await save('profile_gender', await call('GET', `${P}/snapshots/${s4}/profile?column=gender`));
await save('profile_page_merged', await call('GET', `${P}/snapshots/${s4}/profile?offset=0&limit=50`));

// 글자 범주 예시 (곁가지 스냅숏: gender 를 글자로 바꿈) → 코드 제안, 범주 빈도
const text = must(
  await call('POST', `${P}/snapshots/${s4}/changes`, {
    operations: [
      {
        op: 'replace_values',
        params: {
          column: 'agegrp',
          mapping: [
            [1, '20대'],
            [2, '30대'],
            [3, '40대 이상'],
          ],
        },
      },
    ],
  }),
  201,
  'text',
);
await save('changes_text', { status: 201, body: text });
await save('snapshot_text', await call('GET', `${P}/snapshots/${text.snapshot_id}`));
await save('ws_text', await call('GET', `${P}/workspace`));
await save(
  'categories_text',
  await call('GET', `${P}/snapshots/${text.snapshot_id}/categories?threshold=30`),
);
await save(
  'code_suggestion_text',
  await call('GET', `${P}/snapshots/${text.snapshot_id}/code-suggestion?column=agegrp`),
);
await save(
  'code_suggestion_numeric',
  await call('GET', `${P}/snapshots/${s4}/code-suggestion?column=gender`),
);
// 지금 스냅숏을 병합 스냅숏으로 되돌린다
await save('ws_put_current', await call('PUT', `${P}/workspace`, { current_snapshot_id: s4 }));
await save('confirm_ok', await call('POST', `${P}/snapshots/${s4}/confirm-sample`));
await save('ws_confirmed', await call('GET', `${P}/workspace`));
// 클린징 완료 다시 표시 (T-41 뒤로는 인구통계 작업이 클린징을 낡게 하지 않아 상태는 그대로; 시험의 기본 상태)
await save('ws_remarked', await call('PUT', `${P}/workspace`, { steps: { 2: { done: true } } }));
// 위 막대(비교 집단 선택기)가 읽는 것: 확정 표본의 범주 빈도(서버 기본 기준)와 아직 없는 계획
await save('categories_sample', await call('GET', `${P}/snapshots/${s4}/categories`));
await save('plan_missing', await call('GET', `${P}/plan`));

await save('snapshots', await call('GET', `${P}/snapshots`));

// ---- 4. 변수 매핑 ----
await save('mapping_versions_empty', await call('GET', `${P}/docs/mapping/versions`));
await save('doc_mapping_missing', await call('GET', `${P}/docs/mapping`));
const it = (names, rev = []) => names.map((name) => ({ name, reverse: rev.includes(name) }));
const X = {
  name: 'X',
  type: 'independent',
  sub_factors: [
    { name: 'xa', items: it(['xa1', 'xa2', 'xa3', 'xa4'], ['xa3']) },
    { name: 'xb', items: it(['xb1', 'xb2', 'xb3', 'xb4']) },
    { name: 'xc', items: it(['xc1', 'xc2', 'xc3']) },
  ],
};
const M = {
  name: 'M',
  type: 'mediator',
  sub_factors: [{ name: 'M', items: it(['m1', 'm2', 'm3', 'm4', 'm5'], ['m4']) }],
};
const W = { name: 'W', type: 'moderator', sub_factors: [{ name: 'W', items: it(['w1', 'w2', 'w3', 'w4']) }] };
const Y = {
  name: 'Y',
  type: 'dependent',
  sub_factors: [{ name: 'Y', items: it(['y1', 'y2', 'y3', 'y4', 'y5']) }],
};
const doc = (variables) => ({ body: { sample_snapshot_id: s4, variables } });
await save(
  'mapping_error_not_item',
  await call(
    'PUT',
    `${P}/docs/mapping`,
    doc([X, { name: 'G', type: 'other', sub_factors: [{ name: 'G', items: it(['gender']) }] }]),
  ),
);
await save(
  'mapping_error_invalid',
  await call('PUT', `${P}/docs/mapping`, doc([X, { name: 'M', type: 'mediator', sub_factors: [] }])),
);
await save(
  'mapping_error_duplicate_score',
  await call(
    'PUT',
    `${P}/docs/mapping`,
    doc([
      X,
      {
        name: 'M',
        type: 'mediator',
        sub_factors: [
          { name: 'xa', items: it(['m1', 'm2']) },
          { name: 'm_b', items: it(['m3']) },
        ],
      },
    ]),
  ),
);
// 매핑 자동 제안 (서버 POST P/mapping/suggest; 문항 이름 규칙)
const itemNames = Object.entries(up.structure.suggested_roles)
  .filter(([, r]) => r.role === 'item')
  .map(([c]) => c);
await save('mapping_suggest', await call('POST', `${P}/mapping/suggest`, { items: itemNames }));
await save('mapping_put_v1', await call('PUT', `${P}/docs/mapping`, doc([X, M, Y])));
const mapping = must(await call('PUT', `${P}/docs/mapping`, doc([X, M, W, Y])), 200, 'mapping v2');
await save('mapping_put', { status: 200, body: mapping });
await save('mapping_versions', await call('GET', `${P}/docs/mapping/versions`));
await save('mapping_doc', await call('GET', `${P}/docs/mapping`));
await save('mapping_doc_v1', await call('GET', `${P}/docs/mapping?version=1`));
await save('ws_mapped', await call('GET', `${P}/workspace`));

// ---- 5. 요인분석·신뢰도 ----
const itemsOf = (vars, drop = []) =>
  vars
    .flatMap((v) => v.sub_factors.flatMap((sf) => sf.items.map((i) => i.name)))
    .filter((n) => !drop.includes(n));
const revOf = (vars, drop = []) =>
  vars
    .flatMap((v) => v.sub_factors.flatMap((sf) => sf.items.filter((i) => i.reverse).map((i) => i.name)))
    .filter((n) => !drop.includes(n));

async function submit(name, id, request, { recordJob = false } = {}) {
  const sub = await call('POST', `${P}/analyses`, { sample_snapshot_id: s4, analysis: { id, request } });
  must(sub, 202, `submit ${name}`);
  await save(`${name}_submit`, sub);
  if (recordJob) await save(`${name}_job_queued`, await call('GET', `${P}/jobs/${sub.body.job_id}`));
  const job = sub.body.job_id ? await waitJob(pid, sub.body.job_id) : null;
  if (job) await save(`${name}_job_done`, job);
  return sub.body;
}

// 분석 id 는 화면(5단계)이 쓰는 것과 같게: efa-type-<종류>, rel-rel<순번>, harman
async function efa(name, id, vars, extra, drop = [], opts = {}) {
  const request = { type: 'factor', items: itemsOf(vars, drop), reverse: revOf(vars, drop), ...extra };
  const s = await submit(name, id, request, opts);
  await save(`${name}_tables`, await call('GET', `${P}/runs/${s.run_id}/tables`));
  await save(`${name}_suggest`, await call('POST', `${P}/efa/suggest`, { run_id: s.run_id }));
  return s;
}

const efaX = await efa('efa_x', 'efa-type-independent', [X], { mineigen: 1 }, [], { recordJob: true });
// 같은 요청을 다시 넣으면 같은 실행 (다시 계산하지 않음, 작업 없음)
await save(
  'efa_x_resubmit',
  await call('POST', `${P}/analyses`, {
    sample_snapshot_id: s4,
    analysis: {
      id: 'efa-type-independent',
      request: { type: 'factor', items: itemsOf([X]), reverse: revOf([X]), mineigen: 1 },
    },
  }),
);
const efaM = await efa('efa_m', 'efa-type-mediator', [M], { mineigen: 1 });
const efaW = await efa('efa_w', 'efa-type-moderator', [W], { mineigen: 1 });
const efaY = await efa('efa_y', 'efa-type-dependent', [Y], { mineigen: 1 });
await save(
  'efa_x_suggest_strict',
  await call('POST', `${P}/efa/suggest`, { run_id: efaX.run_id, thresholds: { communality: 0.7 } }),
);
await save(
  'efa_x_suggest_error',
  await call('POST', `${P}/efa/suggest`, { run_id: efaX.run_id, thresholds: { communality: 0.9 } }),
);
await efa('efa_x_k2', 'efa-type-independent', [X], { factors: 2 });
const efaXex = await efa('efa_x_ex', 'efa-type-independent', [X], { mineigen: 1 }, ['xc3']);

// 취소 예시: 새 요청을 넣자마자 취소 요청
const cancelSub = await call('POST', `${P}/analyses`, {
  sample_snapshot_id: s4,
  analysis: {
    id: 'efa-type-independent',
    request: { type: 'factor', items: itemsOf([X]), reverse: revOf([X]), mineigen: 1.5 },
  },
});
await save('cancel_submit', cancelSub);
await save('cancel_job_queued', await call('GET', `${P}/jobs/${cancelSub.body.job_id}`));
await save('job_cancel', await call('POST', `${P}/jobs/${cancelSub.body.job_id}/cancel`));
await waitJob(pid, cancelSub.body.job_id);

// 신뢰도: 하위요인마다 + 하위요인이 둘 이상인 변수
async function reliability(name, n, items, reverse, scale) {
  const s = await submit(name, `rel-rel${n}`, {
    type: 'reliability',
    items,
    reverse,
    scale_name: scale,
  });
  await save(`${name}_tables`, await call('GET', `${P}/runs/${s.run_id}/tables`));
  return s.run_id;
}
const relIds = [];
const relExIds = [];
let relN = 0;
for (const v of [X, M, W, Y]) {
  const scales =
    v.sub_factors.length > 1
      ? [...v.sub_factors, { name: v.name, items: v.sub_factors.flatMap((sf) => sf.items) }]
      : [{ name: v.name, items: v.sub_factors[0].items }];
  for (const sc of scales) {
    relN += 1;
    const items = sc.items.map((i) => i.name);
    const rev = sc.items.filter((i) => i.reverse).map((i) => i.name);
    const base = `rel_${sc.name.toLowerCase()}`;
    relIds.push(await reliability(base, relN, items, rev, sc.name));
    relExIds.push(
      items.includes('xc3')
        ? await reliability(
            `${base}_ex`,
            relN,
            items.filter((n) => n !== 'xc3'),
            rev,
            sc.name,
          )
        : relIds[relIds.length - 1],
    );
  }
}

// 측정 모형
const efaIds = [efaXex.run_id, efaM.run_id, efaW.run_id, efaY.run_id];
const measBody = (extra) => ({
  body: {
    sample_snapshot_id: s4,
    mapping_version: mapping.version,
    scope: { mode: 'pooled', variables: null },
    extraction: { rule: 'eigen', min_eigenvalue: 1 },
    thresholds: {
      communality: 0.4,
      loading: 0.5,
      cross_loading: 0.4,
      cumulative_variance: 60,
      hide_below: 0.4,
    },
    excluded: [{ item: 'xc3', reason: '요인분석 제거 제안' }],
    efa_run_ids: efaIds,
    reliability_run_ids: relExIds,
    ...extra,
  },
});
await save(
  'measurement_error_item',
  await call('PUT', `${P}/docs/measurement`, measBody({ excluded: [{ item: 'zz9', reason: '예시' }] })),
);
await save(
  'measurement_error_run',
  await call('PUT', `${P}/docs/measurement`, measBody({ reliability_run_ids: [efaX.run_id] })),
);
// 확정 전 작업 상태 (T-41 measurement_draft): 고정 요인 수와 제외 문항을 저장해 두고 다시 읽는다
await save('measurement_draft_missing', await call('GET', `${P}/docs/measurement_draft`));
const draftBody = {
  sample_snapshot_id: s4,
  mapping_version: mapping.version,
  scope: { mode: 'pooled', variables: null },
  extraction: { rule: 'eigen', min_eigenvalue: 1.2 },
  thresholds: {
    communality: 0.4,
    loading: 0.5,
    cross_loading: 0.4,
    cumulative_variance: 60,
    hide_below: 0.4,
  },
  excluded: [{ item: 'xc3', reason: '작업 중' }],
};
await save('measurement_draft_put', await call('PUT', `${P}/docs/measurement_draft`, { body: draftBody }));
await save('measurement_draft_doc', await call('GET', `${P}/docs/measurement_draft`));
await save('measurement_versions_empty', await call('GET', `${P}/docs/measurement/versions`));
await save('measurement_put', await call('PUT', `${P}/docs/measurement`, measBody({})));
await save('measurement_doc', await call('GET', `${P}/docs/measurement`));
await save('ws_measured', await call('GET', `${P}/workspace`));

// Harman 단일요인 검정 (측정 모형 확정 뒤, 사용 문항 전체)
const all = [X, M, W, Y];
const harman = await submit('harman', 'harman', {
  type: 'harman',
  items: itemsOf(all, ['xc3']),
  reverse: revOf(all, ['xc3']),
});
await save('harman_tables', await call('GET', `${P}/runs/${harman.run_id}/tables`));

// 한 문항이 두 곳에 들어간 매핑은 서버가 거부한다 (422 item_mapped_twice; 마지막에 기록)
await save(
  'mapping_put_duplicate_item',
  await call(
    'PUT',
    `${P}/docs/mapping`,
    doc([X, M, W, Y, { name: 'X2', type: 'other', sub_factors: [{ name: 'X2', items: it(['xa1']) }] }]),
  ),
);

// 열 변수 (T-41): 인구통계 열을 조절(W)·통제(COV)로 — 조절변수 종류·기준 집단은 서버가 표본에서 정함
await save(
  'mapping_put_columns',
  await call('PUT', `${P}/docs/mapping`, {
    body: {
      sample_snapshot_id: s4,
      variables: doc([X, M, W, Y]).body.variables,
      columns: [
        { kind: 'column', name: 'gender', type: 'W' },
        { kind: 'column', name: 'agegrp', type: 'COV' },
      ],
    },
  }),
);
await save('mapping_doc_columns', await call('GET', `${P}/docs/mapping`));
await save('mapping_export', await call('GET', `${P}/docs/mapping/export.xlsx`));
must(await call('DELETE', P), 200, 'delete');
console.log(`F2 기록: ${written.length}개`);
