// F10: 관리자 — 서버가 본인 확인을 요구하면(403 reauth_required) 재인증, 사용자 표(불러온 목록 안에서 이메일 찾기, 중지·다시
// 사용, 한도 재정의), 사이트 사용량, 가입 열기·닫기, 최근 보안 기록. 수는 서버 값 그대로.
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { accountsApi, type Proof } from '../../api/accounts';
import { ApiError } from '../../api/client';
import { QUOTA_NAMES, type AdminUser, type Me, type Quotas } from '../../api/types-accounts';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { ErrorNotice } from '../../components/ErrorNotice';
import { Field } from '../../components/Field';
import { useToast } from '../../components/Toast';
import { ko } from '../../i18n/ko';
import { formatBytes, formatCount } from '../../lib/counts';
import { ProofInput } from './Proof';
import { ME_KEY, useMe } from './session';

const A = ko.accounts.admin;
const K = {
  users: ['auth', 'admin', 'users'] as const,
  usage: ['auth', 'admin', 'usage'] as const,
  settings: ['auth', 'admin', 'settings'] as const,
  audit: ['auth', 'admin', 'audit'] as const,
  invites: ['auth', 'admin', 'invites'] as const,
};

function isReauth(err: unknown): boolean {
  return err instanceof ApiError && err.code === 'reauth_required';
}

/** 관리 동작이 15분이 지나 본인 확인을 요구하면 (403 reauth_required) 재인증 화면으로 돌아간다. */
function adminError(qc: ReturnType<typeof useQueryClient>, err: unknown, set: (e: unknown) => void): void {
  if (isReauth(err)) void qc.invalidateQueries({ queryKey: K.usage });
  set(err);
}

function Reauth({ me, onDone }: { me: Me; onDone: () => void }) {
  const qc = useQueryClient();
  const [proof, setProof] = useState<Proof | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (proof === null) return;
    setBusy(true);
    setError(null);
    try {
      qc.setQueryData(ME_KEY, await accountsApi.reauth(proof));
      onDone();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="account-section" aria-labelledby="admin-reauth">
      <h2 id="admin-reauth">{A.reauthTitle}</h2>
      <p>{A.reauthBody}</p>
      <form onSubmit={submit} className="auth-form">
        <ProofInput email={me.email} allowPassword={me.has_password} onChange={setProof} />
        <ErrorNotice error={error} />
        <Button type="submit" variant="primary" busy={busy} disabled={proof === null}>
          {A.reauthSubmit}
        </Button>
      </form>
    </section>
  );
}

