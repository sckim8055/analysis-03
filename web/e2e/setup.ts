import { File as NodeFile } from 'node:buffer';
import { getAccessMode } from '../src/api/access';
import { boot } from '../src/api/boot';
import { startSession } from '../src/api/session';
import { getSessionPhase, setTokenForTests } from '../src/api/token';
import { installFlowStubs } from '../src/pages/steps/model/testSupport';
import { installCookieFetch } from './cookies';

// jsdom 의 FormData·File 은 Node fetch 로 보낼 때 파일 이름을 잃는다 → Node 의 것을 쓴다.
const NodeFormData = (await new Response(new URLSearchParams('a=1')).formData())
  .constructor as typeof FormData;
Object.assign(globalThis, { FormData: NodeFormData, File: NodeFile });

// 접속 (T-43): 서버가 출력한 주소(ANALYSIS03_LAUNCH_URL)의 #launch= 를 브라우저처럼 주소 조각에 두고, 앱의 시작
// 흐름(startSession: 조각을 지우고 POST /session)을 그대로 돌린다. 개발 모드 서버라면 ANALYSIS03_TOKEN 도 된다.
// F9: 둘 다 없으면 로컬 접속 방식 서버로 보고 앱의 시작 흐름({"mode":"local"})으로 세션을 받는다.
const launchUrl = process.env.ANALYSIS03_LAUNCH_URL ?? '';
const devToken = process.env.ANALYSIS03_TOKEN ?? '';
if (process.env.ANALYSIS03_E2E_MODE === 'accounts') {
  // F10 계정 모드 서버 (ACCESS=accounts, MAIL_BACKEND=log, PUBLIC_ORIGIN=이 주소): 앱의 시작 흐름(boot)이 GET /auth/config
  // 로 계정 모드를 정한다. 세션은 쿠키 (jsdom 에 쿠키 저장이 없어 e2e/cookies.ts 가 브라우저처럼 붙임).
  installCookieFetch(window.location.origin);
  await boot();
  if (getAccessMode() !== 'accounts') throw new Error(`계정 모드 서버가 아님 (${getAccessMode()})`);
} else if (launchUrl) {
  const hash = launchUrl.slice(launchUrl.indexOf('#'));
  window.history.replaceState(null, '', `/${hash}`);
  await startSession();
  if (getSessionPhase() !== 'ready') throw new Error(`실행 코드 교환 실패 (${getSessionPhase()})`);
  if (window.location.hash !== '') throw new Error('주소 조각이 지워지지 않음');
} else if (devToken) {
  setTokenForTests(devToken);
} else {
  // F9 로컬 접속 방식 (ANALYSIS03_ACCESS=local 서버): 주소 조각도 토큰도 없이 앱의 시작 흐름이 {"mode":"local"} 을
  // 보낸다. 브라우저는 같은 출처의 POST 에 Origin 을 붙이지만 Node 의 fetch 는 붙이지 않으므로, 같은 출처 요청에만
  // 브라우저처럼 Origin 을 붙인다 (다른 머리글·본문은 그대로).
  const origin = window.location.origin;
  const nativeFetch = globalThis.fetch.bind(globalThis);
  globalThis.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(input instanceof Request ? input.url : String(input), origin);
    if (url.origin !== origin) return nativeFetch(input, init);
    const headers = new Headers(init?.headers);
    if (!headers.has('Origin')) headers.set('Origin', origin);
    return nativeFetch(input, { ...init, headers });
  };
  await startSession();
  if (getSessionPhase() !== 'ready') {
    throw new Error(
      `로컬 접속 실패 (${getSessionPhase()}) — ANALYSIS03_LAUNCH_URL (서버가 출력한 주소), 개발 모드의 ` +
        'ANALYSIS03_TOKEN, 또는 ANALYSIS03_ACCESS=local 서버가 필요함',
    );
  }
}

// jsdom 에 없는 브라우저 API (캔버스 라이브러리용)
installFlowStubs();
