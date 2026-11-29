// 개수·파일 크기·진행률만 다루는 곳 (ESLint 의 수 형식화 금지 규칙에서 이 파일만 예외).
// 통계 값(평균, 상관, p 등)은 여기서도 다루지 않는다: 결과 표의 수는 언제나 서버 문자열이다.
// 여기서 세는 것은 셀 값이 몇 번 나오는지(빈도)와 결측 개수뿐이며, 셀 값 자체는 바꾸지 않고
// 서버가 준 그대로 돌려준다.
import type { Cell, RowRecord } from '../api/types';

/** 서버 기본 업로드 한도 (packages/server settings.DEFAULT_MAX_UPLOAD_BYTES 와 같은 값). */
export const MAX_UPLOAD_BYTES = 50 * 1024 * 1024;

const countFormat = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 0 });

/** 행 수·빈도 같은 정수 개수 표시 (천 단위 구분). */
export function formatCount(n: number): string {
  return countFormat.format(n);
}

const UNITS = ['B', 'KB', 'MB', 'GB'];

/** 파일 크기 표시 (1024 단위, 소수 한 자리). */
export function formatBytes(bytes: number): string {
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const text = unit === 0 ? String(value) : value.toFixed(1).replace(/\.0$/, '');
  return `${text} ${UNITS[unit]}`;
}

/** 진행률 % (정수). */
export function percent(done: number, total: number): number {
  if (total <= 0) return 0;
  return Math.round((done / total) * 100);
}

export interface Frequency {
  /** 서버가 준 셀 값 그대로 */
  value: Cell;
  count: number;
}

export interface ColumnProfile {
  column: string;
  /** 제외되지 않은 행 수 */
  n: number;
  missing: number;
  /** 결측이 아닌 값별 빈도 (처음 나온 순서) */
  frequencies: Frequency[];
  /** 숫자 셀 중 가장 작은·큰 값 (서버 셀 값 그대로; 숫자 셀이 없으면 null) */
  min: number | null;
  max: number | null;
  /** 문자열 셀이 있는지 */
  hasText: boolean;
}

function key(v: Cell): string {
  return typeof v === 'number' ? `n:${String(v)}` : `s:${String(v)}`;
}

/** 열 하나의 빈도·결측·최소·최대 (제외되지 않은 행만; 서버 점검과 같은 기준). */
export function profileColumn(column: string, index: number, rows: readonly RowRecord[]): ColumnProfile {
  const freq = new Map<string, Frequency>();
  let n = 0;
  let missing = 0;
  let min: number | null = null;
  let max: number | null = null;
  let hasText = false;
  for (const row of rows) {
    if (row.excluded !== null) continue;
    n += 1;
    const v = row.values[index] ?? null;
    if (v === null) {
      missing += 1;
      continue;
    }
    if (typeof v === 'number') {
      if (min === null || v < min) min = v;
      if (max === null || v > max) max = v;
    } else {
      hasText = true;
    }
    const k = key(v);
    const f = freq.get(k);
    if (f) f.count += 1;
    else freq.set(k, { value: v, count: 1 });
  }
  return { column, n, missing, frequencies: [...freq.values()], min, max, hasText };
}

/** 빈도표를 값 순서로 (숫자는 크기순, 그다음 문자열은 처음 나온 순서). */
export function sortedFrequencies(freqs: readonly Frequency[]): Frequency[] {
  const nums = freqs.filter((f) => typeof f.value === 'number');
  const texts = freqs.filter((f) => typeof f.value !== 'number');
  nums.sort((a, b) => (a.value as number) - (b.value as number));
  return [...nums, ...texts];
}
