// 서버가 만든 결과 표(GET P/runs/{rid}/tables)를 그대로 그린다: 칸 글자는 서버 문자열, 계산·반올림 없음.
// 강조·숨김은 서버가 준 셀 주소(source)로만 정한다 (요인분석 제안의 근거 셀, 작은 계수 숨김).
import type {
  Paragraph,
  RenderedTable,
  RunVerification,
  VerificationMark,
} from '../../../api/types-analysis';
import { Badge } from '../../../components/Badge';
import { ko } from '../../../i18n/ko';

function reasonsOf(m: VerificationMark | RunVerification | null | undefined): string[] {
  if (!m) return [];
  const list = 'reasons' in m && Array.isArray(m.reasons) ? m.reasons : [];
  const out = [...list, m.reason].filter((r): r is string => typeof r === 'string' && r !== '');
  return [...new Set(out)];
}

/** 검증 표시: 검증됨 / 일부 미검증 / 미검증 (+ 이유). 서버 검증 표시(verification)를 그대로 옮긴다. */
export function VerificationBadge({ mark }: { mark: VerificationMark | RunVerification | null | undefined }) {
  const status = mark?.status ?? (mark && 'level' in mark ? mark.level : undefined);
  const reasons = reasonsOf(mark);
  if (status === 'verified') {
    return (
      <span className="verification" title={mark && 'basis' in mark ? (mark.basis ?? undefined) : undefined}>
        <Badge tone="ok">{ko.measurement.verified}</Badge>
      </span>
    );
  }
  const label = status === 'partial' ? ko.measurement.partial : ko.measurement.unverified;
  return (
    <span className="verification">
      <Badge tone="warn">{label}</Badge>
      {reasons.length > 0 ? (
        <span className="muted">
          {' '}
          ({ko.measurement.reasonPrefix} {reasons.join(' / ')})
        </span>
      ) : null}
      {status === undefined ? <span className="muted"> ({ko.measurement.noMark})</span> : null}
    </span>
  );
}

export interface TableMarks {
  /** 강조할 셀 주소 (제안의 근거) */
  evidence?: ReadonlySet<string>;
  /** 숨길 셀 주소 (작은 계수 숨김 기준; 서버 판정) */
  hidden?: ReadonlySet<string>;
  /** 행 이름(첫 칸 글자) → 행 강조 이유 */
  flaggedRows?: ReadonlyMap<string, string>;
}

export function ResultTable({ table, marks = {} }: { table: RenderedTable; marks?: TableMarks }) {
  return (
    <figure className="result-table">
      <figcaption>
        <strong>{table.title}</strong> <VerificationBadge mark={table.verification} />
      </figcaption>
      <div className="scroll-x">
        <table className="simple-table thesis-table">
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
            {table.rows.map((row, ri) => {
              const label = row[0]?.text ?? '';
              const flag = marks.flaggedRows?.get(label);
              return (
                <tr key={ri} className={flag ? 'is-flagged' : undefined} title={flag}>
                  {row.map((cell, ci) => {
                    const src = cell.source;
                    const hidden = src !== null && marks.hidden?.has(src) === true;
                    const evidence = src !== null && marks.evidence?.has(src) === true;
                    const cls = [evidence ? 'is-evidence' : '', hidden ? 'is-hidden-cell' : '']
                      .filter(Boolean)
                      .join(' ');
                    const Tag = ci === 0 ? 'th' : 'td';
                    return (
                      <Tag
                        key={ci}
                        scope={ci === 0 ? 'row' : undefined}
                        className={cls || undefined}
                        data-source={src ?? undefined}
                      >
                        {hidden ? (
                          <span className="visually-hidden">{ko.measurement.hiddenCell}</span>
                        ) : (
                          cell.text
                        )}
                        {evidence ? (
                          <span className="visually-hidden"> {ko.measurement.evidenceCell}</span>
                        ) : null}
                        {flag && ci === 0 ? <span className="visually-hidden"> ({flag})</span> : null}
                        {cell.verification ? (
                          <span className="cell-mark" title={reasonsOf(cell.verification).join(' / ')}>
                            {ko.measurement.cellMark}
                            <span className="visually-hidden">
                              {ko.measurement.cellUnverified(reasonsOf(cell.verification).join(' / '))}
                            </span>
                          </span>
                        ) : null}
                      </Tag>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {table.notes.length > 0 ? (
        <ul className="table-notes">
          {table.notes.map((n, i) => (
            <li key={i}>{n}</li>
          ))}
        </ul>
      ) : null}
    </figure>
  );
}

/** 해석 문단 (서버 문장 그대로; italic 범위는 기울임). */
export function ParagraphText({ p }: { p: Paragraph }) {
  const parts: { text: string; italic: boolean }[] = [];
  let at = 0;
  const ranges = [...(p.italic ?? [])].sort((a, b) => a[0] - b[0]);
  for (const [s, e] of ranges) {
    if (s < at) continue;
    if (s > at) parts.push({ text: p.text.slice(at, s), italic: false });
    parts.push({ text: p.text.slice(s, e), italic: true });
    at = e;
  }
  if (at < p.text.length) parts.push({ text: p.text.slice(at), italic: false });
  return (
    <p className="result-paragraph">
      {parts.map((x, i) => (x.italic ? <em key={i}>{x.text}</em> : <span key={i}>{x.text}</span>))}
    </p>
  );
}
