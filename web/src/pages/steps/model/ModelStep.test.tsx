import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse, type JsonBodyType } from 'msw';
import { beforeAll, describe, expect, it } from 'vitest';
import { PROJECT, type Recorded } from '../../../test/fixtures';
import { ko } from '../../../i18n/ko';
import { fx67 } from '../../../test/fixtures-model';
import { renderApp } from '../../../test/render';
import { API, reply, server } from '../../../test/server';
import { graphKey, normalizeGraph } from './graphState';
import { bodyGraph, installFlowStubs } from './testSupport';
import type { Graph } from '../../../api/types-model';

beforeAll(installFlowStubs);

const r = <T extends JsonBodyType>(x: Recorded<T>) => reply(x as Recorded<JsonBodyType>);

/** 그래프 구조 → 기록한 판정 응답 */
const MATCHES: [Recorded<JsonBodyType>, Graph | null][] = [
  [fx67.matchM4, bodyGraph(fx67.putModelM4)],
  [fx67.matchM6, bodyGraph(fx67.putModelM6)],
  [fx67.matchM7, bodyGraph(fx67.putModelM7)],
  [fx67.matchM14, bodyGraph(fx67.putModelM14)],
  [fx67.matchM59, bodyGraph(fx67.putModelM59)],
] as unknown as [Recorded<JsonBodyType>, Graph | null][];

function handlers(opts: { model?: Recorded<unknown> } = {}) {
  const matchCalls: Graph[] = [];
  const putCalls: Graph[] = [];
  server.use(
    http.get(`${API}/templates`, () => r(fx67.templates)),
    http.get(`${API}/projects/:pid/docs/mapping`, () => HttpResponse.json(fx67.docMapping.body)),
    http.get(`${API}/projects/:pid/docs/model`, () =>
      opts.model ? r(opts.model as Recorded<JsonBodyType>) : r(fx67.docModelMissing),
    ),
    http.post(`${API}/projects/:pid/model/match`, async ({ request }) => {
      const { graph } = (await request.json()) as { graph: Graph };
      matchCalls.push(graph);
      const hit = MATCHES.find(
        ([, g]) => g !== null && graphKey(normalizeGraph(g)) === graphKey(normalizeGraph(graph)),
      );
      return hit ? reply(hit[0]) : r(fx67.matchNoMatch);
    }),
    http.put(`${API}/projects/:pid/docs/model`, async ({ request }) => {
      const { body } = (await request.json()) as { body: Graph };
      putCalls.push(body);
      const hit = MATCHES.findIndex(
        ([, g]) => g !== null && graphKey(normalizeGraph(g)) === graphKey(normalizeGraph(body)),
      );
      const saved = [fx67.putModelM4, fx67.putModelM6, fx67.putModelM7, fx67.putModelM14, fx67.putModelM59][
        hit
      ];
      return saved ? r(saved) : r(fx67.putModelInvalid);
    }),
  );
  return { matchCalls, putCalls };
}

async function open() {
  renderApp(`/projects/${PROJECT.id}/model`);
  return screen.findByRole('heading', { level: 1, name: '연구모형' });
}

function placeButton(name: string) {
  return screen.getByRole('button', { name: `${name} 캔버스에 놓기` });
}

