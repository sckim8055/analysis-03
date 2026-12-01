// F7: 카드를 눌렀을 때 여는 변수 상세·수정 패널. 빈도표·결측·최소·최대는 서버 프로파일 그대로.
// 역코딩은 표시(FLAG)일 뿐 자료 값을 바꾸지 않는다: 분석 엔진이 분석할 때 (min + max) − v 로 뒤집고,
// 미리보기 줄(원값 → 분석 때 값)도 서버(profile.reverse_preview)가 만든 것을 그대로 보여 준다.
import type { ColumnMeta, RowsPage } from '../../../api/types';
import type { ColumnProfile } from '../../../api/types-workspace';
import { Badge } from '../../../components/Badge';
import { Button } from '../../../components/Button';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { ko } from '../../../i18n/ko';
import { byValueOrder, displayCell } from '../../../lib/cells';
import { formatCount } from '../../../lib/counts';
import { useChangeRunner } from '../useChangeRunner';
import { EditValueForm, type CellTarget } from './ActionsPanel';

/** 미리보기 줄 수 (서버가 준 척도 전체 중 앞 몇 줄) */
export const REVERSE_PREVIEW_ROWS = 3;

/** 역코딩 표시 문항 옆에 붙는 안내 + 원값 → 분석 때 값 미리보기 (서버 문자열). */
export function ReverseNote({ profile }: { profile: ColumnProfile | undefined }) {
  const t = ko.cleansingF7;
  const pairs = profile?.reverse_preview ?? null;
  return (
    <span className="reverse-note" data-testid="reverse-note">
      <span>{t.reverseNote}</span>
      {pairs && pairs.length > 0 ? (
        <span className="reverse-preview" aria-label={t.reversePreviewLabel}>
          {pairs.slice(0, REVERSE_PREVIEW_ROWS).map((p) => (
            <span key={p.from} className="reverse-pair">
              {p.from}
              {t.arrow}
              {p.to}
            </span>
          ))}
          {pairs.length > REVERSE_PREVIEW_ROWS ? <span className="muted">{t.ellipsis}</span> : null}
        </span>
      ) : null}
    </span>
  );
}

export function VariableDetail({
  column,
  meta,
  profile,
  rows,
  target,
  onClose,
}: {
  column: string;
  meta: ColumnMeta | undefined;
  profile: ColumnProfile | undefined;
  rows: RowsPage | undefined;
  target: CellTarget;
  onClose: () => void;
}) {
  const t = ko.cleansingF7;
  const reverseRunner = useChangeRunner();
  const isItem = meta?.role === 'item';
  const reverse = meta?.reverse ?? false;

  function toggleReverse() {
    void reverseRunner.run(
      [{ op: 'set_reverse', params: { column, reverse: !reverse }, reason: '' }],
      reverse ? t.reverseOff(column) : t.reverseOn(column),
    );
  }

  return (
    <aside className="panel vdetail" aria-labelledby="vdetail-title">
      <div className="vdetail-head">
        <h2 id="vdetail-title">
          <code>{column}</code>
        </h2>
        {meta ? <Badge tone="info">{ko.upload.roleNames[meta.role]}</Badge> : null}
        <Button variant="ghost" className="vdetail-close" onClick={onClose} aria-label={t.closeDetail}>
          {t.close}
        </Button>
      </div>
      {profile ? (
        <article className="profile-card" aria-label={profile.column}>
          <dl className="facts facts-inline">
            <dt>{ko.cleansingF7.factN}</dt>
            <dd>{formatCount(profile.n)}</dd>
            <dt>{ko.cleansing.profileMissing}</dt>
            <dd>{formatCount(profile.missing)}</dd>
            {profile.role === 'item' ? (
              <>
                <dt>{ko.cleansing.profileScale}</dt>
                <dd>
                  {displayCell(profile.scale_min)}–{displayCell(profile.scale_max)}
                </dd>
              </>
            ) : null}
            <dt>{ko.cleansing.profileMin}</dt>
            <dd>{profile.min === null ? ko.common.none : displayCell(profile.min)}</dd>
            <dt>{ko.cleansing.profileMax}</dt>
            <dd className={profile.out_of_range.some((o) => o.value === profile.max) ? 'is-out' : undefined}>
              {profile.max === null ? ko.common.none : displayCell(profile.max)}
            </dd>
            <dt>{ko.cleansing.profileText}</dt>
            <dd>{profile.has_text ? ko.common.yes : ko.common.no}</dd>
          </dl>
          <div className="vdetail-freq">
            <table className="simple-table compact">
              <thead>
                <tr>
                  <th scope="col">{ko.common.value}</th>
                  {isItem ? null : <th scope="col">{ko.common.label}</th>}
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
                    {isItem ? null : <td>{f.label ?? ''}</td>}
                    <td>{formatCount(f.count)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {profile.truncated ? (
              <p className="muted" role="note">
                {ko.cleansing.profileTruncated(
                  formatCount(profile.frequencies.length),
                  formatCount(profile.distinct),
                )}
              </p>
            ) : null}
          </div>
        </article>
      ) : (
        <p className="muted">{ko.common.loading}</p>
      )}
      {isItem ? (
        <section className="vdetail-reverse" aria-label={t.reverseSection}>
          <label className="check">
            <input type="checkbox" checked={reverse} disabled={reverseRunner.busy} onChange={toggleReverse} />
            {t.reverseToggle}
          </label>
          {reverse ? <ReverseNote profile={profile} /> : null}
          <ErrorNotice error={reverseRunner.error} />
        </section>
      ) : null}
      <EditValueForm key={`edit-${column}`} rows={rows} target={target} fixedColumn={column} />
    </aside>
  );
}
