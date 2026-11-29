import { useMemo, useState } from 'react';
import type { Codebook, Issues, RowsPage } from '../../../api/types';
import { Badge } from '../../../components/Badge';
import { Field } from '../../../components/Field';
import { ko } from '../../../i18n/ko';
import { displayCell } from '../../../lib/cells';
import { formatCount, profileColumn, sortedFrequencies } from '../../../lib/counts';

export interface ProfilePanelProps {
  rows: RowsPage | undefined;
  codebook: Codebook;
  issues: Issues | undefined;
}

/** 변수별 프로파일 카드. 빈도·결측·최소·최대는 셀 값을 센 것, 척도 밖 표시는 서버 점검(issues) 결과. */
export function ProfilePanel({ rows, codebook, issues }: ProfilePanelProps) {
  const columns = rows?.columns ?? [];
  const [selected, setSelected] = useState<string>('');
  const column = selected && columns.includes(selected) ? selected : (columns[0] ?? '');
  const index = columns.indexOf(column);

  const profile = useMemo(
    () => (rows && index >= 0 ? profileColumn(column, index, rows.rows) : null),
    [rows, column, index],
  );
  const outOfRange = useMemo(() => {
    const set = new Set<string>();
    for (const o of issues?.out_of_range ?? []) if (o.column === column) set.add(String(o.value));
    return set;
  }, [issues, column]);

  if (!rows || !profile) return null;
  const meta = codebook[column];
  const isOut = (v: unknown) => outOfRange.has(typeof v === 'string' ? v.trim() : String(v));

  return (
    <section className="panel" aria-labelledby="profiles-title">
      <h2 id="profiles-title">{ko.cleansing.profilesTitle}</h2>
      <Field label={ko.cleansing.profileSelect}>
        {(c) => (
          <select {...c} value={column} onChange={(e) => setSelected(e.target.value)}>
            {columns.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        )}
      </Field>
      <article className="profile-card" aria-label={column}>
        <h3>
          <code>{column}</code> {meta ? <Badge tone="info">{ko.upload.roleNames[meta.role]}</Badge> : null}
        </h3>
        <p className="muted">{ko.cleansing.profileRowsBasis(formatCount(profile.n))}</p>
        <dl className="facts">
          {meta?.role === 'item' ? (
            <>
              <dt>{ko.cleansing.profileScale}</dt>
              <dd>
                {displayCell(meta.scale_min)} – {displayCell(meta.scale_max)}
              </dd>
            </>
          ) : null}
          <dt>{ko.cleansing.profileMissing}</dt>
          <dd>{formatCount(profile.missing)}</dd>
          <dt>{ko.cleansing.profileMin}</dt>
          <dd className={isOut(profile.min) ? 'is-out' : undefined}>
            {profile.min === null ? ko.common.none : displayCell(profile.min)}
          </dd>
          <dt>{ko.cleansing.profileMax}</dt>
          <dd className={isOut(profile.max) ? 'is-out' : undefined}>
            {profile.max === null ? ko.common.none : displayCell(profile.max)}
          </dd>
          <dt>{ko.cleansing.profileText}</dt>
          <dd>{profile.hasText ? ko.common.yes : ko.common.no}</dd>
        </dl>
        <table className="simple-table compact">
          <thead>
            <tr>
              <th scope="col">{ko.common.value}</th>
              <th scope="col">{ko.common.count}</th>
            </tr>
          </thead>
          <tbody>
            {sortedFrequencies(profile.frequencies).map((f) => (
              <tr
                key={`${typeof f.value}:${String(f.value)}`}
                className={isOut(f.value) ? 'is-out' : undefined}
              >
                <td>
                  {displayCell(f.value)}
                  {isOut(f.value) ? (
                    <span className="visually-hidden">{ko.cleansing.profileOutOfRange}</span>
                  ) : null}
                </td>
                <td>{formatCount(f.count)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </article>
    </section>
  );
}
