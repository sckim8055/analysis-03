// 연기 시험 공용: 1 → 9단계를 한 흐름으로 화면에서 진행한다 (launch·local 실행과 F10 계정 모드 실행이 같이 씀).
// 프로젝트 목록 화면이 그려진 App 에서 부른다. 만든 프로젝트 id 는 projectIds 에 쌓인다.
import { existsSync, readFileSync } from 'node:fs';
import { basename, resolve } from 'node:path';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { expect, vi } from 'vitest';
import { ko } from '../src/i18n/ko';

// npm 스크립트는 web/ 에서 실행. T-55: ANALYSIS03_E2E_SAV 로 다른 합성 자료 (같은 변수 + 열을 더한 것; 행 수는 같아야 함)
const SAV = resolve(process.cwd(), process.env.ANALYSIS03_E2E_SAV || '../golden/synthetic/s1/syn_a.sav');
export const projectIds: string[] = [];

/**
 * T-56: 기대값은 자료에서 계산한 것 (`tools/e2e_synthetic.py spec`): `<자료>.e2e.json` 이 있으면 그것, 없으면 syn_a 의
 * `e2e/syn_a.e2e.json` (tests/test_t56_e2e_spec.py 가 syn_a.sav 에서 다시 계산해 같은지 확인). 화면 문구의 수는 서버가
 * 만든 문자열이므로 여기서는 그 수만 비교한다 (숫자를 만들거나 반올림하지 않음).
 */
interface E2eSpec {
  rows: number;
  items: number;
  scales: string[];
  reverse: string[];
  small_groups: Record<string, number>;
}
const SPEC_PATH = existsSync(`${SAV}.e2e.json`)
  ? `${SAV}.e2e.json`
  : resolve(process.cwd(), 'e2e/syn_a.e2e.json');
export const SPEC: E2eSpec = JSON.parse(readFileSync(SPEC_PATH, 'utf-8')) as E2eSpec;

/** T-56: 화면에 사용자에게 보이는 오류가 없는지 (ErrorNotice 등 role=alert). */
export function expectNoVisibleErrors(where: string): void {
  const alerts = screen.queryAllByRole('alert').map((a) => a.textContent ?? '');
  expect(alerts, `${where}: 화면의 오류`).toEqual([]);
}

export async function openNewProject(name: string): Promise<void> {
  const input = await screen.findByLabelText('새 프로젝트 이름');
  // 목록을 처음 읽는 중에 만들면 react-query 가 다시 읽기를 그 읽기에 합쳐 새 프로젝트가 늦게 보인다 (F10 에서 발견)
  await waitFor(() => expect(screen.queryByText(ko.common.loading)).toBeNull(), { timeout: 20000 });
  fireEvent.change(input, { target: { value: name } });
  fireEvent.click(screen.getByRole('button', { name: '프로젝트 만들기' }));
  const link = await screen.findByRole('link', { name }, { timeout: 20000 });
  projectIds.push(link.getAttribute('href')!.split('/')[2]!);
  fireEvent.click(link);
}

export const LONG = { timeout: 90000 };
export const MID = { timeout: 30000 };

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

