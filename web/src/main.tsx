import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { boot } from './api/boot';
import { ko } from './i18n/ko';
import { purgeLegacyStorage } from './lib/workspace';
import './styles/tokens.css';
import './styles/app.css';

// 실행 코드·토큰(과 F10 계정 모드의 메일 링크 토큰)은 라우터가 주소를 읽기 전에 꺼내고 주소에서 지운다.
// 서버의 접속 방식(GET /auth/config)을 정한 뒤 launch·local 이면 지금처럼 코드를 바꾸고, 계정 모드면 로그인 화면으로
// (src/api/boot.ts). 화면은 그동안 기다림 표시.
void boot();
// 예전 판이 브라우저 저장소에 남긴 작업 상태 항목(analysis03.ws.*)을 지운다 (src/lib/workspace.ts).
purgeLegacyStorage();
document.title = ko.app.title;

const root = document.getElementById('root');
if (root) {
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
