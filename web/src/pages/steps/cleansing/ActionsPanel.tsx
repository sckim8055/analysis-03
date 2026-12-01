import { useMemo, useState, type FormEvent } from 'react';
import type { Cell, ChangeOperation, Codebook, Issues, RowsPage, SnapshotDetail } from '../../../api/types';
import { Badge } from '../../../components/Badge';
import { Button } from '../../../components/Button';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { Field } from '../../../components/Field';
import { ko } from '../../../i18n/ko';
import { columnKind, displayCell, parseCellInput, parseRowIds, type CellKind } from '../../../lib/cells';
import type { ColumnProfile } from '../../../api/types-workspace';
import { useChangeRunner } from '../useChangeRunner';
import { ReverseNote } from './VariableDetail';

export interface CellTarget {
  row: string;
  column: string;
  /** 바뀔 때마다 늘려서 같은 칸을 다시 골라도 양식을 채운다 */
  nonce: number;
}

function columnValues(rows: RowsPage | undefined, column: string): Cell[] {
  if (!rows) return [];
  const i = rows.columns.indexOf(column);
  return i < 0 ? [] : rows.rows.map((r) => r.values[i] ?? null);
}

function KindPicker({
  name,
  kind,
  onChange,
}: {
  name: string;
  kind: CellKind;
  onChange: (k: CellKind) => void;
}) {
  return (
    <fieldset className="kind-picker">
      <legend>{ko.cleansing.valueKind}</legend>
      {(['number', 'text'] as const).map((k) => (
        <label key={k}>
          <input type="radio" name={name} value={k} checked={kind === k} onChange={() => onChange(k)} />
          {k === 'number' ? ko.cleansing.kindNumber : ko.cleansing.kindText}
        </label>
      ))}
    </fieldset>
  );
}

function ColumnSelect({
  columns,
  value,
  onChange,
}: {
  columns: string[];
  value: string;
  onChange: (c: string) => void;
}) {
  return (
    <Field label={ko.cleansing.editColumn}>
      {(c) => (
        <select {...c} value={value} onChange={(e) => onChange(e.target.value)}>
          <option value="">{ko.common.select}</option>
          {columns.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
      )}
    </Field>
  );
}

export function EditValueForm({
  rows,
  target,
  fixedColumn,
}: {
  rows: RowsPage | undefined;
  target: CellTarget;
  /** F7: 변수 상세 패널 안에서는 열이 정해져 있다 (열 고르기 없음) */
  fixedColumn?: string;
}) {
  const columns = rows?.columns ?? [];
  const [rowText, setRowText] = useState(target.row);
  const [columnState, setColumn] = useState(target.column);
  const column = fixedColumn ?? columnState;
  const [seen, setSeen] = useState(target.nonce);
  const [setMissing, setSetMissing] = useState(false);
  const [text, setText] = useState('');
  const [kindOverride, setKindOverride] = useState<CellKind | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const runner = useChangeRunner();

  if (seen !== target.nonce) {
    setSeen(target.nonce);
    setRowText(target.row);
    setColumn(target.column);
  }

  const ids = parseRowIds(rowText);
  const rowId = ids?.length === 1 ? ids[0] : undefined;
  const ci = columns.indexOf(column);
  const record = rows?.rows.find((r) => r.row_id === rowId);
  const current: Cell | undefined = record && ci >= 0 ? (record.values[ci] ?? null) : undefined;
  const kind = kindOverride ?? columnKind(columnValues(rows, column));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setProblem(null);
    if (rowId === undefined || record === undefined) return setProblem(ko.cleansing.rowNotFound);
    if (ci < 0) return setProblem(ko.cleansing.pickColumn);
    const next = setMissing ? null : parseCellInput(text, kind);
    if (next === undefined) return setProblem(ko.cleansing.valueInvalid);
    const ok = await runner.run(
      [{ op: 'set_value', params: { row_id: rowId, column, old: current ?? null, new: next }, reason: '' }],
      ko.cleansing.saved,
    );
    if (ok) setText('');
  }

  return (
    <form
      className={fixedColumn === undefined ? 'panel' : 'edit-inline'}
      onSubmit={submit}
      aria-labelledby="edit-title"
      id="edit-value-form"
    >
      <h3 id="edit-title">{ko.cleansing.editTitle}</h3>
      <Field label={ko.cleansing.editRow}>
        {(c) => (
          <input {...c} inputMode="numeric" value={rowText} onChange={(e) => setRowText(e.target.value)} />
        )}
      </Field>
      {fixedColumn === undefined ? (
        <ColumnSelect columns={columns} value={column} onChange={setColumn} />
      ) : null}
      <p>
        {ko.cleansing.editCurrent}:{' '}
        <strong data-testid="edit-current">
          {current === undefined ? ko.common.none : displayCell(current)}
        </strong>
      </p>
      <label className="check">
        <input type="checkbox" checked={setMissing} onChange={(e) => setSetMissing(e.target.checked)} />
        {ko.cleansing.editSetMissing}
      </label>
      {!setMissing ? (
        <>
          <KindPicker name="edit-kind" kind={kind} onChange={setKindOverride} />
          <Field label={ko.cleansing.editNew}>
            {(c) => <input {...c} value={text} onChange={(e) => setText(e.target.value)} />}
          </Field>
        </>
      ) : null}
      {problem ? (
        <p className="field-error" role="alert">
          {problem}
        </p>
      ) : null}
      <ErrorNotice error={runner.error} />
      <Button type="submit" busy={runner.busy}>
        {ko.cleansing.editSubmit}
      </Button>
    </form>
  );
}

