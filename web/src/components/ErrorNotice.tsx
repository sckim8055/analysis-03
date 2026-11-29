import { ApiError } from '../api/client';
import { ko } from '../i18n/ko';

/** API 오류 표시: 한국어 문구 + 코드 + 서버 메시지(텍스트). 토큰·머리글은 담지 않는다. */
export function ErrorNotice({ error }: { error: unknown }) {
  if (error === null || error === undefined) return null;
  const api = error instanceof ApiError ? error : null;
  return (
    <div className="notice notice-danger" role="alert">
      <div>{api ? api.userMessage : ko.errorUi.unknown('client_error')}</div>
      {api ? (
        <div className="notice-meta">
          <span>
            {ko.errorUi.codeLabel}: <code>{api.code}</code>
          </span>
          {api.serverMessage ? (
            <span>
              {ko.errorUi.serverSaid}: {api.serverMessage}
            </span>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
