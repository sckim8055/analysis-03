// 5단계 요인분석·신뢰도 (측정 모형 확정, 계획서 4.5).
// - 추출 기준·범위·문항 제외를 바꾸면 서버에서 다시 계산한다 (POST P/analyses → 작업 진행·취소).
// - 제거 기준값·숨김 기준만 바꾸면 다시 계산하지 않고 제안만 다시 묻는다 (POST P/efa/suggest).
// - "분석 확정 및 승인" → PUT P/docs/measurement → 최초→최종 문항 수 표, 그 뒤 Harman 단일요인 검정.
// 화면은 통계를 계산·판정하지 않는다: 표·문장·제안·경고·검증 표시는 모두 서버 응답 그대로.
import { useQueries, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, api } from '../../../api/client';
import { qk, useDoc, useRunTables } from '../../../api/hooks';
import type {
  EfaSuggestion,
  EfaWarning,
  MappingDoc,
  MeasurementDoc,
  MeasurementDraft,
  StoredDoc,
  Thresholds,
} from '../../../api/types-analysis';
import type { Meta, ThresholdKey } from '../../../api/types-workspace';
import { Badge } from '../../../components/Badge';
import { Button } from '../../../components/Button';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { Field } from '../../../components/Field';
import { ProgressBar } from '../../../components/ProgressBar';
import { useToast } from '../../../components/Toast';
import { errorText, jobErrorMessage, ko } from '../../../i18n/ko';
import { formatCount, percent } from '../../../lib/counts';
import { useWorkspace } from '../../../state/WorkspaceContext';
import {
  analysisId,
  efaGroups,
  efaRequest,
  EIGEN_RANGE,
  effectiveBlocks,
  extractionDoc,
  factorsFor,
  harmanRequest,
  mappingItems,
  measurementBody,
  reliabilityRequest,
  reliabilityScales,
  scopeDoc,
  draftDoc,
  settingsFromDoc,
  settingsFromDraft,
  type EfaGroup,
  type ReliabilityScale,
  type ScopeChoice,
  type Settings,
} from './model';
import { NumberSlider } from './NumberSlider';
import { ParagraphText, ResultTable, VerificationBadge, type TableMarks } from './ResultTable';
import { isActive, useRunSet, type RunSpec, type RunState } from './useRunSet';
import '../steps-f2.css';

export const THRESHOLD_KEYS: ThresholdKey[] = [
  'communality',
  'loading',
  'cross_loading',
  'cumulative_variance',
  'hide_below',
];
const THRESHOLD_STEP: Record<ThresholdKey, number> = {
  communality: 0.05,
  loading: 0.05,
  cross_loading: 0.05,
  cumulative_variance: 1,
  hide_below: 0.05,
};
export const DRAFT_DEBOUNCE_MS = 800;
export const SUGGEST_DEBOUNCE_MS = 300;

function defaultSettings(meta: Meta): Settings {
  const thresholds = Object.fromEntries(
    THRESHOLD_KEYS.map((k) => [k, meta.efa_thresholds[k].default]),
  ) as Thresholds;
  return {
    scope: 'type',
    chosen: [],
    rule: 'eigen',
    minEigen: EIGEN_RANGE.default,
    fixedK: {},
    thresholds,
    excluded: [],
  };
}

/** 키 순서와 상관없는 JSON (서버가 저장한 문서와 화면 설정을 비교할 때). */
export function stableJson(value: unknown): string {
  if (value === null || typeof value !== 'object') return JSON.stringify(value) ?? 'null';
  if (Array.isArray(value)) return `[${value.map(stableJson).join(',')}]`;
  const obj = value as Record<string, unknown>;
  return `{${Object.keys(obj)
    .sort()
    .map((k) => `${JSON.stringify(k)}:${stableJson(obj[k])}`)
    .join(',')}}`;
}

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  const key = JSON.stringify(value);
  useEffect(() => {
    const t = setTimeout(() => setV(JSON.parse(key) as T), ms);
    return () => clearTimeout(t);
  }, [key, ms]);
  return v;
}

