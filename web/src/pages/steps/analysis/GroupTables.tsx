// 비교 집단 표 (서버 배치 GET P/plan/analyses/{id}/tables?layout=side_by_side): 전체 | 집단 A | 집단 B 를
// 열 묶음으로 나란히 붙이거나, 행이 다르거나 12열을 넘으면 서버가 차례로 쌓는다. 칸 글자는 서버 문자열이고
// 칸마다 출처 주소와 실행 id 가 붙어 있다 (화면은 배치를 다시 만들지 않음).
import { useGroupTables } from '../../../api/hooks';
import type { GroupArrangement } from '../../../api/types-results';
import { ko } from '../../../i18n/ko';
import { F4Error } from './parts';

type Cell = NonNullable<GroupArrangement['rows']>[number][number];

function CellView({ c, header }: { c: Cell; header: boolean }) {
  const Tag = header ? 'th' : 'td';
  return (
    <Tag
      scope={header ? 'row' : undefined}
      data-source={c.source ?? undefined}
      data-run={c.run_id ?? undefined}
    >
      {c.text}
    </Tag>
  );
}

function SideBySide({ t }: { t: GroupArrangement }) {
  const blocks = t.blocks ?? [];
  const labels = t.label_headers ?? [];
  return (
    <table className="simple-table thesis-table" data-testid="group-side-by-side">
      <thead>
        <tr>
          {labels.map((h, i) => (
            <th key={`l${i}`} scope="col" rowSpan={2}>
              {h}
            </th>
          ))}
          {blocks.map((b, i) => (
            <th key={`b${i}`} scope="colgroup" colSpan={b.columns.length}>
              {b.label}
            </th>
          ))}
        </tr>
        <tr>
          {blocks.flatMap((b, i) =>
            b.columns.map((c, j) => (
              <th key={`c${i}-${j}`} scope="col">
                {c}
              </th>
            )),
          )}
        </tr>
      </thead>
      <tbody>
        {(t.rows ?? []).map((row, r) => (
          <tr key={r}>
            {row.map((c, i) => (
              <CellView key={i} c={c} header={i < labels.length} />
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Stacked({ t }: { t: GroupArrangement }) {
  const tables = t.tables ?? [];
  return (
    <>
      {tables.map((s, i) => (
        <figure key={i} className="result-table" data-testid="group-stacked">
          <figcaption>{ko.analysis.groupBlockTitle(s.block)}</figcaption>
          <table className="simple-table thesis-table">
            <thead>
              <tr>
                {s.columns.map((c, j) => (
                  <th key={j} scope="col">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {s.rows.map((row, r) => (
                <tr key={r}>
                  {row.map((c, j) => (
                    <CellView key={j} c={c} header={j === 0} />
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          {s.notes.map((n) => (
            <p key={n} className="muted small">
              {n}
            </p>
          ))}
        </figure>
      ))}
    </>
  );
}

export function GroupTablesView({ pid, analysisId }: { pid: string; analysisId: string }) {
  const q = useGroupTables(pid, analysisId, true);
  if (q.isLoading) return <p className="muted">{ko.common.loading}</p>;
  if (q.error) return <F4Error error={q.error} />;
  const data = q.data;
  if (!data) return null;
  return (
    <section className="group-tables" aria-label={ko.analysis.groupTablesTitle}>
      {data.missing.length > 0 ? (
        <p className="notice notice-warn">{ko.analysis.groupMissing(String(data.missing.length))}</p>
      ) : null}
      {data.tables.map((t, i) => (
        <section key={i} aria-label={t.title ?? ''}>
          <h3>{t.title}</h3>
          {t.layout === 'side_by_side' ? (
            <SideBySide t={t} />
          ) : (
            <>
              <p className="muted small">
                {ko.analysis.groupStackedReason(ko.analysis.stackReasons[t.reason ?? ''] ?? t.reason ?? '')}
              </p>
              <Stacked t={t} />
            </>
          )}
          {t.layout === 'side_by_side'
            ? (t.notes ?? []).map((n) => (
                <p key={n} className="muted small">
                  {n}
                </p>
              ))
            : null}
        </section>
      ))}
    </section>
  );
}
