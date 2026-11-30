import type { ReactNode } from 'react';
import type { Cell, Issues } from '../../../api/types';
import { Badge } from '../../../components/Badge';
import { Button } from '../../../components/Button';
import { ko } from '../../../i18n/ko';
import { displayCell } from '../../../lib/cells';
import { formatCount } from '../../../lib/counts';

export const ISSUE_LIST_LIMIT = 100;

export interface IssuesPanelProps {
  issues: Issues | undefined;
  onEditCell: (rowId: number, column: string) => void;
  onExcludeRows: (rowIds: number[]) => void;
}

function Section({ kind, count, children }: { kind: string; count: number; children?: ReactNode }) {
  const id = `issue-${kind}`;
  return (
    <section className="issue-section" aria-labelledby={id}>
      <h3 id={id}>
        {ko.cleansing.issueKinds[kind]}{' '}
        <Badge tone={count > 0 ? 'warn' : 'ok'}>
          {count > 0 ? ko.cleansing.issueCount(formatCount(count)) : ko.cleansing.issueNone}
        </Badge>
      </h3>
      {count > 0 ? children : null}
    </section>
  );
}

function More({ total }: { total: number }) {
  return total > ISSUE_LIST_LIMIT ? (
    <li className="muted">{ko.cleansing.moreItems(formatCount(total - ISSUE_LIST_LIMIT))}</li>
  ) : null;
}

/** 서버 점검 결과(issues)를 그대로 보여 준다 (브라우저에서 탐지하지 않음). */
export function IssuesPanel({ issues, onEditCell, onExcludeRows }: IssuesPanelProps) {
  if (!issues) {
    return (
      <section className="panel" aria-labelledby="issues-title">
        <h2 id="issues-title">{ko.cleansing.issuesTitle}</h2>
        <p className="notice notice-warn">{ko.cleansing.issuesMissing}</p>
      </section>
    );
  }
  const cellList = (list: { row_id: number; column: string; value?: Cell }[], tone: 'danger' | 'warn') => (
    <ul className="issue-list">
      {list.slice(0, ISSUE_LIST_LIMIT).map((o) => (
        <li key={`${o.row_id}|${o.column}`}>
          <span className={tone === 'danger' ? 'is-out' : undefined}>
            {ko.common.rowId} {o.row_id} · <code>{o.column}</code>
            {o.value !== undefined ? <> · {displayCell(o.value)}</> : null}
          </span>{' '}
          <Button variant="ghost" onClick={() => onEditCell(o.row_id, o.column)}>
            {ko.cleansing.editCell}
          </Button>
        </li>
      ))}
      <More total={list.length} />
    </ul>
  );

  return (
    <section className="panel" aria-labelledby="issues-title">
      <h2 id="issues-title">{ko.cleansing.issuesTitle}</h2>
      <Section kind="out_of_range" count={issues.out_of_range.length}>
        {cellList(issues.out_of_range, 'danger')}
      </Section>
      <Section kind="non_numeric" count={issues.non_numeric.length}>
        {cellList(issues.non_numeric, 'warn')}
      </Section>
      <Section kind="missing" count={issues.missing.length}>
        {cellList(issues.missing, 'warn')}
      </Section>
      <Section kind="straight_lining" count={issues.straight_lining.length}>
        <ul className="issue-list">
          {issues.straight_lining.slice(0, ISSUE_LIST_LIMIT).map((rid) => (
            <li key={rid}>
              {ko.common.rowId} {rid}{' '}
              <Button variant="ghost" onClick={() => onExcludeRows([rid])}>
                {ko.cleansing.excludeThis}
              </Button>
            </li>
          ))}
          <More total={issues.straight_lining.length} />
        </ul>
      </Section>
      <Section kind="duplicates" count={issues.duplicates.length}>
        <ul className="issue-list">
          {issues.duplicates.slice(0, ISSUE_LIST_LIMIT).map((group) => (
            <li key={group.join(',')}>
              {ko.cleansing.duplicateGroup(group.join(', '))}{' '}
              <Button variant="ghost" onClick={() => onExcludeRows(group.slice(1))}>
                {ko.cleansing.excludeThis}
              </Button>
            </li>
          ))}
          <More total={issues.duplicates.length} />
        </ul>
      </Section>
      <Section kind="reverse_candidates" count={issues.reverse_candidates.length}>
        <ul className="issue-list">
          {issues.reverse_candidates.map((c) => (
            <li key={c.item}>
              <code>{c.item}</code> · {ko.cleansing.rLabel} <span data-testid="reverse-r">{c.r_text}</span>
              {c.already_reverse ? (
                <>
                  {' '}
                  <Badge tone="info">{ko.cleansing.alreadyReverse}</Badge>
                </>
              ) : null}
            </li>
          ))}
        </ul>
      </Section>
      {issues.notes.length > 0 ? (
        <section className="issue-section" aria-labelledby="issue-notes">
          <h3 id="issue-notes">{ko.cleansing.notesTitle}</h3>
          <ul>
            {issues.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </section>
      ) : null}
    </section>
  );
}
