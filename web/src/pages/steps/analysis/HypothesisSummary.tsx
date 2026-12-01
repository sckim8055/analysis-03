// 가설 요약: POST /hypotheses/evaluate → 판정 표(자동·최종·기준·근거 셀·비고·사용자 판정),
// "사용자 판정 필요" 목록(조건부 효과 표와 함께), 수동 판정 대화상자 → POST …/override.
import { useMutation } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Badge, type BadgeTone } from '../../../components/Badge';
import { Button } from '../../../components/Button';
import { Dialog } from '../../../components/Dialog';
import { Field } from '../../../components/Field';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { api } from '../../../api/client';
import { useInvalidatePlan, usePlan, useRunTables } from '../../../api/hooks';
import { useEvaluation } from './hooks';
import { baseIdOf, tableVisible } from './logic';
import { F4Error, Paragraphs, ThesisTable } from './parts';
import { useGroupNaming } from './ResultBrowser';
import type {
  HypothesisResult,
  HypothesisResultChild,
  PlanAnalysis,
  Verdict,
} from '../../../api/types-results';

const LEAF_STATUSES = ['supported', 'rejected', 'undetermined'];
const PARENT_STATUSES = ['채택', '기각', '부분채택', '보류'];

function decisionTone(decision: string): BadgeTone {
  if (decision === '채택') return 'ok';
  if (decision === '기각') return 'danger';
  if (decision === '부분채택') return 'warn';
  return 'neutral';
}

/** 자동 판정 이름 (하위 판정 코드는 한국어로, 상위 판정은 서버 이름 그대로). */
function autoText(v: Verdict): string {
  return v.type === 'leaf' ? (ko.analysis.leaf[v.auto_status] ?? v.auto_status) : v.auto_status;
}

function needsUser(v: Verdict): boolean {
  return (v.status === 'undetermined' || v.status === '보류') && v.decided_by !== 'user';
}

function notesOf(h: Pick<HypothesisResult, 'verdict' | 'separately_estimated'>): string[] {
  const out: string[] = [];
  const v = h.verdict;
  if (v.reason) out.push(ko.analysis.reason[v.reason] ?? v.reason);
  for (const n of v.notes ?? []) if (!out.includes(n)) out.push(n);
  if (h.separately_estimated) out.push(ko.analysis.separately);
  if (v.decided_by === 'user' && v.override_reason) out.push(ko.analysis.decidedByUser(v.override_reason));
  return out;
}

function Evidence({
  addresses,
  analysisId,
  analyses,
}: {
  addresses: string[];
  analysisId: string | null;
  analyses: PlanAnalysis[];
}) {
  if (addresses.length === 0) return <span className="muted">{ko.analysis.noEvidence}</span>;
  const a = analyses.find((x) => x.id === analysisId);
  const base = a ? baseIdOf(a) : analysisId;
  return (
    <ul className="evidence-list">
      {addresses.map((addr) => (
        <li key={addr}>
          {base ? (
            <Link
              to={`?view=results&a=${encodeURIComponent(base)}&cell=${encodeURIComponent(addr)}`}
              aria-label={ko.analysis.evidenceTo(addr)}
            >
              <code>{addr}</code>
            </Link>
          ) : (
            <code>{addr}</code>
          )}
        </li>
      ))}
    </ul>
  );
}

interface RowItem {
  id: string;
  text: string | null;
  kind: string;
  verdict: Verdict;
  method: string | null;
  criterion: string | null;
  multi_index_rule?: string;
  analysis_id: string | null;
  separately_estimated: boolean;
  depth: number;
  groups: Verdict[];
  /** 서버가 정한 표시 번호 (H1, H1-1 …; id 는 내부 키라 번호로 보이지 않음) */
  number: string;
}

