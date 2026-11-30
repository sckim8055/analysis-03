import { useState } from 'react';
import { useProfile } from '../../../api/hooks';
import { Badge } from '../../../components/Badge';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { Field } from '../../../components/Field';
import { ko } from '../../../i18n/ko';
import { byValueOrder, displayCell } from '../../../lib/cells';
import { formatCount } from '../../../lib/counts';
import { useWorkspace } from '../../../state/WorkspaceContext';

export interface ProfilePanelProps {
  columns: string[];
  snapshotId: string;
}

/**
 * 변수별 프로파일 카드. 빈도·결측·최소·최대·문자 값 여부·척도 밖 표시는 모두 서버 프로파일
 * (GET P/snapshots/{sid}/profile?column=) 그대로이며 브라우저에서 세지 않는다 (행 순서만 값 순서로).
 */
export function ProfilePanel({ columns, snapshotId }: ProfilePanelProps) {
  const { project } = useWorkspace();
  const [selected, setSelected] = useState<string>('');
  const column = selected && columns.includes(selected) ? selected : (columns[0] ?? '');
  const q = useProfile(project.id, snapshotId, column);
  const profile = q.data?.profiles[0];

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
      <ErrorNotice error={q.error} />
      {q.isLoading ? <p className="muted">{ko.common.loading}</p> : null}
      {profile ? (
        <article className="profile-card" aria-label={profile.column}>
          <h3>
            <code>{profile.column}</code> <Badge tone="info">{ko.upload.roleNames[profile.role]}</Badge>
          </h3>
          <p className="muted">{ko.cleansing.profileRowsBasis(formatCount(profile.n))}</p>
          <dl className="facts">
            {profile.role === 'item' ? (
              <>
                <dt>{ko.cleansing.profileScale}</dt>
                <dd>
                  {displayCell(profile.scale_min)} – {displayCell(profile.scale_max)}
                </dd>
              </>
            ) : null}
            <dt>{ko.cleansing.profileMissing}</dt>
            <dd>{formatCount(profile.missing)}</dd>
            <dt>{ko.cleansing.profileMin}</dt>
            <dd>{profile.min === null ? ko.common.none : displayCell(profile.min)}</dd>
            <dt>{ko.cleansing.profileMax}</dt>
            <dd className={profile.out_of_range.some((o) => o.value === profile.max) ? 'is-out' : undefined}>
              {profile.max === null ? ko.common.none : displayCell(profile.max)}
            </dd>
            <dt>{ko.cleansing.profileText}</dt>
            <dd>{profile.has_text ? ko.common.yes : ko.common.no}</dd>
          </dl>
          <table className="simple-table compact">
            <thead>
              <tr>
                <th scope="col">{ko.common.value}</th>
                <th scope="col">{ko.common.label}</th>
                <th scope="col">{ko.common.count}</th>
              </tr>
            </thead>
            <tbody>
              {byValueOrder(profile.frequencies).map((f) => (
                <tr
                  key={`${typeof f.value}:${String(f.value)}`}
                  className={f.out_of_range ? 'is-out' : undefined}
                >
                  <td>
                    {displayCell(f.value)}
                    {f.out_of_range ? (
                      <span className="visually-hidden">{ko.cleansing.profileOutOfRange}</span>
                    ) : null}
                  </td>
                  <td>{f.label ?? ''}</td>
                  <td>{formatCount(f.count)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </article>
      ) : null}
    </section>
  );
}
