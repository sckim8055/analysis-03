import { useMemo, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { useAllRows } from '../../api/hooks';
import type {
  Cell,
  ChangeOperation,
  ColumnMeta,
  ConfirmResult,
  Refusal,
  RowsPage,
  SmallGroup,
} from '../../api/types';
import { Badge } from '../../components/Badge';
import { Button } from '../../components/Button';
import { ErrorNotice } from '../../components/ErrorNotice';
import { Field } from '../../components/Field';
import { useToast } from '../../components/Toast';
import { ko } from '../../i18n/ko';
import { codeKey, displayCell, parseRowIds, parseStrictNumber } from '../../lib/cells';
import { formatCount, profileColumn, sortedFrequencies, type Frequency } from '../../lib/counts';
import { stepPath } from '../../routes';
import { useWorkspace } from '../../state/WorkspaceContext';
import { useChangeRunner } from './useChangeRunner';

export const DEFAULT_SMALL_GROUP_THRESHOLD = 30;

function freqKey(v: Cell): string {
  return `${typeof v}:${String(v)}`;
}

function DemographicSelect({
  columns,
  codebook,
}: {
  columns: string[];
  codebook: Record<string, ColumnMeta>;
}) {
  const candidates = columns.filter((c) => codebook[c]?.role !== 'item');
  const [draft, setDraft] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(candidates.map((c) => [c, codebook[c]?.role === 'demographic'])),
  );
  const runner = useChangeRunner();

  async function submit(e: FormEvent) {
    e.preventDefault();
    const ops: ChangeOperation[] = [];
    for (const c of candidates) {
      const was = codebook[c]?.role === 'demographic';
      const now = draft[c] ?? false;
      if (was !== now)
        ops.push({ op: 'set_role', params: { column: c, role: now ? 'demographic' : 'other' }, reason: '' });
    }
    if (ops.length > 0) await runner.run(ops, ko.demographics.selectSaved);
  }

  return (
    <form className="panel" onSubmit={submit} aria-labelledby="demo-select-title">
      <h2 id="demo-select-title">{ko.demographics.selectTitle}</h2>
      <div className="check-grid">
        {candidates.map((c) => (
          <label key={c} className="check">
            <input
              type="checkbox"
              checked={draft[c] ?? false}
              onChange={(e) => setDraft((d) => ({ ...d, [c]: e.target.checked }))}
            />
            <code>{c}</code>
          </label>
        ))}
      </div>
      <ErrorNotice error={runner.error} />
      <Button type="submit" variant="primary" busy={runner.busy}>
        {ko.demographics.selectSave}
      </Button>
    </form>
  );
}

interface CardProps {
  column: string;
  meta: ColumnMeta;
  rows: RowsPage;
  threshold: number;
  serverSmall: SmallGroup[] | undefined;
  existingColumns: string[];
}

