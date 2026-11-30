// F7: 변수(또는 묶음) 하나의 블록. 왼쪽 = 문항 칩 (한 번 누르면 제외/포함, 제외는 취소선·사유 칸),
// 오른쪽 = 결과 (KMO·Bartlett 한 줄, 문항별 적재값·공통성·항목 삭제 시 α 를 한 줄에, 서버 강조·숨김 그대로).
// 모든 수는 서버 결과 표의 글자이고, 셀 주소(source)로 찾아 옮길 뿐이다.
import { useEffect, useMemo, useState } from 'react';
import { useQueries } from '@tanstack/react-query';
import { api } from '../../../api/client';
import { qk, useRunTables } from '../../../api/hooks';
import type { EfaSuggestion, EfaWarning, RenderedCell, Thresholds } from '../../../api/types-analysis';
import { Badge } from '../../../components/Badge';
import { Button } from '../../../components/Button';
import { Collapsible } from '../../../components/Collapsible';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { jobErrorMessage, ko } from '../../../i18n/ko';
import { formatCount } from '../../../lib/counts';
import { useWorkspace } from '../../../state/WorkspaceContext';
import {
  alphaText,
  cellIndex,
  cumulativeText,
  itemCells,
  kmoLine,
  loadingCells,
  loadingTableOf,
} from './merge';
import type { EfaGroup, Excluded, ReliabilityScale } from './model';
import { ParagraphText, ResultTable, VerificationBadge, type TableMarks } from './ResultTable';
import { isActive, type RunState } from './useRunSet';

export interface BlockItem {
  name: string;
  variable: string;
  sub: string;
  /** 변수의 하위요인이 둘 이상인지 */
  multiSub: boolean;
}

export interface BlockScale {
  scale: ReliabilityScale;
  st: RunState | undefined;
}

/** 지금 실행이 끝났으면 그 실행, 아니면 마지막으로 끝난 실행 (다시 계산하는 동안 앞 결과를 흐리게 둔다). */
function useShownRun(st: RunState | undefined): { runId: string | undefined; stale: boolean } {
  const [last, setLast] = useState<string | undefined>(undefined);
  const doneId = st?.status === 'done' ? st.runId : undefined;
  useEffect(() => {
    if (doneId !== undefined) setLast(doneId);
  }, [doneId]);
  if (doneId !== undefined) return { runId: doneId, stale: false };
  return { runId: last, stale: last !== undefined };
}

/** useShownRun 의 여러 실행판 (척도 key 마다 마지막으로 끝난 실행). */
function useShownRuns(
  list: { key: string; st: RunState | undefined }[],
): { runId: string | undefined; stale: boolean }[] {
  const [last, setLast] = useState<Record<string, string>>({});
  const done = list.map((x) => (x.st?.status === 'done' ? x.st.runId : undefined));
  const sig = list.map((x, i) => `${x.key}:${done[i] ?? ''}`).join('|');
  useEffect(() => {
    setLast((prev) => {
      let changed = false;
      const next = { ...prev };
      list.forEach((x, i) => {
        const d = done[i];
        if (d !== undefined && next[x.key] !== d) {
          next[x.key] = d;
          changed = true;
        }
      });
      return changed ? next : prev;
    });
    // sig 가 list·done 을 대신한다
  }, [sig]);
  return list.map((x, i) => {
    const d = done[i];
    if (d !== undefined) return { runId: d, stale: false };
    const l = last[x.key];
    return { runId: l, stale: l !== undefined };
  });
}

function warningText(w: EfaWarning, thresholds: Thresholds): string {
  switch (w.code) {
    case 'factor_count_differs':
      return ko.measurement.warnFactorCount(
        formatCount(w.extracted ?? 0),
        formatCount(w.designed ?? 0),
        (w.designed_sub_factors ?? []).join(', '),
      );
    case 'items_grouped_with_other_construct':
      return ko.measurement.warnGrouped(
        (w.items ?? [])
          .map((x) =>
            typeof x === 'string'
              ? x
              : ko.measurement.groupedItem(x.item, x.designed, x.factor, x.grouped_with ?? ''),
          )
          .join(', '),
      );
    case 'ambiguous_factor':
      return ko.measurement.warnAmbiguous((w.factors ?? []).join(', '));
    case 'cumulative_variance_low':
      return ko.measurement.warnCumulative(String(thresholds.cumulative_variance));
    default:
      return w.code;
  }
}

