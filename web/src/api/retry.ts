// T-55 (F4): 계정 모드에서 서버가 429 busy·heavy_budget 로 답하면 (GET 과 되풀이해도 같은 요청 — PUT·DELETE) retry_after
// 만큼 기다렸다가 다시 보낸다 (모두 3번까지). 기다리는 동안 화면 위에 "잠시 기다리는 중" 을 보인다 (RetryNotice).
// 기다림은 서버가 알려 준 시간을 따르되 한 번에 RETRY_MAX_WAIT_S 를 넘지 않는다.

export const RETRY_CODES: readonly string[] = ['busy', 'heavy_budget'];
export const RETRY_MAX_TRIES = 3;
export const RETRY_MAX_WAIT_S = 60;
const IDEMPOTENT = new Set(['GET', 'HEAD', 'PUT', 'DELETE']);

export function retryable(method: string, status: number, code: string): boolean {
  return status === 429 && IDEMPOTENT.has(method.toUpperCase()) && RETRY_CODES.includes(code);
}

/** 서버가 알려 준 기다림 (detail.retry_after, 없으면 Retry-After 머리글, 그것도 없으면 5초) — 1~60초. */
export function retryAfterSeconds(detail: unknown, header: string | null): number {
  const d = detail as { retry_after?: unknown } | null;
  let s = d !== null && typeof d === 'object' && typeof d.retry_after === 'number' ? d.retry_after : NaN;
  if (!Number.isFinite(s) && header !== null) s = Number(header);
  if (!Number.isFinite(s)) s = 5;
  return Math.min(RETRY_MAX_WAIT_S, Math.max(1, Math.ceil(s)));
}

type Listener = (waiting: number) => void;
let waiting = 0;
const listeners = new Set<Listener>();

/** 지금 기다리는 요청 수가 바뀔 때 알림 (RetryNotice). 해제 함수를 돌려준다. */
export function onRetryWaiting(fn: Listener): () => void {
  listeners.add(fn);
  fn(waiting);
  return () => listeners.delete(fn);
}

function setWaiting(delta: number): void {
  waiting += delta;
  for (const fn of listeners) fn(waiting);
}

/** 기다린다 (signal 로 그만둘 수 있음). 기다리는 동안 waiting 수에 넣는다. */
export async function waitForRetry(seconds: number, signal?: AbortSignal): Promise<void> {
  setWaiting(1);
  try {
    await new Promise<void>((resolve, reject) => {
      const t = window.setTimeout(resolve, seconds * 1000);
      signal?.addEventListener('abort', () => {
        window.clearTimeout(t);
        reject(new DOMException('aborted', 'AbortError'));
      });
    });
  } finally {
    setWaiting(-1);
  }
}
