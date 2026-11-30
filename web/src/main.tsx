import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { startSession } from './api/session';
import { ko } from './i18n/ko';
import { purgeLegacyStorage } from './lib/workspace';
import './styles/tokens.css';
import './styles/app.css';

// 실행 코드·토큰은 라우터가 주소를 읽기 전에 꺼내고 주소에서 지운다 (코드 교환은 비동기; 화면은 그동안 기다림 표시).
void startSession();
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
