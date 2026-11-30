import { fireEvent, render, screen, within } from '@testing-library/react';
import { useReducer } from 'react';
import { describe, expect, it } from 'vitest';
import { fx67 } from '../../../test/fixtures-model';
import {
  graphKey,
  historyReducer,
  initialHistory,
  normalizeGraph,
  toApiGraph,
  type History,
} from './graphState';
import { StructureForm } from './StructureForm';
import { bodyGraph } from './testSupport';
import type { MappedVariable, MappingDocBody } from '../../../api/types-model';

const variables = (fx67.docMapping.body.body as MappingDocBody).variables;

let latest: History | null = null;

function Harness({ vars = variables }: { vars?: MappedVariable[] }) {
  const [h, dispatch] = useReducer(historyReducer, undefined, () => initialHistory());
  latest = h;
  return <StructureForm graph={h.present.graph} variables={vars} dispatch={dispatch} />;
}

function form(name: string) {
  return screen.getByRole('form', { name });
}

function choose(scope: HTMLElement, label: string, optionText: string) {
  const select = within(scope).getByLabelText(label) as HTMLSelectElement;
  const opt = [...select.options].find(
    (o) => o.textContent === optionText || o.textContent?.startsWith(optionText),
  );
  if (!opt)
    throw new Error(
      `${label}: ${optionText} 없음 (${[...select.options].map((o) => o.textContent).join(', ')})`,
    );
  fireEvent.change(select, { target: { value: opt.value } });
}

function place(name: string, role?: string) {
  const f = form('변수 놓기');
  choose(f, '변수', name);
  if (role) choose(f, '역할', role);
  fireEvent.click(within(f).getByRole('button', { name: '놓기' }));
}

function addPath(s: string, t: string) {
  const f = form('경로 추가');
  choose(f, '출발', s);
  choose(f, '도착', t);
  fireEvent.click(within(f).getByRole('button', { name: '경로 추가' }));
}

function addMod(m: string, s: string, t: string, co?: string) {
  const f = form('조절 추가');
  choose(f, '조절변수', m);
  choose(f, '조절할 경로', `${s} → ${t}`);
  if (co) choose(f, '3원 상호작용 (두 번째 조절변수, 선택)', co);
  fireEvent.click(within(f).getByRole('button', { name: '조절 추가' }));
}

const MED = () => {
  addPath('신뢰성', '몰입');
  addPath('몰입', '성과');
  addPath('신뢰성', '성과');
};

const STEPS: Record<string, [() => void, { body: unknown }]> = {
  m4: [
    () => {
      ['신뢰성 (xab)', '몰입 (med1)', '성과 (yv)', '경력 (ctl)'].forEach((v) => place(v));
      MED();
    },
    fx67.putModelM4,
  ],
  m6: [
    () => {
      ['신뢰성 (xab)', '몰입 (med1)', '만족 (med2)', '성과 (yv)'].forEach((v) => place(v));
      MED();
      addPath('신뢰성', '만족');
      addPath('몰입', '만족');
      addPath('만족', '성과');
    },
    fx67.putModelM6,
  ],
  m7: [
    () => {
      ['신뢰성 (xab)', '몰입 (med1)', '지지 (wv)', '성과 (yv)'].forEach((v) => place(v));
      MED();
      addMod('지지', '신뢰성', '몰입');
    },
    fx67.putModelM7,
  ],
  m14: [
    () => {
      ['신뢰성 (xab)', '몰입 (med1)', '지지 (wv)', '성과 (yv)'].forEach((v) => place(v));
      MED();
      addMod('지지', '몰입', '성과');
    },
    fx67.putModelM14,
  ],
  m59: [
    () => {
      ['신뢰성 (xab)', '몰입 (med1)', '지지 (wv)', '성과 (yv)'].forEach((v) => place(v));
      MED();
      addMod('지지', '신뢰성', '몰입');
      addMod('지지', '몰입', '성과');
      addMod('지지', '신뢰성', '성과');
    },
    fx67.putModelM59,
  ],
};

describe('구조 편집 양식 (키보드로 같은 모형 만들기)', () => {
  it.each(Object.keys(STEPS))('%s: 양식만으로 만든 그래프 = 서버가 저장한 문서', (m) => {
    render(<Harness />);
    const [run, saved] = STEPS[m]!;
    run();
    expect(graphKey(toApiGraph(latest!.present))).toBe(graphKey(normalizeGraph(bodyGraph(saved))));
  });

  it('모든 입력이 키보드로 닿는 요소 (select·button), 지우기 단추로 지우기', () => {
    render(<Harness />);
    STEPS.m7![0]();
    for (const el of screen.getAllByRole('combobox')) expect(el.tabIndex).toBeGreaterThanOrEqual(0);
    const paths = screen.getByRole('region', { name: '경로' });
    expect(within(paths).getAllByRole('listitem')).toHaveLength(3);
    fireEvent.click(screen.getByRole('button', { name: '경로 신뢰성 → 몰입 지우기' }));
    // 경로를 지우면 그 경로의 조절도 지워진다
    expect(latest!.present.graph.moderations).toEqual([]);
    fireEvent.click(screen.getByRole('button', { name: '지지 지우기' }));
    expect(latest!.present.graph.nodes.map((n) => n.id)).toEqual(['xab', 'med1', 'yv']);
  });

  it('조절변수는 W/Z 를 고르고, 3원 상호작용(W×Z)을 만든다', () => {
    const vars: MappedVariable[] = [
      ...variables,
      { name: 'zv', label: '자율', type: 'moderator', sub_factors: [] },
    ];
    render(<Harness vars={vars} />);
    place('신뢰성 (xab)');
    place('성과 (yv)');
    place('지지 (wv)', '조절변수 W');
    place('자율 (zv)', '조절변수 Z');
    addPath('신뢰성', '성과');
    addMod('지지', '신뢰성', '성과');
    addMod('자율', '신뢰성', '성과');
    addMod('지지', '신뢰성', '성과', '자율');
    const g = latest!.present.graph;
    expect(g.nodes.find((n) => n.id === 'zv')?.role).toBe('Z');
    expect(g.moderations).toEqual([
      { moderator: 'wv', source: 'xab', target: 'yv', co_moderator: null },
      { moderator: 'zv', source: 'xab', target: 'yv', co_moderator: null },
      { moderator: 'wv', source: 'xab', target: 'yv', co_moderator: 'zv' },
    ]);
    expect(screen.getByText('지지 × 자율 → (신뢰성 → 성과)')).toBeTruthy();
    // 역할 바꾸기 (W ↔ Z)
    fireEvent.change(screen.getByLabelText('지지 역할'), { target: { value: 'Z' } });
    expect(latest!.present.graph.nodes.find((n) => n.id === 'wv')?.role).toBe('Z');
  });

  it('놓은 변수는 다시 고를 수 없고 기타 변수는 목록에 없다', () => {
    const vars: MappedVariable[] = [
      ...variables,
      { name: 'etc', label: null, type: 'other', sub_factors: [] },
    ];
    render(<Harness vars={vars} />);
    place('신뢰성 (xab)');
    const select = within(form('변수 놓기')).getByLabelText('변수') as HTMLSelectElement;
    const texts = [...select.options].map((o) => o.textContent ?? '');
    expect(texts.some((t) => t.startsWith('신뢰성'))).toBe(false);
    expect(texts.some((t) => t.startsWith('etc'))).toBe(false);
  });
});
