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
  MappingDoc,
  MeasurementDoc,
  MeasurementDraft,
  StoredDoc,
  Thresholds,
} from '../../../api/types-analysis';
import type { Meta, ThresholdKey } from '../../../api/types-workspace';
import { Button } from '../../../components/Button';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { ProgressBar } from '../../../components/ProgressBar';
import { useToast } from '../../../components/Toast';
import { errorText, jobErrorMessage, ko } from '../../../i18n/ko';
import { formatCount, percent } from '../../../lib/counts';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { useStepActions } from '../actions/StepActions';
import {
  analysisId,
  efaGroups,
  efaRequest,
  EIGEN_RANGE,
  effectiveBlocks,
  extractionDoc,
  factorsFor,
  harmanRequest,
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
import { VariableBlock, type BlockItem } from './VariableBlock';
import { Collapsible } from '../../../components/Collapsible';
import { ParagraphText, ResultTable, VerificationBadge } from './ResultTable';
import { isActive, useRunSet, type RunSpec, type RunState } from './useRunSet';
import { WorkerOfflineNotice } from '../../../components/WorkerOfflineNotice';
import '../steps-f2.css';
import '../f7/measurement.css';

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
/** F7: 문항 제외·설정을 바꾼 뒤 다시 계산하기까지 (앞 작업은 취소) */
export const RERUN_DEBOUNCE_MS = 600;

function defaultSettings(meta: Meta): Settings {
  const thresholds = Object.fromEntries(
    THRESHOLD_KEYS.map((k) => [k, meta.efa_thresholds[k].default]),
  ) as Thresholds;
  return {
    scope: 'variable',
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
  const eigen = meta.efa_eigenvalue ?? EIGEN_RANGE;
  return (
    <section className="panel settings-panel msettings" aria-labelledby="efa-settings-title">
      <h2 id="efa-settings-title" className="visually-hidden">
        {ko.measurement.settingsTitle}
      </h2>
      <fieldset className="mseg">
        <legend>{ko.measurement.scope}</legend>
        {(['variable', 'type', 'chosen'] as ScopeChoice[]).map((c) => (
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
      <fieldset className="mseg">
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
            min={eigen.min}
            max={eigen.max}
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
      <Collapsible summary={ko.measurementF7.thresholdsSummary} className="mthresholds">
        <fieldset>
          <legend>{ko.measurement.thresholds}</legend>
          <p className="muted small">{ko.measurement.thresholdsHint}</p>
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
      </Collapsible>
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
      <WorkerOfflineNotice waiting={st?.status === 'queued'} />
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
  const { project, ws, refreshWorkspace } = useWorkspace();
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
  const efa = useRunSet(project.id, sampleId, efaSpecs, sampleMatches, RERUN_DEBOUNCE_MS);
  const rel = useRunSet(project.id, sampleId, relSpecs, sampleMatches, RERUN_DEBOUNCE_MS);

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

  // F7: 한 번 누르면 제외, 다시 누르면 포함 (제안의 "적용" 도 같은 동작; 사유는 선택)
  function toggle(item: string, reason?: string) {
    setS((prev) =>
      prev.excluded.some((e) => e.item === item)
        ? { ...prev, excluded: prev.excluded.filter((e) => e.item !== item) }
        : { ...prev, excluded: [...prev.excluded, { item, reason: reason ?? '' }] },
    );
  }
  function setReason(item: string, reason: string) {
    setS((prev) => ({
      ...prev,
      excluded: prev.excluded.map((e) => (e.item === item ? { ...e, reason } : e)),
    }));
  }
  const blockItems = (g: EfaGroup): BlockItem[] =>
    mapping.body.variables
      .filter((v) => g.variables.includes(v.name))
      .flatMap((v) =>
        v.sub_factors.flatMap((sf) =>
          sf.items.map((i) => ({
            name: i.name,
            variable: v.name,
            sub: sf.name,
            multiSub: v.sub_factors.length > 1,
          })),
        ),
      );
  const inBlocks = new Set(groups.flatMap((g) => g.variables));
  const activeCount = [...Object.values(efa.states), ...Object.values(rel.states)].filter(isActive).length;

  /** 측정 모형 확정 (아래 단추와 단계 이동 막대의 저장이 같이 씀). 성공하면 true. */
  async function confirm(): Promise<boolean> {
    if (sampleId === undefined) return false;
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
      return true;
    } catch (err) {
      setConfirmError(err);
      return false;
    } finally {
      setBusy(false);
    }
  }
  // F11: 단계 이동 막대 — 확정한 뒤 설정을 바꿨으면 "저장하지 않은 변경", 저장 = 확정
  useStepActions({
    dirty: changedSinceConfirm,
    save: confirm,
    saving: busy,
    saveBlocked: !sampleMatches
      ? ko.f11.actions.measurementOtherSample
      : !allDone
        ? ko.f11.actions.measurementNotReady
        : null,
  });

  return (
    <>
      {!sampleMatches ? <p className="notice notice-danger">{ko.measurement.mappingOtherSample}</p> : null}
      <p className="muted">{ko.measurement.basedOn(String(mapping.version))}</p>
      <SettingsPanel mapping={mapping.body} meta={meta} s={s} set={set} groups={groups} />
      <WorkerOfflineNotice
        waiting={[...Object.values(efa.states), ...Object.values(rel.states)].some(
          (x) => x?.status === 'queued',
        )}
      />
      <div className="step-actions mrun-bar">
        {efa.anyActive || rel.anyActive ? (
          <>
            <span className="mblock-running" role="status">
              <span className="spinner" aria-hidden="true" />
              {ko.measurementF7.runningAll(formatCount(activeCount))}
            </span>
            <Button
              onClick={() => {
                void efa.cancel();
                void rel.cancel();
              }}
            >
              {ko.measurement.cancel}
            </Button>
          </>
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
          <span className="muted small">{ko.measurementF7.itemsHint}</span>
        )}
      </div>
      {groups.length === 0 ? <p className="muted">{ko.measurement.noGroups}</p> : null}
      {groups.map((g) => (
        <VariableBlock
          key={g.key}
          g={g}
          items={blockItems(g)}
          st={efa.states[g.key]}
          sg={suggestions.get(g.key)?.data}
          sgError={suggestions.get(g.key)?.error ?? null}
          scales={scales
            .filter((r) => g.variables.includes(r.variable))
            .map((r) => ({ scale: r, st: rel.states[r.key] }))}
          excluded={s.excluded}
          onToggle={toggle}
          onReason={setReason}
        />
      ))}
      {scales.some((r) => !inBlocks.has(r.variable)) ? (
        <>
          <h2>{ko.measurementF7.otherScales}</h2>
          {scales
            .filter((r) => !inBlocks.has(r.variable))
            .map((r) => (
              <ReliabilitySection key={r.key} r={r} st={rel.states[r.key]} />
            ))}
        </>
      ) : null}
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
        <Button
          variant="primary"
          busy={busy}
          disabled={!allDone || !sampleMatches}
          onClick={() => void confirm()}
        >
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
