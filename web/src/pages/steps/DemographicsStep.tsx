import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../../api/client';
import { qk, useCodeSuggestion } from '../../api/hooks';
import type {
  Cell,
  ChangeOperation,
  ColumnMeta,
  ConfirmResult,
  DerivedDefinition,
  Refusal,
} from '../../api/types';
import type { Category, CategoryVariable } from '../../api/types-workspace';
import { Badge } from '../../components/Badge';
import { Button } from '../../components/Button';
import { Collapsible } from '../../components/Collapsible';
import { ErrorNotice } from '../../components/ErrorNotice';
import { useToast } from '../../components/Toast';
import { ko } from '../../i18n/ko';
import { byValueOrder, codeKey, displayCell, parseRowIds, parseStrictNumber } from '../../lib/cells';
import { formatCount } from '../../lib/counts';
import { stepPath } from '../../routes';
import { useWorkspace } from '../../state/WorkspaceContext';
import { useChangeRunner } from './useChangeRunner';
import { CategoryLimitBadges, CategoryLimitsNote } from './limits/CategoryLimits';
import { MergeControls } from './demographics/MergeControls';
import { groupsOf, type PlanInput } from './demographics/remerge';
import './f7/demographics.css';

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
  const { meta } = useWorkspace();
  const candidates = columns.filter((c) => codebook[c]?.role !== 'item');
  const [draft, setDraft] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(candidates.map((c) => [c, codebook[c]?.role === 'demographic'])),
  );
  const runner = useChangeRunner();
  const changed = candidates.some((c) => (codebook[c]?.role === 'demographic') !== (draft[c] ?? false));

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
    <form className="panel demo-select" onSubmit={submit} aria-labelledby="demo-select-title">
      <div className="demo-select-head">
        <h2 id="demo-select-title">{ko.demographics.selectTitle}</h2>
        <Button type="submit" busy={runner.busy} disabled={!changed}>
          {ko.demographics.selectSave}
        </Button>
      </div>
      <div className="demo-check-row">
        {candidates.map((c) => (
          <label key={c} className="check demo-check">
            <input
              type="checkbox"
              checked={draft[c] ?? false}
              onChange={(e) => setDraft((d) => ({ ...d, [c]: e.target.checked }))}
            />
            <code>{c}</code>
          </label>
        ))}
      </div>
      <CategoryLimitsNote meta={meta} />
      <ErrorNotice error={runner.error} />
    </form>
  );
}

interface CardProps {
  column: string;
  meta: ColumnMeta;
  variable: CategoryVariable;
  snapshotId: string;
  existingColumns: string[];
  /** 이 열이 3단계 병합으로 만든 열이면 원래 열 이름 (서버 derived_columns) */
  derivedFrom: string | undefined;
  /** F8: 이 열로 만든 병합 열(변수명_r)의 지금 정의 (서버 derived_definitions; 없으면 undefined) */
  definition: DerivedDefinition | undefined;
  /** F8: 병합 열의 값 라벨과 범주 빈도 (서버) */
  derivedMeta: ColumnMeta | undefined;
  derivedVariable: CategoryVariable | undefined;
}

