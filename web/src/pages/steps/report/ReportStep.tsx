// 9단계 보고서·내보내기 (plan 7.3): 내보내기 전 안내(서버 계획 상태의 빠진·낡은 실행), 전체 보고서
// docx/xlsx(부분 고르기), 고른 실행의 표 docx/xlsx, 재현 패키지, 단계별 데이터 엑셀. 파일은 blob 으로 받고
// 서버가 준 파일 이름으로 저장한다.
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { api, type Download } from '../../../api/client';
import { Button } from '../../../components/Button';
import { Field } from '../../../components/Field';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { displayCell, parseStrictNumber } from '../../../lib/cells';
import { formatCount } from '../../../lib/counts';
import { saveDownload } from '../../../lib/download';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { f4api, type ExportResult } from '../analysis/api';
import { ServerStepState } from '../analysis/AnalysisStep';
import { f4k, useMeta, usePlanDoc, usePlanStatus, useServerWorkspace } from '../analysis/hooks';
import { analysisVariables } from '../analysis/logic';
import { F4Error } from '../analysis/parts';
import type { ReportSection } from '../analysis/types';
import '../analysis/analysis.css';

const DEFAULT_SECTIONS: ReportSection[] = ['sample', 'measurement', 'descriptives', 'hypotheses', 'summary'];

function useDownload(onDone?: (r: Download & Partial<ExportResult>) => void) {
  const toast = useToast();
  return useMutation({
    mutationFn: (fn: () => Promise<Download & Partial<ExportResult>>) => fn(),
    onSuccess: (r) => {
      saveDownload(r);
      toast.show(ko.report.downloaded(r.filename), 'ok');
      onDone?.(r);
    },
  });
}

