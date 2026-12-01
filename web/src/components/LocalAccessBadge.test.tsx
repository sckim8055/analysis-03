// F9: 로컬 접속 모드 배지와 로컬 접속 화면 (서버 GET /meta 의 access 로만 정함).
import { fireEvent, render, screen } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import { App } from '../App';
import { startSession } from '../api/session';
import { setTokenForTests } from '../api/token';
import { ko } from '../i18n/ko';
import { fx2 } from '../test/fixtures-f2';
import { fx } from '../test/fixtures';
import { fx9 } from '../test/fixtures-f9';
import { renderApp } from '../test/render';
import { API, reply, server } from '../test/server';
import { TEST_TOKEN } from '../test/setup';

const env = () => ({
  location: { hash: '', pathname: '/', search: '' },
  history: { replaceState: () => undefined, state: null },
  storage: window.sessionStorage,
});

describe('로컬 접속 모드 배지 (F9)', () => {
  it('meta.access 가 local 이면 늘 보이고, 키보드 초점으로 설명(말풍선)에 닿는다', async () => {
    server.use(http.get(`${API}/meta`, () => reply(fx9.metaLocal)));
    renderApp('/');
    const badge = await screen.findByText(ko.serviceAccess.badge);
    badge.focus();
    expect(document.activeElement).toBe(badge);
    const tipId = badge.getAttribute('aria-describedby');
    expect(tipId).toBeTruthy();
    const tip = screen.getByRole('tooltip', { hidden: true });
    expect(tip.id).toBe(tipId);
    expect(tip.textContent).toBe(ko.serviceAccess.badgeTip);
    fireEvent.keyDown(badge, { key: 'Escape' });
    expect(document.activeElement).not.toBe(badge);
    // 다른 화면으로 가도 남아 있다
    expect(await screen.findByRole('link', { name: fx.projectsList.body.projects[0]!.name })).toBeTruthy();
    expect(screen.getByText(ko.serviceAccess.badge)).toBeTruthy();
  });

  it('launch 방식 서버(access 없음·launch)에서는 보이지 않는다', async () => {
    server.use(http.get(`${API}/meta`, () => reply(fx2.meta)));
    renderApp('/');
    expect(await screen.findByRole('link', { name: fx.projectsList.body.projects[0]!.name })).toBeTruthy();
    expect(screen.queryByText(ko.serviceAccess.badge)).toBeNull();
  });
});

describe('로컬 접속 화면 (F9)', () => {
  it('세션을 받는 동안 기다림 화면, 받으면 프로젝트 목록과 배지', async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((r) => (release = r));
    server.use(
      http.post(`${API}/session`, async () => {
        await gate;
        return HttpResponse.json({ token: TEST_TOKEN, token_type: 'Bearer' });
      }),
      http.get(`${API}/meta`, () => reply(fx9.metaLocal)),
    );
    setTokenForTests(null);
    const started = startSession(env());
    render(<App initialPath="/" />);
    expect(screen.getByRole('heading', { name: ko.serviceAccess.pendingTitle })).toBeTruthy();
    expect(screen.getByRole('status').textContent).toBe(ko.serviceAccess.pendingBody);
    release();
    await started;
    expect(await screen.findByRole('link', { name: fx.projectsList.body.projects[0]!.name })).toBeTruthy();
    expect(await screen.findByText(ko.serviceAccess.badge)).toBeTruthy();
  });

  it('launch 방식 서버(403 local_access_off) → 서버가 출력한 주소로 열라는 안내', async () => {
    server.use(http.post(`${API}/session`, () => reply(fx9.sessionLocalOff)));
    await startSession(env());
    render(<App initialPath="/" />);
    expect(screen.getByRole('heading', { name: ko.token.pages.missing.title })).toBeTruthy();
    expect(screen.getAllByText(/#launch=/).length).toBeGreaterThan(0);
  });

  it('거부(403 local_access_denied) → 링크로 직접 열라는 안내, 다시 시도 단추 없음', async () => {
    server.use(http.post(`${API}/session`, () => reply(fx9.sessionLocalDenied)));
    await startSession(env());
    render(<App initialPath="/" />);
    expect(screen.getByRole('heading', { name: ko.serviceAccess.pages.local_denied.title })).toBeTruthy();
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('서버에 닿지 못하면 다시 시도 단추 (키보드로 닿고 Enter·클릭으로 다시 요청)', async () => {
    let calls = 0;
    server.use(
      http.post(`${API}/session`, () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.error()
          : HttpResponse.json({ token: TEST_TOKEN, token_type: 'Bearer' });
      }),
    );
    await startSession(env());
    render(<App initialPath="/" />);
    expect(screen.getByRole('heading', { name: ko.serviceAccess.pages.local_failed.title })).toBeTruthy();
    const retry = screen.getByRole('button', { name: ko.common.retry });
    retry.focus();
    expect(document.activeElement).toBe(retry);
    fireEvent.click(retry);
    expect(await screen.findByRole('link', { name: fx.projectsList.body.projects[0]!.name })).toBeTruthy();
    expect(calls).toBe(2);
  });

  it('서버가 토큰을 거절(401)하면 "다시 접속" 단추로 새 로컬 세션을 받아 이어서 쓴다', async () => {
    let authorized = false;
    server.use(
      http.get(`${API}/projects`, ({ request }) =>
        authorized && request.headers.get('Authorization') === `Bearer ${TEST_TOKEN}`
          ? reply(fx.projectsList)
          : reply(fx.errorUnauthorized),
      ),
      http.post(`${API}/session`, () => {
        authorized = true;
        return HttpResponse.json({ token: TEST_TOKEN, token_type: 'Bearer' });
      }),
    );
    setTokenForTests('stale-token-0123456789abcdef0123456789');
    render(<App initialPath="/" />);
    expect(await screen.findByRole('heading', { name: ko.token.pages.invalid.title })).toBeTruthy();
    const again = screen.getByRole('button', { name: ko.serviceAccess.reconnect });
    again.focus();
    expect(document.activeElement).toBe(again);
    fireEvent.click(again);
    expect(await screen.findByRole('link', { name: fx.projectsList.body.projects[0]!.name })).toBeTruthy();
  });
});