interface Pair {
  from: string;
  to: string;
  toMissing: boolean;
}

export function BulkReplaceForm({ rows }: { rows: RowsPage | undefined }) {
  const columns = rows?.columns ?? [];
  const [column, setColumn] = useState('');
  const [pairs, setPairs] = useState<Pair[]>([{ from: '', to: '', toMissing: false }]);
  const [kindOverride, setKindOverride] = useState<CellKind | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const runner = useChangeRunner();
  const kind = kindOverride ?? columnKind(columnValues(rows, column));

  function setPair(i: number, patch: Partial<Pair>) {
    setPairs((ps) => ps.map((p, j) => (j === i ? { ...p, ...patch } : p)));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setProblem(null);
    if (!column) return setProblem(ko.cleansing.pickColumn);
    const mapping: [Cell, Cell][] = [];
    for (const p of pairs) {
      const from = parseCellInput(p.from, kind);
      const to = p.toMissing ? null : parseCellInput(p.to, kind);
      if (from === undefined || to === undefined) return setProblem(ko.cleansing.valueInvalid);
      mapping.push([from, to]);
    }
    const ok = await runner.run(
      [{ op: 'replace_values', params: { column, mapping }, reason: '' }],
      ko.cleansing.saved,
    );
    if (ok) setPairs([{ from: '', to: '', toMissing: false }]);
  }

  return (
    <form className="panel" onSubmit={submit} aria-labelledby="bulk-title">
      <h3 id="bulk-title">{ko.cleansing.bulkTitle}</h3>
      <ColumnSelect columns={columns} value={column} onChange={setColumn} />
      <KindPicker name="bulk-kind" kind={kind} onChange={setKindOverride} />
      {pairs.map((p, i) => (
        <div key={i} className="pair-row">
          <Field label={`${ko.cleansing.bulkFrom} ${i + 1}`}>
            {(c) => <input {...c} value={p.from} onChange={(e) => setPair(i, { from: e.target.value })} />}
          </Field>
          <Field label={`${ko.cleansing.bulkTo} ${i + 1}`}>
            {(c) => (
              <input
                {...c}
                value={p.to}
                disabled={p.toMissing}
                onChange={(e) => setPair(i, { to: e.target.value })}
              />
            )}
          </Field>
          <label className="check">
            <input
              type="checkbox"
              checked={p.toMissing}
              onChange={(e) => setPair(i, { toMissing: e.target.checked })}
            />
            {ko.cleansing.bulkToMissing}
          </label>
          {pairs.length > 1 ? (
            <Button variant="ghost" onClick={() => setPairs((ps) => ps.filter((_, j) => j !== i))}>
              {ko.cleansing.bulkRemovePair}
            </Button>
          ) : null}
        </div>
      ))}
      <Button onClick={() => setPairs((ps) => [...ps, { from: '', to: '', toMissing: false }])}>
        {ko.cleansing.bulkAddPair}
      </Button>
      {problem ? (
        <p className="field-error" role="alert">
          {problem}
        </p>
      ) : null}
      <ErrorNotice error={runner.error} />
      <Button type="submit" busy={runner.busy}>
        {ko.cleansing.bulkSubmit}
      </Button>
    </form>
  );
}

