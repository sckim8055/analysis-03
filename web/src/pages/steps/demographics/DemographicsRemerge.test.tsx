// F8: 3단계 범주 병합 다시 정의 — 실제 서버에서 기록한 F8 세트(f8_*.json)로.
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ko } from '../../../i18n/ko';
import { f8, f8Calls, f8State, IDS8, impactOf, PROJECT8, setF8Stage } from '../../../test/handlers-f8';
import { renderApp } from '../../../test/render';

const card = (column: string) => screen.findByRole('article', { name: column });

async function currentMerge(region: HTMLElement) {
  const table = await within(region).findByTestId('current-merge');
  return [...table.querySelectorAll('tbody tr')].map((tr) =>
    [...tr.querySelectorAll('td')].slice(0, 3).map((td) => td.textContent),
  );
}

describe('F8 3단계 범주 병합 다시 정의', () => {
  it('병합 열이 있으면 지금 병합(원래 범주 → 병합 범주, 라벨, 서버 빈도)과 "병합 후" 열을 보여 주고, 만든 열 카드에서는 고르지 않는다', async () => {
    renderApp(`/projects/${PROJECT8.id}/demographics`);
    const region = await card('region');
    // 서버 categories: region_r 의 코드 5 빈도 (region 3·4 의 합을 화면이 세지 않음)
    const cats = f8('categories_merged').body as {
      variables: { column: string; categories: { value: number; count: number }[] }[];
    };
    const n5 = cats.variables
      .find((v) => v.column === 'region_r')!
      .categories.find((c) => c.value === 5)!.count;
    expect(await currentMerge(region)).toEqual([['5 권역3·4', '3 권역3, 4 권역4', String(n5)]]);
    expect(within(region).getByTestId('after-3').textContent).toBe('5 권역3·4');
    expect(within(region).getByTestId('after-4').textContent).toBe('5 권역3·4');
    expect(within(region).getByTestId('after-1').textContent).toBe(ko.remerge.unmerged);
    expect(within(region).getByText(ko.remerge.idle('region_r'))).toBeTruthy();
    // 고르는 칸은 원래 열 카드에만 (켜져 있음)
    expect(within(region).getByLabelText('범주 1 병합 대상')).toHaveProperty('disabled', false);
    const regionR = await card('region_r');
    expect(within(regionR).queryByLabelText('범주 5 병합 대상')).toBeNull();
    expect(within(regionR).getByTestId('demo-derived').textContent).toContain(
      ko.remerge.derivedHint('region'),
    );
  });

  it('다시 정의: 범주 체크 → 새 범주 이름 → 병합 → 서버 영향 목록 확인 → 바꾸기 (열은 하나, 정의만 바뀜) → 재실행 필요', async () => {
    renderApp(`/projects/${PROJECT8.id}/demographics`);
    const region = await card('region');
    fireEvent.click(within(region).getByLabelText('범주 1 병합 대상'));
    fireEvent.click(within(region).getByLabelText('범주 2 병합 대상'));
    expect(within(region).getByText(ko.remerge.hint('2', 'region_r'))).toBeTruthy();
    fireEvent.change(within(region).getByLabelText('새 범주 이름'), { target: { value: '권역1·2' } });
    fireEvent.click(within(region).getByRole('button', { name: '병합' }));
    // 바꾸기 전에 서버에 영향을 묻는다 (화면이 만든 전체 정의 = 기록한 요청)
    const dialog = await screen.findByRole('dialog', { name: ko.remerge.dialogTitle });
    expect(f8Calls.impact).toEqual([{ sid: IDS8.merged, body: f8('impact_redefine').request }]);
    expect(f8Calls.changes).toHaveLength(0);
    const impact = impactOf('impact_redefine');
    const steps = within(dialog).getByTestId('impact-steps');
    expect([...steps.querySelectorAll('li')].map((li) => li.textContent!.trim())).toEqual(
      impact.stale_steps.map((s) => ko.remerge.stepLine(String(s.step), s.name)),
    );
    const cols = within(dialog).getByTestId('impact-columns').textContent!;
    expect(cols).toContain(ko.remerge.codesRemoved('1, 2'));
    expect(cols).toContain(ko.remerge.codesAdded('6'));
    const usages = [...within(dialog).getByTestId('impact-usages').querySelectorAll('li')].map(
      (li) => li.textContent,
    );
    expect(usages[0]).toBe(
      `${ko.remerge.usage.mapping_column!('region_r', 'W', '1')} — ${ko.remerge.usageCodes('1, 2')} · ${ko.remerge.referenceRemoved}`,
    );
    expect(usages).toContain(ko.remerge.usage.model_node!('region_r', 'W', '1')); // 서버 role
    expect(usages).toContain(
      `${ko.remerge.usage.comparison_group!('region_r', '', '1')} — ${ko.remerge.usageCodes('1, 2')}`,
    );
    const runIds = impact.usages.filter((u) => u.kind === 'run').map((u) => u.ref!);
    expect(runIds).toContain('A001');
    expect(usages).toContain(ko.remerge.runsUsing('region_r', String(runIds.length), runIds.join(', ')));
    // 키보드: 대화상자 안으로 포커스가 들어가고 "바꾸기" 로 적용
    expect(dialog.contains(document.activeElement)).toBe(true);
    fireEvent.click(within(dialog).getByRole('button', { name: ko.remerge.apply }));
    await screen.findByText(ko.remerge.remerged('region_r'));
    expect(f8Calls.changes).toEqual([{ sid: IDS8.merged, body: f8('changes_redefined').request }]);
    expect(f8State.stage).toBe('redefined');
    // 새 정의: 묶음 둘 (서버 snapshot.derived_definitions + 범주 빈도), 열은 하나
    await waitFor(async () =>
      expect((await currentMerge(await card('region'))).map((r) => r[0])).toEqual(['5 권역3·4', '6 권역1·2']),
    );
    expect(screen.getAllByRole('article', { name: /^region_r/ })).toHaveLength(1);
    expect(screen.queryByRole('dialog')).toBeNull();
    // 서버 작업 상태: 3단계부터 재실행 필요 (단계 표시)
    expect((await screen.findAllByText('재실행 필요')).length).toBeGreaterThan(0);
  });

  it('확인 대화상자에서 취소(또는 Esc)하면 아무것도 바꾸지 않는다', async () => {
    renderApp(`/projects/${PROJECT8.id}/demographics`);
    const region = await card('region');
    fireEvent.click(within(region).getByLabelText('범주 1 병합 대상'));
    fireEvent.click(within(region).getByLabelText('범주 2 병합 대상'));
    fireEvent.change(within(region).getByLabelText('새 범주 이름'), { target: { value: '권역1·2' } });
    fireEvent.click(within(region).getByRole('button', { name: '병합' }));
    let dialog = await screen.findByRole('dialog');
    fireEvent.keyDown(dialog, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    fireEvent.click(within(region).getByRole('button', { name: '병합' }));
    dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: ko.common.cancel }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(f8Calls.impact).toHaveLength(2);
    expect(f8Calls.changes).toHaveLength(0);
    expect(f8State.stage).toBe('used');
  });

  it('병합 풀기: 영향 확인 뒤 region_r 열이 없어지고 병합하지 않은 상태로 (다시 처음 병합 가능)', async () => {
    setF8Stage('redefined');
    renderApp(`/projects/${PROJECT8.id}/demographics`);
    const region = await card('region');
    await within(region).findByTestId('current-merge');
    fireEvent.click(within(region).getByRole('button', { name: ko.remerge.drop }));
    const dialog = await screen.findByRole('dialog');
    expect(f8Calls.impact).toEqual([{ sid: IDS8.redefined, body: f8('impact_drop').request }]);
    expect(within(dialog).getByTestId('impact-columns').textContent).toContain(
      ko.remerge.columnChange.removed!,
    );
    fireEvent.click(within(dialog).getByRole('button', { name: ko.remerge.apply }));
    await screen.findByText(ko.remerge.dropped('region_r'));
    expect(f8Calls.changes).toEqual([{ sid: IDS8.redefined, body: f8('changes_dropped').request }]);
    await waitFor(() => expect(screen.queryByRole('article', { name: 'region_r' })).toBeNull());
    const after = await card('region');
    expect(within(after).queryByTestId('current-merge')).toBeNull();
    expect(within(after).getByText(ko.demographics.mergeIdle)).toBeTruthy();
    expect(within(after).getByLabelText('범주 3 병합 대상')).toHaveProperty('disabled', false);
  });

  it('묶음 하나 풀기 단추는 키보드로 닿는 단추이고 병합 코드를 이름에 담는다', async () => {
    setF8Stage('redefined');
    renderApp(`/projects/${PROJECT8.id}/demographics`);
    const region = await card('region');
    await within(region).findByTestId('current-merge');
    const b5 = within(region).getByRole('button', { name: ko.remerge.ungroupOf('5') });
    const b6 = within(region).getByRole('button', { name: ko.remerge.ungroupOf('6') });
    expect(b5.tagName).toBe('BUTTON');
    expect(b6.getAttribute('type')).toBe('button');
    b5.focus();
    expect(document.activeElement).toBe(b5);
  });

  it('2단계 변경 기록: "region_r 다시 정의 (2번째)" — 되돌리면 첫 정의로 (원자료에 다시 정의를 뺀 목록)', async () => {
    setF8Stage('redefined');
    renderApp(`/projects/${PROJECT8.id}/cleansing`);
    const history = (await screen.findByRole('heading', { name: ko.cleansing.historyTitle })).closest(
      'section',
    )!;
    const item = await within(history).findByText(ko.remerge.opTitle.redefine('region_r', '2'));
    const li = item.closest('li')!;
    fireEvent.click(within(li).getByRole('button', { name: /되돌리기/ }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(ko.remerge.opTitle.redefine('region_r', '2'))).toBeTruthy();
    fireEvent.click(within(dialog).getByRole('button', { name: ko.cleansing.historyUndo }));
    await screen.findByText(ko.cleansing.undoDone);
    expect(f8Calls.changes).toEqual([{ sid: IDS8.base, body: f8('changes_undone').request }]);
    expect(f8State.stage).toBe('undone');
  });
});
