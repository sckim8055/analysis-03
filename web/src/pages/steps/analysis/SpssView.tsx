// "SPSS에서 보기": 서버가 만든 SPSS 배치(표 이름·행·열)와 논문 표 칸 ↔ 배치 칸 대응.
// 칸 글자는 서버가 SPSS 기본 소수 자리로 만든 표시 문자열(text; T-41)이고, 전체 정밀도 값은 칸의 title 로만 보인다
// (화면은 형식화하지 않음). 같은 배치를 서버가 만든 xlsx 로 내려받을 수 있다.
import { useMutation } from '@tanstack/react-query';
import { api } from '../../../api/client';
import { Button } from '../../../components/Button';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { displayCell } from '../../../lib/cells';
import { saveDownload } from '../../../lib/download';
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
                {row.cells.map((c, i) =>
                  c === null ? (
                    <td key={i} />
                  ) : (
                    <td
                      key={i}
                      data-source={c.address}
                      title={ko.analysis.spssFullValue(displayCell(c.value))}
                      className={address !== null && c.address === address ? 'is-linked' : undefined}
                    >
                      {c.text}
                    </td>
                  ),
                )}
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
  const toast = useToast();
  const xlsx = useMutation({
    mutationFn: () => api.exportSpssLayout(pid, runId),
    onSuccess: (r) => {
      saveDownload(r);
      toast.show(ko.report.downloaded(r.filename), 'ok');
    },
  });
  if (q.isLoading) return <p className="muted">{ko.common.loading}</p>;
  if (q.error) return <F4Error error={q.error} />;
  if (!q.data) return null;
  return (
    <section className="spss-view" aria-label={ko.analysis.spssShow}>
      <p className="muted">{ko.analysis.spssValuesNote}</p>
      <Button busy={xlsx.isPending} onClick={() => xlsx.mutate()}>
        {ko.analysis.spssXlsx}
      </Button>
      {xlsx.error ? <F4Error error={xlsx.error} /> : null}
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
