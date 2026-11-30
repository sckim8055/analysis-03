// F8: 3단계 카드의 범주 병합 — 처음 병합(새 열 만들기)과 다시 정의(덮어쓰기)·묶음 풀기·병합 풀기.
// 바꾸기 전에 서버 영향 목록(dry-run)을 받아, 낡는 것이 있으면 확인 대화상자를 연다 (없으면 바로 적용).
import { useState, type FormEvent } from 'react';
import { api } from '../../../api/client';
import type { Cell, ChangeImpact, ChangeOperation } from '../../../api/types';
import type { Category } from '../../../api/types-workspace';
import { Button } from '../../../components/Button';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { ko } from '../../../i18n/ko';
import { codeKey, displayCell } from '../../../lib/cells';
import { formatCount } from '../../../lib/counts';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { useChangeRunner } from '../useChangeRunner';
import { ImpactDialog, needsConfirmation } from './ImpactDialog';
import { groupsOf, planDrop, planMerge, planUngroup, type MergeGroup, type PlanInput } from './remerge';
import './remerge.css';

export interface MergeControlsProps {
  input: PlanInput;
  /** 고른 원래 범주 (카드의 체크) */
  chosen: Category[];
  /** 원래 열의 지금 라벨 입력값 (자리표시용) */
  labelOf: (code: string) => string;
  /** 새 열의 범주 빈도 (서버; 새 열이 있을 때) */
  derivedCategories: Category[] | undefined;
  onDone: () => void;
}

interface Pending {
  ops: ChangeOperation[];
  impact: ChangeImpact;
  success: string;
}

export function MergeControls({ input, chosen, labelOf, derivedCategories, onDone }: MergeControlsProps) {
  const { project, headId, workspace } = useWorkspace();
  const runner = useChangeRunner();
  const [name, setName] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [pending, setPending] = useState<Pending | null>(null);
  const column = input.column;
  const groups: MergeGroup[] = input.exists ? groupsOf(input.sourceCodes, input.current) : [];
  const countOf = new Map((derivedCategories ?? []).map((c) => [codeKey(c.value), c.count] as const));

  async function apply(ops: ChangeOperation[], success: string) {
    const ok = await runner.run(ops, success);
    if (ok) {
      setPending(null);
      setName('');
      onDone();
    }
  }

  /** 다시 정의·풀기는 언제나, 처음 병합은 확정한 표본이 있을 때만 서버에 영향을 묻는다. */
  async function submit(ops: ChangeOperation[], success: string) {
    setProblem(null);
    runner.setError(null);
    const ask = input.exists || (workspace?.confirmed_sample ?? null) !== null;
    if (!ask || headId === undefined) return apply(ops, success);
    setChecking(true);
    try {
      const impact = await api.changeImpact(project.id, headId, ops);
      if (needsConfirmation(impact)) setPending({ ops, impact, success });
      else await apply(ops, success);
    } catch (err) {
      runner.setError(err);
    } finally {
      setChecking(false);
    }
  }

  async function merge(e: FormEvent) {
    e.preventDefault();
    if (chosen.length < 2) return setProblem(ko.demographics.mergeNeedTwo);
    if (name.trim() === '') return setProblem(ko.demographics.mergeNeedName);
    const plan = planMerge(
      input,
      chosen.map((c) => c.value),
      name.trim(),
    );
    if (plan === null) return;
    await submit(
      [plan.operation],
      input.exists ? ko.remerge.remerged(column) : ko.demographics.merged(column),
    );
  }

  async function ungroup(code: Cell) {
    const plan = planUngroup(input, code);
    if (plan === null) return;
    const dropped = plan.operation.op === 'drop_derived_column';
    await submit([plan.operation], dropped ? ko.remerge.dropped(column) : ko.remerge.remerged(column));
  }

  return (
    <div className="remerge">
      {input.exists ? (
        <section className="remerge-current" aria-label={ko.remerge.currentTitle(column)}>
          <h4 className="remerge-title">{ko.remerge.currentTitle(column)}</h4>
          <table className="simple-table compact remerge-groups" data-testid="current-merge">
            <thead>
              <tr>
                <th scope="col">{ko.remerge.afterColumn}</th>
                <th scope="col">{ko.demographics.category}</th>
                <th scope="col">{ko.common.count}</th>
                <th scope="col">
                  <span className="visually-hidden">{ko.remerge.ungroup}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {groups.map((g) => {
                const k = codeKey(g.code);
                const count = countOf.get(k);
                return (
                  <tr key={k}>
                    <td className="remerge-code">
                      {ko.remerge.groupLine(displayCell(g.code), input.derivedLabels[k] ?? '')}
                    </td>
                    <td>
                      {g.sources
                        .map((s) => {
                          const l = input.sourceLabels[codeKey(s)];
                          return l ? `${displayCell(s)} ${l}` : displayCell(s);
                        })
                        .join(', ')}
                    </td>
                    <td>{count === undefined ? '' : formatCount(count)}</td>
                    <td>
                      <Button
                        variant="ghost"
                        className="remerge-ungroup"
                        aria-label={ko.remerge.ungroupOf(displayCell(g.code))}
                        busy={runner.busy || checking}
                        onClick={() => void ungroup(g.code)}
                      >
                        {ko.remerge.ungroup}
                      </Button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <div className="remerge-drop">
            <Button
              variant="danger"
              busy={runner.busy || checking}
              onClick={() => void submit([planDrop(column)], ko.remerge.dropped(column))}
            >
              {ko.remerge.drop}
            </Button>
            <span className="muted small">{ko.remerge.dropHint(column)}</span>
          </div>
        </section>
      ) : null}
      {chosen.length > 0 ? (
        <form onSubmit={merge} className="demo-merge-row" aria-label={ko.demographics.mergeTitle}>
          <label className="demo-merge-label" htmlFor={`merge-${input.source}`}>
            {ko.demographics.mergeLabel}
          </label>
          <input
            id={`merge-${input.source}`}
            value={name}
            maxLength={200}
            placeholder={chosen.map((f) => labelOf(codeKey(f.value)) || displayCell(f.value)).join('·')}
            onChange={(e) => setName(e.target.value)}
          />
          <Button type="submit" variant="primary" busy={runner.busy || checking}>
            {ko.demographics.mergeSubmit}
          </Button>
          <span className="muted small demo-merge-hint">
            {input.exists
              ? ko.remerge.hint(String(chosen.length), column)
              : ko.demographics.mergeHint(String(chosen.length), column)}
          </span>
        </form>
      ) : (
        <p className="muted small">{input.exists ? ko.remerge.idle(column) : ko.demographics.mergeIdle}</p>
      )}
      {checking ? (
        <p className="muted small" role="status">
          {ko.remerge.checking}
        </p>
      ) : null}
      {problem ? (
        <p className="field-error" role="alert">
          {problem}
        </p>
      ) : null}
      {pending === null ? <ErrorNotice error={runner.error} /> : null}
      <ImpactDialog
        impact={pending?.impact ?? null}
        column={column}
        busy={runner.busy}
        error={pending === null ? null : runner.error}
        onCancel={() => {
          setPending(null);
          runner.setError(null);
        }}
        onApply={() => {
          if (pending) void apply(pending.ops, pending.success);
        }}
      />
    </div>
  );
}
