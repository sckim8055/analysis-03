// 8·9단계 공통 조각: 오류 알림, 검증 표시, 논문 표(삼선표), 해석 문단.
// 표·문장의 수는 서버 문자열을 글자 그대로 그린다 (계산·반올림·형식화 없음).
import { useId, useState, type ReactNode } from 'react';
import { ApiError } from '../../../api/client';
import { Badge, type BadgeTone } from '../../../components/Badge';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { ko } from '../../../i18n/ko';
import { cellKey, segmentParagraph, segmentText } from './logic';
import type { Paragraph, RenderedTable, VerificationMark } from '../../../api/types-results';

/** 오류 알림: 8·9단계 오류 코드는 이 단계의 문구로, 나머지는 공통 알림으로. */
export function F4Error({ error }: { error: unknown }) {
  if (error instanceof ApiError && ko.analysis.errors[error.code]) {
    return (
      <div className="notice notice-danger" role="alert">
        <div>{ko.analysis.errors[error.code]}</div>
        <div className="notice-meta">
          <span>
            {ko.errorUi.codeLabel}: <code>{error.code}</code>
          </span>
          {error.serverMessage ? (
            <span>
              {ko.errorUi.serverSaid}: {error.serverMessage}
            </span>
          ) : null}
        </div>
      </div>
    );
  }
  return <ErrorNotice error={error} />;
}

/** 오류를 알림 한 줄 문구로 (토스트용). */
export function f4ErrorText(error: unknown): string {
  if (error instanceof ApiError) return ko.analysis.errors[error.code] ?? error.userMessage;
  return ko.errorUi.unknown('client_error');
}

function vTone(status: string): BadgeTone {
  if (status === 'verified') return 'ok';
  if (status === 'partial') return 'warn';
  return 'danger';
}

function vReasons(mark: VerificationMark): string[] {
  const out: string[] = [];
  if (mark.reason) out.push(mark.reason);
  for (const r of mark.reasons ?? []) if (r && !out.includes(r)) out.push(r);
  return out;
}

