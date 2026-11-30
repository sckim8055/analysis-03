import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ko } from '../../../i18n/ko';
import { f4body, setF4 } from '../../../test/f4-handlers';
import { PROJECT4 } from '../../../test/f4-handlers';
import { fx6 } from '../../../test/fixtures-f6';
import { capture, renderStep, resetF4State, stopCapture, useOnce } from './f4-test-utils';
import type { GroupTables, PlanStatus, RunTables, SpssLayoutResponse } from '../../../api/types-results';
import type { Workspace } from '../../../api/types-workspace';

beforeEach(() => resetF4State());
afterEach(() => stopCapture());

const done = f4body<PlanStatus>('plan_status_done');
const runOf = (s: PlanStatus, id: string) => s.analyses.find((a) => a.id === id)!.run_id!;

describe('8단계 분석 실행', () => {
  it('설정 양식·계획 점검·분석 상태 표 (서버 문자열 그대로)', async () => {
    renderStep('analysis');
    expect(await screen.findByRole('heading', { name: ko.analysis.title })).toBeTruthy();
    expect(await screen.findByTestId('status-A001')).toBeTruthy();
    // 계획 점검: 모형 58 의 사용자 판정 알림
    expect(screen.getByText(ko.analysis.issue.no_index_for_model!)).toBeTruthy();
    // 조절된 매개 가설이 있어 부트스트랩 끄기를 고를 수 없음
    const off = screen.getByRole('radio', { name: ko.analysis.bootOptions['0'] }) as HTMLInputElement;
    expect(off.disabled).toBe(true);
    expect(screen.getByText(ko.analysis.bootOffBlocked)).toBeTruthy();
    const row = screen.getByTestId('status-S002');
    expect(within(row).getByText(ko.analysis.statuses.done!)).toBeTruthy();
    expect(within(row).getByText('xa')).toBeTruthy();
    expect(screen.getByText(ko.analysis.idle)).toBeTruthy();
    // 서버 단계 상태
    expect(screen.getByTestId('server-step-8').textContent).toContain(ko.analysis.serverStep('완료'));
  });

  it('계획 만들기: 고른 설정만 보내고 서버가 채우는 키는 보내지 않음', async () => {
    const seen = capture();
    renderStep('analysis');
    await screen.findByTestId('status-A001');
    fireEvent.click(screen.getByRole('radio', { name: ko.analysis.bootOptions['10000'] }));
    fireEvent.click(screen.getByRole('radio', { name: ko.analysis.criteria.sobel }));
    fireEvent.change(screen.getByLabelText(ko.analysis.group), { target: { value: 'gender' } });
    fireEvent.click(screen.getByRole('button', { name: ko.analysis.makePlan }));
    expect(await screen.findByText(ko.analysis.planMade('1'))).toBeTruthy();
    const post = seen.find((r) => r.method === 'POST' && r.path.endsWith('/plan'))!;
    await waitFor(() => expect(post.body).not.toBeNull());
    const settings = (post.body as { settings: Record<string, unknown> }).settings;
    expect(settings).toMatchObject({ boot: 10000, mediation_criterion: 'sobel', comparison_group: 'gender' });
    expect(settings.comparison_codes).toBeNull();
    expect(settings).not.toHaveProperty('project_seed');
    expect(settings).not.toHaveProperty('comparison_sizes');
  });

  it('직접 입력한 부트스트랩 수는 1,000 이상, 서버 한도(100,000) 이하의 정수만', async () => {
    renderStep('analysis');
    await screen.findByTestId('status-A001');
    fireEvent.click(screen.getByRole('radio', { name: ko.analysis.bootOptions.custom }));
    const input = screen.getByLabelText(ko.analysis.bootCustom);
    await waitFor(() => expect(input.getAttribute('max')).toBe('100000'));
    expect(input.getAttribute('min')).toBe('1000');
    const msg = ko.analysis.bootInvalid('1,000', '100,000');
    fireEvent.change(input, { target: { value: '500' } });
    expect(screen.getByText(msg)).toBeTruthy();
    fireEvent.change(input, { target: { value: '100001' } });
    expect(screen.getByText(msg)).toBeTruthy();
    fireEvent.change(input, { target: { value: '100000' } });
    expect(screen.queryByText(msg)).toBeNull();
    expect(screen.getByText(ko.analysis.bootCustomHint('1,000', '100,000'))).toBeTruthy();
  });

  it('모두 실행: 서버의 확정 표본 스냅숏으로 제출', async () => {
    const seen = capture();
    renderStep('analysis');
    await screen.findByTestId('status-A001');
    fireEvent.click(screen.getByRole('button', { name: ko.analysis.runAll }));
    expect(await screen.findByText(/분석 \d+개를 제출했습니다/)).toBeTruthy();
    const post = seen.find((r) => r.method === 'POST' && r.path.endsWith('/plan/run'))!;
    await waitFor(() => expect(post.body).not.toBeNull());
    const sample = f4body<Workspace>('workspace_done').confirmed_sample!.snapshot_id;
    expect(post.body).toEqual({ sample_snapshot_id: sample, which: 'all' });
  });

  it('범주 수 한도(T-43): 실행을 서버가 거부하면 변수 이름과 서로 다른 값의 수를 한국어로', async () => {
    // 계획 실행과 분석 제출은 같은 검사(runner.limits.check_request)로 같은 본문을 준다 — 합성 자료의 id 열(319개)
    useOnce('post', `/projects/${PROJECT4.id}/plan/run`, 422, fx6.limitFrequencies.body);
    renderStep('analysis');
    await screen.findByTestId('status-A001');
    fireEvent.click(screen.getByRole('button', { name: ko.analysis.runAll }));
    const msg = "변수 'id' 의 서로 다른 값이 319개라 빈도분석에 쓸 수 있는 한도 200개를 넘습니다";
    await waitFor(() =>
      expect(
        screen
          .getAllByRole('alert')
          .some((a) => a.textContent!.includes(msg) && a.textContent!.includes('too_many_categories')),
      ).toBe(true),
    );
  });

  it('실행 중: 진행률, 취소, 취소된 분석 다시 실행', async () => {
    setF4({ status: 'plan_status_running' });
    const seen = capture();
    renderStep('analysis');
    const row = await screen.findByTestId('status-A001');
    const bar = within(row).getByRole('progressbar', { name: ko.analysis.progressLabel('A001') });
    expect(bar.getAttribute('aria-valuetext')).toMatch(/^[\d,]+ \/ 10,000$/);
    expect(screen.getByText(ko.analysis.polling)).toBeTruthy();
    // 기다리는 작업 취소
    fireEvent.click(
      within(screen.getByTestId('status-A003')).getByRole('button', { name: ko.analysis.cancel('A003') }),
    );
    expect(await screen.findByText(ko.analysis.cancelled('A003'))).toBeTruthy();
    expect(seen.some((r) => r.method === 'POST' && /\/jobs\/[^/]+\/cancel$/.test(r.path))).toBe(true);
    // 취소된 A002 만 다시 실행 (POST P/plan/run analysis_ids)
    const a002 = screen.getByTestId('status-A002');
    expect(within(a002).getByText(ko.analysis.statuses.cancelled!)).toBeTruthy();
    fireEvent.click(within(a002).getByRole('button', { name: ko.analysis.rerunOne('A002') }));
    await waitFor(() => {
      const run = seen.find((r) => r.path.endsWith('/plan/run'));
      expect((run?.body as { analysis_ids?: string[] } | null)?.analysis_ids).toEqual(['A002']);
    });
  });

  it('진행 중인 작업이 있으면 상태를 다시 읽고, 없으면 읽지 않는다', async () => {
    setF4({ status: 'plan_status_queued' });
    const seen = capture();
    renderStep('analysis');
    await screen.findByTestId('status-A001');
    await waitFor(
      () => expect(seen.filter((r) => r.path.endsWith('/plan/status')).length).toBeGreaterThan(1),
      {
        timeout: 4000,
      },
    );
  });

  it('진행 중인 작업이 없으면 상태를 다시 읽지 않는다', async () => {
    const idle = capture();
    renderStep('analysis');
    await screen.findByText(ko.analysis.idle);
    const n = idle.filter((r) => r.path.endsWith('/plan/status')).length;
    await new Promise((r) => setTimeout(r, 1600));
    expect(idle.filter((r) => r.path.endsWith('/plan/status')).length).toBe(n);
  });

  it('요청을 바꾸는 문서(매핑)가 바뀌어 계획이 낡음: 알림, 실행은 계획을 다시 만든 뒤 제출', async () => {
    setF4({ status: 'plan_status_stale' });
    const seen = capture();
    renderStep('analysis');
    expect(await screen.findByText(ko.analysis.planOutdated(ko.analysis.sources.mapping!))).toBeTruthy();
    const st = f4body<PlanStatus>('plan_status_stale').analyses.find((a) => a.stale)!;
    const reasons = st.stale_reasons.map((r) => ko.analysis.staleReasons[r] ?? r).join(', ');
    expect(within(screen.getByTestId(`status-${st.id}`)).getByText(reasons)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: ko.analysis.runAll }));
    await waitFor(() => expect(seen.some((r) => r.path.endsWith('/plan/run'))).toBe(true));
    const order = seen.filter((r) => r.method === 'POST').map((r) => r.path.split('/').slice(-2).join('/'));
    expect(order.indexOf(order.find((p) => p.endsWith('/plan'))!)).toBeLessThan(order.indexOf('plan/run'));
  });

  it('비교 집단 계획: 작은 집단 경고(계획 점검)를 그대로 보인다', async () => {
    setF4({ plan: 'plan_made_small' });
    renderStep('analysis');
    const items = await screen.findAllByText(ko.analysis.issue.group_small!);
    expect(items.length).toBe(2);
    expect(items[0]!.closest('li')!.textContent).toContain('n=20');
    // 위 막대에도 작은 집단 경고
    expect(screen.getByText(ko.groupSelect.smallWarn('2'))).toBeTruthy();
  });
});

