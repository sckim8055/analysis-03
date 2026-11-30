// F7 순수 로직 시험: 캔버스 3원 조절(W×Z), 매핑 카드를 놓은 곳 → 변수 종류, 문항별 결과 줄(서버 셀 주소로 찾기),
// 측정 실행 묶음이 바뀐 요청의 앞 작업만 취소하는지.
import { act, renderHook, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../../api/client';
import type { AnalysisRequest, RenderedTable } from '../../../api/types-analysis';
import { fx2 } from '../../../test/fixtures-f2';
import { DROP_PREFIX, COL_DROP_PREFIX } from '../mapping/Board';
import { typeAtDroppable } from '../mapping/MappingStep';
import { fromDoc, POOL } from '../mapping/model';
import {
  alphaText,
  cellIndex,
  cumulativeText,
  itemCells,
  kmoLine,
  loadingCells,
  loadingTableOf,
} from '../measurement/merge';
import { useRunSet, type RunSpec } from '../measurement/useRunSet';
import { apply, initialHistory, modAnchorId, parseModAnchorId, type ModelState } from '../model/graphState';
import { mod, node, path } from '../model/testSupport';

function build(actions: Parameters<typeof apply>[1][]): ModelState {
  let s = initialHistory().present;
  for (const a of actions) s = apply(s, a);
  return s;
}

describe('6단계 캔버스: 조절 화살표에 두 번째 조절변수를 이으면 3원 조절', () => {
  const base = build([
    node('xab'),
    node('wv'),
    node('yv'),
    node('med1'),
    path('xab', 'yv'),
    mod('wv', 'xab', 'yv'),
  ]);
  const two = base.graph.moderations[0]!;

  it('W×Z 조절과 Z 의 2원 조절을 더한다 (API 그래프 모형: W, Z, W×Z)', () => {
    const s = apply(base, { type: 'addThreeWay', moderation: two, co_moderator: 'med1' });
    expect(s.graph.moderations).toEqual([
      { moderator: 'wv', source: 'xab', target: 'yv', co_moderator: null },
      { moderator: 'wv', source: 'xab', target: 'yv', co_moderator: 'med1' },
      { moderator: 'med1', source: 'xab', target: 'yv', co_moderator: null },
    ]);
    // 다시 이어도 바뀌지 않는다
    expect(apply(s, { type: 'addThreeWay', moderation: two, co_moderator: 'med1' })).toBe(s);
  });

  it('같은 변수·경로 양 끝·없는 변수는 받지 않는다', () => {
    for (const co of ['wv', 'xab', 'yv', 'nope'])
      expect(apply(base, { type: 'addThreeWay', moderation: two, co_moderator: co })).toBe(base);
  });

  it('놓는 점 id ↔ 조절', () => {
    const id = modAnchorId(two);
    expect(id.startsWith('ma:')).toBe(true);
    expect(parseModAnchorId(id, base.graph.moderations)).toEqual(two);
    expect(parseModAnchorId('a:x>y', base.graph.moderations)).toBeNull();
  });
});

describe('4단계: 카드를 놓은 곳 → 변수 종류', () => {
  const draft = fromDoc(fx2.mappingDoc.body.body);
  it('열이면 그 열, 하위요인 상자이면 그 상자가 든 변수의 종류, 풀·밖이면 없음', () => {
    expect(typeAtDroppable(draft, `${COL_DROP_PREFIX}control`)).toBe('control');
    const w = draft.vars.find((v) => v.name === 'W')!;
    expect(typeAtDroppable(draft, `${DROP_PREFIX}${w.subs[0]!.id}`)).toBe('moderator');
    expect(typeAtDroppable(draft, `${DROP_PREFIX}${POOL}`)).toBeNull();
    expect(typeAtDroppable(draft, null)).toBeNull();
  });
});

describe('5단계: 문항별 결과 줄은 서버 셀 주소로만 찾는다', () => {
  const efa = fx2.efaXTables.body.tables as RenderedTable[];
  const rel = fx2.relXaTables.body.tables as RenderedTable[];
  const idx = cellIndex(efa);
  const relIdx = cellIndex(rel);

  it('적재값 표 (서버 제안의 loading_table 우선), 문항 행', () => {
    const t = loadingTableOf(efa, fx2.efaXSuggest.body.loading_table)!;
    expect(t.title).toBe('회전된 성분 행렬');
    expect(loadingCells(t, 'xa1')!.map((c) => c.source)).toEqual([
      'rotated_component_matrix/xa1/1',
      'rotated_component_matrix/xa1/2',
      'rotated_component_matrix/xa1/3',
    ]);
    expect(loadingCells(t, 'nope')).toBeUndefined();
  });

  it('KMO·Bartlett·누적 분산·α 는 서버 글자 그대로', () => {
    const k = kmoLine(idx);
    expect(k.kmo).toBe(efa[0]!.rows[0]![1]!.text);
    expect(k.p).toBe(efa[0]!.rows[1]![4]!.text);
    expect(cumulativeText(efa)).toBe(idx.get('total_variance/3/extraction_cumulative_percent')!.text);
    expect(alphaText(relIdx)).toBe(rel[0]!.rows[0]![1]!.text);
    const c = itemCells(idx, relIdx, 'xa2');
    expect([c.communality?.source, c.citc?.source, c.alphaIfDeleted?.source]).toEqual([
      'communalities/xa2/extraction',
      'item_total/xa2/corrected_item_total_r',
      'item_total/xa2/alpha_if_deleted',
    ]);
    expect(itemCells(idx, undefined, 'xa2').alphaIfDeleted).toBeUndefined();
  });
});

describe('5단계: 바뀐 요청의 앞 작업만 취소하고 다시 넣는다', () => {
  it('요청이 바뀐 key 의 진행 중 작업은 취소, 같은 요청은 두기', async () => {
    let n = 0;
    vi.spyOn(api, 'submitAnalysis').mockImplementation(async () => {
      n += 1;
      return {
        run_id: `r${n}`,
        job_id: `j${n}`,
        status: 'pending',
        created: true,
        seed: null,
        seed_derived: false,
        measurement_version: null,
      } as unknown as Awaited<ReturnType<typeof api.submitAnalysis>>;
    });
    vi.spyOn(api, 'getJob').mockImplementation(
      async (_p, id) => ({ id, status: 'running', progress: 0, total: null }) as never,
    );
    const cancel = vi.spyOn(api, 'cancelJob').mockResolvedValue({} as never);
    const req = (items: string[]): AnalysisRequest => ({ type: 'factor', items, reverse: [], mineigen: 1 });
    const a: RunSpec[] = [
      { key: 'v1', id: 'efa-var1', request: req(['a', 'b', 'c']) },
      { key: 'v2', id: 'efa-var2', request: req(['d', 'e', 'f']) },
    ];
    const { result, rerender } = renderHook(({ specs }) => useRunSet('p', 's', specs, true, 0), {
      initialProps: { specs: a },
    });
    await waitFor(() => expect(result.current.states.v2?.jobId).toBe('j2'));
    const b: RunSpec[] = [a[0]!, { key: 'v2', id: 'efa-var2', request: req(['d', 'e']) }];
    await act(async () => rerender({ specs: b }));
    await waitFor(() => expect(cancel).toHaveBeenCalled());
    expect(cancel.mock.calls.map((c) => c[1])).toEqual(['j2']);
  });
});
