import { useCallback, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api } from '../../api/client';
import { useAllRows } from '../../api/hooks';
import type { RowRecord } from '../../api/types';
import { Button } from '../../components/Button';
import { DataTable } from '../../components/DataTable';
import { ErrorNotice } from '../../components/ErrorNotice';
import { useToast } from '../../components/Toast';
import { ko } from '../../i18n/ko';
import { useWorkspace } from '../../state/WorkspaceContext';
import {
  BulkReplaceForm,
  EditValueForm,
  ExcludeRowsForm,
  ReverseForm,
  type CellTarget,
} from './cleansing/ActionsPanel';
import { HistoryPanel } from './cleansing/HistoryPanel';
import { IssuesPanel } from './cleansing/IssuesPanel';
import { ProfilePanel } from './cleansing/ProfilePanel';

export function CleansingStep() {
  const { project, head, headId, ws, markStep } = useWorkspace();
  const toast = useToast();
  const [params] = useSearchParams();
  const rows = useAllRows(project.id, headId);
  const checks = ws.checks?.snapshotId === headId ? ws.checks : undefined;
  const issues = checks?.issues;
  const [target, setTarget] = useState<CellTarget>(() => ({
    row: params.get('row') ?? '',
    column: params.get('column') ?? '',
    nonce: 0,
  }));
  const [excludePreset, setExcludePreset] = useState({ ids: [] as number[], nonce: 0 });

  const outCells = useMemo(
    () => new Set(issues?.out_of_range.map((o) => `${o.row_id}|${o.column}`)),
    [issues],
  );
  const warnCells = useMemo(
    () =>
      new Set(
        [...(issues?.non_numeric ?? []), ...(issues?.missing ?? [])].map((o) => `${o.row_id}|${o.column}`),
      ),
    [issues],
  );
  const loadPage = useCallback(
    (offset: number, limit: number) => api.getRows(project.id, headId!, offset, limit),
    [project.id, headId],
  );
  const cellClass = useCallback(
    (row: RowRecord, column: string) => {
      const k = `${row.row_id}|${column}`;
      return outCells.has(k) ? 'is-out' : warnCells.has(k) ? 'is-warn' : undefined;
    },
    [outCells, warnCells],
  );

  function editCell(rowId: number, column: string) {
    setTarget((t) => ({ row: String(rowId), column, nonce: t.nonce + 1 }));
    document.getElementById('edit-value-form')?.scrollIntoView?.({ block: 'center' });
  }

  if (!head) {
    return (
      <section className="step">
        <h1>{ko.cleansing.title}</h1>
        <p className="muted">{ko.cleansing.noData}</p>
      </section>
    );
  }

  const key = head.snapshot.id;
  return (
    <section className="step">
      <h1>{ko.cleansing.title}</h1>
      <ErrorNotice error={rows.error} />
      {rows.isLoading ? <p className="muted">{ko.common.loading}</p> : null}
      <div className="two-col">
        <ProfilePanel rows={rows.data} codebook={head.codebook} issues={issues} />
        <IssuesPanel
          issues={issues}
          onEditCell={editCell}
          onExcludeRows={(ids) => setExcludePreset((p) => ({ ids, nonce: p.nonce + 1 }))}
        />
      </div>
      <h2>{ko.cleansing.actionsTitle}</h2>
      <div className="action-grid">
        <EditValueForm key={`edit-${key}`} rows={rows.data} target={target} />
        <BulkReplaceForm key={`bulk-${key}`} rows={rows.data} />
        <ExcludeRowsForm head={head} preset={excludePreset} />
        <ReverseForm key={`rev-${key}`} codebook={head.codebook} issues={issues} />
      </div>
      <HistoryPanel />
      <section className="panel" aria-labelledby="data-title">
        <h2 id="data-title">{ko.cleansing.dataTitle}</h2>
        <DataTable
          caption={ko.cleansing.dataCaption}
          resetKey={key}
          loadPage={loadPage}
          cellClass={cellClass}
          onSelectRow={(r) =>
            setTarget((t) => ({ row: String(r.row_id), column: t.column, nonce: t.nonce + 1 }))
          }
        />
      </section>
      <div className="step-actions">
        <Button
          variant="primary"
          onClick={() => {
            void markStep(2).then(() => toast.show(ko.cleansing.markedDone, 'ok'));
          }}
        >
          {ko.cleansing.markDone}
        </Button>
      </div>
    </section>
  );
}
