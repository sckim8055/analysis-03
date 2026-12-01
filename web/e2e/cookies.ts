// F10 계정 모드 연기 시험: jsdom 의 fetch(Node)는 쿠키를 다루지 않으므로, 같은 출처 요청에만 브라우저처럼 세션 쿠키를
// 붙이고 Set-Cookie 를 받아 둔다 (사용자마다 따로: useJar). 브라우저처럼 상태를 바꾸는 요청에는 Origin 을 붙인다.
// 쿠키 값은 메모리에만 둔다.
const jars = new Map<string, Map<string, string>>();
let current = 'default';

export function useJar(name: string): void {
  current = name;
}

function jar(): Map<string, string> {
  let j = jars.get(current);
  if (!j) {
    j = new Map();
    jars.set(current, j);
  }
  return j;
}

export function installCookieFetch(origin: string): void {
  const nativeFetch = globalThis.fetch.bind(globalThis);
  globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(input instanceof Request ? input.url : String(input), origin);
    if (url.origin !== origin) return nativeFetch(input, init);
    const headers = new Headers(init?.headers);
    const cookies = [...jar()].map(([k, v]) => `${k}=${v}`).join('; ');
    if (cookies && init?.credentials !== 'omit') headers.set('Cookie', cookies);
    const method = (init?.method ?? 'GET').toUpperCase();
    if (method !== 'GET' && method !== 'HEAD' && !headers.has('Origin')) headers.set('Origin', origin);
    const res = await nativeFetch(input, { ...init, headers });
    for (const c of res.headers.getSetCookie()) {
      const m = /^([^=;]+)=([^;]*)/.exec(c);
      if (!m) continue;
      if (m[2] === '' || /max-age=0/i.test(c)) jar().delete(m[1]!);
      else jar().set(m[1]!, m[2]!);
    }
    return res;
  };
}
