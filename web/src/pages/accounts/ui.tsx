// F10: 계정 화면 공용 조각 (카드 틀, 비밀번호 규칙, 6자리 코드 입력, 다시 보내기 시간).
import { useEffect, useState, type ClipboardEvent, type ReactNode, type RefObject } from 'react';
import { getAccountsConfig } from '../../api/access';
import type { FieldControlProps } from '../../components/Field';
import { ko } from '../../i18n/ko';
import { formatCount } from '../../lib/counts';
import './accounts.css';

export function AuthCard({ title, children }: { title: ReactNode; children: ReactNode }) {
  return (
    <main className="auth-page" id="main">
      <div className="auth-brand">{ko.accounts.brand}</div>
      <section className="auth-card" aria-labelledby="auth-title">
        <h1 id="auth-title">{title}</h1>
        {children}
      </section>
    </main>
  );
}

/** 서버 설정의 비밀번호 길이 (없으면 서버 기본과 같은 12·128 을 보여 주지 않고 길이 줄을 뺀다). */
export function PasswordRules({ id }: { id?: string }) {
  const cfg = getAccountsConfig();
  const rules = ko.accounts.passwordRules(
    formatCount(cfg?.password_min_length ?? 0),
    formatCount(cfg?.password_max_length ?? 0),
  );
  return (
    <div className="password-rules" id={id}>
      <div className="muted">{ko.accounts.passwordRulesTitle}</div>
      <ul>
        {(cfg ? rules : rules.slice(1)).map((r) => (
          <li key={r}>{r}</li>
        ))}
      </ul>
    </div>
  );
}

/** T-55 (F3b): 인증 메일(코드·재설정) 몫이 바닥났으면 정직하게 알린다 (사이트 전체 상태 — 주소마다의 정보 아님).
 * 익명 몫만 바닥: 전에 로그인한 이 브라우저에서는 받을 수 있음. 둘 다: 오늘은 보낼 수 없음. */
export function AuthMailNotice() {
  const avail = getAccountsConfig()?.auth_mail_available;
  if (!avail || avail.anonymous) return null;
  return (
    <p className="notice notice-warn" role="status">
      {avail.known ? ko.accounts.authMail.anonymousOut : ko.accounts.authMail.allOut}
    </p>
  );
}

export const CODE_LENGTH = 6;

/** 붙여 넣은 글에서 숫자만 6자리까지 */
export function codeDigits(text: string): string {
  return text.replace(/\D/g, '').slice(0, CODE_LENGTH);
}

export interface CodeInputProps {
  control: FieldControlProps;
  value: string;
  onChange: (digits: string) => void;
  /** 6자리가 되면 (입력·붙여 넣기) 한 번 부른다 */
  onComplete?: (digits: string) => void;
  disabled?: boolean;
  inputRef?: RefObject<HTMLInputElement | null>;
}

/** 6자리 숫자 입력 (붙여 넣기: 공백·하이픈이 섞여도 숫자만; 6자리가 되면 onComplete). */
export function CodeInput({ control, value, onChange, onComplete, disabled, inputRef }: CodeInputProps) {
  function set(next: string) {
    const digits = codeDigits(next);
    onChange(digits);
    if (digits.length === CODE_LENGTH && digits !== value) onComplete?.(digits);
  }
  function onPaste(e: ClipboardEvent<HTMLInputElement>) {
    e.preventDefault();
    set(e.clipboardData.getData('text'));
  }
  return (
    <input
      {...control}
      ref={inputRef}
      className="code-input"
      value={value}
      inputMode="numeric"
      autoComplete="one-time-code"
      pattern="[0-9]{6}"
      maxLength={CODE_LENGTH}
      disabled={disabled}
      onPaste={onPaste}
      onChange={(e) => set(e.target.value)}
    />
  );
}

/** 남은 초 (0 이 되면 멈춤). start(초) 로 다시 센다. */
export function useCountdown(): [number, (seconds: number) => void] {
  const [left, setLeft] = useState(0);
  useEffect(() => {
    if (left <= 0) return;
    const t = window.setTimeout(() => setLeft((s) => s - 1), 1000);
    return () => window.clearTimeout(t);
  }, [left]);
  return [left, setLeft];
}
