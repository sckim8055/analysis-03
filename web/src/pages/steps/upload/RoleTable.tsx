// 1단계 "열 역할" 표. F11: 이웃한 같은 무늬 열(a01–a07 …)은 접을 수 있는 묶음 한 줄로 보이고, 묶음 줄의 역할·척도는
// 묶음의 모든 열에 적용된다. 펼치면 열마다 고칠 수 있다 (묶음과 다르게 고친 열은 접어도 보이고 묶음에 "일부 다름").
// 묶음은 화면 표시일 뿐이다: 저장은 예전과 같이 열마다 바뀐 것만 set_role·set_scale 로 보낸다.
// 열이 많아도(500개) 가볍게: 접힌 묶음의 열 줄은 그리지 않고, 줄은 memo 로 바뀐 줄만 다시 그린다.
import { memo, useCallback, useMemo, useState } from 'react';
import type { ChangeOperation, Codebook, Role, SuggestedRole } from '../../../api/types';
import { Badge } from '../../../components/Badge';
import { Button } from '../../../components/Button';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { parseStrictNumber } from '../../../lib/cells';
import { formatCount } from '../../../lib/counts';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { useStepActions } from '../actions/StepActions';
import {
  differing,
  groupColumns,
  groupRange,
  roleCounts,
  type ColumnGroup,
  type RoleEntry,
  type RoleValue,
} from './roleGroups';
import './roleTable.css';

const ROLES: Role[] = ['item', 'demographic', 'other'];
const t = ko.f11.roles;

export interface RoleDraft extends RoleValue {
  role: Role;
}

type Filter = Role | 'all';

function numText(v: number | null | undefined): string {
  return v === null || v === undefined ? '' : String(v);
}

function rolesSaved(codebook: Codebook): boolean {
  return Object.values(codebook).some((m) => m.role !== 'other' || m.scale_min !== null);
}

export function initialDrafts(
  columns: string[],
  codebook: Codebook,
  suggested: Record<string, SuggestedRole> | undefined,
): Record<string, RoleDraft> {
  const useCodebook = rolesSaved(codebook) || !suggested;
  const out: Record<string, RoleDraft> = {};
  for (const c of columns) {
    const meta = codebook[c];
    const s = suggested?.[c];
    out[c] =
      useCodebook || !s
        ? { role: meta?.role ?? 'other', min: numText(meta?.scale_min), max: numText(meta?.scale_max) }
        : { role: s.role, min: numText(s.scale_min), max: numText(s.scale_max) };
  }
  return out;
}

function scaleText(v: RoleValue): string {
  return v.role === 'item' && (v.min !== '' || v.max !== '') ? t.scaleRange(v.min, v.max) : '';
}

interface RowProps {
  column: string;
  draft: RoleDraft;
  suggested: SuggestedRole | undefined;
  /** 묶음 안의 열 (들여쓰기) */
  member: boolean;
  /** 묶음 값과 다름 */
  differs: boolean;
  onChange: (col: string, patch: Partial<RoleDraft>) => void;
}

const ColumnRow = memo(function ColumnRow({
  column: c,
  draft: d,
  suggested: s,
  member,
  differs,
  onChange,
}: RowProps) {
  return (
    <tr
      className={
        [member ? 'role-member' : '', differs ? 'role-differs' : ''].filter(Boolean).join(' ') || undefined
      }
    >
      <th scope="row">
        <code>{c}</code>
        {differs ? (
          <>
            {' '}
            <Badge tone="warn">{t.mixedOption}</Badge>
          </>
        ) : null}
      </th>
      <td>{s ? <Badge tone="info">{ko.upload.roleNames[s.role]}</Badge> : ko.common.none}</td>
      <td>
        <select
          aria-label={`${c} ${ko.upload.role}`}
          value={d.role}
          onChange={(e) => onChange(c, { role: e.target.value as Role })}
        >
          {ROLES.map((r) => (
            <option key={r} value={r}>
              {ko.upload.roleNames[r]}
            </option>
          ))}
        </select>
      </td>
      <td>
        <input
          aria-label={`${c} ${ko.upload.scaleMin}`}
          className="num-input"
          inputMode="decimal"
          disabled={d.role !== 'item'}
          value={d.min}
          onChange={(e) => onChange(c, { min: e.target.value })}
        />
      </td>
      <td>
        <input
          aria-label={`${c} ${ko.upload.scaleMax}`}
          className="num-input"
          inputMode="decimal"
          disabled={d.role !== 'item'}
          value={d.max}
          onChange={(e) => onChange(c, { max: e.target.value })}
        />
      </td>
    </tr>
  );
});

interface GroupRowProps {
  group: ColumnGroup;
  base: RoleDraft;
  proposed: Role | undefined;
  expanded: boolean;
  nDiffer: number;
  onToggle: (id: string) => void;
  onChange: (group: ColumnGroup, patch: Partial<RoleDraft>) => void;
}

