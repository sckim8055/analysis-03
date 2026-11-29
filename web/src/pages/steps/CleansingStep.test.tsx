import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { http } from 'msw';
import { describe, expect, it } from 'vitest';
import type { ChangeRequest } from '../../api/types';
import { loadWorkspace } from '../../lib/workspace';
import { fx, IDS, PROJECT } from '../../test/fixtures';
import { renderApp, seedWorkspace } from '../../test/render';
import { API, reply, server } from '../../test/server';

const cleansing = fx.changesCleansing.body;

function seedCleansing() {
  seedWorkspace(PROJECT.id, {
    headSnapshotId: IDS.cleansing,
    checks: { snapshotId: IDS.cleansing, issues: cleansing.issues, small_groups: cleansing.small_groups },
  });
}

function captureChanges(next = fx.changesFixed) {
  const calls: { sid: string; body: ChangeRequest }[] = [];
  server.use(
    http.post(`${API}/projects/:pid/snapshots/:sid/changes`, async ({ request, params }) => {
      calls.push({ sid: String(params.sid), body: (await request.json()) as ChangeRequest });
      return reply(next);
    }),
  );
  return calls;
}

describe('2단계 클린징', () => {
  it('서버 점검 결과를 종류별로 보여 준다', async () => {
    seedCleansing();
    renderApp(`/projects/${PROJECT.id}/cleansing`);
    const out = await screen.findByRole('region', { name: /척도 범위 밖 값/ });
    expect(within(out).getByText('1건')).toBeTruthy();
    expect(out.textContent).toContain('xa1');
    const missing = screen.getByRole('region', { name: /^결측/ });
    expect(missing.textContent).toContain('gender');
    const reverse = screen.getByRole('region', { name: /역코딩 후보/ });
    // r 은 서버 값 그대로 (반올림 없음)
    const r = cleansing.issues.reverse_candidates[0]!;
    expect(reverse.textContent).toContain(String(r.r));
    expect(within(screen.getByRole('region', { name: /straight-lining/ })).getByText('없음')).toBeTruthy();
  });

  it('점검 결과가 이 브라우저에 없으면 그렇다고 알린다 (브라우저에서 탐지하지 않음)', async () => {
    seedWorkspace(PROJECT.id, { headSnapshotId: IDS.cleansing });
    renderApp(`/projects/${PROJECT.id}/cleansing`);
    expect(await screen.findByText(/점검 결과가 이 브라우저에 없습니다/)).toBeTruthy();
  });

  it('프로파일 카드: 빈도·결측·최소·최대, 척도 밖 값은 빨간색', async () => {
    seedCleansing();
    renderApp(`/projects/${PROJECT.id}/cleansing`);
    const select = await screen.findByLabelText('변수 고르기');
    await waitFor(() => expect((select as HTMLSelectElement).options.length).toBe(32));
    fireEvent.change(select, { target: { value: 'xa1' } });
    const card = screen.getByRole('article', { name: 'xa1' });
    const row9 = within(card)
      .getAllByRole('row')
      .find((tr) => tr.firstElementChild?.textContent?.startsWith('9'));
    expect(row9?.className).toBe('is-out');
    expect(row9?.lastElementChild?.textContent).toBe('1');
    expect(card.textContent).toContain('제외되지 않은 행 320개 기준');
    fireEvent.change(select, { target: { value: 'gender' } });
    const g = screen.getByRole('article', { name: 'gender' });
    const facts = g.querySelector('dl')!.textContent!;
    expect(facts).toContain('결측1');
  });

  it('값 수정: 점검 목록에서 칸을 고르면 현재 값이 채워지고 set_value 로 보낸다', async () => {
    seedCleansing();
    const calls = captureChanges();
    renderApp(`/projects/${PROJECT.id}/cleansing`);
    const out = await screen.findByRole('region', { name: /척도 범위 밖 값/ });
    fireEvent.click(within(out).getByRole('button', { name: '이 칸 고치기' }));
    const form = document.getElementById('edit-value-form')!;
    await waitFor(() => expect(within(form).getByTestId('edit-current').textContent).toBe('9'));
    fireEvent.change(within(form).getByLabelText('새 값'), { target: { value: 'x' } });
    fireEvent.click(within(form).getByRole('button', { name: '값 바꾸기' }));
    expect(await within(form).findByText(/값을 확인하세요/)).toBeTruthy();
    fireEvent.change(within(form).getByLabelText('새 값'), { target: { value: '3' } });
    fireEvent.click(within(form).getByRole('button', { name: '값 바꾸기' }));
    await screen.findByText('변경을 저장했습니다 (새 스냅숏).');
    expect(calls).toHaveLength(1);
    expect(calls[0]!.sid).toBe(IDS.cleansing);
    expect(calls[0]!.body.operations).toEqual([
      { op: 'set_value', params: { row_id: 3, column: 'xa1', old: 9, new: 3 }, reason: '' },
    ]);
    expect(loadWorkspace(PROJECT.id).headSnapshotId).toBe(IDS.fixed);
  });

  it('주소의 row·column 으로 수정 양식을 채운다 (확정 거부 목록의 링크), 결측 지정', async () => {
    seedCleansing();
    const calls = captureChanges();
    renderApp(`/projects/${PROJECT.id}/cleansing?row=5&column=gender`);
    const form = (await screen.findByRole('heading', { name: '값 수정 / 결측값 입력' })).closest('form')!;
    await waitFor(() => expect(within(form).getByTestId('edit-current').textContent).toBe('(결측)'));
    expect((within(form).getByLabelText('행 번호') as HTMLInputElement).value).toBe('5');
    fireEvent.change(within(form).getByLabelText('새 값'), { target: { value: '2' } });
    fireEvent.click(within(form).getByRole('button', { name: '값 바꾸기' }));
    await screen.findByText('변경을 저장했습니다 (새 스냅숏).');
    expect(calls[0]!.body.operations[0]!.params).toEqual({ row_id: 5, column: 'gender', old: null, new: 2 });
  });

  it('일괄 치환과 결측값 입력', async () => {
    seedCleansing();
    const calls = captureChanges();
    renderApp(`/projects/${PROJECT.id}/cleansing`);
    const form = (await screen.findByRole('heading', { name: '일괄 치환' })).closest('form')!;
    await waitFor(() => expect(within(form).getAllByRole('option').length).toBeGreaterThan(1));
    fireEvent.change(within(form).getByLabelText('열'), { target: { value: 'xa1' } });
    fireEvent.change(within(form).getByLabelText('원래 값 1'), { target: { value: '9' } });
    fireEvent.click(within(form).getByLabelText('결측으로'));
    fireEvent.click(within(form).getByRole('button', { name: '쌍 추가' }));
    fireEvent.change(within(form).getByLabelText('원래 값 2'), { target: { value: '8' } });
    fireEvent.change(within(form).getByLabelText('새 값 2'), { target: { value: '7' } });
    fireEvent.click(within(form).getByRole('button', { name: '일괄 치환' }));
    await screen.findByText('변경을 저장했습니다 (새 스냅숏).');
    expect(calls[0]!.body.operations).toEqual([
      {
        op: 'replace_values',
        params: {
          column: 'xa1',
          mapping: [
            [9, null],
            [8, 7],
          ],
        },
        reason: '',
      },
    ]);
  });

  it('행 제외는 사유가 있어야 하고, 사유와 함께 exclude_row 로 보낸다', async () => {
    seedCleansing();
    const calls = captureChanges();
    renderApp(`/projects/${PROJECT.id}/cleansing`);
    const form = (await screen.findByRole('heading', { name: '행 제외 / 복원' })).closest('form')!;
    fireEvent.change(within(form).getByLabelText('행 번호 (쉼표로 구분)'), { target: { value: '3, 7' } });
    const submit = within(form).getByRole('button', { name: '행 제외' });
    expect(submit).toHaveProperty('disabled', true);
    fireEvent.change(within(form).getByLabelText('제외 사유 (필수)'), { target: { value: '불성실 응답' } });
    fireEvent.click(submit);
    await screen.findByText('변경을 저장했습니다 (새 스냅숏).');
    expect(calls[0]!.body.operations).toEqual([
      { op: 'exclude_row', params: { row_id: 3 }, reason: '불성실 응답' },
      { op: 'exclude_row', params: { row_id: 7 }, reason: '불성실 응답' },
    ]);
  });

  it('서버가 거부하면 한국어 문구와 코드를 보여 준다', async () => {
    seedCleansing();
    server.use(http.post(`${API}/projects/:pid/snapshots/:sid/changes`, () => reply(fx.errorReasonRequired)));
    renderApp(`/projects/${PROJECT.id}/cleansing`);
    const form = (await screen.findByRole('heading', { name: '행 제외 / 복원' })).closest('form')!;
    fireEvent.change(within(form).getByLabelText('행 번호 (쉼표로 구분)'), { target: { value: '3' } });
    fireEvent.change(within(form).getByLabelText('제외 사유 (필수)'), { target: { value: ' x ' } });
    fireEvent.click(within(form).getByRole('button', { name: '행 제외' }));
    const alert = await within(form).findByRole('alert');
    expect(alert.textContent).toContain('행 제외에는 사유가 필요합니다.');
    expect(alert.textContent).toContain('reason_required');
  });

  it('역문항 표시: 후보 표시, 바뀐 문항만 set_reverse', async () => {
    seedCleansing();
    const calls = captureChanges();
    renderApp(`/projects/${PROJECT.id}/cleansing`);
    const form = (await screen.findByRole('heading', { name: /역코딩 표시/ })).closest('form')!;
    const xa3 = within(form).getByText('xa3').closest('label')!;
    expect(within(xa3).getByText('후보')).toBeTruthy();
    fireEvent.click(within(xa3).getByRole('checkbox'));
    fireEvent.click(within(form).getByRole('button', { name: '역문항 표시 저장' }));
    await screen.findByText('변경을 저장했습니다 (새 스냅숏).');
    expect(calls[0]!.body.operations).toEqual([
      { op: 'set_reverse', params: { column: 'xa3', reverse: true }, reason: '' },
    ]);
  });

  it('변경 기록 되돌리기 = 그 작업을 뺀 나머지를 원자료 스냅숏에 다시 적용', async () => {
    seedWorkspace(PROJECT.id, { headSnapshotId: IDS.merged });
    const calls = captureChanges(fx.changesMerged);
    renderApp(`/projects/${PROJECT.id}/cleansing`);
    const history = (await screen.findByRole('heading', { name: '변경 기록' })).closest('section')!;
    const entries = fx.snapshotMerged.body.changes;
    const exclude = entries.find((e) => e.op === 'exclude_row')!;
    const item = within(history)
      .getAllByRole('listitem')
      .find((li) => li.querySelector('.history-seq')?.textContent === String(exclude.seq))!;
    expect(item.textContent).toContain('척도 밖 응답');
    fireEvent.click(within(item).getByRole('button', { name: `${exclude.seq}번 작업 되돌리기` }));
    const dialog = screen.getByRole('dialog', { name: '작업 되돌리기' });
    fireEvent.click(within(dialog).getByRole('button', { name: '되돌리기' }));
    await screen.findByText('작업을 뺀 기록으로 다시 적용했습니다.');
    expect(calls[0]!.sid).toBe(IDS.raw);
    const ops = calls[0]!.body.operations;
    expect(ops).toHaveLength(entries.length - 1);
    expect(ops.some((o) => o.op === 'exclude_row')).toBe(false);
    expect(ops.at(-1)).toEqual({ op: entries.at(-1)!.op, params: entries.at(-1)!.params, reason: '' });
  });

  it('자료 표와 클린징 완료 표시', async () => {
    seedCleansing();
    renderApp(`/projects/${PROJECT.id}/cleansing`);
    const region = await screen.findByRole('region', { name: '현재 스냅숏 자료 표' });
    await within(region).findByRole('button', { name: '3행 선택' });
    expect(region.querySelector('td.is-out')?.textContent).toBe('9');
    fireEvent.click(screen.getByRole('button', { name: '클린징 완료' }));
    await screen.findByText('클린징을 완료로 표시했습니다.');
    expect(loadWorkspace(PROJECT.id).marks[2]?.nOps).toBe(fx.snapshotCleansing.body.changes.length);
  });
});