describe('8단계 결과표', () => {
  it('메뉴·범례·논문 표·문장 (서버 글자 그대로)', async () => {
    renderStep('analysis?view=results');
    const menu = await screen.findByRole('navigation', { name: ko.analysis.menuLabel });
    for (const f of [
      '빈도',
      '신뢰도',
      '정규성',
      '상관',
      't검정',
      'ANOVA',
      '교차분석',
      '회귀',
      '매개',
      '조절',
      '조절된 매개',
      '집단 비교',
    ]) {
      expect(within(menu).getByText(f, { selector: '.result-family' })).toBeTruthy();
    }
    expect(within(menu).getByRole('link', { name: ko.analysis.hypothesisMenu })).toBeTruthy();
    expect(screen.getByRole('complementary', { name: ko.analysis.legendTitle })).toBeTruthy();
    fireEvent.click(within(menu).getByRole('link', { name: /^A001/ }));
    await screen.findAllByTestId('thesis-table');
    const tables = f4body<RunTables>('tables_A001');
    const first = screen.getAllByTestId('thesis-table')[0]!;
    expect(within(first).getByText(tables.tables[0]!.title)).toBeTruthy();
    expect(within(first).getByText('37.066***')).toBeTruthy();
    expect(first.textContent).toContain(tables.tables[0]!.notes[0]);
    // 실행 옵션과 시드
    const seed = await screen.findByTestId('run-seed');
    expect(seed.textContent).toBe(String(f4body<{ run: { seed: number } }>('run_A001').run.seed));
  });

  it('문장의 수 ↔ 표의 근거 칸 강조 (양방향)', async () => {
    const rid = runOf(done, 'A001');
    renderStep(`analysis?view=results&a=A001`);
    await screen.findAllByTestId('thesis-table');
    const section = document.querySelector(`[data-run="${rid}"]`) as HTMLElement;
    const num = within(section).getByRole('button', { name: ko.analysis.evidenceLink('0.024') });
    fireEvent.click(num);
    const cell = section.querySelector('td[data-source="eq_m1_coefficients/Int_1/coeff"]')!;
    expect(cell.classList.contains('is-linked')).toBe(true);
    expect(num.getAttribute('aria-pressed')).toBe('true');
    // 표의 칸을 누르면 문장의 수가 강조
    const tCell = section.querySelector(
      'td[data-source="eq_m1_coefficients/Int_1/t"] button',
    ) as HTMLButtonElement;
    fireEvent.click(tCell);
    expect(
      within(section)
        .getByRole('button', { name: ko.analysis.evidenceLink('0.587') })
        .getAttribute('aria-pressed'),
    ).toBe('true');
    expect(cell.classList.contains('is-linked')).toBe(false);
  });

  it('검증 표시: 결과·표 표시와 사유', async () => {
    renderStep('analysis?view=results&a=A001');
    await screen.findAllByTestId('thesis-table');
    const badge = screen.getAllByTestId(`vbadge-${ko.analysis.resultBadge}`)[0]!;
    expect(badge.textContent).toContain(ko.analysis.vstatus.unverified);
    fireEvent.click(within(badge).getByRole('button'));
    expect(within(badge).getByRole('note').textContent).toContain('골든에 없는 옵션');
  });

  it('검증된 분석은 검증 표시', async () => {
    renderStep('analysis?view=results&a=S001');
    await waitFor(() =>
      expect(screen.getAllByTestId(`vbadge-${ko.analysis.tableBadge}`)[0]!.textContent).toContain(
        ko.analysis.vstatus.verified,
      ),
    );
  });

  it('출력 항목: 서버가 낸 묶음의 표만 숨긴다', async () => {
    renderStep('analysis?view=results&a=A001');
    await screen.findAllByTestId('thesis-table');
    const before = screen.getAllByTestId('thesis-table').length;
    expect(screen.getByText('간접효과', { selector: '.thesis-title' })).toBeTruthy();
    fireEvent.click(screen.getByRole('checkbox', { name: ko.analysis.blocks.indirect }));
    expect(screen.queryByText('간접효과', { selector: '.thesis-title' })).toBeNull();
    expect(screen.getAllByTestId('thesis-table').length).toBe(before - 2);
    // 묶음이 없는 표(모형 요약)는 그대로
    expect(screen.getAllByText('모형 요약 (결과변수: med)').length).toBe(1);
  });

  it('SPSS에서 보기: 배치가 있는 분석(신뢰도)은 배치·대응, 없는 분석(빈도)은 안내', async () => {
    renderStep('analysis?view=results&a=S002');
    await screen.findAllByTestId('thesis-table');
    fireEvent.click(screen.getByRole('button', { name: ko.analysis.spssShow }));
    expect(await screen.findByText(ko.analysis.spssTitle('항목 총계 통계'))).toBeTruthy();
    // 칸 글자 = 서버 표시 문자열, 전체 정밀도 값은 title
    const lay = f4body<SpssLayoutResponse>('spss_S002').layouts[0]!;
    const cell = lay.rows.flatMap((r) => r.cells).find((c) => c !== null && c.value === 12.153125)!;
    const td = document.querySelector(`.spss-grid td[data-source="${cell.address}"]`)!;
    expect(td.textContent).toBe(cell.text);
    expect(td.getAttribute('title')).toBe(ko.analysis.spssFullValue('12.153125'));
    // 서버가 만든 SPSS 배치 xlsx 내려받기
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    fireEvent.click(screen.getByRole('button', { name: ko.analysis.spssXlsx }));
    expect(await screen.findByText(/analysis03-spss-reliability-.*\.xlsx/)).toBeTruthy();
    expect(screen.getByText(ko.analysis.corrTitle)).toBeTruthy();
  });

  it('SPSS 배치가 없는 분석(빈도)은 안내', async () => {
    renderStep('analysis?view=results&a=S001');
    await screen.findAllByTestId('thesis-table');
    fireEvent.click(screen.getByRole('button', { name: ko.analysis.spssShow }));
    expect((await screen.findAllByText(ko.analysis.spssUnavailable)).length).toBeGreaterThan(0);
  });

  it('이전 설정과 비교: 같은 분석 id 의 이전 실행과 글자가 다른 칸 표시', async () => {
    const { client } = renderStep('analysis?view=results&a=A001');
    await screen.findAllByTestId('thesis-table');
    fireEvent.click(screen.getByRole('button', { name: ko.analysis.compareOn }));
    expect(await screen.findByText(ko.analysis.compareNone)).toBeTruthy();
    // 신뢰수준을 바꿔 다시 실행한 상태
    setF4({ status: 'plan_status_v2' });
    await client.invalidateQueries();
    const v2 = runOf(f4body<PlanStatus>('plan_status_v2'), 'A001');
    await waitFor(() => expect(document.querySelector(`[data-run="${v2}"]`)).not.toBeNull());
    expect(screen.getByRole('button', { name: ko.analysis.compareOff }).getAttribute('aria-pressed')).toBe(
      'true',
    );
    await waitFor(() => expect(document.querySelectorAll('td.is-changed').length).toBeGreaterThan(0));
    const llci = document.querySelector('td[data-source="eq_m1_coefficients/xa/llci"]')!;
    expect(llci.classList.contains('is-changed')).toBe(true);
    expect(llci.textContent).toContain(ko.analysis.changedMark);
    expect(
      document
        .querySelector('td[data-source="eq_m1_coefficients/xa/coeff"]')!
        .classList.contains('is-changed'),
    ).toBe(false);
  });

  it('비교 집단: 전체와 집단별 표를 차례로 (집단 크기는 계획의 서버 값)', async () => {
    setF4({ plan: 'plan_get_group', status: 'plan_status_group' });
    renderStep('analysis?view=results');
    const menu = await screen.findByRole('navigation', { name: ko.analysis.menuLabel });
    await waitFor(() => expect(within(menu).getAllByRole('link', { name: /^A001/ }).length).toBe(2)); // 조절된 매개 + 집단 비교
    fireEvent.click(within(menu).getAllByRole('link', { name: /^A001/ })[1]!);
    expect(await screen.findByRole('region', { name: ko.analysis.whole })).toBeTruthy();
    expect(
      await screen.findByRole('region', { name: ko.analysis.groupSection('gender = 1', '150') }),
    ).toBeTruthy();
    expect(
      await screen.findByRole('region', { name: ko.analysis.groupSection('gender = 2', '170') }),
    ).toBeTruthy();
    expect(screen.getByText(ko.analysis.groupStacked)).toBeTruthy();
    // 서버 배치 (GET P/plan/analyses/{id}/tables?layout=side_by_side): 넓은 표는 서버가 차례로 쌓음
    fireEvent.click(screen.getByRole('button', { name: ko.analysis.groupLayoutOn }));
    const gt = f4body<GroupTables>('group_tables_A001');
    const box = await screen.findByRole('region', { name: ko.analysis.groupTablesTitle });
    const first = gt.tables[0]!;
    expect(within(box).getByRole('heading', { name: first.title })).toBeTruthy();
    expect(
      within(box).getAllByText(ko.analysis.groupStackedReason(ko.analysis.stackReasons[first.reason!]!))
        .length,
    ).toBe(gt.tables.filter((t) => t.reason === first.reason).length);
    // 12열 이하로 맞는 표는 나란히 (열 묶음 = 전체 | 집단)
    expect(within(box).queryAllByTestId('group-side-by-side').length).toBe(
      gt.tables.filter((t) => t.layout === 'side_by_side').length,
    );
    const cell = first.tables![1]!.rows[0]![1]!;
    const td = box.querySelector(`td[data-source="${cell.source}"][data-run="${cell.run_id}"]`)!;
    expect(td.textContent).toBe(cell.text);
    expect(screen.queryByRole('region', { name: ko.analysis.whole })).toBeNull();
  });
});