function RunLine({ st, label }: { st: RunState | undefined; label: string }) {
  const t = ko.measurementF7;
  if (!st || st.status === 'done') return null;
  if (st.status === 'error' || st.status === 'failed') {
    return (
      <p className="notice notice-danger" role="alert">
        {ko.measurement.runFailed(label)}
        {st.status === 'failed' && st.error ? <span> {jobErrorMessage(st.error)}</span> : null}
      </p>
    );
  }
  if (st.status === 'cancelled')
    return <p className="notice notice-warn">{ko.measurement.runCancelled(label)}</p>;
  return (
    <p className="mblock-running" role="status">
      <span className="spinner" aria-hidden="true" />
      {t.running(label, ko.measurement.runStatus[st.status] ?? st.status)}
    </p>
  );
}

function Cell({ cell, marks }: { cell: RenderedCell | undefined; marks: TableMarks }) {
  if (!cell) return <td className="muted">{ko.measurementF7.noCell}</td>;
  const src = cell.source;
  const hidden = src !== null && marks.hidden?.has(src) === true;
  const evidence = src !== null && marks.evidence?.has(src) === true;
  const cls = [evidence ? 'is-evidence' : '', hidden ? 'is-hidden-cell' : ''].filter(Boolean).join(' ');
  return (
    <td className={cls || undefined} data-source={src ?? undefined}>
      {hidden ? <span className="visually-hidden">{ko.measurement.hiddenCell}</span> : cell.text}
      {evidence ? <span className="visually-hidden"> {ko.measurement.evidenceCell}</span> : null}
    </td>
  );
}

