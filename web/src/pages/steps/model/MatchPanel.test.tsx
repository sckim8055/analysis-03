import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ApiError } from '../../../api/client';
import { ko } from '../../../i18n/ko';
import { fx67 } from '../../../test/fixtures-model';
import { describeError, edgeLabels, errorsByElement, hypothesisElements } from './describe';
import { moderationId, pathId } from './graphState';
import { MatchPanel, needsSplit } from './MatchPanel';
import { BUILD, build, mod, node, path } from './testSupport';
import type { Graph, MatchResponse } from '../../../api/types-model';

function panel(graph: Graph, data: MatchResponse | undefined, error: unknown = null) {
  render(<MatchPanel graph={graph} data={data} error={error} pending={false} />);
  return screen.getByRole('region', { name: '모형 판정' });
}

describe('모형 판정 패널 (기록한 판정 응답)', () => {
  it('대응: 모형 번호와 역할 지정, 공변량', () => {
    const p = panel(build(BUILD.m4).graph, fx67.matchM4.body);
    expect(within(p).getByText('PROCESS 모형 4')).toBeTruthy();
    expect(within(p).getByText('매개변수 1개')).toBeTruthy();
    const facts = p.querySelector('dl')!;
    expect([...facts.querySelectorAll('dt')].map((x) => x.textContent)).toEqual(['X', 'M1', 'Y']);
    expect([...facts.querySelectorAll('dd')].map((x) => x.textContent)).toEqual(['신뢰성', '몰입', '성과']);
    expect(within(p).getByText(/공변량/).textContent).toContain('ctl');
    expect(within(p).queryByText('가설별로 나눠 분석')).toBeNull();
  });

  it.each([
    ['m6', fx67.matchM6, '6'],
    ['m7', fx67.matchM7, '7'],
    ['m14', fx67.matchM14, '14'],
    ['m59', fx67.matchM59, '59'],
  ] as const)('대응 %s → PROCESS 모형 %s', (m, rec, n) => {
    const p = panel(build(BUILD[m]).graph, rec.body);
    expect(within(p).getByText(`PROCESS 모형 ${n}`)).toBeTruthy();
  });

  it('대응 없음: 가까운 후보와 그려야 할·지워야 할 간선을 쉬운 말로, 가설별 분석 안내', () => {
    const g = build([node('xab'), node('med1'), node('yv'), path('xab', 'med1'), path('med1', 'yv')]).graph;
    const p = panel(g, fx67.matchNoMatch.body);
    expect(within(p).getByText('그린 구조와 같은 PROCESS 모형이 없습니다')).toBeTruthy();
    const first = within(p).getByText('모형 4 (매개변수 1개)').closest('li')!;
    expect(within(first).getByText('신뢰성 → 성과 경로가 없습니다.')).toBeTruthy();
    const m5 = within(p).getByText('모형 5 (매개변수 1개)').closest('li')!;
    expect(within(m5).getByText('W 변수가 없습니다.')).toBeTruthy();
    expect(within(m5).getByText('W(새 노드) → (신뢰성 → 성과) 조절이 없습니다.')).toBeTruthy();
    expect(within(p).getByText('가설별로 나눠 분석')).toBeTruthy();
    expect(needsSplit(fx67.matchNoMatch.body)).toBe(true);
  });

  it('구조 오류: 오류마다 한국어 문장 (요소 이름 포함)', () => {
    const g = build([
      node('xab'),
      node('med1'),
      node('wv'),
      node('yv'),
      path('xab', 'yv'),
      path('wv', 'yv'),
    ]).graph;
    const p = panel(g, fx67.matchError.body);
    expect(within(p).getByText('구조 오류')).toBeTruthy();
    expect(
      within(p).getByText(
        '지지 → 성과: 조절변수(W·Z)에서 나가는 인과 경로입니다. 조절은 경로 가운데 점에 연결하세요.',
      ),
    ).toBeTruthy();
    expect(within(p).getByText('몰입: 연결된 경로가 없습니다.')).toBeTruthy();
    // 오류가 가리키는 요소 (캔버스·양식에서 그 요소 옆에 보임)
    const byEl = errorsByElement(fx67.matchError.body.match.errors, g);
    expect([...byEl.keys()].sort()).toEqual(['med1', pathId('wv', 'yv')].sort());
  });

  it('다중 X: 서버의 X 마다 나눈 판정 미리보기 + 가설별 분석 안내', () => {
    const g = build([
      node('xab'),
      node('xc'),
      node('med1'),
      node('yv'),
      path('xab', 'med1'),
      path('med1', 'yv'),
      path('xab', 'yv'),
      path('xc', 'med1'),
      path('xc', 'yv'),
    ]).graph;
    const p = panel(g, fx67.matchMultiX.body);
    expect(within(p).getByText('독립변수(X)가 여럿입니다: 신뢰성, 전문성 (X 마다 나눠 판정)')).toBeTruthy();
    const ex = within(p).getByRole('region', { name: '다중 X·Y 분리 미리보기' });
    const items = within(ex)
      .getAllByRole('listitem')
      .filter((li) => li.parentElement?.tagName === 'OL');
    expect(items).toHaveLength(2);
    expect(within(items[0]!).getByText('중심 변수: 신뢰성')).toBeTruthy();
    expect(within(items[0]!).getByText('나머지 X → 공변량: 전문성')).toBeTruthy();
    expect(within(items[0]!).getByText('PROCESS 모형 4')).toBeTruthy();
    expect(within(items[1]!).getByText('중심 변수: 전문성')).toBeTruthy();
    // 나눈 그래프가 모두 지원 모형이면 (서버 supported) 그대로 저장·분석된다
    expect(fx67.matchMultiX.body.supported).toBe(true);
    expect(within(p).getByText(ko.model.match.multiSupported)).toBeTruthy();
    expect(within(p).queryByText('가설별로 나눠 분석')).toBeNull();
  });

  it('Y 둘(매핑의 둘째 종속변수 yv2): Y 마다 나눈 그래프가 모두 모형 4 → 지원 (서버 supported)', () => {
    const g = build([
      node('xab'),
      node('med1'),
      node('yv'),
      node('yv2'),
      path('xab', 'med1'),
      path('med1', 'yv'),
      path('xab', 'yv'),
      path('med1', 'yv2'),
      path('xab', 'yv2'),
    ]).graph;
    const p = panel(g, fx67.matchTwoY.body);
    expect(within(p).getByText('종속변수(Y)가 여럿입니다: 성과, 충성')).toBeTruthy();
    const ex = within(p).getByRole('region', { name: '다중 X·Y 분리 미리보기' });
    const items = within(ex)
      .getAllByRole('listitem')
      .filter((li) => li.parentElement?.tagName === 'OL');
    expect(items).toHaveLength(2);
    for (const it of items) expect(within(it).getByText('PROCESS 모형 4')).toBeTruthy();
    expect(fx67.matchTwoY.body.expanded.map((e) => e.y)).toEqual(['yv', 'yv2']);
    expect(fx67.matchTwoY.body.supported).toBe(true);
    expect(within(p).getByText(ko.model.match.multiSupported)).toBeTruthy();
    expect(within(p).queryByText('가설별로 나눠 분석')).toBeNull();
  });

  it('회귀: 매개·조절 없이 X → Y', () => {
    const p = panel(build([node('xab'), node('yv'), path('xab', 'yv')]).graph, fx67.matchRegression.body);
    expect(within(p).getByText('위계적 회귀 (매개·조절 없음)')).toBeTruthy();
    expect(within(p).getByText(/예측변수/).textContent).toContain('xab');
  });

  it('서버 422 (형식 오류)는 오류 알림으로', () => {
    const body = fx67.matchMalformed.body.error;
    const p = panel(
      build([node('xab')]).graph,
      undefined,
      new ApiError(422, body.code, body.message, body.detail),
    );
    expect(within(p).getByRole('alert').textContent).toContain(body.code);
  });

  it('빈 캔버스: 판정을 부르지 않고 안내만', () => {
    const p = panel(build([]).graph, undefined);
    expect(within(p).getByText(/변수와 경로를 그리면/)).toBeTruthy();
  });
});

