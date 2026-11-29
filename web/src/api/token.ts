// 로컬 접속 토큰.
// - 주소 조각(#token=…)에서 한 번 읽고, 메모리와 sessionStorage 에 둔다.
// - 읽은 즉시 history.replaceState 로 주소에서 지운다 (브라우저 기록·화면 공유에 남지 않게).
// - 요청에는 Authorization: Bearer 머리글로만 보낸다 (쿼리 문자열·로그·오류 보고에 넣지 않음).

export const TOKEN_STORAGE_KEY = 'analysis03.token';

let memoryToken: string | null = null;

/** 서버 규칙과 같은 꼴: 공백 없는 ASCII (길이 검사는 서버가 한다). */
function plausible(token: string): boolean {
  return token.length > 0 && token.length <= 512 && /^[\x21-\x7e]+$/.test(token);
}

function tokenFromHash(hash: string): string | null {
  if (!hash.startsWith('#')) return null;
  const params = new URLSearchParams(hash.slice(1));
  const value = params.get('token');
  return value !== null && plausible(value) ? value : null;
}

interface Env {
  location: Pick<Location, 'hash' | 'pathname' | 'search'>;
  history: Pick<History, 'replaceState' | 'state'>;
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;
}

function defaultEnv(): Env {
  return { location: window.location, history: window.history, storage: window.sessionStorage };
}

/** 앱 시작 때 한 번 부른다. 주소 조각에 토큰이 있으면 옮겨 담고 주소에서 지운다. */
export function initToken(env: Env = defaultEnv()): string | null {
  const fromHash = tokenFromHash(env.location.hash);
  if (env.location.hash.includes('token=')) {
    // 토큰이 맞든 틀리든 주소에서는 언제나 지운다.
    env.history.replaceState(env.history.state, '', env.location.pathname + env.location.search);
  }
  if (fromHash !== null) {
    memoryToken = fromHash;
    try {
      env.storage.setItem(TOKEN_STORAGE_KEY, fromHash);
    } catch {
      // sessionStorage 를 쓸 수 없으면 메모리에만 둔다.
    }
    return memoryToken;
  }
  try {
    const stored = env.storage.getItem(TOKEN_STORAGE_KEY);
    memoryToken = stored !== null && plausible(stored) ? stored : null;
  } catch {
    memoryToken = null;
  }
  return memoryToken;
}

export function getToken(): string | null {
  return memoryToken;
}

export function clearToken(storage: Pick<Storage, 'removeItem'> = window.sessionStorage): void {
  memoryToken = null;
  try {
    storage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // 무시
  }
}

/** 시험용: 메모리 토큰을 직접 정한다. */
export function setTokenForTests(token: string | null): void {
  memoryToken = token;
}