// ---------------------------------------------------------------------------
// 설정 패널
// ---------------------------------------------------------------------------

function SettingsPanel({
  mapping,
  meta,
  s,
  set,
  groups,
}: {
  mapping: MappingDoc;
  meta: Meta;
  s: Settings;
  set: (patch: Partial<Settings>) => void;
  groups: EfaGroup[];
}) {
  const eligible = mapping.variables.filter((v) => v.type !== 'other');
  return (
    <section className="panel settings-panel" aria-labelledby="efa-settings-title">
      <h2 id="efa-settings-title">{ko.measurement.settingsTitle}</h2>
      <fieldset>
        <legend>{ko.measurement.scope}</legend>
        {(['type', 'chosen', 'variable'] as ScopeChoice[]).map((c) => (
          <label key={c} className="check">
            <input
              type="radio"
              name="efa-scope"
              value={c}
              checked={s.scope === c}
              onChange={() => set({ scope: c, fixedK: {} })}
            />
            {ko.measurement.scopeNames[c]}
          </label>
        ))}
        {s.scope === 'chosen' ? (
          <div className="check-grid" role="group" aria-label={ko.measurement.chooseVariables}>
            {eligible.map((v) => (
              <label key={v.name} className="check">
                <input
                  type="checkbox"
                  checked={s.chosen.includes(v.name)}
                  onChange={(e) =>
                    set({
                      chosen: e.target.checked ? [...s.chosen, v.name] : s.chosen.filter((n) => n !== v.name),
                      fixedK: {},
                    })
                  }
                />
                {v.name}
              </label>
            ))}
          </div>
        ) : null}
      </fieldset>
      <fieldset>
        <legend>{ko.measurement.extraction}</legend>
        <label className="check">
          <input
            type="radio"
            name="efa-rule"
            value="eigen"
            checked={s.rule === 'eigen'}
            onChange={() => set({ rule: 'eigen' })}
          />
          {ko.measurement.ruleEigen}
        </label>
        <label className="check">
          <input
            type="radio"
            name="efa-rule"
            value="fixed"
            checked={s.rule === 'fixed'}
            onChange={() => set({ rule: 'fixed' })}
          />
          {ko.measurement.ruleFixed}
        </label>
        {s.rule === 'eigen' ? (
          <NumberSlider
            label={ko.measurement.minEigen}
            value={s.minEigen}
            min={EIGEN_RANGE.min}
            max={EIGEN_RANGE.max}
            step={EIGEN_RANGE.step}
            onChange={(v) => set({ minEigen: v })}
          />
        ) : (
          groups
            .filter((g) => !g.tooFew)
            .map((g) => {
              const k = (factorsFor(g, s) as { factors: number }).factors;
              return (
                <NumberSlider
                  key={g.key}
                  label={ko.measurement.fixedK(g.label, formatCount(g.designed))}
                  value={k}
                  min={1}
                  max={g.items.length}
                  step={1}
                  integer
                  onChange={(v) => set({ fixedK: { ...s.fixedK, [g.blockId]: v } })}
                />
              );
            })
        )}
      </fieldset>
      <fieldset>
        <legend>{ko.measurement.thresholds}</legend>
        <p className="muted">{ko.measurement.thresholdsHint}</p>
        {THRESHOLD_KEYS.map((k) => {
          const r = meta.efa_thresholds[k];
          return (
            <NumberSlider
              key={k}
              label={ko.measurement.thresholdNames[k]}
              value={s.thresholds[k]}
              min={r.min}
              max={r.max}
              step={THRESHOLD_STEP[k]}
              onChange={(v) => set({ thresholds: { ...s.thresholds, [k]: v } })}
            />
          );
        })}
      </fieldset>
    </section>
  );
}

// ---------------------------------------------------------------------------
// 실행 상태
// ---------------------------------------------------------------------------

