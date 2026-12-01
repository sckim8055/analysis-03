// F10: 회원가입. 보낸 뒤에는 (있는 주소든 없는 주소든) 언제나 같은 "메일을 확인하세요" 화면 — 계정이 있는지 알리지 않는다.
// 약관 본문(GET /legal, 마크다운)은 글자 그대로 보여 준다 (HTML 로 해석하지 않음).
import { useQuery } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { getAccountsConfig } from '../../api/access';
import { accountsApi } from '../../api/accounts';
import { ApiError } from '../../api/client';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { ErrorNotice } from '../../components/ErrorNotice';
import { Field } from '../../components/Field';
import { ko } from '../../i18n/ko';
import { Turnstile } from './Turnstile';
import { AuthCard, PasswordRules } from './ui';

const LEGAL_KEY = ['auth', 'legal'] as const;
const CONFIG_KEY = ['auth', 'config'] as const;

function TermsDialog({ onClose }: { onClose: () => void }) {
  const legal = useQuery({ queryKey: LEGAL_KEY, queryFn: accountsApi.legal });
  return (
    <Dialog
      open
      title={ko.accounts.signup.termsTitle}
      onClose={onClose}
      footer={
        <Button variant="primary" onClick={onClose}>
          {ko.common.close}
        </Button>
      }
    >
      {legal.isLoading ? <p className="muted">{ko.accounts.signup.termsLoading}</p> : null}
      <ErrorNotice error={legal.error} />
      {legal.data ? (
        <div className="legal-text">
          <p className="muted">{ko.accounts.signup.termsVersion(legal.data.version)}</p>
          <h3>{ko.accounts.signup.termsHeading}</h3>
          <pre className="legal-body">{legal.data.terms}</pre>
          <h3>{ko.accounts.signup.privacyHeading}</h3>
          <pre className="legal-body">{legal.data.privacy}</pre>
        </div>
      ) : null}
    </Dialog>
  );
}

function CheckMail({ email }: { email: string }) {
  const siteKey = getAccountsConfig()?.turnstile_site_key ?? null;
  const [turnstile, setTurnstile] = useState<string | null>(null);
  const [resetKey, setResetKey] = useState(0);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<unknown>(null);
  async function resend() {
    setError(null);
    try {
      await accountsApi.resendVerification(email, turnstile ?? undefined);
      setDone(true);
    } catch (err) {
      setError(err);
    } finally {
      if (siteKey) {
        setTurnstile(null);
        setResetKey((k) => k + 1);
      }
    }
  }
  return (
    <AuthCard title={ko.accounts.signup.checkTitle}>
      <p>{ko.accounts.signup.checkBody}</p>
      {siteKey ? <Turnstile siteKey={siteKey} onToken={setTurnstile} resetKey={resetKey} /> : null}
      <ErrorNotice error={error} />
      {done ? (
        <p className="notice notice-ok" role="status">
          {ko.accounts.signup.resent}
        </p>
      ) : null}
      <div className="auth-links">
        <Button onClick={() => void resend()} disabled={siteKey !== null && turnstile === null}>
          {ko.accounts.signup.resend}
        </Button>
        <Link to="/login">{ko.accounts.signup.toLogin}</Link>
      </div>
    </AuthCard>
  );
}

export function SignupPage() {
  const boot = getAccountsConfig();
  // 가입 열림·약관 버전은 지금 값을 다시 읽는다 (관리자가 닫았거나 약관이 바뀌었을 수 있음)
  const config = useQuery({
    queryKey: CONFIG_KEY,
    queryFn: accountsApi.config,
    initialData: boot ?? undefined,
  });
  const cfg = config.data ?? boot;
  const siteKey = cfg?.turnstile_site_key ?? null;
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [agree, setAgree] = useState(false);
  const [showTerms, setShowTerms] = useState(false);
  const [turnstile, setTurnstile] = useState<string | null>(null);
  const [resetKey, setResetKey] = useState(0);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [sentTo, setSentTo] = useState<string | null>(null);

  if (sentTo !== null) return <CheckMail email={sentTo} />;
  if (cfg && !cfg.signup_open) {
    return (
      <AuthCard title={ko.accounts.signup.closedTitle}>
        <p>{ko.accounts.signup.closedBody}</p>
        <div className="auth-links">
          <Link to="/login">{ko.accounts.signup.toLogin}</Link>
        </div>
      </AuthCard>
    );
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!cfg || !agree) return;
    setBusy(true);
    setError(null);
    try {
      await accountsApi.signup({
        email: email.trim(),
        password: password === '' ? undefined : password,
        display_name: name.trim() === '' ? undefined : name.trim(),
        accept_terms: true,
        terms_version: cfg.terms_version,
        turnstile: turnstile ?? undefined,
      });
      setPassword('');
      setSentTo(email.trim()); // 있는 주소든 없는 주소든 같은 화면
    } catch (err) {
      setError(err);
      if (err instanceof ApiError && err.code === 'terms_outdated') {
        setAgree(false); // 새 약관에 다시 동의
        await config.refetch();
      }
      if (err instanceof ApiError && err.code === 'signup_closed') await config.refetch();
    } finally {
      setBusy(false);
      if (siteKey) {
        setTurnstile(null);
        setResetKey((k) => k + 1);
      }
    }
  }

  return (
    <AuthCard title={ko.accounts.signup.title}>
      <form onSubmit={submit} className="auth-form">
        <Field label={ko.accounts.fields.email}>
          {(c) => (
            <input
              {...c}
              type="email"
              autoComplete="email"
              required
              maxLength={320}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          )}
        </Field>
        <Field label={ko.accounts.signup.passwordOptional} hint={ko.accounts.signup.passwordHint}>
          {(c) => (
            <input
              {...c}
              type="password"
              autoComplete="new-password"
              maxLength={cfg?.password_max_length}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          )}
        </Field>
        <PasswordRules />
        <Field label={ko.accounts.signup.displayNameOptional}>
          {(c) => (
            <input
              {...c}
              autoComplete="nickname"
              maxLength={100}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </Field>
        <div className="agree-row">
          <label className="check">
            <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
            <span>{ko.accounts.signup.agree}</span>
          </label>
          <Button variant="ghost" onClick={() => setShowTerms(true)}>
            {ko.accounts.signup.viewTerms}
          </Button>
        </div>
        {cfg ? <p className="muted">{ko.accounts.signup.termsVersion(cfg.terms_version)}</p> : null}
        {siteKey ? <Turnstile siteKey={siteKey} onToken={setTurnstile} resetKey={resetKey} /> : null}
        <ErrorNotice error={error} />
        {!agree ? <p className="muted">{ko.accounts.signup.mustAgree}</p> : null}
        <Button
          type="submit"
          variant="primary"
          busy={busy}
          disabled={!cfg || !agree || !email.trim() || (siteKey !== null && turnstile === null)}
        >
          {ko.accounts.signup.submit}
        </Button>
      </form>
      <div className="auth-links">
        <Link to="/login">{ko.accounts.signup.haveAccount}</Link>
      </div>
      {showTerms ? <TermsDialog onClose={() => setShowTerms(false)} /> : null}
    </AuthCard>
  );
}
