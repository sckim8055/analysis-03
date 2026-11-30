// 분석 여러 개를 서버에 넣고(POST P/analyses) 작업 진행을 지켜본다(GET P/jobs/{id}); 취소는 POST …/cancel.
// 같은 요청은 서버가 같은 실행으로 돌려주므로(다시 계산하지 않음) 요청이 바뀔 때마다 모두 다시 넣어도 된다.
import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../../../api/client';
import type { AnalysisRequest, Job } from '../../../api/types-analysis';

export interface RunSpec {
  key: string;
  /** 분석 id (^[A-Za-z0-9_-]{1,32}$) */
  id: string;
  request: AnalysisRequest;
}

export type RunStatus = 'submitting' | 'queued' | 'running' | 'done' | 'failed' | 'cancelled' | 'error';

export interface RunState {
  key: string;
  status: RunStatus;
  runId?: string;
  jobId?: string;
  progress?: number;
  total?: number | null;
  /** 제출 오류 (ApiError) 또는 작업 오류 (서버 job.error) */
  error?: unknown;
}

export const POLL_MS = 600;

function fromJob(prev: RunState, job: Job): RunState {
  const status: RunStatus =
    job.status === 'done'
      ? 'done'
      : job.status === 'failed'
        ? 'failed'
        : job.status === 'cancelled'
          ? 'cancelled'
          : job.status === 'running'
            ? 'running'
            : 'queued';
  return {
    ...prev,
    status,
    progress: job.progress,
    total: job.total,
    error: job.status === 'failed' ? job.error : undefined,
  };
}

export function isActive(s: RunState | undefined): boolean {
  return s !== undefined && (s.status === 'submitting' || s.status === 'queued' || s.status === 'running');
}

/**
 * specs 가 바뀌면 delay(ms) 뒤에 모두 제출한다 (설정 슬라이더를 움직이는 동안 요청이 쏟아지지 않게).
 * enabled 가 false 이면 아무것도 하지 않는다.
 */
export function useRunSet(
  projectId: string,
  sampleId: string | undefined,
  specs: RunSpec[],
  enabled: boolean,
  delay = 500,
) {
  const [states, setStates] = useState<Record<string, RunState>>({});
  /** 마지막으로 제출한 요청 목록 (지금 specs 와 다르면 아직 제출 전 = 보이는 결과는 옛 요청의 것) */
  const [submittedFor, setSubmittedFor] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);
  const generation = useRef(0);
  const specsKey = JSON.stringify(specs);
  // F7: 제출한 요청과 그 작업 (같은 key 의 요청이 바뀌면 앞 작업을 취소한다)
  const statesRef = useRef(states);
  statesRef.current = states;
  const submittedReq = useRef<Record<string, string>>({});

  useEffect(() => {
    if (!enabled || sampleId === undefined) return;
    const gen = ++generation.current;
    const list = JSON.parse(specsKey) as RunSpec[];
    const timer = setTimeout(() => {
      // 요청이 바뀐(또는 빠진) key 의 진행 중 작업은 취소한다 (같은 요청은 서버가 같은 작업을 돌려주므로 두기)
      const next = Object.fromEntries(list.map((sp) => [sp.key, JSON.stringify(sp.request)]));
      for (const st of Object.values(statesRef.current)) {
        if (!isActive(st) || st.jobId === undefined) continue;
        if (submittedReq.current[st.key] !== undefined && next[st.key] === submittedReq.current[st.key])
          continue;
        void api.cancelJob(projectId, st.jobId).catch(() => undefined);
      }
      submittedReq.current = next;
      setSubmittedFor(specsKey);
      setStates(Object.fromEntries(list.map((s) => [s.key, { key: s.key, status: 'submitting' as const }])));
      for (const spec of list) {
        api
          .submitAnalysis(projectId, sampleId, spec.id, spec.request)
          .then((res) => {
            if (gen !== generation.current) return;
            const base: RunState = {
              key: spec.key,
              status: 'queued',
              runId: res.run_id,
              jobId: res.job_id ?? undefined,
            };
            const st: RunState =
              res.job_id !== null
                ? base
                : {
                    ...base,
                    status: res.status === 'done' ? 'done' : res.status === 'failed' ? 'failed' : 'queued',
                  };
            setStates((prev) => ({ ...prev, [spec.key]: st }));
          })
          .catch((err: unknown) => {
            if (gen !== generation.current) return;
            setStates((prev) => ({ ...prev, [spec.key]: { key: spec.key, status: 'error', error: err } }));
          });
      }
    }, delay);
    return () => clearTimeout(timer);
  }, [projectId, sampleId, specsKey, enabled, delay, nonce]);

  // 진행 중인 작업 지켜보기: 한 차례 물은 뒤 tick 을 올려 다음 차례를 잡는다
  const [tick, setTick] = useState(0);
  const pending = Object.values(states).filter(
    (s) => (s.status === 'queued' || s.status === 'running') && s.jobId,
  );
  const pendingKey = pending.map((s) => `${s.key}:${s.jobId}`).join('|');
  useEffect(() => {
    if (pendingKey === '') return;
    const gen = generation.current;
    const jobs = pendingKey.split('|').map((x) => {
      const [key, jobId] = x.split(':') as [string, string];
      return { key, jobId };
    });
    const timer = setTimeout(() => {
      void Promise.all(
        jobs.map((s) =>
          api
            .getJob(projectId, s.jobId)
            .then((job) => {
              if (gen !== generation.current) return;
              setStates((prev) => {
                const cur = prev[s.key];
                return cur && cur.jobId === job.id ? { ...prev, [s.key]: fromJob(cur, job) } : prev;
              });
            })
            .catch((err: unknown) => {
              if (gen !== generation.current) return;
              setStates((prev) => ({ ...prev, [s.key]: { ...prev[s.key]!, status: 'error', error: err } }));
            }),
        ),
      ).then(() => setTick((t) => t + 1));
    }, POLL_MS);
    return () => clearTimeout(timer);
  }, [pendingKey, projectId, tick]);

  const cancel = useCallback(async () => {
    const active = Object.values(states).filter(
      (s) => (s.status === 'queued' || s.status === 'running') && s.jobId,
    );
    await Promise.all(
      active.map(async (s) => {
        try {
          const job = await api.cancelJob(projectId, s.jobId!);
          setStates((prev) => ({ ...prev, [s.key]: fromJob(prev[s.key]!, job) }));
        } catch (err) {
          setStates((prev) => ({ ...prev, [s.key]: { ...prev[s.key]!, status: 'error', error: err } }));
        }
      }),
    );
  }, [states, projectId]);

  const rerun = useCallback(() => setNonce((n) => n + 1), []);
  const list = Object.values(states);
  const outdated = enabled && submittedFor !== specsKey;
  return {
    states,
    cancel,
    rerun,
    /** 설정이 바뀌어 다시 제출하기를 기다리는 중 */
    outdated,
    anyActive: list.some(isActive),
    allDone: !outdated && specs.length > 0 && specs.every((s) => states[s.key]?.status === 'done'),
  };
}