const GroupRow = memo(function GroupRow({
  group,
  base,
  proposed,
  expanded,
  nDiffer,
  onToggle,
  onChange,
}: GroupRowProps) {
  const range = groupRange(group);
  const summary = t.groupSummary(
    range,
    formatCount(group.columns.length),
    ko.upload.roleNames[base.role] ?? base.role,
    scaleText(base),
  );
  return (
    <tr className="role-group" data-testid={`role-group-${group.id}`}>
      <th scope="row">
        <button
          type="button"
          className="role-toggle"
          aria-expanded={expanded}
          aria-label={expanded ? t.collapse(range) : t.expand(range)}
          onClick={() => onToggle(group.id)}
        >
          <span aria-hidden="true">{expanded ? '▾' : '▸'}</span>
        </button>{' '}
        <span className="role-group-summary">{summary}</span>
        {nDiffer > 0 ? (
          <>
            {' '}
            <Badge tone="warn">{t.mixed(formatCount(nDiffer))}</Badge>
          </>
        ) : null}
      </th>
      <td>{proposed ? <Badge tone="info">{ko.upload.roleNames[proposed]}</Badge> : ko.common.none}</td>
      <td>
        <select
          aria-label={t.groupField(range, ko.upload.role)}
          value={base.role}
          onChange={(e) => onChange(group, { role: e.target.value as Role })}
        >
          {ROLES.map((r) => (
            <option key={r} value={r}>
              {ko.upload.roleNames[r]}
            </option>
          ))}
        </select>
      </td>
      <td>
        <input
          aria-label={t.groupField(range, ko.upload.scaleMin)}
          className="num-input"
          inputMode="decimal"
          disabled={base.role !== 'item'}
          value={base.min}
          onChange={(e) => onChange(group, { min: e.target.value })}
        />
      </td>
      <td>
        <input
          aria-label={t.groupField(range, ko.upload.scaleMax)}
          className="num-input"
          inputMode="decimal"
          disabled={base.role !== 'item'}
          value={base.max}
          onChange={(e) => onChange(group, { max: e.target.value })}
        />
      </td>
    </tr>
  );
});

