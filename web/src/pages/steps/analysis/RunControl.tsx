// 분석 실행: 설정 → POST /plan → 계획 표(분석·점검) → POST /plan/run → GET /plan/status 실시간 상태.
import { useMutation } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { Badge, type BadgeTone } from '../../../components/Badge';
import { Button } from '../../../components/Button';
import { Field } from '../../../components/Field';
import { ProgressBar } from '../../../components/ProgressBar';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { displayCell, parseStrictNumber } from '../../../lib/cells';
import { formatCount, percent } from '../../../lib/counts';
import { BOOT_MIN, bootMax } from '../../../lib/limits';
import { api } from '../../../api/client';
import { useCategories, useInvalidatePlan, useMeta, usePlan } from '../../../api/hooks';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { usePlanStatus } from './hooks';
import { analysisVariables, hasActiveJobs, needsRerun, requestSettings } from './logic';
import { WorkerOfflineNotice } from '../../../components/WorkerOfflineNotice';
import { F4Error, f4ErrorText } from './parts';
import type { PlanBody, PlanIssue, PlanSettingsBody, PlanStatusItem } from '../../../api/types-results';
import type { CategoryVariable } from '../../../api/types-workspace';

type Which = 'standard' | 'hypotheses' | 'all';

interface FormState {
  unit: string;
  sub_factor_entry: string;
  mediation_criterion: string;
  bootChoice: '0' | '5000' | '10000' | 'custom';
  bootCustom: string;
  conf: string;
  comparison_group: string;
  efa_extraction: string;
  efa_mineigen: string;
  efa_scope: string;
  group_efa: boolean;
}

const CONF_OPTIONS = ['90', '95', '99'];

function formFrom(settings: Record<string, unknown> | undefined): FormState {
  const s = settings ?? {};
  const boot = typeof s.boot === 'number' ? s.boot : 5000;
  const choice = boot === 0 ? '0' : boot === 5000 ? '5000' : boot === 10000 ? '10000' : 'custom';
  return {
    unit: typeof s.unit === 'string' ? s.unit : 'variable',
    sub_factor_entry: typeof s.sub_factor_entry === 'string' ? s.sub_factor_entry : 'simultaneous',
    mediation_criterion: typeof s.mediation_criterion === 'string' ? s.mediation_criterion : 'bootstrap',
    bootChoice: choice,
    bootCustom: choice === 'custom' ? displayCell(boot) : '',
    conf: typeof s.conf === 'number' ? displayCell(s.conf) : '95',
    comparison_group: typeof s.comparison_group === 'string' ? s.comparison_group : '',
    efa_extraction: typeof s.efa_extraction === 'string' ? s.efa_extraction : 'eigen',
    efa_mineigen: typeof s.efa_mineigen === 'number' ? displayCell(s.efa_mineigen) : '1',
    efa_scope: typeof s.efa_scope === 'string' ? s.efa_scope : 'pooled',
    group_efa: s.group_efa === true,
  };
}

/** 계획에 조절된 매개 가설이 있으면 부트스트랩을 끌 수 없다 (plan 4.8). */
function bootRequired(plan: PlanBody | undefined): boolean {
  if (!plan) return false;
  return (
    plan.links.some((l) => l.kind === 'moderated_mediation') ||
    plan.issues.some((i) => i.code === 'bootstrap_required')
  );
}

function issueTone(level: string): BadgeTone {
  return level === 'error' ? 'danger' : level === 'warning' ? 'warn' : 'info';
}

function detailText(detail: Record<string, unknown>): string {
  return Object.entries(detail)
    .map(
      ([k, v]) =>
        `${k}=${Array.isArray(v) ? v.map(String).join('·') : typeof v === 'object' && v !== null ? JSON.stringify(v) : String(v)}`,
    )
    .join(', ');
}

