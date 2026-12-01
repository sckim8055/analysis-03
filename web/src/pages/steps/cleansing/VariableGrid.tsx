// F7: 변수마다 작은 카드 (이름, n, 결측, 최소–최대, 값 빈도 막대; 척도 밖 값은 빨간색). 카드를 누르면 상세·수정 패널.
// 모든 수는 서버 프로파일 그대로이고, 막대 길이만 빈도 / 최대 빈도 (src/lib/counts.ts percent) 로 그린다.
import { memo } from 'react';
import type { Codebook } from '../../../api/types';
import type { ColumnProfile } from '../../../api/types-workspace';
import { ko } from '../../../i18n/ko';
import { byValueOrder, displayCell } from '../../../lib/cells';
import { formatCount, percent } from '../../../lib/counts';

/** 카드 막대 목록에 그리는 최대 값 수. 서로 다른 값이 더 많으면 막대 대신 개수만 (예: 응답 번호). */
export const CARD_BARS = 7;
export const CARD_MANY_VALUES = 12;

function MiniBars({ profile }: { profile: ColumnProfile }) {
  const freqs = profile.frequencies;
  if (freqs.length === 0) return <p className="muted vcard-note">{ko.cleansingF7.noValues}</p>;
  // T-55: 서버는 상위 50개만 보내므로 서로 다른 값 수는 distinct (서버 값)
  if (profile.distinct > CARD_MANY_VALUES)
    return <p className="muted vcard-note">{ko.cleansingF7.manyValues(formatCount(profile.distinct))}</p>;
  const ordered = byValueOrder(freqs);
  const shown = ordered.slice(0, CARD_BARS);
  let max = 0;
  for (const f of freqs) if (f.count > max) max = f.count;
  return (
    <ul className="vcard-bars" aria-label={ko.cleansingF7.barsLabel}>
      {shown.map((f) => (
        <li key={`${typeof f.value}:${String(f.value)}`} className={f.out_of_range ? 'is-out' : undefined}>
          <span className="vcard-bar-value">{displayCell(f.value)}</span>
          <span className="vcard-bar-track" aria-hidden="true">
            <span className="vcard-bar-fill" style={{ width: `${percent(f.count, max)}%` }} />
          </span>
          <span className="vcard-bar-count">{formatCount(f.count)}</span>
        </li>
      ))}
      {ordered.length > shown.length ? (
        <li className="muted vcard-bar-more">
          {ko.cleansingF7.moreValues(formatCount(ordered.length - shown.length))}
        </li>
      ) : null}
    </ul>
  );
}

const VariableCard = memo(function VariableCard({
  column,
  profile,
  reverse,
  selected,
  onSelect,
}: {
  column: string;
  profile: ColumnProfile | undefined;
  reverse: boolean;
  selected: boolean;
  onSelect: (column: string) => void;
}) {
  const t = ko.cleansingF7;
  const out = profile ? profile.out_of_range_count : 0;
  return (
    <li className="vcard-cell">
      <button
        type="button"
        className={['vcard', selected ? 'is-selected' : '', out > 0 ? 'has-out' : '']
          .filter(Boolean)
          .join(' ')}
        aria-pressed={selected}
        aria-label={t.cardLabel(column)}
        onClick={() => onSelect(column)}
      >
        <span className="vcard-head">
          <code className="vcard-name">{column}</code>
          {profile ? (
            <span className={`vcard-role role-${profile.role}`}>{ko.upload.roleNames[profile.role]}</span>
          ) : null}
          {reverse ? <span className="vcard-rev">{t.reverseTag}</span> : null}
        </span>
        {profile ? (
          <>
            <span className="vcard-stats">
              {t.cardN(formatCount(profile.n))}
              {' · '}
              <span className={profile.missing > 0 ? 'vcard-missing' : undefined}>
                {t.cardMissing(formatCount(profile.missing))}
              </span>
              {profile.min !== null ? (
                <>
                  {' · '}
                  <span className={out > 0 ? 'is-out' : undefined}>
                    {displayCell(profile.min)}–{displayCell(profile.max)}
                  </span>
                </>
              ) : null}
              {profile.has_text ? (
                <>
                  {' · '}
                  <span className="vcard-text">{t.cardText(formatCount(profile.text_count))}</span>
                </>
              ) : null}
            </span>
            <MiniBars profile={profile} />
          </>
        ) : (
          <span className="muted vcard-note">{ko.common.loading}</span>
        )}
      </button>
    </li>
  );
});

export function VariableGrid({
  columns,
  codebook,
  profiles,
  selected,
  onSelect,
}: {
  columns: string[];
  codebook: Codebook;
  profiles: Map<string, ColumnProfile>;
  selected: string | null;
  onSelect: (column: string) => void;
}) {
  return (
    <ul className="vgrid" aria-label={ko.cleansingF7.gridLabel}>
      {columns.map((c) => (
        <VariableCard
          key={c}
          column={c}
          profile={profiles.get(c)}
          reverse={codebook[c]?.reverse ?? false}
          selected={selected === c}
          onSelect={onSelect}
        />
      ))}
    </ul>
  );
}
