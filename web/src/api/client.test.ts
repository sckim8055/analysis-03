import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { fx, IDS, PROJECT } from '../test/fixtures';
import { API, reply, server } from '../test/server';
import { TEST_TOKEN } from '../test/setup';
import { ApiError, api, checkUploadFile } from './client';
import { clearToken, getToken, initToken, setTokenForTests, TOKEN_STORAGE_KEY } from './token';

function fakeEnv(hash: string, stored: string | null = null) {
  const store = new Map<string, string>();
  if (stored !== null) store.set(TOKEN_STORAGE_KEY, stored);
  const replaceState = vi.fn();
  return {
    env: {
      location: { hash, pathname: '/projects/x', search: '?a=1' },
      history: { replaceState, state: null },
      storage: {
        getItem: (k: string) => store.get(k) ?? null,
        setItem: (k: string, v: string) => void store.set(k, v),
        removeItem: (k: string) => void store.delete(k),
      },
    },
    store,
    replaceState,
  };
}

describe('토큰', () => {
  it('주소 조각에서 읽고 저장한 뒤 주소에서 지운다', () => {
    const { env, store, replaceState } = fakeEnv('#token=abcdefghijklmnopqrstuvwxyz012345');
    expect(initToken(env)).toBe('abcdefghijklmnopqrstuvwxyz012345');
    expect(getToken()).toBe('abcdefghijklmnopqrstuvwxyz012345');
    expect(store.get(TOKEN_STORAGE_KEY)).toBe('abcdefghijklmnopqrstuvwxyz012345');
    expect(replaceState).toHaveBeenCalledWith(null, '', '/projects/x?a=1');
    const newUrl = String(replaceState.mock.calls[0]?.[2]);
    expect(newUrl).not.toContain('token');
  });

  it('주소에 없으면 sessionStorage 에서 읽는다 (주소는 건드리지 않음)', () => {
    const { env, replaceState } = fakeEnv('', 'stored-token-0123456789abcdef0123');
    expect(initToken(env)).toBe('stored-token-0123456789abcdef0123');
    expect(replaceState).not.toHaveBeenCalled();
  });

  it('공백이 든 토큰은 받지 않지만 주소에서는 지운다', () => {
    const { env, replaceState } = fakeEnv('#token=has%20space');
    expect(initToken(env)).toBeNull();
    expect(replaceState).toHaveBeenCalled();
  });

  it('토큰이 없으면 null', () => {
    const { env } = fakeEnv('');
    expect(initToken(env)).toBeNull();
  });

  it('clearToken 은 메모리와 저장소를 비운다', () => {
    const { env, store } = fakeEnv('#token=abcdefghijklmnopqrstuvwxyz012345');
    initToken(env);
    clearToken(env.storage);
    expect(getToken()).toBeNull();
    expect(store.has(TOKEN_STORAGE_KEY)).toBe(false);
  });
});

