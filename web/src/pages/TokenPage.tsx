import { ko } from '../i18n/ko';

/** 토큰이 없거나 맞지 않을 때의 안내 화면. */
export function TokenPage({ kind }: { kind: 'missing' | 'invalid' }) {
  return (
    <main className="token-page">
      <h1>{kind === 'missing' ? ko.token.missingTitle : ko.token.invalidTitle}</h1>
      <p>{kind === 'missing' ? ko.token.missingBody : ko.token.invalidBody}</p>
      <ol>
        <li>{ko.token.missingStep1}</li>
        <li>{ko.token.missingStep2}</li>
        <li>{ko.token.missingStep3}</li>
      </ol>
    </main>
  );
}
