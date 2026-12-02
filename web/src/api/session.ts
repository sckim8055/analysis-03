// 시작 흐름 (T-43 + F9): 토큰 보관은 token.ts 만 한다.
// 1. 주소 조각에 #launch= 실행 코드가 있으면 → 지금처럼 POST /session {"code"} 로 세션 토큰과 바꾼다.
// 2. 아니면 저장된 세션 토큰(같은 탭에 둔 것; token.ts)이 있으면 → 그대로 쓴다.
// 3. 둘 다 없으면 → F9 로컬 접속 방식으로 한 번 시도한다: POST /session {"mode": "local"} (토큰 없이). 서버가
//    ANALYSIS03_ACCESS=local 이고 같은 출처의 요청이면 토큰을 준다. 403 local_access_off (launch 방식 서버) 이면
//    "서버가 출력한 주소로 여세요" 화면(missing), 그 밖의 403 이면 local_denied, 서버에 닿지 못하면 local_failed (다시 시도).
// 코드는 이 모듈의 메모리에만 잠시 둔다 (연결 실패 때 다시 시도하려고; 쓰고 나면 지움). 콘솔에 쓰지 않는다.
import { ApiError, api } from './client';
import {
  acceptSessionToken,
  beginLocal,
  clearToken,
  defaultEnv,
  failLaunch,
  initToken,
  retryLaunch,
  type Env,
  type StartPlan,
} from './token';

let pendingCode: string | null = null;
/** 로컬 세션 요청이 서버에 닿지 못해 다시 시도할 수 있음 */
let pendingLocal = false;

async function exchange(code: string, env: Env): Promise<void> {
  try {
    const res = await api.createSession(code);
    pendingCode = null;
    if (!acceptSessionToken(res.token, env.storage)) failLaunch('launch_invalid', env.storage);
  } catch (err) {
    if (err instanceof ApiError && (err.status === 401 || err.code === 'invalid_launch_code')) {
      // 401 invalid_launch_code (틀림·이미 씀·5분 지남): 같은 코드로 다시 해도 소용없다.
      // 다만 서버가 로컬 접속 방식이면 코드가 필요 없다 — 브라우저 주소창이 예전 '#launch=…' 주소를 자동 완성해 넣은
      // 경우에도 열리도록 로컬 세션을 한 번 요청한다. launch 방식 서버(403 local_access_off)면 원래 안내 그대로.
      pendingCode = null;
      try {
        const res = await api.createLocalSession();
        if (acceptSessionToken(res.token, env.storage)) return;
      } catch {
        // 아래 안내로
      }
      failLaunch('launch_invalid', env.storage);
    } else {
      failLaunch('launch_failed', env.storage);
    }
  }
}

async function local(env: Env): Promise<void> {
  beginLocal();
  pendingLocal = false;
  try {
    const res = await api.createLocalSession();
    if (!acceptSessionToken(res.token, env.storage)) failLaunch('local_denied', env.storage);
  } catch (err) {
    if (err instanceof ApiError && err.code === 'local_access_off') {
      failLaunch('missing', env.storage); // launch 방식 서버: 출력된 주소로 열어야 함
    } else if (err instanceof ApiError && err.status >= 400 && err.status < 500) {
      failLaunch('local_denied', env.storage);
    } else {
      pendingLocal = true;
      failLaunch('local_failed', env.storage);
    }
  }
}

/** 앱 시작 때 한 번 (main.tsx). 주소 조각은 동기로 곧바로 지우고, 실행 코드가 있으면 교환을 시작한다. */
export function startSession(env: Env = defaultEnv()): Promise<void> {
  return continueSession(initToken(env), env);
}

/** F10: initToken 의 계획대로 세션을 잇는다 (src/api/boot.ts 가 서버가 계정 모드가 아님을 안 뒤에 부름). */
export function continueSession(plan: StartPlan, env: Env = defaultEnv()): Promise<void> {
  if (plan.kind === 'token') return Promise.resolve();
  if (plan.kind === 'launch') {
    pendingCode = plan.code;
    return exchange(plan.code, env);
  }
  return local(env);
}

/** 서버에 닿지 못했을 때 같은 코드(또는 로컬 세션 요청)로 다시 시도한다 (코드는 아직 쓰이지 않았음). */
export function retrySession(env: Env = defaultEnv()): Promise<void> {
  if (pendingCode !== null) {
    retryLaunch();
    return exchange(pendingCode, env);
  }
  if (pendingLocal) return local(env);
  return Promise.resolve();
}

export function canRetrySession(): boolean {
  return pendingCode !== null || pendingLocal;
}

/**
 * F9: 서버가 이 탭의 세션을 받아들이지 않을 때 (서버를 다시 시작해 토큰이 바뀜) 저장된 토큰을 지우고 로컬 세션을
 * 한 번 다시 요청한다. 서버가 launch 방식이면 "출력된 주소로 여세요" 화면이 된다.
 */
export function reconnectLocal(env: Env = defaultEnv()): Promise<void> {
  pendingCode = null;
  clearToken(env.storage);
  return local(env);
}
