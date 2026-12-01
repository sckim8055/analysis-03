/// <reference types="vitest/config" />
import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';

// 빌드한 index.html 에만 CSP 를 넣는다 (개발 서버는 HMR 때문에 인라인 스타일을 쓴다).
// F10: Turnstile 출처(challenges.cloudflare.com)는 여기서는 늘 허용하는 상한이고, 실제로 허용할지는 서버의 CSP 머리글이
// 정한다 (Turnstile 을 설정한 계정 모드에서만 — server.static; 브라우저는 두 정책을 모두 만족해야 실행한다).
const TURNSTILE = 'https://challenges.cloudflare.com';
const CSP = [
  "default-src 'self'",
  `script-src 'self' ${TURNSTILE}`,
  `frame-src ${TURNSTILE}`,
  "style-src 'self'",
  "img-src 'self' data: blob:",
  "connect-src 'self'",
  "font-src 'self'",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'none'",
].join('; ');

function cspMeta(): Plugin {
  return {
    name: 'analysis03-csp-meta',
    apply: 'build',
    transformIndexHtml(html) {
      return html.replace(
        '<meta charset="UTF-8" />',
        `<meta charset="UTF-8" />\n    <meta http-equiv="Content-Security-Policy" content="${CSP}" />`,
      );
    },
  };
}

const API_TARGET = 'http://127.0.0.1:8765';

export default defineConfig({
  plugins: [react(), cspMeta()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    // changeOrigin: Host 머리글을 127.0.0.1:8765 로 바꿔 서버의 Host 허용 목록을 통과한다.
    proxy: { '/api': { target: API_TARGET, changeOrigin: true } },
  },
  preview: {
    host: '127.0.0.1',
    port: 4173,
    strictPort: true,
    proxy: { '/api': { target: API_TARGET, changeOrigin: true } },
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
    assetsDir: 'assets',
    target: 'es2022',
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    restoreMocks: true,
    testTimeout: 20000,
  },
});