export function ReportStep() {
  const { project } = useWorkspace();
  const pid = project.id;
  const qc = useQueryClient();
  const toast = useToast();
  const meta = useMeta();
  const ws = useServerWorkspace(pid);
  const plan = usePlanDoc(pid);
  const status = usePlanStatus(pid, plan.data !== null && plan.data !== undefined);
  const st = status.data ?? undefined;
  const analyses = plan.data?.body.analyses ?? [];

  const missing = (st?.analyses ?? []).filter((a) => a.status !== 'done' || a.stale);
  const finished = (st?.analyses ?? []).filter((a) => a.status === 'done' && !a.stale && a.run_id !== null);

  const sectionKeys = (meta.data?.report_sections ?? DEFAULT_SECTIONS) as ReportSection[];
  const [sections, setSections] = useState<Set<ReportSection>>(() => new Set(DEFAULT_SECTIONS));
  const [chapter, setChapter] = useState('');
  const chapterNum = chapter.trim() === '' ? null : parseStrictNumber(chapter);
  const chapterError =
    chapter.trim() !== '' && (chapterNum === null || !Number.isInteger(chapterNum) || chapterNum < 1)
      ? ko.report.chapterInvalid
      : undefined;
  const [reportMissing, setReportMissing] = useState<string | null>(null);

  const [picked, setPicked] = useState<Set<string> | null>(null);
  const selected = useMemo(() => picked ?? new Set(finished.map((a) => a.run_id!)), [picked, finished]);
  const runIds = finished.map((a) => a.run_id!).filter((r) => selected.has(r));

  const report = useDownload((r) => setReportMissing(r.missing ?? null));
  const other = useDownload();
  const mark = useMutation({
    mutationFn: (done: boolean) => f4api.markStep(pid, '9', done),
    onSuccess: async (_w, done) => {
      toast.show(done ? ko.report.marked : ko.report.unmarked, 'ok');
      await qc.invalidateQueries({ queryKey: f4k.workspace(pid) });
    },
  });

  const reportBody = () => ({
    sections: sectionKeys.filter((s) => sections.has(s)),
    chapter: chapterNum,
  });
  const canReport = sections.size > 0 && chapterError === undefined && plan.data !== null;
  const sampleId = ws.data?.confirmed_sample?.snapshot_id;
  const marked = ws.data?.steps.find((s) => s.step === 9)?.marked_done ?? false;
  const outdated = st?.plan_outdated ?? [];
  const busy = report.isPending || other.isPending;

  return (
    <section className="step report-step">
      <h1>{ko.report.title}</h1>
      <ServerStepState pid={pid} step={9} />

      <section aria-labelledby="rep-notice" className="report-block">
        <h2 id="rep-notice">{ko.report.noticeTitle}</h2>
        {plan.isLoading || status.isLoading ? <p className="muted">{ko.common.loading}</p> : null}
        {plan.error ? <F4Error error={plan.error} /> : null}
        {status.error ? <F4Error error={status.error} /> : null}
        {plan.data === null ? <p className="notice notice-warn">{ko.report.noticeNoPlan}</p> : null}
        {st ? (
          missing.length === 0 && outdated.length === 0 ? (
            <p className="notice notice-ok">{ko.report.noticeOk}</p>
          ) : (
            <div className="notice notice-warn" data-testid="report-missing">
              {outdated.length > 0 ? (
                <p>{ko.report.planOutdated(outdated.map((s) => ko.analysis.sources[s] ?? s).join(', '))}</p>
              ) : null}
              <p>{ko.report.noticeMissing(formatCount(missing.length))}</p>
              <ul>
                {missing.map((a) => {
                  const pa = analyses.find((x) => x.id === a.id);
                  const why = a.stale
                    ? `${ko.analysis.staleLabel} (${a.stale_reasons.map((r) => ko.analysis.staleReasons[r] ?? r).join(', ')})`
                    : (ko.analysis.statuses[a.job?.status === 'cancelled' ? 'cancelled' : a.status] ??
                      a.status);
                  return (
                    <li key={a.id}>
                      {a.id} · {ko.analysis.purposes[a.purpose] ?? a.purpose}
                      {pa ? ` (${analysisVariables(pa)})` : ''}: {why}
                    </li>
                  );
                })}
              </ul>
            </div>
          )
        ) : null}
      </section>

      <section aria-labelledby="rep-report" className="report-block">
        <h2 id="rep-report">{ko.report.reportTitle}</h2>
        <fieldset>
          <legend>{ko.report.sectionsLabel}</legend>
          {sectionKeys.map((s) => (
            <label key={s} className="check">
              <input
                type="checkbox"
                checked={sections.has(s)}
                onChange={(e) =>
                  setSections((xs) => {
                    const n = new Set(xs);
                    if (e.target.checked) n.add(s);
                    else n.delete(s);
                    return n;
                  })
                }
              />
              {ko.report.sections[s] ?? s}
            </label>
          ))}
        </fieldset>
        {sections.size === 0 ? <p className="field-hint">{ko.report.needSection}</p> : null}
        <Field label={ko.report.chapter} error={chapterError}>
          {(c) => (
            <input
              {...c}
              inputMode="numeric"
              size={4}
              value={chapter}
              onChange={(e) => setChapter(e.target.value)}
            />
          )}
        </Field>
        <div className="button-row">
          <Button
            variant="primary"
            disabled={!canReport || busy}
            onClick={() => report.mutate(() => f4api.exportReport(pid, 'docx', reportBody()))}
          >
            {ko.report.reportDocx}
          </Button>
          <Button
            disabled={!canReport || busy}
            onClick={() => report.mutate(() => f4api.exportReport(pid, 'xlsx', reportBody()))}
          >
            {ko.report.reportXlsx}
          </Button>
        </div>
        {reportMissing !== null ? (
          <p className="muted" role="status" data-testid="report-missing-header">
            {ko.report.missingHeader(reportMissing)}
          </p>
        ) : null}
        {report.error ? <F4Error error={report.error} /> : null}
      </section>

      <section aria-labelledby="rep-tables" className="report-block">
        <h2 id="rep-tables">{ko.report.tablesTitle}</h2>
        <p className="muted">{ko.report.tablesHint}</p>
        <div className="button-row">
          <Button variant="ghost" onClick={() => setPicked(new Set(finished.map((a) => a.run_id!)))}>
            {ko.report.selectAll}
          </Button>
          <Button variant="ghost" onClick={() => setPicked(new Set())}>
            {ko.report.selectNone}
          </Button>
        </div>
        <ul className="run-picklist">
          {finished.map((a) => {
            const pa = analyses.find((x) => x.id === a.id);
            const g = a.group
              ? ` · ${ko.analysis.groupValue(a.group.variable, displayCell(a.group.value))}`
              : '';
            return (
              <li key={a.id}>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={selected.has(a.run_id!)}
                    onChange={(e) => {
                      const n = new Set(selected);
                      if (e.target.checked) n.add(a.run_id!);
                      else n.delete(a.run_id!);
                      setPicked(n);
                    }}
                  />
                  {a.id} · {ko.analysis.purposes[a.purpose] ?? a.purpose}
                  {pa ? ` (${analysisVariables(pa)})` : ''}
                  {g}
                </label>
              </li>
            );
          })}
        </ul>
        {runIds.length === 0 ? <p className="field-hint">{ko.report.needRuns}</p> : null}
        <div className="button-row">
          <Button
            disabled={runIds.length === 0 || busy}
            onClick={() => other.mutate(() => f4api.exportTables(pid, 'docx', runIds))}
          >
            {ko.report.tablesDocx}
          </Button>
          <Button
            disabled={runIds.length === 0 || busy}
            onClick={() => other.mutate(() => f4api.exportTables(pid, 'xlsx', runIds))}
          >
            {ko.report.tablesXlsx}
          </Button>
        </div>
      </section>

      <section aria-labelledby="rep-repro" className="report-block">
        <h2 id="rep-repro">{ko.report.reproTitle}</h2>
        <p>{ko.report.reproHint}</p>
        <div className="button-row">
          <Button
            disabled={runIds.length === 0 || busy}
            onClick={() => other.mutate(() => f4api.exportRepro(pid, runIds))}
          >
            {ko.report.reproSelected}
          </Button>
          <Button
            disabled={plan.data === null || busy}
            onClick={() => other.mutate(() => f4api.exportPlanRepro(pid))}
          >
            {ko.report.reproPlan}
          </Button>
        </div>
      </section>

      <section aria-labelledby="rep-data" className="report-block">
        <h2 id="rep-data">{ko.report.stepDataTitle}</h2>
        <p className="muted">{ko.report.stepDataHint}</p>
        <Button
          disabled={sampleId === undefined || busy}
          onClick={() => other.mutate(() => api.exportSnapshot(pid, sampleId!))}
        >
          {ko.report.stepData}
        </Button>
      </section>
      {other.error ? <F4Error error={other.error} /> : null}

      <section aria-labelledby="rep-mark" className="report-block">
        <h2 id="rep-mark">{ko.report.markTitle}</h2>
        <Button busy={mark.isPending} onClick={() => mark.mutate(!marked)}>
          {marked ? ko.report.markUndo : ko.report.markDone}
        </Button>
        {mark.error ? <F4Error error={mark.error} /> : null}
      </section>
    </section>
  );
}
