// F10: 시작 흐름 — 서버 접속 방식(GET /auth/config)에 따라 계정 모드 / launch / local (기록한 응답).
import { http, HttpResponse } from 'msw';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fx10 } from '../test/fixtures-f10';
import { API, server } from '../test/server';
import { getAccessMode, getBootError, setAccessModeForTests } from './access';
import { accountLinkOf, boot, retryBoot, setAccountLinkForTests, takeAccountLink } from './boot';
import { ApiError, api } from './client';
import { getSessionPhase, getToken, setTokenForTests, TOKEN_STORAGE_KEY, type Env } from './token';

const SYNTHETIC_TOKEN = 'synthetic-session-token-0123456789abcdef';
const LINK = 'AbCdEfGhIjKlMnOpQrStUvWxYz0123456789-_AbCd';

function env(hash: string, stored: string | null = null) {
  const data = new Map<string, string>();
  if (stored !== null) data.set(TOKEN_STORAGE_KEY, stored);
  const replaceState = vi.fn();
  const e: Env = {
    location: { hash, pathname: '/', search: '' },
    history: { state: null, replaceState },
    storage: {
      getItem: (k) => data.get(k) ?? null,
      setItem: (k, v) => void data.set(k, v),
      removeItem: (k) => void data.delete(k),
    },
  };
  return { e, data, replaceState };
}

interface Seen {
  path: string;
  auth: string | null;
  xrw: string | null;
  body: unknown;
}

function watch(configRec: { status: number; body: unknown } | 'network') {
  const seen: Seen[] = [];
  const note = async (request: Request) => {
    let body: unknown = null;
    if (request.method !== 'GET') body = await request.clone().json();
    seen.push({
      path: new URL(request.url).pathname,
      auth: request.headers.get('Authorization'),
      xrw: request.headers.get('X-Requested-With'),
      body,
    });
  };
  server.use(
    http.get(`${API}/auth/config`, async ({ request }) => {
      await note(request);
      if (configRec === 'network') return HttpResponse.error();
      return HttpResponse.json(configRec.body as never, { status: configRec.status });
    }),
    http.post(`${API}/session`, async ({ request }) => {
      await note(request);
      return HttpResponse.json({ token: SYNTHETIC_TOKEN });
    }),
  );
  return seen;
}

afterEach(() => {
  setAccessModeForTests('legacy');
  setAccountLinkForTests(null);
});

