// @vitest-environment node
// 저장소 규칙 시험: ESLint 의 수 형식화 금지 규칙, 생성 타입 최신 여부, 고정 응답 위생.
import { readdirSync, readFileSync } from 'node:fs';
import { ESLint } from 'eslint';
import { describe, expect, it } from 'vitest';
// @ts-expect-error -- 빌드 도구 스크립트 (.mjs, 타입 없음)
import { generate } from '../../scripts/gen-api.mjs';

const WEB = new URL('../../', import.meta.url);

async function lint(code: string, file: string): Promise<string[]> {
  const eslint = new ESLint({ cwd: WEB.pathname });
  const [res] = await eslint.lintText(code, { filePath: new URL(file, WEB).pathname });
  return (res?.messages ?? []).map((m) => m.ruleId ?? m.message);
}

describe('ESLint 정확성·보안 규칙', () => {
  const banned = [
    'export const a = (x: number) => x.toFixed(2);',
    'export const a = (x: number) => x.toPrecision(3);',
    'export const a = (x: number) => Math.round(x);',
    "export const a = new Intl.NumberFormat('ko');",
    "export const a = parseFloat('1.5');",
    "export const a = Number.parseFloat('1.5');",
    "export const a = (x: number) => x.toLocaleString('ko');",
  ];

  it.each(banned)('src/ 에서 금지: %s', async (code) => {
    const rules = await lint(code, 'src/lib/somewhere.ts');
    expect(rules.some((r) => r === 'no-restricted-properties' || r === 'no-restricted-globals')).toBe(true);
  });

  it('src/lib/counts.ts 만 예외', async () => {
    for (const code of banned) expect(await lint(code, 'src/lib/counts.ts')).toEqual([]);
  });

  it('dangerouslySetInnerHTML·eval·하드코딩 문구 금지', async () => {
    const tsx = "export const A = () => <div dangerouslySetInnerHTML={{ __html: 'x' }} />;";
    expect(await lint(tsx, 'src/components/X.tsx')).toContain('no-restricted-syntax');
    expect(await lint("export const f = () => eval('1');", 'src/lib/x.ts')).toContain('no-eval');
    expect(await lint('export const A = () => <p>안녕하세요</p>;', 'src/pages/X.tsx')).toContain(
      'no-restricted-syntax',
    );
    expect(
      await lint("export const f = (e: HTMLElement) => { e.innerHTML = 'x'; };", 'src/lib/x.ts'),
    ).toContain('no-restricted-syntax');
  });
});

describe('API 계약', () => {
  it('src/api/schema.d.ts 가 packages/server/openapi.json 과 같다 (npm run gen:api)', async () => {
    const current = readFileSync(new URL('src/api/schema.d.ts', WEB), 'utf8');
    expect(current).toBe(await generate());
  });
});

describe('고정 응답 위생', () => {
  it('토큰·로컬 경로가 없다', () => {
    const dir = new URL('src/test/fixtures/', WEB);
    for (const name of readdirSync(dir)) {
      const text = readFileSync(new URL(name, dir), 'utf8');
      expect(text).not.toMatch(/Bearer|#token=|\/home\/|\/Users\/|[A-Z]:\\\\/);
      JSON.parse(text);
    }
  });
});
