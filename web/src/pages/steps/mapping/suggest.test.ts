import { describe, expect, it } from 'vitest';
import { fx2 } from '../../../test/fixtures-f2';
import { fromServer, guessType } from './suggest';

describe('매핑 자동 제안 (서버 POST P/mapping/suggest)', () => {
  it('합성 자료 S1 문항 이름: 서버 제안 그대로 (xa·xb·xc·m·w·y), 종류는 이름 첫 글자로 미리 고름', () => {
    const server = fx2.mappingSuggest.body;
    const s = fromServer(server);
    expect(s.skipped).toEqual(server.unmatched);
    expect(s.variables.map((v) => v.name)).toEqual(server.variables.map((v) => v.name));
    expect(s.variables.map((v) => [v.name, v.type])).toEqual([
      ['xa', 'independent'],
      ['xb', 'independent'],
      ['xc', 'independent'],
      ['m', 'mediator'],
      ['w', 'moderator'],
      ['y', 'dependent'],
    ]);
    expect(s.variables[2]!.subs).toEqual([{ name: 'xc', items: ['xc1', 'xc2', 'xc3'] }]);
  });

  it('종류 짐작', () => {
    expect(guessType('cov')).toBe('control');
    expect(guessType('z')).toBe('moderator');
    expect(guessType('q')).toBe('other');
  });
});
