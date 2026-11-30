// 시작 흐름 (T-43): 주소 조각의 일회용 실행 코드를 세션 토큰과 바꾼다. 토큰 보관은 token.ts 만 한다.
// 코드는 이 모듈의 메모리에만 잠시 둔다 (연결 실패 때 다시 시도하려고; 쓰고 나면 지움). 콘솔에 쓰지 않는다.
import { ApiError, api } from './client';
import { acceptSessionToken, defaultEnv, failLaunch, initToken, retryLaunch, type Env } from './token';

let pendingCode: string | null = null;

async function exchange(code: string, env: Env): Promise<void> {
  try {
    const res = await api.createSession(code);
    pendingCode = null;
    if (!acceptSessionToken(res.token, env.storage)) failLaunch('launch_invalid', env.storage);
  } catch (err) {
    if (err instanceof ApiError && (err.status === 401 || err.code === 'invalid_launch_code')) {
      // 401 invalid_launch_code (틀림·이미 씀·5분 지남): 같은 코드로 다시 해도 소용없다.
      pendingCode = null;
      failLaunch('launch_invalid', env.storage);
    } else {
      failLaunch('launch_failed', env.storage);
    }
  }
}

/** 앱 시작 때 한 번 (main.tsx). 주소 조각은 동기로 곧바로 지우고, 실행 코드가 있으면 교환을 시작한다. */
export function startSession(env: Env = defaultEnv()): Promise<void> {
  const plan = initToken(env);
  if (plan.kind !== 'launch') return Promise.resolve();
  pendingCode = plan.code;
  return exchange(plan.code, env);
}

/** 서버에 닿지 못했을 때 같은 코드로 다시 시도한다 (코드는 아직 쓰이지 않았음). */
export function retrySession(env: Env = defaultEnv()): Promise<void> {
  if (pendingCode === null) return Promise.resolve();
  retryLaunch();
  return exchange(pendingCode, env);
}

export function canRetrySession(): boolean {
  return pendingCode !== null;
}
