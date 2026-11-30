// 업로드 읽기(ingest) 기다리기 (T-43). POST P/uploads 가 202 를 주면 GET P/uploads/{id} 를 점점 길게 쉬며 다시 읽어
// 끝날 때까지 상태를 알린다. 실패하면 서버의 오류 코드·메시지·detail 그대로 ApiError 로 바꾼다.
import { ApiError, api } from '../../../api/client';
import type { UploadResult } from '../../../api/types';
import type { UploadDetail, UploadStatus } from '../../../api/types-workspace';

export const POLL_FIRST_MS = 300;
export const POLL_MAX_MS = 4000;
const POLL_FACTOR = 1.6;

/** 다음 쉬는 시간 (밀리초 정수; 처음 POLL_FIRST_MS, 곱해 가다 POLL_MAX_MS 에서 멈춤). */
export function nextDelay(previous: number | null): number {
  if (previous === null) return POLL_FIRST_MS;
  return Math.min(POLL_MAX_MS, Math.floor(previous * POLL_FACTOR));
}

const FINAL: readonly string[] = ['done', 'failed', 'cancelled', 'missing'];

export function isFinal(status: string): boolean {
  return FINAL.includes(status);
}

/** 끝난 읽기 상태의 오류 (done 이면 null). */
export function ingestError(d: UploadDetail): ApiError | null {
  if (d.status === 'done') {
    return d.snapshot === null || d.structure === null ? new ApiError(0, 'upload_missing') : null;
  }
  if (d.error) {
    const status = d.error.code === 'internal_error' ? 500 : d.error.code === 'cancelled' ? 0 : 422;
    return new ApiError(status, d.error.code, d.error.message, d.error.detail ?? {});
  }
  return new ApiError(0, d.status === 'cancelled' ? 'cancelled' : 'upload_missing');
}

function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('aborted', 'AbortError'));
      return;
    }
    const t = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    function onAbort() {
      clearTimeout(t);
      reject(new DOMException('aborted', 'AbortError'));
    }
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

export interface WaitOptions {
  signal?: AbortSignal;
  /** 상태가 바뀔 때마다 (queued → running …) */
  onStatus?: (status: UploadStatus) => void;
}

/** 읽기가 끝날 때까지 기다려 201 과 같은 본문을 돌려준다 (실패·취소는 ApiError 를 던짐). */
export async function waitForIngest(
  pid: string,
  uploadId: string,
  opts: WaitOptions = {},
): Promise<UploadResult> {
  let delay: number | null = null;
  for (;;) {
    delay = nextDelay(delay);
    await sleep(delay, opts.signal);
    const d = await api.getUpload(pid, uploadId, opts.signal);
    opts.onStatus?.(d.status as UploadStatus);
    if (!isFinal(d.status)) continue;
    const err = ingestError(d);
    if (err !== null) throw err;
    return d as UploadResult;
  }
}
