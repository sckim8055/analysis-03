import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import { App } from '../App';
import { setTokenForTests } from '../api/token';
import { fx, PROJECT } from '../test/fixtures';
import { API, reply, server } from '../test/server';
import { renderApp } from '../test/render';

describe('토큰 화면', () => {
  it('토큰이 없으면 서버가 출력한 주소로 열라고 안내한다', () => {
    setTokenForTests(null);
    render(<App initialPath="/" />);
    expect(screen.getByRole('heading', { name: '접속 토큰이 없습니다' })).toBeTruthy();
    expect(screen.getByText(/uv run python -m server/)).toBeTruthy();
  });

  it('서버가 토큰을 거부하면(401) 토큰 오류 화면', async () => {
    server.use(http.get(`${API}/projects`, () => reply(fx.errorUnauthorized)));
    render(<App initialPath="/" />);
    expect(await screen.findByRole('heading', { name: '토큰이 맞지 않습니다' })).toBeTruthy();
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
