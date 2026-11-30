// 결과표 화면의 실행 하나 (전체 + 집단별 실행을 차례로 쌓음): 논문 표, 해석 문단, 검증 표시, 실행 옵션·시드,
// SPSS 배치, 출력 묶음 보이기·숨기기, 이전 설정과 비교.
import { useEffect, useMemo, useState } from 'react';
import { Button } from '../../../components/Button';
import { ko } from '../../../i18n/ko';
import { shortHash, displayCell } from '../../../lib/cells';
import { formatCount } from '../../../lib/counts';
import { usePlanRuns, useRunTables, useRunTablesCompared } from '../../../api/hooks';
import { useRunDetail } from './hooks';
import {
  analysisVariables,
  previousRunId,
  serverChangedCells,
  tableAddresses,
  tableVisible,
  type MenuEntry,
} from './logic';
import { F4Error, Paragraphs, ThesisTable, VerificationBadge, type LinkState } from './parts';
import { GroupTablesView } from './GroupTables';
import { SpssView } from './SpssView';
import type { AnalysisGroup, PlanAnalysis, RunTables } from '../../../api/types-results';

export interface GroupNaming {
  label: (g: AnalysisGroup) => string;
  size: (g: AnalysisGroup) => string;
}

function optionText(v: unknown): string {
  if (v === null || v === undefined) return ko.common.none;
  if (Array.isArray(v))
    return v.length === 0 ? ko.common.none : v.map((x) => displayCell(x as never)).join(', ');
  if (typeof v === 'object') return JSON.stringify(v);
  if (typeof v === 'boolean') return v ? ko.common.yes : ko.common.no;
  return displayCell(v as string | number);
}

