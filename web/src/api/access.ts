// F10: 서버의 접속 방식 (화면 시작 때 GET /api/v1/auth/config 로 한 번 정한다; src/api/boot.ts).
// - legacy: launch·local 방식 서버 (지금까지의 흐름: 실행 코드·로컬 세션·Bearer 토큰 — src/api/token.ts, session.ts)
// - accounts: 계정 모드 서버. 세션은 HttpOnly 쿠키이고 화면은 토큰을 다루지 않는다. 모든 요청은
//   credentials: 'same-origin' + 머리글 X-Requested-With: a03 (src/api/client.ts), Authorization 머리글 없음.
// - booting: 정하는 중 (화면은 기다림 표시만; 요청을 보내지 않음) / boot_failed: 서버에 닿지 못함 (다시 시도).
// 기본값은 legacy (시험·boot 를 부르지 않는 경로는 지금과 같게 동작).
import type { AccountsConfig } from './types-accounts';

export type AccessMode = 'legacy' | 'booting' | 'accounts' | 'boot_failed';

let mode: AccessMode = 'legacy';
let config: AccountsConfig | null = null;
let bootError: unknown = null;
const listeners = new Set<() => void>();

function notify(): void {
  for (const l of listeners) l();
}

export function getAccessMode(): AccessMode {
  return mode;
}

export function isAccountsMode(): boolean {
  return mode === 'accounts';
}

export function subscribeAccess(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** 계정 모드 공개 설정 (GET /auth/config; 비밀 없음). 계정 모드가 아니면 null. */
export function getAccountsConfig(): AccountsConfig | null {
  return config;
}

/** boot_failed 의 이유 (ApiError 이면 그 문구; 429 면 재시도 시간) */
export function getBootError(): unknown {
  return bootError;
}

export function setAccessMode(
  next: AccessMode,
  cfg: AccountsConfig | null = null,
  error: unknown = null,
): void {
  mode = next;
  config = next === 'accounts' ? cfg : null;
  bootError = next === 'boot_failed' ? error : null;
  notify();
}

/** 시험용 */
export function setAccessModeForTests(next: AccessMode, cfg: AccountsConfig | null = null): void {
  setAccessMode(next, cfg);
}

// 계정 모드에서 서버가 401 login_required 로 답하면 (세션 만료·로그아웃·다른 기기에서 모두 로그아웃) 계정 화면이
// 로그인 화면으로 보낸다 (가려던 주소는 메모리에만 기억; src/pages/accounts/session.ts).
const loginRequiredListeners = new Set<() => void>();

export function onLoginRequired(listener: () => void): () => void {
  loginRequiredListeners.add(listener);
  return () => loginRequiredListeners.delete(listener);
}

export function notifyLoginRequired(): void {
  for (const l of loginRequiredListeners) l();
}
