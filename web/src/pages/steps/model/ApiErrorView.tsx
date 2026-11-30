// 6·7단계 API 오류 표시: 이 단계의 오류 코드는 이 단계 문구로, 나머지는 공통 ErrorNotice 로.
import { ApiError } from '../../../api/client';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { ko } from '../../../i18n/ko';
import type { GraphError } from '../../../api/types-model';

export function ApiErrorView({ error }: { error: unknown }) {
  if (error === null || error === undefined) return null;
  const text = error instanceof ApiError ? ko.model.apiErrors[error.code] : undefined;
  if (!(error instanceof ApiError) || text === undefined) return <ErrorNotice error={error} />;
  const problem = detailProblem(error);
  return (
    <div className="notice notice-danger" role="alert">
      <div>{text}</div>
      <div className="notice-meta">
        <span>
          {ko.errorUi.codeLabel}: <code>{error.code}</code>
        </span>
        {error.serverMessage ? (
          <span>
            {ko.errorUi.serverSaid}: {error.serverMessage}
          </span>
        ) : null}
        {problem ? <span>{problem}</span> : null}
      </div>
    </div>
  );
}

function detailProblem(err: ApiError): string | null {
  const d = err.detail;
  if (typeof d === 'object' && d !== null && 'problem' in d) {
    const p = (d as { problem: unknown }).problem;
    return typeof p === 'string' ? p : null;
  }
  return null;
}

/** 422 invalid_model 의 detail.errors (구조 오류 목록). */
export function graphErrorsOf(err: unknown): GraphError[] {
  if (!(err instanceof ApiError) || err.code !== 'invalid_model') return [];
  const d = err.detail;
  if (typeof d !== 'object' || d === null || !('errors' in d)) return [];
  const errors = (d as { errors: unknown }).errors;
  return Array.isArray(errors) ? (errors as GraphError[]) : [];
}
