import { useCallback, useEffect, useRef, useState, type UIEvent } from 'react';
import { ApiError } from '../api/client';
import type { Cell, RowRecord, RowsPage } from '../api/types';
import { ko } from '../i18n/ko';
import { displayCell } from '../lib/cells';
import { formatCount } from '../lib/counts';

export interface DataTableProps {
  caption: string;
  /** 한 쪽 불러오기 (GET …/rows 의 offset·limit) */
  loadPage: (offset: number, limit: number, signal?: AbortSignal) => Promise<RowsPage>;
  /** 바뀌면 불러온 쪽을 모두 버린다 (예: 스냅숏 id) */
  resetKey: string;
  pageSize?: number;
  rowHeight?: number;
  /** 보이는 영역 높이(px) */
  height?: number;
  overscan?: number;
  cellClass?: (row: RowRecord, column: string, value: Cell) => string | undefined;
  onSelectRow?: (row: RowRecord) => void;
}

/**
 * 가상화한 자료 표: 보이는 행(+여유분)만 그리고, 필요한 쪽만 서버에서 불러온다.
 * 머리글은 스크롤해도 위에 붙어 있다. 셀은 서버 값을 글자로만 그린다.
 */
export function DataTable({
  caption,
  loadPage,
  resetKey,
  pageSize = 100,
  rowHeight = 32,
  height = 360,
  overscan = 8,
  cellClass,
  onSelectRow,
}: DataTableProps) {
  const [total, setTotal] = useState<number | null>(null);
  const [columns, setColumns] = useState<string[]>([]);
  const [pages, setPages] = useState<Map<number, RowRecord[]>>(new Map());
  const [error, setError] = useState<string | null>(null);
  const [scrollTop, setScrollTop] = useState(0);
  const inflight = useRef<Set<number>>(new Set());
  const generation = useRef(0);

  useEffect(() => {
    generation.current += 1;
    inflight.current = new Set();
    setPages(new Map());
    setTotal(null);
    setColumns([]);
    setError(null);
  }, [resetKey]);

  const count = total ?? 0;
  const first = Math.max(0, Math.floor(scrollTop / rowHeight) - overscan);
  const visible = Math.ceil(height / rowHeight) + overscan * 2;
  const last = total === null ? pageSize - 1 : Math.min(count - 1, first + visible);

  const fetchPage = useCallback(
    (index: number) => {
      if (inflight.current.has(index)) return;
      inflight.current.add(index);
      const gen = generation.current;
      loadPage(index * pageSize, pageSize)
        .then((page) => {
          if (gen !== generation.current) return;
          setTotal(page.total);
          setColumns(page.columns);
          setPages((prev) => new Map(prev).set(index, page.rows));
        })
        .catch((err: unknown) => {
          if (gen !== generation.current) return;
          inflight.current.delete(index);
          setError(err instanceof ApiError ? err.userMessage : String(err));
        });
    },
    [loadPage, pageSize],
  );

  useEffect(() => {
    if (last < first) return;
    const from = Math.floor(first / pageSize);
    const to = Math.floor(last / pageSize);
    for (let i = from; i <= to; i += 1) {
      if (!pages.has(i)) fetchPage(i);
    }
  }, [first, last, pageSize, pages, fetchPage, resetKey]);

  const rows: { index: number; row: RowRecord | undefined }[] = [];
  if (total !== null) {
    for (let i = first; i <= last; i += 1) {
      rows.push({ index: i, row: pages.get(Math.floor(i / pageSize))?.[i % pageSize] });
    }
  }
  const topPad = first * rowHeight;
  const bottomPad = Math.max(0, (count - 1 - last) * rowHeight);
  const span = columns.length + 1;

  return (
    <div className="datatable-wrap">
      <div className="datatable-meta">
        {total === null ? ko.table.loadingRows : ko.table.rowsLabel(formatCount(total))}
      </div>
      {error !== null ? (
        <div className="field-error" role="alert">
          {error}
        </div>
      ) : null}
      <div
        className="datatable"
        style={{ height }}
        tabIndex={0}
        role="region"
        aria-label={caption}
        onScroll={(e: UIEvent<HTMLDivElement>) => setScrollTop(e.currentTarget.scrollTop)}
      >
        <table aria-rowcount={total === null ? undefined : total + 1}>
          <caption className="visually-hidden">{caption}</caption>
          <thead>
            <tr aria-rowindex={1}>
              <th scope="col">{ko.common.rowId}</th>
              {columns.map((c) => (
                <th key={c} scope="col">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {topPad > 0 ? (
              <tr aria-hidden="true" className="datatable-spacer">
                <td colSpan={span} style={{ height: topPad }} />
              </tr>
            ) : null}
            {rows.map(({ index, row }) => (
              <tr
                key={index}
                aria-rowindex={index + 2}
                className={row?.excluded ? 'is-excluded' : undefined}
                style={{ height: rowHeight }}
              >
                {row === undefined ? (
                  <td colSpan={span} className="datatable-loading">
                    {ko.common.loading}
                  </td>
                ) : (
                  <>
                    <th scope="row">
                      {onSelectRow ? (
                        <button
                          type="button"
                          className="linklike"
                          onClick={() => onSelectRow(row)}
                          aria-label={ko.table.selectRow(String(row.row_id))}
                        >
                          {row.row_id}
                        </button>
                      ) : (
                        row.row_id
                      )}
                      {row.excluded !== null ? (
                        <span className="datatable-excluded" title={row.excluded}>
                          {ko.table.excluded}
                        </span>
                      ) : null}
                    </th>
                    {columns.map((c, ci) => {
                      const v = row.values[ci] ?? null;
                      return (
                        <td key={c} className={cellClass?.(row, c, v)}>
                          {displayCell(v)}
                        </td>
                      );
                    })}
                  </>
                )}
              </tr>
            ))}
            {bottomPad > 0 ? (
              <tr aria-hidden="true" className="datatable-spacer">
                <td colSpan={span} style={{ height: bottomPad }} />
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </div>
  );
}
