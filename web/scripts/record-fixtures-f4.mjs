// 8·9단계(분석 실행·결과표, 보고서·내보내기) 화면용 msw 고정 응답을 실제 로컬 서버에서 기록한다.
// 합성 자료 golden/synthetic/s1/syn_a.sav 만 쓴다. 분석은 서버와 함께 띄운 작업자(python -m server.worker)가 실행한다.
//
// 사용: 서버·작업자를 띄운 셸에서
//   ANALYSIS03_TOKEN=<개발 모드 서버의 고정 토큰> node scripts/record-fixtures-f4.mjs
// (보통은 npm run fixtures:record 가 실행 코드를 바꿔 얻은 토큰을 이 프로세스 환경으로 넘겨 이 스크립트를 부른다.)
// (npm run fixtures:record 도 끝에서 이 스크립트를 부른다.)
// 주소는 ANALYSIS03_API (기본 http://127.0.0.1:8765). 토큰은 환경 변수로만 받고 파일에 쓰지 않는다.
// 기록한 응답에 토큰이 들어 있지 않은지 검사한다. 만든 프로젝트는 끝나면 지운다.
import { mkdir, readFile, writeFile } from 'node:fs/promises';

const BASE = (process.env.ANALYSIS03_API || 'http://127.0.0.1:8765') + '/api/v1';
const TOKEN = process.env.ANALYSIS03_TOKEN || '';
if (!TOKEN) {
  console.error('ANALYSIS03_TOKEN 환경 변수가 필요함');
  process.exit(2);
}
const SAV = new URL('../../golden/synthetic/s1/syn_a.sav', import.meta.url);
const OUT = new URL('../src/test/fixtures/', import.meta.url);
const PREFIX = 'f4_';
const written = [];

async function call(method, path, body) {
  const headers = { Authorization: `Bearer ${TOKEN}` };
  let payload;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  } else if (method !== 'GET') headers['Content-Type'] = 'application/json';
  const res = await fetch(BASE + path, { method, headers, body: payload });
  const type = res.headers.get('Content-Type') || '';
  if (type.includes('application/json')) return { status: res.status, body: await res.json() };
  // 내려받기: 본문은 기록하지 않고 크기와 머리글만 남긴다 (시험은 작은 가짜 본문을 쓴다).
  const buf = await res.arrayBuffer();
  return {
    status: res.status,
    body: null,
    headers: {
      'content-type': type,
      'content-disposition': res.headers.get('Content-Disposition'),
      'x-report-missing': res.headers.get('X-Report-Missing'),
    },
    bytes: buf.byteLength,
  };
}

async function save(name, rec) {
  const text = JSON.stringify(rec, null, 2) + '\n';
  if (text.includes(TOKEN)) throw new Error(`토큰이 고정 응답에 들어감: ${name}`);
  await writeFile(new URL(`${PREFIX}${name}.json`, OUT), text, 'utf8');
  written.push(name);
}

