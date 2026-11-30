// 실제 로컬 서버에서 msw 고정 응답(fixtures)을 모두 한 번에 기록하는 단 하나의 입구
// (합성 자료 golden/synthetic/s1/syn_a.sav 만 사용): F1(1~3단계) → 같은 프로젝트의 6·7단계(step67_*) →
// F4(8·9단계, f4_*) → F2(작업 상태·4·5단계, f2_*). 분석을 끝까지 돌리므로 워커도 띄워야 한다.
//
// 사용: 서버(python -m server)와 워커(python -m server.worker)를 띄운 셸에서
//   ANALYSIS03_TOKEN=<서버 토큰> npm run fixtures:record
// 주소는 ANALYSIS03_API (기본 http://127.0.0.1:8765). 토큰은 환경 변수로만 받고 파일에 쓰지 않는다.
// 기록 후 응답 본문에 토큰이 들어 있지 않은지 검사한다.
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { recordModelFixtures } from './record-fixtures-model.mjs';

const BASE = (process.env.ANALYSIS03_API || 'http://127.0.0.1:8765') + '/api/v1';
const TOKEN = process.env.ANALYSIS03_TOKEN || '';
if (!TOKEN) {
  console.error('ANALYSIS03_TOKEN 환경 변수가 필요함');
  process.exit(2);
}
const SAV = new URL('../../golden/synthetic/s1/syn_a.sav', import.meta.url);
const OUT = new URL('../src/test/fixtures/', import.meta.url);

const written = [];

async function call(method, path, body, { auth = true } = {}) {
  const headers = {};
  if (auth) headers.Authorization = `Bearer ${TOKEN}`;
  let payload;
  if (body instanceof FormData) {
    payload = body;
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  } else if (method !== 'GET') {
    // 서버는 상태를 바꾸는 요청에 JSON 또는 multipart Content-Type 을 요구한다 (본문이 없어도).
    headers['Content-Type'] = 'application/json';
  }
  const res = await fetch(BASE + path, { method, headers, body: payload });
  const json = await res.json();
  return { status: res.status, body: json };
}

async function save(name, rec) {
  const text = JSON.stringify(rec, null, 2) + '\n';
  if (text.includes(TOKEN)) throw new Error(`토큰이 고정 응답에 들어감: ${name}`);
  await writeFile(new URL(`${name}.json`, OUT), text, 'utf8');
  written.push(name);
}

function must(rec, status, what) {
  if (rec.status !== status) throw new Error(`${what}: HTTP ${rec.status} ${JSON.stringify(rec.body)}`);
  return rec.body;
}

await mkdir(OUT, { recursive: true });

await save('health', await call('GET', '/health', undefined, { auth: false }));
await save('error_unauthorized', await call('GET', '/projects', undefined, { auth: false }));

const project = must(await call('POST', '/projects', { name: '합성 예제 (syn_a)' }), 201, 'create');
await save('project_create', { status: 201, body: project });
const pid = project.id;
await save('projects_list', await call('GET', '/projects'));
await save('error_not_found', await call('GET', '/projects/00000000-0000-4000-8000-000000000000'));

// 1. 업로드
const form = new FormData();
form.append('file', new Blob([await readFile(SAV)]), 'syn_a.sav');
const up = must(await call('POST', `/projects/${pid}/uploads`, form), 201, 'upload');
await save('upload', { status: 201, body: up });
const raw = up.snapshot.id;
await save('snapshot_raw', await call('GET', `/projects/${pid}/snapshots/${raw}`));

// 열 역할 저장 (제안 그대로)
const roleOps = [];
for (const [column, s] of Object.entries(up.structure.suggested_roles)) {
  roleOps.push({ op: 'set_role', params: { column, role: s.role } });
  if (s.role === 'item') {
    roleOps.push({ op: 'set_scale', params: { column, scale_min: s.scale_min, scale_max: s.scale_max } });
  }
}
const roles = must(
  await call('POST', `/projects/${pid}/snapshots/${raw}/changes`, { operations: roleOps }),
  201,
  'roles',
);
await save('changes_roles', { status: 201, body: roles });
const s1 = roles.snapshot_id;
await save('snapshot_roles', await call('GET', `/projects/${pid}/snapshots/${s1}`));
await save('rows_roles', await call('GET', `/projects/${pid}/snapshots/${s1}/rows?offset=0&limit=500`));

// 2. 클린징: 척도 밖 값 하나와 결측 하나를 만든다 (확정 거부 예시)
const rows = (await call('GET', `/projects/${pid}/snapshots/${s1}/rows?offset=0&limit=10`)).body;
const col = (name) => rows.columns.indexOf(name);
const r3 = rows.rows[2];
const r5 = rows.rows[4];
const bad = must(
  await call('POST', `/projects/${pid}/snapshots/${s1}/changes`, {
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
await save('snapshot_cleansing', await call('GET', `/projects/${pid}/snapshots/${s2}`));
await save('rows_cleansing', await call('GET', `/projects/${pid}/snapshots/${s2}/rows?offset=0&limit=500`));
await save('confirm_refused', await call('POST', `/projects/${pid}/snapshots/${s2}/confirm-sample`));
await save(
  'error_reason_required',
  await call('POST', `/projects/${pid}/snapshots/${s2}/changes`, {
    operations: [{ op: 'exclude_row', params: { row_id: r3.row_id }, reason: '' }],
  }),
);

// 고침: 행 제외(사유) + 결측 복구 + 역문항 표시
const fixed = must(
  await call('POST', `/projects/${pid}/snapshots/${s2}/changes`, {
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

// 3. 인구통계: 값 라벨 + 소수 집단 병합 (region 3·4 → 3)
const merged = must(
  await call('POST', `/projects/${pid}/snapshots/${s3}/changes`, {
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
await save('snapshot_merged', await call('GET', `/projects/${pid}/snapshots/${s4}`));
await save('rows_merged', await call('GET', `/projects/${pid}/snapshots/${s4}/rows?offset=0&limit=500`));
await save('confirm_ok', await call('POST', `/projects/${pid}/snapshots/${s4}/confirm-sample`));
await save('snapshots_list', await call('GET', `/projects/${pid}/snapshots`));
await save('doc_versions_mapping', await call('GET', `/projects/${pid}/docs/mapping/versions`));
await save('doc_mapping_missing', await call('GET', `/projects/${pid}/docs/mapping`));
await recordModelFixtures({ call, save, must, pid, sampleSnapshotId: s4 }); // 6·7단계
await save('project_rename', await call('PATCH', `/projects/${pid}`, { name: '합성 예제 (이름 변경)' }));
await save('project_delete', await call('DELETE', `/projects/${pid}`));

console.log(`기록: ${written.length}개 (${written.join(', ')})`);

// 8·9단계 고정 응답 (F4; 별도 프로젝트를 만들고 끝나면 지움)
await import('./record-fixtures-f4.mjs');
// F2 기록 세트 (작업 상태·프로파일·변수 매핑·요인분석·신뢰도·측정 모형; 파일 이름 f2_*)
await import('./record-fixtures-f2.mjs');
