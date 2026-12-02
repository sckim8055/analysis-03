// F10: 로그인 (탭: 비밀번호 | 이메일 인증코드). 로그인하면 기억해 둔 주소(메모리)로 간다.
import { useQueryClient } from '@tanstack/react-query';
import { useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { getAccountsConfig } from '../../api/access';
import { accountsApi } from '../../api/accounts';
import { ApiError } from '../../api/client';
import type { Me } from '../../api/types-accounts';
import { Button } from '../../components/Button';
import { ErrorNotice } from '../../components/ErrorNotice';
import { Field } from '../../components/Field';
import { ko } from '../../i18n/ko';
import { formatCount } from '../../lib/counts';
import { signedIn, type LoginNotice } from './session';
import { Turnstile } from './Turnstile';
import { AuthCard, AuthMailNotice, CODE_LENGTH, CodeInput, useCountdown } from './ui';

const RESEND_AFTER_S = 60;
type Tab = 'password' | 'code';

/** 로그인됨 → PublicOnly 가 기억해 둔 주소(없으면 프로젝트 목록)로 보낸다. */
function useFinishLogin() {
  const qc = useQueryClient();
  return (me: Me) => signedIn(qc, me);
}

function needsTurnstile(err: unknown): boolean {
  if (!(err instanceof ApiError)) return false;
  if (err.code === 'turnstile_required' || err.code === 'turnstile_failed') return true;
  const d = err.detail as { turnstile_required?: unknown } | null;
  return (
    err.code === 'too_many_attempts' && d !== null && typeof d === 'object' && d.turnstile_required === true
  );
}

/** T-53: 한 방법이 시도 한도에 걸렸을 때 서버가 알려 준 다른 방법 (detail.alternatives). */
function alternativesOf(err: unknown): string[] {
  if (!(err instanceof ApiError) || (err.code !== 'too_many_attempts' && err.code !== 'password_locked'))
    return [];
  const d = err.detail as { alternatives?: unknown } | null;
  const alts = d !== null && typeof d === 'object' ? d.alternatives : null;
  return Array.isArray(alts) ? alts.filter((a): a is string => typeof a === 'string') : [];
}

function Alternatives({ error, onSwitch }: { error: unknown; onSwitch: (t: Tab) => void }) {
  const alts = alternativesOf(error);
  if (alts.length === 0) return null;
  const A = ko.accounts.login.alternatives;
  return (
    <div className="notice notice-info" role="status">
      <p>{A.title}</p>
      <div className="auth-links">
        {alts.includes('code_login') ? (
          <Button onClick={() => onSwitch('code')}>{A.code_login}</Button>
        ) : null}
        {alts.includes('password_login') ? (
          <Button onClick={() => onSwitch('password')}>{A.password_login}</Button>
        ) : null}
        {alts.includes('password_reset') ? <Link to="/forgot">{A.password_reset}</Link> : null}
      </div>
    </div>
  );
}

interface FormProps {
  email: string;
  setEmail: (v: string) => void;
  onSwitch: (t: Tab) => void;
}

function PasswordForm({ email, setEmail, onSwitch }: FormProps) {
  const finish = useFinishLogin();
  const siteKey = getAccountsConfig()?.turnstile_site_key ?? null;
  const [password, setPassword] = useState('');
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [showTurnstile, setShowTurnstile] = useState(false);
  const [turnstile, setTurnstile] = useState<string | null>(null);
  const [resetKey, setResetKey] = useState(0);
  const [resent, setResent] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setResent(false);
    try {
      finish(await accountsApi.login(email.trim(), password, turnstile ?? undefined));
    } catch (err) {
      setError(err);
      setPassword('');
      if (siteKey && needsTurnstile(err)) setShowTurnstile(true);
      if (turnstile !== null) {
        setTurnstile(null);
        setResetKey((k) => k + 1); // 한 번 쓴 확인 값은 다시 쓸 수 없음
      }
    } finally {
      setBusy(false);
    }
  }

  async function resend() {
    try {
      await accountsApi.resendVerification(email.trim(), turnstile ?? undefined);
      setResent(true);
    } catch (err) {
      setError(err);
    }
  }

  const notVerified = error instanceof ApiError && error.code === 'email_not_verified';
  return (
    <form onSubmit={submit} className="auth-form">
      <Field label={ko.accounts.fields.email}>
        {(c) => (
          <input
            {...c}
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        )}
      </Field>
      <Field label={ko.accounts.fields.password}>
        {(c) => (
          <input
            {...c}
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        )}
      </Field>
      {siteKey && showTurnstile ? (
        <>
          <p className="muted">{ko.accounts.login.turnstileNeeded}</p>
          <Turnstile siteKey={siteKey} onToken={setTurnstile} resetKey={resetKey} />
        </>
      ) : null}
      {notVerified ? (
        <div className="notice notice-warn" role="alert">
          <p>{ko.accounts.login.notVerified}</p>
          <Button onClick={() => void resend()}>{ko.accounts.login.resendVerification}</Button>
        </div>
      ) : (
        <ErrorNotice error={error} />
      )}
      <Alternatives error={error} onSwitch={onSwitch} />
      {resent ? (
        <p className="notice notice-ok" role="status">
          {ko.accounts.login.resentVerification}
        </p>
      ) : null}
      <Button
        type="submit"
        variant="primary"
        busy={busy}
        disabled={!email.trim() || !password || (showTurnstile && siteKey !== null && turnstile === null)}
      >
        {ko.accounts.login.submit}
      </Button>
    </form>
  );
}