function must(rec, status, what) {
  if (rec.status !== status) throw new Error(`${what}: HTTP ${rec.status} ${JSON.stringify(rec.body)}`);
  return rec.body;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** 계획 상태를 짧게 되풀이해 읽으며 모든 분석이 끝나기를 기다린다. 도중에 진행 중 상태를 하나 남긴다. */
async function drain(P, runningName) {
  let sawRunning = false;
  for (let i = 0; i < 6000; i += 1) {
    const st = await call('GET', `${P}/plan/status`);
    const items = st.body.analyses;
    if (
      !sawRunning &&
      runningName &&
      items.some((a) => a.job && a.job.status === 'running' && a.job.progress > 0)
    ) {
      await save(runningName, st);
      sawRunning = true;
    }
    if (items.every((a) => !a.job || !['queued', 'running'].includes(a.job.status))) return st;
    await sleep(20);
  }
  throw new Error('작업이 끝나지 않음');
}

// syn_a.sav 의 척도 (tests/test_server_e2e.py 의 MAPPING_VARS 와 같은 구성)
const MAPPING_VARS = [
  ['xa', 'independent', ['xa1', 'xa2', 'xa3', 'xa4'], ['xa3']],
  ['xb', 'control', ['xb1', 'xb2', 'xb3', 'xb4'], []],
  ['xc', 'control', ['xc1', 'xc2', 'xc3'], []],
  ['med', 'mediator', ['m1', 'm2', 'm3', 'm4', 'm5'], ['m4']],
  ['wv', 'moderator', ['w1', 'w2', 'w3', 'w4'], []],
  ['yv', 'dependent', ['y1', 'y2', 'y3', 'y4', 'y5'], []],
];
// 모형 58 (W 가 X→M, M→Y 를 조절): 조절된 매개지수가 없어 조절된 매개 가설은 사용자 판정이 필요하다.
const GRAPH = {
  nodes: [
    { id: 'x', role: 'X', variable: 'xa', label: '직무요구' },
    { id: 'm', role: 'M', variable: 'med' },
    { id: 'w', role: 'W', variable: 'wv' },
    { id: 'y', role: 'Y', variable: 'yv' },
    { id: 'c1', role: 'COV', variable: 'xb' },
  ],
  paths: [
    { source: 'x', target: 'm' },
    { source: 'm', target: 'y' },
    { source: 'x', target: 'y' },
  ],
  moderations: [
    { moderator: 'w', source: 'x', target: 'm' },
    { moderator: 'w', source: 'm', target: 'y' },
  ],
};

await mkdir(OUT, { recursive: true });

const project = must(await call('POST', '/projects', { name: '합성 예제 (syn_a, 8·9단계)' }), 201, 'create');
await save('project', { status: 200, body: project });
const pid = project.id;
const P = `/projects/${pid}`;

const form = new FormData();
form.append('file', new Blob([await readFile(SAV)]), 'syn_a.sav');
const up = must(await call('POST', `${P}/uploads`, form), 201, 'upload');
const ops = [];
for (const [column, s] of Object.entries(up.structure.suggested_roles)) {
  if (s.role !== 'other') ops.push({ op: 'set_role', params: { column, role: s.role } });
  if (s.role === 'item') {
    ops.push({ op: 'set_scale', params: { column, scale_min: s.scale_min, scale_max: s.scale_max } });
  }
}
const sid = must(
  await call('POST', `${P}/snapshots/${up.snapshot.id}/changes`, { operations: ops }),
  201,
  'roles',
).snapshot_id;
must(await call('POST', `${P}/snapshots/${sid}/confirm-sample`), 200, 'confirm');
const mapping = {
  sample_snapshot_id: sid,
  variables: MAPPING_VARS.map(([name, type, items, rev]) => ({
    name,
    type,
    sub_factors: [{ name, items: items.map((i) => ({ name: i, reverse: rev.includes(i) })) }],
  })),
};
must(await call('PUT', `${P}/docs/mapping`, { body: mapping }), 200, 'mapping');
must(await call('PUT', `${P}/docs/model`, { body: GRAPH }), 200, 'model');
const hl = must(await call('POST', `${P}/model/hypotheses`, { graph: GRAPH }), 200, 'hypotheses').hypotheses;
// 한 가설은 부(−) 방향으로 기대해 "가설과 반대 방향으로 유의" 예시를 만든다.
const direct = hl.items.filter((i) => i.kind === 'direct');
if (direct[0]) direct[0].expected = '−';
if (direct[1]) direct[1].expected = '+';
must(await call('PUT', `${P}/docs/hypotheses`, { body: { hypotheses: hl } }), 200, 'hypotheses doc');

await save('workspace_before', await call('GET', `${P}/workspace`));
await save('plan_status_missing', await call('GET', `${P}/plan/status`));
await save('settings_missing', await call('GET', `${P}/docs/settings`));
await save('meta', await call('GET', '/meta'));
await save('categories', await call('GET', `${P}/snapshots/${sid}/categories`));
// 작업 공간 틀이 읽는 것: 스냅숏 목록과 지금 스냅숏(= 확정 표본)
await save('snapshots', await call('GET', `${P}/snapshots`));
await save('snapshot_sample', await call('GET', `${P}/snapshots/${sid}`));

// ---- 계획 v1 --------------------------------------------------------------
const made = await call('POST', `${P}/plan`, { settings: { boot: 1000 } });
must(made, 200, 'plan v1');
await save('plan_made', made);
await save('plan_get', await call('GET', `${P}/plan`));
await save('plan_invalid', await call('POST', `${P}/plan`, { settings: { boot: 10 } }));
await save('plan_status_not_run', await call('GET', `${P}/plan/status`));

const run = await call('POST', `${P}/plan/run`, { sample_snapshot_id: sid, which: 'all' });
must(run, 202, 'run');
await save('plan_run', run);
await save('plan_status_queued', await call('GET', `${P}/plan/status`));
const done = await drain(P);
await save('plan_status_done', done);
await save('workspace_done', await call('GET', `${P}/workspace`));

// 실행 표 (화면 시험에 쓰는 것만; 분석 id 를 이름에 씀)
const firstRuns = {};
const RECORD_TABLES = new Set(['A001', 'A002', 'A003', 'S001', 'S002', 'S014', 'S016']);
for (const a of done.body.analyses) {
  if (!a.run_id) continue;
  firstRuns[a.id] = a.run_id;
  if (!RECORD_TABLES.has(a.id)) continue;
  const t = await call('GET', `${P}/runs/${a.run_id}/tables`);
  await save(`tables_${a.id}`, t);
  const detail = await call('GET', `${P}/runs/${a.run_id}`);
  // 실행 정보만 남긴다 (결과 본문은 화면이 쓰지 않음; 표는 /tables 가 렌더링한 문자열)
  await save(`run_${a.id}`, {
    status: detail.status,
    body: { ...detail.body, result: null, display_order: null },
  });
  if (t.status === 200 && t.body.spss_layout) {
    await save(`spss_${a.id}`, await call('GET', `${P}/runs/${a.run_id}/spss-layout`));
    if (a.id === 'S002')
      await save('export_spss_xlsx', await call('GET', `${P}/runs/${a.run_id}/spss-layout.xlsx`));
  }
}
const freq = done.body.analyses.find((a) => a.purpose === 'frequencies');
await save('spss_missing', await call('GET', `${P}/runs/${freq.run_id}/spss-layout`));

// ---- 내보내기 (머리글만) ------------------------------------------------------
const runIds = Object.values(firstRuns);
await save('export_report_docx', await call('POST', `${P}/exports/report.docx`, { sections: null }));
await save('export_report_xlsx', await call('POST', `${P}/exports/report.xlsx`, { sections: ['sample'] }));
await save(
  'export_tables_docx',
  await call('POST', `${P}/exports/tables.docx`, { run_ids: runIds.slice(0, 2) }),
);
await save(
  'export_tables_xlsx',
  await call('POST', `${P}/exports/tables.xlsx`, { run_ids: runIds.slice(0, 2) }),
);
await save('export_repro', await call('POST', `${P}/exports/repro.zip`, { run_ids: runIds.slice(0, 2) }));
await save('export_step_data', await call('GET', `${P}/snapshots/${sid}/export.xlsx`));
await save('export_plan_repro', await call('POST', `${P}/exports/plan-repro.zip`));

// ---- 가설 판정 --------------------------------------------------------------
const ev = await call('POST', `${P}/hypotheses/evaluate`, {});
must(ev, 200, 'evaluate');
await save('evaluate', ev);
const pending = ev.body.results.find(
  (h) => h.verdict.status === 'undetermined' || h.verdict.status === '보류',
);
await save(
  'override_reason_required',
  await call('POST', `${P}/hypotheses/${pending ? pending.id : ev.body.results[0].id}/override`, {
    status: 'supported',
    reason: ' ',
  }),
);
if (pending) {
  const status = pending.verdict.type === 'leaf' ? 'supported' : '채택';
  await save(
    'override_ok',
    await call('POST', `${P}/hypotheses/${pending.id}/override`, {
      status,
      reason: '조건부 간접효과의 신뢰구간을 보고 판정함',
    }),
  );
  await save('evaluate_after_override', await call('POST', `${P}/hypotheses/evaluate`, {}));
  // 수동 판정은 가설 문서의 새 버전이라 계획이 낡는다 (같은 설정으로 다시 계획하면 같은 실행).
  await save('plan_status_after_override', await call('GET', `${P}/plan/status`));
  must(await call('POST', `${P}/plan`, { settings: { boot: 1000 } }), 200, 'plan again');
}

// ---- 표시 설정 --------------------------------------------------------------
await save(
  'settings_put',
  await call('PUT', `${P}/docs/settings`, {
    body: {
      display: { p_mode: 'A', decimals: {} },
      alpha: 0.05,
      small_group_threshold: 20,
      harman_threshold: 40,
      report: { font_name: '바탕', font_size: 11 },
    },
  }),
);
await save('settings_get', await call('GET', `${P}/docs/settings`));
await save('settings_invalid', await call('PUT', `${P}/docs/settings`, { body: { small_group: 20 } }));
await save('settings_invalid_boot', await call('PUT', `${P}/docs/settings`, { body: { boot: 10 } }));

// ---- 계획 v2: 신뢰수준만 바꿈 (이전 설정과 비교) ---------------------------------
must(await call('POST', `${P}/plan`, { settings: { boot: 10000, conf: 90 } }), 200, 'plan v2');
const run2 = must(
  await call('POST', `${P}/plan/run`, { sample_snapshot_id: sid, which: 'hypotheses' }),
  202,
  'run v2',
);
// 기다리는 작업 하나를 취소한다
await save('job_cancel', await call('POST', `${P}/jobs/${run2.analyses.A002.job_id}/cancel`));
const done2 = await drain(P, 'plan_status_running');
await save('plan_status_v2', done2);
const a001v2 = done2.body.analyses.find((a) => a.id === 'A001');
await save('tables_A001_v2', await call('GET', `${P}/runs/${a001v2.run_id}/tables`));
// 같은 분석 id 의 이전 실행 (이전 설정과 비교: 실행 기록과 서버가 표시한 바뀐 칸)
const hist = must(await call('GET', `${P}/plan/runs?analysis_id=A001`), 200, 'runs A001');
await save('plan_runs_A001', { status: 200, body: hist });
await save('plan_runs_A001-g1', await call('GET', `${P}/plan/runs?analysis_id=A001-g1`));
const prevRun = hist.runs.find((r) => !r.is_current);
await save(
  'tables_A001_v2_compare',
  await call('GET', `${P}/runs/${a001v2.run_id}/tables?compare_to=${prevRun.run_id}`),
);
const d2 = await call('GET', `${P}/runs/${a001v2.run_id}`);
await save('run_A001_v2', { status: d2.status, body: { ...d2.body, result: null, display_order: null } });

// ---- 계획 v3: 비교 집단 gender ---------------------------------------------------
const madeG = await call('POST', `${P}/plan`, { settings: { boot: 1000, comparison_group: 'gender' } });
must(madeG, 200, 'plan group');
await save('plan_made_group', madeG);
await save('plan_get_group', await call('GET', `${P}/plan`));
must(await call('POST', `${P}/plan/run`, { sample_snapshot_id: sid, which: 'all' }), 202, 'run group');
const doneG = await drain(P);
await save('plan_status_group', doneG);
for (const a of doneG.body.analyses) {
  if (a.group && a.run_id && (a.id.startsWith('A001-') || a.id.startsWith('S014-'))) {
    await save(`tables_${a.id}`, await call('GET', `${P}/runs/${a.run_id}/tables`));
    const dg = await call('GET', `${P}/runs/${a.run_id}`);
    await save(`run_${a.id}`, { status: dg.status, body: { ...dg.body, result: null, display_order: null } });
  }
}
await save('evaluate_group', await call('POST', `${P}/hypotheses/evaluate`, {}));
// 전체 | 집단 A | 집단 B 를 나란히 (서버 reporting 배치; 넓으면 서버가 차례로 쌓음)
for (const id of ['A001', 'S014']) {
  await save(`group_tables_${id}`, await call('GET', `${P}/plan/analyses/${id}/tables?layout=side_by_side`));
}

// ---- 작은 집단 경고: region (3 번 집단이 작음) — 계획만 만든다 ------------------------
await save(
  'plan_made_small',
  await call('POST', `${P}/plan`, { settings: { boot: 1000, comparison_group: 'region' } }),
);

// ---- 요청을 바꾸는 문서 변경이면 낡음 (T-41: 가설 문장·순서·수동 판정은 낡게 하지 않음) ----------
// 매핑에서 종속변수 문항 하나를 역문항으로 → 그 변수를 쓰는 분석 요청이 바뀜
const mapping2 = structuredClone(mapping);
const yvar = mapping2.variables.find((v) => v.type === 'dependent');
yvar.sub_factors[0].items[yvar.sub_factors[0].items.length - 1].reverse = true;
must(await call('PUT', `${P}/docs/mapping`, { body: mapping2 }), 200, 'put mapping v2');
await save('plan_status_stale', await call('GET', `${P}/plan/status`));
await save('plan_run_stale', await call('POST', `${P}/plan/run`, { sample_snapshot_id: sid, which: 'all' }));
await save('workspace_stale', await call('GET', `${P}/workspace`));
await save('export_plan_repro_none', await call('POST', `${P}/exports/plan-repro.zip`));
await save('export_report_stale', await call('POST', `${P}/exports/report.docx`, {}));

must(await call('DELETE', P), 200, 'delete');
console.log(`8·9단계 기록: ${written.length}개`);