/** 글자 범주 → 숫자 코드 (값을 코드로 바꾸고 글자를 라벨로). 이미 숫자인 범주는 그 숫자가 코드다. */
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
    const owner = new Map<string, string>(); // 코드 → 그 코드를 쓰는 범주 (겹침 안내용)
    const empty: string[] = [];
    for (const f of categories) {
      if (f.numeric) {
        // 숫자 범주는 이미 코드: 바꾸지 않고 그 코드만 차지한다
        owner.set(codeKey(f.value), displayCell(f.value));
        continue;
      }
      const code = parseStrictNumber(codes[freqKey(f.value)] ?? '');
      if (code === null) {
        empty.push(displayCell(f.value));
        continue;
      }
      const prev = owner.get(String(code));
      if (prev !== undefined)
        return setProblem(ko.demographics.codeTaken(String(code), prev, displayCell(f.value)));
      owner.set(String(code), displayCell(f.value));
      mapping.push([f.value, code]);
      labels[String(code)] = String(f.value);
    }
    if (empty.length > 0) return setProblem(ko.demographics.codeEmpty(empty.join(', ')));
    if (mapping.length === 0) return;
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
      <p className="muted small">{ko.demographics.textHint}</p>
      <table className="simple-table compact demo-cats">
        <colgroup>
          <col />
          <col className="col-count" />
          <col className="col-code" />
        </colgroup>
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
              <td className="demo-cat-name">
                {displayCell(f.value)} {f.small ? <Badge tone="danger">{ko.demographics.small}</Badge> : null}
              </td>
              <td>{formatCount(f.count)}</td>
              <td>
                {f.numeric ? (
                  <span className="muted">{displayCell(f.value)}</span>
                ) : (
                  <input
                    className="num-input"
                    inputMode="numeric"
                    aria-label={`${displayCell(f.value)} ${ko.demographics.code}`}
                    value={codes[freqKey(f.value)] ?? ''}
                    onChange={(e) => setCodes((c) => ({ ...c, [freqKey(f.value)]: e.target.value }))}
                  />
                )}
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
  // 행 순서는 서버 제안 순서 (제안에 없는 범주 = 이미 숫자인 범주는 뒤에)
  const rows = [...categories].sort(
    (a, b) => (order.get(freqKey(a.value)) ?? order.size) - (order.get(freqKey(b.value)) ?? order.size),
  );
  return (
    <>
      <ErrorNotice error={q.error} />
      {q.data ? (
        <p className="muted small" data-testid="code-basis">
          {ko.demographics.suggestionBasis(ko.demographics.basisNames[q.data.basis] ?? q.data.basis)}
        </p>
      ) : null}
      <TextCoding key={q.data ? 'sgt' : 'none'} column={column} categories={rows} initial={initial} />
    </>
  );
}

/** 값 라벨 입력칸 하나: 칸을 떠나거나 Enter 를 누르면 바뀐 경우에만 저장한다 (자리표시 = 코드). */
function LabelCell({
  code,
  value,
  saved,
  onChange,
  onCommit,
}: {
  code: string;
  value: string;
  saved: string;
  onChange: (v: string) => void;
  onCommit: () => void;
}) {
  function onKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Enter') {
      e.preventDefault();
      onCommit();
    } else if (e.key === 'Escape') {
      onChange(saved);
    }
  }
  return (
    <input
      className={value !== saved ? 'demo-label is-dirty' : 'demo-label'}
      aria-label={`${code} ${ko.common.label}`}
      placeholder={code}
      value={value}
      maxLength={200}
      onChange={(e) => onChange(e.target.value)}
      onBlur={onCommit}
      onKeyDown={onKey}
    />
  );
}

