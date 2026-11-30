// "SPSS에서 보기": 서버가 만든 SPSS 배치(표 이름·행·열)와 논문 표 칸 ↔ 배치 칸 대응.
// 배치 칸의 값은 결과의 전체 정밀도 값이며, 화면은 반올림하지 않고 그대로 글자로 바꾼다 (lib/cells.displayCell).
import { ko } from '../../../i18n/ko';
import { displayCell } from '../../../lib/cells';
import { useSpssLayout } from './hooks';
import { F4Error } from './parts';
import type { SpssLayout } from '../../../api/types-results';

function LayoutGrid({ layout, address }: { layout: SpssLayout; address: string | null }) {
  const depth = Math.max(1, layout.header_depth);
  return (
    <figure className="spss-layout">
      <figcaption>{ko.analysis.spssTitle(layout.title)}</figcaption>
      <div className="thesis-scroll">
        <table className="spss-grid">
          <thead>
            {Array.from({ length: depth }, (_, d) => (
              <tr key={d}>
                {layout.label_headers.map((h, i) => (
                  <th key={`l${i}`} scope="col">
                    {d === depth - 1 ? h : ''}
                  </th>
                ))}
                {layout.column_headers.map((path, i) => (
                  <th key={i} scope="col">
                    {path[d] ?? ''}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {layout.rows.map((row, r) => (
              <tr key={r}>
                {row.labels.map((l, i) => (
                  <th key={`l${i}`} scope="row">
                    {l}
                  </th>
                ))}
                {row.cells.map((c, i) => (
                  <td
                    key={i}
                    data-source={c.address}
                    className={address !== null && c.address === address ? 'is-linked' : undefined}
                  >
                    {displayCell(c.value)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </figure>
  );
}

export function SpssView({ pid, runId, address }: { pid: string; runId: string; address: string | null }) {
  const q = useSpssLayout(pid, runId, true);
  if (q.isLoading) return <p className="muted">{ko.common.loading}</p>;
  if (q.error) return <F4Error error={q.error} />;
  if (!q.data) return null;
  return (
    <section className="spss-view" aria-label={ko.analysis.spssShow}>
      <p className="muted">{ko.analysis.spssValuesNote}</p>
      {q.data.layouts.map((lay, i) => (
        <div key={i}>
          <LayoutGrid layout={lay} address={address} />
          <details className="spss-corr">
            <summary>{ko.analysis.corrTitle}</summary>
            <div className="thesis-scroll">
              <table className="simple-table">
                <thead>
                  <tr>
                    <th scope="col">{ko.analysis.corrCols.table}</th>
                    <th scope="col">{ko.analysis.corrCols.row}</th>
                    <th scope="col">{ko.analysis.corrCols.column}</th>
                    <th scope="col">{ko.analysis.corrCols.text}</th>
                    <th scope="col">{ko.analysis.corrCols.layout}</th>
                    <th scope="col">{ko.analysis.corrCols.source}</th>
                  </tr>
                </thead>
                <tbody>
                  {lay.correspondence.map((c, k) => (
                    <tr
                      key={k}
                      className={address !== null && c.source === address ? 'is-linked' : undefined}
                    >
                      <td>{c.table}</td>
                      <td>{c.row_label}</td>
                      <td>{c.column}</td>
                      <td>{c.text}</td>
                      <td>{c.layout_cell}</td>
                      <td>
                        <code>{c.source}</code>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </div>
      ))}
    </section>
  );
}
