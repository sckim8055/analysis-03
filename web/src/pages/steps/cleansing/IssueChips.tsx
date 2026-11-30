// F7: 자동 탐지 목록을 한 줄의 개수 칩으로. 칩을 누르면 그 목록만 촘촘한 표로 펼친다 (높이 제한 + 스크롤).
// 개수·목록은 서버 점검 결과(스냅숏 응답의 issues) 그대로다 (브라우저에서 탐지하지 않음).
import { useState } from 'react';
import type { Cell, Issues } from '../../../api/types';
import { Badge } from '../../../components/Badge';
import { Button } from '../../../components/Button';
import { ko } from '../../../i18n/ko';
import { displayCell } from '../../../lib/cells';
import { formatCount } from '../../../lib/counts';

export const ISSUE_KINDS = [
  'out_of_range',
  'non_numeric',
  'missing',
  'straight_lining',
  'duplicates',
  'reverse_candidates',
] as const;
export type IssueKind = (typeof ISSUE_KINDS)[number];

/** 표 하나에 그리는 최대 줄 수 (넘으면 "외 n건") */
export const ISSUE_TABLE_LIMIT = 500;

export interface IssueChipsProps {
  issues: Issues | undefined;
  onEditCell: (rowId: number, column: string) => void;
  onExcludeRows: (rowIds: number[]) => void;
  onOpenColumn: (column: string) => void;
}

function countOf(issues: Issues, kind: IssueKind): number {
  return issues[kind].length;
}

function More({ total, cols }: { total: number; cols: number }) {
  return total > ISSUE_TABLE_LIMIT ? (
    <tr>
      <td colSpan={cols} className="muted">
        {ko.cleansing.moreItems(formatCount(total - ISSUE_TABLE_LIMIT))}
      </td>
    </tr>
  ) : null;
}

function IssueTable({
  kind,
  issues,
  onEditCell,
  onExcludeRows,
  onOpenColumn,
}: IssueChipsProps & { kind: IssueKind; issues: Issues }) {
  const t = ko.cleansingF7;
  if (kind === 'out_of_range' || kind === 'non_numeric' || kind === 'missing') {
    const list = issues[kind];
    return (
      <table className="simple-table compact issue-table">
        <thead>
          <tr>
            <th scope="col">{ko.common.rowId}</th>
            <th scope="col">{t.colColumn}</th>
            <th scope="col">{t.colValue}</th>
            <th scope="col">
              <span className="visually-hidden">{t.colAction}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {list.slice(0, ISSUE_TABLE_LIMIT).map((o) => (
            <tr key={`${o.row_id}|${o.column}`} className={kind === 'out_of_range' ? 'is-out' : undefined}>
              <td>{o.row_id}</td>
              <td>
                <code>{o.column}</code>
              </td>
              <td>{kind === 'missing' ? ko.common.missing : displayCell((o as { value?: Cell }).value)}</td>
              <td className="issue-action">
                <Button
                  variant="ghost"
                  aria-label={t.editCellOf(String(o.row_id), o.column)}
                  onClick={() => onEditCell(o.row_id, o.column)}
                >
                  {ko.cleansing.editCell}
                </Button>
              </td>
            </tr>
          ))}
          <More total={list.length} cols={4} />
        </tbody>
      </table>
    );
  }
  if (kind === 'straight_lining') {
    return (
      <table className="simple-table compact issue-table">
        <thead>
          <tr>
            <th scope="col">{ko.common.rowId}</th>
            <th scope="col">
              <span className="visually-hidden">{t.colAction}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {issues.straight_lining.slice(0, ISSUE_TABLE_LIMIT).map((rid) => (
            <tr key={rid}>
              <td>{rid}</td>
              <td className="issue-action">
                <Button variant="ghost" onClick={() => onExcludeRows([rid])}>
                  {ko.cleansing.excludeThis}
                </Button>
              </td>
            </tr>
          ))}
          <More total={issues.straight_lining.length} cols={2} />
        </tbody>
      </table>
    );
  }
  if (kind === 'duplicates') {
    return (
      <table className="simple-table compact issue-table">
        <thead>
          <tr>
            <th scope="col">{t.colRows}</th>
            <th scope="col">
              <span className="visually-hidden">{t.colAction}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {issues.duplicates.slice(0, ISSUE_TABLE_LIMIT).map((group) => (
            <tr key={group.join(',')}>
              <td>{ko.cleansing.duplicateGroup(group.join(', '))}</td>
              <td className="issue-action">
                <Button variant="ghost" onClick={() => onExcludeRows(group.slice(1))}>
                  {t.excludeLater}
                </Button>
              </td>
            </tr>
          ))}
          <More total={issues.duplicates.length} cols={2} />
        </tbody>
      </table>
    );
  }
  return (
    <table className="simple-table compact issue-table">
      <thead>
        <tr>
          <th scope="col">{t.colItem}</th>
          <th scope="col">{ko.cleansing.rLabel}</th>
          <th scope="col">
            <span className="visually-hidden">{t.colAction}</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {issues.reverse_candidates.map((c) => (
          <tr key={c.item}>
            <td>
              <code>{c.item}</code>{' '}
              {c.already_reverse ? <Badge tone="info">{ko.cleansing.alreadyReverse}</Badge> : null}
            </td>
            <td data-testid="reverse-r">{c.r_text}</td>
            <td className="issue-action">
              <Button variant="ghost" onClick={() => onOpenColumn(c.item)}>
                {t.openVariable}
              </Button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function IssueChips(props: IssueChipsProps) {
  const { issues } = props;
  const [open, setOpen] = useState<IssueKind | null>(null);
  const t = ko.cleansingF7;
  if (!issues) {
    return <p className="notice notice-warn">{ko.cleansing.issuesMissing}</p>;
  }
  return (
    <section className="issue-chips-wrap" aria-labelledby="issues-title">
      <div className="issue-chips">
        <h2 id="issues-title" className="issue-chips-title">
          {t.issuesTitle}
        </h2>
        {ISSUE_KINDS.map((kind) => {
          const n = countOf(issues, kind);
          const active = open === kind;
          return (
            <button
              key={kind}
              type="button"
              className={['issue-chip', n > 0 ? 'has-issues' : 'is-zero', active ? 'is-active' : '']
                .filter(Boolean)
                .join(' ')}
              aria-expanded={active}
              aria-controls={`issue-list-${kind}`}
              disabled={n === 0}
              title={ko.cleansing.issueKinds[kind]}
              onClick={() => setOpen(active ? null : kind)}
            >
              {t.chips[kind]} <strong>{formatCount(n)}</strong>
            </button>
          );
        })}
      </div>
      {open !== null ? (
        <div
          className="issue-list-box"
          id={`issue-list-${open}`}
          role="region"
          aria-label={ko.cleansing.issueKinds[open]}
        >
          <IssueTable {...props} kind={open} issues={issues} />
        </div>
      ) : null}
      {issues.notes.length > 0 ? (
        <ul className="muted small issue-notes" aria-label={ko.cleansing.notesTitle}>
          {issues.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