describe('가설 ↔ 캔버스 요소', () => {
  const list = fx67.hypothesesM7.body.hypotheses;
  const g = build(BUILD.m7).graph;

  it('직접·매개·조절·조절된 매개 가설이 가리키는 요소', () => {
    const byKind = (k: string) => list.items.find((i) => i.kind === k)!;
    expect(hypothesisElements(byKind('direct'), g)).toEqual(['xab', 'yv', pathId('xab', 'yv')]);
    expect(hypothesisElements(byKind('mediation'), g).sort()).toEqual(
      ['xab', 'med1', 'yv', pathId('xab', 'med1'), pathId('med1', 'yv')].sort(),
    );
    const wm = moderationId(g.moderations[0]!);
    expect(hypothesisElements(byKind('moderation'), g)).toContain(wm);
    expect(hypothesisElements(byKind('moderation'), g)).not.toContain(pathId('xab', 'med1'));
    expect(hypothesisElements(byKind('moderated_mediation'), g)).toContain(wm);
  });

  it('선 라벨은 가설 번호 (직접효과·조절)', () => {
    const labels = edgeLabels(list.items, g);
    expect(labels.get(pathId('xab', 'yv'))).toBe('H1');
    expect(labels.get(pathId('xab', 'med1'))).toBe('H2');
    expect(labels.get(pathId('med1', 'yv'))).toBe('H3');
    expect(labels.get(moderationId(g.moderations[0]!))).toBe('H5');
  });

  it('오류 문장: 순환, 매개변수 개수', () => {
    const g2 = build([node('xab'), node('med1'), mod('wv', 'xab', 'med1')]).graph;
    expect(describeError({ code: 'cycle', detail: { nodes: ['xab', 'med1', 'xab'] } }, g2)).toBe(
      '경로가 순환합니다: 신뢰성 → 몰입 → 신뢰성',
    );
    expect(describeError({ code: 'too_many_mediators', detail: { count: 5, max: 4 } }, g2)).toBe(
      '매개변수가 너무 많습니다 (5 / 4).',
    );
    expect(describeError({ code: 'brand_new', detail: {} }, g2)).toBe('구조 오류 (코드: brand_new)');
  });
});
