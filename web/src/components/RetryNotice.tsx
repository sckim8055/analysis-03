// T-55 (F4): 서버가 바빠 (429 busy·heavy_budget) 클라이언트가 다시 보내려고 기다리는 동안 보이는 알림 (api/retry.ts).
import { useEffect, useState } from 'react';
import { onRetryWaiting } from '../api/retry';
import { ko } from '../i18n/ko';

export function RetryNotice() {
  const [waiting, setWaiting] = useState(0);
  useEffect(() => onRetryWaiting(setWaiting), []);
  if (waiting === 0) return null;
  return (
    <p className="notice notice-info retry-notice" role="status" aria-live="polite">
      {ko.retryWait.waiting}
    </p>
  );
}
