import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse, type JsonBodyType } from 'msw';
import { beforeAll, describe, expect, it } from 'vitest';
import { fx, IDS, PROJECT, type Recorded } from '../../../test/fixtures';
import { fx67 } from '../../../test/fixtures-model';
import { renderApp, seedWorkspace } from '../../../test/render';
import { API, reply, server } from '../../../test/server';
import { installFlowStubs } from './testSupport';
import type { HypothesesDocBody, HypothesesResponse, PlanSettingsBody } from './types';

beforeAll(installFlowStubs);

function seedSample() {
  seedWorkspace(PROJECT.id, {
    headSnapshotId: IDS.merged,
    sample: {
      snapshotId: IDS.merged,
      n: 319,
      sampleHash: 'synthetic',
      snapshotHash: fx.snapshotMerged.body.hash,
    },
  });
}

const r = <T,>(x: Recorded<T>) => reply(x as Recorded<JsonBodyType>);
const storedDoc = fx67.docHypotheses.body as { version: number; body: HypothesesDocBody };

interface Opts {
  stored?: unknown;
  lists?: Recorded<HypothesesResponse>[];
  plan?: Recorded<unknown>;
  model?: Recorded<unknown>;
}

function handlers(opts: Opts = {}) {
  const puts: HypothesesDocBody[] = [];
  const plans: { settings: PlanSettingsBody }[] = [];
  let posts = 0;
  const lists = opts.lists ?? [fx67.hypothesesM7Merged];
  server.use(
    http.get(`${API}/projects/:pid/workspace`, () => r(fx67.workspace)),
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
      return r(fx67.putHypotheses);
    }),
    http.get(`${API}/projects/:pid/plan`, () => r(opts.plan ?? fx67.planMissing)),
    http.post(`${API}/projects/:pid/plan`, async ({ request }) => {
      plans.push((await request.json()) as { settings: PlanSettingsBody });
      return r(fx67.planSubFactor);
    }),
  );
  return { puts, plans };
}

async function open() {
  renderApp(`/projects/${PROJECT.id}/hypotheses`);
  await screen.findByRole('heading', { level: 1, name: '가설' });
  return screen.findByRole('region', { name: '가설 목록' });
}

const text = (id: string) => screen.getByRole('textbox', { name: `${id} 문장` }) as HTMLInputElement;
const select = (label: string) => screen.getByRole('combobox', { name: label }) as HTMLSelectElement;

describe('7단계 가설 확정', () => {
  it('서버가 저장 문서와 병합한 목록: 고친 문장·방향·판정 기준 유지, 고정 순서, 하위가설', async () => {
    seedSample();
    handlers();
    const panel = await open();
    expect(screen.getByText('저장된 가설 문서 1번째 버전과 합쳤습니다.')).toBeTruthy();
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
    expect(select('H1 기대 방향').value).toBe('plus');
    expect(text('H2').value).toBe('신뢰성은 몰입을 높일 것이다.');
    expect(within(text('H2').closest('li')!).getByText('직접 고친 문장')).toBeTruthy();
    expect(select('H4 매개 판정 기준').value).toBe('sobel');
    expect(select('H6 다범주 W 지수 판정').value).toBe('any');
    // 순서·번호는 바꿀 수 없음을 알린다 (문서에 순서 칸이 없음)
    expect(within(panel).getByText(/순서는 바꿀 수 없습니다/)).toBeTruthy();
    // 저장 문서(방향만 바꾸고 기본 문장)와 병합 결과(방향에 맞춘 문장)가 달라 저장이 필요
    expect(screen.getByText('저장하지 않은 가설 변경이 있습니다.')).toBeTruthy();
  });

  it('문장 인라인 편집·방향·판정 기준 → 저장; 서버가 문장을 다시 만들면 한 번 더 저장', async () => {
    seedSample();
    const { puts } = handlers({ stored: null, lists: [fx67.hypothesesM7, fx67.hypothesesM7Merged] });
    await open();
    expect(screen.getByText('저장된 가설 문서가 없어 새로 만든 목록입니다.')).toBeTruthy();
    fireEvent.change(text('H3'), { target: { value: '몰입은 성과를 높일 것이다.' } });
    fireEvent.change(select('H1 기대 방향'), { target: { value: 'plus' } });
    expect(
      within(text('H1').closest('li')!).getByText('저장하면 방향에 맞게 서버가 문장을 다시 만듭니다.'),
    ).toBeTruthy();
    fireEvent.change(select('H4 매개 판정 기준'), { target: { value: 'baron_kenny' } });
    fireEvent.change(select('H6 다범주 W 지수 판정'), { target: { value: 'all' } });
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
    expect(first.criteria).toEqual({
      H4: { method: 'baron_kenny', multi_index_rule: 'any' },
      H6: { method: null, multi_index_rule: 'all' },
    });
    expect(first.overrides).toEqual({});
    // 두 번째 저장 = 서버가 병합해 다시 만든 목록 (같은 판정 기준)
    expect(puts[1]!.hypotheses).toEqual(fx67.hypothesesM7Merged.body.hypotheses);
    expect(puts[1]!.criteria).toEqual(first.criteria);
  });

  it('저장된 판정 덮어쓰기(overrides)는 그대로 보낸다; 서버 거부 오류를 보인다', async () => {
    seedSample();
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
    seedSample();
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
    seedSample();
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
    seedSample();
    handlers({ stored: null, lists: [fx67.hypothesesM7] });
    await open();
    const plan = screen.getByRole('region', { name: '분석 계획 미리보기' });
    expect((within(plan).getByRole('button', { name: '계획 만들기' }) as HTMLButtonElement).disabled).toBe(
      true,
    );
    expect(within(plan).getByText(/가설을 먼저 저장하세요/)).toBeTruthy();
  });

  it('연구모형 문서가 없거나 판정되지 않으면 안내', async () => {
    seedSample();
    handlers({ model: fx67.docModelMissing });
    renderApp(`/projects/${PROJECT.id}/hypotheses`);
    expect(await screen.findByText(/저장한 연구모형이 없습니다/)).toBeTruthy();
  });

  it('대응 없는 구조는 가설을 만들지 않는다', async () => {
    seedSample();
    handlers({ lists: [fx67.hypothesesNoMatch] });
    renderApp(`/projects/${PROJECT.id}/hypotheses`);
    expect(await screen.findByText(/가설을 만들 수 없습니다/)).toBeTruthy();
  });
});