describe('6단계 연구모형 빌더', () => {
  it('변수 목록은 매핑한 변수를 종류별로, 놓은 변수는 다시 놓을 수 없다; 판정은 디바운스된 POST /model/match', async () => {
    const { matchCalls } = handlers();
    await open();
    const palette = await screen.findByRole('navigation', { name: '변수 목록' });
    expect(
      within(palette)
        .getAllByRole('heading', { level: 3 })
        .map((h) => h.textContent),
    ).toEqual(['독립변수', '매개변수', '조절변수', '종속변수', '통제변수(공변량)']);
    for (const v of ['신뢰성 (xab)', '몰입 (med1)', '성과 (yv)', '경력 (ctl)'])
      fireEvent.click(placeButton(v));
    expect(screen.queryByRole('button', { name: '신뢰성 (xab) 캔버스에 놓기' })).toBeNull();
    // 공변량은 캔버스가 아니라 칩 목록
    const covs = screen.getByRole('region', { name: '공변량' });
    expect(within(covs).getByText('경력')).toBeTruthy();
    const pathForm = screen.getByRole('form', { name: '경로 추가' });
    const add = (s: string, t: string) => {
      fireEvent.change(within(pathForm).getByLabelText('출발'), { target: { value: s } });
      fireEvent.change(within(pathForm).getByLabelText('도착'), { target: { value: t } });
      fireEvent.click(within(pathForm).getByRole('button', { name: '경로 추가' }));
    };
    add('xab', 'med1');
    add('med1', 'yv');
    add('xab', 'yv');
    const panel = screen.getByRole('region', { name: '모형 판정' });
    await within(panel).findByText('PROCESS 모형 4', {}, { timeout: 3000 });
    // 디바운스: 마지막 그래프만 (중간 그래프는 보내지 않거나 일부만)
    const last = matchCalls[matchCalls.length - 1]!;
    expect(graphKey(normalizeGraph(last))).toBe(graphKey(normalizeGraph(bodyGraph(fx67.putModelM4))));
    expect(matchCalls.length).toBeLessThan(8);
  });

  it('템플릿 선택: 네 묶음 카드 24개 + 빈 캔버스, 검증 표시와 썸네일 → 변수 채우기 → 그래프 → 저장', async () => {
    const { putCalls } = handlers();
    await open();
    fireEvent.click(await screen.findByRole('button', { name: '템플릿 선택' }));
    const dialog = await screen.findByRole('dialog', { name: '템플릿 선택' });
    await within(dialog).findByRole('region', { name: '매개' });
    for (const g of ['매개', '조절', '조절된 매개', '회귀 기반', '빈 캔버스']) {
      expect(within(dialog).getByRole('region', { name: g })).toBeTruthy();
    }
    const cards = within(dialog).getAllByRole('article');
    expect(cards).toHaveLength(24);
    // 카드마다 구조 그림(같은 캔버스 그리기)과 검증 표시
    expect(within(dialog).getAllByRole('img', { name: /구조 그림$/ })).toHaveLength(24);
    const m4 = within(dialog).getByRole('article', { name: 'Model 4 단순매개' });
    expect(within(m4).getByText('검증됨')).toBeTruthy();
    const par = within(dialog).getByRole('article', { name: 'Model 4 병렬 다중매개' });
    expect(within(par).getByText('미검증')).toBeTruthy();
    expect(within(par).getByText(/contrast=1/)).toBeTruthy();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Model 7 전반부(집단 W) 고르기' }));
    // 자리마다 맞는 종류의 변수만
    const xSlot = within(dialog).getByRole('group', { name: 'X (독립변수 X)' });
    expect(
      within(xSlot)
        .getAllByRole('checkbox')
        .map((c) => c.parentElement!.textContent),
    ).toEqual(['신뢰성 (xab)', '전문성 (xc)']);
    const wSlot = within(dialog).getByRole('group', { name: 'W (조절변수 W)' });
    expect(
      within(wSlot)
        .getAllByRole('radio')
        .map((c) => c.parentElement!.textContent),
    ).toEqual(['지지 (wv)']);
    // 빈 자리가 있으면 만들지 않는다
    fireEvent.click(within(dialog).getByRole('button', { name: '그래프 만들기' }));
    expect(within(dialog).getByRole('alert').textContent).toContain('X 자리에 변수를 고르세요.');
    fireEvent.click(within(xSlot).getByLabelText('신뢰성 (xab)'));
    fireEvent.click(
      within(within(dialog).getByRole('group', { name: 'M1 (매개변수 M)' })).getByLabelText('몰입 (med1)'),
    );
    fireEvent.click(within(wSlot).getByLabelText('지지 (wv)'));
    fireEvent.click(
      within(within(dialog).getByRole('group', { name: 'Y (종속변수 Y)' })).getByLabelText('성과 (yv)'),
    );
    fireEvent.click(within(dialog).getByRole('button', { name: '그래프 만들기' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    const panel = screen.getByRole('region', { name: '모형 판정' });
    await within(panel).findByText('PROCESS 모형 7', {}, { timeout: 3000 });
    // 양식 목록에도 같은 모형
    expect(
      within(screen.getByRole('region', { name: '조절' })).getByText('지지 → (신뢰성 → 몰입)'),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '연구모형 저장' }));
    await screen.findByText('연구모형을 저장했습니다 (5번째 버전).');
    expect(graphKey(normalizeGraph(putCalls[0]!))).toBe(graphKey(normalizeGraph(bodyGraph(fx67.putModelM7))));
    expect(screen.getByText('저장된 연구모형: 5번째 버전')).toBeTruthy();
    // 되돌리기: 템플릿 전(빈 캔버스)으로
    fireEvent.click(screen.getByRole('button', { name: '되돌리기' }));
    expect(screen.getByText(/캔버스가 비어 있습니다/)).toBeTruthy();
    expect(screen.getByText('저장하지 않은 변경이 있습니다.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '다시 하기' }));
    expect(screen.queryByText('저장하지 않은 변경이 있습니다.')).toBeNull();
    // 단축키 (입력 칸 밖에서 Ctrl+Z / Ctrl+Shift+Z)
    fireEvent.keyDown(document.body, { key: 'z', ctrlKey: true });
    expect(screen.getByText(/캔버스가 비어 있습니다/)).toBeTruthy();
    fireEvent.keyDown(document.body, { key: 'Z', ctrlKey: true, shiftKey: true });
    expect(screen.queryByText(/캔버스가 비어 있습니다/)).toBeNull();
  });

  it('열 변수(인구통계 gender, 서버가 정한 이분형)를 W 자리에 채워 모형 7 템플릿', async () => {
    handlers();
    server.use(
      http.get(`${API}/projects/:pid/docs/mapping`, () => HttpResponse.json(fx67.docMappingColumns.body)),
      http.post(`${API}/projects/:pid/model/match`, () => r(fx67.matchM7Column)),
    );
    await open();
    const palette = screen.getByRole('navigation', { name: '변수 목록' });
    const g = within(palette).getByText('성별 (gender)').closest('li')!;
    expect(g.textContent).toContain(ko.model.columnVariable(ko.mapping.moderatorKinds.dichotomous!));
    fireEvent.click(await screen.findByRole('button', { name: '템플릿 선택' }));
    const dialog = await screen.findByRole('dialog', { name: '템플릿 선택' });
    fireEvent.click(await within(dialog).findByRole('button', { name: 'Model 7 전반부(집단 W) 고르기' }));
    const wSlot = within(dialog).getByRole('group', { name: 'W (조절변수 W)' });
    expect(
      within(wSlot)
        .getAllByRole('radio')
        .map((c) => c.parentElement!.textContent),
    ).toEqual(['지지 (wv)', '성별 (gender)']);
    fireEvent.click(
      within(within(dialog).getByRole('group', { name: 'X (독립변수 X)' })).getByLabelText('신뢰성 (xab)'),
    );
    fireEvent.click(
      within(within(dialog).getByRole('group', { name: 'M1 (매개변수 M)' })).getByLabelText('몰입 (med1)'),
    );
    fireEvent.click(within(wSlot).getByLabelText('성별 (gender)'));
    fireEvent.click(
      within(within(dialog).getByRole('group', { name: 'Y (종속변수 Y)' })).getByLabelText('성과 (yv)'),
    );
    fireEvent.click(within(dialog).getByRole('button', { name: '그래프 만들기' }));
    const panel = screen.getByRole('region', { name: '모형 판정' });
    await within(panel).findByText('PROCESS 모형 7', {}, { timeout: 3000 });
  });

  it('저장된 연구모형을 불러오고, 서버가 저장을 거부하면 구조 오류를 요소 옆에 보인다', async () => {
    handlers({ model: fx67.putModelM4 });
    await open();
    await screen.findByText('저장된 연구모형: 1번째 버전');
    const pathsRegion = screen.getByRole('region', { name: '경로' });
    expect(within(pathsRegion).getAllByRole('listitem')).toHaveLength(3);
    // 고립 노드를 만든다: 몰입으로 가는 경로를 모두 지우고 저장 → 서버 422 invalid_model
    fireEvent.click(screen.getByRole('button', { name: '경로 신뢰성 → 몰입 지우기' }));
    fireEvent.click(screen.getByRole('button', { name: '경로 몰입 → 성과 지우기' }));
    fireEvent.click(screen.getByRole('button', { name: '연구모형 저장' }));
    await screen.findByText('서버가 연구모형을 저장하지 않았습니다. 아래 구조 오류를 고치세요.');
    expect(screen.getByText('연구모형 그래프 검사에서 오류가 났습니다.')).toBeTruthy();
    // 기록한 거부 응답은 몰입(med1) 고립 + 지지→성과 경로 오류: 몰입 노드 옆에 문장
    const nodesRegion = screen.getByRole('region', { name: '놓은 변수' });
    const med = within(nodesRegion).getByText('몰입').closest('li')!;
    expect(within(med).getByText('몰입: 연결된 경로가 없습니다.')).toBeTruthy();
  });

  it('매핑 문서가 없으면 안내', async () => {
    handlers();
    server.use(http.get(`${API}/projects/:pid/docs/mapping`, () => r(fx67.docModelMissing)));
    await open();
    expect(await screen.findByText(/변수 매핑 문서가 없습니다/)).toBeTruthy();
  });
});
