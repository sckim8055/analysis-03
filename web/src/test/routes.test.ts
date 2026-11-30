// msw 처리기 한 벌: 기록 세트끼리·세트 안에서 겹치는 경로가 없는지.
import { HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import { buildHandlers, patternsOverlap, route } from './routes';
import { handlers } from './server';

const ok = () => HttpResponse.json({});
const nf = () => HttpResponse.json({}, { status: 404 });

describe('시험용 msw 처리기 한 벌', () => {
  it('(방법, 경로)마다 처리기가 하나뿐이다', () => {
    const keys = handlers.map((h) => `${String(h.info.header)}`);
    expect(new Set(keys).size).toBe(keys.length);
  });

  it('같은 주소에 맞는 두 경로는 겹침', () => {
    expect(patternsOverlap(route.get('/p/:pid/docs/:kind', ok), route.get('/p/:pid/docs/mapping', ok))).toBe(
      true,
    );
    expect(patternsOverlap(route.get('/p/:pid/docs/:kind', ok), route.put('/p/:pid/docs/mapping', ok))).toBe(
      false,
    );
    expect(
      patternsOverlap(route.get('/p/:pid/runs/:rid', ok), route.get('/p/:pid/runs/:rid/tables', ok)),
    ).toBe(false);
  });

  it('겹치는 기록은 만들 때 거부한다', () => {
    const a = { name: 'a', projects: ['1'], routes: [route.get('/projects/:pid/docs/:kind', ok)] };
    const b = { name: 'b', projects: ['2'], routes: [route.get('/projects/:pid/docs/mapping', ok)] };
    expect(() => buildHandlers('http://x', [a, b], nf)).toThrow(/겹치는 경로/);
    const dup = { name: 'c', projects: ['3'], routes: [route.get('/meta', ok), route.get('/meta', ok)] };
    expect(() => buildHandlers('http://x', [dup], nf)).toThrow(/두 번/);
    const g1 = { name: 'd', projects: ['4'], routes: [route.get('/meta', ok)] };
    const g2 = { name: 'e', projects: ['5'], routes: [route.get('/meta', ok)] };
    expect(() => buildHandlers('http://x', [g1, g2], nf)).toThrow(/프로젝트 밖 경로/);
    const same = { name: 'f', projects: ['1'], routes: [] };
    expect(() => buildHandlers('http://x', [a, same], nf)).toThrow(/두 세트/);
  });
});
