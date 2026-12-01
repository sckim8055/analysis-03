// F10 고정 응답 기록 (계정 모드). 파일 이름은 f10_ 로 시작한다. 합성 자료만 쓰고 이메일은 모두 *@example.org.
//
// 준비 (모두 셸에서만; 저장소에 쓰지 않음):
//   - 빈 데이터베이스와 저장소 밖의 키 폴더로 계정 모드 서버를 띄운다: ANALYSIS03_ACCESS=accounts,
//     ANALYSIS03_PUBLIC_ORIGIN=http://127.0.0.1:<포트>, ANALYSIS03_MAIL_BACKEND=log, ANALYSIS03_ADMIN_EMAILS=admin@example.org,
//     ANALYSIS03_SESSION_PEPPER=…, ANALYSIS03_MAIL_FROM='analysis-03 <noreply@example.org>' (docs/accounts.md "로컬에서 계정 모드
//     시험하기"). 서버의 stdout·stderr 를 파일로 받는다 (메일 대신 링크·코드가 그 로그에 찍힘).
//   - ANALYSIS03_API=http://127.0.0.1:<포트> ANALYSIS03_SERVER_LOG=<서버 로그 파일> ANALYSIS03_DSN=<같은 DB>
//       node scripts/record-fixtures-accounts.mjs
//     ANALYSIS03_DSN 은 기록이 일부러 낸 로그인 실패 수를 지우고(같은 주소에서 다음 기록이 막히지 않게) 관리자 세션의
//     재인증 시각을 앞당겨(403 reauth_required 를 기록하려고) psql 로 고치는 데에만 쓴다 — 시험용 데이터베이스에만 쓴다.
//   - 접속 방식이 launch·local 인 서버에 붙이면 GET /auth/config 응답 하나만 f10_config_legacy_<방식> 으로 기록하고 끝낸다
//     (ANALYSIS03_F10_LEGACY=launch|local). Turnstile 을 켠 계정 모드 서버면 ANALYSIS03_F10_TURNSTILE=1 로 설정 응답 하나만
//     (f10_config_turnstile; 사이트 키는 공개 값).
//   - T-52: 서버는 AUTH_INFLIGHT=2 로 띄운다 (인증 경로 동시 처리 한도 429 busy 를 기록하려고; 기록은 그 밖에는 한 번에
//     하나씩 보냄). 가입 정원 응답(f10_signup_full)은 같은 데이터베이스로 SITE_MAX_USERS=1 서버를 다시 띄워
//     ANALYSIS03_F10_FULL=1 로 하나만 기록한다 (관리자 계정이 남아 있어 정원이 참). launch 서버에 붙인 실행
//     (ANALYSIS03_F10_LEGACY=launch)은 프록시 머리글 거절 응답(f10_proxied_request)도 기록한다.
//
//   - T-53: 가입은 이메일만, 약관 동의·표시 이름은 확인할 때 (verify). 확인·재설정 링크 미리 보기(…/peek), 다른 계정으로
//     로그인된 채 남의 링크를 쓰려 할 때의 409 signed_in_as_other 도 기록한다. 기록은 모두 127.0.0.1 한 곳에서 오므로 서버를
//     SIGNUP_PENDING_PER_CLIENT_DAY=50 SIGNUP_PENDING_PER_48_DAY=50 MAIL_SIGNUP_PER_CLIENT_DAY=50 MAIL_SIGNUP_PER_48_DAY=50
//     MAIL_AUTH_PER_CLIENT_DAY=100 MAIL_AUTH_PER_48_DAY=100 으로 띄운다 (클라이언트별 하루 한도에 걸리지 않게).
//
//   - T-54: 확인·재설정은 링크를 받은 주소 전체를 함께 보낸다 (로그인하지 않았으면 서버가 비교). 로그인 코드는 요청한
//     브라우저의 쿠키(__Host-a03_code)가 있어야 하므로 클라이언트마다 __Host-a03_* 쿠키를 모두 들고 다닌다. 서버는
//     MAIL_PROVIDER_DAY 가 필요하다 (메일 = 로그면 없어도 됨). 가입 메일 예산을 다 쓴 설정(f10_config_mail_out)은
//     MAIL_SIGNUP_DAY=1 서버에 ANALYSIS03_F10_MAILOUT=1, 초대 전용(f10_config_invite·f10_signup_invite_required)은
//     SIGNUP_MODE=invite 서버에 ANALYSIS03_F10_INVITE=1 로 따로 기록한다.
//
// 링크 토큰·코드·쿠키는 메모리에만 두고, 기록 뒤 모든 고정 응답에 그 값과 example.org 가 아닌 주소가 없는지 확인한다.
// 기록이 만든 계정은 끝에 지운다 (관리자 계정은 남음 — 데이터베이스째 지울 것).
import { execFileSync } from 'node:child_process';
import { mkdir, readFile, writeFile } from 'node:fs/promises';

