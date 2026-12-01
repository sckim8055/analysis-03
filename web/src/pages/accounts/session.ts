// F10: 계정 모드의 로그인 상태 (서버 GET /auth/me; 쿠키는 HttpOnly 라 화면은 볼 수 없다).
// - me 질의: 로그인했으면 Me, 아니면 null (401 은 오류가 아니라 "로그인 안 함").
// - 로그인 화면으로 보낼 때 가려던 주소는 이 모듈의 메모리에만 둔다 (저장소에 쓰지 않음).
import { useQuery, type QueryClient } from '@tanstack/react-query';
import { accountsApi } from '../../api/accounts';
import { ApiError } from '../../api/client';
import type { Me } from '../../api/types-accounts';

export const ME_KEY = ['auth', 'me'] as const;

let wasSignedIn = false;

/** 이 탭에서 한 번이라도 로그인 상태였는지 (로그인 화면의 "로그인이 끝났습니다" 안내용) */
export function everSignedIn(): boolean {
  return wasSignedIn;
}

export async function fetchMe(): Promise<Me | null> {
  try {
    const me = await accountsApi.me();
    wasSignedIn = true;
    return me;
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) return null;
    throw err;
  }
}

export function useMe() {
  return useQuery({ queryKey: ME_KEY, queryFn: fetchMe, staleTime: 30_000 });
}

let intended: string | null = null;

/** 로그인 뒤 돌아갈 주소 (로그인·가입·확인 화면 자체는 기억하지 않음). */
export function rememberIntended(path: string): void {
  if (/^\/(login|signup|forgot|verify|reset)(\/|$|\?)/.test(path)) return;
  intended = path;
}

/** 로그인 뒤 갈 주소 (읽기만; 로그인한 화면이 그려지면 clearIntended). */
export function peekIntended(): string {
  return intended ?? '/';
}

export function clearIntended(): void {
  intended = null;
}

const NOTICE_KEY = ['auth', 'notice'] as const;

/** 로그인됨: me 를 두고 다른 사용자의 캐시는 남기지 않는다. */
export function signedIn(qc: QueryClient, me: Me): void {
  wasSignedIn = true;
  qc.removeQueries({ queryKey: NOTICE_KEY });
  qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'auth' });
  qc.setQueryData(ME_KEY, me);
}

/** 로그인 화면에 보여 줄 안내 (navigate state) */
export type LoginNotice = 'expired' | 'deleted' | 'logged_out';

/**
 * 로그아웃·만료: 서버 상태 캐시를 모두 지우고 me 를 null 로 (RequireLogin 이 로그인 화면으로 보냄).
 * notice 를 주면 (스스로 로그아웃·계정 삭제) 그 안내를 보이고 가려던 주소는 기억하지 않는다.
 */
export function signedOut(qc: QueryClient, notice?: Exclude<LoginNotice, 'expired'>): void {
  if (notice !== undefined) qc.setQueryData(NOTICE_KEY, notice);
  // 진행 중인 질의(특히 GET /auth/me)를 먼저 멈춘다: 로그아웃 전에 보낸 me 의 늦은 200 응답이 null 을 덮지 않게
  void qc.cancelQueries();
  qc.setQueryData(ME_KEY, null);
  // 화면이 로그인 화면으로 바뀐 뒤에 지운다 (아직 그려진 화면이 지운 질의를 곧바로 다시 읽지 않게)
  window.setTimeout(() => qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'auth' }), 0);
}

/**
 * 스스로 로그아웃·계정 삭제를 보내기 직전에 안내를 먼저 둔다: 그 요청이 쿠키를 지운 사이에 다른 요청이 401 을 받아도
 * "로그인이 끝났습니다" 가 아니라 이 안내가 나오게. 요청이 실패하면 clearSigningOut.
 */
export function markSigningOut(qc: QueryClient, notice: Exclude<LoginNotice, 'expired'>): void {
  qc.setQueryData(NOTICE_KEY, notice);
}

export function clearSigningOut(qc: QueryClient): void {
  qc.removeQueries({ queryKey: NOTICE_KEY });
}

/** signedOut 이 남긴 안내 (없으면 undefined) */
export function signedOutNotice(qc: QueryClient): LoginNotice | undefined {
  return qc.getQueryData<LoginNotice>(NOTICE_KEY);
}

/** 시험용: 모듈 상태를 처음으로 */
export function resetAccountsSessionForTests(): void {
  intended = null;
  wasSignedIn = false;
}
