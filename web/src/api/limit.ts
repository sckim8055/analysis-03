// T-54 (N3): 계정 모드에서 화면이 한꺼번에 보내는 요청을 차례로 보낸다 — 서버의 사용자별 한도(처리 중 8, 무거운 계산
// 1 + 기다림 4)를 넘지 않게 (서버의 기다림에 기대지 않음). 한 탭에서 동시에 4개, 그 가운데 무거운 요청(스냅숏을 풀거나
// 표·파일을 만드는 프로젝트 경로 — server/routeclass.py 의 heavy)은 1개씩. 가벼운 경로 목록은 서버 분류와 같게 둔다.

const LIGHT_PROJECT_ROUTES: readonly (readonly [string, RegExp])[] = [
  ['GET', /^\/projects\/[^/]+$/],
  ['PATCH', /^\/projects\/[^/]+$/],
  ['DELETE', /^\/projects\/[^/]+$/],
  ['POST', /^\/projects\/[^/]+\/uploads$/],
  ['GET', /^\/projects\/[^/]+\/snapshots$/],
  ['GET', /^\/projects\/[^/]+\/docs\/[^/]+$/],
  ['GET', /^\/projects\/[^/]+\/docs\/[^/]+\/versions$/],
  ['GET', /^\/projects\/[^/]+\/plan$/],
  ['GET', /^\/projects\/[^/]+\/jobs\/[^/]+$/],
  ['POST', /^\/projects\/[^/]+\/jobs\/[^/]+\/cancel$/],
  ['POST', /^\/projects\/[^/]+\/hypotheses\/[^/]+\/(override|criterion)$/],
];

/** 서버가 무거운 계산 자리(사용자마다 1)를 쓰는 요청인지 (프로젝트 경로 가운데 가벼운 목록에 없는 것). */
export function isHeavyRequest(method: string, path: string): boolean {
  const m = method.toUpperCase();
  if (!/^\/projects\/[^/]+\//.test(path) && !/^\/projects\/[^/]+$/.test(path)) return false;
  return !LIGHT_PROJECT_ROUTES.some(([lm, re]) => lm === m && re.test(path));
}

class Gate {
  private active = 0;
  private readonly queue: (() => void)[] = [];
  constructor(private readonly size: number) {}
  async acquire(): Promise<void> {
    if (this.active < this.size) {
      this.active += 1;
      return;
    }
    await new Promise<void>((resolve) => this.queue.push(resolve));
  }
  release(): void {
    const next = this.queue.shift();
    if (next !== undefined) next();
    else this.active -= 1;
  }
}

export const REQUEST_CONCURRENCY = 4;
const all = new Gate(REQUEST_CONCURRENCY);
const heavy = new Gate(1);

/** fn 을 한도 안에서 실행한다 (먼저 온 요청이 먼저). */
export async function limited<T>(method: string, path: string, fn: () => Promise<T>): Promise<T> {
  const isHeavy = isHeavyRequest(method, path);
  if (isHeavy) await heavy.acquire();
  await all.acquire();
  try {
    return await fn();
  } finally {
    all.release();
    if (isHeavy) heavy.release();
  }
}