const ORIGIN = process.env.ANALYSIS03_API || 'http://127.0.0.1:8765';
const BASE = `${ORIGIN}/api/v1`;
const OUT = new URL('../src/test/fixtures/', import.meta.url);
const LOG = process.env.ANALYSIS03_SERVER_LOG || '';
const DSN = process.env.ANALYSIS03_DSN || '';
const PASSWORD = 'synthetic passphrase for tests 1';
const PASSWORD2 = 'another synthetic passphrase 22';
const ADMIN = 'admin@example.org';
const USER2 = 'user-two@example.org';
const CODE_ONLY = 'code-only@example.org';
const SECRETS = new Set();
const written = [];

// ---- 인증 경로 요청 한도 (주소마다 분당 30): 60초에 25번을 넘지 않게 기다린다 ----
const authTimes = [];
async function paceAuth(path) {
  if (!path.startsWith('/auth/')) return;
  const now = Date.now();
  while (authTimes.length && now - authTimes[0] > 60000) authTimes.shift();
  if (authTimes.length >= 25) {
    const wait = 60000 - (now - authTimes[0]) + 500;
    console.log(`인증 경로 한도: ${Math.ceil(wait / 1000)}초 기다림`);
    await new Promise((r) => setTimeout(r, wait));
    authTimes.shift();
  }
  authTimes.push(Date.now());
}

class Client {
  constructor(name) {
    this.name = name;
    this.cookie = null;
    this.extra = new Map(); // T-54: __Host-a03_code·__Host-a03_device
  }
  async call(method, path, body, { headers = {}, raw = false } = {}) {
    await paceAuth(path);
    const h = { Accept: 'application/json', 'X-Requested-With': 'a03', ...headers };
    const jar = [this.cookie, ...[...this.extra].map(([k, v]) => `${k}=${v}`)].filter(Boolean);
    if (jar.length) h.Cookie = jar.join('; ');
    let payload;
    if (body instanceof FormData) payload = body;
    else if (body !== undefined) {
      h['Content-Type'] = 'application/json';
      payload = JSON.stringify(body);
    } else if (method !== 'GET') h['Content-Type'] = 'application/json';
    const res = await fetch(BASE + path, { method, headers: h, body: payload });
    for (const c of res.headers.getSetCookie()) {
      const other = /^(__Host-a03_(?:code|device))=([^;]*)/.exec(c);
      if (other) {
        if (other[2]) {
          this.extra.set(other[1], other[2]);
          SECRETS.add(other[2]);
        } else this.extra.delete(other[1]);
      }
      const m = /^__Host-a03_session=([^;]*)/.exec(c);
      if (m) {
        this.cookie = m[1] ? `__Host-a03_session=${m[1]}` : null;
        if (m[1]) SECRETS.add(m[1]);
      }
    }
    const json = raw ? null : await res.json();
    return { status: res.status, body: json };
  }
}

function sql(statement) {
  if (!DSN) throw new Error('ANALYSIS03_DSN 이 필요함 (시험용 데이터베이스)');
  execFileSync('psql', [DSN, '-q', '-c', statement], { stdio: ['ignore', 'ignore', 'inherit'] });
}

/** 기록이 일부러 낸 로그인 실패를 지운다 (주소별 물러서기가 다음 기록을 막지 않게). */
function clearFailures() {
  sql("DELETE FROM rate_counter WHERE key LIKE 'login_fail:%'");
}