function TextCoding({ column, freqs }: { column: string; freqs: Frequency[] }) {
  const [codes, setCodes] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState<string | null>(null);
  const runner = useChangeRunner();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setProblem(null);
    const mapping: [Cell, Cell][] = [];
    const labels: Record<string, string> = {};
    for (const f of freqs) {
      const code = parseStrictNumber(codes[freqKey(f.value)] ?? '');
      if (code === null || String(code) in labels) return setProblem(ko.demographics.codesInvalid);
      mapping.push([f.value, code]);
      labels[String(code)] = String(f.value);
    }
    await runner.run(
      [
        { op: 'replace_values', params: { column, mapping }, reason: '' },
        { op: 'set_value_labels', params: { column, labels }, reason: '' },
      ],
      ko.demographics.labelsSaved,
    );
  }

  return (
    <form onSubmit={submit}>
      <p className="muted">{ko.demographics.textHint}</p>
      <p className="muted">{ko.demographics.suggestionGap}</p>
      <table className="simple-table compact">
        <thead>
          <tr>
            <th scope="col">{ko.demographics.category}</th>
            <th scope="col">{ko.common.count}</th>
            <th scope="col">{ko.demographics.code}</th>
          </tr>
        </thead>
        <tbody>
          {freqs.map((f) => (
            <tr key={freqKey(f.value)}>
              <td>{displayCell(f.value)}</td>
              <td>{formatCount(f.count)}</td>
              <td>
                <input
                  className="num-input"
                  inputMode="numeric"
                  aria-label={`${displayCell(f.value)} ${ko.demographics.code}`}
                  value={codes[freqKey(f.value)] ?? ''}
                  onChange={(e) => setCodes((c) => ({ ...c, [freqKey(f.value)]: e.target.value }))}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {problem ? (
        <p className="field-error" role="alert">
          {problem}
        </p>
      ) : null}
      <ErrorNotice error={runner.error} />
      <Button type="submit" variant="primary" busy={runner.busy}>
        {ko.demographics.applyCodes}
      </Button>
    </form>
  );
}

function DemographicCard({ column, meta, rows, threshold, serverSmall, existingColumns }: CardProps) {
  const index = rows.columns.indexOf(column);
  const profile = useMemo(() => profileColumn(column, index, rows.rows), [column, index, rows]);
  const freqs = useMemo(() => sortedFrequencies(profile.frequencies), [profile]);
  const serverSmallKeys = useMemo(() => new Set(serverSmall?.map((g) => freqKey(g.value))), [serverSmall]);
  const [labels, setLabels] = useState<Record<string, string>>(() => ({ ...meta.value_labels }));
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const [mergeCode, setMergeCode] = useState('');
  const [mergeLabel, setMergeLabel] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const labelRunner = useChangeRunner();
  const mergeRunner = useChangeRunner();
  const newName = `${column}_r`;
  const exists = existingColumns.includes(newName);

  async function saveLabels(e: FormEvent) {
    e.preventDefault();
    const clean = Object.fromEntries(Object.entries(labels).filter(([, v]) => v.trim() !== ''));
    await labelRunner.run(
      [{ op: 'set_value_labels', params: { column, labels: clean }, reason: '' }],
      ko.demographics.labelsSaved,
    );
  }

  async function merge(e: FormEvent) {
    e.preventDefault();
    setProblem(null);
    const chosen = freqs.filter((f) => picked[freqKey(f.value)]);
    const code = parseStrictNumber(mergeCode);
    if (chosen.length === 0 || code === null || mergeLabel.trim() === '')
      return setProblem(ko.demographics.mergeNeedTwo);
    const chosenKeys = new Set(chosen.map((f) => codeKey(f.value)));
    const newLabels: Record<string, string> = {};
    for (const [k, v] of Object.entries(meta.value_labels)) if (!chosenKeys.has(k)) newLabels[k] = v;
    newLabels[String(code)] = mergeLabel.trim();
    const ok = await mergeRunner.run(
      [
        {
          op: 'recode_to_new_column',
          params: {
            source: column,
            new_name: newName,
            mapping: chosen.map((f) => [f.value, code]),
            labels: newLabels,
          },
          reason: '',
        },
      ],
      ko.demographics.merged(newName),
    );
    if (ok) {
      setPicked({});
      setMergeCode('');
      setMergeLabel('');
    }
  }

  return (
    <article className="panel demo-card" aria-labelledby={`demo-${column}`}>
      <h3 id={`demo-${column}`}>
        <code>{column}</code>
      </h3>
      {profile.hasText ? (
        <TextCoding column={column} freqs={freqs} />
      ) : (
        <>
          <form onSubmit={saveLabels}>
            <p className="muted">{ko.demographics.numericHint}</p>
            <table className="simple-table compact">
              <thead>
                <tr>
                  <th scope="col">{ko.demographics.mergeTitle}</th>
                  <th scope="col">{ko.demographics.category}</th>
                  <th scope="col">{ko.common.count}</th>
                  <th scope="col">{ko.common.label}</th>
                </tr>
              </thead>
              <tbody>
                {freqs.map((f) => {
                  const k = freqKey(f.value);
                  const small = f.count < threshold;
                  return (
                    <tr key={k} className={small ? 'is-small' : undefined}>
                      <td>
                        <input
                          type="checkbox"
                          aria-label={ko.demographics.mergePick(displayCell(f.value))}
                          checked={picked[k] ?? false}
                          disabled={exists}
                          onChange={(e) => setPicked((p) => ({ ...p, [k]: e.target.checked }))}
                        />
                      </td>
                      <td>
                        {displayCell(f.value)}{' '}
                        {small ? <Badge tone="danger">{ko.demographics.small}</Badge> : null}{' '}
                        {serverSmallKeys.has(k) ? (
                          <Badge tone="info">{ko.demographics.serverSmall}</Badge>
                        ) : null}
                      </td>
                      <td>{formatCount(f.count)}</td>
                      <td>
                        <input
                          aria-label={`${displayCell(f.value)} ${ko.common.label}`}
                          value={labels[codeKey(f.value)] ?? ''}
                          onChange={(e) => setLabels((l) => ({ ...l, [codeKey(f.value)]: e.target.value }))}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <ErrorNotice error={labelRunner.error} />
            <Button type="submit" busy={labelRunner.busy}>
              {ko.demographics.saveLabels}
            </Button>
          </form>
          <form onSubmit={merge} className="merge-form" aria-label={ko.demographics.mergeTitle}>
            <h4>{ko.demographics.mergeTitle}</h4>
            {exists ? (
              <p className="notice notice-warn">{ko.demographics.mergeExists(newName)}</p>
            ) : (
              <p className="muted">{ko.demographics.mergeHint(newName)}</p>
            )}
            <div className="pair-row">
              <Field label={ko.demographics.mergeCode}>
                {(c) => (
                  <input
                    {...c}
                    className="num-input"
                    inputMode="numeric"
                    value={mergeCode}
                    disabled={exists}
                    onChange={(e) => setMergeCode(e.target.value)}
                  />
                )}
              </Field>
              <Field label={ko.demographics.mergeLabel}>
                {(c) => (
                  <input
                    {...c}
                    value={mergeLabel}
                    disabled={exists}
                    onChange={(e) => setMergeLabel(e.target.value)}
                  />
                )}
              </Field>
            </div>
            {problem ? (
              <p className="field-error" role="alert">
                {problem}
              </p>
            ) : null}
            <ErrorNotice error={mergeRunner.error} />
            <Button type="submit" variant="primary" busy={mergeRunner.busy} disabled={exists}>
              {ko.demographics.mergeSubmit}
            </Button>
          </form>
        </>
      )}
    </article>
  );
}

function refusalLink(projectId: string, r: Refusal): string | null {
  if (r.problem === 'item_without_scale') return stepPath(projectId, 1);
  if (r.column !== null && r.row_id !== null) {
    const q = new URLSearchParams({ row: String(r.row_id), column: r.column });
    return `${stepPath(projectId, 2)}?${q.toString()}`;
  }
  return null;
}

function ConfirmPanel() {
  const { project, ws, steps, confirmSample } = useWorkspace();
  const toast = useToast();
  const [result, setResult] = useState<ConfirmResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      const res = await confirmSample();
      setResult(res);
      if (res.confirmed) toast.show(ko.demographics.confirmed(formatCount(res.n)), 'ok');
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  const refusals = result && !result.confirmed ? result.refusals : [];
  return (
    <section className="panel" aria-labelledby="confirm-title">
      <h2 id="confirm-title">{ko.demographics.confirmTitle}</h2>
      <p className="muted">{ko.demographics.confirmHint}</p>
      {ws.sample && steps[2]?.status === 'done' ? (
        <dl className="facts">
          <dt>{ko.demographics.currentSample}</dt>
          <dd>{ko.topbar.sampleN(formatCount(ws.sample.n))}</dd>
          <dt>{ko.demographics.sampleHash}</dt>
          <dd>
            <code className="hash">{ws.sample.sampleHash}</code>
          </dd>
          <dt>{ko.demographics.snapshotHash}</dt>
          <dd>
            <code className="hash">{ws.sample.snapshotHash}</code>
          </dd>
        </dl>
      ) : null}
      <Button variant="primary" busy={busy} onClick={confirm}>
        {ko.demographics.confirmButton}
      </Button>
      <ErrorNotice error={error} />
      {refusals.length > 0 ? (
        <div className="notice notice-danger" role="alert">
          <h3>{ko.demographics.refusedTitle}</h3>
          <ul className="issue-list">
            {refusals.map((r, i) => {
              const to = refusalLink(project.id, r);
              return (
                <li key={`${r.problem}|${r.column ?? ''}|${r.row_id ?? ''}|${i}`}>
                  {ko.demographics.problems[r.problem] ?? r.problem}
                  {r.column !== null ? (
                    <>
                      {' '}
                      · <code>{r.column}</code>
                    </>
                  ) : null}
                  {r.row_id !== null ? (
                    <>
                      {' '}
                      · {ko.common.rowId} {r.row_id}
                    </>
                  ) : null}
                  {r.value !== null ? <> · {displayCell(r.value)}</> : null}{' '}
                  {to ? <Link to={to}>{ko.demographics.goFix}</Link> : null}
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
    </section>
  );
}

export function DemographicsStep() {
  const { project, head, headId, ws } = useWorkspace();
  const rows = useAllRows(project.id, headId);
  const [thresholdText, setThresholdText] = useState(String(DEFAULT_SMALL_GROUP_THRESHOLD));
  const ids = parseRowIds(thresholdText);
  const threshold = ids?.length === 1 ? ids[0]! : null;
  const serverSmall = ws.checks && ws.checks.snapshotId === headId ? ws.checks.small_groups : undefined;

  if (!head) return null;
  const demographics = head.columns.filter((c) => head.codebook[c]?.role === 'demographic');
  const key = head.snapshot.id;

  return (
    <section className="step">
      <h1>{ko.demographics.title}</h1>
      <DemographicSelect key={`sel-${key}`} columns={head.columns} codebook={head.codebook} />
      <Field
        label={ko.demographics.threshold}
        error={threshold === null ? ko.demographics.thresholdInvalid : undefined}
        className="narrow"
      >
        {(c) => (
          <input
            {...c}
            className="num-input"
            inputMode="numeric"
            value={thresholdText}
            onChange={(e) => setThresholdText(e.target.value)}
          />
        )}
      </Field>
      <ErrorNotice error={rows.error} />
      {rows.isLoading ? <p className="muted">{ko.common.loading}</p> : null}
      {demographics.length === 0 ? <p className="muted">{ko.demographics.noDemographics}</p> : null}
      {rows.data ? (
        <div className="card-grid">
          {demographics.map((c) => (
            <DemographicCard
              key={`${key}-${c}`}
              column={c}
              meta={head.codebook[c]!}
              rows={rows.data}
              threshold={threshold ?? DEFAULT_SMALL_GROUP_THRESHOLD}
              serverSmall={serverSmall?.[c]}
              existingColumns={head.columns}
            />
          ))}
        </div>
      ) : null}
      <ConfirmPanel />
    </section>
  );
}