/** 프로젝트를 열어 둔 상태에서 1 → 9단계 (report.docx 내려받기까지). */
export async function runSteps1to9(): Promise<void> {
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

  // 1단계: 업로드 → 역할 저장
  await screen.findByRole('heading', { name: '1단계 · 업로드' });
  const file = new File([readFileSync(SAV)], basename(SAV));
  fireEvent.change(screen.getByTestId('filedrop-input'), { target: { files: [file] } });
  // 한도(GET /meta)를 받기 전에는 올리기 단추가 꺼져 있다 (F10: 계정 모드에서 가끔 늦음)
  const submitUpload = screen.getByRole('button', { name: '올리기' });
  await waitFor(() => expect(submitUpload).toHaveProperty('disabled', false), MID);
  fireEvent.click(submitUpload);
  await screen.findByRole('heading', { name: '자료 구조' }, MID);
  expect(screen.getByTestId('structure-n').textContent).toBe(String(SPEC.rows));
  await screen.findByRole('heading', { name: '뒤 5행' }, { timeout: 20000 });
  fireEvent.click(await screen.findByRole('button', { name: '역할 저장' }, MID));
  await screen.findByText('열 역할을 저장했습니다.', undefined, MID);
  expectNoVisibleErrors('1단계');

  // 2단계: 클린징 완료
  goStep(/클린징/);
  await screen.findByRole('heading', { name: '2단계 · 클린징' });
  // F7: 자동 탐지는 개수 칩 한 줄 — 칩을 누르면 그 목록만 펼친다
  // T-55: 새 스냅숏의 탐지 결과가 올 때까지 (앞 스냅숏의 결과로 꺼진 칩을 누르지 않게) — 켜진 칩을 기다린다
  const reverseChip = await screen.findByRole('button', { name: /역코딩 후보/ }, { timeout: 20000 });
  await waitFor(() => expect(reverseChip).toHaveProperty('disabled', false), { timeout: 20000 });
  fireEvent.click(reverseChip);
  const reverse = await screen.findByRole('region', { name: /역코딩 후보/ }, { timeout: 20000 });
  for (const item of SPEC.reverse) expect(reverse.textContent).toContain(item);
  fireEvent.click(screen.getByRole('button', { name: '클린징 완료' }));
  await screen.findByText('클린징을 완료로 표시했습니다.');
  expectNoVisibleErrors('2단계');

  // 3단계: 분석 표본 확정
  goStep(/인구통계/);
  await screen.findByRole('heading', { name: '3단계 · 인구통계·분석 표본' });
  for (const [column, small] of Object.entries(SPEC.small_groups)) {
    const card = await screen.findByRole('article', { name: column }, MID);
    await waitFor(() => expect(card.querySelectorAll('tr.is-small').length).toBe(small), { timeout: 20000 });
  }
  fireEvent.click(screen.getByRole('button', { name: '분석 표본 확정' }));
  await screen.findByText(`분석 표본을 확정했습니다 (N = ${SPEC.rows}).`, undefined, MID);
  expect(screen.getByTestId('topbar-n').textContent).toBe(`N = ${SPEC.rows}`);
  await waitFor(() => expect(within(nav()).queryAllByText('잠김')).toHaveLength(0), { timeout: 20000 });
  expectNoVisibleErrors('3단계');

  // 4단계: 자동 제안 적용 → m4 역문항 → 저장
  goStep(/변수 매핑/);
  await screen.findByRole('heading', { name: '4단계 · 변수 매핑' });
  // T-56: 매핑되지 않은 문항 수 = 자료의 문항 수 (서버 문자열 "N개" 의 수만 비교)
  await waitFor(() => expect(screen.getByTestId('unmapped-count').textContent).toBe(`${SPEC.items}개`), {
    timeout: 20000,
  });
  fireEvent.click(screen.getByRole('button', { name: '자동 제안 보기' }));
  fireEvent.click(await screen.findByRole('button', { name: '제안 적용' }, MID));
  expect(screen.getByTestId('unmapped-count').textContent).toBe('0개');
  // 역문항: 자료의 역코딩 후보를 모두 표시 (이미 표시된 것은 그대로)
  for (const item of SPEC.reverse) {
    const scale = item.replace(/\d+$/, '');
    const box = within(screen.getByRole('region', { name: `${scale} › ${scale}` })).getByLabelText(
      `${item} 역문항`,
    ) as HTMLInputElement;
    if (!box.checked) fireEvent.click(box);
  }
  fireEvent.click(screen.getByRole('button', { name: '매핑 저장' }));
  await screen.findByText('매핑을 저장했습니다 (버전 1).', undefined, MID);
  expectNoVisibleErrors('4단계');

  // 5단계: 요인분석·신뢰도 (워커) → 확정
  goStep(/요인분석/);
  await screen.findByRole('heading', { name: '5단계 · 요인분석·신뢰도 (측정 모형 확정)' });
  // F7: 기본 범위 = 변수별 → 서버 제안의 변수 (자료의 척도 수; syn_a 는 xa, xb, xc, m, w, y) 마다 요인분석 블록
  const nScales = SPEC.scales.length;
  await waitFor(() => expect(screen.getAllByText('KMO 와 Bartlett 의 검정')).toHaveLength(nScales), LONG);
  await waitFor(() => expect(screen.getAllByText('신뢰도 통계')).toHaveLength(nScales), LONG);
  const confirm = screen.getByRole('button', { name: '분석 확정 및 승인' });
  await waitFor(() => expect(confirm).toHaveProperty('disabled', false), MID);
  fireEvent.click(confirm);
  await screen.findByText('측정 모형을 확정했습니다 (버전 1).', undefined, MID);
  await screen.findByText('최초 → 최종 문항 수', undefined, MID);
  expectNoVisibleErrors('5단계');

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
  expectNoVisibleErrors('6단계');

  // 7단계: 서버가 만든 가설 → 저장 → 계획 미리보기
  goStep(/가설/);
  await screen.findByRole('heading', { level: 1, name: ko.hypotheses.title }, MID);
  await screen.findByRole('region', { name: '가설 목록' }, MID);
  fireEvent.click(screen.getByRole('button', { name: ko.hypotheses.save }));
  await screen.findByText(/가설을 저장했습니다 \(1번째 버전/, undefined, MID);
  const planBox = screen.getByRole('region', { name: ko.hypotheses.planTitle });
  fireEvent.click(await within(planBox).findByRole('button', { name: ko.hypotheses.makePlan }, MID));
  await screen.findByText(ko.hypotheses.planMade('1'), undefined, MID);
  expectNoVisibleErrors('7단계');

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
  // T-54: 상태 표와 작업 폴링은 따로 갱신된다 (요청을 차례로 보내므로 한 번 늦을 수 있음)
  await screen.findByText(ko.analysis.idle, undefined, MID);

  fireEvent.click(screen.getByRole('link', { name: ko.analysis.tabs.results }));
  const menu = await screen.findByRole('navigation', { name: ko.analysis.menuLabel });
  fireEvent.click(within(menu).getAllByRole('link', { name: /^A001/ })[0]!);
  await waitFor(() => expect(screen.getAllByTestId('thesis-table').length).toBeGreaterThan(0), MID);

  fireEvent.click(screen.getAllByRole('link', { name: ko.analysis.tabs.hypotheses })[0]!);
  await screen.findByTestId('hyp-H1', undefined, MID);
  expectNoVisibleErrors('8단계');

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
  expectNoVisibleErrors('9단계');
}