function CodeForm({ email, setEmail, onSwitch }: FormProps) {
  const finish = useFinishLogin();
  const siteKey = getAccountsConfig()?.turnstile_site_key ?? null;
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [limited, setLimited] = useState(false);
  const [code, setCode] = useState('');
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [turnstile, setTurnstile] = useState<string | null>(null);
  const [resetKey, setResetKey] = useState(0);
  const [left, startCountdown] = useCountdown();
  const codeRef = useRef<HTMLInputElement | null>(null);

  async function send(e?: FormEvent) {
    e?.preventDefault();
    const target = sentTo ?? email.trim();
    setBusy(true);
    setError(null);
    try {
      const res = await accountsApi.requestCode(target, turnstile ?? undefined);
      setLimited(res.mail_limited === true);
      setSentTo(target);
      setCode('');
      startCountdown(RESEND_AFTER_S);
      window.setTimeout(() => codeRef.current?.focus(), 0);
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

  async function verify(digits: string) {
    if (sentTo === null || digits.length !== CODE_LENGTH) return;
    setBusy(true);
    setError(null);
    try {
      finish(await accountsApi.codeLogin(sentTo, digits));
    } catch (err) {
      setError(err);
      setCode('');
      codeRef.current?.focus();
    } finally {
      setBusy(false);
    }
  }

  if (sentTo === null) {
    return (
      <form onSubmit={send} className="auth-form">
        <AuthMailNotice />
        <Field label={ko.accounts.fields.email}>
          {(c) => (
            <input
              {...c}
              type="email"
              autoComplete="username"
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
          {ko.accounts.login.sendCode}
        </Button>
      </form>
    );
  }
  return (
    <form
      className="auth-form"
      onSubmit={(e) => {
        e.preventDefault();
        void verify(code);
      }}
    >
      {limited ? (
        <p className="notice notice-warn" role="status">
          {ko.accounts.authMail.recipientLimited}
        </p>
      ) : (
        <p className="notice notice-ok" role="status">
          {ko.accounts.login.codeSent}
        </p>
      )}
      <Field label={ko.accounts.fields.code} hint={ko.accounts.login.codeHint}>
        {(c) => (
          <CodeInput
            control={c}
            value={code}
            onChange={setCode}
            onComplete={(d) => void verify(d)}
            disabled={busy}
            inputRef={codeRef}
          />
        )}
      </Field>
      <ErrorNotice error={error} />
      <Alternatives error={error} onSwitch={onSwitch} />
      <Button type="submit" variant="primary" busy={busy} disabled={code.length !== CODE_LENGTH}>
        {ko.accounts.login.verifyCode}
      </Button>
      {siteKey && left === 0 ? (
        <Turnstile siteKey={siteKey} onToken={setTurnstile} resetKey={resetKey} />
      ) : null}
      <div className="auth-links">
        <Button
          variant="ghost"
          disabled={left > 0 || busy || (siteKey !== null && turnstile === null)}
          onClick={() => void send()}
        >
          {left > 0 ? ko.accounts.login.resendIn(formatCount(left)) : ko.accounts.login.resend}
        </Button>
        <Button
          variant="ghost"
          onClick={() => {
            setSentTo(null);
            setCode('');
            setError(null);
          }}
        >
          {ko.accounts.login.changeEmail}
        </Button>
      </div>
    </form>
  );
}

const NOTICE: Record<LoginNotice, string> = {
  expired: ko.accounts.login.sessionEnded,
  deleted: ko.accounts.login.deleted,
  logged_out: ko.accounts.login.loggedOut,
};

export function LoginPage() {
  const location = useLocation();
  const notice = (location.state as { notice?: LoginNotice } | null)?.notice;
  const [tab, setTab] = useState<Tab>('password');
  const [email, setEmail] = useState('');
  const tabs: Tab[] = ['password', 'code'];
  const refs = useRef<Record<Tab, HTMLButtonElement | null>>({ password: null, code: null });

  function onKey(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft' && e.key !== 'Home' && e.key !== 'End') return;
    e.preventDefault();
    const i = tabs.indexOf(tab);
    const next =
      e.key === 'Home'
        ? tabs[0]!
        : e.key === 'End'
          ? tabs[tabs.length - 1]!
          : tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length]!;
    setTab(next);
    refs.current[next]?.focus();
  }

  return (
    <AuthCard title={ko.accounts.login.title}>
      {notice ? (
        <p className="notice notice-info" role="status">
          {NOTICE[notice]}
        </p>
      ) : null}
      <div className="tabs" role="tablist" aria-label={ko.accounts.login.tabsLabel} onKeyDown={onKey}>
        {tabs.map((t) => (
          <button
            key={t}
            ref={(el) => {
              refs.current[t] = el;
            }}
            type="button"
            role="tab"
            id={`login-tab-${t}`}
            aria-selected={tab === t}
            aria-controls={`login-panel-${t}`}
            tabIndex={tab === t ? 0 : -1}
            className={tab === t ? 'tab tab-active' : 'tab'}
            onClick={() => setTab(t)}
          >
            {t === 'password' ? ko.accounts.login.tabPassword : ko.accounts.login.tabCode}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`login-panel-${tab}`} aria-labelledby={`login-tab-${tab}`}>
        {tab === 'password' ? (
          <PasswordForm email={email} setEmail={setEmail} onSwitch={setTab} />
        ) : (
          <CodeForm email={email} setEmail={setEmail} onSwitch={setTab} />
        )}
      </div>
      <div className="auth-links">
        <Link to="/forgot">{ko.accounts.login.forgot}</Link>
        <Link to="/signup">{ko.accounts.login.toSignup}</Link>
      </div>
    </AuthCard>
  );
}
