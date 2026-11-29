import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { fx } from '../test/fixtures';
import { slice } from '../test/server';
import { DataTable } from './DataTable';

const ALL = fx.rowsCleansing.body; // 320행, 3행 xa1=9 (척도 밖), 5행 gender 결측

function setup(extra: Partial<Parameters<typeof DataTable>[0]> = {}) {
  const loadPage = vi.fn(async (offset: number, limit: number) => slice(ALL, offset, limit));
  render(
    <DataTable
      caption="자료"
      resetKey="s1"
      loadPage={loadPage}
      pageSize={50}
      height={320}
      rowHeight={32}
      {...extra}
    />,
  );
  return { loadPage };
}

describe('DataTable', () => {
  it('첫 쪽만 불러오고 보이는 행만 그린다, 머리글은 열 이름', async () => {
    const { loadPage } = setup();
    await screen.findByText('행 320개');
    expect(loadPage).toHaveBeenCalledWith(0, 50);
    expect(loadPage).toHaveBeenCalledTimes(1);
    const region = screen.getByRole('region', { name: '자료' });
    expect(region.getAttribute('tabindex')).toBe('0');
    const headers = [...region.querySelectorAll('thead th')].map((th) => th.textContent);
    expect(headers.slice(0, 3)).toEqual(['행 번호', 'id', 'xa1']);
    const rendered = region.querySelectorAll('tbody tr[aria-rowindex]');
    expect(rendered.length).toBeLessThan(40);
    expect(region.querySelector('table')?.getAttribute('aria-rowcount')).toBe('321');
  });

  it('스크롤하면 필요한 쪽을 더 불러온다', async () => {
    const { loadPage } = setup();
    await screen.findByText('행 320개');
    const region = screen.getByRole('region', { name: '자료' });
    fireEvent.scroll(region, { target: { scrollTop: 32 * 200 } });
    await waitFor(() => expect(loadPage).toHaveBeenCalledWith(200, 50));
    await screen.findByRole('row', { name: /^201 / });
    expect(loadPage.mock.calls.map((c) => c[0])).not.toContain(300);
  });

  it('셀 강조와 행 고르기', async () => {
    const onSelectRow = vi.fn();
    setup({
      onSelectRow,
      cellClass: (row, column) => (row.row_id === 3 && column === 'xa1' ? 'is-out' : undefined),
    });
    const button = await screen.findByRole('button', { name: '3행 선택' });
    fireEvent.click(button);
    expect(onSelectRow).toHaveBeenCalledWith(expect.objectContaining({ row_id: 3 }));
    const row3 = button.closest('tr')!;
    const out = row3.querySelector('td.is-out');
    expect(out?.textContent).toBe('9');
    const row5 = screen.getByRole('button', { name: '5행 선택' }).closest('tr')!;
    expect(row5.textContent).toContain('(결측)');
  });

  it('불러오기 오류를 보여 준다', async () => {
    const loadPage = vi.fn(async () => {
      throw new Error('x');
    });
    render(<DataTable caption="자료" resetKey="s" loadPage={loadPage} />);
    expect((await screen.findByRole('alert')).textContent).toContain('x');
  });
});
