// F10: 계정 모드 응답 형식. openapi.json 의 /auth·/admin 응답은 형식이 없어(스키마 {}) docs/accounts.md 의 끝점 표대로
// 적는다 (보고서의 API 빈칸). 수는 서버 값 그대로 (화면이 계산하지 않음).

export interface AccountsConfig {
  signup_open: boolean;
  terms_version: string;
  turnstile_site_key: string | null;
  public_origin: string;
  password_min_length: number;
  password_max_length: number;
  /** T-54 (N5): 오늘 가입 확인 메일을 더 보낼 수 있는지 (사이트 전체 — 주소마다의 정보 아님) */
  signup_mail_available: boolean;
  /** T-54 (N8): open = 누구나 가입, invite = 초대 링크로만 */
  signup_mode: 'open' | 'invite';
  /** T-55 (F3b): 인증 메일(코드·재설정) 몫이 남았는지 — 알려진 기기(전에 로그인한 브라우저)·그 밖(익명) */
  auth_mail_available?: { known: boolean; anonymous: boolean };
}

/** T-54 (N8): 관리자 초대 링크 */
export interface InviteCreated {
  id: string;
  link: string;
  count: number;
  days: number;
}

export interface InviteItem {
  id: string;
  created_at: string;
  expires_at: string;
  max_uses: number;
  used: number;
  note: string | null;
  revoked: boolean;
}

export interface InviteList {
  invites: InviteItem[];
  signup_mode: 'open' | 'invite';
}

export interface Legal {
  version: string;
  terms: string;
  privacy: string;
}

/** T-53: 확인·재설정 링크 미리 보기 (토큰을 쓰지 않음). email_masked 예: "ab***@example.org" */
export interface TokenPeek {
  email_masked: string;
  terms_version: string;
  /** 지금 다른 계정으로 로그인되어 있음 — 이 링크를 쓰면 서버가 409 signed_in_as_other */
  signed_in_as_other: boolean;
}

export interface Accepted {
  status: 'accepted';
  message: string;
  /** T-56 (N2): 받는 주소 상한 때문에 보내지 않음 (없는 주소도 같은 수에서 같은 답 — 계정 유무를 알리지 않음) */
  mail_limited?: boolean;
}

/** 사용자 한도 (server.settings.Quotas). jobs_active = 대기(queued) 작업 수 한도 (F10). */
export interface Quotas {
  projects: number;
  upload_bytes: number;
  upload_cells: number;
  upload_rows: number;
  stored_bytes: number;
  jobs_active: number;
  jobs_running: number;
  jobs_per_day: number;
  /** T-52: 업로드 읽기 작업의 대기 수 한도 (분석 작업과 따로). 예전 서버에는 없음. */
  ingest_queued?: number;
  bootstrap: number;
  exports_per_hour: number;
}

export type QuotaName = keyof Quotas;

export const QUOTA_NAMES: readonly QuotaName[] = [
  'projects',
  'upload_bytes',
  'upload_cells',
  'upload_rows',
  'stored_bytes',
  'jobs_active',
  'jobs_running',
  'jobs_per_day',
  'ingest_queued',
  'bootstrap',
  'exports_per_hour',
];

export interface Usage {
  projects: number;
  stored_bytes: number;
  jobs_active: number;
  /** F10: 대기 작업 수 (jobs_active 한도와 비교). 예전 서버에는 없음. */
  jobs_queued?: number;
  jobs_running: number;
  jobs_today: number;
  exports_this_hour: number;
  /** T-56 (N4): 지난 24시간에 쓴 바이트 (업로드·스냅숏·변경 기록·문서; 지운 것도 셈). 예전 서버에는 없음. */
  written_bytes_today?: number;
}

export interface Me {
  id: string;
  email: string;
  display_name: string | null;
  role: 'user' | 'admin';
  status: string;
  has_password: boolean;
  access_mode: 'accounts';
  /** T-52: 이메일 확인 링크로 로그인한 세션이고 15분 안이며 비밀번호가 없음 → 메일 코드 없이 첫 비밀번호를 만들 수 있음 */
  first_password_allowed?: boolean;
  /** T-52: 확인한 지 24시간 안 (낮은 한도) */
  new_account?: boolean;
  terms_version: string | null;
  quotas: Quotas;
  usage: Usage;
  /** T-56 (N4): 하루 쓰기 예산 (저장 한도 × 3). 예전 서버에는 없음. */
  daily_write_bytes?: number;
  created_at: string;
  last_login_at: string | null;
}

export interface DeletedAccount {
  status: 'deleted';
  projects: number;
  keys_shredded: number;
}

export interface LoggedOut {
  status: 'logged_out';
  sessions?: number;
}

export interface AdminUser {
  id: string;
  email: string;
  display_name: string | null;
  status: 'pending_verification' | 'active' | 'disabled' | string;
  role: 'user' | 'admin';
  has_password: boolean;
  quota_overrides: Partial<Quotas>;
  created_at: string;
  verified_at: string | null;
  last_login_at: string | null;
  usage?: Usage;
}

export interface AdminUsers {
  users: AdminUser[];
}

export interface AdminUserChange {
  changed: boolean;
  user: AdminUser;
}

export interface AdminQuotaChange {
  user: AdminUser;
  quotas: Quotas;
}

export interface SiteUsage {
  site: {
    users_active: number;
    users_pending: number;
    users_disabled: number;
    projects: number;
    storage_bytes: number;
    jobs_last_24h: number;
    jobs_queued: number;
    jobs_running: number;
    mail_today: number;
    /** T-52: 용도별 오늘 메일 수와 보내기 대기열 길이 */
    mail_signup_today?: number;
    mail_auth_today?: number;
    mail_outbox?: number;
  };
  /** T-56 (N5): 사이트 저장 보호 상태 */
  storage?: { low: boolean; reason: string | null };
  /** T-56 (N5): 저장 바이트 상위 10 사용자 */
  top_users?: { user_id: string; email: string | null; projects: number; stored_bytes: number }[];
  limits: {
    max_users: number;
    max_pending?: number;
    site_storage_bytes: number;
    max_queue: number;
    mail_signup_day?: number;
    mail_auth_day?: number;
  };
  default_quotas: Quotas;
  new_account_quotas?: Partial<Quotas>;
}

export interface SiteSettings {
  signup_open: boolean;
}

export interface AuditEntry {
  id: string;
  at: string;
  action: string;
  detail: Record<string, unknown>;
  user_id: string | null;
}

export interface AuditList {
  entries: AuditEntry[];
}
