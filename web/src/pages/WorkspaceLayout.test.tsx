import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ko } from '../i18n/ko';
import { fx2, PROJECT2 as PROJECT } from '../test/fixtures-f2';
import { useF2 } from '../test/handlers-f2';
import { renderApp } from '../test/render';
import { STEP_ROUTES } from '../routes';

describe('작업 공간 틀', () => {
  it('위 막대(프로젝트 이름·표본·비교 집단 자리), 왼쪽 9단계, 아래 진행 막대', async () => {
    useF2({ workspace: fx2.wsPutStep1 });
    renderApp(`/projects/${PROJECT.id}`);
    expect((await screen.findByTestId('topbar-project')).textContent).toBe(PROJECT.name);
    expect(screen.getByText('확정 전')).toBeTruthy();
    const group = screen.getByLabelText(/비교 집단/) as HTMLSelectElement;
    expect(group.disabled).toBe(true);
    const nav = screen.getByRole('navigation', { name: '단계' });
    const items = within(nav).getAllByRole('listitem');
    expect(items.map((li) => li.querySelector('.stepper-title')?.textContent)).toEqual(ko.steps.names);
    // 색인 경로는 1단계로
    expect(await screen.findByRole('heading', { name: '1단계 · 업로드' })).toBeTruthy();
    expect(screen.getByRole('progressbar', { name: '전체 진행' })).toBeTruthy();
  });

  it('잠긴 단계에 주소로 들어오면 안내', async () => {
    useF2({ workspace: fx2.wsPutStep1 });
    renderApp(`/projects/${PROJECT.id}/mapping`);
    expect(await screen.findByText(ko.steps.lockedHint, { selector: 'p' })).toBeTruthy();
  });

  it('표본 확정 뒤 6~9단계는 자리표시 화면 (routes 표 한 곳에서 등록), 진행 막대는 서버 단계 상태', async () => {
    useF2({ workspace: fx2.wsRemarked });
    renderApp(`/projects/${PROJECT.id}/report`);
    expect(await screen.findByRole('heading', { name: ko.report.title })).toBeTruthy();
    expect(STEP_ROUTES.map((r) => r.n)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9]);
    expect(new Set(STEP_ROUTES.map((r) => r.path)).size).toBe(9);
    await waitFor(() => expect(screen.getByTestId('topbar-n').textContent).toBe('N = 319'));
    // 서버 작업 상태: 1~3단계 완료 → 3/9 → 33%
    expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe('33');
  });

  it('처음 여는 단계(서버 상태 "시작 전")에는 세 줄 도움말 띠, 완료한 단계에는 없음', async () => {
    useF2({ workspace: fx2.wsPutStep1 });
    renderApp(`/projects/${PROJECT.id}/cleansing`);
    const help = await screen.findByRole('group', { name: '클린징 도움말' });
    expect(
      within(help)
        .getAllByRole('listitem')
        .map((li) => li.textContent),
    ).toEqual([...ko.steps.help[1]]);
    const summary = within(help).getByText(ko.steps.helpToggle);
    expect(summary.tagName).toBe('SUMMARY'); // 키보드로 접고 펼 수 있음 (details/summary)
  });

  it('완료한 단계에는 도움말 띠가 없다', async () => {
    useF2({ workspace: fx2.wsPutStep1 });
    renderApp(`/projects/${PROJECT.id}/upload`);
    await screen.findByRole('heading', { name: '1단계 · 업로드' });
    expect(screen.queryByText(ko.steps.helpToggle)).toBeNull();
  });

  it('없는 프로젝트는 오류와 목록 링크', async () => {
    renderApp('/projects/00000000-0000-4000-8000-000000000000/upload');
    expect((await screen.findByRole('alert')).textContent).toContain('요청한 대상을 찾을 수 없습니다.');
    expect(screen.getByRole('link', { name: '프로젝트 목록' })).toBeTruthy();
  });
});
