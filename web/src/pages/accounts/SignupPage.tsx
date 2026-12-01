// F10: 회원가입. 보낸 뒤에는 (있는 주소든 없는 주소든) 언제나 같은 "메일을 확인하세요" 화면 — 계정이 있는지 알리지 않는다.
// T-52: 가입은 비밀번호를 받지 않는다 (메일의 확인 링크를 열면 로그인되고, 그때 비밀번호를 만들 수 있다).
// 약관 본문(GET /legal, 마크다운)은 글자 그대로 보여 준다 (HTML 로 해석하지 않음).
// T-53: 가입 화면은 이메일만 받는다 — 표시 이름과 약관 동의는 메일 링크의 확인 화면(VerifyPage)에서 (가입 때 남이 적은
// 이름이 내 계정에 남지 않게, 동의는 메일함 주인이 확인할 때 기록). 가입 화면에는 약관 안내만 둔다.
// T-54: 초대 링크(#/signup?invite=…)의 토큰을 함께 보낸다 (가입 방식이 invite 면 반드시). 오늘 가입 메일 예산을 다
// 썼으면 (공개 설정 signup_mail_available) 보내도 메일이 가지 않는다고 정직하게 알리고 보내지 않는다.
import { useQuery } from '@tanstack/react-query';
import { useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { getAccountsConfig } from '../../api/access';
import { accountsApi } from '../../api/accounts';
import { takeAccountLink } from '../../api/boot';
import { ApiError } from '../../api/client';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { ErrorNotice } from '../../components/ErrorNotice';
import { Field } from '../../components/Field';
import { ko } from '../../i18n/ko';
import { Turnstile } from './Turnstile';
import { AuthCard } from './ui';

const LEGAL_KEY = ['auth', 'legal'] as const;
const CONFIG_KEY = ['auth', 'config'] as const;

export function TermsDialog({ onClose }: { onClose: () => void }) {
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
  const [showTerms, setShowTerms] = useState(false);
  const [turnstile, setTurnstile] = useState<string | null>(null);
  const [resetKey, setResetKey] = useState(0);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [sentTo, setSentTo] = useState<string | null>(null);
  const inviteRef = useRef<{ token: string | null } | null>(null);
  if (inviteRef.current === null) inviteRef.current = { token: takeAccountLink('signup') };
  const invite = inviteRef.current.token;

  if (sentTo !== null) return <CheckMail email={sentTo} />;
  if (cfg && cfg.signup_mode === 'invite' && invite === null) {
    return (
      <AuthCard title={ko.accounts.signup.inviteOnlyTitle}>
        <p>{ko.accounts.signup.inviteOnlyBody}</p>
        <div className="auth-links">
          <Link to="/login">{ko.accounts.signup.toLogin}</Link>
        </div>
      </AuthCard>
    );
  }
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
    if (!cfg) return;
    setBusy(true);
    setError(null);
    try {
      await accountsApi.signup({
        email: email.trim(),
        turnstile: turnstile ?? undefined,
        invite: invite ?? undefined,
      });
      setSentTo(email.trim()); // 있는 주소든 없는 주소든 같은 화면
    } catch (err) {
      setError(err);
      if (err instanceof ApiError && (err.code === 'signup_closed' || err.code === 'signup_full'))
        await config.refetch();
    } finally {
      setBusy(false);
      if (siteKey) {
        setTurnstile(null);
        setResetKey((k) => k + 1);
      }
    }
  }

  const mailOut = cfg?.signup_mail_available === false;
  return (
    <AuthCard title={ko.accounts.signup.title}>
      {invite !== null ? <p className="notice notice-ok">{ko.accounts.signup.inviteActive}</p> : null}
      {mailOut ? (
        <p className="notice notice-warn" role="status">
          {ko.accounts.signup.mailUnavailable}
        </p>
      ) : null}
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
        <p className="muted">{ko.accounts.signup.noPasswordHint}</p>
        <div className="agree-row">
          <p className="muted">{ko.accounts.signup.termsNotice}</p>
          <Button variant="ghost" onClick={() => setShowTerms(true)}>
            {ko.accounts.signup.viewTerms}
          </Button>
        </div>
        {siteKey ? <Turnstile siteKey={siteKey} onToken={setTurnstile} resetKey={resetKey} /> : null}
        <ErrorNotice error={error} />
        <Button
          type="submit"
          variant="primary"
          busy={busy}
          disabled={!cfg || mailOut || !email.trim() || (siteKey !== null && turnstile === null)}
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
