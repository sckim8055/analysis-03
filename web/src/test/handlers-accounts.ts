// F10: 계정 모드 msw 처리기 (기록한 f10_* 응답). 로그인 상태(me)를 기억하는 작은 흉내 서버이며, 시험마다
// useAccounts({...}) 로 켠다 (server.use: 기본 처리기보다 앞섬). 모든 요청에 X-Requested-With: a03 가 있고 Authorization
// 이 없는지 확인한다 (어기면 400 test_header_violation 으로 드러남).
import { http, HttpResponse } from 'msw';
import type { Me } from '../api/types-accounts';
import { setAccessModeForTests } from '../api/access';
import type { Recorded } from './fixtures';
import { fx10 } from './fixtures-f10';
import { API, server } from './server';

type Rec = Recorded<unknown>;

export interface AccountsOptions {
  /** 처음부터 로그인한 사용자 (기본: 로그인 안 함) */
  me?: Me | null;
  /** 끝점별로 기록한 다른 응답 */
  config?: Rec;
  signup?: Rec;
  verify?: Rec;
  /** T-53: 링크 미리 보기 (…/peek) */
  verifyPeek?: Rec;
  resetPeek?: Rec;
  login?: Rec | Rec[];
  codeRequest?: Rec;
  codeLogin?: Rec | Rec[];
  resetRequest?: Rec;
  reset?: Rec;
  passwordChange?: Rec;
  deleteMe?: Rec;
  reauth?: Rec;
  /** 관리자 끝점이 본인 확인을 요구하는지 (재인증하면 풀림) */
  reauthRequired?: boolean;
  adminDisable?: Rec;
  projects?: Rec;
  createProject?: Rec;
}

export interface SeenRequest {
  method: string;
  path: string;
  body: unknown;
  credentials: string;
}

export interface AccountsMock {
  requests: SeenRequest[];
  /** 지금 로그인 상태 */
  me: () => Me | null;
  setMe: (me: Me | null) => void;
  count: (method: string, path: string) => number;
  last: (method: string, path: string) => SeenRequest | undefined;
}

const reply = (rec: Rec) => HttpResponse.json(rec.body as never, { status: rec.status });

export const meOf = (rec: Rec): Me => rec.body as Me;

export function useAccounts(opts: AccountsOptions = {}): AccountsMock {
  setAccessModeForTests('accounts', (opts.config ?? fx10.config).body as never);
  let me: Me | null = opts.me ?? null;
  let reauthed = !opts.reauthRequired;
  const requests: SeenRequest[] = [];
  const queues = new Map<string, Rec[]>();
  const next = (key: string, value: Rec | Rec[] | undefined, fallback: Rec): Rec => {
    if (value === undefined) return fallback;
    if (!Array.isArray(value)) return value;
    if (!queues.has(key)) queues.set(key, [...value]);
    const q = queues.get(key)!;
    return q.length > 1 ? q.shift()! : (q[0] ?? fallback);
  };
  const signIn = (rec: Rec) => {
    if (rec.status === 200) me = rec.body as Me;
    return reply(rec);
  };

  const h = (
    method: 'get' | 'post' | 'put' | 'patch' | 'delete',
    path: string,
    fn: (body: unknown, params: Record<string, string>) => Response | Promise<Response>,
  ) =>
    http[method](`${API}${path}`, async ({ request, params }) => {
      let body: unknown = null;
      if (method !== 'get') {
        try {
          body = await request.clone().json();
        } catch {
          body = null;
        }
      }
      const url = new URL(request.url);
      requests.push({
        method: method.toUpperCase(),
        path: url.pathname.replace('/api/v1', ''),
        body,
        credentials: request.credentials,
      });
      if (request.headers.get('X-Requested-With') !== 'a03' || request.headers.has('Authorization')) {
        return HttpResponse.json(
          { error: { code: 'test_header_violation', message: '', detail: {} } },
          { status: 400 },
        );
      }
      return fn(body, params as Record<string, string>);
    });

  const admin = (rec: Rec) => (reauthed ? reply(rec) : reply(fx10.adminReauthRequired));

  server.use(
    h('get', '/auth/config', () => reply(opts.config ?? fx10.config)),
    h('get', '/legal', () => reply(fx10.legal)),
    h('post', '/auth/signup', () => reply(opts.signup ?? fx10.signupAccepted)),
    h('post', '/auth/resend-verification', () => reply(fx10.resendAccepted)),
    h('post', '/auth/verify/peek', () => reply(opts.verifyPeek ?? fx10.verifyPeek)),
    h('post', '/auth/verify', () => signIn(opts.verify ?? fx10.verifyOk)),
    h('post', '/auth/login', () => signIn(next('login', opts.login, fx10.loginOk))),
    h('post', '/auth/code/request', () => reply(opts.codeRequest ?? fx10.codeRequested)),
    h('post', '/auth/code/login', () => signIn(next('codeLogin', opts.codeLogin, fx10.codeLoginOk))),
    h('post', '/auth/password/reset-request', () => reply(opts.resetRequest ?? fx10.resetRequested)),
    h('post', '/auth/password/reset/peek', () => reply(opts.resetPeek ?? fx10.resetPeek)),
    h('post', '/auth/password/reset', () => signIn(opts.reset ?? fx10.resetOk)),
    h('get', '/auth/me', () => (me ? HttpResponse.json(me) : reply(fx10.meAnonymous))),
    h('patch', '/auth/me', (body) => {
      const name = (body as { display_name: string | null }).display_name;
      if (me) me = { ...me, display_name: name };
      return HttpResponse.json(me);
    }),
    h('delete', '/auth/me', () => {
      const rec = opts.deleteMe ?? fx10.deleteOk;
      if (rec.status === 200) me = null;
      return reply(rec);
    }),
    h('post', '/auth/password/change', () => reply(opts.passwordChange ?? fx10.passwordChanged)),
    h('post', '/auth/reauth', () => {
      const rec = opts.reauth ?? fx10.reauthOk;
      if (rec.status === 200) reauthed = true;
      return reply(rec);
    }),
    h('post', '/auth/logout', () => {
      me = null;
      return reply(fx10.logout);
    }),
    h('post', '/auth/logout-all', () => {
      me = null;
      return reply(fx10.logout);
    }),
    h('get', '/admin/usage', () => admin(fx10.adminUsage)),
    h('get', '/admin/users', () => admin(fx10.adminUsers)),
    h('get', '/admin/settings', () => admin(fx10.adminSettings)),
    h('put', '/admin/settings', () => admin(fx10.adminSettingsClosed)),
    h('get', '/admin/audit', () => admin(fx10.adminAudit)),
    h('get', '/admin/invites', () => admin(fx10.adminInvites)),
    h('post', '/admin/users/:id/disable', () => admin(opts.adminDisable ?? fx10.adminDisable)),
    h('post', '/admin/users/:id/enable', () => admin(fx10.adminEnable)),
    h('put', '/admin/users/:id/quotas', () => admin(fx10.adminQuotas)),
    h('get', '/projects', () =>
      me ? reply(opts.projects ?? fx10.projectsList) : reply(fx10.projectsAnonymous),
    ),
    h('post', '/projects', () => reply(opts.createProject ?? fx10.projectQuota)),
  );

  const match = (m: string, p: string) => (r: SeenRequest) => r.method === m && r.path === p;
  return {
    requests,
    me: () => me,
    setMe: (m) => {
      me = m;
    },
    count: (m, p) => requests.filter(match(m, p)).length,
    last: (m, p) => requests.filter(match(m, p)).at(-1),
  };
}