function DemographicCard({
  column,
  meta,
  variable,
  snapshotId,
  existingColumns,
  derivedFrom,
  definition,
  derivedMeta,
  derivedVariable,
}: CardProps) {
  const { meta: limitsMeta } = useWorkspace();
  const categories = useMemo(() => byValueOrder(variable.categories), [variable]);
  const hasText = categories.some((c) => !c.numeric);
  const [labels, setLabels] = useState<Record<string, string>>(() => ({ ...meta.value_labels }));
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const labelRunner = useChangeRunner();
  const newName = `${column}_r`;
  const exists = existingColumns.includes(newName);
  // F8: 병합 열이 있으면 지금 정의를 서버에서 받아 다시 정의한다 (정의를 모르면 병합을 막고 알림)
  const known = !exists || definition !== undefined;
  const showPick = derivedFrom === undefined; // 병합으로 만든 열 자신은 고르지 않음 (원래 열 카드에서 바꿈)
  const canMerge = showPick && known;
  const chosen = canMerge ? categories.filter((f) => picked[freqKey(f.value)]) : [];
  const planInput: PlanInput = {
    source: column,
    column: newName,
    sourceCodes: categories.map((c) => c.value),
    sourceLabels: meta.value_labels,
    derivedLabels: derivedMeta?.value_labels ?? {},
    current: definition?.mapping ?? [],
    nextCode: variable.next_code,
    exists,
  };
  const afterOf = new Map<string, Cell>();
  if (exists && definition)
    for (const g of groupsOf(planInput.sourceCodes, definition.mapping))
      for (const src of g.sources) afterOf.set(codeKey(src), g.code);

  // 서버 라벨이 바뀌면 (저장·되돌리기) 그 코드의 입력칸만 맞춘다 — 다른 칸에 쓰던 글자는 지키기
  const prevLabels = useRef(meta.value_labels);
  useEffect(() => {
    const before = prevLabels.current;
    prevLabels.current = meta.value_labels;
    if (before === meta.value_labels) return;
    setLabels((cur) => {
      const next = { ...cur };
      const keys = new Set([...Object.keys(before), ...Object.keys(meta.value_labels)]);
      for (const k of keys) {
        if (before[k] !== meta.value_labels[k]) next[k] = meta.value_labels[k] ?? '';
      }
      return next;
    });
  }, [meta.value_labels]);

  async function commitLabels() {
    const clean = Object.fromEntries(
      Object.entries(labels)
        .map(([k, v]) => [k, v.trim()] as const)
        .filter(([, v]) => v !== ''),
    );
    const same =
      Object.keys(clean).length === Object.keys(meta.value_labels).length &&
      Object.entries(clean).every(([k, v]) => meta.value_labels[k] === v);
    if (same || labelRunner.busy) return;
    await labelRunner.run(
      [{ op: 'set_value_labels', params: { column, labels: clean }, reason: '' }],
      ko.demographics.labelsSaved,
    );
  }

  return (
    <article className="panel demo-card" aria-labelledby={`demo-${column}`}>
      <header className="demo-card-head">
        <h3 id={`demo-${column}`}>
          <code>{column}</code>
        </h3>
        <span className="muted small">
          {ko.demographics.basisN(formatCount(variable.n), formatCount(variable.missing))}
          {' · '}
          {ko.limits.categoryCount(formatCount(variable.categories.length))}
        </span>
        <CategoryLimitBadges meta={limitsMeta} n={variable.categories.length} />
      </header>
      {derivedFrom !== undefined ? (
        <p className="muted small" data-testid="demo-derived">
          {ko.demographics.derivedFrom(derivedFrom)} {ko.remerge.derivedHint(derivedFrom)}
        </p>
      ) : null}
      {hasText ? (
        <TextCodingWithSuggestion column={column} categories={categories} snapshotId={snapshotId} />
      ) : (
        <>
          <table className="simple-table compact demo-cats">
            <colgroup>
              {showPick ? <col className="col-pick" /> : null}
              <col className="col-code" />
              <col className="col-count" />
              <col />
              {afterOf.size > 0 ? <col className="col-after" /> : null}
            </colgroup>
            <thead>
              <tr>
                {showPick ? (
                  <th scope="col">
                    <span className="visually-hidden">{ko.demographics.mergeColumn}</span>
                  </th>
                ) : null}
                <th scope="col">{ko.demographics.category}</th>
                <th scope="col">{ko.common.count}</th>
                <th scope="col">{ko.common.label}</th>
                {afterOf.size > 0 ? <th scope="col">{ko.remerge.afterColumn}</th> : null}
              </tr>
            </thead>
            <tbody>
              {categories.map((f) => {
                const k = freqKey(f.value);
                const code = codeKey(f.value);
                const after = afterOf.get(code);
                const afterLabel =
                  after === undefined ? '' : (derivedMeta?.value_labels[codeKey(after)] ?? '');
                return (
                  <tr key={k} className={f.small ? 'is-small' : undefined}>
                    {showPick ? (
                      <td>
                        <input
                          type="checkbox"
                          aria-label={ko.demographics.mergePick(displayCell(f.value))}
                          checked={picked[k] ?? false}
                          disabled={!canMerge}
                          onChange={(e) => setPicked((p) => ({ ...p, [k]: e.target.checked }))}
                        />
                      </td>
                    ) : null}
                    <td className="demo-cat-name">
                      {displayCell(f.value)}{' '}
                      {f.small ? <Badge tone="danger">{ko.demographics.small}</Badge> : null}
                    </td>
                    <td>{formatCount(f.count)}</td>
                    <td>
                      <LabelCell
                        code={code}
                        value={labels[code] ?? ''}
                        saved={meta.value_labels[code] ?? ''}
                        onChange={(v) => setLabels((l) => ({ ...l, [code]: v }))}
                        onCommit={() => void commitLabels()}
                      />
                    </td>
                    {afterOf.size > 0 ? (
                      <td className="demo-after" data-testid={`after-${code}`}>
                        {after === undefined
                          ? ko.remerge.unmerged
                          : ko.remerge.groupLine(displayCell(after), afterLabel)}
                      </td>
                    ) : null}
                  </tr>
                );
              })}
            </tbody>
          </table>
          <ErrorNotice error={labelRunner.error} />
          {!known ? (
            <p className="muted small" data-testid="merge-exists">
              {ko.remerge.unknown(newName)}
            </p>
          ) : canMerge ? (
            <MergeControls
              key={definition ? `${definition.seq}` : 'new'}
              input={planInput}
              chosen={chosen}
              labelOf={(c) => labels[c] ?? ''}
              derivedCategories={derivedVariable?.categories}
              onDone={() => setPicked({})}
            />
          ) : null}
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
  const { project, ws, head, confirmSample } = useWorkspace();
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
  const current = ws.sample && ws.sample.snapshotId === ws.headSnapshotId ? ws.sample : undefined;
  return (
    <section className="panel demo-confirm" aria-labelledby="confirm-title">
      <div className="demo-confirm-row">
        <h2 id="confirm-title">{ko.demographics.confirmTitle}</h2>
        {current ? (
          <span data-testid="sample-n" className="demo-confirm-n">
            {ko.topbar.sampleN(formatCount(current.n))}
          </span>
        ) : null}
        <span className="muted small">{ko.demographics.confirmHint}</span>
        <Button variant="primary" busy={busy} onClick={confirm}>
          {ko.demographics.confirmButton}
        </Button>
      </div>
      {current ? (
        <Collapsible summary={ko.repro.summary} testId="sample-repro">
          <dl className="facts">
            <dt>{ko.demographics.sampleHash}</dt>
            <dd>
              <code className="hash">{current.sampleHash}</code>
            </dd>
            <dt>{ko.demographics.snapshotHash}</dt>
            <dd>
              <code className="hash">{head?.hash ?? ''}</code>
            </dd>
            <dt>{ko.demographics.confirmedAt}</dt>
            <dd>{current.confirmedAt}</dd>
          </dl>
        </Collapsible>
      ) : null}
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
  // 새 스냅숏(라벨 저장·병합)을 읽는 동안 앞 결과를 그대로 보여 준다 (카드가 사라졌다 나타나 입력 위치를 잃지 않게)
  const cats = useQuery({
    queryKey: qk.categories(project.id, headId ?? '', threshold ?? -1),
    queryFn: () => api.getCategories(project.id, headId!, threshold ?? undefined),
    enabled: headId !== undefined && threshold !== null,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  });

  if (!head) return null;
  const demographics = head.columns.filter((c) => head.codebook[c]?.role === 'demographic');
  const key = head.snapshot.id;
  const byColumn = new Map((cats.data?.variables ?? []).map((v) => [v.column, v]));
  const derived = new Map(head.derived_columns.map((d) => [d.column, d.source]));
  // F8: 병합 열의 지금 정의 (원래 열 → 변수명_r 만; 다른 이름으로 만든 열은 다시 정의 대상이 아님)
  const definitions = new Map(
    (head.derived_definitions ?? [])
      .filter((d) => d.column === `${d.source}_r`)
      .map((d) => [d.column, d] as const),
  );
  const thresholdError =
    range && threshold === null
      ? ko.demographics.thresholdInvalid(String(range.min), String(range.max))
      : undefined;

  return (
    <section className="step demo-step">
      <h1>{ko.demographics.title}</h1>
      <DemographicSelect key={`sel-${key}`} columns={head.columns} codebook={head.codebook} />
      <div className="demo-toolbar">
        <label htmlFor="demo-threshold" className="field-label">
          {ko.demographics.threshold}
        </label>
        <input
          id="demo-threshold"
          className="num-input"
          inputMode="numeric"
          value={text}
          aria-invalid={thresholdError ? true : undefined}
          aria-describedby={thresholdError ? 'demo-threshold-error' : undefined}
          onChange={(e) => setThresholdText(e.target.value)}
        />
        {thresholdError ? (
          <span id="demo-threshold-error" className="field-error" role="alert">
            {thresholdError}
          </span>
        ) : null}
        <span className="muted small" data-testid="label-hint">
          {ko.demographics.labelHint}
        </span>
      </div>
      <ErrorNotice error={cats.error} />
      {cats.isLoading ? <p className="muted">{ko.common.loading}</p> : null}
      {demographics.length === 0 ? <p className="muted">{ko.demographics.noDemographics}</p> : null}
      {cats.data ? (
        <div className="demo-grid">
          {demographics.map((c) => {
            const v = byColumn.get(c);
            return v ? (
              <DemographicCard
                key={c}
                column={c}
                meta={head.codebook[c]!}
                variable={v}
                snapshotId={key}
                existingColumns={head.columns}
                derivedFrom={derived.get(c)}
                definition={definitions.get(`${c}_r`)}
                derivedMeta={head.codebook[`${c}_r`]}
                derivedVariable={byColumn.get(`${c}_r`)}
              />
            ) : null;
          })}
        </div>
      ) : null}
      <ConfirmPanel />
    </section>
  );
}
