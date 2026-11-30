import { describe, expect, it } from 'vitest';
import { f4body } from '../../../test/f4-handlers';
import {
  baseIdOf,
  buildMenu,
  familyOf,
  hasActiveJobs,
  needsRerun,
  pollDelay,
  previousRunId,
  POLL_MAX_MS,
  requestSettings,
  segmentParagraph,
  segmentText,
  serverChangedCells,
  statusFingerprint,
  tableVisible,
} from './logic';
import type { PlanDoc, PlanStatus, RunTables } from '../../../api/types-results';

const plan = f4body<PlanDoc>('plan_get');
const planGroup = f4body<PlanDoc>('plan_get_group');
const done = f4body<PlanStatus>('plan_status_done');

describe('상태 읽기 간격', () => {
  it('진행 중인 작업이 있을 때만 다시 읽는다', () => {
    expect(hasActiveJobs(f4body<PlanStatus>('plan_status_queued'))).toBe(true);
    expect(hasActiveJobs(f4body<PlanStatus>('plan_status_running'))).toBe(true);
    expect(hasActiveJobs(done)).toBe(false);
    expect(hasActiveJobs(f4body<PlanStatus>('plan_status_v2'))).toBe(false); // 취소된 작업은 진행 중이 아님
    expect(hasActiveJobs(undefined)).toBe(false);
  });

  it('바뀐 것이 없으면 간격을 늘리고 상한에서 멈춘다', () => {
    expect(pollDelay(0)).toBe(1000);
    expect(pollDelay(1)).toBeGreaterThan(pollDelay(0));
    expect(pollDelay(3)).toBeGreaterThan(pollDelay(2));
    expect(pollDelay(100)).toBe(POLL_MAX_MS);
    expect(statusFingerprint(done)).not.toBe(statusFingerprint(f4body<PlanStatus>('plan_status_queued')));
  });
});

describe('결과 메뉴 묶음', () => {
  it('요청 종류·모형으로 묶음을 고른다', () => {
    const fam = Object.fromEntries(plan.body.analyses.map((a) => [a.id, familyOf(a)]));
    expect(fam).toMatchObject({
      A001: 'moderated_mediation', // 모형 58
      A002: 'mediation', // 모형 4
      A003: 'moderation', // 모형 1
      S001: 'frequencies',
      S002: 'reliability',
      S008: 'factor',
      S013: 'factor',
      S014: 'descriptives',
      S015: 'normality',
      S016: 'correlations',
    });
  });

  it('끝난 실행만 메뉴에 넣고 집단별 실행은 바탕 분석에 붙인다', () => {
    const menu = buildMenu(plan.body.analyses, done);
    expect(menu.get('mediation')!.map((e) => e.id)).toEqual(['A002']);
    expect(menu.get('reliability')!.length).toBe(6);
    expect(menu.get('group_comparison')).toEqual([]);
    const notRun = buildMenu(plan.body.analyses, f4body<PlanStatus>('plan_status_not_run'));
    expect([...notRun.values()].flat()).toEqual([]);

    const g = buildMenu(planGroup.body.analyses, f4body<PlanStatus>('plan_status_group'));
    const a001 = g.get('moderated_mediation')!.find((e) => e.id === 'A001')!;
    expect(a001.groups.map((x) => x.analysis.id)).toEqual(['A001-g1', 'A001-g2']);
    expect(g.get('group_comparison')!.map((e) => e.id)).toContain('A001');
    expect(g.get('group_comparison')!.map((e) => e.id)).not.toContain('S008'); // 측정 모형 분석은 집단별로 계획하지 않음
    const g1 = planGroup.body.analyses.find((a) => a.id === 'A001-g1')!;
    expect(baseIdOf(g1)).toBe('A001');
  });
});

