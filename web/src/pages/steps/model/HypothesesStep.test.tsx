import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse, type JsonBodyType } from 'msw';
import { beforeAll, describe, expect, it } from 'vitest';
import { PROJECT, type Recorded } from '../../../test/fixtures';
import { ko } from '../../../i18n/ko';
import { fx67 } from '../../../test/fixtures-model';
import { renderApp } from '../../../test/render';
import { API, reply, server } from '../../../test/server';
import { installFlowStubs } from './testSupport';
import type { HypothesesDocBody, HypothesesResponse } from '../../../api/types-model';
import type { PlanSettingsBody } from '../../../api/types-results';

beforeAll(installFlowStubs);

const r = <T,>(x: Recorded<T>) => reply(x as Recorded<JsonBodyType>);
const storedDoc = fx67.docHypotheses.body as { version: number; body: HypothesesDocBody };

interface Opts {
  stored?: unknown;
  lists?: Recorded<HypothesesResponse>[];
  plan?: Recorded<unknown>;
  model?: Recorded<unknown>;
  put?: Recorded<unknown>;
  /** GET docs/verdicts (기본: 없음 404) */
  verdicts?: Recorded<unknown>;
  /** POST hypotheses/{id}/criterion 의 응답 (기본: 기록한 저장 응답) */
  criterion?: Recorded<unknown>;
}

function handlers(opts: Opts = {}) {
  const puts: HypothesesDocBody[] = [];
  const plans: { settings: PlanSettingsBody }[] = [];
  const criteria: { id: string; body: unknown }[] = [];
  let posts = 0;
  const lists = opts.lists ?? [fx67.hypothesesM7Merged];
  server.use(
    http.get(`${API}/projects/:pid/docs/verdicts`, () => r(opts.verdicts ?? fx67.docVerdictsMissing)),
    http.post(`${API}/projects/:pid/hypotheses/:hid/criterion`, async ({ params, request }) => {
      criteria.push({ id: String(params.hid), body: await request.json() });
      return r(opts.criterion ?? fx67.criterionPut);
    }),
    http.get(`${API}/projects/:pid/docs/model`, () => r(opts.model ?? fx67.docModel)),
    http.get(`${API}/projects/:pid/docs/hypotheses`, () =>
      opts.stored === null
        ? r(fx67.docHypothesesMissing)
        : HttpResponse.json((opts.stored ?? storedDoc) as JsonBodyType),
    ),
    http.post(`${API}/projects/:pid/model/hypotheses`, () => {
      const rec = lists[Math.min(posts, lists.length - 1)]!;
      posts += 1;
      return r(rec);
    }),
    http.put(`${API}/projects/:pid/docs/hypotheses`, async ({ request }) => {
      puts.push(((await request.json()) as { body: HypothesesDocBody }).body);
      return r(opts.put ?? fx67.putHypotheses);
    }),
    http.get(`${API}/projects/:pid/plan`, () => r(opts.plan ?? fx67.planMissing)),
    http.post(`${API}/projects/:pid/plan`, async ({ request }) => {
      plans.push((await request.json()) as { settings: PlanSettingsBody });
      return r(fx67.planSubFactor);
    }),
  );
  return { puts, plans, criteria };
}

async function open() {
  renderApp(`/projects/${PROJECT.id}/hypotheses`);
  await screen.findByRole('heading', { level: 1, name: '가설' });
  return screen.findByRole('region', { name: '가설 목록' });
}

const text = (id: string) => screen.getByRole('textbox', { name: `${id} 문장` }) as HTMLInputElement;
const select = (label: string) => screen.getByRole('combobox', { name: label }) as HTMLSelectElement;
/** 기대 방향 (+/−/없음 단추 묶음) 에서 눌린 것: 'plus' | 'minus' | 'none' */
const direction = (num: string) => {
  const g = screen.getByRole('group', { name: ko.hypotheses.expected(num) });
  const on = within(g)
    .getAllByRole('button')
    .find((b) => b.getAttribute('aria-pressed') === 'true')!;
  const o = ko.hypotheses.expectedOptions;
  return on.getAttribute('aria-label') === o.plus
    ? 'plus'
    : on.getAttribute('aria-label') === o.minus
      ? 'minus'
      : 'none';
};
const setDirection = (num: string, label: string) =>
  fireEvent.click(
    within(screen.getByRole('group', { name: ko.hypotheses.expected(num) })).getByRole('button', {
      name: label,
    }),
  );
