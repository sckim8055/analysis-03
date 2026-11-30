// 로컬 서버 연기 시험: 1 → 9단계를 한 흐름으로 화면에서 진행한다 (실제 서버 + 워커; CI 에서 돌리지 않음).
// 합성 자료만 쓴다 (저장소의 golden/synthetic/s1/syn_a.sav). 만든 프로젝트는 끝나면 지운다.
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, describe, expect, it, vi } from 'vitest';
import { App } from '../src/App';
import { api } from '../src/api/client';
import { ko } from '../src/i18n/ko';

const SAV = resolve(process.cwd(), '../golden/synthetic/s1/syn_a.sav'); // npm 스크립트는 web/ 에서 실행
const NAME = `e2e 합성 ${new Date().toISOString()}`;
const NAME_ASYNC = `e2e 합성 큰 파일 ${new Date().toISOString()}`;
const projectIds: string[] = [];

afterEach(cleanup);

afterAll(async () => {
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

async function openNewProject(name: string): Promise<void> {
  fireEvent.change(await screen.findByLabelText('새 프로젝트 이름'), { target: { value: name } });
  fireEvent.click(screen.getByRole('button', { name: '프로젝트 만들기' }));
  const link = await screen.findByRole('link', { name }, { timeout: 20000 });
  projectIds.push(link.getAttribute('href')!.split('/')[2]!);
  fireEvent.click(link);
}

const LONG = { timeout: 90000 };
const MID = { timeout: 30000 };

function nav() {
  return screen.getByRole('navigation', { name: ko.steps.navLabel });
}

function goStep(name: RegExp) {
  fireEvent.click(within(nav()).getByRole('link', { name }));
}

/** 템플릿 자리(group)의 첫 후보를 고른다 (자리마다 맞는 종류의 변수가 하나뿐). */
function pickFirst(dialog: HTMLElement, slot: string) {
  const group = within(dialog).getByRole('group', { name: slot });
  const input = group.querySelector('input')!;
  fireEvent.click(input);
}

describe('로컬 서버 연기 시험: 1 → 9단계 한 흐름', () => {
  it('업로드 → 역할 → 클린징 완료 → 표본 → 매핑 → 요인분석·신뢰도 확정 → 모형 4 → 가설 → 계획 → 모두 실행 → 결과 → 가설 요약 → report.docx', async () => {
    // 내려받기: 저장 대신 blob 크기를 잰다
    const blobs: Blob[] = [];
    Object.assign(URL, {
      createObjectURL: (b: Blob) => {
        blobs.push(b);
        return 'blob:e2e';
      },
      revokeObjectURL: () => undefined,
    });
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);

    render(<App initialPath="/" />);
    await openNewProject(NAME);

    // 1단계: 업로드 → 역할 저장
    await screen.findByRole('heading', { name: '1단계 · 업로드' });
    const file = new File([readFileSync(SAV)], 'syn_a.sav');
    fireEvent.change(screen.getByTestId('filedrop-input'), { target: { files: [file] } });
    fireEvent.click(screen.getByRole('button', { name: '올리기' }));
    await screen.findByRole('heading', { name: '자료 구조' }, MID);
    expect(screen.getByTestId('structure-n').textContent).toBe('320');
    await screen.findByRole('heading', { name: '뒤 5행' }, { timeout: 20000 });
    fireEvent.click(await screen.findByRole('button', { name: '역할 저장' }, MID));
    await screen.findByText('열 역할을 저장했습니다.', undefined, MID);

    // 2단계: 클린징 완료
    goStep(/클린징/);
    await screen.findByRole('heading', { name: '2단계 · 클린징' });
    // F7: 자동 탐지는 개수 칩 한 줄 — 칩을 누르면 그 목록만 펼친다
    fireEvent.click(await screen.findByRole('button', { name: /역코딩 후보/ }, { timeout: 20000 }));
    const reverse = await screen.findByRole('region', { name: /역코딩 후보/ }, { timeout: 20000 });
    expect(reverse.textContent).toContain('xa3');
    fireEvent.click(screen.getByRole('button', { name: '클린징 완료' }));
    await screen.findByText('클린징을 완료로 표시했습니다.');

    // 3단계: 분석 표본 확정
    goStep(/인구통계/);
    await screen.findByRole('heading', { name: '3단계 · 인구통계·분석 표본' });
    const region = await screen.findByRole('article', { name: 'region' }, MID);
    await waitFor(() => expect(region.querySelectorAll('tr.is-small').length).toBe(2), { timeout: 20000 });
    fireEvent.click(screen.getByRole('button', { name: '분석 표본 확정' }));
    await screen.findByText('분석 표본을 확정했습니다 (N = 320).', undefined, MID);
    expect(screen.getByTestId('topbar-n').textContent).toBe('N = 320');
    await waitFor(() => expect(within(nav()).queryAllByText('잠김')).toHaveLength(0), { timeout: 20000 });

    // 4단계: 자동 제안 적용 → m4 역문항 → 저장
    goStep(/변수 매핑/);
    await screen.findByRole('heading', { name: '4단계 · 변수 매핑' });
    await waitFor(() => expect(screen.getByTestId('unmapped-count').textContent).toBe('25개'), {
      timeout: 20000,
    });
    fireEvent.click(screen.getByRole('button', { name: '자동 제안 보기' }));
    fireEvent.click(await screen.findByRole('button', { name: '제안 적용' }, MID));
    expect(screen.getByTestId('unmapped-count').textContent).toBe('0개');
    fireEvent.click(within(screen.getByRole('region', { name: 'm › m' })).getByLabelText('m4 역문항'));
    fireEvent.click(screen.getByRole('button', { name: '매핑 저장' }));
    await screen.findByText('매핑을 저장했습니다 (버전 1).', undefined, MID);

    // 5단계: 요인분석·신뢰도 (워커) → 확정
    goStep(/요인분석/);
    await screen.findByRole('heading', { name: '5단계 · 요인분석·신뢰도 (측정 모형 확정)' });
    // F7: 기본 범위 = 변수별 → 서버 제안의 변수 6개 (xa, xb, xc, m, w, y) 마다 요인분석 블록
    await waitFor(() => expect(screen.getAllByText('KMO 와 Bartlett 의 검정')).toHaveLength(6), LONG);
    // 신뢰도: 서버 제안의 변수 6개 (xa, xb, xc, m, w, y)
    await waitFor(() => expect(screen.getAllByText('신뢰도 통계')).toHaveLength(6), LONG);
    const confirm = screen.getByRole('button', { name: '분석 확정 및 승인' });
    await waitFor(() => expect(confirm).toHaveProperty('disabled', false), MID);
    fireEvent.click(confirm);
    await screen.findByText('측정 모형을 확정했습니다 (버전 1).', undefined, MID);
    await screen.findByText('최초 → 최종 문항 수', undefined, MID);

    // 6단계: 템플릿 Model 4 단순매개 (X=x, M=m, Y=y) → 판정 → 저장
    goStep(/연구모형/);
    await screen.findByRole('heading', { level: 1, name: ko.model.title }, MID);
    fireEvent.click(await screen.findByRole('button', { name: ko.model.templates }, MID));
    const dialog = await screen.findByRole('dialog', { name: ko.model.templates }, MID);
    fireEvent.click(await within(dialog).findByRole('button', { name: 'Model 4 단순매개 고르기' }, MID));
    pickFirst(dialog, 'X (독립변수 X)');
    pickFirst(dialog, 'M1 (매개변수 M)');
    pickFirst(dialog, 'Y (종속변수 Y)');
    fireEvent.click(within(dialog).getByRole('button', { name: '그래프 만들기' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    const panel = screen.getByRole('region', { name: '모형 판정' });
    await within(panel).findByText('PROCESS 모형 4', {}, MID);
    fireEvent.click(screen.getByRole('button', { name: ko.model.save }));
    await screen.findByText(ko.model.saved('1'), undefined, MID);

    // 7단계: 서버가 만든 가설 → 저장 → 계획 미리보기
    goStep(/가설/);
    await screen.findByRole('heading', { level: 1, name: ko.hypotheses.title }, MID);
    await screen.findByRole('region', { name: '가설 목록' }, MID);
    fireEvent.click(screen.getByRole('button', { name: ko.hypotheses.save }));
    await screen.findByText(/가설을 저장했습니다 \(1번째 버전/, undefined, MID);
    const planBox = screen.getByRole('region', { name: ko.hypotheses.planTitle });
    fireEvent.click(await within(planBox).findByRole('button', { name: ko.hypotheses.makePlan }, MID));
    await screen.findByText(ko.hypotheses.planMade('1'), undefined, MID);

    // 8단계: 부트스트랩 1,000 으로 계획 → 모두 실행 (워커) → 결과표 → 가설 요약
    goStep(/분석·결과/);
    await screen.findByRole('heading', { name: ko.analysis.title }, MID);
    fireEvent.click(await screen.findByRole('radio', { name: ko.analysis.bootOptions.custom }, MID));
    fireEvent.change(screen.getByLabelText(ko.analysis.bootCustom), { target: { value: '1000' } });
    fireEvent.click(screen.getByRole('button', { name: ko.analysis.makePlan }));
    await screen.findByText(ko.analysis.planMade('2'), undefined, MID);
    fireEvent.click(await screen.findByRole('button', { name: ko.analysis.runAll }));
    await screen.findByText(/분석 \d+개를 제출했습니다/, undefined, MID);
    await waitFor(
      () => {
        const rows = screen.getAllByTestId(/^status-/);
        expect(rows.length).toBeGreaterThan(0);
        for (const row of rows) expect(within(row).getByText(ko.analysis.statuses.done!)).toBeTruthy();
      },
      { timeout: 180000, interval: 500 },
    );
    expect(screen.getByText(ko.analysis.idle)).toBeTruthy();

    fireEvent.click(screen.getByRole('link', { name: ko.analysis.tabs.results }));
    const menu = await screen.findByRole('navigation', { name: ko.analysis.menuLabel });
    fireEvent.click(within(menu).getAllByRole('link', { name: /^A001/ })[0]!);
    await waitFor(() => expect(screen.getAllByTestId('thesis-table').length).toBeGreaterThan(0), MID);

    fireEvent.click(screen.getAllByRole('link', { name: ko.analysis.tabs.hypotheses })[0]!);
    await screen.findByTestId('hyp-H1', undefined, MID);

    // 9단계: report.docx 내려받기 (서버 파일 이름, 비어 있지 않음, 빠진 분석 0)
    goStep(/보고서/);
    await screen.findByText(ko.report.noticeOk, undefined, MID);
    fireEvent.click(screen.getByRole('button', { name: ko.report.reportDocx }));
    expect((await screen.findByTestId('report-missing-header', undefined, MID)).textContent).toBe(
      ko.report.missingHeader('0'),
    );
    const a = click.mock.contexts[click.mock.contexts.length - 1] as HTMLAnchorElement;
    expect(a.download).toMatch(/^analysis03-report-.*\.docx$/);
    const docx = blobs[blobs.length - 1]!;
    expect(docx.size).toBeGreaterThan(1000);
    // docx = zip (PK 머리)
    expect([...new Uint8Array(await docx.slice(0, 2).arrayBuffer())]).toEqual([0x50, 0x4b]);
  });

  it('큰 파일 업로드 (202 → 파일을 읽는 중 → 상태 확인 → 자료 구조)', async () => {
    render(<App initialPath="/" />);
    await openNewProject(NAME_ASYNC);
    await screen.findByRole('heading', { name: '1단계 · 업로드' });
    const csv = bigSyntheticCsv(20, 150000);
    expect(csv.length).toBeGreaterThan(5 * 1024 * 1024);
    const file = new File([csv], 'big_synthetic.csv');
    fireEvent.change(screen.getByTestId('filedrop-input'), { target: { files: [file] } });
    fireEvent.click(screen.getByRole('button', { name: '올리기' }));
    // 서버가 202 로 답하면 읽기 상태를 보인다 (queued / running)
    const status = await screen.findByTestId('ingest-status', undefined, MID);
    expect(status.textContent).toMatch(/^big_synthetic\.csv: /);
    expect(screen.getByRole('button', { name: ko.upload.cancelIngest })).toBeTruthy();
    await screen.findByRole('heading', { name: '자료 구조' }, LONG);
    expect(screen.getByTestId('structure-n').textContent).toBe('150,000');
    expect(screen.queryByTestId('ingest-status')).toBeNull();
  });
});
