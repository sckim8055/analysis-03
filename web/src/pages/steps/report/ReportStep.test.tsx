import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ko } from '../../../i18n/ko';
import { f4, f4body, setF4 } from '../../../test/f4-handlers';
import { capture, renderStep, resetF4State, stopCapture } from '../analysis/f4-test-utils';
import type { PlanStatus } from '../../../api/types-results';
import type { Workspace } from '../../../api/types-workspace';

beforeEach(() => resetF4State());
afterEach(() => stopCapture());

describe('9단계 보고서·내보내기', () => {
  it('모든 분석이 끝났으면 확인 안내, 보고서 docx 는 서버 파일 이름으로 저장하고 빠진 분석 수를 보인다', async () => {
    const seen = capture();
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    renderStep('report');
    expect(await screen.findByRole('heading', { name: ko.report.title })).toBeTruthy();
    expect(await screen.findByText(ko.report.noticeOk)).toBeTruthy();
    fireEvent.click(screen.getByRole('checkbox', { name: ko.report.sections.measurement! }));
    fireEvent.change(screen.getByLabelText(ko.report.chapter), { target: { value: '4' } });
    fireEvent.click(screen.getByRole('button', { name: ko.report.reportDocx }));
    expect(await screen.findByText(/analysis03-report-\d{8}-\d{6}\.docx/)).toBeTruthy();
    expect(screen.getByTestId('report-missing-header').textContent).toBe(ko.report.missingHeader('0'));
    const a = click.mock.contexts[0] as HTMLAnchorElement;
    expect(a.download).toMatch(/^analysis03-report-\d{8}-\d{6}\.docx$/);
    const post = seen.find((r) => r.path.endsWith('/exports/report.docx'))!;
    await waitFor(() =>
      expect(post.body).toEqual({
        sections: ['sample', 'descriptives', 'hypotheses', 'summary'],
        chapter: 4,
      }),
    );
  });

  it('빠지거나 낡은 실행을 내보내기 전에 알린다 (서버 계획 상태)', async () => {
    setF4({ status: 'plan_status_stale', report: 'export_report_stale' });
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    renderStep('report');
    const box = await screen.findByTestId('report-missing');
    const n = f4body<PlanStatus>('plan_status_stale').analyses.filter(
      (a) => a.stale || a.status !== 'done',
    ).length;
    expect(box.textContent).toContain(ko.report.noticeMissing(String(n)));
    expect(box.textContent).toContain(ko.report.planOutdated(ko.analysis.sources.mapping!));
    const st = f4body<PlanStatus>('plan_status_stale').analyses.find((a) => a.stale)!;
    const reasons = st.stale_reasons.map((r) => ko.analysis.staleReasons[r] ?? r).join(', ');
    expect(box.textContent).toContain(`${ko.analysis.staleLabel} (${reasons})`);
    // 낡은 실행은 표 내보내기에서 고를 수 없음
    expect(screen.getByText(ko.report.needRuns)).toBeTruthy();
    expect((screen.getByRole('button', { name: ko.report.tablesDocx }) as HTMLButtonElement).disabled).toBe(
      true,
    );
    // 보고서는 내보낼 수 있고, 서버가 머리글로 빠진 분석 수를 알린다
    fireEvent.click(screen.getByRole('button', { name: ko.report.reportDocx }));
    const missing = (f4('export_report_stale') as unknown as { headers: Record<string, string> }).headers[
      'x-report-missing'
    ]!;
    expect((await screen.findByTestId('report-missing-header')).textContent).toBe(
      ko.report.missingHeader(missing),
    );
  });

  it('취소된 분석은 취소됨으로 알린다', async () => {
    setF4({ status: 'plan_status_v2' });
    renderStep('report');
    const box = await screen.findByTestId('report-missing');
    expect(within(box).getByText(/^A002 · /).textContent).toContain(ko.analysis.statuses.cancelled);
  });

  it('고른 실행의 표·재현 패키지·단계별 데이터', async () => {
    const seen = capture();
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    renderStep('report');
    await screen.findByText(ko.report.noticeOk);
    fireEvent.click(screen.getByRole('button', { name: ko.report.selectNone }));
    fireEvent.click(screen.getByRole('checkbox', { name: /^S002 · / }));
    fireEvent.click(screen.getByRole('button', { name: ko.report.tablesXlsx }));
    expect(await screen.findByText(/analysis03-tables-\d{8}-\d{6}\.xlsx/)).toBeTruthy();
    const s002 = f4body<PlanStatus>('plan_status_done').analyses.find((a) => a.id === 'S002')!.run_id;
    await waitFor(() =>
      expect(seen.find((r) => r.path.endsWith('/exports/tables.xlsx'))?.body).toEqual({ run_ids: [s002] }),
    );

    expect(screen.getByText(ko.report.reproHint)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: ko.report.reproSelected }));
    expect(await screen.findByText(/analysis03-repro-\d{8}-\d{6}\.zip/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: ko.report.reproPlan }));
    expect(await screen.findByText(/analysis03-plan-repro-\d{8}-\d{6}\.zip/)).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: ko.report.stepData }));
    expect(await screen.findByText(/analysis03-step1-\d{8}-\d{6}\.xlsx/)).toBeTruthy();
    const sid = f4body<Workspace>('workspace_done').confirmed_sample!.snapshot_id;
    expect(seen.some((r) => r.method === 'GET' && r.path.endsWith(`/snapshots/${sid}/export.xlsx`))).toBe(
      true,
    );
  });

  it('부분을 하나도 고르지 않으면 보고서를 내보낼 수 없다', async () => {
    renderStep('report');
    await screen.findByText(ko.report.noticeOk);
    for (const s of Object.values(ko.report.sections))
      fireEvent.click(screen.getByRole('checkbox', { name: s }));
    expect(screen.getByText(ko.report.needSection)).toBeTruthy();
    expect((screen.getByRole('button', { name: ko.report.reportDocx }) as HTMLButtonElement).disabled).toBe(
      true,
    );
  });

  it('서버 오류는 한국어 문구와 코드로 (끝난 실행 없음)', async () => {
    const { http, HttpResponse } = await import('msw');
    const { server } = await import('../../../test/server');
    server.use(
      http.post('http://localhost:3000/api/v1/projects/:pid/exports/plan-repro.zip', () =>
        HttpResponse.json(f4body('export_plan_repro_none'), { status: 409 }),
      ),
    );
    renderStep('report');
    await screen.findByText(ko.report.noticeOk);
    fireEvent.click(screen.getByRole('button', { name: ko.report.reproPlan }));
    expect((await screen.findByRole('alert')).textContent).toContain(ko.analysis.errors.no_finished_runs);
  });

  it('9단계 완료 표시 (PUT workspace)', async () => {
    const seen = capture();
    renderStep('report');
    fireEvent.click(await screen.findByRole('button', { name: ko.report.markDone }));
    expect(await screen.findByText(ko.report.marked)).toBeTruthy();
    const put = seen.find((r) => r.method === 'PUT' && r.path.endsWith('/workspace'))!;
    await waitFor(() => expect(put.body).toEqual({ steps: { '9': { done: true } } }));
  });
});
