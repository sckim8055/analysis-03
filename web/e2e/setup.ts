import { File as NodeFile } from 'node:buffer';
import { setTokenForTests } from '../src/api/token';
import { installFlowStubs } from '../src/pages/steps/model/testSupport';

// jsdom 의 FormData·File 은 Node fetch 로 보낼 때 파일 이름을 잃는다 → Node 의 것을 쓴다.
const NodeFormData = (await new Response(new URLSearchParams('a=1')).formData())
  .constructor as typeof FormData;
Object.assign(globalThis, { FormData: NodeFormData, File: NodeFile });

const token = process.env.ANALYSIS03_TOKEN ?? '';
if (!token) throw new Error('ANALYSIS03_TOKEN 환경 변수가 필요함 (서버와 같은 토큰)');
setTokenForTests(token);

// jsdom 에 없는 브라우저 API (캔버스 라이브러리용)
installFlowStubs();
