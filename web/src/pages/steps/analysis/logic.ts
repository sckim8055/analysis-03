// 8·9단계 화면 도우미 (순수 함수). 통계를 계산·반올림·형식화하지 않는다:
// 분석을 메뉴 묶음으로 나누고, 서버 문단의 글자 범위를 조각으로 자르고, 표 칸 글자를 문자열로 비교하고,
// 상태 읽기 간격을 정한다.
import type {
  AnalysisGroup,
  Paragraph,
  PlanAnalysis,
  PlanSettingsBody,
  PlanStatus,
  PlanStatusItem,
  RenderedTable,
} from '../../../api/types-results';

// ---------------------------------------------------------------------------
// 상태 읽기 간격 (지수 back-off)
// ---------------------------------------------------------------------------

export const POLL_MIN_MS = 1000;
export const POLL_MAX_MS = 15000;
export const POLL_FACTOR = 1.6;

/** 진행 중인 작업이 있는지 (기다림·실행 중). 없으면 상태를 다시 읽지 않는다. */
export function hasActiveJobs(status: PlanStatus | undefined): boolean {
  return (status?.analyses ?? []).some(
    (a) => a.job !== null && (a.job.status === 'queued' || a.job.status === 'running'),
  );
}

/** 바뀐 것 없이 n 번째로 다시 읽을 때의 간격 (ms). */
export function pollDelay(unchanged: number): number {
  const n = Math.max(0, unchanged);
  return Math.min(POLL_MAX_MS, POLL_MIN_MS * POLL_FACTOR ** n);
}

/** 상태 지문: 진행률·상태가 바뀌었는지 보는 데만 쓴다. */
export function statusFingerprint(status: PlanStatus | undefined): string {
  return (status?.analyses ?? [])
    .map((a) => `${a.id}:${a.status}:${a.run_id ?? ''}:${a.job?.status ?? ''}:${a.job?.progress ?? ''}`)
    .join('|');
}

// ---------------------------------------------------------------------------
// 결과 메뉴 묶음 (plan 4.8)
// ---------------------------------------------------------------------------

export const FAMILIES = [
  'frequencies',
  'reliability',
  'normality',
  'correlations',
  'ttest',
  'anova',
  'crosstabs',
  'regression',
  'mediation',
  'moderation',
  'moderated_mediation',
  'group_comparison',
  'descriptives',
  'factor',
] as const;
export type Family = (typeof FAMILIES)[number];

const MEDIATION_MODELS = new Set([4, 6]);
const MODERATION_MODELS = new Set([1, 2, 3]);

/** 분석 요청 종류·모형으로 메뉴 묶음을 고른다. 집단별 실행이 있는 분석은 "집단 비교" 에도 들어간다. */
export function familyOf(a: Pick<PlanAnalysis, 'request'>): Family {
  const t = a.request.type;
  switch (t) {
    case 'frequencies':
      return 'frequencies';
    case 'reliability':
      return 'reliability';
    case 'examine':
      return 'normality';
    case 'correlations':
      return 'correlations';
    case 'ttest_independent':
    case 'ttest_paired':
      return 'ttest';
    case 'oneway':
      return 'anova';
    case 'crosstabs':
      return 'crosstabs';
    case 'regression':
      return 'regression';
    case 'baron_kenny':
      return 'mediation';
    case 'moderated_regression':
      return 'moderation';
    case 'descriptives':
      return 'descriptives';
    case 'factor':
    case 'harman':
      return 'factor';
    case 'process': {
      const m = typeof a.request.model === 'number' ? a.request.model : 0;
      if (MEDIATION_MODELS.has(m)) return 'mediation';
      if (MODERATION_MODELS.has(m)) return 'moderation';
      return 'moderated_mediation';
    }
    default:
      return 'regression';
  }
}

export interface MenuEntry {
  /** 전체 표본 분석 id */
  id: string;
  analysis: PlanAnalysis;
  status: PlanStatusItem | undefined;
  /** 집단별 분석 (계획 순서) */
  groups: { analysis: PlanAnalysis; status: PlanStatusItem | undefined }[];
}