/** T-54 (N8): 초대 링크 — 만들면 링크를 이번에만 보여 준다 (서버는 HMAC 만 저장). */
function InviteSection() {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: K.invites, queryFn: accountsApi.adminInvites, retry: false });
  const [count, setCount] = useState('30');
  const [days, setDays] = useState('14');
  const [note, setNote] = useState('');
  const [link, setLink] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const made = await accountsApi.adminCreateInvite(
        Number(count),
        Number(days),
        note.trim() === '' ? undefined : note.trim(),
      );
      setLink(made.link);
      await qc.invalidateQueries({ queryKey: K.invites });
    } catch (err) {
      adminError(qc, err, setError);
    } finally {
      setBusy(false);
    }
  }
  async function revoke(id: string) {
    setError(null);
    try {
      await accountsApi.adminRevokeInvite(id);
      await qc.invalidateQueries({ queryKey: K.invites });
    } catch (err) {
      adminError(qc, err, setError);
    }
  }
  return (
    <section className="account-section" aria-labelledby="admin-invite">
      <h2 id="admin-invite">{A.inviteTitle}</h2>
      <p className="muted">{A.inviteBody}</p>
      {list.data ? <p className="muted">{A.inviteMode(list.data.signup_mode)}</p> : null}
      <form onSubmit={create} className="auth-form">
        <Field label={A.inviteCount}>
          {(c) => (
            <input
              {...c}
              type="number"
              min={1}
              max={1000}
              required
              value={count}
              onChange={(e) => setCount(e.target.value)}
            />
          )}
        </Field>
        <Field label={A.inviteDays}>
          {(c) => (
            <input
              {...c}
              type="number"
              min={1}
              max={90}
              required
              value={days}
              onChange={(e) => setDays(e.target.value)}
            />
          )}
        </Field>
        <Field label={A.inviteNote}>
          {(c) => <input {...c} maxLength={100} value={note} onChange={(e) => setNote(e.target.value)} />}
        </Field>
        <Button type="submit" variant="primary" busy={busy}>
          {A.inviteCreate}
        </Button>
      </form>
      {link !== null ? (
        <div className="notice notice-ok" role="status">
          <p>{A.inviteCreated}</p>
          <code className="invite-link">{link}</code>
        </div>
      ) : null}
      <ErrorNotice error={error ?? list.error} />
      {list.data && list.data.invites.length > 0 ? (
        <>
          <h3>{A.inviteListHeading}</h3>
          <ul className="invite-list">
            {list.data.invites.map((inv) => (
              <li key={inv.id}>
                <span>{inv.note ?? inv.id}</span> ·{' '}
                <span>{A.inviteUsed(formatCount(inv.used), formatCount(inv.max_uses))}</span> ·{' '}
                <span>{inv.revoked ? A.inviteRevoked : A.inviteExpires(inv.expires_at)}</span>
                {!inv.revoked ? (
                  <>
                    {' '}
                    <Button variant="ghost" onClick={() => void revoke(inv.id)}>
                      {A.inviteRevoke}
                    </Button>
                  </>
                ) : null}
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </section>
  );
}

function SiteSection() {
  const usage = useQuery({ queryKey: K.usage, queryFn: accountsApi.adminUsage, retry: false });
  const settings = useQuery({ queryKey: K.settings, queryFn: accountsApi.adminSettings, retry: false });
  const qc = useQueryClient();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  async function toggle(open: boolean) {
    setBusy(true);
    setError(null);
    try {
      qc.setQueryData(K.settings, await accountsApi.adminPutSettings(open));
    } catch (err) {
      adminError(qc, err, setError);
    } finally {
      setBusy(false);
    }
  }
  const u = usage.data;
  const limitOf: Record<string, string> = u
    ? {
        users_active: formatCount(u.limits.max_users),
        ...(u.limits.max_pending === undefined ? {} : { users_pending: formatCount(u.limits.max_pending) }),
        storage_bytes: formatBytes(u.limits.site_storage_bytes),
        jobs_queued: A.queueAlert(formatCount(u.limits.max_queue)),
        ...(u.limits.mail_signup_day === undefined
          ? {}
          : { mail_signup_today: formatCount(u.limits.mail_signup_day) }),
        ...(u.limits.mail_auth_day === undefined
          ? {}
          : { mail_auth_today: formatCount(u.limits.mail_auth_day) }),
      }
    : {};
  return (
    <>
      <section className="account-section" aria-labelledby="admin-signup">
        <h2 id="admin-signup">{A.signupTitle}</h2>
        {settings.data ? (
          <>
            <label className="check">
              <input
                type="checkbox"
                role="switch"
                checked={settings.data.signup_open}
                disabled={busy}
                onChange={(e) => void toggle(e.target.checked)}
              />
              <span>{A.signupOpen}</span>
            </label>
            <p className="muted" role="status">
              {settings.data.signup_open ? A.signupOpenNow : A.signupClosedNow}
            </p>
          </>
        ) : null}
        <ErrorNotice error={error ?? settings.error} />
      </section>
      <InviteSection />
      <section className="account-section" aria-labelledby="admin-site">
        <h2 id="admin-site">{A.siteTitle}</h2>
        <ErrorNotice error={usage.error} />
        {u ? (
          <div className="table-scroll">
            <table className="simple-table compact">
              <thead>
                <tr>
                  <th scope="col">{A.siteItem}</th>
                  <th scope="col">{A.siteValue}</th>
                  <th scope="col">{A.siteLimit}</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(u.site).map(([k, v]) => (
                  <tr key={k}>
                    <th scope="row">{A.siteRows[k] ?? k}</th>
                    <td className="num">{k === 'storage_bytes' ? formatBytes(v) : formatCount(v)}</td>
                    <td className="num">{limitOf[k] ?? ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {u?.storage?.low ? (
          <p className="notice notice-danger" role="alert">
            {A.storageLow}
          </p>
        ) : null}
        {u?.top_users && u.top_users.length > 0 ? (
          <div className="table-scroll">
            <table className="simple-table compact">
              <caption>{A.topUsersTitle}</caption>
              <thead>
                <tr>
                  <th scope="col">{A.topUsersEmail}</th>
                  <th scope="col">{A.topUsersProjects}</th>
                  <th scope="col">{A.topUsersStored}</th>
                </tr>
              </thead>
              <tbody>
                {u.top_users.map((t) => (
                  <tr key={t.user_id}>
                    <th scope="row">{t.email ?? t.user_id}</th>
                    <td className="num">{formatCount(t.projects)}</td>
                    <td className="num">{formatBytes(t.stored_bytes)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>
    </>
  );
}

function QuotaDialog({
  user,
  defaults,
  onClose,
}: {
  user: AdminUser;
  defaults: Quotas | undefined;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      QUOTA_NAMES.map((n) => [
        n,
        user.quota_overrides[n] === undefined ? '' : String(user.quota_overrides[n]),
      ]),
    ),
  );
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const invalid = QUOTA_NAMES.filter((n) => values[n] !== '' && !/^\d{1,13}$/.test(values[n] ?? ''));

  async function save(e: FormEvent) {
    e.preventDefault();
    if (invalid.length > 0) return;
    const overrides: Partial<Quotas> = {};
    for (const n of QUOTA_NAMES) {
      const v = values[n] ?? '';
      if (v !== '') overrides[n] = Number(v);
    }
    setBusy(true);
    setError(null);
    try {
      await accountsApi.adminQuotas(user.id, overrides);
      await qc.invalidateQueries({ queryKey: K.users });
      toast.show(A.quotaSaved, 'ok');
      onClose();
    } catch (err) {
      adminError(qc, err, setError);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open title={A.quotaTitle(user.email)} onClose={onClose}>
      <form onSubmit={save}>
        <p className="muted">{A.quotaHint}</p>
        <div className="quota-grid">
          {QUOTA_NAMES.map((n) => (
            <Field
              key={n}
              label={A.quotaNames[n] ?? n}
              hint={
                defaults && defaults[n] !== undefined ? A.quotaDefault(formatCount(defaults[n])) : undefined
              }
              error={invalid.includes(n) ? A.quotaInvalid : undefined}
            >
              {(c) => (
                <input
                  {...c}
                  inputMode="numeric"
                  value={values[n] ?? ''}
                  onChange={(e) => setValues((s) => ({ ...s, [n]: e.target.value.trim() }))}
                />
              )}
            </Field>
          ))}
        </div>
        <ErrorNotice error={error} />
        <div className="dialog-actions">
          <Button onClick={onClose}>{ko.common.cancel}</Button>
          <Button type="submit" variant="primary" busy={busy} disabled={invalid.length > 0}>
            {ko.common.save}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function UsersSection({ defaults }: { defaults: Quotas | undefined }) {
  const users = useQuery({ queryKey: K.users, queryFn: accountsApi.adminUsers, retry: false });
  const qc = useQueryClient();
  const toast = useToast();
  const [filter, setFilter] = useState('');
  const [editing, setEditing] = useState<AdminUser | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function setStatus(u: AdminUser, enable: boolean) {
    setBusyId(u.id);
    setError(null);
    try {
      const res = enable ? await accountsApi.adminEnable(u.id) : await accountsApi.adminDisable(u.id);
      toast.show(res.changed ? (enable ? A.enabled : A.disabled) : A.unchanged, res.changed ? 'ok' : 'info');
      await qc.invalidateQueries({ queryKey: K.users });
    } catch (err) {
      adminError(qc, err, setError);
    } finally {
      setBusyId(null);
    }
  }

  const q = filter.trim().toLowerCase();
  const list = (users.data?.users ?? []).filter((u) => q === '' || u.email.toLowerCase().includes(q));
  return (
    <section className="account-section" aria-labelledby="admin-users">
      <h2 id="admin-users">{A.usersTitle}</h2>
      <Field label={A.filter} hint={A.filterHint}>
        {(c) => <input {...c} type="search" value={filter} onChange={(e) => setFilter(e.target.value)} />}
      </Field>
      <ErrorNotice error={error ?? users.error} />
      {users.data && list.length === 0 ? <p className="muted">{A.noUsers}</p> : null}
      {list.length > 0 ? (
        <div className="table-scroll">
          <table className="simple-table compact">
            <thead>
              <tr>
                <th scope="col">{A.cols.email}</th>
                <th scope="col">{A.cols.name}</th>
                <th scope="col">{A.cols.status}</th>
                <th scope="col">{A.cols.role}</th>
                <th scope="col">{A.cols.createdAt}</th>
                <th scope="col">{A.cols.lastLogin}</th>
                <th scope="col">{A.cols.projects}</th>
                <th scope="col">{A.cols.storage}</th>
                <th scope="col">{A.cols.actions}</th>
              </tr>
            </thead>
            <tbody>
              {list.map((u) => (
                <tr key={u.id}>
                  <td>{u.email}</td>
                  <td>{u.display_name ?? ''}</td>
                  <td>{A.statuses[u.status] ?? u.status}</td>
                  <td>{ko.accounts.account.roles[u.role] ?? u.role}</td>
                  <td>{u.created_at}</td>
                  <td>{u.last_login_at ?? ''}</td>
                  <td className="num">{u.usage ? formatCount(u.usage.projects) : ''}</td>
                  <td className="num">{u.usage ? formatBytes(u.usage.stored_bytes) : ''}</td>
                  <td className="row-actions">
                    {u.status === 'disabled' ? (
                      <Button busy={busyId === u.id} onClick={() => void setStatus(u, true)}>
                        {A.enable}
                      </Button>
                    ) : u.status === 'active' ? (
                      <Button
                        variant="danger"
                        busy={busyId === u.id}
                        onClick={() => void setStatus(u, false)}
                      >
                        {A.disable}
                      </Button>
                    ) : null}
                    <Button onClick={() => setEditing(u)}>{A.quotas}</Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {editing ? <QuotaDialog user={editing} defaults={defaults} onClose={() => setEditing(null)} /> : null}
    </section>
  );
}

function AuditSection() {
  const audit = useQuery({ queryKey: K.audit, queryFn: () => accountsApi.adminAudit(100), retry: false });
  const entries = audit.data?.entries ?? [];
  return (
    <section className="account-section" aria-labelledby="admin-audit">
      <h2 id="admin-audit">{A.auditTitle}</h2>
      <ErrorNotice error={audit.error} />
      {audit.data && entries.length === 0 ? <p className="muted">{A.noAudit}</p> : null}
      {entries.length > 0 ? (
        <div className="table-scroll">
          <table className="simple-table compact">
            <thead>
              <tr>
                <th scope="col">{A.auditCols.at}</th>
                <th scope="col">{A.auditCols.action}</th>
                <th scope="col">{A.auditCols.user}</th>
                <th scope="col">{A.auditCols.detail}</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((e) => (
                <tr key={e.id}>
                  <td>{e.at}</td>
                  <td>
                    <code>{e.action}</code>
                  </td>
                  <td>
                    <code>{e.user_id ?? ''}</code>
                  </td>
                  <td>
                    <code className="audit-detail">{JSON.stringify(e.detail)}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}

function AdminBody({ me }: { me: Me }) {
  const qc = useQueryClient();
  // 서버가 본인 확인을 요구하는지는 사용량 요청으로 안다 (403 reauth_required)
  const usage = useQuery({ queryKey: K.usage, queryFn: accountsApi.adminUsage, retry: false });
  if (usage.isLoading) return <p className="muted">{ko.common.loading}</p>;
  if (isReauth(usage.error)) {
    return (
      <Reauth
        me={me}
        onDone={() => {
          void qc.invalidateQueries({ queryKey: ['auth', 'admin'] });
        }}
      />
    );
  }
  if (usage.error) return <ErrorNotice error={usage.error} />;
  return (
    <>
      <SiteSection />
      <UsersSection defaults={usage.data?.default_quotas} />
      <AuditSection />
    </>
  );
}

export function AdminPage() {
  const me = useMe();
  if (!me.data) return <p className="muted page">{ko.common.loading}</p>;
  return (
    <main className="page account-page" id="main">
      <h1>{A.title}</h1>
      {me.data.role !== 'admin' ? (
        <p className="notice notice-warn" role="alert">
          {A.forbidden}
        </p>
      ) : (
        <AdminBody me={me.data} />
      )}
    </main>
  );
}