/** 검증 표시 + 사유(누르면 펼침, 마우스를 올리면 title). */
export function VerificationBadge({
  mark,
  scope,
}: {
  mark: VerificationMark | null | undefined;
  scope: string;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  if (!mark) return null;
  const label = ko.analysis.vstatus[mark.status] ?? mark.status;
  const reasons = vReasons(mark);
  const detail = [
    ...reasons,
    ...(mark.basis ? [`${ko.analysis.vBasis}: ${mark.basis}`] : []),
    ...(mark.n_unverified_cells !== undefined && mark.n_cells !== undefined
      ? [ko.analysis.vCells(String(mark.n_unverified_cells), String(mark.n_cells))]
      : []),
  ];
  const tip = detail.join(' / ') || ko.analysis.vNoReason;
  return (
    <span className="vbadge" data-testid={`vbadge-${scope}`}>
      <button
        type="button"
        className="vbadge-button"
        title={tip}
        aria-expanded={open}
        aria-controls={id}
        aria-label={`${scope} ${label}: ${ko.analysis.vReasonToggle(label)}`}
        onClick={() => setOpen((x) => !x)}
      >
        <Badge tone={vTone(mark.status)}>
          {scope} · {label}
        </Badge>
      </button>
      {open ? (
        <span id={id} className="vbadge-reason" role="note">
          {tip}
        </span>
      ) : null}
    </span>
  );
}

/** 늘 보이는 검증 표시 범례. */
export function VerificationLegend() {
  return (
    <aside className="vlegend" aria-label={ko.analysis.legendTitle}>
      <strong>{ko.analysis.legendTitle}</strong>
      <ul>
        {(['verified', 'partial', 'unverified'] as const).map((s) => (
          <li key={s}>
            <Badge tone={vTone(s)}>{ko.analysis.vstatus[s]}</Badge> <span>{ko.analysis.legend[s]}</span>
          </li>
        ))}
      </ul>
    </aside>
  );
}

export interface LinkState {
  /** 지금 강조한 근거 셀 주소 */
  address: string | null;
  setAddress: (a: string | null) => void;
  /** 문장에 근거로 나오는 셀 주소 (표 칸을 누를 수 있게 하는 데 씀) */
  linkable: ReadonlySet<string>;
  /** 표에 실제로 있는 셀 주소 (문장의 수를 누를 수 있게 하는 데 씀) */
  targets: ReadonlySet<string>;
}

export interface ThesisTableProps {
  table: RenderedTable;
  index: number;
  link?: LinkState;
  changed?: ReadonlySet<string>;
  footer?: ReactNode;
}

/** 논문 표 (삼선표: 위·제목 아래·맨 아래 굵은 선). 표 번호·제목은 표 위, 주석은 표 아래. */
export function ThesisTable({ table, index, link, changed }: ThesisTableProps) {
  return (
    <figure className="thesis-table" data-testid="thesis-table">
      <figcaption className="thesis-caption">
        <span className="thesis-title">{table.title}</span>{' '}
        <VerificationBadge mark={table.verification} scope={ko.analysis.tableBadge} />
      </figcaption>
      <div className="thesis-scroll">
        <table className="three-line">
          <thead>
            <tr>
              {table.columns.map((c, i) => (
                <th key={i} scope="col">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row, r) => (
              <tr key={r}>
                {row.map((c, ci) => {
                  const key = cellKey(index, table.title, r, ci, c.source);
                  const isChanged = changed?.has(key) ?? false;
                  const isLinked = link !== undefined && c.source !== null && link.address === c.source;
                  const canLink = link !== undefined && c.source !== null && link.linkable.has(c.source);
                  const cls = [isChanged ? 'is-changed' : '', isLinked ? 'is-linked' : '']
                    .filter(Boolean)
                    .join(' ');
                  const unverified =
                    c.verification && c.verification.status !== 'verified' ? c.verification : null;
                  return (
                    <td key={ci} className={cls || undefined} data-source={c.source ?? undefined}>
                      {canLink ? (
                        <button
                          type="button"
                          className="cell-link"
                          aria-pressed={isLinked}
                          aria-label={ko.analysis.cellLink(c.text)}
                          onClick={() => link.setAddress(isLinked ? null : c.source)}
                        >
                          {c.text}
                        </button>
                      ) : (
                        c.text
                      )}
                      {unverified ? (
                        <span
                          className="cell-vmark"
                          title={vReasons(unverified).join(' / ')}
                          aria-label={ko.analysis.cellMarkLabel(vReasons(unverified).join(' / '))}
                        >
                          {ko.analysis.cellMark}
                        </span>
                      ) : null}
                      {isChanged ? <span className="visually-hidden">{ko.analysis.changedMark}</span> : null}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {table.notes.length > 0 ? (
        <div className="thesis-notes">
          {table.notes.map((n, i) => (
            <p key={i}>{n}</p>
          ))}
        </div>
      ) : null}
    </figure>
  );
}

/** 해석 문단: 기울임 범위 적용, 근거 수는 누르면 표의 칸을 강조한다. */
export function Paragraphs({ paragraphs, link }: { paragraphs: readonly Paragraph[]; link?: LinkState }) {
  return (
    <div className="interpretation">
      {paragraphs.map((p, i) => (
        <p key={i} className="interp-paragraph">
          {segmentParagraph(p).map((s, k) => {
            const body = s.parts.map((r, j) =>
              r.italic ? <em key={j}>{r.text}</em> : <span key={j}>{r.text}</span>,
            );
            if (s.address === null || link === undefined || !link.targets.has(s.address))
              return <span key={k}>{body}</span>;
            const active = link.address === s.address;
            return (
              <button
                key={k}
                type="button"
                className={active ? 'num-link is-linked' : 'num-link'}
                aria-pressed={active}
                aria-label={ko.analysis.evidenceLink(segmentText(s))}
                data-address={s.address}
                onClick={() => link.setAddress(active ? null : s.address)}
              >
                {body}
              </button>
            );
          })}
        </p>
      ))}
    </div>
  );
}
