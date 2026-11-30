import { useCallback, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api } from '../../api/client';
import { useAllRows } from '../../api/hooks';
import type { RowRecord } from '../../api/types';
import { Button } from '../../components/Button';
import { Collapsible } from '../../components/Collapsible';
import { DataTable } from '../../components/DataTable';
import { ErrorNotice } from '../../components/ErrorNotice';
import { useToast } from '../../components/Toast';
import { ko } from '../../i18n/ko';
import { formatCount } from '../../lib/counts';
import { useWorkspace } from '../../state/WorkspaceContext';
import { BulkReplaceForm, ExcludeRowsForm, ReverseForm, type CellTarget } from './cleansing/ActionsPanel';
import { HistoryPanel } from './cleansing/HistoryPanel';
import { IssueChips } from './cleansing/IssueChips';
import { LabelsForm } from './cleansing/LabelsForm';
import { useProfilePages } from './cleansing/profiles';
import { VariableDetail } from './cleansing/VariableDetail';
import { VariableGrid } from './cleansing/VariableGrid';
import './f7/cleansing.css';

export function CleansingStep() {
  const { project, head, headId, markStep } = useWorkspace();
  const toast = useToast();
  const [params] = useSearchParams();
  const rows = useAllRows(project.id, headId);
  const profiles = useProfilePages(project.id, headId);
  // 서버 점검 결과 (GET P/snapshots/{sid} 의 issues; 브라우저에서 탐지하지 않음)
  const issues = head?.issues;
  const [target, setTarget] = useState<CellTarget>(() => ({
    row: params.get('row') ?? '',
    column: params.get('column') ?? '',
    nonce: 0,
  }));
  // 주소의 column (확정 거부 목록의 링크) 이 있으면 그 변수 상세를 연다
  const [selected, setSelected] = useState<string | null>(() => params.get('column'));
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
  const select = useCallback((column: string) => setSelected((cur) => (cur === column ? null : column)), []);

  function editCell(rowId: number, column: string) {
    setSelected(column);
    setTarget((t) => ({ row: String(rowId), column, nonce: t.nonce + 1 }));
    window.setTimeout(() => {
      document.getElementById('edit-value-form')?.scrollIntoView?.({ block: 'center' });
    }, 0);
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
  const open = selected !== null && head.columns.includes(selected) ? selected : null;
  return (
    <section className="step cleansing-step">
      <div className="step-head">
        <h1>{ko.cleansing.title}</h1>
        <Button
          variant="primary"
          onClick={() => {
            void markStep(2).then(() => toast.show(ko.cleansing.markedDone, 'ok'));
          }}
        >
          {ko.cleansing.markDone}
        </Button>
      </div>
      <IssueChips
        issues={issues}
        onEditCell={editCell}
        onExcludeRows={(ids) => setExcludePreset((p) => ({ ids, nonce: p.nonce + 1 }))}
        onOpenColumn={(c) => setSelected(c)}
      />
      <ErrorNotice error={rows.error ?? profiles.error} />
      <div className={open ? 'cl-main has-detail' : 'cl-main'}>
        <section aria-labelledby="vgrid-title" className="cl-grid">
          <div className="cl-grid-head">
            <h2 id="vgrid-title">
              {ko.cleansingF7.gridTitle} <span className="muted">{formatCount(head.columns.length)}</span>
            </h2>
            <span className="muted small">{ko.cleansingF7.gridHint}</span>
          </div>
          <VariableGrid
            columns={head.columns}
            codebook={head.codebook}
            profiles={profiles.byColumn}
            selected={open}
            onSelect={select}
          />
        </section>
        {open ? (
          <VariableDetail
            key={open}
            column={open}
            meta={head.codebook[open]}
            profile={profiles.byColumn.get(open)}
            rows={rows.data}
            target={target.column === open ? target : { row: '', column: open, nonce: target.nonce }}
            onClose={() => setSelected(null)}
          />
        ) : null}
      </div>
      <div className="two-col cl-forms">
        <ReverseForm
          key={`rev-${key}`}
          codebook={head.codebook}
          issues={issues}
          profiles={profiles.byColumn}
        />
        <ExcludeRowsForm head={head} preset={excludePreset} />
      </div>
      <HistoryPanel />
      <Collapsible summary={ko.cleansingF7.advanced} testId="cleansing-advanced" className="cl-advanced">
        <div className="two-col">
          <BulkReplaceForm key={`bulk-${key}`} rows={rows.data} />
          <LabelsForm
            columns={head.columns}
            codebook={head.codebook}
            profiles={profiles.byColumn}
            snapshotId={key}
          />
        </div>
      </Collapsible>
      <section className="panel" aria-labelledby="data-title">
        <h2 id="data-title">{ko.cleansing.dataTitle}</h2>
        <DataTable
          caption={ko.cleansing.dataCaption}
          resetKey={key}
          loadPage={loadPage}
          cellClass={cellClass}
          onSelectRow={(r) =>
            setTarget((t) => ({ row: String(r.row_id), column: open ?? t.column, nonce: t.nonce + 1 }))
          }
        />
      </section>
    </section>
  );
}
