// F10: 메일 링크 화면 — 이메일 확인(#/verify?token=…) · 새 비밀번호 설정(#/reset?token=…), 그리고 재설정 요청.
// 링크 토큰은 시작 때 주소에서 곧바로 지우고 메모리에만 둔다 (src/api/boot.ts). 화면은 그것을 한 번만 꺼내 쓴다.
// T-52: 처음 확인한 뒤 (서버가 first_password_allowed 라고 하면) 한 번만 "비밀번호를 만들까요?" 를 묻는다 — 만들거나
// "나중에" 를 누르면 프로젝트 화면으로 (나중에는 내 계정에서도 만들 수 있음).
// T-53: 링크를 열자마자 보내지 않는다 (남이 보낸 링크로 그 사람의 계정에 로그인되는 일을 막음). 먼저 쓰지 않는 미리 보기
// (…/peek) 로 "ab***@example.org 계정의 가입을 확인합니다" 를 보여 주고, [확인] 을 눌러야 보낸다. 약관 동의(체크)와 표시
// 이름은 이 확인 화면에서 받는다. 다른 계정으로 로그인되어 있으면 (서버도 409 signed_in_as_other) 로그아웃을 먼저 권한다.
// T-54 (N9): 가린 주소만 보고 누르지 않게, 링크를 받은 이메일 주소 전체를 입력해야 확인·재설정한다 (서버가 비교;
// 링크마다 5번까지).
import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { getAccountsConfig } from '../../api/access';
import { accountsApi } from '../../api/accounts';
import { takeAccountLink } from '../../api/boot';
import { ApiError } from '../../api/client';
import type { Me, TokenPeek } from '../../api/types-accounts';
import { Button } from '../../components/Button';
import { ErrorNotice } from '../../components/ErrorNotice';
import { Field } from '../../components/Field';
import { ko } from '../../i18n/ko';
import { signedIn, signedOut } from './session';
import { TermsDialog } from './SignupPage';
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

/** T-53: 링크 미리 보기 (토큰을 쓰지 않음). reload 로 다시 읽는다 (로그아웃한 뒤 등). */
function usePeek(token: string | null, peek: (t: string) => Promise<TokenPeek>) {
  const [state, setState] = useState<{ peek: TokenPeek | null; error: unknown; loading: boolean }>({
    peek: null,
    error: token === null ? 'no_token' : null,
    loading: token !== null,
  });
  const reload = useCallback(() => {
    if (token === null) return;
    setState((s) => ({ ...s, loading: true }));
    peek(token)
      .then((p) => setState({ peek: p, error: null, loading: false }))
      .catch((err: unknown) => setState({ peek: null, error: err, loading: false }));
  }, [token, peek]);
  useEffect(() => reload(), [reload]);
  return { ...state, reload };
}

/** 다른 계정으로 로그인되어 있을 때: 이 링크를 쓰지 않고 로그아웃을 먼저 권한다. */
function SignedInAsOther({ onLoggedOut }: { onLoggedOut: () => void }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  async function logout() {
    setBusy(true);
    try {
      await accountsApi.logout();
    } catch {
      // 이미 끝난 세션이어도 로그아웃 상태로
    }
    signedOut(qc);
    setBusy(false);
    onLoggedOut();
  }
  return (
    <div className="notice notice-warn" role="alert">
      <p>{ko.accounts.link.signedInAsOther}</p>
      <Button onClick={() => void logout()} busy={busy}>
        {ko.accounts.link.logoutFirst}
      </Button>
    </div>
  );
}