function RunOptions({ pid, runId }: { pid: string; runId: string }) {
  const q = useRunDetail(pid, runId);
  if (q.isLoading) return <p className="muted">{ko.common.loading}</p>;
  if (q.error) return <F4Error error={q.error} />;
  const run = q.data?.run;
  if (!run) return null;
  const req = run.request.analysis?.request ?? {};
  return (
    <details className="run-options">
      <summary>{ko.analysis.optionsTitle}</summary>
      <p className="muted">{ko.analysis.optionsHint}</p>
      <dl className="kv">
        <dt>{ko.analysis.runId}</dt>
        <dd>
          <code>{run.id}</code>
        </dd>
        <dt>{ko.analysis.seed}</dt>
        <dd data-testid="run-seed">{run.seed === null ? ko.analysis.noSeed : displayCell(run.seed)}</dd>
        <dt>{ko.analysis.engine}</dt>
        <dd>{run.engine_version}</dd>
        <dt>{ko.analysis.sampleHash}</dt>
        <dd>
          <code>{shortHash(run.sample_sha256)}</code>
        </dd>
        <dt>{ko.analysis.finishedAt}</dt>
        <dd>{run.finished_at ?? ko.common.none}</dd>
        {Object.entries(req).map(([k, v]) => (
          <div key={k} className="kv-row">
            <dt>
              <code>{k}</code>
            </dt>
            <dd>{optionText(v)}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

interface SectionProps {
  pid: string;
  analysis: PlanAnalysis;
  runId: string;
  title: string;
  hidden: ReadonlySet<string>;
  spss: boolean;
  compare: boolean;
  initialAddress: string | null;
  onTables?: (t: RunTables) => void;
}

function RunSection({
  pid,
  analysis,
  runId,
  title,
  hidden,
  spss,
  compare,
  initialAddress,
  onTables,
}: SectionProps) {
  const q = useRunTables(pid, runId);
  const history = usePlanRuns(pid, analysis.id, compare);
  const prevId = compare ? previousRunId(history.data?.runs ?? [], runId) : null;
  const compared = useRunTablesCompared(pid, compare ? runId : null, prevId);
  const [address, setAddress] = useState<string | null>(initialAddress);
  useEffect(() => setAddress(initialAddress), [initialAddress]);
  const data = q.data;
  useEffect(() => {
    if (data && onTables) onTables(data);
  }, [data, onTables]);

  // 근거 칸으로 화면을 옮긴다 (문장의 수를 눌렀을 때)
  useEffect(() => {
    if (address === null) return;
    const el = document.querySelector<HTMLElement>(`[data-run="${runId}"] td.is-linked`);
    if (el && typeof el.scrollIntoView === 'function') el.scrollIntoView({ block: 'nearest' });
  }, [address, runId]);

  const linkable = useMemo(
    () => new Set((data?.paragraphs ?? []).flatMap((p) => p.evidence.map((e) => e.address))),
    [data],
  );
  const targets = useMemo(() => tableAddresses(data?.tables ?? []), [data]);
  const changed = useMemo(
    () => (compare && compared.data ? serverChangedCells(compared.data.tables) : undefined),
    [compare, compared.data],
  );

  if (q.isLoading) return <p className="muted">{ko.common.loading}</p>;
  if (q.error) return <F4Error error={q.error} />;
  if (!data) return null;
  const link: LinkState = { address, setAddress, linkable, targets };
  return (
    <section className="run-section" data-run={runId} aria-label={title}>
      <h3>
        {title} <VerificationBadge mark={data.verification} scope={ko.analysis.resultBadge} />
      </h3>
      {data.result_status !== 'ok' ? <p className="notice notice-warn">{ko.analysis.resultNotOk}</p> : null}
      {compare ? (
        <p className="muted" role="status">
          {history.isLoading
            ? ko.common.loading
            : prevId === null
              ? ko.analysis.compareNone
              : `${ko.analysis.compareWith(shortHash(prevId))} ${changed ? ko.analysis.changedCount(formatCount(changed.size)) : ''}`}
        </p>
      ) : null}
      {data.tables.map((t, i) =>
        tableVisible(t, hidden) ? (
          <ThesisTable key={i} table={t} index={i} link={link} changed={changed} />
        ) : null,
      )}
      {data.paragraphs.length > 0 ? (
        <section aria-label={ko.analysis.interpretation}>
          <h4>{ko.analysis.interpretation}</h4>
          <Paragraphs paragraphs={data.paragraphs} link={link} />
        </section>
      ) : null}
      <RunOptions pid={pid} runId={runId} />
      {spss ? (
        data.spss_layout ? (
          <SpssView pid={pid} runId={runId} address={address} />
        ) : (
          <p className="muted">{ko.analysis.spssUnavailable}</p>
        )
      ) : null}
    </section>
  );
}

export function RunPage({
  pid,
  entry,
  naming,
  initialAddress,
}: {
  pid: string;
  entry: MenuEntry;
  naming: GroupNaming;
  initialAddress: string | null;
}) {
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [spss, setSpss] = useState(false);
  const [compare, setCompare] = useState(false);
  const [byServer, setByServer] = useState(false);
  const [blocks, setBlocks] = useState<string[]>([]);
  const [spssAvailable, setSpssAvailable] = useState(false);
  useEffect(() => {
    setHidden(new Set());
    setSpss(false);
    setCompare(false);
    setByServer(false);
    setBlocks([]);
    setSpssAvailable(false);
  }, [entry.id]);

  const onTables = useMemo(
    () => (t: RunTables) => {
      setBlocks((prev) => {
        const next = [...prev];
        for (const b of t.output_blocks) if (!next.includes(b.block)) next.push(b.block);
        return next.length === prev.length ? prev : next;
      });
      if (t.spss_layout) setSpssAvailable(true);
    },
    [],
  );

  const purpose = ko.analysis.purposes[entry.analysis.purpose] ?? entry.analysis.purpose;
  const mainRun = entry.status?.status === 'done' ? (entry.status.run_id ?? null) : null;
  return (
    <article className="run-page" aria-labelledby="run-page-title">
      <h2 id="run-page-title">
        {ko.analysis.entryTitle(entry.id, purpose, analysisVariables(entry.analysis))}
      </h2>
      <div className="run-toolbar">
        <fieldset className="blocks">
          <legend>{ko.analysis.blocksTitle}</legend>
          {blocks.length === 0 ? (
            <span className="muted">{ko.analysis.noBlocks}</span>
          ) : (
            <>
              <span className="muted">{ko.analysis.blocksHint}</span>
              {blocks.map((b) => (
                <label key={b} className="check">
                  <input
                    type="checkbox"
                    checked={!hidden.has(b)}
                    onChange={(e) =>
                      setHidden((h) => {
                        const n = new Set(h);
                        if (e.target.checked) n.delete(b);
                        else n.add(b);
                        return n;
                      })
                    }
                  />
                  {ko.analysis.blocks[b] ?? b}
                </label>
              ))}
            </>
          )}
        </fieldset>
        <div className="run-actions">
          <Button onClick={() => setSpss((x) => !x)} aria-pressed={spss}>
            {spss ? ko.analysis.spssHide : ko.analysis.spssShow}
          </Button>
          {!spssAvailable ? <span className="muted">{ko.analysis.spssUnavailable}</span> : null}
          <Button onClick={() => setCompare((x) => !x)} aria-pressed={compare}>
            {compare ? ko.analysis.compareOff : ko.analysis.compareOn}
          </Button>
          {entry.groups.length > 0 ? (
            <Button onClick={() => setByServer((x) => !x)} aria-pressed={byServer}>
              {byServer ? ko.analysis.groupLayoutOff : ko.analysis.groupLayoutOn}
            </Button>
          ) : null}
        </div>
      </div>
      {byServer ? <GroupTablesView pid={pid} analysisId={entry.analysis.id} /> : null}
      {entry.groups.length > 0 && !byServer ? <p className="muted">{ko.analysis.groupStacked}</p> : null}
      {byServer ? null : mainRun !== null ? (
        <RunSection
          pid={pid}
          analysis={entry.analysis}
          runId={mainRun}
          title={ko.analysis.whole}
          hidden={hidden}
          spss={spss}
          compare={compare}
          initialAddress={initialAddress}
          onTables={onTables}
        />
      ) : null}
      {(byServer ? [] : entry.groups).map(({ analysis, status }) => {
        const g = analysis.group!;
        const title = ko.analysis.groupSection(naming.label(g), naming.size(g));
        if (!status || status.status !== 'done' || status.run_id === null) {
          return (
            <p key={analysis.id} className="muted">
              {ko.analysis.groupNotRun(
                naming.label(g),
                ko.analysis.statuses[status?.status ?? 'not_run'] ?? status?.status ?? '',
              )}
            </p>
          );
        }
        return (
          <RunSection
            key={analysis.id}
            pid={pid}
            analysis={analysis}
            runId={status.run_id}
            title={title}
            hidden={hidden}
            spss={spss}
            compare={compare}
            initialAddress={null}
            onTables={onTables}
          />
        );
      })}
    </article>
  );
}
