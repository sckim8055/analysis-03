import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ko } from '../i18n/ko';
import { fx, IDS, PROJECT } from '../test/fixtures';
import { renderApp, seedWorkspace } from '../test/render';
import { STEP_ROUTES } from '../routes';

describe('작업 공간 틀', () => {
  it('위 막대(프로젝트 이름·표본·비교 집단 자리), 왼쪽 9단계, 아래 진행 막대', async () => {
    seedWorkspace(PROJECT.id, { headSnapshotId: IDS.roles });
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
    seedWorkspace(PROJECT.id, { headSnapshotId: IDS.roles });
    renderApp(`/projects/${PROJECT.id}/mapping`);
    expect(await screen.findByText(ko.steps.lockedHint, { selector: 'p' })).toBeTruthy();
  });

  it('표본 확정 뒤 4~9단계는 자리표시 화면 (routes 표 한 곳에서 등록)', async () => {
    const ok = fx.confirmOk.body as Extract<typeof fx.confirmOk.body, { confirmed: true }>;
    seedWorkspace(PROJECT.id, {
      headSnapshotId: IDS.merged,
      sample: {
        snapshotId: ok.snapshot_id,
        n: ok.n,
        sampleHash: ok.sample_hash,
        snapshotHash: ok.snapshot_hash,
      },
    });
    renderApp(`/projects/${PROJECT.id}/report`);
    expect(await screen.findByRole('heading', { name: '보고서 (준비 중)' })).toBeTruthy();
    expect(STEP_ROUTES.map((r) => r.n)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9]);
    expect(new Set(STEP_ROUTES.map((r) => r.path)).size).toBe(9);
    await waitFor(() => expect(screen.getByTestId('topbar-n').textContent).toBe('N = 319'));
    // 1/9 완료 (3단계) → 11%
    expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe('11');
  });

  it('없는 프로젝트는 오류와 목록 링크', async () => {
    renderApp('/projects/00000000-0000-4000-8000-000000000000/upload');
    expect((await screen.findByRole('alert')).textContent).toContain('요청한 대상을 찾을 수 없습니다.');
    expect(screen.getByRole('link', { name: '프로젝트 목록' })).toBeTruthy();
  });
});
