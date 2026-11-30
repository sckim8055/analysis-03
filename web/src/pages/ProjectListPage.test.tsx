import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import { App } from '../App';
import { startSession } from '../api/session';
import { setTokenForTests } from '../api/token';
import { ko } from '../i18n/ko';
import { fx6 } from '../test/fixtures-f6';
import { TEST_TOKEN } from '../test/setup';
import { fx, PROJECT } from '../test/fixtures';
import { API, reply, server } from '../test/server';
import { renderApp } from '../test/render';

describe('시작 흐름 화면 (T-43)', () => {
  const env = (hash: string) => ({
    location: { hash, pathname: '/', search: '' },
    history: { replaceState: () => undefined, state: null },
    storage: window.sessionStorage,
  });

  it('토큰도 실행 코드도 없으면 서버가 출력한 #launch= 주소로 열라고 안내한다', () => {
    setTokenForTests(null);
    render(<App initialPath="/" />);
    expect(screen.getByRole('heading', { name: ko.token.pages.missing.title })).toBeTruthy();
    expect(screen.getByText(/uv run python -m server/)).toBeTruthy();
    expect(screen.getAllByText(/#launch=/).length).toBeGreaterThan(0);
  });

  it('실행 코드를 바꾸는 동안 기다림 화면, 바꾸면 프로젝트 목록', async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((r) => (release = r));
    server.use(
      http.post(`${API}/session`, async () => {
        await gate;
        return HttpResponse.json({ token: TEST_TOKEN, token_type: 'Bearer' });
      }),
    );
    const started = startSession(env('#launch=launch-code-0123456789abcdef'));
    render(<App initialPath="/" />);
    expect(screen.getByRole('heading', { name: ko.token.pendingTitle })).toBeTruthy();
    expect(screen.getByRole('status').textContent).toBe(ko.token.pendingBody);
    release();
    await started;
    expect(await screen.findByRole('link', { name: fx.projectsList.body.projects[0]!.name })).toBeTruthy();
  });

  it('서버가 실행 코드를 거절하면(401 invalid_launch_code) 서버를 다시 시작하라는 화면', async () => {
    server.use(http.post(`${API}/session`, () => reply(fx6.sessionReused)));
    await startSession(env('#launch=launch-code-0123456789abcdef'));
    render(<App initialPath="/" />);
    expect(screen.getByRole('heading', { name: ko.token.pages.launch_invalid.title })).toBeTruthy();
    for (const step of ko.token.restartSteps) expect(screen.getByText(step)).toBeTruthy();
  });

  it('서버에 닿지 못하면 다시 시도 단추 (키보드로 닿음)', async () => {
    let calls = 0;
    server.use(
      http.post(`${API}/session`, () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.error()
          : HttpResponse.json({ token: TEST_TOKEN, token_type: 'Bearer' });
      }),
    );
    await startSession(env('#launch=launch-code-0123456789abcdef'));
    render(<App initialPath="/" />);
    expect(screen.getByRole('heading', { name: ko.token.pages.launch_failed.title })).toBeTruthy();
    const retry = screen.getByRole('button', { name: ko.common.retry });
    retry.focus();
    expect(document.activeElement).toBe(retry);
    fireEvent.click(retry);
    expect(await screen.findByRole('link', { name: fx.projectsList.body.projects[0]!.name })).toBeTruthy();
  });

  it('서버가 토큰을 거부하면(401; 서버를 다시 시작함) 접속이 끝났다는 화면', async () => {
    server.use(http.get(`${API}/projects`, () => reply(fx.errorUnauthorized)));
    render(<App initialPath="/" />);
    expect(await screen.findByRole('heading', { name: ko.token.pages.invalid.title })).toBeTruthy();
  });
});

