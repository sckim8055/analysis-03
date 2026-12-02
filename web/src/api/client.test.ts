import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { fx, IDS, PROJECT } from '../test/fixtures';
import { API, reply, server } from '../test/server';
import { TEST_TOKEN } from '../test/setup';
import { ApiError, api, checkUploadFile } from './client';
import { ko } from '../i18n/ko';
import { fx6 } from '../test/fixtures-f6';
import { canRetrySession, retrySession, startSession } from './session';
import {
  clearToken,
  getSessionPhase,
  getToken,
  initToken,
  setTokenForTests,
  TOKEN_STORAGE_KEY,
} from './token';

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

describe('토큰·시작 흐름 (T-43)', () => {
  const CODE = 'launch-code-0123456789abcdefghijklmnopqrstuv';

  it('#launch= 를 읽어 곧바로 주소에서 지우고 POST /session (토큰 없이, 본문에만 코드) → 토큰을 메모리·sessionStorage 에', async () => {
    const { env, store, replaceState } = fakeEnv(`#launch=${CODE}`);
    let seen: Request | null = null;
    let body: unknown = null;
    server.use(
      http.post(`${API}/session`, async ({ request }) => {
        seen = request.clone();
        body = await request.json();
        return HttpResponse.json({ token: 'session-token-from-server-0123456789', token_type: 'Bearer' });
      }),
    );
    setTokenForTests(null);
    const started = startSession(env);
    // 동기로 먼저 주소에서 지운다 (교환이 끝나기 전)
    expect(replaceState).toHaveBeenCalledWith(null, '', '/projects/x?a=1');
    expect(String(replaceState.mock.calls[0]?.[2])).not.toContain('launch');
    expect(getSessionPhase()).toBe('pending');
    await started;
    const req = seen as unknown as Request;
    expect(req.headers.get('Authorization')).toBeNull();
    expect(req.url).not.toContain(CODE);
    expect(body).toEqual({ code: CODE });
    expect(getSessionPhase()).toBe('ready');
    expect(getToken()).toBe('session-token-from-server-0123456789');
    expect(store.get(TOKEN_STORAGE_KEY)).toBe('session-token-from-server-0123456789');
  });

  it('launch 와 token 이 함께 있으면 launch 를 쓴다 (예전 #token= 은 버림)', async () => {
    const { env, replaceState } = fakeEnv(`#token=dev-token-0123456789abcdef&launch=${CODE}`);
    server.use(
      http.post(`${API}/session`, () =>
        HttpResponse.json({ token: 'session-token-from-server-0123456789', token_type: 'Bearer' }),
      ),
    );
    expect(initToken(env)).toEqual({ kind: 'launch', code: CODE });
    expect(replaceState).toHaveBeenCalledTimes(1);
    expect(getToken()).toBeNull();
  });

  it('이미 쓴 실행 코드(서버 401 invalid_launch_code) → 서버를 다시 시작하라는 화면 단계, 저장된 예전 토큰도 지움', async () => {
    const { env, store } = fakeEnv(`#launch=${CODE}`, 'old-token-0123456789abcdef0123');
    server.use(http.post(`${API}/session`, () => reply(fx6.sessionReused)));
    await startSession(env);
    expect(getSessionPhase()).toBe('launch_invalid');
    expect(getToken()).toBeNull();
    expect(store.has(TOKEN_STORAGE_KEY)).toBe(false);
  });

  it('예전 실행 코드가 주소에 남아 있어도 로컬 접속 방식 서버면 열린다 (401 뒤 로컬 세션)', async () => {
    const { env } = fakeEnv(`#launch=${CODE}`);
    const bodies: unknown[] = [];
    server.use(
      http.post(`${API}/session`, async ({ request }) => {
        const body = (await request.json()) as { code?: string; mode?: string };
        bodies.push(body);
        if (body.mode === 'local')
          return HttpResponse.json({ token: 'local-session-token-0123456789abcdef', token_type: 'Bearer' });
        return reply(fx6.sessionReused);
      }),
    );
    await startSession(env);
    expect(bodies).toEqual([{ code: CODE }, { mode: 'local' }]);
    expect(getSessionPhase()).toBe('ready');
    expect(getToken()).toBe('local-session-token-0123456789abcdef');
  });

  it('서버에 닿지 못하면 launch_failed, 같은 코드로 다시 시도할 수 있다', async () => {
    const { env } = fakeEnv(`#launch=${CODE}`);
    let calls = 0;
    server.use(
      http.post(`${API}/session`, () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.error()
          : HttpResponse.json({ token: 'session-token-from-server-0123456789', token_type: 'Bearer' });
      }),
    );
    await startSession(env);
    expect(getSessionPhase()).toBe('launch_failed');
    expect(canRetrySession()).toBe(true);
    await retrySession(env);
    expect(getSessionPhase()).toBe('ready');
    expect(canRetrySession()).toBe(false);
  });

  it('개발 모드의 #token= 은 그대로 받아 주소에서 지운다', () => {
    const { env, store, replaceState } = fakeEnv('#token=abcdefghijklmnopqrstuvwxyz012345');
    expect(initToken(env)).toEqual({ kind: 'token' });
    expect(getToken()).toBe('abcdefghijklmnopqrstuvwxyz012345');
    expect(store.get(TOKEN_STORAGE_KEY)).toBe('abcdefghijklmnopqrstuvwxyz012345');
    expect(replaceState).toHaveBeenCalledWith(null, '', '/projects/x?a=1');
  });

  it('주소에 없으면 sessionStorage 에서 읽는다 (같은 탭 새로 고침; 주소는 건드리지 않음)', () => {
    const { env, replaceState } = fakeEnv('', 'stored-token-0123456789abcdef0123');
    expect(initToken(env)).toEqual({ kind: 'token' });
    expect(getToken()).toBe('stored-token-0123456789abcdef0123');
    expect(replaceState).not.toHaveBeenCalled();
  });

  it('꼴이 틀린 값은 받지 않지만 주소에서는 지운다; 아무것도 없으면 missing', () => {
    const bad = fakeEnv('#token=has%20space');
    expect(initToken(bad.env)).toEqual({ kind: 'none' });
    expect(bad.replaceState).toHaveBeenCalled();
    expect(getSessionPhase()).toBe('missing');
    const none = fakeEnv('#section=2');
    expect(initToken(none.env)).toEqual({ kind: 'none' });
    expect(none.replaceState).not.toHaveBeenCalled();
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

  it('범주 수 한도 오류(T-43)는 detail 의 변수 이름·서로 다른 값의 수·한도를 한국어 문구에 넣는다', async () => {
    for (const [rec, text] of [
      [
        fx6.limitFrequencies,
        "변수 'id' 의 서로 다른 값이 319개라 빈도분석에 쓸 수 있는 한도 200개를 넘습니다.",
      ],
      [fx6.limitCrosstabs, "변수 'id' 의 서로 다른 값이 319개라 교차분석에 쓸 수 있는 한도 50개를 넘습니다."],
      [
        fx6.limitOneway,
        "변수 'id' 의 서로 다른 값이 319개라 일원분산분석에 쓸 수 있는 한도 20개를 넘습니다.",
      ],
    ] as const) {
      server.use(http.post(`${API}/projects/:pid/analyses`, () => reply(rec)));
      const e = (await api
        .submitAnalysis(PROJECT.id, IDS.merged, 'x', { type: 'frequencies' })
        .catch((x: unknown) => x)) as ApiError;
      expect(e.status).toBe(422);
      expect(e.userMessage).toContain(text);
    }
  });

  it('셀 예산·열 한도·표 렌더링 한도 문구 (detail 의 수)', () => {
    expect(
      new ApiError(422, 'too_many_cells', '', fx6.uploadStatusFailed.body.error!.detail).userMessage,
    ).toBe(ko.errorUi.tooManyUploadCells('5,001', '1,000', '5,001,000', '5,000,000'));
    expect(
      new ApiError(422, 'too_many_columns', '', fx6.uploadTooManyColumns.body.error.detail).userMessage,
    ).toBe(ko.errorUi.tooManyColumns('1,001', '1,000'));
    // 표 렌더링 한도와 교차표 칸 한도는 합성 자료로 만들 수 없어 서버 코드(reporting.table, statcore.limits)의 detail 꼴로
    const table = { table_id: 'freq', cells: 20402, max: 20000 };
    expect(new ApiError(422, 'table_too_large', '', table).userMessage).toBe(
      ko.errorUi.tableTooLarge('freq', '20,402', '20,000'),
    );
    const cells = {
      row_variable: 'a',
      row_distinct: 50,
      col_variable: 'b',
      col_distinct: 51,
      cells: 2550,
      max: 2500,
    };
    expect(new ApiError(422, 'too_many_cells', '', cells).userMessage).toBe(
      ko.errorUi.tooManyCrosstabCells('a', '50', 'b', '51', '2,550', '2,500'),
    );
    // detail 이 없으면 코드의 일반 문구
    expect(new ApiError(422, 'too_many_groups').userMessage).toBe(ko.errors.too_many_groups);
  });

  it('500 은 사고 번호를 보인다 (서버 server.incident 의 본문 꼴; 합성 요청으로 일으킬 수 없어 꼴만 맞춤)', async () => {
    server.use(
      http.get(`${API}/projects`, () =>
        HttpResponse.json(
          {
            error: {
              code: 'internal_error',
              message: '내부 오류 (사고 번호 0a1b2c3d4e5f)',
              detail: { incident_id: '0a1b2c3d4e5f' },
            },
          },
          { status: 500 },
        ),
      ),
    );
    const e = (await api.listProjects().catch((x: unknown) => x)) as ApiError;
    expect(e.userMessage).toBe(ko.errorUi.internal('0a1b2c3d4e5f'));
    expect(e.userMessage).toContain('내부 오류 (사고 번호 0a1b2c3d4e5f)');
  });

  it('업로드 202 는 accepted (읽기 작업 id·상태 주소), wait 는 쿼리로', async () => {
    let url = '';
    server.use(
      http.post(`${API}/projects/:pid/uploads`, ({ request }) => {
        url = request.url;
        return reply(fx6.uploadAccepted);
      }),
    );
    const res = await api.uploadFile(PROJECT.id, new File(['a\n1\n'], 'syn.csv'), { wait: 0 });
    expect(new URL(url).searchParams.get('wait')).toBe('0');
    expect(res.kind).toBe('accepted');
    expect(res.kind === 'accepted' ? res.body.job_id : null).toBe(fx6.uploadAccepted.body.job_id);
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
    expect(res.kind).toBe('done');
    expect(res.kind === 'done' ? res.body.structure.n_rows : null).toBe(320);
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