function RunStatusLine({ st, label }: { st: RunState | undefined; label: string }) {
  if (!st) return null;
  if (st.status === 'done') return null;
  if (st.status === 'error' || st.status === 'failed') {
    return (
      <div>
        <p className="notice notice-danger" role="alert">
          {ko.measurement.runFailed(label)}
          {st.status === 'failed' && st.error ? <span> {jobErrorMessage(st.error)}</span> : null}
        </p>
        <ErrorNotice error={st.error instanceof ApiError ? st.error : null} />
      </div>
    );
  }
  if (st.status === 'cancelled')
    return <p className="notice notice-warn">{ko.measurement.runCancelled(label)}</p>;
  const total = st.total ?? null;
  const pct = total !== null && total > 0 ? percent(st.progress ?? 0, total) : 0;
  return (
    <div className="run-status" role="status">
      <span>{ko.measurement.runStatus[st.status]}</span>
      {total !== null && total > 0 ? (
        <ProgressBar
          value={pct}
          label={ko.measurement.progressOf(label)}
          text={ko.progress.text(formatCount(st.progress ?? 0), formatCount(total), formatCount(pct))}
        />
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 요인분석 결과
// ---------------------------------------------------------------------------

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

function SuggestionBox({
  sg,
  presentSources,
  excluded,
  onExclude,
}: {
  sg: EfaSuggestion;
  presentSources: ReadonlySet<string>;
  excluded: ReadonlySet<string>;
  onExclude: (item: string, reason: string) => void;
}) {
  const s = sg.suggestion;
  const differs = sg.designed_structure_differs;
  return (
    <div className="efa-suggestion">
      {differs ? (
        <div className="notice notice-warn" role="status">
          <strong>{ko.measurement.structureDiffers}</strong>
        </div>
      ) : null}
      {sg.warnings.length > 0 ? (
        <ul className="warning-list">
          {sg.warnings.map((w, i) => (
            <li key={i}>{warningText(w, sg.thresholds)}</li>
          ))}
        </ul>
      ) : null}
      {s ? (
        <div className="notice notice-info" data-testid="efa-suggestion">
          <p>
            <strong>{ko.measurement.suggestionTitle}</strong> <code>{s.item}</code> —{' '}
            {ko.measurement.ruleNames[s.rule]}
            {' · '}
            {ko.measurement.ruleThreshold(s.rule, sg.thresholds)}
          </p>
          <p className="muted">{ko.measurement.suggestionDesigned(s.variable, s.designed)}</p>
          {s.evidence.some((e) => !presentSources.has(e.address)) ? (
            <p className="muted">
              {ko.measurement.evidenceNotShown(
                s.evidence
                  .filter((e) => !presentSources.has(e.address))
                  .map((e) => e.address)
                  .join(', '),
              )}
            </p>
          ) : null}
          {excluded.has(s.item) ? (
            <Badge tone="info">{ko.measurement.alreadyExcluded}</Badge>
          ) : (
            <Button
              variant="danger"
              onClick={() =>
                onExclude(s.item, ko.measurement.reasonFromRule(ko.measurement.ruleNames[s.rule] ?? s.rule))
              }
            >
              {ko.measurement.excludeSuggested(s.item)}
            </Button>
          )}
        </div>
      ) : (
        <p className="muted" data-testid="efa-no-suggestion">
          {ko.measurement.noSuggestion}
        </p>
      )}
    </div>
  );
}

function EfaGroupSection({
  g,
  st,
  sg,
  sgError,
  excluded,
  onExclude,
}: {
  g: EfaGroup;
  st: RunState | undefined;
  sg: EfaSuggestion | undefined;
  sgError: unknown;
  excluded: ReadonlySet<string>;
  onExclude: (item: string, reason: string) => void;
}) {
  const { project } = useWorkspace();
  const tables = useRunTables(project.id, st?.status === 'done' ? st.runId : undefined);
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
  const present = useMemo(
    () =>
      new Set(
        (tables.data?.tables ?? []).flatMap((t) =>
          t.rows.flatMap((r) => r.map((c) => c.source).filter((x): x is string => x !== null)),
        ),
      ),
    [tables.data],
  );
  return (
    <section className="panel efa-group" aria-labelledby={`efa-${g.key}`}>
      <h3 id={`efa-${g.key}`}>
        {ko.measurement.efaGroupTitle(g.label)}{' '}
        <span className="muted">
          {ko.measurement.groupItems(formatCount(g.items.length), formatCount(g.designed))}
        </span>{' '}
        {tables.data ? <VerificationBadge mark={tables.data.verification} /> : null}
      </h3>
      {g.tooFew ? (
        <p className="notice notice-warn">{ko.measurement.tooFewEfa(formatCount(g.items.length))}</p>
      ) : null}
      <RunStatusLine st={st} label={g.label} />
      <ErrorNotice error={tables.error ?? sgError} />
      {tables.data ? (
        <>
          {sg ? (
            <SuggestionBox sg={sg} presentSources={present} excluded={excluded} onExclude={onExclude} />
          ) : null}
          {tables.data.tables.map((t, i) => (
            <ResultTable key={i} table={t} marks={marks} />
          ))}
          {sg ? <p className="muted">{ko.measurement.hiddenNote(String(sg.thresholds.hide_below))}</p> : null}
          {tables.data.paragraphs.map((p, i) => (
            <ParagraphText key={i} p={p} />
          ))}
        </>
      ) : null}
    </section>
  );
}

// ---------------------------------------------------------------------------
// 신뢰도
// ---------------------------------------------------------------------------

function ReliabilitySection({ r, st }: { r: ReliabilityScale; st: RunState | undefined }) {
  const { project } = useWorkspace();
  const tables = useRunTables(project.id, st?.status === 'done' ? st.runId : undefined);
  return (
    <section className="panel rel-scale" aria-labelledby={`rel-${r.key}`}>
      <h3 id={`rel-${r.key}`}>
        {r.name === r.variable ? r.name : ko.mapping.subLabel(r.variable, r.name)}{' '}
        <span className="muted">{ko.mapping.itemCount(formatCount(r.items.length))}</span>{' '}
        {tables.data ? <VerificationBadge mark={tables.data.verification} /> : null}
      </h3>
      {r.tooFew ? (
        <p className="notice notice-warn">{ko.measurement.tooFewRel(formatCount(r.items.length))}</p>
      ) : null}
      <RunStatusLine st={st} label={r.name} />
      <ErrorNotice error={tables.error} />
      {tables.data?.tables.map((t, i) => (
        <ResultTable key={i} table={t} />
      ))}
      {tables.data?.paragraphs.map((p, i) => (
        <ParagraphText key={i} p={p} />
      ))}
    </section>
  );
}

// ---------------------------------------------------------------------------
// 제외 문항
// ---------------------------------------------------------------------------

function ExcludePanel({
  items,
  s,
  set,
}: {
  items: string[];
  s: Settings;
  set: (patch: Partial<Settings>) => void;
}) {
  const [item, setItem] = useState('');
  const [reason, setReason] = useState('');
  const taken = new Set(s.excluded.map((e) => e.item));
  const choices = items.filter((i) => !taken.has(i));
  return (
    <section className="panel" aria-labelledby="exclude-items-title">
      <h2 id="exclude-items-title">{ko.measurement.excludeTitle}</h2>
      <p className="muted">{ko.measurement.excludeHint}</p>
      <form
        className="pair-row"
        onSubmit={(e) => {
          e.preventDefault();
          if (!item) return;
          set({ excluded: [...s.excluded, { item, reason: reason.trim() }] });
          setItem('');
          setReason('');
        }}
      >
        <Field label={ko.measurement.excludeItem}>
          {(c) => (
            <select {...c} value={item} onChange={(e) => setItem(e.target.value)}>
              <option value="">{ko.common.select}</option>
              {choices.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label={ko.measurement.excludeReason}>
          {(c) => (
            <input {...c} value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)} />
          )}
        </Field>
        <Button type="submit" variant="danger" disabled={!item}>
          {ko.measurement.excludeSubmit}
        </Button>
      </form>
      {s.excluded.length === 0 ? <p className="muted">{ko.measurement.excludedNone}</p> : null}
      <ul className="issue-list" aria-label={ko.measurement.excludedList}>
        {s.excluded.map((e) => (
          <li key={e.item}>
            <code>{e.item}</code> · {e.reason || ko.measurement.reasonDefault}{' '}
            <Button
              variant="ghost"
              onClick={() => set({ excluded: s.excluded.filter((x) => x.item !== e.item) })}
              aria-label={ko.measurement.restoreOf(e.item)}
            >
              {ko.measurement.restore}
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}

// ---------------------------------------------------------------------------
// 확정 결과: 최초 → 최종 문항 수, Harman
// ---------------------------------------------------------------------------

function ItemCountsTable({ doc }: { doc: MeasurementDoc }) {
  return (
    <figure className="result-table">
      <figcaption>
        <strong>{ko.measurement.countsTitle}</strong>
      </figcaption>
      <table className="simple-table thesis-table">
        <thead>
          <tr>
            <th scope="col">{ko.measurement.countsVariable}</th>
            <th scope="col">{ko.measurement.countsSub}</th>
            <th scope="col">{ko.measurement.countsInitial}</th>
            <th scope="col">{ko.measurement.countsFinal}</th>
            <th scope="col">{ko.measurement.countsExcluded}</th>
          </tr>
        </thead>
        <tbody>
          {doc.item_counts.flatMap((v) => [
            ...v.sub_factors
              .filter(() => v.sub_factors.length > 1)
              .map((sf) => (
                <tr key={`${v.variable}/${sf.sub_factor}`}>
                  <th scope="row">{v.variable}</th>
                  <td>{sf.sub_factor}</td>
                  <td>{formatCount(sf.initial)}</td>
                  <td>{formatCount(sf.final)}</td>
                  <td>{sf.excluded.join(', ')}</td>
                </tr>
              )),
            <tr key={v.variable} className="is-total">
              <th scope="row">{v.variable}</th>
              <td>{v.sub_factors.length > 1 ? ko.measurement.countsTotal : ''}</td>
              <td>{formatCount(v.initial)}</td>
              <td>{formatCount(v.final)}</td>
              <td>{v.sub_factors.flatMap((sf) => sf.excluded).join(', ')}</td>
            </tr>,
          ])}
        </tbody>
      </table>
      <ul className="table-notes">
        <li>
          {ko.measurement.countsScope(
            ko.measurement.scopeDocNames[
              doc.scope.mode === 'variable' ? 'variable' : doc.scope.variables ? 'chosen' : 'type'
            ],
          )}
        </li>
        {doc.excluded.map((e) => (
          <li key={e.item}>{ko.measurement.countsReason(e.item, e.reason)}</li>
        ))}
      </ul>
    </figure>
  );
}

function HarmanSection({ mapping, doc }: { mapping: MappingDoc; doc: MeasurementDoc }) {
  const { project, ws } = useWorkspace();
  const specs: RunSpec[] = useMemo(
    () => [{ key: 'harman', id: 'harman', request: harmanRequest(mapping, doc.excluded) }],
    [mapping, doc],
  );
  const runs = useRunSet(project.id, ws.sample?.snapshotId, specs, true, 0);
  const st = runs.states.harman;
  const tables = useRunTables(project.id, st?.status === 'done' ? st.runId : undefined);
  return (
    <section className="panel" aria-labelledby="harman-title">
      <h2 id="harman-title">
        {ko.measurement.harmanTitle}{' '}
        {tables.data ? <VerificationBadge mark={tables.data.verification} /> : null}
      </h2>
      <p className="muted">{ko.measurement.harmanHint}</p>
      <RunStatusLine st={st} label={ko.measurement.harmanTitle} />
      {isActive(st) ? <Button onClick={() => void runs.cancel()}>{ko.measurement.cancel}</Button> : null}
      <ErrorNotice error={tables.error} />
      {tables.data?.tables.map((t, i) => (
        <ResultTable key={i} table={t} />
      ))}
      {tables.data?.paragraphs.map((p, i) => (
        <ParagraphText key={i} p={p} />
      ))}
    </section>
  );
}

// ---------------------------------------------------------------------------
// 화면
// ---------------------------------------------------------------------------

export function measurementErrorText(code: string): string {
  return ko.measurement.errors[code] ?? errorText(code);
}

function MeasurementWork({
  mapping,
  meta,
  saved,
  draft,
}: {
  mapping: StoredDoc<MappingDoc>;
  meta: Meta;
  saved: StoredDoc<MeasurementDoc> | null;
  /** 확정 전 작업 상태 (서버 measurement_draft) */
  draft: StoredDoc<MeasurementDraft> | null;
}) {
  const { project, ws, steps, refreshWorkspace } = useWorkspace();
  const qc = useQueryClient();
  const toast = useToast();
  const savedForThis = saved !== null && saved.body.mapping_version === mapping.version ? saved : null;
  // 같은 매핑 버전의 작업 상태가 확정한 문서보다 나중이면 작업 상태에서 이어 간다
  const draftForThis =
    draft !== null &&
    draft.body.mapping_version === mapping.version &&
    (savedForThis === null || draft.created_at > savedForThis.created_at)
      ? draft
      : null;
  const [s, setS] = useState<Settings>(() => {
    const base = defaultSettings(meta);
    if (draftForThis) return settingsFromDraft(draftForThis.body, base);
    return savedForThis ? settingsFromDoc(savedForThis.body, base) : base;
  });
  const [confirmed, setConfirmed] = useState<StoredDoc<MeasurementDoc> | null>(savedForThis);
  const [confirmError, setConfirmError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const set = (patch: Partial<Settings>) => setS((prev) => ({ ...prev, ...patch }));
  const sampleId = ws.sample?.snapshotId;
  const sampleMatches = mapping.body.sample_snapshot_id === sampleId;

  // 작업 상태를 서버에 둔다 (설정이 멈춘 뒤 한 번; 처음 불러온 상태는 다시 보내지 않음)
  const draftBody = useMemo(
    () =>
      draftDoc({
        sampleSnapshotId: sampleId ?? null,
        mappingVersion: mapping.version,
        settings: s,
        defaultReason: ko.measurement.reasonDefault,
      }),
    [sampleId, mapping.version, s],
  );
  const debouncedDraft = useDebounced(draftBody, DRAFT_DEBOUNCE_MS);
  const lastDraft = useRef(stableJson(draftBody));
  const [draftSaved, setDraftSaved] = useState<number | null>(null);
  useEffect(() => {
    const key = stableJson(debouncedDraft);
    if (key === lastDraft.current || !sampleMatches) return;
    lastDraft.current = key;
    void api
      .putDoc<MeasurementDraft>(project.id, 'measurement_draft', debouncedDraft)
      .then((r) => setDraftSaved(r.version))
      .catch(() => setDraftSaved(null));
  }, [debouncedDraft, project.id, sampleMatches]);

  const typeLabel = (t: string) => ko.mapping.typeNames[t] ?? t;
  const groups = useMemo(() => efaGroups(mapping.body, s, typeLabel), [mapping.body, s]);
  const scales = useMemo(() => reliabilityScales(mapping.body, s.excluded), [mapping.body, s.excluded]);
  const efaSpecs: RunSpec[] = useMemo(
    () =>
      groups
        .filter((g) => !g.tooFew)
        .map((g) => ({ key: g.key, id: analysisId('efa', g.key), request: efaRequest(g, s) })),
    [groups, s],
  );
  const relSpecs: RunSpec[] = useMemo(
    () =>
      scales
        .filter((r) => !r.tooFew)
        .map((r) => ({ key: r.key, id: analysisId('rel', r.key), request: reliabilityRequest(r) })),
    [scales],
  );
  const efa = useRunSet(project.id, sampleId, efaSpecs, sampleMatches);
  const rel = useRunSet(project.id, sampleId, relSpecs, sampleMatches);

  // 기준값만 바뀌면 다시 계산하지 않고 제안만 다시 묻는다
  const thresholds = useDebounced(s.thresholds, SUGGEST_DEBOUNCE_MS);
  const doneEfa = efaSpecs
    .map((sp) => efa.states[sp.key])
    .filter((x): x is RunState => x?.status === 'done' && x.runId !== undefined);
  const suggestQ = useQueries({
    queries: doneEfa.map((x) => ({
      queryKey: ['efa-suggest', project.id, x.runId, thresholds] as const,
      queryFn: () => api.efaSuggest(project.id, x.runId!, thresholds),
      staleTime: Infinity,
    })),
  });
  const suggestions = new Map<string, { data?: EfaSuggestion; error: unknown }>();
  doneEfa.forEach((x, i) =>
    suggestions.set(x.key, { data: suggestQ[i]?.data, error: suggestQ[i]?.error ?? null }),
  );

  const excludedSet = new Set(s.excluded.map((e) => e.item));
  const ext = extractionDoc(groups, s);
  const allDone = efa.allDone && rel.allDone && !efa.anyActive && !rel.anyActive;
  // 확정한 측정 모형과 지금 설정이 다른지 (범위·추출 기준·기준값·제외 문항)
  const signature = (x: {
    scope: unknown;
    extraction: unknown;
    thresholds: unknown;
    excluded: { item: string }[];
  }) => stableJson([x.scope, x.extraction, x.thresholds, x.excluded.map((e) => e.item).sort()]);
  const changedSinceConfirm =
    confirmed !== null &&
    signature({ ...confirmed.body, extraction: effectiveBlocks(confirmed.body.extraction, groups) }) !==
      signature({
        scope: scopeDoc(s),
        extraction: effectiveBlocks(ext, groups),
        thresholds: s.thresholds,
        excluded: s.excluded,
      });
  const stale5 = steps[4]?.status === 'stale';

  function exclude(item: string, reason: string) {
    if (excludedSet.has(item)) return;
    set({ excluded: [...s.excluded, { item, reason }] });
  }

  async function confirm() {
    if (sampleId === undefined) return;
    setBusy(true);
    setConfirmError(null);
    try {
      const body = measurementBody({
        sampleSnapshotId: sampleId,
        mappingVersion: mapping.version,
        settings: s,
        extraction: ext,
        efaRunIds: efaSpecs.map((sp) => efa.states[sp.key]!.runId!),
        reliabilityRunIds: relSpecs.map((sp) => rel.states[sp.key]!.runId!),
        defaultReason: ko.measurement.reasonDefault,
      });
      const res = await api.putDoc<MeasurementDoc>(project.id, 'measurement', body);
      setConfirmed(res);
      toast.show(ko.measurement.confirmed(String(res.version)), 'ok');
      await Promise.all([
        refreshWorkspace(),
        qc.invalidateQueries({ queryKey: qk.doc(project.id, 'measurement', 'latest') }),
      ]);
    } catch (err) {
      setConfirmError(err);
    } finally {
      setBusy(false);
    }
  }

  const items = mappingItems(mapping.body);
  return (
    <>
      {!sampleMatches ? <p className="notice notice-danger">{ko.measurement.mappingOtherSample}</p> : null}
      {stale5 ? <p className="notice notice-warn">{ko.measurement.staleNotice}</p> : null}
      <p className="muted">{ko.measurement.basedOn(String(mapping.version))}</p>
      <div className="two-col">
        <SettingsPanel mapping={mapping.body} meta={meta} s={s} set={set} groups={groups} />
        <ExcludePanel items={items} s={s} set={set} />
      </div>
      <div className="step-actions">
        {efa.anyActive || rel.anyActive ? (
          <Button
            onClick={() => {
              void efa.cancel();
              void rel.cancel();
            }}
          >
            {ko.measurement.cancel}
          </Button>
        ) : (
          <Button
            onClick={() => {
              efa.rerun();
              rel.rerun();
            }}
          >
            {ko.measurement.rerun}
          </Button>
        )}
        {efa.outdated || rel.outdated ? (
          <span role="status">{ko.measurement.outdated}</span>
        ) : (
          <span className="muted">{ko.measurement.autoRerunHint}</span>
        )}
      </div>
      <h2>{ko.measurement.efaTitle}</h2>
      {groups.length === 0 ? <p className="muted">{ko.measurement.noGroups}</p> : null}
      {groups.map((g) => (
        <EfaGroupSection
          key={g.key}
          g={g}
          st={efa.states[g.key]}
          sg={suggestions.get(g.key)?.data}
          sgError={suggestions.get(g.key)?.error ?? null}
          excluded={excludedSet}
          onExclude={exclude}
        />
      ))}
      <h2>{ko.measurement.relTitle}</h2>
      {scales.map((r) => (
        <ReliabilitySection key={r.key} r={r} st={rel.states[r.key]} />
      ))}
      <section className="panel" aria-labelledby="confirm-measurement-title">
        <h2 id="confirm-measurement-title">{ko.measurement.confirmTitle}</h2>
        <p className="muted">{ko.measurement.confirmHint}</p>
        {!allDone ? <p className="muted">{ko.measurement.waitRuns}</p> : null}
        {draftForThis !== null || draftSaved !== null ? (
          <p className="muted small" role="status">
            {draftSaved !== null
              ? ko.measurement.draftSaved(String(draftSaved))
              : ko.measurement.draftRestored(String(draftForThis!.version))}
          </p>
        ) : null}
        {changedSinceConfirm ? (
          <p className="notice notice-warn">{ko.measurement.changedSinceConfirm}</p>
        ) : null}
        <ErrorNotice error={confirmError} />
        {confirmError instanceof ApiError ? (
          <p className="field-error" role="alert">
            {measurementErrorText(confirmError.code)}
            {confirmError.detail && typeof confirmError.detail === 'object' ? (
              <code> {JSON.stringify(confirmError.detail)}</code>
            ) : null}
          </p>
        ) : null}
        <Button variant="primary" busy={busy} disabled={!allDone || !sampleMatches} onClick={confirm}>
          {ko.measurement.confirmButton}
        </Button>
      </section>
      {confirmed ? (
        <>
          <ItemCountsTable doc={confirmed.body} />
          <HarmanSection key={confirmed.version} mapping={mapping.body} doc={confirmed.body} />
        </>
      ) : null}
    </>
  );
}

export function MeasurementStep() {
  const { project, meta } = useWorkspace();
  const mapping = useDoc<MappingDoc>(project.id, 'mapping');
  const measurement = useDoc<MeasurementDoc>(project.id, 'measurement');
  const draft = useDoc<MeasurementDraft>(project.id, 'measurement_draft');
  const loading = mapping.isLoading || measurement.isLoading || draft.isLoading || meta === undefined;
  return (
    <section className="step step-wide">
      <h1>{ko.measurement.title}</h1>
      <ErrorNotice error={mapping.error ?? measurement.error} />
      {loading ? <p className="muted">{ko.common.loading}</p> : null}
      {!loading && mapping.data === null ? (
        <p className="notice notice-warn">{ko.measurement.noMapping}</p>
      ) : null}
      {!loading && mapping.data && meta ? (
        <MeasurementWork
          key={`m${mapping.data.version}-s${measurement.data?.version ?? 0}`}
          mapping={mapping.data}
          meta={meta}
          saved={measurement.data ?? null}
          draft={draft.data ?? null}
        />
      ) : null}
    </section>
  );
}
