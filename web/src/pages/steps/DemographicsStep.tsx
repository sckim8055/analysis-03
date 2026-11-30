import { useMemo, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { useCategories, useCodeSuggestion } from '../../api/hooks';
import type { Cell, ChangeOperation, ColumnMeta, ConfirmResult, Refusal } from '../../api/types';
import type { Category, CategoryVariable } from '../../api/types-workspace';
import { Badge } from '../../components/Badge';
import { Button } from '../../components/Button';
import { ErrorNotice } from '../../components/ErrorNotice';
import { Field } from '../../components/Field';
import { useToast } from '../../components/Toast';
import { ko } from '../../i18n/ko';
import { byValueOrder, codeKey, displayCell, parseRowIds, parseStrictNumber } from '../../lib/cells';
import { formatCount } from '../../lib/counts';
import { stepPath } from '../../routes';
import { useWorkspace } from '../../state/WorkspaceContext';
import { useChangeRunner } from './useChangeRunner';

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
  variable: CategoryVariable;
  snapshotId: string;
  existingColumns: string[];
}

function TextCoding({
  column,
  categories,
  initial,
}: {
  column: string;
  categories: Category[];
  initial: Record<string, string>;
}) {
  const [codes, setCodes] = useState<Record<string, string>>(initial);
  const [problem, setProblem] = useState<string | null>(null);
  const runner = useChangeRunner();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setProblem(null);
    const mapping: [Cell, Cell][] = [];
    const labels: Record<string, string> = {};
    for (const f of categories) {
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
      <p className="muted">{ko.demographics.suggestionHint}</p>
      <table className="simple-table compact">
        <thead>
          <tr>
            <th scope="col">{ko.demographics.category}</th>
            <th scope="col">{ko.common.count}</th>
            <th scope="col">{ko.demographics.code}</th>
          </tr>
        </thead>
        <tbody>
          {categories.map((f) => (
            <tr key={freqKey(f.value)} className={f.small ? 'is-small' : undefined}>
              <td>
                {displayCell(f.value)} {f.small ? <Badge tone="danger">{ko.demographics.small}</Badge> : null}
              </td>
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

/** 글자 범주: 서버 코드 제안 (GET …/code-suggestion) 을 받아 입력칸에 채운다 (사용자가 확인·수정 후 적용). */
function TextCodingWithSuggestion({
  column,
  categories,
  snapshotId,
}: {
  column: string;
  categories: Category[];
  snapshotId: string;
}) {
  const { project } = useWorkspace();
  const q = useCodeSuggestion(project.id, snapshotId, column);
  if (q.isLoading) return <p className="muted">{ko.common.loading}</p>;
  const initial: Record<string, string> = {};
  const order = new Map<string, number>();
  (q.data?.suggestion ?? []).forEach((sgt, i) => {
    initial[freqKey(sgt.value)] = String(sgt.code);
    order.set(freqKey(sgt.value), i);
  });
  // 행 순서는 서버 제안 순서 (제안에 없는 범주는 뒤에)
  const rows = [...categories].sort(
    (a, b) => (order.get(freqKey(a.value)) ?? order.size) - (order.get(freqKey(b.value)) ?? order.size),
  );
  return (
    <>
      <ErrorNotice error={q.error} />
      {q.data ? (
        <p className="muted" data-testid="code-basis">
          {ko.demographics.suggestionBasis(ko.demographics.basisNames[q.data.basis] ?? q.data.basis)}
        </p>
      ) : null}
      <TextCoding key={q.data ? 'sgt' : 'none'} column={column} categories={rows} initial={initial} />
    </>
  );
}

function DemographicCard({ column, meta, variable, snapshotId, existingColumns }: CardProps) {
  const categories = useMemo(() => byValueOrder(variable.categories), [variable]);
  const hasText = categories.some((c) => !c.numeric);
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
    const chosen = categories.filter((f) => picked[freqKey(f.value)]);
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
      <p className="muted">
        {ko.demographics.basisN(formatCount(variable.n), formatCount(variable.missing))}
      </p>
      {hasText ? (
        <TextCodingWithSuggestion column={column} categories={categories} snapshotId={snapshotId} />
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
                {categories.map((f) => {
                  const k = freqKey(f.value);
                  return (
                    <tr key={k} className={f.small ? 'is-small' : undefined}>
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
                        {f.small ? <Badge tone="danger">{ko.demographics.small}</Badge> : null}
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
  const { project, ws, head, steps, confirmSample, markStep } = useWorkspace();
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
  // 서버는 클린징 완료 표시를 표시한 때의 스냅숏에 묶는다: 인구통계 작업으로 스냅숏이 바뀌면
  // 클린징이 "재실행 필요"가 된다. 사용자가 다시 표시할 수 있게 알린다 (자동으로 표시하지 않음).
  const s2 = steps[1];
  const cleansingStale = s2?.status === 'stale' && s2.markedDone && s2.reasons.includes('snapshot_changed');
  return (
    <section className="panel" aria-labelledby="confirm-title">
      <h2 id="confirm-title">{ko.demographics.confirmTitle}</h2>
      <p className="muted">{ko.demographics.confirmHint}</p>
      {ws.sample && ws.sample.snapshotId === ws.headSnapshotId ? (
        <dl className="facts">
          <dt>{ko.demographics.currentSample}</dt>
          <dd data-testid="sample-n">{ko.topbar.sampleN(formatCount(ws.sample.n))}</dd>
          <dt>{ko.demographics.sampleHash}</dt>
          <dd>
            <code className="hash">{ws.sample.sampleHash}</code>
          </dd>
          <dt>{ko.demographics.snapshotHash}</dt>
          <dd>
            <code className="hash">{head?.hash ?? ''}</code>
          </dd>
          <dt>{ko.demographics.confirmedAt}</dt>
          <dd>{ws.sample.confirmedAt}</dd>
        </dl>
      ) : null}
      {cleansingStale ? (
        <div className="notice notice-warn" role="status">
          <p>{ko.demographics.cleansingStale}</p>
          <Button onClick={() => void markStep(2).then(() => toast.show(ko.cleansing.markedDone, 'ok'))}>
            {ko.demographics.remarkCleansing}
          </Button>
        </div>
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
  const { project, head, headId, meta } = useWorkspace();
  const range = meta?.small_group_threshold;
  const [thresholdText, setThresholdText] = useState<string | null>(null);
  const text = thresholdText ?? (range ? String(range.default) : '');
  const ids = parseRowIds(text);
  const parsed = ids?.length === 1 ? ids[0]! : null;
  const threshold = parsed !== null && range && parsed >= range.min && parsed <= range.max ? parsed : null;
  const cats = useCategories(project.id, headId, threshold);

  if (!head) return null;
  const demographics = head.columns.filter((c) => head.codebook[c]?.role === 'demographic');
  const key = head.snapshot.id;
  const byColumn = new Map((cats.data?.variables ?? []).map((v) => [v.column, v]));

  return (
    <section className="step">
      <h1>{ko.demographics.title}</h1>
      <DemographicSelect key={`sel-${key}`} columns={head.columns} codebook={head.codebook} />
      <Field
        label={ko.demographics.threshold}
        error={
          range && threshold === null
            ? ko.demographics.thresholdInvalid(String(range.min), String(range.max))
            : undefined
        }
        className="narrow"
      >
        {(c) => (
          <input
            {...c}
            className="num-input"
            inputMode="numeric"
            value={text}
            onChange={(e) => setThresholdText(e.target.value)}
          />
        )}
      </Field>
      <ErrorNotice error={cats.error} />
      {cats.isLoading ? <p className="muted">{ko.common.loading}</p> : null}
      {demographics.length === 0 ? <p className="muted">{ko.demographics.noDemographics}</p> : null}
      {cats.data ? (
        <div className="card-grid">
          {demographics.map((c) => {
            const v = byColumn.get(c);
            return v ? (
              <DemographicCard
                key={`${key}-${c}`}
                column={c}
                meta={head.codebook[c]!}
                variable={v}
                snapshotId={key}
                existingColumns={head.columns}
              />
            ) : null;
          })}
        </div>
      ) : null}
      <ConfirmPanel />
    </section>
  );
}