export function VerifyPage() {
  const token = useLinkToken('verify');
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { peek, error: peekError, loading, reload } = usePeek(token, accountsApi.verifyPeek);
  const [name, setName] = useState('');
  const [address, setAddress] = useState('');
  const [agree, setAgree] = useState(false);
  const [showTerms, setShowTerms] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [prompt, setPrompt] = useState<Me | null>(null);
  const V = ko.accounts.verify;

  if (prompt !== null)
    return <FirstPasswordPrompt me={prompt} onDone={() => navigate('/', { replace: true })} />;

  async function confirm(e: FormEvent) {
    e.preventDefault();
    if (token === null || peek === null || !agree || address.trim() === '') return;
    setBusy(true);
    setError(null);
    try {
      const me = await accountsApi.verify({
        token,
        accept_terms: true,
        terms_version: peek.terms_version,
        display_name: name.trim() === '' ? undefined : name.trim(),
        email: address.trim(),
      });
      signedIn(qc, me);
      if (me.first_password_allowed === true) setPrompt(me);
      else navigate('/', { replace: true });
    } catch (err) {
      setError(err);
      if (err instanceof ApiError && err.code === 'terms_outdated') {
        setAgree(false); // 새 약관에 다시 동의
        reload();
      }
      if (err instanceof ApiError && err.code === 'signed_in_as_other') reload();
    } finally {
      setBusy(false);
    }
  }

  const invalid =
    (peekError instanceof ApiError && peekError.code === 'invalid_token') ||
    (error instanceof ApiError && error.code === 'invalid_token');
  return (
    <AuthCard title={V.title}>
      {loading ? (
        <p role="status" aria-busy="true">
          {V.working}
        </p>
      ) : null}
      {peekError === 'no_token' ? <p className="notice notice-warn">{V.noToken}</p> : null}
      {invalid ? (
        <div className="notice notice-danger" role="alert">
          <p>{V.invalid}</p>
          <p>{V.invalidHelp}</p>
        </div>
      ) : peekError instanceof ApiError ? (
        <ErrorNotice error={peekError} />
      ) : null}
      {peek !== null && !invalid ? (
        <form onSubmit={confirm} className="auth-form">
          <p>
            <strong>{peek.email_masked}</strong> {V.confirmFor}
          </p>
          {peek.signed_in_as_other ? <SignedInAsOther onLoggedOut={reload} /> : null}
          <Field label={V.emailLabel} hint={V.emailHint}>
            {(c) => (
              <input
                {...c}
                type="email"
                autoComplete="email"
                required
                maxLength={320}
                value={address}
                onChange={(e) => setAddress(e.target.value)}
              />
            )}
          </Field>
          <Field label={ko.accounts.signup.displayNameOptional} hint={V.nameHint}>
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
          <p className="muted">{ko.accounts.signup.termsVersion(peek.terms_version)}</p>
          <ErrorNotice error={error instanceof ApiError && error.code === 'invalid_token' ? null : error} />
          {!agree ? <p className="muted">{ko.accounts.signup.mustAgree}</p> : null}
          <Button
            type="submit"
            variant="primary"
            busy={busy}
            disabled={!agree || address.trim() === '' || peek.signed_in_as_other}
          >
            {V.confirm}
          </Button>
        </form>
      ) : null}
      {!loading && (peek === null || invalid) ? (
        <div className="auth-links">
          <Link to="/login">{ko.accounts.signup.toLogin}</Link>
        </div>
      ) : null}
      {showTerms ? <TermsDialog onClose={() => setShowTerms(false)} /> : null}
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
  const { peek, error: peekError, loading, reload } = usePeek(token, accountsApi.resetPeek);
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [address, setAddress] = useState('');
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [used, setUsed] = useState(false);
  const R = ko.accounts.reset;

  const peekInvalid = peekError instanceof ApiError && peekError.code === 'invalid_token';
  if (token === null || used || peekInvalid) {
    const invalid = used || peekInvalid;
    return (
      <AuthCard title={R.title}>
        <p className={invalid ? 'notice notice-danger' : 'notice notice-warn'} role="alert">
          {invalid ? R.invalid : R.noToken}
        </p>
        <div className="auth-links">
          <Link to="/forgot">{R.again}</Link>
          <Link to="/login">{ko.accounts.signup.toLogin}</Link>
        </div>
      </AuthCard>
    );
  }
  const linkToken = token;
  const mismatch = confirm !== '' && confirm !== password;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (mismatch || password === '' || address.trim() === '') return;
    setBusy(true);
    setError(null);
    try {
      const me = await accountsApi.reset(linkToken, password, address.trim());
      signedIn(qc, me);
      navigate('/', { replace: true });
    } catch (err) {
      if (err instanceof ApiError && err.code === 'invalid_token') setUsed(true);
      else setError(err);
      if (err instanceof ApiError && err.code === 'signed_in_as_other') reload();
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title={R.title}>
      {loading ? (
        <p role="status" aria-busy="true">
          {ko.accounts.verify.working}
        </p>
      ) : null}
      <ErrorNotice error={peekError instanceof ApiError ? peekError : null} />
      {peek !== null ? (
        <>
          <p>
            <strong>{peek.email_masked}</strong> {R.confirmFor}
          </p>
          {peek.signed_in_as_other ? <SignedInAsOther onLoggedOut={reload} /> : null}
          <p>{R.body}</p>
          <form onSubmit={submit} className="auth-form">
            <Field label={R.emailLabel} hint={ko.accounts.verify.emailHint}>
              {(c) => (
                <input
                  {...c}
                  type="email"
                  autoComplete="email"
                  required
                  maxLength={320}
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                />
              )}
            </Field>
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
              disabled={
                password === '' || confirm !== password || address.trim() === '' || peek.signed_in_as_other
              }
            >
              {R.submit}
            </Button>
          </form>
        </>
      ) : null}
    </AuthCard>
  );
}
