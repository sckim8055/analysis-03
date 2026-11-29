// `npm run e2e:local`: 실제 로컬 서버(127.0.0.1)에 붙어 1~3단계를 화면으로 진행하는 연기 시험 (CI 에서 돌리지 않음).
// 필요: 서버 실행 중, 셸에 ANALYSIS03_TOKEN (서버와 같은 토큰). 주소는 ANALYSIS03_API (기본 http://127.0.0.1:8765).
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

const base = process.env.ANALYSIS03_API || 'http://127.0.0.1:8765';

export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    environmentOptions: { jsdom: { url: `${base}/` } },
    include: ['e2e/**/*.e2e.test.tsx'],
    setupFiles: ['./e2e/setup.ts'],
    testTimeout: 120000,
    hookTimeout: 60000,
  },
});
