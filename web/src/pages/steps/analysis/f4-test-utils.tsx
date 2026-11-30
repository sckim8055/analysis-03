// 8·9단계 화면 시험 도우미 (시험에서만 씀).
import { http, HttpResponse } from 'msw';
import { fx, PROJECT } from '../../../test/fixtures';
import { resetF4 } from '../../../test/f4-handlers';
import { renderApp, seedWorkspace } from '../../../test/render';
import { server } from '../../../test/server';
import { resetRunHistory } from './hooks';

const API = 'http://localhost:3000/api/v1';

/** 시험마다 처음 상태로 (beforeEach 에서 부름) */
export function resetF4State(): void {
  resetF4();
  resetRunHistory();
}

/** 분석 표본을 확정한 작업 공간으로 8·9단계를 연다 (4~9단계 잠금 해제). */
export function renderStep(path: string) {
  const ok = fx.confirmOk.body as Extract<typeof fx.confirmOk.body, { confirmed: true }>;
  seedWorkspace(PROJECT.id, {
    headSnapshotId: ok.snapshot_id,
    sample: {
      snapshotId: ok.snapshot_id,
      n: ok.n,
      sampleHash: ok.sample_hash,
      snapshotHash: ok.snapshot_hash,
    },
  });
  return renderApp(`/projects/${PROJECT.id}/${path}`);
}

export interface Captured {
  method: string;
  path: string;
  body: unknown;
}

/** 요청을 가로채 본문을 기록한다 (응답은 기본 처리기가 그대로 냄). */
export function capture(): Captured[] {
  const seen: Captured[] = [];
  server.events.on('request:start', ({ request }) => {
    const url = new URL(request.url);
    if (!url.pathname.startsWith('/api/v1/')) return;
    const entry: Captured = {
      method: request.method,
      path: url.pathname.replace(/^\/api\/v1/, ''),
      body: null,
    };
    seen.push(entry);
    if (request.method !== 'GET') {
      void request
        .clone()
        .text()
        .then((t) => {
          entry.body = t ? (JSON.parse(t) as unknown) : null;
        });
    }
  });
  return seen;
}

export function stopCapture(): void {
  server.events.removeAllListeners();
}

/** 한 엔드포인트만 다른 기록으로 바꾼다 */
export function useOnce(method: 'get' | 'post', path: string, status: number, body: unknown) {
  server.use(
    http[method](`${API}${path}`, () => HttpResponse.json(body as never, { status }), { once: true }),
  );
}
