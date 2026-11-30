import { File as NodeFile } from 'node:buffer';
import { startSession } from '../src/api/session';
import { getSessionPhase, setTokenForTests } from '../src/api/token';
import { installFlowStubs } from '../src/pages/steps/model/testSupport';

// jsdom 의 FormData·File 은 Node fetch 로 보낼 때 파일 이름을 잃는다 → Node 의 것을 쓴다.
const NodeFormData = (await new Response(new URLSearchParams('a=1')).formData())
  .constructor as typeof FormData;
Object.assign(globalThis, { FormData: NodeFormData, File: NodeFile });

// 접속 (T-43): 서버가 출력한 주소(ANALYSIS03_LAUNCH_URL)의 #launch= 를 브라우저처럼 주소 조각에 두고, 앱의 시작
// 흐름(startSession: 조각을 지우고 POST /session)을 그대로 돌린다. 개발 모드 서버라면 ANALYSIS03_TOKEN 도 된다.
const launchUrl = process.env.ANALYSIS03_LAUNCH_URL ?? '';
const devToken = process.env.ANALYSIS03_TOKEN ?? '';
if (launchUrl) {
  const hash = launchUrl.slice(launchUrl.indexOf('#'));
  window.history.replaceState(null, '', `/${hash}`);
  await startSession();
  if (getSessionPhase() !== 'ready') throw new Error(`실행 코드 교환 실패 (${getSessionPhase()})`);
  if (window.location.hash !== '') throw new Error('주소 조각이 지워지지 않음');
} else if (devToken) {
  setTokenForTests(devToken);
} else {
  throw new Error('ANALYSIS03_LAUNCH_URL (서버가 출력한 주소) 또는 개발 모드의 ANALYSIS03_TOKEN 이 필요함');
}

// jsdom 에 없는 브라우저 API (캔버스 라이브러리용)
installFlowStubs();