describe('API 클라이언트', () => {
  it('Authorization: Bearer 머리글로만 토큰을 보낸다 (쿼리 문자열 없음)', async () => {
    let seen: Request | null = null;
    server.use(
      http.get(`${API}/projects/:pid/snapshots/:sid/rows`, ({ request }) => {
        seen = request;
        return HttpResponse.json(fx.rowsRoles.body);
      }),
    );
    await api.getRows(PROJECT.id, IDS.roles, 0, 5);
    const req = seen as unknown as Request;
    expect(req.headers.get('Authorization')).toBe(`Bearer ${TEST_TOKEN}`);
    expect(req.url).not.toContain(TEST_TOKEN);
    expect(new URL(req.url).searchParams.get('offset')).toBe('0');
    expect(new URL(req.url).searchParams.get('limit')).toBe('5');
  });

  it('본문 없는 상태 변경 요청에도 JSON Content-Type 을 붙인다 (서버 415 방지)', async () => {
    let ctype: string | null = null;
    server.use(
      http.delete(`${API}/projects/:pid`, ({ request }) => {
        ctype = request.headers.get('Content-Type');
        return reply(fx.projectDelete);
      }),
    );
    const res = await api.deleteProject(PROJECT.id);
    expect(ctype).toBe('application/json');
    expect(res.deleted.snapshot).toBe(fx.projectDelete.body.deleted.snapshot);
  });

  it('서버 오류 형식을 ApiError 로 바꾸고 한국어 문구를 고른다', async () => {
    server.use(http.post(`${API}/projects/:pid/snapshots/:sid/changes`, () => reply(fx.errorReasonRequired)));
    const err = await api
      .postChanges(PROJECT.id, IDS.cleansing, [{ op: 'exclude_row', params: { row_id: 3 }, reason: '' }])
      .catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    const e = err as ApiError;
    expect(e.status).toBe(422);
    expect(e.code).toBe('reason_required');
    expect(e.userMessage).toBe('행 제외에는 사유가 필요합니다.');
    expect(e.serverMessage).toBe(fx.errorReasonRequired.body.error.message);
    expect(e.detail).toEqual(fx.errorReasonRequired.body.error.detail);
  });

  it('모르는 코드는 코드를 그대로 보여 준다', async () => {
    server.use(
      http.get(`${API}/projects`, () =>
        HttpResponse.json({ error: { code: 'brand_new_code', message: 'x', detail: {} } }, { status: 409 }),
      ),
    );
    const e = (await api.listProjects().catch((x: unknown) => x)) as ApiError;
    expect(e.code).toBe('brand_new_code');
    expect(e.userMessage).toContain('brand_new_code');
  });

  it('오류 형식이 아닌 응답은 http_<상태> 코드', async () => {
    server.use(http.get(`${API}/projects`, () => new HttpResponse('oops', { status: 502 })));
    const e = (await api.listProjects().catch((x: unknown) => x)) as ApiError;
    expect(e.code).toBe('http_502');
    expect(e.userMessage).toContain('http_502');
  });

  it('연결 실패는 network_error', async () => {
    server.use(http.get(`${API}/projects`, () => HttpResponse.error()));
    const e = (await api.listProjects().catch((x: unknown) => x)) as ApiError;
    expect(e.code).toBe('network_error');
    expect(e.status).toBe(0);
  });

  it('401 은 isUnauthorized, 오류 문자열에 토큰이 없다', async () => {
    setTokenForTests(null);
    const e = (await api.listProjects().catch((x: unknown) => x)) as ApiError;
    expect(e.isUnauthorized).toBe(true);
    expect(JSON.stringify({ m: e.message, s: e.serverMessage, d: e.detail })).not.toContain(TEST_TOKEN);
  });

  it('업로드: 크기 한도를 넘으면 요청을 보내지 않는다', async () => {
    const spy = vi.spyOn(globalThis, 'fetch');
    const big = new File(['x'], 'big.csv');
    Object.defineProperty(big, 'size', { value: 50 * 1024 * 1024 + 1 });
    const e = (await api.uploadFile(PROJECT.id, big).catch((x: unknown) => x)) as ApiError;
    expect(e.code).toBe('payload_too_large');
    expect(e.userMessage).toContain('50 MB');
    expect(spy).not.toHaveBeenCalled();
  });

  it('업로드: 확장자 확인', () => {
    expect(checkUploadFile({ name: 'a.txt', size: 1 })?.code).toBe('unsupported_file_type');
    expect(checkUploadFile({ name: 'A.SAV', size: 1 })).toBeNull();
    expect(checkUploadFile({ name: 'x.xlsx', size: 1 })).toBeNull();
  });

  it('업로드: multipart 로 파일·인코딩을 보낸다', async () => {
    let fields: Record<string, string> = {};
    server.use(
      http.post(`${API}/projects/:pid/uploads`, async ({ request }) => {
        const form = await request.formData();
        const file = form.get('file');
        fields = {
          name: typeof file === 'object' && file !== null ? file.name : '',
          encoding: String(form.get('encoding')),
          sheet: String(form.get('sheet')),
          ctype: request.headers.get('Content-Type') ?? '',
        };
        return reply(fx.upload);
      }),
    );
    const res = await api.uploadFile(PROJECT.id, new File(['a,b\n1,2\n'], 'syn.csv'), { encoding: 'cp949' });
    expect(fields.name).toBe('syn.csv');
    expect(fields.encoding).toBe('cp949');
    expect(fields.sheet).toBe('null');
    expect(fields.ctype).toContain('multipart/form-data');
    expect(res.structure.n_rows).toBe(320);
  });

  it('구글 시트 링크는 JSON 본문', async () => {
    let body: unknown = null;
    server.use(
      http.post(`${API}/projects/:pid/uploads`, async ({ request }) => {
        body = await request.json();
        return reply(fx.upload);
      }),
    );
    await api.uploadGoogleSheet(PROJECT.id, 'https://docs.google.com/spreadsheets/d/abc/edit');
    expect(body).toEqual({ google_sheet_url: 'https://docs.google.com/spreadsheets/d/abc/edit' });
  });

  it('엑셀 내려받기: 파일 이름은 Content-Disposition 에서, 경로 문자는 바꾼다', async () => {
    server.use(
      http.get(
        `${API}/projects/:pid/snapshots/:sid/export.xlsx`,
        () =>
          new HttpResponse(new Uint8Array([1, 2, 3]), {
            headers: { 'Content-Disposition': 'attachment; filename="../step1.xlsx"' },
          }),
      ),
    );
    const d = await api.exportSnapshot(PROJECT.id, IDS.roles);
    expect(d.filename).toBe('.._step1.xlsx');
    expect(d.blob.size).toBe(3);
  });
});
