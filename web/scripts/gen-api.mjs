// packages/server/openapi.json → src/api/schema.d.ts (openapi-typescript).
// `--check`: 파일을 쓰지 않고, 커밋된 schema.d.ts 가 지금 계약과 다르면 실패한다 (CI 단계).
import { readFile, writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import openapiTS, { astToString } from 'openapi-typescript';

const here = new URL('.', import.meta.url);
export const SPEC_URL = new URL('../../packages/server/openapi.json', here);
export const OUT_URL = new URL('../src/api/schema.d.ts', here);

const HEADER =
  '/**\n * 자동 생성 파일 — 직접 고치지 말 것.\n * 원본: packages/server/openapi.json (`npm run gen:api`).\n */\n\n';

export async function generate() {
  const spec = JSON.parse(await readFile(SPEC_URL, 'utf8'));
  const ast = await openapiTS(spec, { alphabetize: true });
  return HEADER + astToString(ast);
}

async function main() {
  const text = await generate();
  if (process.argv.includes('--check')) {
    let current = '';
    try {
      current = await readFile(OUT_URL, 'utf8');
    } catch {
      current = '';
    }
    if (current !== text) {
      console.error(
        'src/api/schema.d.ts 가 packages/server/openapi.json 과 다름: `npm run gen:api` 를 실행하세요.',
      );
      process.exit(1);
    }
    console.log('schema.d.ts 최신');
    return;
  }
  await writeFile(OUT_URL, text, 'utf8');
  console.log('schema.d.ts 생성');
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
  await main();
}