describe('프로젝트 목록', () => {
  it('목록을 보여 주고 링크는 1단계로', async () => {
    renderApp('/');
    const first = fx.projectsList.body.projects[0]!;
    const link = await screen.findByRole('link', { name: first.name });
    expect(link.getAttribute('href')).toBe(`/projects/${first.id}/upload`);
  });

  it('만들기: 이름을 보내고 목록을 다시 읽는다', async () => {
    let body: unknown = null;
    server.use(
      http.post(`${API}/projects`, async ({ request }) => {
        body = await request.json();
        return reply(fx.projectCreate);
      }),
    );
    renderApp('/');
    const input = screen.getByLabelText('새 프로젝트 이름');
    const button = screen.getByRole('button', { name: '프로젝트 만들기' });
    expect(button).toHaveProperty('disabled', true);
    fireEvent.change(input, { target: { value: '  새 연구  ' } });
    fireEvent.click(button);
    await screen.findByText('프로젝트를 만들었습니다.');
    expect(body).toEqual({ name: '새 연구' });
  });

  it('이름 바꾸기 대화상자', async () => {
    let body: unknown = null;
    server.use(
      http.patch(`${API}/projects/:pid`, async ({ request }) => {
        body = await request.json();
        return reply(fx.projectRename);
      }),
    );
    renderApp('/');
    await screen.findAllByRole('link');
    fireEvent.click(screen.getAllByRole('button', { name: '이름 바꾸기' })[0]!);
    const dialog = screen.getByRole('dialog', { name: '프로젝트 이름 바꾸기' });
    const input = within(dialog).getByLabelText('새 이름');
    fireEvent.change(input, { target: { value: '바뀐 이름' } });
    fireEvent.click(within(dialog).getByRole('button', { name: '저장' }));
    await screen.findByText('이름을 바꿨습니다.');
    expect(body).toEqual({ name: '바뀐 이름' });
  });

  it('삭제: 이름을 그대로 입력해야 하고, 지운 뒤 서버가 준 표별 행 수를 보여 준다', async () => {
    let deleted = false;
    server.use(
      http.delete(`${API}/projects/:pid`, () => {
        deleted = true;
        return reply(fx.projectDelete);
      }),
    );
    renderApp('/');
    // 기록한 목록에서 스냅숏까지 기록한 F1 프로젝트의 줄
    const projects = fx.projectsList.body.projects;
    const at = projects.findIndex((p) => p.id === PROJECT.id);
    const first = projects[at]!;
    await screen.findByRole('link', { name: first.name });
    fireEvent.click(screen.getAllByRole('button', { name: '삭제' })[at]!);
    const dialog = screen.getByRole('dialog', { name: '프로젝트 삭제' });
    await within(dialog).findByText(
      `지금 이 프로젝트에 있는 스냅숏: ${fx.snapshotsList.body.snapshots.length}개`,
    );
    const confirm = within(dialog).getByRole('button', { name: '영구 삭제' });
    expect(confirm).toHaveProperty('disabled', true);
    fireEvent.change(within(dialog).getByLabelText('프로젝트 이름 입력'), {
      target: { value: `${first.name} ` },
    });
    expect(confirm).toHaveProperty('disabled', true);
    fireEvent.change(within(dialog).getByLabelText('프로젝트 이름 입력'), { target: { value: first.name } });
    fireEvent.click(confirm);
    const done = await screen.findByRole('dialog', { name: '삭제했습니다' });
    expect(deleted).toBe(true);
    const counts = fx.projectDelete.body.deleted;
    expect(within(done).getByRole('row', { name: `스냅숏 ${counts.snapshot}` })).toBeTruthy();
    expect(within(done).getByRole('row', { name: `감사 기록 ${counts.audit}` })).toBeTruthy();
    fireEvent.keyDown(done, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('목록 오류는 한국어 문구와 코드', async () => {
    server.use(
      http.get(`${API}/projects`, () =>
        HttpResponse.json(
          { error: { code: 'storage_unavailable', message: '저장소에 연결할 수 없음', detail: {} } },
          { status: 503 },
        ),
      ),
    );
    renderApp('/');
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('저장소(데이터베이스)에 연결할 수 없습니다.');
    expect(alert.textContent).toContain('storage_unavailable');
  });
});
