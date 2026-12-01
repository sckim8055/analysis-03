// F9: "분석 워커가 꺼져 있습니다" 안내 — 작업이 큐에서 오래 기다리고 워커가 보이지 않을 때만 (기록한 health 본문).
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import type { ReactNode } from 'react';
import { describe, expect, it } from 'vitest';
import { ko } from '../i18n/ko';
import { fx9 } from '../test/fixtures-f9';
import { API, server } from '../test/server';
import {
  workerLooksOff,
  WorkerOfflineNotice,
  WORKER_SEEN_LIMIT_S,
  WORKER_WAIT_MS,
} from './WorkerOfflineNotice';

function wrap(children: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

function healthFrom(rec: { status: number; body: unknown }) {
  let calls = 0;
  server.use(
    http.get(`${API}/health`, () => {
      calls += 1;
      return HttpResponse.json(rec.body as Record<string, unknown>, { status: rec.status });
    }),
  );
  return () => calls;
}

describe('워커 꺼짐 안내 (F9)', () => {
  it('기준: 10초 넘게 기다림 + 워커 생존 기록이 15초보다 오래됨(또는 없음, 감독 워커 down)', () => {
    expect(WORKER_WAIT_MS).toBe(10000);
    expect(WORKER_SEEN_LIMIT_S).toBe(15);
    expect(workerLooksOff(fx9.healthWorkerOff.body)).toBe(true);
    expect(workerLooksOff(fx9.healthWorkerSeen.body)).toBe(false);
    expect(workerLooksOff(fx9.healthWithWorker.body)).toBe(false);
    expect(workerLooksOff({ ...fx9.healthWorkerSeen.body, worker_seen_s: null })).toBe(true);
    expect(workerLooksOff({ ...fx9.healthWithWorker.body, worker: 'down' })).toBe(true);
    expect(workerLooksOff(undefined)).toBe(false);
  });

  it('작업이 기다리는 중이고 워커가 꺼져 있으면 (기록: worker_off) 알린다', async () => {
    healthFrom(fx9.healthWorkerOff);
    render(wrap(<WorkerOfflineNotice waiting waitMs={20} pollMs={50} />));
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toBe(ko.serviceAccess.workerOff);
  });

  it('워커가 보이면 (기록: worker_seen, --with-worker 의 up) 알리지 않는다', async () => {
    const calls = healthFrom(fx9.healthWorkerSeen);
    render(wrap(<WorkerOfflineNotice waiting waitMs={20} pollMs={50} />));
    await act(() => new Promise((r) => setTimeout(r, 200)));
    expect(calls()).toBeGreaterThan(0);
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('기다리는 작업이 없거나 아직 기준 시간 전이면 health 를 읽지도 않는다', async () => {
    const calls = healthFrom(fx9.healthWorkerOff);
    const { rerender } = render(wrap(<WorkerOfflineNotice waiting={false} waitMs={20} />));
    await act(() => new Promise((r) => setTimeout(r, 100)));
    rerender(wrap(<WorkerOfflineNotice waiting waitMs={60000} />));
    await act(() => new Promise((r) => setTimeout(r, 100)));
    expect(calls()).toBe(0);
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('작업이 실행되기 시작하면 (waiting=false) 안내가 사라진다', async () => {
    healthFrom(fx9.healthWorkerOff);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const view = (waiting: boolean) => (
      <QueryClientProvider client={client}>
        <WorkerOfflineNotice waiting={waiting} waitMs={20} pollMs={50} />
      </QueryClientProvider>
    );
    const { rerender } = render(view(true));
    expect(await screen.findByRole('alert')).toBeTruthy();
    rerender(view(false));
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('health 오류(서버 응답 없음)는 안내하지 않는다 (서버 연결 오류는 다른 곳에서 보임)', async () => {
    server.use(http.get(`${API}/health`, () => HttpResponse.error()));
    render(wrap(<WorkerOfflineNotice waiting waitMs={20} pollMs={50} />));
    await act(() => new Promise((r) => setTimeout(r, 150)));
    expect(screen.queryByRole('alert')).toBeNull();
  });
});