// ---- 서버 로그의 개발용 메일 ----
let logOffset = 0;
async function logText() {
  if (!LOG) throw new Error('ANALYSIS03_SERVER_LOG (서버 로그 파일) 이 필요함');
  return readFile(LOG, 'utf8');
}
async function markLog() {
  logOffset = (await logText()).length;
}
/** markLog 뒤에 새로 찍힌 메일에서 값 하나 (링크 토큰 또는 6자리 코드). */
async function nextMail(kind) {
  for (let i = 0; i < 100; i += 1) {
    const text = (await logText()).slice(logOffset);
    let m = null;
    if (kind === 'code') m = /로그인 코드[^\n]*\n(?:[^\n]*\n)*?\s*(\d{6})\s*\n/.exec(text);
    else m = new RegExp(`#/${kind}\\?token=([A-Za-z0-9_-]+)`).exec(text);
    if (m) {
      SECRETS.add(m[1]);
      logOffset += m.index + m[0].length;
      return m[1];
    }
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error(`서버 로그에서 ${kind} 메일을 찾지 못함`);
}

async function save(name, rec) {
  const text = JSON.stringify(rec, null, 2) + '\n';
  for (const s of SECRETS) if (text.includes(s)) throw new Error(`비밀 값이 고정 응답에 들어감: ${name}`);
  for (const m of text.matchAll(/[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+)/g)) {
    if (m[1].toLowerCase() !== 'example.org') throw new Error(`example.org 가 아닌 주소: ${name}`);
  }
  await writeFile(new URL(`f10_${name}.json`, OUT), text, 'utf8');
  written.push(name);
  return rec;
}

function must(rec, status, what) {
  if (rec.status !== status) throw new Error(`${what}: HTTP ${rec.status} ${JSON.stringify(rec.body)}`);
  return rec.body;
}

await mkdir(OUT, { recursive: true });
const anon = new Client('anon');
const config = await anon.call('GET', '/auth/config');
const legacy = process.env.ANALYSIS03_F10_LEGACY || '';
if (legacy) {
  if (config.status === 200) throw new Error('계정 모드 서버임 (ANALYSIS03_F10_LEGACY 를 빼고 실행)');
  await save(`config_legacy_${legacy}`, config);
  if (legacy === 'launch') {
    // T-52: launch·local 모드는 프록시·터널 머리글이 있는 요청을 403 proxied_request 로 거부
    await save(
      'proxied_request',
      await anon.call('GET', '/health', undefined, { headers: { 'X-Forwarded-For': '203.0.113.5' } }),
    );
  }
  console.log(`F10 고정 응답: config_legacy_${legacy} (HTTP ${config.status})`);
  process.exit(0);
}
must(config, 200, 'config');
// Turnstile 을 켠 계정 모드 서버 (Cloudflare 가 문서에 공개한 시험용 키로 띄움): 설정 응답 하나만 기록하고 끝낸다
if (process.env.ANALYSIS03_F10_TURNSTILE === '1') {
  if (!config.body.turnstile_site_key) throw new Error('서버에 TURNSTILE_SITE_KEY 가 없음');
  await save('config_turnstile', config);
  console.log('F10 고정 응답: config_turnstile');
  process.exit(0);
}
// T-52: 정원이 찬 서버 (SITE_MAX_USERS=1, 관리자 계정이 이미 있음): 가입 응답 하나만
if (process.env.ANALYSIS03_F10_FULL === '1') {
  const full = await anon.call('POST', '/auth/signup', { email: 'late-full@example.org' });
  must(full, 403, 'signup_full');
  await save('signup_full', full);
  console.log('F10 고정 응답: signup_full');
  process.exit(0);
}
// T-54 (N5): 가입 메일 예산을 다 쓴 서버 (MAIL_SIGNUP_DAY=1): 가입 하나 뒤의 설정 응답 하나만
if (process.env.ANALYSIS03_F10_MAILOUT === '1') {
  must(await anon.call('POST', '/auth/signup', { email: 'first-mail@example.org' }), 202, 'signup_mailout');
  const out = await anon.call('GET', '/auth/config');
  if (out.body.signup_mail_available !== false) throw new Error('서버가 MAIL_SIGNUP_DAY=1 이 아님');
  await save('config_mail_out', out);
  console.log('F10 고정 응답: config_mail_out');
  process.exit(0);
}
// T-54 (N8): 초대로만 가입받는 서버 (SIGNUP_MODE=invite): 설정과 초대 없는 가입
if (process.env.ANALYSIS03_F10_INVITE === '1') {
  if (config.body.signup_mode !== 'invite') throw new Error('서버가 SIGNUP_MODE=invite 가 아님');
  await save('config_invite', config);
  await save(
    'signup_invite_required',
    await anon.call('POST', '/auth/signup', { email: 'no-invite@example.org' }),
  );
  console.log('F10 고정 응답: config_invite, signup_invite_required');
  process.exit(0);
}
await save('config', config);
await save('legal', await anon.call('GET', '/legal'));
const terms = config.body.terms_version;

// ---- 가입 (관리자) ----
const admin = new Client('admin');
// T-53: 가입은 이메일만 (약관 동의·표시 이름은 확인할 때)
const signupBody = (email, extra = {}) => ({ email, ...extra });
// T-54 (N9): 로그인하지 않은 확인은 링크를 받은 주소 전체를 함께
const verifyBody = (token, email, extra = {}) => ({
  token,
  accept_terms: true,
  terms_version: terms,
  email,
  ...extra,
});
await save('signup_invalid_email', await anon.call('POST', '/auth/signup', signupBody('not-an-address')));
// T-52: 가입은 비밀번호를 받지 않는다 (모르는 필드 → 422 invalid_request)
await save(
  'signup_password_rejected',
  await anon.call('POST', '/auth/signup', signupBody('short@example.org', { password: PASSWORD })),
);
// T-53: 가입 때 표시 이름·약관 동의를 보내면 모르는 필드 (422)
await save(
  'signup_terms_rejected',
  await anon.call(
    'POST',
    '/auth/signup',
    signupBody('short@example.org', { accept_terms: true, terms_version: terms }),
  ),
);
await markLog();
const accepted = await save('signup_accepted', await admin.call('POST', '/auth/signup', signupBody(ADMIN)));
must(accepted, 202, 'signup');
const verifyToken = await nextMail('verify');
// T-53: 확인 화면은 먼저 쓰지 않는 미리 보기로 가린 주소를 보여 준다
must(
  await save('verify_peek', await anon.call('POST', '/auth/verify/peek', { token: verifyToken })),
  200,
  'peek',
);
await save(
  'verify_terms_outdated',
  await admin.call(
    'POST',
    '/auth/verify',
    verifyBody(verifyToken, ADMIN, { terms_version: '0000000000000000' }),
  ),
);
// T-54 (N9): 주소를 주지 않거나 다른 주소면 링크를 쓰지 않는다
await save(
  'verify_email_required',
  await admin.call('POST', '/auth/verify', { token: verifyToken, accept_terms: true, terms_version: terms }),
);
await save(
  'verify_email_mismatch',
  await admin.call('POST', '/auth/verify', verifyBody(verifyToken, 'someone-else@example.org')),
);
must(
  await save(
    'verify_ok',
    await admin.call('POST', '/auth/verify', verifyBody(verifyToken, ADMIN, { display_name: '관리자' })),
  ),
  200,
  'verify',
);
await save('verify_invalid', await anon.call('POST', '/auth/verify', verifyBody(verifyToken, ADMIN)));
await save('verify_peek_invalid', await anon.call('POST', '/auth/verify/peek', { token: verifyToken }));
await save('me_after_verify', await admin.call('GET', '/auth/me')); // first_password_allowed: true
// T-52: 확인 링크로 로그인한 세션은 15분 안에 메일 코드 없이 첫 비밀번호를 만든다 (규칙 위반은 422)
await save(
  'password_first_too_short',
  await admin.call('POST', '/auth/password/change', { new_password: 'short' }),
);
await save(
  'password_first_too_common',
  await admin.call('POST', '/auth/password/change', { new_password: 'password1234' }),
);
must(
  await save(
    'password_first_ok',
    await admin.call('POST', '/auth/password/change', { new_password: PASSWORD }),
  ),
  200,
  'first password',
);
await save('me_admin', await admin.call('GET', '/auth/me'));
await save('me_anonymous', await anon.call('GET', '/auth/me'));
await save('projects_anonymous', await anon.call('GET', '/projects'));
// (Authorization 머리글 거절 401 bearer_not_accepted 는 기록하지 않는다: 문구의 'Bearer' 가 고정 응답 위생 규칙에 걸림)
await save(
  'csrf_failed',
  await anon.call(
    'POST',
    '/auth/login',
    { email: ADMIN, password: 'x' },
    { headers: { 'X-Requested-With': '' } },
  ),
);
await save('session_launch_disabled', await anon.call('POST', '/session', { mode: 'local' }));

// ---- 로그인·로그아웃 ----
await save('logout', await admin.call('POST', '/auth/logout', {}));
await save(
  'login_invalid',
  await anon.call('POST', '/auth/login', { email: ADMIN, password: 'wrong password 123' }),
);
clearFailures();
await save('login_ok', await admin.call('POST', '/auth/login', { email: ADMIN, password: PASSWORD }));

// ---- 코드 로그인 ----
const codeClient = new Client('code');
await markLog();
await save('code_requested', await codeClient.call('POST', '/auth/code/request', { email: ADMIN }));
const code = await nextMail('code');
const wrong = code === '000000' ? '111111' : '000000';
await save('code_invalid', await codeClient.call('POST', '/auth/code/login', { email: ADMIN, code: wrong }));
clearFailures();
await save('code_login_ok', await codeClient.call('POST', '/auth/code/login', { email: ADMIN, code }));
await codeClient.call('POST', '/auth/logout', {});

// ---- 내 계정 ----
await save('me_named', await admin.call('PATCH', '/auth/me', { display_name: '관리자 (합성)' }));
const project = must(await admin.call('POST', '/projects', { name: 'F10 합성 프로젝트' }), 201, 'project');
await save('projects_list', await admin.call('GET', '/projects'));
await save('me_with_project', await admin.call('GET', '/auth/me'));
await save(
  'password_change_invalid',
  await admin.call('POST', '/auth/password/change', {
    current_password: 'not my password 1',
    new_password: PASSWORD2,
  }),
);
clearFailures();
await save(
  'password_change_too_short',
  await admin.call('POST', '/auth/password/change', {
    current_password: PASSWORD,
    new_password: 'short',
  }),
);
await save(
  'password_changed',
  await admin.call('POST', '/auth/password/change', { current_password: PASSWORD, new_password: PASSWORD2 }),
);

// ---- 두 번째 사용자 (일반) ----
const user2 = new Client('user2');
await markLog();
must(await user2.call('POST', '/auth/signup', signupBody(USER2)), 202, 'signup2');
must(await user2.call('POST', '/auth/verify', verifyBody(await nextMail('verify'), USER2)), 200, 'verify2');
must(await user2.call('POST', '/auth/password/change', { new_password: PASSWORD }), 200, 'password2');
await save('me_user', await user2.call('GET', '/auth/me'));
await save('projects_other_user', await user2.call('GET', '/projects'));
await save('project_of_other_user', await user2.call('GET', `/projects/${project.id}`));
await save('admin_forbidden', await user2.call('GET', '/admin/users'));
const user2Id = (await user2.call('GET', '/auth/me')).body.id;

// ---- 관리자 ----
await save('admin_users', await admin.call('GET', '/admin/users'));
await save('admin_usage', await admin.call('GET', '/admin/usage'));
await save('admin_settings', await admin.call('GET', '/admin/settings'));
await save('admin_settings_closed', await admin.call('PUT', '/admin/settings', { signup_open: false }));
await save('config_closed', await anon.call('GET', '/auth/config'));
await save('signup_closed', await anon.call('POST', '/auth/signup', signupBody('late@example.org')));
must(await admin.call('PUT', '/admin/settings', { signup_open: true }), 200, 'reopen');
await save(
  'admin_quotas',
  await admin.call('PUT', `/admin/users/${user2Id}/quotas`, { overrides: { projects: 1, upload_bytes: 64 } }),
);
await save('admin_disable', await admin.call('POST', `/admin/users/${user2Id}/disable`, {}));
await save('me_disabled_session', await user2.call('GET', '/auth/me'));
await save('login_disabled', await user2.call('POST', '/auth/login', { email: USER2, password: PASSWORD }));
await save('admin_enable', await admin.call('POST', `/admin/users/${user2Id}/enable`, {}));
const adminId = (await admin.call('GET', '/auth/me')).body.id;
await save('admin_disable_self', await admin.call('POST', `/admin/users/${adminId}/disable`, {}));
// 재인증: 세션의 재인증 시각을 16분 앞당겨 서버가 요구하게 한다 (시험용 DB)
sql("UPDATE session SET auth_at = auth_at - interval '16 minutes' WHERE revoked_at IS NULL");
await save('admin_reauth_required', await admin.call('GET', '/admin/usage'));
await save('reauth_invalid', await admin.call('POST', '/auth/reauth', { password: 'not my password 1' }));
clearFailures();
await save('reauth_ok', await admin.call('POST', '/auth/reauth', { password: PASSWORD2 }));
await save('admin_audit', await admin.call('GET', '/admin/audit?limit=20'));
// T-54 (N8): 초대 목록 (링크 자체는 만들 때 한 번만 나오는 비밀이라 기록하지 않음 — 만들기만 하고 목록을 기록)
must(await admin.call('POST', '/admin/invites', { count: 30, days: 14, note: '합성 수업' }), 201, 'invite');
await save('admin_invites', await admin.call('GET', '/admin/invites'));

// ---- 한도 (두 번째 사용자: 프로젝트 1개, 업로드 64 바이트) ----
clearFailures();
must(await user2.call('POST', '/auth/login', { email: USER2, password: PASSWORD }), 200, 'login2');
const p2 = must(await user2.call('POST', '/projects', { name: '한도 시험' }), 201, 'p2');
await save('project_quota', await user2.call('POST', '/projects', { name: '두 번째' }));
const form = new FormData();
form.append('file', new Blob(['a,b\n' + '1,2\n'.repeat(40)]), 'quota.csv');
await save('upload_too_large', await user2.call('POST', `/projects/${p2.id}/uploads`, form));

// ---- 코드 전용 계정 (비밀번호 없이) — T-53: 확인 전에는 코드를 보내지 않으므로 확인 링크로 확인한 뒤 코드로 로그인 ----
const codeOnly = new Client('code-only');
await markLog();
must(await codeOnly.call('POST', '/auth/signup', signupBody(CODE_ONLY)), 202, 'signup3');
const codeOnlyToken = await nextMail('verify');
// T-53: 다른 계정(관리자)으로 로그인된 브라우저가 이 링크를 열면: 미리 보기는 알려 주고, 확인은 409 (토큰을 쓰지 않음)
await save('verify_peek_other', await admin.call('POST', '/auth/verify/peek', { token: codeOnlyToken }));
await save(
  'verify_signed_in_as_other',
  await admin.call('POST', '/auth/verify', verifyBody(codeOnlyToken, CODE_ONLY)),
);
must(await codeOnly.call('POST', '/auth/verify', verifyBody(codeOnlyToken, CODE_ONLY)), 200, 'verify3');
must(await codeOnly.call('POST', '/auth/logout', {}), 200, 'logout3');
await markLog();
must(await codeOnly.call('POST', '/auth/code/request', { email: CODE_ONLY }), 202, 'code3');
must(
  await codeOnly.call('POST', '/auth/code/login', { email: CODE_ONLY, code: await nextMail('code') }),
  200,
  'code login 3',
);
await save('me_code_only', await codeOnly.call('GET', '/auth/me'));
await save(
  'password_create_no_code',
  await codeOnly.call('POST', '/auth/password/change', { new_password: PASSWORD2 }),
);
clearFailures();

// ---- 재설정 ----
await markLog();
await save('reset_requested', await anon.call('POST', '/auth/password/reset-request', { email: USER2 }));
await save(
  'reset_requested_unknown',
  await anon.call('POST', '/auth/password/reset-request', { email: 'nobody@example.org' }),
);
const resetToken = await nextMail('reset');
await save('reset_peek', await anon.call('POST', '/auth/password/reset/peek', { token: resetToken }));
// T-53: 다른 계정(관리자)으로 로그인된 채 남의 재설정 링크 → 409, 토큰은 그대로
await save(
  'reset_signed_in_as_other',
  await admin.call('POST', '/auth/password/reset', { token: resetToken, new_password: PASSWORD2 }),
);
await save(
  'reset_too_short',
  await anon.call('POST', '/auth/password/reset', { token: resetToken, new_password: 'short', email: USER2 }),
);
const resetter = new Client('resetter');
await save(
  'reset_ok',
  await resetter.call('POST', '/auth/password/reset', {
    token: resetToken,
    new_password: PASSWORD2,
    email: USER2,
  }),
);
await save(
  'reset_invalid',
  await anon.call('POST', '/auth/password/reset', {
    token: resetToken,
    new_password: PASSWORD2,
    email: USER2,
  }),
);
await save('me_after_reset_old_session', await user2.call('GET', '/auth/me'));
await save('resend_accepted', await anon.call('POST', '/auth/resend-verification', { email: CODE_ONLY }));

// ---- 계정 삭제 ----
await save('delete_invalid', await resetter.call('DELETE', '/auth/me', { password: 'not my password 1' }));
clearFailures();
await save('delete_ok', await resetter.call('DELETE', '/auth/me', { password: PASSWORD2 }));
await save('me_after_delete', await resetter.call('GET', '/auth/me'));

// ---- 코드 요청 한도 (T-52: (주소, 클라이언트) 마다 15분 3번 — 넘어도 같은 202, 보내지 않음) ----
let last = null;
for (let i = 0; i < 4; i += 1)
  last = await anon.call('POST', '/auth/code/request', { email: 'limit@example.org' });
await save('code_request_over_limit', last);

// ---- T-52: 인증 경로 동시 처리 한도 (서버 AUTH_INFLIGHT=2): 4개를 한꺼번에 → 429 busy ----
await new Promise((r) => setTimeout(r, 61000)); // 주소별 분당 한도와 겹치지 않게
authTimes.length = 0;
const burst = await Promise.all(
  [0, 1, 2, 3].map(async (i) => {
    const res = await fetch(`${BASE}/auth/code/request`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'a03' },
      body: JSON.stringify({ email: `busy${i}@example.org` }),
    });
    return { status: res.status, body: await res.json() };
  }),
);
const busy = burst.find((x) => x.status === 429);
if (!busy) throw new Error('429 busy 를 받지 못함 (서버를 AUTH_INFLIGHT=2 로 띄웠는지 확인)');
await save('auth_busy', busy);

