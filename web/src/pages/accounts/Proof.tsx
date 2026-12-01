// F10: 본인 확인 입력 (비밀번호 또는 방금 받은 이메일 코드) — 관리자 재인증·계정 삭제·코드 전용 계정의 비밀번호 만들기.
import { useState } from 'react';
import { getAccountsConfig } from '../../api/access';
import { accountsApi, type Proof } from '../../api/accounts';
import { Button } from '../../components/Button';
import { ErrorNotice } from '../../components/ErrorNotice';
import { Field } from '../../components/Field';
import { ko } from '../../i18n/ko';
import { Turnstile } from './Turnstile';
import { CODE_LENGTH, CodeInput } from './ui';

export interface ProofInputProps {
  email: string;
  /** 비밀번호로 확인할 수 있는지 (코드 전용 계정은 코드만) */
  allowPassword: boolean;
  /** 이메일 코드로 확인할 수 있는지 (기본 예; 비밀번호 바꾸기는 비밀번호가 있으면 지금 비밀번호만 — 서버 규칙) */
  allowCode?: boolean;
  onChange: (proof: Proof | null) => void;
}

export function ProofInput({ email, allowPassword, allowCode = true, onChange }: ProofInputProps) {
  const siteKey = getAccountsConfig()?.turnstile_site_key ?? null;
  const [method, setMethod] = useState<'password' | 'code'>(allowPassword ? 'password' : 'code');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [requested, setRequested] = useState(false);
  const [turnstile, setTurnstile] = useState<string | null>(null);
  const [resetKey, setResetKey] = useState(0);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  function switchTo(next: 'password' | 'code') {
    setMethod(next);
    setPassword('');
    setCode('');
    onChange(null);
  }

  async function request() {
    setBusy(true);
    setError(null);
    try {
      await accountsApi.requestCode(email, turnstile ?? undefined);
      setRequested(true);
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

  return (
    <div className="proof">
      {method === 'password' ? (
        <Field label={ko.accounts.fields.currentPassword}>
          {(c) => (
            <input
              {...c}
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
                onChange(e.target.value === '' ? null : { password: e.target.value });
              }}
            />
          )}
        </Field>
      ) : (
        <>
          {siteKey ? <Turnstile siteKey={siteKey} onToken={setTurnstile} resetKey={resetKey} /> : null}
          <Button
            onClick={() => void request()}
            busy={busy}
            disabled={siteKey !== null && turnstile === null}
          >
            {ko.accounts.account.requestCode}
          </Button>
          {requested ? (
            <p className="notice notice-ok" role="status">
              {ko.accounts.account.codeRequested}
            </p>
          ) : null}
          <Field label={ko.accounts.fields.code}>
            {(c) => (
              <CodeInput
                control={c}
                value={code}
                onChange={(d) => {
                  setCode(d);
                  onChange(d.length === CODE_LENGTH ? { code: d } : null);
                }}
              />
            )}
          </Field>
          <ErrorNotice error={error} />
        </>
      )}
      {allowPassword && allowCode ? (
        <Button variant="ghost" onClick={() => switchTo(method === 'password' ? 'code' : 'password')}>
          {method === 'password' ? ko.accounts.admin.useCode : ko.accounts.admin.usePassword}
        </Button>
      ) : null}
    </div>
  );
}
