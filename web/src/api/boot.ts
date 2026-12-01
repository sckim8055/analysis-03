// F10: 앱 시작 (main.tsx 가 라우터를 그리기 전에 한 번). 서버의 접속 방식을 GET /api/v1/auth/config 로 정한다.
// 1. 동기로 곧바로: 주소 조각의 #launch=·#token= (T-43) 과 계정 모드 메일 링크 #/verify?token=·#/reset?token= 을 읽고
//    history.replaceState 로 주소에서 지운다 (값은 이 모듈의 메모리에만 잠시 둔다; 저장하지 않음, 콘솔에 쓰지 않음).
//    메일 링크면 주소를 /verify 또는 /reset 경로로 바꾼다 (토큰 없이).
// 2. GET /auth/config (토큰 없이):
//    - 200 → 계정 모드. launch·token 값과 저장된 세션 토큰은 버리고(쓰지 않음), 로컬 세션 끝점도 부르지 않는다.
//      메일 링크 토큰은 확인·재설정 화면이 한 번 꺼내 쓴다 (takeAccountLink).
//    - 계정 모드가 아니라고 분명히 답함 (403 accounts_off, launch·local 서버가 토큰 없는 요청에 주는 401 unauthorized,
//      이 끝점이 없는 예전 서버의 404) → 지금까지의 흐름 그대로 (session.ts 의 continueSession; 메일 링크 값은 버림).
//    - 그 밖 (서버에 닿지 못함, 429 요청 한도, 5xx …) → boot_failed (다시 시도; 값은 메모리에 남아 있음). 계정 모드 서버의
//      429 를 "계정 모드 아님" 으로 읽어 로컬 세션을 요청하지 않게.
import { accountsApi } from './accounts';
import { setAccessMode } from './access';
import { ApiError } from './client';
import { continueSession } from './session';
import { clearToken, defaultEnv, initToken, type Env } from './token';

/** T-54 (N8): signup = 초대 링크 '#/signup?invite=…' (토큰은 invite) */
export type AccountLinkKind = 'verify' | 'reset' | 'signup';
export interface AccountLink {
  kind: AccountLinkKind;
  token: string;
}

/** 서버 토큰 꼴 (urlsafe base64, 10~100자; 서버 TokenRequest 와 같은 길이 범위) */
const LINK_TOKEN = /^[A-Za-z0-9_-]{10,100}$/;

/** 주소 조각 '#/verify?token=…' · '#/reset?token=…' → 링크 (아니면 null; 꼴이 틀린 토큰은 kind 만 남기고 token ''). */
export function accountLinkOf(hash: string): AccountLink | null {
  const m = /^#\/(verify|reset|signup)(?:\?(.*))?$/.exec(hash);
  if (!m) return null;
  const token = new URLSearchParams(m[2] ?? '').get(m[1] === 'signup' ? 'invite' : 'token') ?? '';
  return { kind: m[1] as AccountLinkKind, token: LINK_TOKEN.test(token) ? token : '' };
}

let pendingHash: string | null = null;
let pendingLink: AccountLink | null = null;

/** 확인·재설정 화면이 메일 링크 토큰을 한 번만 꺼낸다 (두 번째부터 null). */
export function takeAccountLink(kind: AccountLinkKind): string | null {
  if (pendingLink === null || pendingLink.kind !== kind) return null;
  const token = pendingLink.token;
  pendingLink = null;
  return token === '' ? null : token;
}

/** 시험용 */
export function setAccountLinkForTests(link: AccountLink | null): void {
  pendingLink = link;
}

function stripFragment(env: Env): void {
  const hash = env.location.hash;
  const link = accountLinkOf(hash);
  const legacy = /(^#|&)(launch|token)=/.test(hash);
  pendingHash = legacy ? hash : null;
  pendingLink = link;
  if (link !== null) {
    env.history.replaceState(env.history.state, '', `/${link.kind}`);
  } else if (legacy) {
    env.history.replaceState(env.history.state, '', env.location.pathname + env.location.search);
  }
}

/** 서버가 계정 모드가 아니라고 분명히 답했는지 */
function notAccounts(err: unknown): boolean {
  if (!(err instanceof ApiError)) return false;
  return (
    (err.status === 401 && err.code === 'unauthorized') ||
    (err.status === 403 && err.code === 'accounts_off') ||
    err.status === 404
  );
}

async function decide(env: Env): Promise<void> {
  setAccessMode('booting');
  let config;
  try {
    config = await accountsApi.config();
  } catch (err) {
    if (notAccounts(err)) {
      // 계정 모드가 아닌 서버: 지금까지의 흐름 (주소에서 이미 지운 값으로)
      pendingLink = null;
      const hash = pendingHash ?? '';
      pendingHash = null;
      const legacyEnv: Env = {
        location: { hash, pathname: env.location.pathname, search: env.location.search },
        history: { state: env.history.state, replaceState: () => undefined }, // 이미 지움
        storage: env.storage,
      };
      setAccessMode('legacy');
      await continueSession(initToken(legacyEnv), legacyEnv);
      return;
    }
    setAccessMode('boot_failed', null, err);
    return;
  }
  // 계정 모드: 실행 코드·토큰 값을 쓰지 않고, 예전 판이 둔 세션 토큰도 지운다.
  pendingHash = null;
  clearToken(env.storage);
  setAccessMode('accounts', config);
}

/** 앱 시작 때 한 번. */
export function boot(env: Env = defaultEnv()): Promise<void> {
  stripFragment(env);
  return decide(env);
}

/** boot_failed 에서 다시 시도 (지운 주소 값은 메모리에 남아 있음). */
export function retryBoot(env: Env = defaultEnv()): Promise<void> {
  return decide(env);
}
