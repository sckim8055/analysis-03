// F10: 계정 모드 응답 형식. openapi.json 의 /auth·/admin 응답은 형식이 없어(스키마 {}) docs/accounts.md 의 끝점 표대로
// 적는다 (보고서의 API 빈칸). 수는 서버 값 그대로 (화면이 계산하지 않음).

export interface AccountsConfig {
  signup_open: boolean;
  terms_version: string;
  turnstile_site_key: string | null;
  public_origin: string;
  password_min_length: number;
  password_max_length: number;
}

export interface Legal {
  version: string;
  terms: string;
  privacy: string;
}

export interface Accepted {
  status: 'accepted';
  message: string;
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
}

export interface Me {
  id: string;
  email: string;
  display_name: string | null;
  role: 'user' | 'admin';
  status: string;
  has_password: boolean;
  access_mode: 'accounts';
  terms_version: string | null;
  quotas: Quotas;
  usage: Usage;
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
  };
  limits: { max_users: number; site_storage_bytes: number; max_queue: number; mail_site_day: number };
  default_quotas: Quotas;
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
