// `npm run e2e:local`: 실제 로컬 서버(127.0.0.1)와 워커에 붙어 1 → 9단계를 한 흐름으로 화면에서 진행하는 연기 시험
// (CI 에서 돌리지 않음).
// 필요: 서버(개발 모드 아님)와 워커 실행 중, 셸에 ANALYSIS03_LAUNCH_URL (서버가 출력한 #launch= 주소; 한 번만 씀 —
// 돌릴 때마다 서버를 다시 시작). 개발 모드 서버라면 ANALYSIS03_TOKEN. F9: 로컬 접속 방식 서버
// (ANALYSIS03_ACCESS=local, python -m server --with-worker) 라면 둘 다 없이. 주소는 ANALYSIS03_API (기본 http://127.0.0.1:8765).
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

const base = process.env.ANALYSIS03_API || 'http://127.0.0.1:8765';

export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    environmentOptions: { jsdom: { url: `${base}/` } },
    // F10: 계정 모드 실행(ANALYSIS03_E2E_MODE=accounts)은 계정 모드 파일만, 아니면 지금의 흐름 파일만 (시험 준비가 파일마다
    // 돌아 일회용 실행 코드를 두 번 쓰지 않게).
    include:
      process.env.ANALYSIS03_E2E_MODE === 'accounts'
        ? ['e2e/accounts.e2e.test.tsx']
        : ['e2e/flow.e2e.test.tsx'],
    setupFiles: ['./e2e/setup.ts'],
    testTimeout: 600000,
    hookTimeout: 60000,
  },
});