/** 집단별 분석의 바탕 분석 id ("A001-g1" → "A001"; 계획의 base 가 있으면 그것). */
export function baseIdOf(a: PlanAnalysis): string {
  if (a.group === null) return a.id;
  if (typeof a.base === 'string' && a.base.length > 0) return a.base;
  const i = a.id.lastIndexOf('-g');
  return i > 0 ? a.id.slice(0, i) : a.id;
}

/** 메뉴: 묶음별로 끝난 실행이 있는 분석. 집단 비교 묶음은 집단별 실행이 끝난 분석. */
export function buildMenu(
  analyses: readonly PlanAnalysis[],
  status: PlanStatus | undefined,
): Map<Family, MenuEntry[]> {
  const byId = new Map((status?.analyses ?? []).map((s) => [s.id, s]));
  const entries = new Map<string, MenuEntry>();
  for (const a of analyses) {
    if (a.group !== null) continue;
    entries.set(a.id, { id: a.id, analysis: a, status: byId.get(a.id), groups: [] });
  }
  for (const a of analyses) {
    if (a.group === null) continue;
    entries.get(baseIdOf(a))?.groups.push({ analysis: a, status: byId.get(a.id) });
  }
  const finished = (s: PlanStatusItem | undefined) =>
    s !== undefined && s.status === 'done' && s.run_id !== null;
  const menu = new Map<Family, MenuEntry[]>();
  for (const f of FAMILIES) menu.set(f, []);
  for (const e of entries.values()) {
    if (finished(e.status)) menu.get(familyOf(e.analysis))!.push(e);
    if (e.groups.some((g) => finished(g.status))) menu.get('group_comparison')!.push(e);
  }
  return menu;
}

/** 분석의 표시 이름에 쓸 변수 목록 (요청의 변수 이름 그대로). */
export function analysisVariables(a: PlanAnalysis): string {
  const r = a.request;
  const parts: string[] = [];
  const add = (v: unknown) => {
    if (typeof v === 'string' && v.length > 0) parts.push(v);
    else if (Array.isArray(v)) for (const x of v) if (typeof x === 'string') parts.push(x);
  };
  if (r.type === 'process' || r.type === 'baron_kenny') {
    add(r.x);
    add(r.m);
    add(r.w);
    add(r.z);
    add(r.y);
  } else if (typeof r.scale_name === 'string') {
    add(r.scale_name);
  } else {
    add(r.variables);
    add(r.dv);
  }
  return parts.join(', ');
}

export function groupKey(g: AnalysisGroup | null): string {
  return g === null ? '' : `${g.variable}=${String(g.value)}`;
}

// ---------------------------------------------------------------------------
// 문단 조각 (기울임 범위·근거 수 범위)
// ---------------------------------------------------------------------------

export interface Run {
  text: string;
  italic: boolean;
}

export interface Segment {
  /** 기울임 여부로 나눈 글자 묶음 */
  parts: Run[];
  /** 이 조각이 근거 수이면 그 셀 주소 */
  address: string | null;
  /** 같은 근거의 조각 번호 (paragraph.evidence 의 색인) */
  evidence: number | null;
}

/** 조각의 글자 전체 */
export function segmentText(s: Segment): string {
  return s.parts.map((r) => r.text).join('');
}

/**
 * 서버 문단을 조각으로 나눈다: 근거 수 범위마다 한 조각(그 안은 기울임 여부로 다시 나눔).
 * 범위는 서버(파이썬) 문자열 색인 = 코드 포인트 위치, 끝은 포함하지 않음.
 */
export function segmentParagraph(p: Paragraph): Segment[] {
  const chars = Array.from(p.text);
  const italic = new Array<boolean>(chars.length).fill(false);
  const ev = new Array<number | null>(chars.length).fill(null);
  for (const [s, e] of p.italic)
    for (let i = Math.max(0, s); i < Math.min(e, chars.length); i += 1) italic[i] = true;
  p.evidence.forEach((r, k) => {
    const [s, e] = r.span;
    for (let i = Math.max(0, s); i < Math.min(e, chars.length); i += 1) if (ev[i] === null) ev[i] = k;
  });
  const out: Segment[] = [];
  for (let i = 0; i < chars.length; i += 1) {
    const k = ev[i] ?? null;
    let seg = out[out.length - 1];
    if (!seg || seg.evidence !== k) {
      seg = { parts: [], evidence: k, address: k === null ? null : p.evidence[k]!.address };
      out.push(seg);
    }
    const last = seg.parts[seg.parts.length - 1];
    if (last && last.italic === italic[i]) last.text += chars[i];
    else seg.parts.push({ text: chars[i]!, italic: italic[i]! });
  }
  return out;
}