describe('8단계 키보드 접근', () => {
  it('누를 수 있는 것은 모두 이름 있는 기본 단추·링크·입력 (Tab 으로 닿음)', async () => {
    renderStep('analysis?view=results&a=A001');
    await screen.findAllByTestId('thesis-table');
    const clickable = document.querySelectorAll<HTMLElement>('.num-link, .cell-link, .vbadge-button');
    expect(clickable.length).toBeGreaterThan(10);
    for (const el of clickable) {
      expect(el.tagName).toBe('BUTTON');
      expect(el.getAttribute('type')).toBe('button');
      expect(el.getAttribute('aria-label')).toBeTruthy();
      expect(el.tabIndex).toBe(0);
    }
    for (const a of document.querySelectorAll('.view-tab, .result-menu a'))
      expect(a.getAttribute('href')).toBeTruthy();
    // 단추는 키보드 포커스를 받고, 누르면 (Enter·Space 는 브라우저가 click 으로 바꿈) 상태가 바뀐다
    const num = document.querySelector<HTMLButtonElement>('.num-link')!;
    num.focus();
    expect(document.activeElement).toBe(num);
    fireEvent.click(num);
    expect(num.getAttribute('aria-pressed')).toBe('true');
  });

  it('판정 대화상자는 Esc 로 닫히고 연 단추로 포커스를 돌려준다', async () => {
    renderStep('analysis?view=hypotheses');
    const row = await screen.findByTestId('hyp-H2');
    const open = within(row).getByRole('button', { name: ko.analysis.overrideButton('H2') });
    open.focus();
    fireEvent.click(open);
    const dialog = await screen.findByRole('dialog', { name: ko.analysis.overrideTitle('H2') });
    expect(dialog.contains(document.activeElement)).toBe(true);
    fireEvent.keyDown(dialog, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(document.activeElement).toBe(open);
  });
});

describe('8단계 가설 요약', () => {
  it('판정 표: 자동·최종·기준·근거·비고 (반대 방향, 따로 추정)', async () => {
    renderStep('analysis?view=hypotheses');
    const h1 = await screen.findByTestId('hyp-H1');
    expect(within(h1).getAllByText('기각').length).toBe(2);
    expect(h1.textContent).toContain('가설과 반대 방향으로 유의');
    const h4 = screen.getByTestId('hyp-H4');
    expect(h4.textContent).toContain(ko.analysis.separately);
    expect(h4.textContent).toContain(ko.analysis.criteria.bootstrap!);
    const link = within(h4).getByRole('link', { name: ko.analysis.evidenceTo('indirect/ind1/effect') });
    expect(link.getAttribute('href')).toContain('view=results&a=A002&cell=indirect%2Find1%2Feffect');
    const h7 = screen.getByTestId('hyp-H7');
    expect(within(h7).getAllByText('보류').length).toBe(2);
  });

  it('사용자 판정 필요: 조건부 효과 표와 함께, 판정 대화상자(사유 필수)', async () => {
    const seen = capture();
    renderStep('analysis?view=hypotheses');
    const item = await screen.findByTestId('need-user-H7');
    await waitFor(() => expect(within(item).getAllByTestId('thesis-table').length).toBeGreaterThan(0));
    expect(within(item).getByText('간접효과', { selector: '.thesis-title' })).toBeTruthy();
    expect(within(item).queryByText('모형 요약 (결과변수: med)')).toBeNull();
    fireEvent.click(within(item).getByRole('button', { name: ko.analysis.overrideButton('H7') }));
    const dialog = await screen.findByRole('dialog', { name: ko.analysis.overrideTitle('H7') });
    fireEvent.change(within(dialog).getByLabelText(ko.analysis.overrideStatus), {
      target: { value: 'supported' },
    });
    fireEvent.click(within(dialog).getByRole('button', { name: ko.analysis.overrideSave }));
    expect(within(dialog).getByText(ko.analysis.overrideReasonRequired)).toBeTruthy();
    expect(seen.some((r) => r.path.endsWith('/override'))).toBe(false);
    fireEvent.change(within(dialog).getByLabelText(ko.analysis.overrideReason), {
      target: { value: '조건부 간접효과를 보고 판정' },
    });
    fireEvent.click(within(dialog).getByRole('button', { name: ko.analysis.overrideSave }));
    expect(await screen.findByText(ko.analysis.overrideSaved('H7'))).toBeTruthy();
    const post = seen.find((r) => r.path.endsWith('/hypotheses/H7/override'))!;
    await waitFor(() =>
      expect(post.body).toEqual({ status: 'supported', reason: '조건부 간접효과를 보고 판정' }),
    );
  });

  it('수동 판정 뒤: 최종 판정과 사용자 판정 사유', async () => {
    setF4({ evaluate: 'evaluate_after_override' });
    renderStep('analysis?view=hypotheses');
    const h7 = await screen.findByTestId('hyp-H7');
    expect(within(h7).getByText('채택')).toBeTruthy();
    expect(h7.textContent).toContain(ko.analysis.decidedByUser('조건부 간접효과의 신뢰구간을 보고 판정함'));
    expect(screen.getByText(ko.analysis.needUserNone)).toBeTruthy();
  });

  it('비교 집단: 집단별 판정 열', async () => {
    setF4({ plan: 'plan_get_group', status: 'plan_status_group', evaluate: 'evaluate_group' });
    renderStep('analysis?view=hypotheses');
    await screen.findByTestId('hyp-H1');
    expect(
      await screen.findByRole('columnheader', { name: ko.analysis.hypGroupCol('gender = 1') }),
    ).toBeTruthy();
    expect(screen.getByRole('columnheader', { name: ko.analysis.hypGroupCol('gender = 2') })).toBeTruthy();
  });
});

describe('8단계 프로젝트 설정·위 막대 비교 집단', () => {
  it('설정 저장 (PUT docs/settings): 기본값은 /meta settings_defaults, 모든 설정을 검사해 보냄', async () => {
    const seen = capture();
    renderStep('analysis?view=settings');
    expect(await screen.findByText(ko.analysis.psDefault)).toBeTruthy();
    const defaults = (f4body<{ settings_defaults: Record<string, unknown> }>('meta').settings_defaults ??
      {}) as {
      small_group_threshold: number;
      harman_threshold: number;
    };
    const small = screen.getByLabelText(ko.analysis.smallGroup) as HTMLInputElement;
    expect(small.value).toBe(String(defaults.small_group_threshold));
    expect((screen.getByLabelText(ko.analysis.harman) as HTMLInputElement).value).toBe(
      String(defaults.harman_threshold),
    );
    fireEvent.click(screen.getByRole('radio', { name: ko.analysis.pModes.B }));
    fireEvent.change(screen.getByLabelText(ko.analysis.decimalKinds.estimate!), { target: { value: '2' } });
    fireEvent.change(small, { target: { value: '20' } });
    fireEvent.click(screen.getByRole('button', { name: ko.analysis.psSave }));
    expect(await screen.findByText(ko.analysis.psSaved('1'))).toBeTruthy();
    const put = seen.find((r) => r.method === 'PUT' && r.path.endsWith('/docs/settings'))!;
    await waitFor(() => expect(put.body).not.toBeNull());
    const sent = (put.body as { body: Record<string, unknown> }).body;
    expect(sent).toMatchObject({
      display: { p_mode: 'B', decimals: { estimate: 2 }, star_target: 'statistic' },
      small_group_threshold: 20,
    });
    expect(Object.keys(sent).sort()).toEqual(
      Object.keys(f4body<{ settings_defaults: object }>('meta').settings_defaults).sort(),
    );
    fireEvent.change(screen.getByLabelText(ko.analysis.alpha), { target: { value: '1.5' } });
    expect(screen.getByText(ko.analysis.alphaInvalid)).toBeTruthy();
    fireEvent.change(screen.getByLabelText(ko.analysis.bootDefault), { target: { value: '10' } });
    expect(screen.getByText(ko.analysis.bootDefaultInvalid('1,000', '100,000'))).toBeTruthy();
    expect(screen.getByRole('button', { name: ko.analysis.psSave })).toHaveProperty('disabled', true);
  });

  it('저장된 설정을 불러온다', async () => {
    setF4({ settings: 'settings_get' });
    renderStep('analysis?view=settings');
    await waitFor(() =>
      expect((screen.getByRole('radio', { name: ko.analysis.pModes.A }) as HTMLInputElement).checked).toBe(
        true,
      ),
    );
    const stored = f4body<{ body: { small_group_threshold: number; report: { font_name: string } } }>(
      'settings_get',
    ).body;
    expect((screen.getByLabelText(ko.analysis.smallGroup) as HTMLInputElement).value).toBe(
      String(stored.small_group_threshold),
    );
    expect((screen.getByLabelText(ko.analysis.fontName) as HTMLInputElement).value).toBe(
      stored.report.font_name,
    );
  });

  it('위 막대 선택기: 인구통계 변수를 고르면 계획의 비교 집단을 정함', async () => {
    const seen = capture();
    renderStep('analysis');
    const select = (await screen.findByLabelText(ko.topbar.group, {
      selector: 'select',
    })) as HTMLSelectElement;
    await waitFor(() => expect(select.disabled).toBe(false));
    await waitFor(() =>
      expect(within(select).getByRole('option', { name: ko.groupSelect.option('gender', '2') })).toBeTruthy(),
    );
    fireEvent.change(select, { target: { value: 'gender' } });
    expect(await screen.findByText(ko.groupSelect.saved('gender'))).toBeTruthy();
    const post = seen.find((r) => r.method === 'POST' && r.path.endsWith('/plan'))!;
    await waitFor(() =>
      expect((post.body as { settings: Record<string, unknown> }).settings).toMatchObject({
        comparison_group: 'gender',
        comparison_codes: null,
        boot: 1000,
      }),
    );
  });
});
