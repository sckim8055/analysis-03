import { File as NodeFile } from 'node:buffer';
import { cleanup } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, beforeEach } from 'vitest';
import { setTokenForTests } from '../api/token';
import { resetF2, resetJobPolls } from './handlers-f2';
import { resetF8 } from './handlers-f8';
import { server } from './server';

// jsdom 의 FormData·File 은 Node 의 fetch 가 multipart 로 보낼 때 파일 이름을 잃는다.
// 브라우저에서는 생기지 않는 시험 환경 문제이므로, 시험에서는 Node 의 FormData·File 을 쓴다.
const NodeFormData = (await new Response(new URLSearchParams('a=1')).formData())
  .constructor as typeof FormData;
Object.assign(globalThis, { FormData: NodeFormData, File: NodeFile });

export const TEST_TOKEN = 'test-token-0123456789abcdef0123456789abcdef';

beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));
beforeEach(() => {
  if (typeof window === 'undefined') return; // node 환경 시험 (repo-rules)
  window.localStorage.clear();
  window.sessionStorage.clear();
  setTokenForTests(TEST_TOKEN);
  if (!('createObjectURL' in URL)) {
    Object.assign(URL, { createObjectURL: () => 'blob:test', revokeObjectURL: () => undefined });
  }
});
afterEach(() => {
  if (typeof window !== 'undefined') cleanup();
  server.resetHandlers();
  resetF2();
  resetF8();
  resetJobPolls();
});
afterAll(() => server.close());