describe('F10 시작 흐름', () => {
  it('계정 모드: 실행 코드·저장된 토큰을 쓰지 않고 지우며, 세션 끝점을 부르지 않는다', async () => {
    setTokenForTests(null);
    const seen = watch(fx10.config);
    const { e, data, replaceState } = env(
      '#launch=abcdefghijklmnopqrstuvwxyz012345',
      'old-token-0123456789abcdef0123',
    );
    const done = boot(e);
    expect(replaceState).toHaveBeenCalledWith(null, '', '/'); // 동기로 곧바로 지움
    expect(getAccessMode()).toBe('booting');
    await done;
    expect(getAccessMode()).toBe('accounts');
    expect(seen.map((s) => s.path)).toEqual(['/api/v1/auth/config']);
    expect(seen[0]!.auth).toBeNull();
    expect(data.has(TOKEN_STORAGE_KEY)).toBe(false);
    expect(getToken()).toBeNull();
  });

  it('메일 링크 #/verify?token= 는 곧바로 /verify 로 바뀌고, 토큰은 한 번만 꺼낼 수 있다', async () => {
    watch(fx10.config);
    const { e, replaceState } = env(`#/verify?token=${LINK}`);
    const done = boot(e);
    expect(replaceState).toHaveBeenCalledWith(null, '', '/verify');
    await done;
    expect(takeAccountLink('reset')).toBeNull();
    expect(takeAccountLink('verify')).toBe(LINK);
    expect(takeAccountLink('verify')).toBeNull();
    expect(accountLinkOf(`#/reset?token=${LINK}`)).toEqual({ kind: 'reset', token: LINK });
    expect(accountLinkOf('#/reset?token=<script>')).toEqual({ kind: 'reset', token: '' });
    expect(accountLinkOf('#launch=x')).toBeNull();
  });

  it('launch 방식 서버 (config 401): 지금처럼 실행 코드를 세션 토큰으로 바꾼다', async () => {
    setTokenForTests(null);
    const seen = watch(fx10.configLegacyLaunch);
    const { e, replaceState } = env('#launch=abcdefghijklmnopqrstuvwxyz012345');
    await boot(e);
    expect(replaceState).toHaveBeenCalledTimes(1);
    expect(getAccessMode()).toBe('legacy');
    expect(seen.map((s) => [s.path, s.body])).toEqual([
      ['/api/v1/auth/config', null],
      ['/api/v1/session', { code: 'abcdefghijklmnopqrstuvwxyz012345' }],
    ]);
    expect(getSessionPhase()).toBe('ready');
    expect(getToken()).toBe(SYNTHETIC_TOKEN);
  });

  it('local 방식 서버 (config 401, 주소 조각 없음): 로컬 세션을 한 번 요청한다', async () => {
    setTokenForTests(null);
    const seen = watch(fx10.configLegacyLocal);
    const { e } = env('');
    await boot(e);
    expect(getAccessMode()).toBe('legacy');
    expect(seen.map((s) => [s.path, s.body])).toEqual([
      ['/api/v1/auth/config', null],
      ['/api/v1/session', { mode: 'local' }],
    ]);
    expect(getSessionPhase()).toBe('ready');
  });

  it('서버에 닿지 못하면 boot_failed, 다시 시도하면 정한다 (지운 실행 코드는 메모리에 남음)', async () => {
    setTokenForTests(null);
    watch('network');
    const { e } = env('#launch=abcdefghijklmnopqrstuvwxyz012345');
    await boot(e);
    expect(getAccessMode()).toBe('boot_failed');
    const seen = watch(fx10.configLegacyLaunch);
    await retryBoot(e);
    expect(getAccessMode()).toBe('legacy');
    expect(seen.map((s) => s.path)).toEqual(['/api/v1/auth/config', '/api/v1/session']);
  });

  it('계정 모드 서버의 429 (인증 경로 요청 한도)는 "계정 모드 아님" 이 아니다: 로컬 세션을 요청하지 않고 다시 시도', async () => {
    setTokenForTests(null);
    const seen = watch(fx10.codeTooMany); // 기록한 429 too_many_requests (detail.retry_after)
    const { e } = env('');
    await boot(e);
    expect(getAccessMode()).toBe('boot_failed');
    expect(seen.map((s) => s.path)).toEqual(['/api/v1/auth/config']);
    expect((getBootError() as ApiError).code).toBe('too_many_requests');
    watch(fx10.config);
    await retryBoot(e);
    expect(getAccessMode()).toBe('accounts');
  });

  it('계정 모드의 요청: Authorization 없이 쿠키(same-origin) + X-Requested-With', async () => {
    setTokenForTests('stray-token-0123456789abcdef0123456789');
    setAccessModeForTests('accounts', fx10.config.body as never);
    const seen: { auth: string | null; xrw: string | null; credentials: string }[] = [];
    server.use(
      http.get(`${API}/projects`, ({ request }) => {
        seen.push({
          auth: request.headers.get('Authorization'),
          xrw: request.headers.get('X-Requested-With'),
          credentials: request.credentials,
        });
        return HttpResponse.json(fx10.projectsList.body as never);
      }),
    );
    await api.listProjects();
    expect(seen).toEqual([{ auth: null, xrw: 'a03', credentials: 'same-origin' }]);
    setAccessModeForTests('legacy');
    await api.listProjects();
    expect(seen[1]).toEqual({
      auth: 'Bearer stray-token-0123456789abcdef0123456789',
      xrw: null,
      credentials: 'omit',
    });
  });
});