function rowsOf(results: HypothesisResult[]): RowItem[] {
  const out: RowItem[] = [];
  for (const h of results) {
    out.push({
      id: h.id,
      text: h.text,
      kind: h.kind,
      verdict: h.verdict,
      method: h.method,
      criterion: h.criterion,
      multi_index_rule: h.multi_index_rule,
      analysis_id: h.analysis_id,
      separately_estimated: h.separately_estimated,
      depth: 0,
      groups: h.groups.map((g) => g.verdict),
      number: h.display_number ?? '',
    });
    h.children.forEach((c: HypothesisResultChild, i) =>
      out.push({
        id: c.id,
        text: c.text,
        kind: h.kind,
        verdict: c.verdict,
        method: c.method,
        criterion: c.criterion,
        analysis_id: c.analysis_id,
        separately_estimated: c.separately_estimated,
        depth: 1,
        groups: h.groups.map((g) => g.children[i]?.verdict).filter((v): v is Verdict => v !== undefined),
        number: c.display_number ?? '',
      }),
    );
  }
  return out;
}

function OverrideDialog({ pid, row, onClose }: { pid: string; row: RowItem; onClose: () => void }) {
  const toast = useToast();
  const invalidate = useInvalidatePlan(pid);
  const options = row.verdict.type === 'leaf' ? LEAF_STATUSES : PARENT_STATUSES;
  const [status, setStatus] = useState(
    options.includes(row.verdict.status) ? row.verdict.status : options[0]!,
  );
  const [reason, setReason] = useState('');
  const [tried, setTried] = useState(false);
  const blank = reason.trim().length === 0;
  const save = useMutation({
    mutationFn: () => api.overrideHypothesis(pid, row.id, status, reason.trim()),
    onSuccess: async () => {
      toast.show(ko.analysis.overrideSaved(row.number), 'ok');
      await invalidate();
      onClose();
    },
  });
  const label = (s: string) => (row.verdict.type === 'leaf' ? (ko.analysis.leaf[s] ?? s) : s);
  return (
    <Dialog
      open
      title={ko.analysis.overrideTitle(row.number)}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{ko.common.cancel}</Button>
          <Button
            variant="primary"
            busy={save.isPending}
            onClick={() => {
              setTried(true);
              if (!blank) save.mutate();
            }}
          >
            {ko.analysis.overrideSave}
          </Button>
        </>
      }
    >
      {row.text ? <p>{row.text}</p> : null}
      <Field label={ko.analysis.overrideStatus}>
        {(c) => (
          <select {...c} value={status} onChange={(e) => setStatus(e.target.value)}>
            {options.map((s) => (
              <option key={s} value={s}>
                {label(s)}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field
        label={ko.analysis.overrideReason}
        error={tried && blank ? ko.analysis.overrideReasonRequired : undefined}
      >
        {(c) => (
          <textarea
            {...c}
            rows={3}
            value={reason}
            maxLength={500}
            onChange={(e) => setReason(e.target.value)}
            required
          />
        )}
      </Field>
      {save.error ? <F4Error error={save.error} /> : null}
    </Dialog>
  );
}

function ConditionalTables({ pid, runId }: { pid: string; runId: string | null }) {
  const q = useRunTables(pid, runId);
  if (runId === null) return <p className="muted">{ko.analysis.noCondTables}</p>;
  if (q.isLoading) return <p className="muted">{ko.common.loading}</p>;
  if (q.error) return <F4Error error={q.error} />;
  const show = new Set(['indirect', 'conditional_effects']);
  const hidden = new Set((q.data?.output_blocks ?? []).map((b) => b.block).filter((b) => !show.has(b)));
  const tables = (q.data?.tables ?? []).filter((t) => t.blocks.length > 0 && tableVisible(t, hidden));
  if (tables.length === 0) return <p className="muted">{ko.analysis.noCondTables}</p>;
  return (
    <div aria-label={ko.analysis.condTables}>
      {tables.map((t, i) => (
        <ThesisTable key={i} table={t} index={i} />
      ))}
    </div>
  );
}

export function HypothesisSummary({ pid }: { pid: string }) {
  const ev = useEvaluation(pid);
  const plan = usePlan(pid);
  const naming = useGroupNaming(pid);
  const [editing, setEditing] = useState<RowItem | null>(null);
  if (ev.isLoading) return <p className="muted">{ko.common.loading}</p>;
  if (ev.error) return <F4Error error={ev.error} />;
  if (!ev.data) return <p className="muted">{ko.analysis.hypNoPlan}</p>;
  const results = ev.data.results;
  const rows = rowsOf(results);
  const analyses = plan.data?.body.analyses ?? [];
  const groupCodes = results[0]?.groups.map((g) => g.value) ?? [];
  const groupVar = (plan.data?.body.settings.comparison_group as string | null | undefined) ?? null;
  const pending = results.filter((h) => needsUser(h.verdict));
  return (
    <section className="hyp-summary" aria-labelledby="hyp-title">
      <h2 id="hyp-title">
        {ko.analysis.hypTitle}{' '}
        <Button variant="ghost" onClick={() => void ev.refetch()}>
          {ko.analysis.hypRefresh}
        </Button>
      </h2>
      <div className="thesis-scroll">
        <table className="simple-table hyp-table">
          <thead>
            <tr>
              <th scope="col">{ko.analysis.hypCols.id}</th>
              <th scope="col">{ko.analysis.hypCols.text}</th>
              <th scope="col">{ko.analysis.hypCols.auto}</th>
              <th scope="col">{ko.analysis.hypCols.final}</th>
              {groupCodes.map((c) => (
                <th key={String(c)} scope="col">
                  {ko.analysis.hypGroupCol(
                    groupVar ? naming.label({ variable: groupVar, value: c }) : String(c),
                  )}
                </th>
              ))}
              <th scope="col">{ko.analysis.hypCols.criterion}</th>
              <th scope="col">{ko.analysis.hypCols.evidence}</th>
              <th scope="col">{ko.analysis.hypCols.notes}</th>
              <th scope="col">{ko.analysis.hypCols.user}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} data-testid={`hyp-${r.id}`} className={r.depth > 0 ? 'hyp-child' : undefined}>
                <th scope="row">{r.number}</th>
                <td>{r.text}</td>
                <td>{autoText(r.verdict)}</td>
                <td>
                  <Badge tone={decisionTone(r.verdict.decision)}>{r.verdict.decision}</Badge>
                </td>
                {groupCodes.map((c, i) => (
                  <td key={String(c)}>{r.groups[i]?.decision ?? ''}</td>
                ))}
                <td>
                  {r.criterion
                    ? (ko.analysis.criteria[r.criterion] ?? r.criterion)
                    : ko.analysis.criterionNone}
                  {r.kind === 'moderated_mediation' && r.multi_index_rule ? (
                    <div className="muted small">{ko.analysis.multiRule(r.multi_index_rule)}</div>
                  ) : null}
                </td>
                <td>
                  <Evidence addresses={r.verdict.evidence} analysisId={r.analysis_id} analyses={analyses} />
                </td>
                <td>
                  {notesOf(r).map((n) => (
                    <div key={n}>{n}</div>
                  ))}
                </td>
                <td>
                  <Button variant="ghost" onClick={() => setEditing(r)}>
                    {ko.analysis.overrideButton(r.number)}
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <section aria-labelledby="need-user" className="need-user">
        <h3 id="need-user">{ko.analysis.needUserTitle}</h3>
        {pending.length === 0 ? (
          <p className="muted">{ko.analysis.needUserNone}</p>
        ) : (
          <>
            <p>{ko.analysis.needUserHint}</p>
            {pending.map((h) => (
              <article key={h.id} className="need-user-item" data-testid={`need-user-${h.id}`}>
                <h4>
                  {h.display_number ?? ''} {h.text}
                </h4>
                <Paragraphs paragraphs={[h.paragraph]} />
                <ConditionalTables pid={pid} runId={h.run_id} />
                <Button variant="primary" onClick={() => setEditing(rows.find((r) => r.id === h.id) ?? null)}>
                  {ko.analysis.overrideButton(h.display_number ?? '')}
                </Button>
              </article>
            ))}
          </>
        )}
      </section>
      {editing ? <OverrideDialog pid={pid} row={editing} onClose={() => setEditing(null)} /> : null}
    </section>
  );
}
