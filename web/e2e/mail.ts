// F10 계정 모드 연기 시험: 서버 로그(MAIL_BACKEND=log)에 찍힌 개발용 메일에서 링크 토큰·코드를 읽는다.
// ANALYSIS03_SERVER_LOG = 서버의 stdout·stderr 를 받은 파일. 값은 메모리에만 둔다 (출력하지 않음).
import { readFileSync } from 'node:fs';

const LOG = process.env.ANALYSIS03_SERVER_LOG ?? '';
let offset = 0;

function text(): string {
  if (!LOG) throw new Error('ANALYSIS03_SERVER_LOG (서버 로그 파일) 이 필요함');
  return readFileSync(LOG, 'utf8');
}

/** 지금까지의 로그는 건너뛴다 (다음 메일만 읽게). */
export function markMail(): void {
  offset = text().length;
}

/** markMail 뒤 새로 찍힌 메일의 값: verify·reset 링크 토큰 또는 6자리 로그인 코드. */
export async function nextMail(kind: 'verify' | 'reset' | 'code'): Promise<string> {
  for (let i = 0; i < 200; i += 1) {
    const t = text().slice(offset);
    const m =
      kind === 'code'
        ? /로그인 코드[^\n]*\n(?:[^\n]*\n)*?\s*(\d{6})\s*\n/.exec(t)
        : new RegExp(`#/${kind}\\?token=([A-Za-z0-9_-]+)`).exec(t);
    if (m) {
      offset += m.index + m[0].length;
      return m[1]!;
    }
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error(`서버 로그에서 ${kind} 메일을 찾지 못함`);
}
