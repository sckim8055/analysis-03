// F10: 내 계정 — 표시 이름, 비밀번호 바꾸기(코드 전용 계정은 코드 먼저), 모든 기기에서 로그아웃, 사용량과 한도(서버 수),
// 계정 삭제(이메일 입력 + 본인 확인; 모든 프로젝트를 되살릴 수 없게 지움).
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { getAccountsConfig } from '../../api/access';
import { accountsApi, type Proof } from '../../api/accounts';
import type { Me } from '../../api/types-accounts';
import { Button } from '../../components/Button';
import { ErrorNotice } from '../../components/ErrorNotice';
import { Field } from '../../components/Field';
import { useToast } from '../../components/Toast';
import { ko } from '../../i18n/ko';
import { formatBytes, formatCount } from '../../lib/counts';
import { ProofInput } from './Proof';
import { clearSigningOut, markSigningOut, ME_KEY, signedOut, useMe } from './session';
import { PasswordRules } from './ui';

function ProfileSection({ me }: { me: Me }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState(me.display_name ?? '');
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      qc.setQueryData(ME_KEY, await accountsApi.updateMe(name.trim() === '' ? null : name.trim()));
      toast.show(ko.accounts.account.nameSaved, 'ok');
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="account-section" aria-labelledby="acc-profile">
      <h2 id="acc-profile">{ko.accounts.account.profile}</h2>
      <dl className="kv">
        <dt>{ko.accounts.fields.email}</dt>
        <dd>{me.email}</dd>
        <dt>{ko.accounts.account.role}</dt>
        <dd>{ko.accounts.account.roles[me.role] ?? me.role}</dd>
        <dt>{ko.accounts.account.createdAt}</dt>
        <dd>{me.created_at}</dd>
        <dt>{ko.accounts.account.lastLoginAt}</dt>
        <dd>{me.last_login_at ?? ko.accounts.account.noName}</dd>
      </dl>
      <form className="inline-form" onSubmit={save}>
        <Field label={ko.accounts.fields.displayName}>
          {(c) => <input {...c} maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />}
        </Field>
        <Button type="submit" busy={busy}>
          {ko.accounts.account.saveName}
        </Button>
      </form>
      <ErrorNotice error={error} />
    </section>
  );
}

function PasswordSection({ me }: { me: Me }) {
  const qc = useQueryClient();
  const toast = useToast();
  const cfg = getAccountsConfig();
  const [current, setCurrent] = useState<Proof | null>(null);
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [formKey, setFormKey] = useState(0);
  const mismatch = confirm !== '' && confirm !== next;

  // T-52: 확인 링크로 로그인한 뒤 15분 안(서버가 알려 줌)에는 메일 코드 없이 첫 비밀번호를 만든다
  const first = !me.has_password && me.first_password_allowed === true;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if ((current === null && !first) || mismatch || next === '') return;
    setBusy(true);
    setError(null);
    try {
      const body =
        current === null
          ? { new_password: next }
          : 'password' in current
            ? { current_password: current.password, new_password: next }
            : { code: current.code, new_password: next };
      qc.setQueryData(ME_KEY, await accountsApi.changePassword(body));
      toast.show(ko.accounts.account.passwordChanged, 'ok');
      setNext('');
      setConfirm('');
      setCurrent(null);
      setFormKey((k) => k + 1);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="account-section" aria-labelledby="acc-password">
      <h2 id="acc-password">
        {me.has_password ? ko.accounts.account.passwordTitle : ko.accounts.account.passwordCreateTitle}
      </h2>
      {!me.has_password ? (
        <p className="muted">{first ? ko.accounts.account.firstPassword : ko.accounts.account.codeOnly}</p>
      ) : null}
      <form onSubmit={submit} className="auth-form">
        {first ? null : (
          <ProofInput
            key={formKey}
            email={me.email}
            allowPassword={me.has_password}
            allowCode={!me.has_password}
            onChange={setCurrent}
          />
        )}
        <Field label={ko.accounts.fields.newPassword}>
          {(c) => (
            <input
              {...c}
              type="password"
              autoComplete="new-password"
              maxLength={cfg?.password_max_length}
              value={next}
              onChange={(e) => setNext(e.target.value)}
            />
          )}
        </Field>
        <PasswordRules />
        <Field
          label={ko.accounts.fields.confirmPassword}
          error={mismatch ? ko.accounts.passwordMismatch : undefined}
        >
          {(c) => (
            <input
              {...c}
              type="password"
              autoComplete="new-password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
            />
          )}
        </Field>
        <ErrorNotice error={error} />
        <Button
          type="submit"
          variant="primary"
          busy={busy}
          disabled={(current === null && !first) || next === '' || confirm !== next}
        >
          {ko.accounts.account.changePassword}
        </Button>
      </form>
    </section>
  );
}

