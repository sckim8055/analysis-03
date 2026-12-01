// T-54 (N3): 화면의 요청 묶음은 한 탭에서 동시에 4개, 무거운 계산 경로는 1개씩 (서버의 사용자별 한도를 넘지 않게).
import { describe, expect, it } from 'vitest';
import { isHeavyRequest, limited, REQUEST_CONCURRENCY } from './limit';

describe('요청 한도', () => {
  it('무거운 경로 판단 (server/routeclass.py 와 같은 분류)', () => {
    expect(isHeavyRequest('GET', '/projects/p/snapshots/s/rows')).toBe(true);
    expect(isHeavyRequest('GET', '/projects/p/workspace')).toBe(true);
    expect(isHeavyRequest('PUT', '/projects/p/docs/mapping')).toBe(true);
    expect(isHeavyRequest('POST', '/projects/p/analyses')).toBe(true);
    expect(isHeavyRequest('GET', '/projects/p/uploads/u')).toBe(true);
    expect(isHeavyRequest('GET', '/projects/p/jobs/j')).toBe(false);
    expect(isHeavyRequest('GET', '/projects/p/docs/mapping')).toBe(false);
    expect(isHeavyRequest('POST', '/projects/p/uploads')).toBe(false);
    expect(isHeavyRequest('GET', '/projects/p/snapshots')).toBe(false);
    expect(isHeavyRequest('GET', '/projects')).toBe(false);
    expect(isHeavyRequest('GET', '/auth/me')).toBe(false);
  });

  it('무거운 요청은 하나씩, 전체는 4개까지 (먼저 온 것이 먼저)', async () => {
    let heavyNow = 0;
    let heavyPeak = 0;
    let allNow = 0;
    let allPeak = 0;
    const order: number[] = [];
    const job = (i: number, heavy: boolean) => async () => {
      allNow += 1;
      allPeak = Math.max(allPeak, allNow);
      if (heavy) heavyPeak = Math.max(heavyPeak, (heavyNow += 1));
      await new Promise((r) => setTimeout(r, 5));
      if (heavy) heavyNow -= 1;
      allNow -= 1;
      order.push(i);
      return i;
    };
    const calls = [
      ...Array.from({ length: 5 }, (_, i) => limited('GET', '/projects/p/snapshots/s/rows', job(i, true))),
      ...Array.from({ length: 8 }, (_, i) => limited('GET', '/projects/p/jobs/j', job(10 + i, false))),
    ];
    await Promise.all(calls);
    expect(heavyPeak).toBe(1);
    expect(allPeak).toBeLessThanOrEqual(REQUEST_CONCURRENCY);
    expect(order.filter((i) => i < 10)).toEqual([0, 1, 2, 3, 4]);
  });
});
