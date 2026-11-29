import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, describe, expect, it } from 'vitest';
import { App } from '../src/App';
import { api } from '../src/api/client';

// 합성 자료만 쓴다 (저장소의 golden/synthetic).
const SAV = resolve(process.cwd(), '../golden/synthetic/s1/syn_a.sav'); // npm 스크립트는 web/ 에서 실행
const NAME = `e2e 합성 ${new Date().toISOString()}`;
let projectId: string | null = null;

afterAll(async () => {
  if (projectId) await api.deleteProject(projectId);
});

describe('로컬 서버 연기 시험: 1~3단계', () => {
  it('프로젝트 만들기 → 업로드·역할 → 클린징 완료 → 분석 표본 확정', async () => {
    render(<App initialPath="/" />);
    fireEvent.change(await screen.findByLabelText('새 프로젝트 이름'), { target: { value: NAME } });
    fireEvent.click(screen.getByRole('button', { name: '프로젝트 만들기' }));
    const link = await screen.findByRole('link', { name: NAME }, { timeout: 20000 });
    projectId = link.getAttribute('href')!.split('/')[2]!;
    fireEvent.click(link);

    // 1단계
    await screen.findByRole('heading', { name: '1단계 · 업로드' });
    const file = new File([readFileSync(SAV)], 'syn_a.sav');
    fireEvent.change(screen.getByTestId('filedrop-input'), { target: { files: [file] } });
    fireEvent.click(screen.getByRole('button', { name: '올리기' }));
    await screen.findByRole('heading', { name: '자료 구조' }, { timeout: 30000 });
    expect(screen.getByTestId('structure-n').textContent).toBe('320');
    await screen.findByRole('heading', { name: '뒤 5행' }, { timeout: 20000 });
    fireEvent.click(screen.getByRole('button', { name: '역할 저장' }));
    await screen.findByText('열 역할을 저장했습니다.', undefined, { timeout: 30000 });

    // 2단계
    const nav = screen.getByRole('navigation', { name: '단계' });
    fireEvent.click(within(nav).getByRole('link', { name: /클린징/ }));
    await screen.findByRole('heading', { name: '2단계 · 클린징' });
    const reverse = await screen.findByRole('region', { name: /역코딩 후보/ }, { timeout: 20000 });
    expect(reverse.textContent).toContain('xa3');
    fireEvent.click(screen.getByRole('button', { name: '클린징 완료' }));
    await screen.findByText('클린징을 완료로 표시했습니다.');

    // 3단계
    fireEvent.click(within(nav).getByRole('link', { name: /인구통계/ }));
    await screen.findByRole('heading', { name: '3단계 · 인구통계·분석 표본' });
    const region = await screen.findByRole('article', { name: 'region' }, { timeout: 30000 });
    await waitFor(() => expect(region.querySelectorAll('tr.is-small').length).toBe(2), { timeout: 20000 });
    fireEvent.click(screen.getByRole('button', { name: '분석 표본 확정' }));
    await screen.findByText('분석 표본을 확정했습니다 (N = 320).', undefined, { timeout: 30000 });
    expect(screen.getByTestId('topbar-n').textContent).toBe('N = 320');
    await waitFor(() => expect(within(nav).queryAllByText('잠김')).toHaveLength(0), { timeout: 20000 });
  });
});
