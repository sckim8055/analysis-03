// F7: 서버 결과 표의 칸을 문항별 한 줄로 모은다 (적재값·공통성·항목-전체 상관·항목 삭제 시 α).
// 칸은 서버가 렌더링한 글자 그대로이고, 서버 셀 주소(source)로만 찾는다 — 계산·반올림·형식화 없음.
import type { RenderedCell, RenderedTable } from '../../../api/types-analysis';

/** 적재값 표의 셀 주소 앞부분 (우선순위 순; 서버 제안이 loading_table 을 주면 그것을 먼저) */
export const LOADING_TABLES = [
  'rotated_component_matrix',
  'rotated_factor_matrix',
  'pattern_matrix',
  'component_matrix',
  'factor_matrix',
];

export function cellIndex(tables: readonly RenderedTable[]): Map<string, RenderedCell> {
  const m = new Map<string, RenderedCell>();
  for (const t of tables) for (const row of t.rows) for (const c of row) if (c.source) m.set(c.source, c);
  return m;
}

function tableWith(tables: readonly RenderedTable[], prefix: string): RenderedTable | undefined {
  return tables.find((t) => t.rows.some((r) => r.some((c) => c.source?.startsWith(`${prefix}/`) === true)));
}

/** 적재값 표 (서버 제안의 loading_table 이 있으면 그 표). */
export function loadingTableOf(
  tables: readonly RenderedTable[],
  preferred?: string,
): RenderedTable | undefined {
  const order = preferred ? [preferred, ...LOADING_TABLES] : LOADING_TABLES;
  for (const name of order) {
    const t = tableWith(tables, name);
    if (t) return t;
  }
  return undefined;
}

/** 적재값 표에서 그 문항의 행 (첫 칸 = 문항 이름) 의 요인 칸들. */
export function loadingCells(table: RenderedTable | undefined, item: string): RenderedCell[] | undefined {
  const row = table?.rows.find((r) => r[0]?.text === item);
  return row?.slice(1);
}

export interface KmoLine {
  kmo?: string;
  chi?: string;
  df?: string;
  p?: string;
}

export function kmoLine(idx: ReadonlyMap<string, RenderedCell>): KmoLine {
  return {
    kmo: idx.get('kmo_bartlett/kmo/kmo')?.text,
    chi: idx.get('kmo_bartlett/bartlett/chi_square')?.text,
    df: idx.get('kmo_bartlett/bartlett/df')?.text,
    p: idx.get('kmo_bartlett/bartlett/p')?.text,
  };
}

/** 추출된 마지막 요인의 누적 분산 % (서버 글자; 설명된 총분산 표의 추출 누적 % 중 비어 있지 않은 마지막 칸). */
export function cumulativeText(tables: readonly RenderedTable[]): string | undefined {
  let last: string | undefined;
  for (const t of tables)
    for (const row of t.rows)
      for (const c of row)
        if (c.source?.endsWith('/extraction_cumulative_percent') && c.text !== '') last = c.text;
  return last;
}

export function alphaText(idx: ReadonlyMap<string, RenderedCell>): string | undefined {
  return idx.get('reliability/scale/alpha')?.text;
}

export interface ItemCells {
  communality?: RenderedCell;
  citc?: RenderedCell;
  alphaIfDeleted?: RenderedCell;
}

/** 공통성(추출)과 신뢰도의 항목 칸. relIdx 는 그 문항이 든 척도의 신뢰도 실행 칸. */
export function itemCells(
  efaIdx: ReadonlyMap<string, RenderedCell>,
  relIdx: ReadonlyMap<string, RenderedCell> | undefined,
  item: string,
): ItemCells {
  return {
    communality: efaIdx.get(`communalities/${item}/extraction`),
    citc: relIdx?.get(`item_total/${item}/corrected_item_total_r`),
    alphaIfDeleted: relIdx?.get(`item_total/${item}/alpha_if_deleted`),
  };
}