export function RoleTable({ suggested }: { suggested: Record<string, SuggestedRole> | undefined }) {
  const { head, applyChanges, markStep } = useWorkspace();
  const toast = useToast();
  const columns = useMemo(() => head?.columns ?? [], [head]);
  const codebook = useMemo(() => head?.codebook ?? {}, [head]);
  // 처음 값(제안 또는 저장된 코드북) — 묶음은 이 값으로 한 번 정한다
  const [initial] = useState<Record<string, RoleDraft>>(() => initialDrafts(columns, codebook, suggested));
  const entries = useMemo(() => groupColumns(columns, initial), [columns, initial]);
  const [drafts, setDrafts] = useState<Record<string, RoleDraft>>(initial);
  const [bases, setBases] = useState<Record<string, RoleDraft>>(() => {
    const out: Record<string, RoleDraft> = {};
    for (const e of entries) if (e.kind === 'group') out[e.id] = initial[e.columns[0]!]!;
    return out;
  });
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(() => new Set());
  const [filter, setFilter] = useState<Filter>('all');
  const [problems, setProblems] = useState<string[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const setColumn = useCallback((col: string, patch: Partial<RoleDraft>) => {
    setDrafts((d) => ({ ...d, [col]: { ...d[col]!, ...patch } }));
  }, []);

  const setGroup = useCallback((group: ColumnGroup, patch: Partial<RoleDraft>) => {
    setBases((b) => ({ ...b, [group.id]: { ...b[group.id]!, ...patch } }));
    setDrafts((d) => {
      const next = { ...d };
      for (const c of group.columns) next[c] = { ...d[c]!, ...patch };
      return next;
    });
  }, []);

  const toggle = useCallback((id: string) => {
    setExpanded((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  const groups = entries.filter((e): e is ColumnGroup => e.kind === 'group');
  const counts = roleCounts(ROLES, drafts);
  const shows = (c: string) => filter === 'all' || drafts[c]?.role === filter;

  // F11: 저장하지 않은 변경 = 지금 값이 저장된 코드북과 다른 열이 있음 (처음 제안도 저장 전이면 변경)
  // 저장한 직후 새 스냅숏(코드북)을 다시 받기 전에도 "저장하지 않은 변경" 으로 보이지 않게, 마지막으로 저장한 값을 기억한다
  const [savedDrafts, setSavedDrafts] = useState<Record<string, RoleDraft> | null>(null);
  const dirty =
    drafts !== savedDrafts &&
    columns.some((c) => {
      const d = drafts[c];
      const meta = codebook[c];
      if (!d) return false;
      if ((meta?.role ?? 'other') !== d.role) return true;
      return d.role === 'item' && (numText(meta?.scale_min) !== d.min || numText(meta?.scale_max) !== d.max);
    });

  /** 역할 저장 (아래 단추와 단계 이동 막대가 같이 씀). 성공하면 true. */
  async function save(): Promise<boolean> {
    const ops: ChangeOperation[] = [];
    const bad: string[] = [];
    for (const c of columns) {
      const d = drafts[c]!;
      const meta = codebook[c];
      if (meta?.role !== d.role)
        ops.push({ op: 'set_role', params: { column: c, role: d.role }, reason: '' });
      if (d.role === 'item') {
        const lo = parseStrictNumber(d.min);
        const hi = parseStrictNumber(d.max);
        if (lo === null || hi === null || !(lo < hi)) {
          bad.push(ko.upload.scaleInvalid(c));
          continue;
        }
        if (meta?.scale_min !== lo || meta?.scale_max !== hi) {
          ops.push({ op: 'set_scale', params: { column: c, scale_min: lo, scale_max: hi }, reason: '' });
        }
      }
    }
    setProblems(bad);
    if (bad.length > 0) return false;
    setBusy(true);
    setError(null);
    try {
      if (ops.length === 0) {
        await markStep(1);
        toast.show(ko.upload.rolesUnchanged, 'info');
      } else {
        await applyChanges(ops);
        await markStep(1);
        toast.show(ko.upload.rolesSaved, 'ok');
      }
      setSavedDrafts(drafts);
      return true;
    } catch (err) {
      setError(err);
      return false;
    } finally {
      setBusy(false);
    }
  }
  useStepActions({ dirty, save, saving: busy });

  function rowsOf(entry: RoleEntry) {
    if (entry.kind === 'single') {
      const d = drafts[entry.column];
      if (!d || !shows(entry.column)) return null;
      return (
        <ColumnRow
          key={entry.column}
          column={entry.column}
          draft={d}
          suggested={suggested?.[entry.column]}
          member={false}
          differs={false}
          onChange={setColumn}
        />
      );
    }
    const base = bases[entry.id]!;
    if (!entry.columns.some(shows)) return null;
    const diff = new Set(differing(entry, base, drafts));
    const open = expanded.has(entry.id);
    const members = entry.columns.filter((c) => shows(c) && (open || diff.has(c)));
    return [
      <GroupRow
        key={`g:${entry.id}`}
        group={entry}
        base={base}
        proposed={suggested?.[entry.columns[0]!]?.role}
        expanded={open}
        nDiffer={diff.size}
        onToggle={toggle}
        onChange={setGroup}
      />,
      ...members.map((c) => (
        <ColumnRow
          key={c}
          column={c}
          draft={drafts[c]!}
          suggested={suggested?.[c]}
          member
          differs={diff.has(c)}
          onChange={setColumn}
        />
      )),
    ];
  }

  const rows = entries.map(rowsOf).filter((x) => x !== null);
  return (
    <section className="panel" aria-labelledby="roles-title">
      <h2 id="roles-title">{ko.upload.rolesTitle}</h2>
      <p className="muted">{ko.upload.rolesHint}</p>
      <p className="muted" data-testid="role-other-hint">
        {ko.upload.roleOtherHint}
      </p>
      {groups.length > 0 ? <p className="muted">{t.groupHint}</p> : null}
      <div className="role-toolbar" role="toolbar" aria-label={t.toolbar}>
        {groups.length > 0 ? (
          <>
            <Button onClick={() => setExpanded(new Set(groups.map((g) => g.id)))}>{t.expandAll}</Button>
            <Button onClick={() => setExpanded(new Set())}>{t.collapseAll}</Button>
          </>
        ) : null}
        <label className="role-filter">
          {t.filter}{' '}
          <select value={filter} onChange={(e) => setFilter(e.target.value as Filter)}>
            <option value="all">{t.filterAll}</option>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {ko.upload.roleNames[r]}
              </option>
            ))}
          </select>
        </label>
        <span className="role-counts" aria-label={t.countsLabel} data-testid="role-counts">
          {counts.map((c) => t.count(ko.upload.roleNames[c.role] ?? c.role, formatCount(c.n))).join(' · ')}
        </span>
      </div>
      <div className="scroll-x">
        <table className="simple-table compact role-table">
          <thead>
            <tr>
              <th scope="col">{ko.upload.roleColumn}</th>
              <th scope="col">{ko.upload.roleSuggested}</th>
              <th scope="col">{ko.upload.role}</th>
              <th scope="col">{ko.upload.scaleMin}</th>
              <th scope="col">{ko.upload.scaleMax}</th>
            </tr>
          </thead>
          <tbody>{rows}</tbody>
        </table>
      </div>
      {rows.length === 0 ? <p className="muted">{t.noneShown}</p> : null}
      {problems.length > 0 ? (
        <ul className="field-error" role="alert">
          {problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      ) : null}
      <ErrorNotice error={error} />
      <Button variant="primary" onClick={() => void save()} busy={busy}>
        {ko.upload.saveRoles}
      </Button>
    </section>
  );
}
