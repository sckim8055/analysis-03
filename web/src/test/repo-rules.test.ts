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
  it('토큰·실행 코드·로컬 경로가 없다', () => {
    const dir = new URL('src/test/fixtures/', WEB);
    for (const name of readdirSync(dir)) {
      const text = readFileSync(new URL(name, dir), 'utf8');
      expect(text).not.toMatch(/Bearer|#token=|#launch=|"token":|\/home\/|\/Users\/|[A-Z]:\\\\/);
      JSON.parse(text);
    }
  });

  it('F10: 계정 모드 응답에 링크 토큰·코드·쿠키가 없고, 이메일은 *@example.org 뿐이다', () => {
    const dir = new URL('src/test/fixtures/', WEB);
    let f10 = 0;
    for (const name of readdirSync(dir)) {
      const text = readFileSync(new URL(name, dir), 'utf8');
      expect(text, name).not.toMatch(/__Host-a03_session|set-cookie|token=|"code":\s*"\d{6}"|"turnstile":/i);
      for (const m of text.matchAll(/[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})/g)) {
        expect(m[1]!.toLowerCase(), `${name}: ${m[0]}`).toBe('example.org');
      }
      if (name.startsWith('f10_')) {
        f10 += 1;
        // 6자리 숫자 문자열(로그인 코드 꼴)이 값으로 들어 있지 않다
        expect(text, name).not.toMatch(/"\d{6}"/);
      }
    }
    expect(f10).toBeGreaterThan(50);
  });
});

describe('브라우저 저장소 (T-43 보안 검토)', () => {
  /** src 아래 시험이 아닌 파일 (상대 경로) */
  function sources(dir = new URL('src/', WEB), base = 'src/'): string[] {
    const out: string[] = [];
    for (const e of readdirSync(dir, { withFileTypes: true })) {
      if (e.isDirectory()) {
        if (e.name !== 'test' && e.name !== 'fixtures')
          out.push(...sources(new URL(`${e.name}/`, dir), `${base}${e.name}/`));
      } else if (/\.(ts|tsx)$/.test(e.name) && !/\.test\.tsx?$/.test(e.name) && e.name !== 'schema.d.ts') {
        out.push(base + e.name);
      }
    }
    return out;
  }

  it('sessionStorage 는 토큰(src/api/token.ts)만, localStorage 는 옛 항목 지우기(src/lib/workspace.ts)만 쓴다', () => {
    const uses: Record<string, string[]> = {};
    for (const f of sources()) {
      const text = readFileSync(new URL(f, WEB), 'utf8');
      for (const k of ['localStorage', 'sessionStorage', 'indexedDB', 'document.cookie']) {
        if (text.includes(k)) (uses[k] ??= []).push(f);
      }
    }
    expect(uses).toEqual({ sessionStorage: ['src/api/token.ts'], localStorage: ['src/lib/workspace.ts'] });
  });
});

describe('한도 (T-43)', () => {
  it('부트스트랩 최댓값은 API 계약(openapi.json PlanSettingsBody.boot.maximum)과 같다', async () => {
    const { BOOT_MAX_CONTRACT } = await import('../lib/limits');
    const spec = JSON.parse(readFileSync(new URL('../packages/server/openapi.json', WEB), 'utf8')) as {
      components: { schemas: Record<string, { properties: Record<string, { maximum?: number }> }> };
    };
    expect(spec.components.schemas.PlanSettingsBody!.properties.boot!.maximum).toBe(BOOT_MAX_CONTRACT);
  });
});
