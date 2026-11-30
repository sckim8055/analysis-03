// 분석 계획 미리보기: 분석 단위·하위요인 투입 방식(계획 설정) → POST /plan → 가설별 계획 표.
// POST /plan 은 저장된 연구모형·가설 문서로 계획을 만들어 계획 문서(버전)로 저장한다.
// 나머지 계획 설정은 저장된 계획의 값을 그대로 보낸다 (서버가 채운 키는 뺌).
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Badge } from '../../../components/Badge';
import { Button } from '../../../components/Button';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { modelApi, modelKeys, PLAN_SETTING_KEYS, usePlanDoc } from './api';
import { ApiErrorView } from './ApiErrorView';
import { describeIssue } from './describe';
import type { PlanBody, PlanIssue, PlanLink, PlanSettingsBody } from './types';

type Unit = 'variable' | 'sub_factor';
type Entry = 'simultaneous' | 'single';

function methodText(l: PlanLink): string {
  if (l.analysis === null) {
    const reason = l.decision && typeof l.decision.not_planned === 'string' ? l.decision.not_planned : '';
    return ko.hypotheses.notPlanned(reason);
  }
  if (l.method === 'process' && l.model !== null) return ko.hypotheses.methodProcess(String(l.model));
  if (l.method === 'baron_kenny') return ko.hypotheses.methodBaronKenny;
  if (l.method === 'regression') return ko.hypotheses.methodRegression;
  return l.method ?? '';
}

function IssueList({ issues }: { issues: PlanIssue[] }) {
  if (issues.length === 0) return <span className="muted">{ko.hypotheses.noIssues}</span>;
  return (
    <ul className="mv-issues">
      {issues.map((i, n) => (
        <li key={n}>
          <Badge tone={i.level === 'error' ? 'danger' : i.level === 'warning' ? 'warn' : 'neutral'}>
            {ko.hypotheses.issueLevel[i.level] ?? i.level}
          </Badge>{' '}
          <code>{i.code}</code> {describeIssue(i)}
        </li>
      ))}
    </ul>
  );
}

export function PlanTable({ plan }: { plan: PlanBody }) {
  const byHyp = (id: string) => plan.issues.filter((i) => i.detail.hypothesis === id);
  const general = plan.issues.filter((i) => typeof i.detail.hypothesis !== 'string');
  const c = ko.hypotheses.planColumns;
  return (
    <>
      <div className="scroll-x">
        <table className="simple-table compact mv-plan-table">
          <thead>
            <tr>
              <th scope="col">{c.hypothesis}</th>
              <th scope="col">{c.kind}</th>
              <th scope="col">{c.method}</th>
              <th scope="col">{c.criterion}</th>
              <th scope="col">{c.separately}</th>
              <th scope="col">{c.issues}</th>
            </tr>
          </thead>
          <tbody>
            {plan.links.map((l) => (
              <tr key={l.hypothesis}>
                <th scope="row">{l.hypothesis}</th>
                <td>{ko.hypotheses.kinds[l.kind] ?? l.kind}</td>
                <td>{methodText(l)}</td>
                <td>{l.criterion ? (ko.hypotheses.methods[l.criterion] ?? l.criterion) : ko.common.none}</td>
                <td>{l.separately_estimated ? ko.hypotheses.separatelyYes : ko.hypotheses.separatelyNo}</td>
                <td>
                  <IssueList issues={byHyp(l.hypothesis)} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {general.length > 0 ? (
        <section aria-label={ko.hypotheses.generalIssues}>
          <h4>{ko.hypotheses.generalIssues}</h4>
          <IssueList issues={general} />
        </section>
      ) : null}
    </>
  );
}

export function PlanPreview({ pid, canMake }: { pid: string; canMake: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const stored = usePlanDoc(pid);
  const storedSettings = stored.data?.body.settings ?? {};
  const [unit, setUnit] = useState<Unit | null>(null);
  const [entry, setEntry] = useState<Entry | null>(null);
  const curUnit = unit ?? (storedSettings.unit as Unit | undefined) ?? 'variable';
  const curEntry = entry ?? (storedSettings.sub_factor_entry as Entry | undefined) ?? 'simultaneous';

  const make = useMutation({
    mutationFn: () => {
      const base: Record<string, unknown> = {};
      for (const k of PLAN_SETTING_KEYS) if (k in storedSettings) base[k] = storedSettings[k];
      const settings = { ...base, unit: curUnit, sub_factor_entry: curEntry } as PlanSettingsBody;
      return modelApi.makePlan(pid, settings);
    },
    onSuccess: (res) => {
      toast.show(ko.hypotheses.planMade(String(res.version)), 'ok');
      qc.setQueryData(modelKeys.doc(pid, 'plan'), {
        version: res.version,
        created_at: res.created_at,
        body: res.body,
      });
      void qc.invalidateQueries({ queryKey: modelKeys.workspace(pid) });
    },
  });

  const plan = stored.data?.body as PlanBody | undefined;
  return (
    <section className="mv-plan panel" aria-labelledby="mv-plan-title">
      <h2 id="mv-plan-title">{ko.hypotheses.planTitle}</h2>
      <p className="mv-small muted">{ko.hypotheses.planHint}</p>
      <div className="inline-form">
        <label className="field">
          <span className="field-label">{ko.hypotheses.unit}</span>
          <select value={curUnit} onChange={(e) => setUnit(e.target.value as Unit)}>
            {(['variable', 'sub_factor'] as const).map((u) => (
              <option key={u} value={u}>
                {ko.hypotheses.units[u]}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="field-label">{ko.hypotheses.entry}</span>
          <select value={curEntry} onChange={(e) => setEntry(e.target.value as Entry)}>
            {(['simultaneous', 'single'] as const).map((u) => (
              <option key={u} value={u}>
                {ko.hypotheses.entries[u]}
              </option>
            ))}
          </select>
        </label>
        <Button variant="primary" disabled={!canMake} busy={make.isPending} onClick={() => make.mutate()}>
          {ko.hypotheses.makePlan}
        </Button>
      </div>
      {!canMake ? <p className="mv-small muted">{ko.hypotheses.planNeedsSave}</p> : null}
      {make.error ? <ApiErrorView error={make.error} /> : null}
      {stored.error ? <ApiErrorView error={stored.error} /> : null}
      {plan && Array.isArray(plan.links) ? <PlanTable plan={plan} /> : null}
    </section>
  );
}
