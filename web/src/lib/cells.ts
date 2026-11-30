// 셀 값 표시와 사용자 입력 해석.
// - 표시: 서버가 준 셀 값을 그대로 글자로 바꾼다 (숫자는 JavaScript 의 왕복 가능한 최단 표기,
//   반올림·자릿수 조정 없음). 결측은 ko.common.missing.
// - 입력: dataprep 의 엄격한 숫자 문법([+-]?숫자[.숫자][e지수])만 숫자로 받는다.
//   통계 수를 다루는 곳이 아니라, 사용자가 입력한 셀 값·코드·척도 끝점을 JSON 값으로 바꾸는 곳이다.
import type { Cell } from '../api/types';
import { ko } from '../i18n/ko';

const NUMBER_RE = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;

export function displayCell(value: Cell | undefined): string {
  if (value === null || value === undefined) return ko.common.missing;
  return String(value);
}

/** 엄격한 숫자 문자열이면 number, 아니면 null. */
export function parseStrictNumber(text: string): number | null {
  const s = text.trim();
  if (!NUMBER_RE.test(s)) return null;
  const v = Number(s);
  return Number.isFinite(v) ? v : null;
}

export type CellKind = 'number' | 'text';

/** 입력 글자 → 셀 값. 숫자 종류인데 숫자가 아니면 undefined (잘못된 입력). */
export function parseCellInput(text: string, kind: CellKind): Cell | undefined {
  if (kind === 'number') {
    const v = parseStrictNumber(text);
    return v === null ? undefined : v;
  }
  return text.length === 0 ? undefined : text;
}

/** 열 값들의 기본 종류: 문자열 셀이 하나라도 있으면 글자, 아니면 숫자. */
export function columnKind(values: readonly Cell[]): CellKind {
  return values.some((v) => typeof v === 'string') ? 'text' : 'number';
}

/** 값 라벨의 키 (dataprep format_code 와 같은 규칙: 정수인 수는 정수 표기). */
export function codeKey(value: Cell): string {
  return value === null ? '' : String(value);
}

/** 1 이상의 정수 목록 ("3, 5,7") → 숫자 배열. 잘못되면 null. */
export function parseRowIds(text: string): number[] | null {
  const parts = text
    .split(',')
    .map((s) => s.trim())
    .filter((s) => s.length > 0);
  if (parts.length === 0) return null;
  const out: number[] = [];
  for (const part of parts) {
    if (!/^[1-9]\d{0,9}$/.test(part)) return null;
    const v = Number(part);
    if (!out.includes(v)) out.push(v);
  }
  return out;
}

/** 해시 앞 12자 (화면 표시용). */
export function shortHash(hash: string): string {
  return hash.slice(0, 12);
}

/** 서버가 준 값별 행(빈도·범주)을 값 순서로 (숫자는 크기순, 그다음 글자 값은 서버 순서). 값은 바꾸지 않는다. */
export function byValueOrder<T extends { value: Cell }>(rows: readonly T[]): T[] {
  const nums = rows.filter((r) => typeof r.value === 'number');
  const rest = rows.filter((r) => typeof r.value !== 'number');
  nums.sort((a, b) => (a.value as number) - (b.value as number));
  return [...nums, ...rest];
}
