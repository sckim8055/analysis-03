// F9 고정 응답 기록 (로컬 접속 방식의 시작 흐름). 자료는 쓰지 않는다 (프로젝트를 만들지 않음).
// 파일 이름은 f9_ 로 시작한다. 서버의 접속 방식에 따라 기록하는 것이 다르다:
// - launch 방식 서버 (기본; npm run fixtures:record 가 마지막에 이 스크립트를 부름):
//     f9_session_local_off   POST /session {"mode":"local"} → 403 local_access_off
// - local 방식 서버 (ANALYSIS03_ACCESS=local, python -m server --with-worker 로 띄워 이 스크립트만 따로):
//     f9_session_local_denied   다른 사이트의 Origin 으로 POST /session {"mode":"local"} → 403 local_access_denied
//     f9_meta_local             GET /meta (access: "local")
//     f9_health_with_worker     GET /health (worker: "up")
//   사용: ANALYSIS03_API=http://127.0.0.1:<포트> node scripts/record-fixtures-f9.mjs
// - 서버와 워커를 따로 띄운 배치 (python -m server + python -m server.worker): ANALYSIS03_F9_HEALTH 설명은 아래.
//     f9_health_worker_seen, f9_health_worker_off
// 성공한 세션 응답(토큰)은 기록하지 않는다. 기록 후 응답 본문에 토큰이 없는지 검사한다.
import { mkdir, writeFile } from 'node:fs/promises';

const ORIGIN = process.env.ANALYSIS03_API || 'http://127.0.0.1:8765';
const BASE = ORIGIN + '/api/v1';
const OUT = new URL('../src/test/fixtures/', import.meta.url);
const written = [];
let TOKEN = '';

async function call(method, path, { body, headers = {} } = {}) {
  const h = { ...headers };
  if (TOKEN) h.Authorization = `Bearer ${TOKEN}`;
  if (method !== 'GET') h['Content-Type'] = 'application/json';
  const res = await fetch(BASE + path, {
    method,
    headers: h,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: res.status, body: await res.json() };
}

async function save(name, rec) {
  const text = JSON.stringify(rec, null, 2) + '\n';
  if (TOKEN && text.includes(TOKEN)) throw new Error(`토큰이 고정 응답에 들어감: ${name}`);
  if (/"token"\s*:/.test(text)) throw new Error(`세션 응답이 고정 응답에 들어감: ${name}`);
  await writeFile(new URL(`f9_${name}.json`, OUT), text, 'utf8');
  written.push(name);
}

await mkdir(OUT, { recursive: true });
// 서버·워커를 따로 띄운 배치(A)의 health: ANALYSIS03_F9_HEALTH=worker_seen (워커 실행 중) 또는 worker_off (워커를 끝내고
// 15초 넘게 지난 뒤). 이 값을 주면 health 하나만 기록하고 끝낸다.
const healthCase = process.env.ANALYSIS03_F9_HEALTH || '';
if (healthCase) {
  const h = await call('GET', '/health');
  const seen = h.body.worker_seen_s;
  const ok =
    h.body.worker === 'external' &&
    (healthCase === 'worker_seen'
      ? typeof seen === 'number' && seen < 15
      : healthCase === 'worker_off' && (seen === null || seen > 15));
  if (!ok) throw new Error(`health 가 ${healthCase} 상태가 아님: ${JSON.stringify(h.body)}`);
  await save(`health_${healthCase}`, h);
  console.log(`F9 고정 응답: health_${healthCase}`);
  process.exit(0);
}
// 브라우저가 같은 출처 요청에 붙이는 머리글을 흉내 낸다 (Node fetch 는 붙이지 않음).
const same = await call('POST', '/session', {
  body: { mode: 'local' },
  headers: { Origin: ORIGIN, 'Sec-Fetch-Site': 'same-origin' },
});
if (same.status === 403 && same.body?.error?.code === 'local_access_off') {
  await save('session_local_off', same);
} else if (same.status === 200 && typeof same.body.token === 'string') {
  TOKEN = same.body.token;
  const denied = await call('POST', '/session', {
    body: { mode: 'local' },
    headers: { Origin: 'http://evil.example', 'Sec-Fetch-Site': 'cross-site' },
  });
  if (denied.status !== 403) throw new Error(`교차 사이트 요청이 거부되지 않음: HTTP ${denied.status}`);
  await save('session_local_denied', denied);
  const meta = await call('GET', '/meta');
  if (meta.status !== 200 || meta.body.access !== 'local') throw new Error('meta.access 가 local 이 아님');
  await save('meta_local', meta);
  const health = await call('GET', '/health');
  if (health.body.worker !== 'up') throw new Error('--with-worker 로 띄운 서버가 아님 (health.worker != up)');
  await save('health_with_worker', health);
} else {
  throw new Error(`예상하지 못한 응답: HTTP ${same.status} ${same.body?.error?.code ?? ''}`);
}
console.log(`F9 고정 응답 ${written.length}개: ${written.join(', ')}`);