export function VariableBlock({
  g,
  items,
  st,
  sg,
  sgError,
  scales,
  excluded,
  onToggle,
  onReason,
}: {
  g: EfaGroup;
  /** 이 블록의 모든 문항 (제외한 것 포함, 매핑 순서) */
  items: BlockItem[];
  st: RunState | undefined;
  sg: EfaSuggestion | undefined;
  sgError: unknown;
  /** 이 블록 변수들의 신뢰도 척도와 실행 상태 */
  scales: BlockScale[];
  excluded: readonly Excluded[];
  onToggle: (item: string, reason?: string) => void;
  onReason: (item: string, reason: string) => void;
}) {
  const t = ko.measurementF7;
  const { project } = useWorkspace();
  const shown = useShownRun(st);
  const efaTables = useRunTables(project.id, shown.runId);
  const excludedMap = new Map(excluded.map((e) => [e.item, e.reason]));

  // 신뢰도: 척도마다 (끝난 실행의 표; 다시 계산하는 동안 앞 결과)
  const relRuns = useShownRuns(scales.map((x) => ({ key: x.scale.key, st: x.st })));
  const relTables = useQueries({
    queries: relRuns.map((r) => ({
      queryKey: qk.runTables(project.id, r.runId ?? ''),
      queryFn: () => api.getRunTables(project.id, r.runId!),
      enabled: typeof r.runId === 'string',
      staleTime: Infinity,
    })),
  });

  const efaIdx = useMemo(() => cellIndex(efaTables.data?.tables ?? []), [efaTables.data]);
  const loading = useMemo(
    () => loadingTableOf(efaTables.data?.tables ?? [], sg?.loading_table),
    [efaTables.data, sg?.loading_table],
  );
  const relIdx = relTables.map((q) => (q.data ? cellIndex(q.data.tables) : undefined));
  const marks: TableMarks = useMemo(() => {
    if (!sg) return {};
    const hidden = new Set<string>();
    const flaggedRows = new Map<string, string>();
    for (const d of sg.items) {
      for (const f of d.hidden_loadings) {
        const addr = d.loading_cells[f];
        if (addr) hidden.add(addr);
      }
      const rules = (Object.keys(d.flags) as (keyof typeof d.flags)[]).filter((r) => d.flags[r]);
      if (rules.length > 0)
        flaggedRows.set(d.item, rules.map((r) => ko.measurement.ruleNames[r] ?? r).join(', '));
    }
    const evidence = new Set((sg.suggestion?.evidence ?? []).map((e) => e.address));
    return { hidden, flaggedRows, evidence };
  }, [sg]);

  /** 문항이 든 척도: 하위요인이 둘 이상이면 하위요인 척도, 아니면 변수 척도 */
  function scaleIndexOf(it: BlockItem): number {
    const want = it.multiSub ? it.sub : it.variable;
    return scales.findIndex((s) => s.scale.variable === it.variable && s.scale.name === want);
  }

  const kmo = kmoLine(efaIdx);
  const cum = cumulativeText(efaTables.data?.tables ?? []);
  const factorCols = loading ? loading.columns.slice(1) : [];
  const suggestion = sg?.suggestion ?? null;
  const running = isActive(st) || scales.some((s) => isActive(s.st));
  const stale = shown.stale || relRuns.some((r) => r.stale);
  const multiSub = items.some((i) => i.multiSub);

  return (
    <section className="panel mblock" aria-labelledby={`mblock-${g.key}`} aria-busy={running || undefined}>
      <header className="mblock-head">
        <h3 id={`mblock-${g.key}`}>{g.label}</h3>
        <span className="muted small">
          {ko.measurement.groupItems(formatCount(g.items.length), formatCount(g.designed))}
        </span>
        {efaTables.data ? <VerificationBadge mark={efaTables.data.verification} /> : null}
      </header>
      <div className="mblock-body">
        <div className="mblock-items">
          <ul className="mitem-list" aria-label={t.itemsLabel(g.label)}>
            {items.map((it) => {
              const isEx = excludedMap.has(it.name);
              return (
                <li key={it.name} className={isEx ? 'mitem is-excluded' : 'mitem'}>
                  <button
                    type="button"
                    className="mitem-chip"
                    aria-pressed={isEx}
                    aria-label={isEx ? t.includeItem(it.name) : t.excludeItem(it.name)}
                    onClick={() => onToggle(it.name)}
                  >
                    <span className="mitem-name">{it.name}</span>
                    {it.multiSub ? <span className="mitem-sub">{it.sub}</span> : null}
                  </button>
                  {isEx ? (
                    <input
                      className="mitem-reason"
                      aria-label={t.reasonOf(it.name)}
                      placeholder={ko.measurement.reasonDefault}
                      value={excludedMap.get(it.name) ?? ''}
                      maxLength={2000}
                      onChange={(e) => onReason(it.name, e.target.value)}
                    />
                  ) : null}
                </li>
              );
            })}
          </ul>
        </div>
        <div className={stale || running ? 'mblock-results is-stale' : 'mblock-results'}>
          {g.tooFew ? (
            <p className="notice notice-warn">{ko.measurement.tooFewEfa(formatCount(g.items.length))}</p>
          ) : null}
          <RunLine st={st} label={g.label} />
          {scales.map((s) =>
            s.st && s.st.status !== 'done' && !isActive(s.st) ? (
              <RunLine key={s.scale.key} st={s.st} label={s.scale.name} />
            ) : null,
          )}
          {running && !isActive(st) ? (
            <p className="mblock-running" role="status">
              <span className="spinner" aria-hidden="true" />
              {t.runningRel}
            </p>
          ) : null}
          <ErrorNotice error={efaTables.error ?? sgError} />
          {efaTables.data ? (
            <p className="mblock-line" data-testid="kmo-line">
              {kmo.kmo !== undefined ? (
                <span>
                  {t.kmo} <strong>{kmo.kmo}</strong>
                </span>
              ) : null}
              {kmo.chi !== undefined ? <span>{t.bartlett(kmo.chi, kmo.df ?? '', kmo.p ?? '')}</span> : null}
              {cum !== undefined ? <span>{t.cumulative(cum)}</span> : null}
            </p>
          ) : null}
          {scales.some((_s, i) => relTables[i]?.data && alphaText(relIdx[i]!) !== undefined) ? (
            <p className="mblock-line" data-testid="alpha-line">
              {scales.map((s, i) =>
                relIdx[i] && alphaText(relIdx[i]) !== undefined ? (
                  <span key={s.scale.key}>
                    {t.alpha(s.scale.name)} <strong>{alphaText(relIdx[i])}</strong>
                  </span>
                ) : null,
              )}
            </p>
          ) : null}
          {sg ? (
            <div className="mblock-suggest">
              {sg.designed_structure_differs ? (
                <p className="notice notice-warn small">{ko.measurement.structureDiffers}</p>
              ) : null}
              {sg.warnings.length > 0 ? (
                <ul className="warning-list small">
                  {sg.warnings.map((w, i) => (
                    <li key={i}>{warningText(w, sg.thresholds)}</li>
                  ))}
                </ul>
              ) : null}
              {suggestion ? (
                <p className="notice notice-info mblock-suggestion" data-testid="efa-suggestion">
                  <span>
                    {t.suggestion(suggestion.item)}{' '}
                    {ko.measurement.ruleNames[suggestion.rule] ?? suggestion.rule}
                    {' · '}
                    {ko.measurement.ruleThreshold(suggestion.rule, sg.thresholds)}
                  </span>
                  {excludedMap.has(suggestion.item) ? (
                    <Badge tone="info">{ko.measurement.alreadyExcluded}</Badge>
                  ) : (
                    <Button
                      variant="primary"
                      aria-label={t.applyOf(suggestion.item)}
                      onClick={() =>
                        onToggle(
                          suggestion.item,
                          ko.measurement.reasonFromRule(
                            ko.measurement.ruleNames[suggestion.rule] ?? suggestion.rule,
                          ),
                        )
                      }
                    >
                      {t.apply}
                    </Button>
                  )}
                </p>
              ) : (
                <p className="muted small" data-testid="efa-no-suggestion">
                  {ko.measurement.noSuggestion}
                </p>
              )}
            </div>
          ) : null}
          {efaTables.data || relTables.some((q) => q.data) ? (
            <div className="scroll-x">
              <table className="simple-table compact thesis-table mitem-table">
                <thead>
                  <tr>
                    <th scope="col">{t.colItem}</th>
                    {multiSub ? <th scope="col">{t.colSub}</th> : null}
                    {factorCols.map((c) => (
                      <th key={c} scope="col">
                        {c}
                      </th>
                    ))}
                    <th scope="col">{t.colCommunality}</th>
                    <th scope="col">{t.colCitc}</th>
                    <th scope="col">{t.colAlphaIfDeleted}</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((it) => {
                    if (excludedMap.has(it.name)) {
                      return (
                        <tr key={it.name} className="is-excluded-row">
                          <th scope="row">{it.name}</th>
                          {multiSub ? <td>{it.sub}</td> : null}
                          <td colSpan={factorCols.length + 3} className="muted">
                            {t.excludedRow}
                          </td>
                        </tr>
                      );
                    }
                    const lc = loadingCells(loading, it.name);
                    const si = scaleIndexOf(it);
                    const ic = itemCells(efaIdx, si >= 0 ? relIdx[si] : undefined, it.name);
                    const flag = marks.flaggedRows?.get(it.name);
                    return (
                      <tr key={it.name} className={flag ? 'is-flagged' : undefined} title={flag}>
                        <th scope="row">
                          {it.name}
                          {flag ? <span className="visually-hidden"> ({flag})</span> : null}
                        </th>
                        {multiSub ? <td>{it.sub}</td> : null}
                        {factorCols.map((c, ci) => (
                          <Cell key={c} cell={lc?.[ci]} marks={marks} />
                        ))}
                        <Cell cell={ic.communality} marks={marks} />
                        <Cell cell={ic.citc} marks={marks} />
                        <Cell cell={ic.alphaIfDeleted} marks={marks} />
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {sg ? (
                <p className="muted small">{ko.measurement.hiddenNote(String(sg.thresholds.hide_below))}</p>
              ) : null}
            </div>
          ) : null}
          {efaTables.data || relTables.some((q) => q.data) ? (
            <Collapsible summary={t.fullTables} className="mblock-full">
              {efaTables.data?.tables.map((tb, i) => (
                <ResultTable key={`e${i}`} table={tb} marks={marks} />
              ))}
              {efaTables.data?.paragraphs.map((p, i) => (
                <ParagraphText key={`ep${i}`} p={p} />
              ))}
              {relTables.map((q, qi) =>
                q.data ? (
                  <div key={`r${qi}`}>
                    <h4>{t.relOf(scales[qi]?.scale.name ?? '')}</h4>
                    {q.data.tables.map((tb, i) => (
                      <ResultTable key={i} table={tb} />
                    ))}
                    {q.data.paragraphs.map((p, i) => (
                      <ParagraphText key={i} p={p} />
                    ))}
                  </div>
                ) : null,
              )}
            </Collapsible>
          ) : null}
        </div>
      </div>
    </section>
  );
}
