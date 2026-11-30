import { describe, expect, it } from 'vitest';
import { ApiError } from '../../../api/client';
import { jobErrorMessage, ko } from '../../../i18n/ko';
import { fx6 } from '../../../test/fixtures-f6';
import { ingestError, isFinal, nextDelay, POLL_FIRST_MS, POLL_MAX_MS } from './ingest';

describe('업로드 읽기 기다리기', () => {
  it('상태 확인 간격은 점점 늘다 멈춘다 (back-off)', () => {
    const seq: number[] = [];
    let d: number | null = null;
    for (let i = 0; i < 10; i += 1) seq.push((d = nextDelay(d)));
    expect(seq[0]).toBe(POLL_FIRST_MS);
    for (let i = 1; i < seq.length; i += 1) expect(seq[i]!).toBeGreaterThanOrEqual(seq[i - 1]!);
    expect(seq.at(-1)).toBe(POLL_MAX_MS);
  });

  it('끝난 상태와 오류 (기록한 상태 응답)', () => {
    expect(isFinal(fx6.uploadStatusPending.body.status)).toBe(false);
    expect(ingestError(fx6.uploadStatusDone.body)).toBeNull();
    const failed = ingestError(fx6.uploadStatusFailed.body)!;
    expect(failed).toBeInstanceOf(ApiError);
    expect([failed.status, failed.code]).toEqual([422, 'too_many_cells']);
    expect(failed.serverMessage).toBe(fx6.uploadStatusFailed.body.error!.message);
    const cancelled = ingestError(fx6.uploadStatusCancelled.body)!;
    expect(cancelled.code).toBe('cancelled');
    expect(ingestError({ ...fx6.uploadStatusPending.body, status: 'missing' })!.code).toBe('upload_missing');
  });

  it('워커의 사고 번호(internal_error)는 500 과 같은 문구', () => {
    const d = {
      ...fx6.uploadStatusFailed.body,
      error: {
        code: 'internal_error',
        message: '내부 오류 (사고 번호 abc123def456)',
        detail: { incident_id: 'abc123def456' },
      },
    };
    const e = ingestError(d)!;
    expect(e.status).toBe(500);
    expect(e.userMessage).toBe(ko.errorUi.internal('abc123def456'));
    // 분석 작업의 job.error (server.worker.error_formatter) 도 같은 문구
    expect(
      jobErrorMessage({
        type: 'KeyError',
        message: '내부 오류 (사고 번호 abc123def456)',
        incident_id: 'abc123def456',
      }),
    ).toBe(ko.errorUi.internal('abc123def456'));
    expect(
      jobErrorMessage({
        type: 'DataprepError',
        code: 'too_many_columns',
        message: 'm',
        detail: { columns: 1001, max_columns: 1000 },
      }),
    ).toBe(ko.errorUi.tooManyColumns('1,001', '1,000'));
  });
});