export function IssueList({ issues }: { issues: readonly PlanIssue[] }) {
  if (issues.length === 0) return <p className="muted">{ko.analysis.noIssues}</p>;
  return (
    <ul className="issue-list">
      {issues.map((i, k) => (
        <li key={k} data-code={i.code}>
          <Badge tone={issueTone(i.level)}>{ko.analysis.levels[i.level] ?? i.level}</Badge>{' '}
          <span>{ko.analysis.issue[i.code] ?? i.code}</span>{' '}
          <span className="muted small">
            ({ko.analysis.issueDetail}: <code>{i.code}</code>
            {Object.keys(i.detail).length > 0 ? `, ${detailText(i.detail)}` : ''})
          </span>
        </li>
      ))}
    </ul>
  );
}

function SettingsForm({
  pid,
  plan,
  demographics,
}: {
  pid: string;
  plan: PlanBody | undefined;
  demographics: CategoryVariable[];
}) {
  const toast = useToast();
  const invalidate = useInvalidatePlan(pid);
  const [f, setF] = useState<FormState>(() => formFrom(plan?.settings));
  useEffect(() => setF(formFrom(plan?.settings)), [plan?.hash, plan?.settings]);
  const set = <K extends keyof FormState>(k: K, v: FormState[K]) => setF((x) => ({ ...x, [k]: v }));
  const noOff = bootRequired(plan);

  const meta = useMeta();
  const maxBoot = bootMax(meta.data);
  const bootRange = [formatCount(BOOT_MIN), formatCount(maxBoot)] as const;
  const customBoot = parseStrictNumber(f.bootCustom);
  const bootError =
    f.bootChoice === 'custom' &&
    (customBoot === null || !Number.isInteger(customBoot) || customBoot < BOOT_MIN || customBoot > maxBoot)
      ? ko.analysis.bootInvalid(...bootRange)
      : undefined;
  const mineigen = parseStrictNumber(f.efa_mineigen);
  const mineigenError = mineigen === null || mineigen < 0 ? ko.analysis.efaMineigenInvalid : undefined;

  const make = useMutation({
    mutationFn: () => {
      const boot = f.bootChoice === 'custom' ? customBoot! : Number(f.bootChoice);
      const sameGroup = (plan?.settings.comparison_group ?? '') === f.comparison_group;
      const settings: Partial<PlanSettingsBody> = {
        ...requestSettings(plan?.settings),
        unit: f.unit as PlanSettingsBody['unit'],
        sub_factor_entry: f.sub_factor_entry as PlanSettingsBody['sub_factor_entry'],
        mediation_criterion: f.mediation_criterion as PlanSettingsBody['mediation_criterion'],
        boot,
        conf: Number(f.conf),
        comparison_group: f.comparison_group === '' ? null : f.comparison_group,
        efa_extraction: f.efa_extraction as PlanSettingsBody['efa_extraction'],
        efa_mineigen: mineigen!,
        efa_scope: f.efa_scope as PlanSettingsBody['efa_scope'],
        group_efa: f.group_efa,
      };
      if (!sameGroup || settings.comparison_group === null) settings.comparison_codes = null;
      return api.makePlan(pid, settings);
    },
    onSuccess: async (d) => {
      toast.show(
        d.created ? ko.analysis.planMade(String(d.version)) : ko.analysis.planSame(String(d.version)),
        'ok',
      );
      await invalidate();
    },
  });

  const radio = (name: keyof FormState, label: string, options: Record<string, string>) => (
    <fieldset className="radio-group">
      <legend>{label}</legend>
      {Object.entries(options).map(([v, text]) => (
        <label key={v} className="check">
          <input
            type="radio"
            name={name}
            value={v}
            checked={f[name] === v}
            onChange={() => set(name, v as never)}
          />
          {text}
        </label>
      ))}
    </fieldset>
  );

  return (
    <form
      className="plan-settings"
      aria-label={ko.analysis.settingsTitle}
      onSubmit={(e) => {
        e.preventDefault();
        if (!bootError && !mineigenError) make.mutate();
      }}
    >
      <h2>{ko.analysis.settingsTitle}</h2>
      <p className="muted">{ko.analysis.settingsHint}</p>
      {radio('unit', ko.analysis.unit, ko.analysis.units)}
      {radio('sub_factor_entry', ko.analysis.entry, ko.analysis.entries)}
      {radio('mediation_criterion', ko.analysis.criterion, ko.analysis.criteria)}
      <fieldset className="radio-group">
        <legend>{ko.analysis.boot}</legend>
        {(['5000', '10000', 'custom', '0'] as const).map((v) => (
          <label key={v} className="check">
            <input
              type="radio"
              name="boot"
              value={v}
              checked={f.bootChoice === v}
              disabled={v === '0' && noOff}
              onChange={() => set('bootChoice', v)}
            />
            {ko.analysis.bootOptions[v]}
          </label>
        ))}
        {noOff ? <div className="field-hint">{ko.analysis.bootOffBlocked}</div> : null}
        {f.bootChoice === 'custom' ? (
          <Field
            label={ko.analysis.bootCustom}
            hint={ko.analysis.bootCustomHint(...bootRange)}
            error={bootError}
          >
            {(c) => (
              <input
                {...c}
                type="number"
                min={BOOT_MIN}
                max={maxBoot}
                step={1}
                inputMode="numeric"
                value={f.bootCustom}
                onChange={(e) => set('bootCustom', e.target.value)}
              />
            )}
          </Field>
        ) : null}
      </fieldset>
      <Field label={ko.analysis.conf}>
        {(c) => (
          <select {...c} value={f.conf} onChange={(e) => set('conf', e.target.value)}>
            {(CONF_OPTIONS.includes(f.conf) ? CONF_OPTIONS : [...CONF_OPTIONS, f.conf]).map((v) => (
              <option key={v} value={v}>
                {v}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label={ko.analysis.group}>
        {(c) => (
          <select {...c} value={f.comparison_group} onChange={(e) => set('comparison_group', e.target.value)}>
            <option value="">{ko.analysis.groupNone}</option>
            {demographics.map((d) => (
              <option key={d.column} value={d.column}>
                {ko.groupSelect.option(d.column, formatCount(d.categories.length))}
              </option>
            ))}
          </select>
        )}
      </Field>
      <fieldset className="efa">
        <legend>{ko.analysis.efaTitle}</legend>
        {radio('efa_extraction', ko.analysis.efaExtraction, ko.analysis.efaExtractions)}
        <Field label={ko.analysis.efaMineigen} error={mineigenError}>
          {(c) => (
            <input
              {...c}
              inputMode="decimal"
              value={f.efa_mineigen}
              onChange={(e) => set('efa_mineigen', e.target.value)}
            />
          )}
        </Field>
        {radio('efa_scope', ko.analysis.efaScope, ko.analysis.efaScopes)}
        <label className="check">
          <input type="checkbox" checked={f.group_efa} onChange={(e) => set('group_efa', e.target.checked)} />
          {ko.analysis.groupEfa}
        </label>
      </fieldset>
      {make.error ? <F4Error error={make.error} /> : null}
      <Button type="submit" variant="primary" busy={make.isPending}>
        {ko.analysis.makePlan}
      </Button>
    </form>
  );
}

function StatusRow({
  item,
  plan,
  groupLabel,
  onCancel,
  onRerun,
  busy,
}: {
  item: PlanStatusItem;
  plan: PlanBody;
  groupLabel: string;
  onCancel: (jobId: string, id: string) => void;
  onRerun: (ids: string[]) => void;
  busy: boolean;
}) {
  const a = plan.analyses.find((x) => x.id === item.id);
  const job = item.job;
  const active = job !== null && (job.status === 'queued' || job.status === 'running');
  const shown = job !== null && item.status === 'pending' ? job.status : item.status;
  const total = job?.total ?? null;
  return (
    <tr data-testid={`status-${item.id}`}>
      <th scope="row">{item.id}</th>
      <td>{ko.analysis.sections[item.section] ?? item.section}</td>
      <td>{ko.analysis.purposes[item.purpose] ?? item.purpose}</td>
      <td>{a ? analysisVariables(a) : ''}</td>
      <td>{groupLabel}</td>
      <td>
        <Badge
          tone={shown === 'done' ? 'ok' : shown === 'failed' || shown === 'cancelled' ? 'danger' : 'neutral'}
        >
          {ko.analysis.statuses[shown] ?? shown}
        </Badge>
        {item.stale ? (
          <>
            {' '}
            <Badge tone="warn">{ko.analysis.staleLabel}</Badge>
          </>
        ) : null}
      </td>
      <td>
        {job !== null && job.status === 'running' && total !== null && total > 0 ? (
          <ProgressBar
            value={percent(job.progress, total)}
            label={ko.analysis.progressLabel(item.id)}
            text={ko.analysis.progressText(formatCount(job.progress), formatCount(total))}
          />
        ) : null}
      </td>
      <td>{item.stale_reasons.map((r) => ko.analysis.staleReasons[r] ?? r).join(', ')}</td>
      <td>
        {active ? (
          <Button variant="ghost" disabled={busy} onClick={() => onCancel(job.id, item.id)}>
            {ko.analysis.cancel(item.id)}
          </Button>
        ) : null}
        {!active && needsRerun(item) ? (
          <Button
            variant="ghost"
            disabled={busy}
            title={ko.analysis.rerunHint}
            onClick={() => onRerun([item.id])}
          >
            {ko.analysis.rerunOne(item.id)}
          </Button>
        ) : null}
      </td>
    </tr>
  );
}

export function RunControl({ pid }: { pid: string }) {
  const toast = useToast();
  const invalidate = useInvalidatePlan(pid);
  const { ws, workspace, workspaceError } = useWorkspace();
  const sampleId = ws.sample?.snapshotId;
  const cats = useCategories(pid, sampleId);
  const plan = usePlan(pid);
  const status = usePlanStatus(pid, plan.data !== null && plan.data !== undefined);
  const body = plan.data?.body;
  const st = status.data ?? undefined;
  const outdated = st?.plan_outdated ?? [];
  const demographics = cats.data?.variables ?? [];

  const run = useMutation({
    mutationFn: async ({ which, replan, ids }: { which: Which; replan: boolean; ids?: string[] }) => {
      if (!sampleId) throw new Error('no sample');
      if (replan) await api.makePlan(pid, requestSettings(body?.settings));
      // ids: 고른 분석만 (POST P/plan/run analysis_ids)
      return api.runPlan(pid, {
        sample_snapshot_id: sampleId,
        which,
        ...(ids !== undefined ? { analysis_ids: ids } : {}),
      });
    },
    onSuccess: async (r) => {
      toast.show(ko.analysis.runSubmitted(formatCount(Object.keys(r.analyses).length)), 'ok');
      await invalidate();
    },
    onError: (e) => toast.show(f4ErrorText(e), 'danger'),
  });
  const replan = useMutation({
    mutationFn: () => api.makePlan(pid, requestSettings(body?.settings)),
    onSuccess: async (d) => {
      toast.show(
        d.created ? ko.analysis.planMade(String(d.version)) : ko.analysis.planSame(String(d.version)),
        'ok',
      );
      await invalidate();
    },
    onError: (e) => toast.show(f4ErrorText(e), 'danger'),
  });
  const cancel = useMutation({
    mutationFn: ({ jobId }: { jobId: string; id: string }) => api.cancelJob(pid, jobId),
    onSuccess: async (_j, v) => {
      toast.show(ko.analysis.cancelled(v.id), 'info');
      await invalidate();
    },
    onError: (e) => toast.show(f4ErrorText(e), 'danger'),
  });

  const groupLabel = (item: PlanStatusItem) =>
    item.group ? ko.analysis.groupValue(item.group.variable, displayCell(item.group.value)) : '';
  const busy = run.isPending || cancel.isPending || replan.isPending;
  const staleItems = (st?.analyses ?? []).filter(needsRerun);
  const outdatedText = outdated.map((s) => ko.analysis.sources[s] ?? s).join(', ');
  const doRun = (which: Which) => run.mutate({ which, replan: outdated.length > 0 });
  const runIds = (ids: string[]) => run.mutate({ which: 'all', replan: outdated.length > 0, ids });

  return (
    <div className="run-control">
      {workspace && workspace.confirmed_sample === null ? (
        <p className="notice notice-warn">{ko.analysis.noSample}</p>
      ) : null}
      {workspaceError ? <F4Error error={workspaceError} /> : null}
      {plan.isLoading ? (
        <p className="muted">{ko.common.loading}</p>
      ) : plan.error ? (
        <F4Error error={plan.error} />
      ) : (
        <SettingsForm pid={pid} plan={body} demographics={demographics} />
      )}
      {plan.data === null ? <p className="muted">{ko.analysis.noPlan}</p> : null}
      {body && plan.data ? (
        <>
          <section aria-labelledby="plan-issues">
            <h2 id="plan-issues">
              {ko.analysis.issuesTitle}{' '}
              <span className="muted small">{ko.analysis.planVersion(String(plan.data.version))}</span>
            </h2>
            <IssueList issues={body.issues} />
          </section>
          <section aria-labelledby="plan-run">
            <h2 id="plan-run">{ko.analysis.runTitle}</h2>
            {outdated.length > 0 ? (
              <div className="notice notice-warn" role="status">
                <p>{ko.analysis.planOutdated(outdatedText)}</p>
                <Button busy={replan.isPending} onClick={() => replan.mutate()}>
                  {ko.analysis.replan}
                </Button>
              </div>
            ) : null}
            <div className="button-row">
              <Button disabled={!sampleId || busy} onClick={() => doRun('standard')}>
                {ko.analysis.runStandard}
              </Button>
              <Button disabled={!sampleId || busy} onClick={() => doRun('hypotheses')}>
                {ko.analysis.runHypotheses}
              </Button>
              <Button variant="primary" disabled={!sampleId || busy} onClick={() => doRun('all')}>
                {ko.analysis.runAll}
              </Button>
              {staleItems.length > 0 ? (
                <Button
                  disabled={!sampleId || busy}
                  title={ko.analysis.rerunHint}
                  onClick={() => runIds(staleItems.map((i) => i.id))}
                >
                  {ko.analysis.rerunStale}
                </Button>
              ) : null}
            </div>
            {run.error ? <F4Error error={run.error} /> : null}
          </section>
          <section aria-labelledby="plan-status">
            <h2 id="plan-status">{ko.analysis.statusTitle}</h2>
            <p className="muted" role="status">
              {hasActiveJobs(st) ? ko.analysis.polling : ko.analysis.idle}{' '}
              <Button variant="ghost" onClick={() => void status.refetch()}>
                {ko.analysis.refresh}
              </Button>
            </p>
            <WorkerOfflineNotice waiting={(st?.analyses ?? []).some((a) => a.job?.status === 'queued')} />
            {status.error ? <F4Error error={status.error} /> : null}
            {st ? (
              <div className="thesis-scroll">
                <table className="simple-table status-table">
                  <thead>
                    <tr>
                      {Object.values(ko.analysis.cols).map((c) => (
                        <th key={c} scope="col">
                          {c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {st.analyses.map((item) => (
                      <StatusRow
                        key={item.id}
                        item={item}
                        plan={body}
                        groupLabel={groupLabel(item)}
                        busy={busy}
                        onCancel={(jobId, id) => cancel.mutate({ jobId, id })}
                        onRerun={runIds}
                      />
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </section>
        </>
      ) : null}
    </div>
  );
}
