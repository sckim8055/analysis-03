// F10: 계정 모드 끝점 (docs/accounts.md 의 표). 모든 호출은 src/api/client.ts 를 지난다 (계정 모드에서는 쿠키 +
// X-Requested-With). 비밀번호·코드·링크 토큰은 요청 본문에만 담고 저장하지 않는다.
import { requestJson } from './client';
import type {
  Accepted,
  AccountsConfig,
  AdminQuotaChange,
  AdminUserChange,
  AdminUsers,
  AuditList,
  DeletedAccount,
  InviteCreated,
  InviteList,
  Legal,
  LoggedOut,
  Me,
  Quotas,
  SiteSettings,
  SiteUsage,
  TokenPeek,
} from './types-accounts';

const p = encodeURIComponent;

/** 본인 확인 (재인증·계정 삭제): 비밀번호 또는 방금 받은 이메일 코드 */
export type Proof = { password: string } | { code: string };

/** T-52: 가입은 비밀번호를 받지 않는다 (확인 링크로 로그인한 뒤 만든다). T-53: 표시 이름·약관 동의도 받지 않는다
 * (확인 화면에서 — VerifyBody). */
export interface SignupBody {
  email: string;
  turnstile?: string;
  /** T-54 (N8): 초대 링크의 토큰 (#/signup?invite=…) */
  invite?: string;
}

/** T-53: 확인 화면에서 보내는 것 — 링크 토큰, 약관 동의(이때 기록), 표시 이름(주지 않으면 비움). */
export interface VerifyBody {
  token: string;
  accept_terms: true;
  terms_version: string;
  display_name?: string;
  /** T-54 (N9): 로그인하지 않았으면 이 링크를 받은 주소 전체 (서버가 비교) */
  email?: string;
  /** T-55 (F3a): 가입을 마치려면 비밀번호를 반드시 정한다 (코드만 쓰는 계정 없음) */
  password: string;
}

export const accountsApi = {
  /** 공개 설정. 계정 모드가 아니면 403 accounts_off (launch 서버는 토큰 없는 요청을 401). */
  config: () => requestJson<AccountsConfig>('GET', '/auth/config', { anonymous: true }),
  legal: () => requestJson<Legal>('GET', '/legal'),
  signup: (body: SignupBody) => requestJson<Accepted>('POST', '/auth/signup', { json: body }),
  /** T-53: 링크를 쓰지 않고 주인(가린 주소)만 본다 — 화면은 이것을 보여 주고 [확인] 을 눌러야 verify. */
  verifyPeek: (token: string) => requestJson<TokenPeek>('POST', '/auth/verify/peek', { json: { token } }),
  verify: (body: VerifyBody) => requestJson<Me>('POST', '/auth/verify', { json: body }),
  resetPeek: (token: string) =>
    requestJson<TokenPeek>('POST', '/auth/password/reset/peek', { json: { token } }),
  resendVerification: (email: string, turnstile?: string) =>
    requestJson<Accepted>('POST', '/auth/resend-verification', { json: { email, turnstile } }),
  login: (email: string, password: string, turnstile?: string) =>
    requestJson<Me>('POST', '/auth/login', { json: { email, password, turnstile } }),
  requestCode: (email: string, turnstile?: string) =>
    requestJson<Accepted>('POST', '/auth/code/request', { json: { email, turnstile } }),
  codeLogin: (email: string, code: string) =>
    requestJson<Me>('POST', '/auth/code/login', { json: { email, code } }),
  resetRequest: (email: string, turnstile?: string) =>
    requestJson<Accepted>('POST', '/auth/password/reset-request', { json: { email, turnstile } }),
  reset: (token: string, newPassword: string, email?: string) =>
    requestJson<Me>('POST', '/auth/password/reset', { json: { token, new_password: newPassword, email } }),
  me: () => requestJson<Me>('GET', '/auth/me'),
  updateMe: (displayName: string | null) =>
    requestJson<Me>('PATCH', '/auth/me', { json: { display_name: displayName } }),
  deleteMe: (proof: Proof) => requestJson<DeletedAccount>('DELETE', '/auth/me', { json: proof }),
  changePassword: (body: { current_password?: string; code?: string; new_password: string }) =>
    requestJson<Me>('POST', '/auth/password/change', { json: body }),
  reauth: (proof: Proof) => requestJson<Me>('POST', '/auth/reauth', { json: proof }),
  logout: () => requestJson<LoggedOut>('POST', '/auth/logout', { json: {} }),
  logoutAll: () => requestJson<LoggedOut>('POST', '/auth/logout-all', { json: {} }),

  adminUsers: () => requestJson<AdminUsers>('GET', '/admin/users'),
  adminDisable: (id: string) =>
    requestJson<AdminUserChange>('POST', `/admin/users/${p(id)}/disable`, { json: {} }),
  adminEnable: (id: string) =>
    requestJson<AdminUserChange>('POST', `/admin/users/${p(id)}/enable`, { json: {} }),
  adminQuotas: (id: string, overrides: Partial<Quotas>) =>
    requestJson<AdminQuotaChange>('PUT', `/admin/users/${p(id)}/quotas`, { json: { overrides } }),
  adminUsage: () => requestJson<SiteUsage>('GET', '/admin/usage'),
  adminSettings: () => requestJson<SiteSettings>('GET', '/admin/settings'),
  adminPutSettings: (signupOpen: boolean) =>
    requestJson<SiteSettings>('PUT', '/admin/settings', { json: { signup_open: signupOpen } }),
  adminInvites: () => requestJson<InviteList>('GET', '/admin/invites'),
  adminCreateInvite: (count: number, days: number, note?: string) =>
    requestJson<InviteCreated>('POST', '/admin/invites', { json: { count, days, note } }),
  adminRevokeInvite: (id: string) =>
    requestJson<{ revoked: boolean }>('POST', `/admin/invites/${p(id)}/revoke`, { json: {} }),
  adminAudit: (limit = 100) => requestJson<AuditList>('GET', '/admin/audit', { query: { limit } }),
};
