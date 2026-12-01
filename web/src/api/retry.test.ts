// T-55 (F4): 429 busy·heavy_budget 자동 재시도 (계정 모드; GET·PUT·DELETE; retry_after 를 따름; 3번까지).
import { http, HttpResponse } from 'msw';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { API, server } from '../test/server';
import { fx10 } from '../test/fixtures-f10';
import { setAccessModeForTests } from './access';
import { ApiError, requestJson } from './client';
import { onRetryWaiting, retryAfterSeconds, retryable } from './retry';

function busy(code: string, after: number) {
  return HttpResponse.json(
    { error: { code, message: '서버가 바쁩니다', detail: { retry_after: after } } },
    { status: 429, headers: { 'Retry-After': String(after) } },
  );
}

describe('자동 재시도 (T-55 F4)', () => {
  afterEach(() => {
    vi.useRealTimers();
    setAccessModeForTests('legacy');
  });

  it('규칙: GET·PUT·DELETE 의 429 busy·heavy_budget 만, 기다림은 1~60초', () => {
    expect(retryable('GET', 429, 'busy')).toBe(true);
    expect(retryable('PUT', 429, 'heavy_budget')).toBe(true);
    expect(retryable('POST', 429, 'busy')).toBe(false);
    expect(retryable('GET', 429, 'export_quota')).toBe(false);
    expect(retryable('GET', 503, 'busy')).toBe(false);
    expect(retryAfterSeconds({ retry_after: 7 }, null)).toBe(7);
    expect(retryAfterSeconds({}, '3')).toBe(3);
    expect(retryAfterSeconds({ retry_after: 600 }, null)).toBe(60);
    expect(retryAfterSeconds(null, null)).toBe(5);
  });

  it('GET 은 retry_after 만큼 기다렸다가 다시 보내 성공 — 기다리는 동안 알림 상태', async () => {
    setAccessModeForTests('accounts', fx10.config.body as never);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let calls = 0;
    server.use(
      http.get(`${API}/projects`, () => {
        calls += 1;
        return calls < 3
          ? busy(calls === 1 ? 'busy' : 'heavy_budget', 2)
          : HttpResponse.json({ projects: [] });
      }),
    );
    const seen: number[] = [];
    const off = onRetryWaiting((n) => seen.push(n));
    const p = requestJson<{ projects: unknown[] }>('GET', '/projects');
    await vi.advanceTimersByTimeAsync(2100);
    await vi.advanceTimersByTimeAsync(2100);
    await expect(p).resolves.toEqual({ projects: [] });
    off();
    expect(calls).toBe(3);
    expect(seen).toEqual([0, 1, 0, 1, 0]);
  });

  it('세 번째에도 바쁘면 오류를 그대로; POST 는 다시 보내지 않음', async () => {
    setAccessModeForTests('accounts', fx10.config.body as never);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let gets = 0;
    let posts = 0;
    server.use(
      http.get(`${API}/projects`, () => {
        gets += 1;
        return busy('busy', 1);
      }),
      http.post(`${API}/projects`, () => {
        posts += 1;
        return busy('busy', 1);
      }),
    );
    const p = requestJson('GET', '/projects').catch((e: unknown) => e);
    await vi.advanceTimersByTimeAsync(1100);
    await vi.advanceTimersByTimeAsync(1100);
    const err = await p;
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe('busy');
    expect(gets).toBe(3);
    await expect(requestJson('POST', '/projects', { json: { name: 'x' } })).rejects.toBeInstanceOf(ApiError);
    expect(posts).toBe(1);
  });
});