export function ExcludeRowsForm({
  head,
  preset,
}: {
  head: SnapshotDetail;
  preset: { ids: number[]; nonce: number };
}) {
  const [rowText, setRowText] = useState(preset.ids.join(', '));
  const [seen, setSeen] = useState(preset.nonce);
  const [reason, setReason] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const runner = useChangeRunner();
  const restoreRunner = useChangeRunner();

  if (seen !== preset.nonce) {
    setSeen(preset.nonce);
    setRowText(preset.ids.join(', '));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setProblem(null);
    const ids = parseRowIds(rowText);
    if (ids === null) return setProblem(ko.cleansing.rowsInvalid);
    if (reason.trim() === '') return setProblem(ko.cleansing.reasonRequired);
    const ops: ChangeOperation[] = ids.map((row_id) => ({
      op: 'exclude_row',
      params: { row_id },
      reason: reason.trim(),
    }));
    const ok = await runner.run(ops, ko.cleansing.saved);
    if (ok) {
      setRowText('');
      setReason('');
    }
  }

  return (
    <form className="panel" onSubmit={submit} aria-labelledby="exclude-title">
      <h3 id="exclude-title">{ko.cleansing.excludeTitle}</h3>
      <Field label={ko.cleansing.excludeRows}>
        {(c) => <input {...c} value={rowText} onChange={(e) => setRowText(e.target.value)} />}
      </Field>
      <Field label={ko.cleansing.excludeReason}>
        {(c) => (
          <input {...c} value={reason} required maxLength={500} onChange={(e) => setReason(e.target.value)} />
        )}
      </Field>
      {problem ? (
        <p className="field-error" role="alert">
          {problem}
        </p>
      ) : null}
      <ErrorNotice error={runner.error} />
      <Button type="submit" variant="danger" busy={runner.busy} disabled={reason.trim() === ''}>
        {ko.cleansing.excludeSubmit}
      </Button>
      {head.excluded.length > 0 ? (
        <div>
          <h4>{ko.cleansing.excludedList}</h4>
          <ul className="issue-list">
            {head.excluded.map((x) => (
              <li key={x.row_id}>
                {ko.common.rowId} {x.row_id} · {x.reason}{' '}
                <Button
                  variant="ghost"
                  busy={restoreRunner.busy}
                  onClick={() =>
                    void restoreRunner.run(
                      [{ op: 'restore_row', params: { row_id: x.row_id }, reason: '' }],
                      ko.cleansing.saved,
                    )
                  }
                >
                  {ko.cleansing.restoreSubmit}
                </Button>
              </li>
            ))}
          </ul>
          <ErrorNotice error={restoreRunner.error} />
        </div>
      ) : null}
    </form>
  );
}

export function ReverseForm({
  codebook,
  issues,
  profiles,
}: {
  codebook: Codebook;
  issues: Issues | undefined;
  /** F7: 표시된 문항 옆 미리보기 (서버 프로파일의 reverse_preview) */
  profiles?: Map<string, ColumnProfile>;
}) {
  const items = useMemo(() => Object.keys(codebook).filter((c) => codebook[c]?.role === 'item'), [codebook]);
  const candidates = useMemo(() => new Set(issues?.reverse_candidates.map((c) => c.item)), [issues]);
  const [draft, setDraft] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(items.map((c) => [c, codebook[c]?.reverse ?? false])),
  );
  const runner = useChangeRunner();

  async function submit(e: FormEvent) {
    e.preventDefault();
    const ops: ChangeOperation[] = items
      .filter((c) => (draft[c] ?? false) !== (codebook[c]?.reverse ?? false))
      .map((c) => ({ op: 'set_reverse', params: { column: c, reverse: draft[c] ?? false }, reason: '' }));
    if (ops.length === 0) return;
    await runner.run(ops, ko.cleansing.saved);
  }

  return (
    <form className="panel" onSubmit={submit} aria-labelledby="reverse-title">
      <h3 id="reverse-title">{ko.cleansing.reverseTitle}</h3>
      {items.length === 0 ? <p className="muted">{ko.cleansing.noItems}</p> : null}
      <div className="check-grid">
        {items.map((c) => (
          <label key={c} className="check">
            <input
              type="checkbox"
              checked={draft[c] ?? false}
              onChange={(e) => setDraft((d) => ({ ...d, [c]: e.target.checked }))}
            />
            <code>{c}</code>
            {candidates.has(c) ? <Badge tone="warn">{ko.cleansing.reverseCandidate}</Badge> : null}
          </label>
        ))}
      </div>
      {items.some((c) => codebook[c]?.reverse) ? (
        <ul className="reverse-flagged">
          {items
            .filter((c) => codebook[c]?.reverse)
            .map((c) => (
              <li key={c}>
                <code>{c}</code> <ReverseNote profile={profiles?.get(c)} />
              </li>
            ))}
        </ul>
      ) : null}
      <ErrorNotice error={runner.error} />
      <Button type="submit" busy={runner.busy} disabled={items.length === 0}>
        {ko.cleansing.reverseSubmit}
      </Button>
    </form>
  );
}
