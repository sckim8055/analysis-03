// F9: 시작 흐름의 로컬 접속 방식 — #launch= → 교환 (예전과 같음), 저장된 토큰 → 그대로, 둘 다 없으면 {"mode":"local"} 한 번.
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { fx9 } from '../test/fixtures-f9';
import { API, reply, server } from '../test/server';
import { api } from './client';
import { canRetrySession, reconnectLocal, retrySession, startSession } from './session';
import { getSessionPhase, getToken, setTokenForTests, TOKEN_STORAGE_KEY } from './token';

const SESSION = 'local-session-token-0123456789abcdef';

function fakeEnv(hash: string, stored: string | null = null) {
  const store = new Map<string, string>();
  if (stored !== null) store.set(TOKEN_STORAGE_KEY, stored);
  return {
    env: {
      location: { hash, pathname: '/', search: '' },
      history: { replaceState: vi.fn(), state: null },
      storage: {
        getItem: (k: string) => store.get(k) ?? null,
        setItem: (k: string, v: string) => void store.set(k, v),
        removeItem: (k: string) => void store.delete(k),
      },
    },
    store,
  };
}

/** POST /session 요청 본문을 모은다. */
function sessionSpy(respond: (body: unknown) => Response) {
  const bodies: unknown[] = [];
  const auth: (string | null)[] = [];
  server.use(
    http.post(`${API}/session`, async ({ request }) => {
      auth.push(request.headers.get('Authorization'));
      const body: unknown = await request.json();
      bodies.push(body);
      return respond(body);
    }),
  );
  return { bodies, auth };
}

describe('시작 흐름: 로컬 접속 방식 (F9)', () => {
  it('코드도 토큰도 없으면 {"mode":"local"} 을 토큰 없이 한 번 보내고, 받은 토큰을 메모리·sessionStorage 에', async () => {
    const { env, store } = fakeEnv('');
    const spy = sessionSpy(() => HttpResponse.json({ token: SESSION, token_type: 'Bearer' }));
    setTokenForTests(null);
    const started = startSession(env);
    expect(getSessionPhase()).toBe('local_pending');
    await started;
    expect(spy.bodies).toEqual([{ mode: 'local' }]);
    expect(spy.auth).toEqual([null]);
    expect(getSessionPhase()).toBe('ready');
    expect(getToken()).toBe(SESSION);
    expect(store.get(TOKEN_STORAGE_KEY)).toBe(SESSION);
  });

  it('launch 방식 서버(403 local_access_off, 기록한 본문) → 서버가 출력한 주소로 열라는 화면(missing), 다시 보내지 않음', async () => {
    const { env } = fakeEnv('');
    const spy = sessionSpy(() => reply(fx9.sessionLocalOff));
    await startSession(env);
    expect(fx9.sessionLocalOff.status).toBe(403);
    expect(getSessionPhase()).toBe('missing');
    expect(getToken()).toBeNull();
    expect(spy.bodies).toHaveLength(1);
    expect(canRetrySession()).toBe(false);
    await retrySession(env);
    expect(spy.bodies).toHaveLength(1);
  });

  it('같은 출처가 아니라고 거부(403 local_access_denied, 기록한 본문) → local_denied, 다시 시도 없음', async () => {
    const { env } = fakeEnv('');
    sessionSpy(() => reply(fx9.sessionLocalDenied));
    await startSession(env);
    expect(getSessionPhase()).toBe('local_denied');
    expect(canRetrySession()).toBe(false);
  });

  it('서버에 닿지 못하면 local_failed, 다시 시도하면 다시 {"mode":"local"}', async () => {
    const { env } = fakeEnv('');
    let calls = 0;
    const spy = sessionSpy(() => {
      calls += 1;
      return calls === 1 ? HttpResponse.error() : HttpResponse.json({ token: SESSION, token_type: 'Bearer' });
    });
    await startSession(env);
    expect(getSessionPhase()).toBe('local_failed');
    expect(canRetrySession()).toBe(true);
    await retrySession(env);
    expect(getSessionPhase()).toBe('ready');
    expect(spy.bodies).toEqual([{ mode: 'local' }, { mode: 'local' }]);
    expect(canRetrySession()).toBe(false);
  });

  it('저장된 세션 토큰이 있으면 그대로 쓰고 요청하지 않는다', async () => {
    const { env } = fakeEnv('', 'stored-token-0123456789abcdef0123');
    const spy = sessionSpy(() => HttpResponse.json({ token: SESSION, token_type: 'Bearer' }));
    await startSession(env);
    expect(getSessionPhase()).toBe('ready');
    expect(getToken()).toBe('stored-token-0123456789abcdef0123');
    expect(spy.bodies).toEqual([]);
  });

  it('#launch= 가 있으면 예전처럼 코드를 바꾸고 로컬 요청은 보내지 않는다', async () => {
    const { env } = fakeEnv('#launch=launch-code-0123456789abcdefghijklmnop');
    const spy = sessionSpy(() => HttpResponse.json({ token: SESSION, token_type: 'Bearer' }));
    await startSession(env);
    expect(spy.bodies).toEqual([{ code: 'launch-code-0123456789abcdefghijklmnop' }]);
    expect(getSessionPhase()).toBe('ready');
  });

  it('다시 접속(reconnectLocal): 낡은 토큰을 지우고 로컬 세션을 다시 받는다', async () => {
    const { env, store } = fakeEnv('', 'old-token-0123456789abcdef0123');
    await startSession(env);
    const spy = sessionSpy(() => HttpResponse.json({ token: SESSION, token_type: 'Bearer' }));
    await reconnectLocal(env);
    expect(spy.bodies).toEqual([{ mode: 'local' }]);
    expect(getToken()).toBe(SESSION);
    expect(store.get(TOKEN_STORAGE_KEY)).toBe(SESSION);
  });

  it('health 의 worker (기록한 본문: --with-worker 서버는 up)', async () => {
    server.use(http.get(`${API}/health`, () => reply(fx9.healthWithWorker)));
    expect((await api.health()).worker).toBe('up');
  });
});
