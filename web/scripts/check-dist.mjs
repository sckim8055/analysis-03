// 빌드 결과 검사: 소스맵이 없고, 자산 이름에 해시가 있고, 파일에 이 기계의 절대 경로가 없다.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const webDir = fileURLToPath(new URL('..', import.meta.url));
const dist = join(webDir, 'dist');
const repoRoot = join(webDir, '..');

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}

const files = walk(dist);
const problems = [];
let total = 0;
for (const f of files) {
  const rel = relative(dist, f);
  total += statSync(f).size;
  if (rel.endsWith('.map')) problems.push(`소스맵: ${rel}`);
  if (rel.startsWith('assets/') && !/-[A-Za-z0-9_-]{8,}\.(js|css)$/.test(rel) && /\.(js|css)$/.test(rel)) {
    problems.push(`해시 없는 자산: ${rel}`);
  }
  const text = readFileSync(f, 'latin1');
  if (text.includes(repoRoot) || text.includes(webDir)) problems.push(`절대 경로 포함: ${rel}`);
  if (/sourceMappingURL/.test(text)) problems.push(`sourceMappingURL: ${rel}`);
}
if (problems.length > 0) {
  console.error(problems.join('\n'));
  process.exit(1);
}
for (const f of files) console.log(`${relative(dist, f)}\t${statSync(f).size} B`);
console.log(`dist 검사 통과: 파일 ${files.length}개, 합계 ${total} B`);
