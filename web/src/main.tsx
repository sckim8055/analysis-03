import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { initToken } from './api/token';
import { ko } from './i18n/ko';
import './styles/tokens.css';
import './styles/app.css';

// 토큰은 라우터가 주소를 읽기 전에 꺼내고 주소에서 지운다.
initToken();
document.title = ko.app.title;

const root = document.getElementById('root');
if (root) {
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
