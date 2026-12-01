// F10: Cloudflare Turnstile 위젯. 서버 설정(GET /auth/config)에 사이트 키가 있을 때만 그리고, 그때만 스크립트를 불러온다
// (https://challenges.cloudflare.com 하나; 서버 CSP 가 그 출처만 허용 — server.static). 받은 응답 값은 상위 양식이
// 요청 본문에만 넣고 저장하지 않는다. 한 번 쓴 값은 다시 쓸 수 없으므로 상위가 reset 키를 바꾸면 새로 그린다.
import { useEffect, useRef, useState } from 'react';
import { ko } from '../../i18n/ko';

const SCRIPT_SRC = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';

interface TurnstileApi {
  render: (el: HTMLElement, opts: Record<string, unknown>) => string;
  remove: (id: string) => void;
}

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

let loading: Promise<TurnstileApi> | null = null;

function loadScript(): Promise<TurnstileApi> {
  if (window.turnstile) return Promise.resolve(window.turnstile);
  if (loading) return loading;
  loading = new Promise<TurnstileApi>((resolve, reject) => {
    const el = document.createElement('script');
    el.src = SCRIPT_SRC;
    el.async = true;
    el.referrerPolicy = 'no-referrer';
    el.onload = () => (window.turnstile ? resolve(window.turnstile) : reject(new Error('turnstile')));
    el.onerror = () => {
      loading = null;
      reject(new Error('turnstile'));
    };
    document.head.appendChild(el);
  });
  return loading;
}

export interface TurnstileProps {
  siteKey: string;
  onToken: (token: string | null) => void;
  /** 바뀌면 위젯을 새로 그린다 (한 번 쓴 값은 다시 쓸 수 없음) */
  resetKey?: number;
}

export function Turnstile({ siteKey, onToken, resetKey = 0 }: TurnstileProps) {
  const box = useRef<HTMLDivElement>(null);
  const cb = useRef(onToken);
  cb.current = onToken;
  const [state, setState] = useState<'loading' | 'ready' | 'failed'>('loading');

  useEffect(() => {
    let widget: string | null = null;
    let live = true;
    cb.current(null);
    loadScript()
      .then((ts) => {
        if (!live || !box.current) return;
        widget = ts.render(box.current, {
          sitekey: siteKey,
          language: 'ko',
          callback: (t: string) => cb.current(t),
          'expired-callback': () => cb.current(null),
          'error-callback': () => cb.current(null),
        });
        setState('ready');
      })
      .catch(() => live && setState('failed'));
    return () => {
      live = false;
      if (widget !== null) window.turnstile?.remove(widget);
    };
  }, [siteKey, resetKey]);

  return (
    <div className="turnstile" aria-label={ko.accounts.turnstile.label} role="group">
      <div ref={box} />
      {state === 'loading' ? <p className="muted">{ko.accounts.turnstile.loading}</p> : null}
      {state === 'failed' ? (
        <p className="field-error" role="alert">
          {ko.accounts.turnstile.failed}
        </p>
      ) : null}
    </div>
  );
}
