// F8: 병합을 바꾸기 전 확인 — 서버 영향 목록(POST …/changes/impact)을 그대로 보여 준다 (화면은 판단하지 않음).
import type { ChangeImpact, ImpactUsage } from '../../../api/types';
import { Button } from '../../../components/Button';
import { Dialog } from '../../../components/Dialog';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { ko } from '../../../i18n/ko';
import { displayCell } from '../../../lib/cells';
import { formatCount } from '../../../lib/counts';

const codes = (values: readonly unknown[]) =>
  values.map((v) => displayCell(typeof v === 'number' || typeof v === 'string' ? v : null)).join(', ');

/** 확인이 필요한가: 낡는 단계나 이 열을 쓰는 곳이 있을 때 (서버가 알려 준 것만으로). */
export function needsConfirmation(impact: ChangeImpact): boolean {
  return impact.stale_steps.length > 0 || impact.usages.length > 0;
}

function usageText(u: ImpactUsage): string {
  const f = ko.remerge.usage[u.kind];
  const base = f
    ? f(
        u.column,
        (u.kind === 'model_node' ? (u.role ?? u.ref) : u.ref) ?? '',
        u.doc_version === null ? '' : String(u.doc_version),
      )
    : `${u.kind} ${u.column}`;
  const notes: string[] = [];
  if (u.removed_codes.length > 0) notes.push(ko.remerge.usageCodes(codes(u.removed_codes)));
  if (u.reference_code_removed) notes.push(ko.remerge.referenceRemoved);
  return notes.length > 0 ? `${base} — ${notes.join(' · ')}` : base;
}

/** 끝난 분석은 열마다 한 줄로 (분석 id 목록; 서버 순서). */
function runsByColumn(usages: readonly ImpactUsage[]): Map<string, string[]> {
  const out = new Map<string, string[]>();
  for (const u of usages) {
    if (u.kind !== 'run') continue;
    out.set(u.column, [...(out.get(u.column) ?? []), u.ref ?? String(u.run_id ?? '')]);
  }
  return out;
}

export function ImpactDialog({
  impact,
  column,
  busy,
  error,
  onCancel,
  onApply,
}: {
  impact: ChangeImpact | null;
  column: string;
  busy: boolean;
  error: unknown;
  onCancel: () => void;
  onApply: () => void;
}) {
  return (
    <Dialog open={impact !== null} title={ko.remerge.dialogTitle} onClose={onCancel}>
      {impact ? (
        <div data-testid="impact">
          <p>{ko.remerge.dialogIntro(column)}</p>
          {impact.columns.length > 0 ? (
            <>
              <h3 className="impact-h">{ko.remerge.columnsTitle}</h3>
              <ul className="impact-list" data-testid="impact-columns">
                {impact.columns.map((c) => (
                  <li key={c.column}>
                    <code>{c.column}</code> {ko.remerge.columnChange[c.change] ?? c.change}
                    {c.removed_codes.length > 0 ? (
                      <> · {ko.remerge.codesRemoved(codes(c.removed_codes))}</>
                    ) : null}
                    {c.added_codes.length > 0 ? <> · {ko.remerge.codesAdded(codes(c.added_codes))}</> : null}
                  </li>
                ))}
              </ul>
            </>
          ) : null}
          {impact.stale_steps.length > 0 ? (
            <>
              <h3 className="impact-h">{ko.remerge.stepsTitle}</h3>
              <ul className="impact-list" data-testid="impact-steps">
                {impact.stale_steps.map((s) => (
                  <li key={s.step}>
                    {ko.remerge.stepLine(String(s.step), s.name)} {s.already ? ko.remerge.already : null}
                  </li>
                ))}
              </ul>
            </>
          ) : null}
          {impact.usages.length > 0 ? (
            <>
              <h3 className="impact-h">{ko.remerge.usagesTitle}</h3>
              <ul className="impact-list" data-testid="impact-usages">
                {impact.usages
                  .filter((u) => u.kind !== 'run')
                  .map((u, i) => (
                    <li
                      key={`${u.kind}|${u.column}|${u.ref ?? ''}|${i}`}
                      className={
                        u.removed_codes.length > 0 || u.reference_code_removed ? 'is-warn' : undefined
                      }
                    >
                      {usageText(u)}
                    </li>
                  ))}
                {[...runsByColumn(impact.usages)].map(([col, ids]) => (
                  <li key={`runs|${col}`}>
                    {ko.remerge.runsUsing(col, formatCount(ids.length), ids.join(', '))}
                  </li>
                ))}
              </ul>
            </>
          ) : null}
          {impact.finished_runs_on_sample > 0 ? (
            <p className="muted small">
              {ko.remerge.runsOnSample(formatCount(impact.finished_runs_on_sample))}
            </p>
          ) : null}
          <ErrorNotice error={error} />
          <div className="dialog-actions">
            <Button onClick={onCancel}>{ko.common.cancel}</Button>
            <Button variant="danger" busy={busy} onClick={onApply}>
              {ko.remerge.apply}
            </Button>
          </div>
        </div>
      ) : null}
    </Dialog>
  );
}