/** 표에 있는 셀 주소 (근거 연결은 표에 실제로 있는 주소만). */
export function tableAddresses(tables: readonly RenderedTable[]): Set<string> {
  const out = new Set<string>();
  for (const t of tables) for (const row of t.rows) for (const c of row) if (c.source) out.add(c.source);
  return out;
}

// ---------------------------------------------------------------------------
// 이전 설정과 비교 (글자 비교만)
// ---------------------------------------------------------------------------

function cellKey(tableIndex: number, title: string, r: number, c: number, source: string | null): string {
  return source ? `s:${source}` : `p:${tableIndex}:${title}:${r}:${c}`;
}

/** 서버가 ?compare_to= 응답에서 changed: true 로 표시한 칸의 키 (화면은 비교하지 않음). */
export function serverChangedCells(tables: readonly RenderedTable[]): Set<string> {
  const out = new Set<string>();
  tables.forEach((t, ti) =>
    t.rows.forEach((row, r) =>
      row.forEach((c, ci) => {
        if (c.changed === true) out.add(cellKey(ti, t.title, r, ci, c.source));
      }),
    ),
  );
  return out;
}

/** 실행 기록(GET P/plan/runs)에서 이 실행 바로 앞에 끝난 같은 분석 id 의 실행 (없으면 null). */
export function previousRunId(
  runs: readonly { run_id: string; finished_at: string | null }[],
  runId: string,
): string | null {
  const done = runs.filter((r) => r.finished_at !== null);
  const me = done.find((r) => r.run_id === runId);
  const older = done
    .filter((r) => r.run_id !== runId && (me === undefined || r.finished_at! <= me.finished_at!))
    .sort((a, b) => (a.finished_at! < b.finished_at! ? 1 : a.finished_at! > b.finished_at! ? -1 : 0));
  return older[0]?.run_id ?? null;
}

export { cellKey };

// ---------------------------------------------------------------------------
// 출력 묶음 보이기·숨기기 (서버가 정한 묶음만)
// ---------------------------------------------------------------------------

/** 표가 보이는지: 묶음이 없는 표는 언제나, 있는 표는 켠 묶음이 하나라도 있으면. */
export function tableVisible(t: Pick<RenderedTable, 'blocks'>, hidden: ReadonlySet<string>): boolean {
  return t.blocks.length === 0 || t.blocks.some((b) => !hidden.has(b));
}

// ---------------------------------------------------------------------------
// 계획 설정
// ---------------------------------------------------------------------------

/** 서버가 채우는 키 (요청 본문에 넣으면 거부됨) */
const SERVER_FILLED = new Set(['project_seed', 'comparison_sizes']);
/** POST /plan 본문 settings 의 키 (7·8단계와 위 막대가 함께 씀) */
export const PLAN_SETTING_KEYS = [
  'unit',
  'sub_factor_entry',
  'mediation_criterion',
  'boot',
  'conf',
  'moments',
  'center',
  'comparison_group',
  'comparison_codes',
  'efa_scope',
  'efa_extraction',
  'efa_mineigen',
  'group_efa',
  'multicategorical',
] as const satisfies readonly (keyof PlanSettingsBody)[];
const BODY_KEYS = new Set<string>(PLAN_SETTING_KEYS);

/** 저장된 계획의 설정 → POST /plan 본문의 settings (서버가 채운 키는 뺀다). */
export function requestSettings(stored: Record<string, unknown> | undefined): Partial<PlanSettingsBody> {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(stored ?? {})) {
    if (SERVER_FILLED.has(k) || !BODY_KEYS.has(k)) continue;
    out[k] = v;
  }
  return out as Partial<PlanSettingsBody>;
}

/** 다시 실행해야 하는 분석이 있는지 (낡음·취소·실패). */
export function needsRerun(item: PlanStatusItem): boolean {
  if (item.stale) return true;
  if (item.status === 'failed') return true;
  return item.status === 'pending' && item.job !== null && ['cancelled', 'failed'].includes(item.job.status);
}
