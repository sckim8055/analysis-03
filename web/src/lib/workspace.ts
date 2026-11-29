// 프로젝트별 작업 상태 (브라우저 localStorage, 프로젝트 id 별 한 항목).
// API 에 아직 없는 것만 여기 둔다 (보고서의 "API 빈틈" 참고):
// - 지금 작업 중인 스냅숏(head) — API 에 "현재 스냅숏" 표시가 없음
// - 업로드 응답의 원본 파일 정보·역할 제안 — 업로드 목록 조회 API 가 없음
// - head 스냅숏의 점검 결과(issues, small_groups) — 스냅숏 조회 응답에 없음
// - 단계 완료 표시와 확정한 분석 표본 — 서버가 확정 사실을 저장하지 않음
// 토큰·자료 값은 두지 않는다 (점검 결과에 들어 있는 셀 값은 서버 점검 결과 그대로).
import type { ChangeEntry, Issues, SmallGroups, SuggestedRole, UploadInfo } from '../api/types';

export interface StepMark {
  /** 완료 표시 때의 원자료 스냅숏 */
  baseId: string;
  /** 완료 표시 때까지의 변경 작업 수 */
  nOps: number;
  /** 그 작업 목록의 지문 */
  digest: string;
}

export interface ConfirmedSample {
  snapshotId: string;
  n: number;
  sampleHash: string;
  snapshotHash: string;
}

export interface WorkspaceState {
  headSnapshotId?: string;
  upload?: UploadInfo & { encoding: string | null; baseSnapshotId: string };
  suggestedRoles?: Record<string, SuggestedRole>;
  checks?: { snapshotId: string; issues: Issues; small_groups: SmallGroups };
  marks: Partial<Record<1 | 2, StepMark>>;
  sample?: ConfirmedSample;
}

const PREFIX = 'analysis03.ws.';

export function emptyWorkspace(): WorkspaceState {
  return { marks: {} };
}

export function loadWorkspace(projectId: string, storage: Storage = window.localStorage): WorkspaceState {
  try {
    const raw = storage.getItem(PREFIX + projectId);
    if (raw === null) return emptyWorkspace();
    const parsed = JSON.parse(raw) as WorkspaceState;
    return { ...emptyWorkspace(), ...parsed, marks: parsed.marks ?? {} };
  } catch {
    return emptyWorkspace();
  }
}

export function saveWorkspace(
  projectId: string,
  ws: WorkspaceState,
  storage: Storage = window.localStorage,
): void {
  try {
    storage.setItem(PREFIX + projectId, JSON.stringify(ws));
  } catch {
    // 저장 공간이 모자라면 점검 결과를 빼고 다시 시도한다.
    try {
      const { checks: _checks, ...rest } = ws;
      void _checks;
      storage.setItem(PREFIX + projectId, JSON.stringify(rest));
    } catch {
      // 포기 (화면 상태만 유지)
    }
  }
}

export function forgetWorkspace(projectId: string, storage: Storage = window.localStorage): void {
  try {
    storage.removeItem(PREFIX + projectId);
  } catch {
    // 무시
  }
}

/** 키 순서에 상관없는 JSON (지문용). */
export function stableStringify(value: unknown): string {
  if (value === null || typeof value !== 'object') return JSON.stringify(value) ?? 'null';
  if (Array.isArray(value)) return `[${value.map(stableStringify).join(',')}]`;
  const obj = value as Record<string, unknown>;
  return `{${Object.keys(obj)
    .sort()
    .map((k) => `${JSON.stringify(k)}:${stableStringify(obj[k])}`)
    .join(',')}}`;
}

/** FNV-1a 32비트 (보안용이 아닌 변경 감지용 지문). */
export function fnv1a(text: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h.toString(16).padStart(8, '0');
}

/** 변경 작업 목록 앞부분의 지문 (op·params·reason 만; 작업자는 빼고). */
export function opsDigest(entries: readonly ChangeEntry[], n: number): string {
  const ops = entries.slice(0, n).map((e) => ({ op: e.op, params: e.params, reason: e.reason }));
  return fnv1a(stableStringify(ops));
}

export function markFor(baseId: string, entries: readonly ChangeEntry[]): StepMark {
  return { baseId, nOps: entries.length, digest: opsDigest(entries, entries.length) };
}
