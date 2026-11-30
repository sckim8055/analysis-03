// 측정 모형 문서의 추출 기준 (블록별 요인 수, T-41 extraction.blocks).
import { describe, expect, it } from 'vitest';
import type { MappingDoc } from '../../../api/types-analysis';
import { fx2 } from '../../../test/fixtures-f2';
import { effectiveBlocks, efaGroups, extractionDoc, settingsFromDoc, type Settings } from './model';

const mapping: MappingDoc = fx2.mappingDoc.body.body;
const base: Settings = {
  scope: 'type',
  chosen: [],
  rule: 'fixed',
  minEigen: 1,
  fixedK: {},
  thresholds: fx2.measurementDoc.body.body.thresholds,
  excluded: [],
};
const groups = efaGroups(mapping, base, (t) => t);

describe('측정 모형 추출 기준', () => {
  it('묶음 = 서버 블록 id (변수 종류)', () => {
    expect(groups.map((g) => g.blockId)).toEqual(
      Object.keys(fx2.measurementDoc.body.body.extraction.blocks ?? {}).sort(
        (a, b) => groups.findIndex((g) => g.blockId === a) - groups.findIndex((g) => g.blockId === b),
      ),
    );
  });

  it('요인 수 고정: 블록마다 자기 k, 기본 규칙은 가장 작은 k', () => {
    const ext = extractionDoc(groups, { ...base, fixedK: { independent: 2 } });
    expect(ext.rule).toBe('fixed');
    expect(ext.blocks?.independent).toEqual({ rule: 'fixed', n_factors: 2 });
    const ks = Object.values(ext.blocks ?? {}).map((b) => (b.rule === 'fixed' ? b.n_factors : 0));
    expect(ext.rule === 'fixed' ? ext.n_factors : 0).toBe(Math.min(...ks));
  });

  it('고유값 기준은 서버가 채운 블록 규칙과 같으면 "다름" 이 아니다; 불러오면 블록별 k 를 되살린다', () => {
    const stored = fx2.measurementDoc.body.body.extraction;
    const now = extractionDoc(groups, { ...base, rule: 'eigen' });
    expect(effectiveBlocks(now, groups)).toEqual(effectiveBlocks(stored, groups));
    const s = settingsFromDoc(
      {
        ...fx2.measurementDoc.body.body,
        extraction: { rule: 'fixed', n_factors: 1, blocks: { independent: { rule: 'fixed', n_factors: 3 } } },
      },
      base,
    );
    expect(s.fixedK.independent).toBe(3);
  });
});
