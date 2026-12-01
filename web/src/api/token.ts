// 접속 토큰과 시작 단계 (T-43 시작 흐름).
// - 서버는 시작할 때 `http://127.0.0.1:<포트>/#launch=<일회용 실행 코드>` 를 한 번 출력한다.
//   화면은 시작하자마자 주소 조각에서 코드를 읽고 history.replaceState 로 주소에서 지운 뒤, POST /api/v1/session
//   으로 코드를 이번 서버 시작의 세션 토큰과 바꾼다 (src/api/session.ts; 그 요청에는 토큰을 붙이지 않음).
// - `#token=` 은 서버가 개발 모드(ANALYSIS03_DEV=1)일 때만 통하는 예전 방식이다 (npm run dev·시험용으로 계속 받음).
//   둘 다 있으면 launch 를 쓴다.
// - 토큰은 메모리와 sessionStorage 에만 둔다 (같은 탭을 새로 고치면 다시 씀; 새 탭은 새 실행 주소가 필요).
// - 요청에는 Authorization: Bearer 머리글로만 보낸다 (쿼리 문자열·로그·오류 보고에 넣지 않음).
//   실행 코드도 토큰도 콘솔에 쓰지 않는다.

export const TOKEN_STORAGE_KEY = 'analysis03.token';

/**
 * 시작 단계. pending: 실행 코드를 바꾸는 중 / ready: 토큰 있음 / missing: 토큰도 코드도 없음 /
 * launch_invalid: 서버가 코드를 거절함 (틀림·이미 씀·5분 지남) / launch_failed: 서버에 닿지 못함 (다시 시도 가능).
 * F9 로컬 접속 방식: local_pending: 코드 없이 세션을 받는 중 / local_denied: 서버가 같은 출처 요청으로 보지 않음 (403
 * local_access_denied) / local_failed: 서버에 닿지 못함 (다시 시도 가능). 서버가 launch 방식이면 (403
 * local_access_off) missing.
 */
export type SessionPhase =
  | 'pending'
  | 'ready'
  | 'missing'
  | 'launch_invalid'
  | 'launch_failed'
  | 'local_pending'
  | 'local_denied'
  | 'local_failed';

let memoryToken: string | null = null;
/** null 이면 토큰이 있는지로 정한다 (ready / missing). */
let phase: SessionPhase | null = null;
const listeners = new Set<() => void>();

function notify(): void {
  for (const l of listeners) l();
}

/** 서버 규칙과 같은 꼴: 공백 없는 ASCII (길이 검사는 서버가 한다). 실행 코드도 같은 꼴 (urlsafe base64). */
function plausible(value: string): boolean {
  return value.length > 0 && value.length <= 512 && /^[\x21-\x7e]+$/.test(value);
}

export interface FragmentValues {
  launch: string | null;
  token: string | null;
}

/** 주소 조각의 launch·token 값 (꼴이 맞지 않는 값은 null). */
export function fragmentValues(hash: string): FragmentValues {
  if (!hash.startsWith('#')) return { launch: null, token: null };
  const params = new URLSearchParams(hash.slice(1));
  const pick = (k: string) => {
    const v = params.get(k);
    return v !== null && plausible(v) ? v : null;
  };
  return { launch: pick('launch'), token: pick('token') };
}

export interface Env {
  location: Pick<Location, 'hash' | 'pathname' | 'search'>;
  history: Pick<History, 'replaceState' | 'state'>;
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;
}

export function defaultEnv(): Env {
  return { location: window.location, history: window.history, storage: window.sessionStorage };
}

function store(storage: Env['storage'], token: string): void {
  try {
    storage.setItem(TOKEN_STORAGE_KEY, token);
  } catch {
    // sessionStorage 를 쓸 수 없으면 메모리에만 둔다.
  }
}

export type StartPlan = { kind: 'launch'; code: string } | { kind: 'token' } | { kind: 'none' };

/**
 * 앱 시작 때 한 번, 라우터가 주소를 읽기 전에 부른다 (동기). 주소 조각에 launch·token 이 있으면 (맞든 틀리든)
 * 곧바로 주소에서 지운다. launch 가 있으면 그것을 바꾸어야 한다고 알린다 (예전 토큰보다 앞섬).
 * 없으면 #token= (개발 모드) → sessionStorage 순서로 토큰을 찾는다.
 */
export function initToken(env: Env = defaultEnv()): StartPlan {
  const hash = env.location.hash;
  const values = fragmentValues(hash);
  if (/(^#|&)(launch|token)=/.test(hash)) {
    env.history.replaceState(env.history.state, '', env.location.pathname + env.location.search);
  }
  if (values.launch !== null) {
    memoryToken = null;
    phase = 'pending';
    notify();
    return { kind: 'launch', code: values.launch };
  }
  if (values.token !== null) {
    memoryToken = values.token;
    store(env.storage, values.token);
    phase = null;
    notify();
    return { kind: 'token' };
  }
  try {
    const stored = env.storage.getItem(TOKEN_STORAGE_KEY);
    memoryToken = stored !== null && plausible(stored) ? stored : null;
  } catch {
    memoryToken = null;
  }
  phase = null;
  notify();
  return memoryToken === null ? { kind: 'none' } : { kind: 'token' };
}

/** 실행 코드를 바꾸어 받은 세션 토큰을 둔다 (메모리 + sessionStorage). */
export function acceptSessionToken(token: string, storage: Env['storage'] = window.sessionStorage): boolean {
  if (!plausible(token)) return false;
  memoryToken = token;
  store(storage, token);
  phase = null;
  notify();
  return true;
}

/** F9: 실행 코드 없이 로컬 세션을 받는 중으로 둔다. */
export function beginLocal(): void {
  memoryToken = null;
  phase = 'local_pending';
  notify();
}

/** 실행 코드 교환(또는 F9 로컬 세션)이 끝나지 못했을 때 (거절 또는 연결 실패). 저장된 예전 토큰은 지운다. */
export function failLaunch(
  kind: 'launch_invalid' | 'launch_failed' | 'missing' | 'local_denied' | 'local_failed',
  storage: Pick<Storage, 'removeItem'> = window.sessionStorage,
): void {
  memoryToken = null;
  try {
    storage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // 무시
  }
  phase = kind;
  notify();
}

/** 다시 시도: 실행 코드를 바꾸는 중으로 되돌린다. */
export function retryLaunch(): void {
  phase = 'pending';
  notify();
}

export function getToken(): string | null {
  return memoryToken;
}

export function getSessionPhase(): SessionPhase {
  if (phase !== null) return phase;
  return memoryToken === null ? 'missing' : 'ready';
}

export function subscribeSession(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function clearToken(storage: Pick<Storage, 'removeItem'> = window.sessionStorage): void {
  memoryToken = null;
  phase = null;
  try {
    storage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // 무시
  }
  notify();
}

/** 시험용: 메모리 토큰을 직접 정한다. */
export function setTokenForTests(token: string | null): void {
  memoryToken = token;
  phase = null;
  notify();
}