describe('문단 조각', () => {
  const tables = f4body<RunTables>('tables_A001');
  const p = tables.paragraphs[0]!;

  it('글자를 잃지 않고, 근거 수는 서버 범위 그대로, 기울임은 근거 안에서도 유지', () => {
    const segs = segmentParagraph(p);
    expect(segs.map(segmentText).join('')).toBe(p.text);
    const ev = segs.filter((s) => s.address !== null);
    expect(ev.map((s) => [s.address, segmentText(s)]).slice(0, 4)).toEqual([
      ['options/model', '58'],
      ['bootstrap/resamples/boot', '1000'],
      ['options/conf', '95'],
      ['eq_m1_coefficients/Int_1/coeff', '0.024'],
    ]);
    const pText = ev.find((s) => s.address === 'eq_m1_coefficients/Int_1/p')!;
    expect(segmentText(pText)).toBe('p = .558');
    expect(pText.parts[0]).toEqual({ text: 'p', italic: true });
    expect(segs.some((s) => s.address === null && s.parts.some((r) => r.italic && r.text === 'B'))).toBe(
      true,
    );
  });

  it('코드 포인트 위치로 자른다 (BMP 밖 글자가 있어도 어긋나지 않음)', () => {
    const segs = segmentParagraph({
      text: '😀 r = .5',
      italic: [[2, 3]],
      evidence: [{ address: 'x/y/r', span: [6, 8] }],
    });
    expect(segs.map((s) => [segmentText(s), s.address])).toEqual([
      ['😀 r = ', null],
      ['.5', 'x/y/r'],
    ]);
    expect(segs[0]!.parts).toEqual([
      { text: '😀 ', italic: false },
      { text: 'r', italic: true },
      { text: ' = ', italic: false },
    ]);
  });
});

describe('이전 설정과 비교 (글자 비교)', () => {
  it('신뢰수준을 바꾼 실행: 서버가 compare_to 로 신뢰구간 칸만 changed 로 표시', () => {
    const cmp = f4body<RunTables>('tables_A001_v2_compare').tables;
    const changed = serverChangedCells(cmp);
    expect(changed.size).toBeGreaterThan(0);
    expect(changed.has('s:eq_m1_coefficients/xa/llci')).toBe(true);
    expect(changed.has('s:eq_m1_coefficients/xa/coeff')).toBe(false);
    expect(serverChangedCells(f4body<RunTables>('tables_A001_v2').tables).size).toBe(0);
  });

  it('실행 기록에서 이 실행 바로 앞의 끝난 실행', () => {
    const hist = f4body<{ runs: { run_id: string; finished_at: string | null; is_current: boolean }[] }>(
      'plan_runs_A001',
    );
    const current = hist.runs.find((r) => r.is_current)!;
    const prev = previousRunId(hist.runs, current.run_id);
    expect(prev).not.toBeNull();
    expect(prev).not.toBe(current.run_id);
    expect(
      previousRunId(
        hist.runs.filter((r) => r.run_id === current.run_id),
        current.run_id,
      ),
    ).toBeNull();
  });
});

describe('출력 묶음·계획 설정·재실행', () => {
  it('묶음 없는 표는 늘 보이고, 묶음이 모두 꺼진 표만 숨긴다', () => {
    expect(tableVisible({ blocks: [] }, new Set(['direct']))).toBe(true);
    expect(tableVisible({ blocks: ['direct'] }, new Set(['direct']))).toBe(false);
    expect(tableVisible({ blocks: ['direct', 'total'] }, new Set(['direct']))).toBe(true);
  });

  it('저장된 설정에서 서버가 채운 키를 뺀다', () => {
    const s = requestSettings(planGroup.body.settings);
    expect(s).not.toHaveProperty('project_seed');
    expect(s).not.toHaveProperty('comparison_sizes');
    expect(s).toMatchObject({ boot: 1000, comparison_group: 'gender', comparison_codes: [1, 2] });
  });

  it('낡음·취소된 실행은 다시 실행 대상', () => {
    const v2 = f4body<PlanStatus>('plan_status_v2');
    expect(needsRerun(v2.analyses.find((a) => a.id === 'A002')!)).toBe(true); // 취소됨
    expect(needsRerun(v2.analyses.find((a) => a.id === 'A001')!)).toBe(false);
    // 수동 판정은 실행을 낡게 하지 않는다 (T-41 verdicts 문서)
    const after = f4body<PlanStatus>('plan_status_after_override');
    expect(after.plan_outdated).toEqual([]);
    expect(after.analyses.some((a) => a.stale)).toBe(false);
  });
});
