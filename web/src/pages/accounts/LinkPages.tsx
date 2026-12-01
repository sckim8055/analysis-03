// F10: 메일 링크 화면 — 이메일 확인(#/verify?token=…) · 새 비밀번호 설정(#/reset?token=…), 그리고 재설정 요청.
// 링크 토큰은 시작 때 주소에서 곧바로 지우고 메모리에만 둔다 (src/api/boot.ts). 화면은 그것을 한 번만 꺼내 쓴다.
// T-52: 처음 확인한 뒤 (서버가 first_password_allowed 라고 하면) 한 번만 "비밀번호를 만들까요?" 를 묻는다 — 만들거나
// "나중에" 를 누르면 프로젝트 화면으로 (나중에는 내 계정에서도 만들 수 있음).
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { getAccountsConfig } from '../../api/access';
import { accountsApi } from '../../api/accounts';
import { takeAccountLink } from '../../api/boot';
import { ApiError } from '../../api/client';
import type { Me } from '../../api/types-accounts';
import { Button } from '../../components/Button';
import { ErrorNotice } from '../../components/ErrorNotice';
import { Field } from '../../components/Field';
import { ko } from '../../i18n/ko';
import { signedIn } from './session';
import { Turnstile } from './Turnstile';
import { AuthCard, PasswordRules } from './ui';

/** 링크 토큰을 화면이 처음 그려질 때 한 번 꺼낸다 (StrictMode 의 두 번 실행에도 한 번). */
function useLinkToken(kind: 'verify' | 'reset'): string | null {
  const ref = useRef<{ token: string | null } | null>(null);
  if (ref.current === null) ref.current = { token: takeAccountLink(kind) };
  return ref.current.token;
}

/** T-52: 확인 직후 한 번 — 메일 코드 없이 첫 비밀번호 만들기 (서버가 15분 동안만 허용). */
function FirstPasswordPrompt({ me, onDone }: { me: Me; onDone: () => void }) {
  const qc = useQueryClient();
  const cfg = getAccountsConfig();
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const mismatch = confirm !== '' && confirm !== next;
  const F = ko.accounts.firstPassword;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (next === '' || confirm !== next) return;
    setBusy(true);
    setError(null);
    try {
      signedIn(qc, await accountsApi.changePassword({ new_password: next }));
      setNext('');
      setConfirm('');
      onDone();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title={F.title}>
      <p>{F.body(me.email)}</p>
      <form onSubmit={submit} className="auth-form">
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
        <div className="auth-links">
          <Button type="submit" variant="primary" busy={busy} disabled={next === '' || confirm !== next}>
            {F.submit}
          </Button>
          <Button onClick={onDone}>{F.later}</Button>
        </div>
      </form>
    </AuthCard>
  );
}

export function VerifyPage() {
  const token = useLinkToken('verify');
  const qc = useQueryClient();
  const navigate = useNavigate();
  const started = useRef(false);
  const [error, setError] = useState<unknown>(token === null ? 'no_token' : null);
  const [prompt, setPrompt] = useState<Me | null>(null);

  useEffect(() => {
    if (token === null || started.current) return;
    started.current = true; // 링크는 한 번만 쓴다
    accountsApi
      .verify(token)
      .then((me) => {
        signedIn(qc, me);
        if (me.first_password_allowed === true) setPrompt(me);
        else navigate('/', { replace: true });
      })
      .catch((err: unknown) => setError(err));
  }, [token, qc, navigate]);

  if (prompt !== null)
    return <FirstPasswordPrompt me={prompt} onDone={() => navigate('/', { replace: true })} />;

  const invalid = error instanceof ApiError && error.code === 'invalid_token';
  return (
    <AuthCard title={ko.accounts.verify.title}>
      {error === null ? (
        <p role="status" aria-busy="true">
          {ko.accounts.verify.working}
        </p>
      ) : null}
      {error === 'no_token' ? <p className="notice notice-warn">{ko.accounts.verify.noToken}</p> : null}
      {invalid ? (
        <div className="notice notice-danger" role="alert">
          <p>{ko.accounts.verify.invalid}</p>
          <p>{ko.accounts.verify.invalidHelp}</p>
        </div>
      ) : error instanceof ApiError ? (
        <ErrorNotice error={error} />
      ) : null}
      {error !== null ? (
        <div className="auth-links">
          <Link to="/login">{ko.accounts.signup.toLogin}</Link>
        </div>
      ) : null}
    </AuthCard>
  );
}

