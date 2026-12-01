// 로컬 서버 연기 시험: 1 → 9단계를 한 흐름으로 화면에서 진행한다 (실제 서버 + 워커; CI 에서 돌리지 않음).
// 합성 자료만 쓴다 (저장소의 golden/synthetic/s1/syn_a.sav). 만든 프로젝트는 끝나면 지운다.
// F10: 1 → 9단계는 e2e/flowSteps.ts (계정 모드 실행 e2e/accounts.e2e.test.tsx 도 같이 씀). 계정 모드 실행
// (ANALYSIS03_E2E_MODE=accounts) 에서는 이 파일을 건너뛴다.
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterAll, afterEach, describe, expect, it } from 'vitest';
import { App } from '../src/App';
import { api } from '../src/api/client';
import { ko } from '../src/i18n/ko';
import { LONG, MID, openNewProject, projectIds, runSteps1to9 } from './flowSteps';

const ACCOUNTS_RUN = process.env.ANALYSIS03_E2E_MODE === 'accounts';
const NAME = `e2e 합성 ${new Date().toISOString()}`;
const NAME_ASYNC = `e2e 합성 큰 파일 ${new Date().toISOString()}`;

afterEach(cleanup);

afterAll(async () => {
  if (ACCOUNTS_RUN) return;
  for (const id of projectIds) await api.deleteProject(id);
});

/** 합성 CSV (값은 행·열 번호로 만든 1~5): 5 MB 를 넘어 서버가 기다리지 않고 202 로 답하는 크기. */
function bigSyntheticCsv(columns: number, rows: number): string {
  const header = Array.from({ length: columns }, (_, j) => `q${j + 1}`).join(',');
  const lines = [header];
  for (let i = 0; i < rows; i += 1) {
    lines.push(Array.from({ length: columns }, (_, j) => String(((i + j) % 5) + 1)).join(','));
  }
  return `${lines.join('\n')}\n`;
}

describe.skipIf(ACCOUNTS_RUN)('로컬 서버 연기 시험: 1 → 9단계 한 흐름', () => {
  it('업로드 → 역할 → 클린징 완료 → 표본 → 매핑 → 요인분석·신뢰도 확정 → 모형 4 → 가설 → 계획 → 모두 실행 → 결과 → 가설 요약 → report.docx', async () => {
    render(<App initialPath="/" />);
    await openNewProject(NAME);
    await runSteps1to9();
  });

  it('큰 파일 업로드 (202 → 파일을 읽는 중 → 상태 확인 → 자료 구조)', async () => {
    render(<App initialPath="/" />);
    await openNewProject(NAME_ASYNC);
    await screen.findByRole('heading', { name: '1단계 · 업로드' });
    const csv = bigSyntheticCsv(20, 150000);
    expect(csv.length).toBeGreaterThan(5 * 1024 * 1024);
    const file = new File([csv], 'big_synthetic.csv');
    fireEvent.change(screen.getByTestId('filedrop-input'), { target: { files: [file] } });
    const submitUpload = screen.getByRole('button', { name: '올리기' });
    await waitFor(() => expect(submitUpload).toHaveProperty('disabled', false), MID); // GET /meta 뒤에 켜짐
    fireEvent.click(submitUpload);
    // 서버가 202 로 답하면 읽기 상태를 보인다 (queued / running)
    const status = await screen.findByTestId('ingest-status', undefined, MID);
    expect(status.textContent).toMatch(/^big_synthetic\.csv: /);
    expect(screen.getByRole('button', { name: ko.upload.cancelIngest })).toBeTruthy();
    await screen.findByRole('heading', { name: '자료 구조' }, LONG);
    expect(screen.getByTestId('structure-n').textContent).toBe('150,000');
    expect(screen.queryByTestId('ingest-status')).toBeNull();
  });
});