/** 부모 가설의 하위가설을 모두 펼친다 (기본은 접힘). */
function expandAll(panel: HTMLElement) {
  for (const b of within(panel).queryAllByRole('button', { name: /하위가설 \d+개 펼치기·접기$/ }))
    if (b.getAttribute('aria-expanded') === 'false') fireEvent.click(b);
}
const numberIn = (row: HTMLElement) => within(row).getAllByRole('button', { name: /강조$/ })[0]!.textContent;
function rowMenu(panel: HTMLElement, num: string, item: string) {
  fireEvent.click(within(panel).getByRole('button', { name: ko.hypothesesF7.rowMenu(num) }));
  fireEvent.click(within(panel).getByRole('menuitem', { name: item }));
}

describe('7단계 가설 확정', () => {
  it('서버가 저장 문서와 병합한 목록: 고친 문장·방향·판정 기준 유지, 고정 순서, 하위가설', async () => {
    handlers();
    const panel = await open();
    expect(screen.getByText('저장된 가설 문서 1번째 버전과 합쳤습니다.')).toBeTruthy();
    // 하위가설은 부모마다 접혀 있다
    expect(
      within(panel)
        .getAllByRole('button', { name: /강조$/ })
        .map((b) => b.textContent),
    ).toEqual(['H1', 'H2', 'H3', 'H4', 'H5', 'H6']);
    expandAll(panel);
    const ids = within(panel)
      .getAllByRole('button', { name: /강조$/ })
      .map((b) => b.textContent);
    expect(ids).toEqual([
      'H1',
      'H1-1',
      'H1-2',
      'H2',
      'H2-1',
      'H2-2',
      'H3',
      'H4',
      'H4-1',
      'H4-2',
      'H5',
      'H5-1',
      'H5-2',
      'H6',
      'H6-1',
      'H6-2',
    ]);
    expect(text('H1').value).toBe('신뢰성은 성과에 정(+)의 영향을 미칠 것이다.');
    expect(direction('H1')).toBe('plus');
    expect(text('H2').value).toBe('신뢰성은 몰입을 높일 것이다.');
    expect(within(text('H2').closest('li')!).getByText('직접 고친 문장')).toBeTruthy();
    expect(select('H4 매개 판정 기준').value).toBe('sobel');
    expect(select('H6 다범주 W 지수 판정').value).toBe('any');
    // 번호는 서버 표시 번호 (순서 바꾸기·번호 잠그기 안내)
    expect(within(panel).getByText(ko.hypothesesF7.orderHint)).toBeTruthy();
    // 저장 문서(방향만 바꾸고 기본 문장)와 병합 결과(방향에 맞춘 문장)가 달라 저장이 필요
    expect(screen.getByText('저장하지 않은 가설 변경이 있습니다.')).toBeTruthy();
  });

  it('문장 인라인 편집·방향·판정 기준 → 저장; 서버가 문장을 다시 만들면 한 번 더 저장; 판정 기준은 저장 뒤 verdicts 로', async () => {
    const { puts, criteria } = handlers({
      stored: null,
      lists: [fx67.hypothesesM7, fx67.hypothesesM7Merged],
    });
    await open();
    expect(screen.getByText('저장된 가설 문서가 없어 새로 만든 목록입니다.')).toBeTruthy();
    fireEvent.change(text('H3'), { target: { value: '몰입은 성과를 높일 것이다.' } });
    setDirection('H1', ko.hypotheses.expectedOptions.plus);
    expect(
      within(text('H1').closest('li')!).getByText('저장하면 방향에 맞게 서버가 문장을 다시 만듭니다.'),
    ).toBeTruthy();
    fireEvent.change(select('H4 매개 판정 기준'), { target: { value: 'baron_kenny' } });
    fireEvent.change(select('H6 다범주 W 지수 판정'), { target: { value: 'all' } });
    // 저장하지 않은 가설의 기준은 가설을 저장할 때 보낸다 (아직 보내지 않음)
    expect(screen.getByTestId('criteria-after-save').textContent).toBe(
      ko.hypotheses.criteriaAfterSave('H4, H6'),
    );
    expect(criteria).toHaveLength(0);
    // 빈 문장은 저장할 수 없다
    fireEvent.change(text('H2'), { target: { value: '  ' } });
    expect(screen.getByText('문장을 비울 수 없습니다.')).toBeTruthy();
    expect((screen.getByRole('button', { name: '가설 저장' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(text('H2'), { target: { value: '신뢰성은 몰입을 높일 것이다.' } });
    fireEvent.click(screen.getByRole('button', { name: '가설 저장' }));
    await screen.findByText('가설을 저장했습니다 (1번째 버전, 방향에 맞춘 문장 반영).');
    expect(puts).toHaveLength(2);
    const first = puts[0]!;
    const h = (id: string) => first.hypotheses.items.find((i) => i.id === id)!;
    expect(h('H3')).toMatchObject({ text: '몰입은 성과를 높일 것이다.', text_edited: true });
    expect(h('H1')).toMatchObject({ expected: '+', text_edited: false });
    expect(h('H2')).toMatchObject({ text: '신뢰성은 몰입을 높일 것이다.', text_edited: true });
    // 가설 문서에는 판정 기준을 쓰지 않는다 (verdicts 문서)
    expect(first.criteria).toEqual({});
    expect(first.overrides).toEqual({});
    // 두 번째 저장 = 서버가 병합해 다시 만든 목록
    expect(puts[1]!.hypotheses).toEqual(fx67.hypothesesM7Merged.body.hypotheses);
    expect(puts[1]!.criteria).toEqual({});
    // 가설을 저장한 뒤 가설마다 POST hypotheses/{id}/criterion
    await waitFor(() => expect(criteria).toHaveLength(2));
    expect(criteria).toEqual([
      { id: 'H4', body: { method: 'baron_kenny', multi_index_rule: 'any' } },
      { id: 'H6', body: { method: null, multi_index_rule: 'all' } },
    ]);
  });

  it('순서 바꾸기(키보드 ↑ 단추)·번호 잠그기 → 문서의 order·numbers 로 저장, 번호는 서버가 다시 매김 (id 는 번호로 안 보임)', async () => {
    const { puts } = handlers({
      lists: [fx67.hypothesesM7Merged, fx67.hypothesesM7Reordered],
      put: fx67.putHypothesesReordered,
    });
    const panel = await open();
    const rows = () =>
      within(panel)
        .getAllByTestId(/^hyp-row-/)
        .map((li) => li.dataset.testid);
    expect(rows().slice(0, 3)).toEqual(['hyp-row-H1', 'hyp-row-H2', 'hyp-row-H3']);
    // 키보드: 행 메뉴(⋯)의 위로·아래로 (첫 행에는 "위로" 가 없다)
    fireEvent.click(within(panel).getByRole('button', { name: ko.hypothesesF7.rowMenu('H1') }));
    expect(within(panel).queryByRole('menuitem', { name: ko.hypotheses.moveUp('H1') })).toBeNull();
    fireEvent.keyDown(within(panel).getByRole('menu'), { key: 'Escape' });
    rowMenu(panel, 'H2', ko.hypotheses.moveUp('H2'));
    expect(rows().slice(0, 3)).toEqual(['hyp-row-H2', 'hyp-row-H1', 'hyp-row-H3']);
    expect(within(panel).getByText(ko.hypotheses.numbersStale)).toBeTruthy();
    rowMenu(panel, 'H3', ko.hypothesesF7.lockNumberHint('H3'));
    fireEvent.change(within(panel).getByLabelText(ko.hypotheses.lockedNumber('H3')), {
      target: { value: 'H9' },
    });
    // 끌기 손잡이도 키보드로 닿는다 (단추)
    expect(within(panel).getByRole('button', { name: ko.hypotheses.dragHandle('H1') })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '가설 저장' }));
    await waitFor(() => expect(puts.length).toBeGreaterThan(0));
    const reordered = fx67.hypothesesM7Reordered.body;
    expect(puts[0]!.order).toEqual(reordered.order);
    expect(puts[0]!.numbers).toEqual(reordered.numbers);
    // 저장 뒤 서버가 매긴 번호: id H2 → H1, id H3 → 잠근 H9
    await waitFor(() =>
      expect(numberIn(screen.getByTestId('hyp-row-H2'))).toBe(reordered.display_numbers!.H2),
    );
    expect(numberIn(screen.getByTestId('hyp-row-H3'))).toBe('H9');
  });

  it('판정 기준의 시작값: verdicts 문서가 예전 가설 문서의 criteria 보다 앞선다', async () => {
    handlers({ verdicts: fx67.docVerdicts });
    await open();
    // 가설 문서(예전 방식)는 H4 = sobel, verdicts 문서는 H4 = bootstrap
    expect(storedDoc.body.criteria.H4!.method).toBe('sobel');
    expect(
      (fx67.docVerdicts.body.body as { criteria: Record<string, { method: string }> }).criteria.H4!.method,
    ).toBe('bootstrap');
    expect(select('H4 매개 판정 기준').value).toBe('bootstrap');
  });

  it('저장된 가설의 판정 기준은 고르는 즉시 POST hypotheses/{id}/criterion (가설 문서는 저장하지 않음)', async () => {
    const merged = fx67.hypothesesM7Merged.body;
    const stored = { ...storedDoc, body: { ...storedDoc.body, hypotheses: merged.hypotheses } };
    const { puts, criteria } = handlers({
      stored,
      verdicts: fx67.docVerdicts,
      criterion: fx67.criterionRestore,
    });
    await open();
    const sel = select('H4 매개 판정 기준');
    sel.focus();
    expect(document.activeElement).toBe(sel);
    fireEvent.change(sel, { target: { value: 'sobel' } });
    await screen.findByText(ko.hypotheses.criterionSaved('H4'));
    expect(criteria).toEqual([{ id: 'H4', body: { method: 'sobel', multi_index_rule: 'any' } }]);
    expect(puts).toHaveLength(0);
    expect(screen.queryByTestId('criteria-after-save')).toBeNull();
  });

  it('서버가 판정 기준을 거부하면(422 invalid_criterion) 오류를 보이고 고르기 전 값으로 되돌린다', async () => {
    const merged = fx67.hypothesesM7Merged.body;
    const stored = { ...storedDoc, body: { ...storedDoc.body, hypotheses: merged.hypotheses } };
    handlers({ stored, criterion: fx67.criterionInvalid });
    await open();
    fireEvent.change(select('H4 매개 판정 기준'), { target: { value: 'baron_kenny' } });
    expect(await screen.findByText('판정 기준 설정이 올바르지 않습니다.')).toBeTruthy();
    await waitFor(() => expect(select('H4 매개 판정 기준').value).toBe('sobel'));
  });

  it('Y 둘(다중 Y; 매핑의 둘째 종속변수 yv2): 나눈 그래프(Y 마다)의 가설, 서버 표시 번호', async () => {
    handlers({ model: fx67.putModelTwoY, lists: [fx67.hypothesesTwoY] });
    const panel = await open();
    const items = fx67.hypothesesTwoY.body.hypotheses.items;
    const ys = new Set(items.map((i) => i.expansion?.y));
    expect(ys).toEqual(new Set(['yv', 'yv2']));
    for (const it of items) {
      const row = within(panel).getByTestId(`hyp-row-${it.id}`);
      expect(numberIn(row)).toBe(it.display_number);
      expect(
        within(row).getByText(
          ko.hypotheses.expansionOf('신뢰성', it.expansion!.y === 'yv' ? '성과' : '충성'),
        ),
      ).toBeTruthy();
    }
    expect(screen.queryByText(ko.hypotheses.notMatched)).toBeNull();
  });

  it('X 둘(다중 X): 나눈 그래프마다 가설, 번호는 한 줄로 (서버 표시 번호, 나눈 그래프 표시)', async () => {
    handlers({ model: fx67.putModelMultiX, lists: [fx67.hypothesesMultiX] });
    const panel = await open();
    const items = fx67.hypothesesMultiX.body.hypotheses.items;
    const xc = items.find((i) => i.expansion?.x === 'xc')!;
    const row = within(panel).getByTestId(`hyp-row-${xc.id}`);
    expect(numberIn(row)).toBe(xc.display_number);
    expect(within(row).getByText(ko.hypotheses.expansionOf('전문성', '성과'))).toBeTruthy();
    expect(screen.queryByText(ko.hypotheses.notMatched)).toBeNull();
  });

  it('저장된 판정 덮어쓰기(overrides)는 그대로 보낸다; 서버 거부 오류를 보인다', async () => {
    const stored = {
      ...storedDoc,
      body: { ...storedDoc.body, overrides: { H1: { status: 'accepted', reason: '합성 예시' } } },
    };
    const { puts } = handlers({ stored });
    server.use(
      http.put(`${API}/projects/:pid/docs/hypotheses`, async ({ request }) => {
        puts.push(((await request.json()) as { body: HypothesesDocBody }).body);
        return r(fx67.putHypothesesInvalid);
      }),
    );
    await open();
    fireEvent.click(screen.getByRole('button', { name: '가설 저장' }));
    await screen.findByText('판정 기준 설정이 올바르지 않습니다.');
    expect(puts[0]!.overrides).toEqual({ H1: { status: 'accepted', reason: '합성 예시' } });
  });

  it('가설을 누르면 강조 (양방향 연동의 패널 쪽)', async () => {
    handlers();
    const panel = await open();
    const b = within(panel).getByRole('button', { name: 'H4 강조' });
    fireEvent.click(b);
    expect(b.getAttribute('aria-pressed')).toBe('true');
    expect(b.closest('li')!.className).toContain('is-highlight');
    fireEvent.click(b);
    expect(b.getAttribute('aria-pressed')).toBe('false');
  });

  it('계획 미리보기: 분석 단위·투입 방식 → POST /plan (나머지 설정은 저장된 계획 값) → 가설별 계획 표', async () => {
    // 저장 문서 = 지금 병합 목록 (저장할 것이 없는 상태)
    const merged = fx67.hypothesesM7Merged.body;
    const stored = { ...storedDoc, body: { ...storedDoc.body, hypotheses: merged.hypotheses } };
    const { plans } = handlers({ stored, plan: fx67.planGet });
    await open();
    const plan = screen.getByRole('region', { name: '분석 계획 미리보기' });
    await waitFor(() => expect(select('분석 단위').value).toBe('sub_factor'));
    expect(select('하위요인 투입 방식').value).toBe('single');
    const rows = within(plan).getAllByRole('row');
    const row = (id: string) => rows.find((x) => within(x).queryByRole('rowheader', { name: id }))!;
    expect(within(row('H1-1')).getByText('PROCESS 모형 7')).toBeTruthy();
    expect(within(row('H4-1')).getByText('PROCESS 모형 4')).toBeTruthy();
    expect(within(row('H4-1')).getByText('예 (그린 모형과 다른 모형으로)')).toBeTruthy();
    expect(within(row('H4-1')).getByText('separately_estimated')).toBeTruthy();
    expect(within(row('H4-1')).getByText(/그린 모형과 다른 모형으로 따로 추정합니다/)).toBeTruthy();
    expect(within(row('H2-1')).getByText(/조건부 효과입니다/)).toBeTruthy();
    expect(within(plan).getByRole('region', { name: '계획 전체의 문제' }).textContent).toContain(
      'too_few_items',
    );
    fireEvent.change(select('분석 단위'), { target: { value: 'variable' } });
    fireEvent.click(within(plan).getByRole('button', { name: '계획 만들기' }));
    await screen.findByText('계획을 만들었습니다 (1번째 버전).');
    const s = plans[0]!.settings as Record<string, unknown>;
    expect(s.unit).toBe('variable');
    expect(s.sub_factor_entry).toBe('single');
    expect(s.boot).toBe(5000);
    // 서버가 채우는 키는 보내지 않는다
    expect('project_seed' in s).toBe(false);
    expect('comparison_sizes' in s).toBe(false);
  });

  it('저장할 가설이 있으면 계획을 만들 수 없다', async () => {
    handlers({ stored: null, lists: [fx67.hypothesesM7] });
    await open();
    const plan = screen.getByRole('region', { name: '분석 계획 미리보기' });
    expect((within(plan).getByRole('button', { name: '계획 만들기' }) as HTMLButtonElement).disabled).toBe(
      true,
    );
    expect(within(plan).getByText(/가설을 먼저 저장하세요/)).toBeTruthy();
  });

  it('연구모형 문서가 없거나 판정되지 않으면 안내', async () => {
    handlers({ model: fx67.docModelMissing });
    renderApp(`/projects/${PROJECT.id}/hypotheses`);
    expect(await screen.findByText(/저장한 연구모형이 없습니다/)).toBeTruthy();
  });

  it('대응 없는 구조는 가설을 만들지 않는다', async () => {
    handlers({ lists: [fx67.hypothesesNoMatch] });
    renderApp(`/projects/${PROJECT.id}/hypotheses`);
    expect(await screen.findByText(/가설을 만들 수 없습니다/)).toBeTruthy();
  });
});