export function ForgotPage() {
  const siteKey = getAccountsConfig()?.turnstile_site_key ?? null;
  const [email, setEmail] = useState('');
  const [turnstile, setTurnstile] = useState<string | null>(null);
  const [resetKey, setResetKey] = useState(0);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await accountsApi.resetRequest(email.trim(), turnstile ?? undefined);
      setSent(true); // 있는 주소든 없는 주소든 같은 화면
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
      if (siteKey) {
        setTurnstile(null);
        setResetKey((k) => k + 1);
      }
    }
  }

  if (sent) {
    return (
      <AuthCard title={ko.accounts.forgot.sentTitle}>
        <p>{ko.accounts.forgot.sentBody}</p>
        <div className="auth-links">
          <Link to="/login">{ko.accounts.signup.toLogin}</Link>
        </div>
      </AuthCard>
    );
  }
  return (
    <AuthCard title={ko.accounts.forgot.title}>
      <p>{ko.accounts.forgot.body}</p>
      <form onSubmit={submit} className="auth-form">
        <Field label={ko.accounts.fields.email}>
          {(c) => (
            <input
              {...c}
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          )}
        </Field>
        {siteKey ? <Turnstile siteKey={siteKey} onToken={setTurnstile} resetKey={resetKey} /> : null}
        <ErrorNotice error={error} />
        <Button
          type="submit"
          variant="primary"
          busy={busy}
          disabled={!email.trim() || (siteKey !== null && turnstile === null)}
        >
          {ko.accounts.forgot.submit}
        </Button>
      </form>
      <div className="auth-links">
        <Link to="/login">{ko.accounts.signup.toLogin}</Link>
      </div>
    </AuthCard>
  );
}

export function ResetPage() {
  const token = useLinkToken('reset');
  const qc = useQueryClient();
  const navigate = useNavigate();
  const cfg = getAccountsConfig();
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [used, setUsed] = useState(false);

  if (token === null || used) {
    const invalid = used;
    return (
      <AuthCard title={ko.accounts.reset.title}>
        <p className={invalid ? 'notice notice-danger' : 'notice notice-warn'} role="alert">
          {invalid ? ko.accounts.reset.invalid : ko.accounts.reset.noToken}
        </p>
        <div className="auth-links">
          <Link to="/forgot">{ko.accounts.reset.again}</Link>
          <Link to="/login">{ko.accounts.signup.toLogin}</Link>
        </div>
      </AuthCard>
    );
  }
  const linkToken = token;
  const mismatch = confirm !== '' && confirm !== password;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (mismatch || password === '') return;
    setBusy(true);
    setError(null);
    try {
      const me = await accountsApi.reset(linkToken, password);
      signedIn(qc, me);
      navigate('/', { replace: true });
    } catch (err) {
      if (err instanceof ApiError && err.code === 'invalid_token') setUsed(true);
      else setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title={ko.accounts.reset.title}>
      <p>{ko.accounts.reset.body}</p>
      <form onSubmit={submit} className="auth-form">
        <Field label={ko.accounts.fields.newPassword}>
          {(c) => (
            <input
              {...c}
              type="password"
              autoComplete="new-password"
              required
              maxLength={cfg?.password_max_length}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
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
              required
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
          disabled={password === '' || confirm !== password}
        >
          {ko.accounts.reset.submit}
        </Button>
      </form>
    </AuthCard>
  );
}