function UsageSection({ me }: { me: Me }) {
  const { usage, quotas } = me;
  const rows: [string, string, string][] = [
    ['projects', formatCount(usage.projects), formatCount(quotas.projects)],
    ['stored_bytes', formatBytes(usage.stored_bytes), formatBytes(quotas.stored_bytes)],
    ['jobs_today', formatCount(usage.jobs_today), formatCount(quotas.jobs_per_day)],
    ...(usage.jobs_queued === undefined
      ? []
      : [
          ['jobs_queued', formatCount(usage.jobs_queued), formatCount(quotas.jobs_active)] as [
            string,
            string,
            string,
          ],
        ]),
    ['jobs_running', formatCount(usage.jobs_running), formatCount(quotas.jobs_running)],
    ['exports_this_hour', formatCount(usage.exports_this_hour), formatCount(quotas.exports_per_hour)],
    ...(usage.written_bytes_today === undefined || me.daily_write_bytes === undefined
      ? []
      : [
          [
            'written_bytes_today',
            formatBytes(usage.written_bytes_today),
            formatBytes(me.daily_write_bytes),
          ] as [string, string, string],
        ]),
  ];
  return (
    <section className="account-section" aria-labelledby="acc-usage">
      <h2 id="acc-usage">{ko.accounts.account.usageTitle}</h2>
      <p className="muted">{ko.accounts.account.usageNote}</p>
      <div className="table-scroll">
        <table className="simple-table compact">
          <thead>
            <tr>
              <th scope="col">{ko.accounts.account.usageItem}</th>
              <th scope="col">{ko.accounts.account.usageUsed}</th>
              <th scope="col">{ko.accounts.account.usageLimit}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([k, used, limit]) => (
              <tr key={k}>
                <th scope="row">{ko.accounts.account.usageRows[k] ?? k}</th>
                <td className="num">{used}</td>
                <td className="num">{limit}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function SessionsSection() {
  const qc = useQueryClient();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  async function logoutAll() {
    setBusy(true);
    setError(null);
    markSigningOut(qc, 'logged_out');
    try {
      await accountsApi.logoutAll();
      signedOut(qc, 'logged_out'); // 로그인 화면으로 (RequireLogin)
    } catch (err) {
      clearSigningOut(qc);
      setError(err);
      setBusy(false);
    }
  }
  return (
    <section className="account-section" aria-labelledby="acc-sessions">
      <h2 id="acc-sessions">{ko.accounts.account.sessionsTitle}</h2>
      <p className="muted">{ko.accounts.account.logoutAllHint}</p>
      <Button onClick={() => void logoutAll()} busy={busy}>
        {ko.accounts.account.logoutAll}
      </Button>
      <ErrorNotice error={error} />
    </section>
  );
}

function DeleteSection({ me }: { me: Me }) {
  const qc = useQueryClient();
  const [typed, setTyped] = useState('');
  const [proof, setProof] = useState<Proof | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const matches = typed.trim() === me.email;

  async function remove() {
    if (!matches || proof === null) return;
    setBusy(true);
    setError(null);
    markSigningOut(qc, 'deleted');
    try {
      await accountsApi.deleteMe(proof);
      signedOut(qc, 'deleted'); // 로그인 화면으로 (RequireLogin)
    } catch (err) {
      clearSigningOut(qc);
      setError(err);
      setBusy(false);
    }
  }

  return (
    <section className="account-section danger-zone" aria-labelledby="acc-delete">
      <h2 id="acc-delete">{ko.accounts.account.deleteTitle}</h2>
      <p className="notice notice-danger">{ko.accounts.account.deleteWarning}</p>
      <p>{ko.accounts.account.deleteTypePrompt(me.email)}</p>
      <Field label={ko.accounts.account.deleteTypeLabel}>
        {(c) => <input {...c} autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)} />}
      </Field>
      <p className="muted">
        {me.has_password ? ko.accounts.account.deleteProofPassword : ko.accounts.account.deleteProofCode}
      </p>
      <ProofInput email={me.email} allowPassword={me.has_password} onChange={setProof} />
      <ErrorNotice error={error} />
      <Button
        variant="danger"
        disabled={!matches || proof === null}
        busy={busy}
        onClick={() => void remove()}
      >
        {ko.accounts.account.deleteButton}
      </Button>
    </section>
  );
}

export function AccountPage() {
  const me = useMe();
  if (!me.data) return <p className="muted page">{ko.common.loading}</p>;
  return (
    <main className="page account-page" id="main">
      <h1>{ko.accounts.account.title}</h1>
      <ProfileSection me={me.data} />
      <PasswordSection me={me.data} />
      <SessionsSection />
      <UsageSection me={me.data} />
      <DeleteSection me={me.data} />
    </main>
  );
}