// ---- 로그인 물러서기 (실패 5번 뒤 429 too_many_attempts) — 마지막에 (같은 주소의 로그인을 막으므로) ----
for (let i = 0; i < 6; i += 1)
  last = await anon.call('POST', '/auth/login', {
    email: 'throttle@example.org',
    password: 'wrong password 123',
  });
await save('login_throttled', last);
clearFailures();

// 정리: 기록용 계정 지우기 (관리자는 남음)
await markLog();
must(await codeOnly.call('POST', '/auth/code/request', { email: CODE_ONLY }), 202, 'code-del');
must(await codeOnly.call('DELETE', '/auth/me', { code: await nextMail('code') }), 200, 'delete3');

// ---- 주소마다 인증 경로 분당 한도 (429 too_many_requests + detail.retry_after) — 맨 마지막 (이 주소를 1분 막음) ----
authTimes.length = 0;
let limited = null;
for (let i = 0; i < 90 && limited === null; i += 1) {
  const res = await fetch(`${BASE}/auth/code/request`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'a03' },
    body: JSON.stringify({ email: 'rate@example.org' }),
  });
  if (res.status === 429) limited = { status: res.status, body: await res.json() };
  else await res.arrayBuffer();
}
if (!limited) throw new Error('429 too_many_requests 를 받지 못함');
await save('code_too_many', limited);

// 마지막 위생 검사: 쓴 모든 파일
for (const name of written) {
  const text = await readFile(new URL(`f10_${name}.json`, OUT), 'utf8');
  for (const s of SECRETS) if (text.includes(s)) throw new Error(`비밀 값: ${name}`);
}
console.log(`F10 고정 응답 ${written.length}개: ${written.join(', ')}`);
