import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react';
import { ko } from '../i18n/ko';
import { Button } from './Button';

export type ToastTone = 'info' | 'ok' | 'danger';

interface ToastItem {
  id: number;
  message: string;
  tone: ToastTone;
}

interface ToastApi {
  show: (message: string, tone?: ToastTone) => void;
}

const ToastContext = createContext<ToastApi | null>(null);

export const TOAST_MS = 6000;

/** 알림 영역 (aria-live). 오류 알림은 role="alert", 나머지는 status. */
export function ToastProvider({
  children,
  durationMs = TOAST_MS,
}: {
  children: ReactNode;
  durationMs?: number;
}) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const next = useRef(1);

  const dismiss = useCallback((id: number) => setItems((xs) => xs.filter((x) => x.id !== id)), []);

  const show = useCallback(
    (message: string, tone: ToastTone = 'info') => {
      const id = next.current++;
      setItems((xs) => [...xs, { id, message, tone }]);
      if (durationMs > 0) window.setTimeout(() => dismiss(id), durationMs);
    },
    [dismiss, durationMs],
  );

  const api = useMemo(() => ({ show }), [show]);

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div className="toast-region" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast toast-${t.tone}`} role={t.tone === 'danger' ? 'alert' : 'status'}>
            <span className="toast-message">{t.message}</span>
            <Button variant="ghost" onClick={() => dismiss(t.id)} aria-label={ko.common.close}>
              ×
            </Button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastApi {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error('ToastProvider 밖에서 useToast 를 씀');
  return ctx;
}
