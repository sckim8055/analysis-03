import { canRetrySession, retrySession } from '../api/session';
import type { SessionPhase } from '../api/token';
import { Button } from '../components/Button';
import { ko } from '../i18n/ko';

export type TokenPageKind = Exclude<SessionPhase, 'ready'> | 'invalid';

/** 시작 흐름 안내 화면: 실행 코드 교환 중, 코드·토큰 없음, 코드 거절(서버 다시 시작), 토큰 거절, 연결 실패. */
export function TokenPage({ kind }: { kind: TokenPageKind }) {
  if (kind === 'pending') {
    return (
      <main className="token-page" aria-busy="true">
        <h1>{ko.token.pendingTitle}</h1>
        <p role="status">{ko.token.pendingBody}</p>
      </main>
    );
  }
  const text = ko.token.pages[kind];
  const restart = kind === 'launch_invalid' || kind === 'invalid';
  return (
    <main className="token-page">
      <h1>{text.title}</h1>
      <p>{text.body}</p>
      <ol>
        {(restart ? ko.token.restartSteps : ko.token.openSteps).map((s) => (
          <li key={s}>{s}</li>
        ))}
      </ol>
      {kind === 'launch_failed' && canRetrySession() ? (
        <Button variant="primary" onClick={() => void retrySession()}>
          {ko.common.retry}
        </Button>
      ) : null}
    </main>
  );
}
