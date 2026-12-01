import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { http } from 'msw';
import { describe, expect, it } from 'vitest';
import type { ChangeRequest } from '../../api/types';
import { fx } from '../../test/fixtures';
import { fx2, IDS2, PROJECT2 } from '../../test/fixtures-f2';
import { f2Calls, useF2 } from '../../test/handlers-f2';
import { renderApp } from '../../test/render';
import { ko } from '../../i18n/ko';
import { API, reply, server } from '../../test/server';

const P = `${API}/projects/${PROJECT2.id}`;
const cleansing = fx2.snapshotCleansing.body;
const ops = (i = 0) => (f2Calls.changes[i]!.body as ChangeRequest).operations;

function atCleansing() {
  useF2({ workspace: fx2.wsCleansing });
}

describe('2단계 클린징', () => {
  it('자동 탐지: 개수 칩 한 줄(서버 issues), 칩을 누르면 그 목록만 촘촘한 표로; 역코딩 후보 r 은 서버 표시 문자열', async () => {
    atCleansing();
    renderApp(`/projects/${PROJECT2.id}/cleansing`);
    const out = await screen.findByRole('button', { name: /범위 밖/ });
    expect(out.textContent).toBe(`범위 밖 ${cleansing.issues.out_of_range.length}`);
    expect(out.getAttribute('aria-expanded')).toBe('false');
    // 0건 칩은 누를 수 없다
    expect((screen.getByRole('button', { name: /동일 응답/ }) as HTMLButtonElement).disabled).toBe(true);
    // 목록은 칩을 누르기 전에는 없다
    expect(screen.queryByRole('region', { name: /척도 범위 밖 값/ })).toBeNull();
    fireEvent.click(out);
    expect(out.getAttribute('aria-expanded')).toBe('true');
    const list = screen.getByRole('region', { name: /척도 범위 밖 값/ });
    expect(within(list).getAllByRole('row')).toHaveLength(1 + cleansing.issues.out_of_range.length);
    expect(list.textContent).toContain('xa1');
    // 다른 칩을 누르면 그 목록만
    fireEvent.click(screen.getByRole('button', { name: /^결측/ }));
    expect(screen.queryByRole('region', { name: /척도 범위 밖 값/ })).toBeNull();
    expect(screen.getByRole('region', { name: /^결측/ }).textContent).toContain('gender');
    fireEvent.click(screen.getByRole('button', { name: /역코딩 후보/ }));
    const reverse = screen.getByRole('region', { name: /역코딩 후보/ });
    const shown = within(reverse)
      .getAllByTestId('reverse-r')
      .map((x) => x.textContent);
    expect(shown).toEqual(cleansing.issues.reverse_candidates.map((c) => c.r_text));
    expect(shown[0]).toBe('-.591');
  });

  it('변수 카드 격자: 서버 프로파일(쪽으로 읽음) — 이름·n·결측·최소–최대·값 빈도 막대, 척도 밖 값은 빨간색; 카드를 누르면 상세', async () => {
    atCleansing();
    renderApp(`/projects/${PROJECT2.id}/cleansing`);
    const grid = await screen.findByRole('list', { name: ko.cleansingF7.gridLabel });
    const cards = within(grid).getAllByRole('button');
    expect(cards).toHaveLength(cleansing.columns.length);
    const xa1 = await within(grid).findByRole('button', { name: ko.cleansingF7.cardLabel('xa1') });
    const prof = fx2.profilePageCleansing.body.profiles.find((p) => p.column === 'xa1')!;
    await waitFor(() => expect(xa1.textContent).toContain(ko.cleansingF7.cardN(String(prof.n))));
    expect(xa1.className).toContain('has-out');
    const bars = within(xa1).getAllByRole('listitem');
    // 값 순서 1..7 (9 는 7개 다음 "외 1개 값")
    expect(bars.slice(0, 7).map((li) => li.firstElementChild?.textContent)).toEqual([
      '1',
      '2',
      '3',
      '4',
      '5',
      '6',
      '7',
    ]);
    expect(bars.at(-1)!.textContent).toBe(ko.cleansingF7.moreValues('1'));
    // 응답 번호처럼 값이 많은 열은 막대 대신 개수
    const id = within(grid).getByRole('button', { name: ko.cleansingF7.cardLabel('id') });
    expect(id.textContent).toContain(ko.cleansingF7.manyValues('320'));
    // 카드를 누르면 상세 패널: 서버 빈도표 (척도 밖 9 는 빨간 줄)
    fireEvent.click(xa1);
    expect(xa1.getAttribute('aria-pressed')).toBe('true');
    const card = await screen.findByRole('article', { name: 'xa1' });
    const rows = within(card).getAllByRole('row').slice(1);
    expect(rows.map((tr) => tr.firstElementChild?.firstChild?.textContent)).toEqual([
      '1',
      '2',
      '3',
      '4',
      '5',
      '6',
      '7',
      '9',
    ]);
    expect(rows.at(-1)!.className).toBe('is-out');
    expect(rows.at(-1)!.lastElementChild?.textContent).toBe('1');
    // 문항 열의 상세에는 라벨 칸이 없다 (라벨 편집은 "고급")
    expect(within(card).queryByRole('columnheader', { name: '라벨' })).toBeNull();
    expect(within(card).queryByRole('note')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: ko.cleansingF7.closeDetail }));
    expect(screen.queryByRole('article', { name: 'xa1' })).toBeNull();
    // T-55: 서로 다른 값이 많은 열은 서버가 상위 50개만 보냄 → 상세에 그 사실을 알림 (키보드로도 열림)
    id.focus();
    fireEvent.click(id);
    const idCard = await screen.findByRole('article', { name: 'id' });
    expect(within(idCard).getAllByRole('row')).toHaveLength(51);
    expect(within(idCard).getByRole('note').textContent).toBe(ko.cleansing.profileTruncated('50', '320'));
  });

  it('값 수정: 탐지 목록에서 칸을 고르면 그 변수 상세가 열리고 현재 값이 채워져 set_value 로 보낸다', async () => {
    atCleansing();
    renderApp(`/projects/${PROJECT2.id}/cleansing`);
    fireEvent.click(await screen.findByRole('button', { name: /범위 밖/ }));
    const out = screen.getByRole('region', { name: /척도 범위 밖 값/ });
    fireEvent.click(within(out).getByRole('button', { name: ko.cleansingF7.editCellOf('3', 'xa1') }));
    const form = document.getElementById('edit-value-form')!;
    await waitFor(() => expect(within(form).getByTestId('edit-current').textContent).toBe('9'));
    fireEvent.change(within(form).getByLabelText('새 값'), { target: { value: 'x' } });
    fireEvent.click(within(form).getByRole('button', { name: '값 바꾸기' }));
    expect(await within(form).findByText(/값을 확인하세요/)).toBeTruthy();
    fireEvent.change(within(form).getByLabelText('새 값'), { target: { value: '3' } });
    fireEvent.click(within(form).getByRole('button', { name: '값 바꾸기' }));
    await screen.findByText('변경을 저장했습니다 (새 스냅숏).');
    expect(f2Calls.changes).toHaveLength(1);
    expect(f2Calls.changes[0]!.sid).toBe(IDS2.cleansing);
    expect(ops()).toEqual([
      { op: 'set_value', params: { row_id: 3, column: 'xa1', old: 9, new: 3 }, reason: '' },
    ]);
  });

  it('역코딩은 표시만: 표시한 문항 옆에 "분석할 때 뒤집어 계산 (원자료는 그대로)"와 서버 미리보기 3줄', async () => {
    useF2({ workspace: fx2.wsRemarked });
    renderApp(`/projects/${PROJECT2.id}/cleansing`);
    const form = (await screen.findByRole('heading', { name: /역코딩 표시/ })).closest('form')!;
    const merged = fx2.profilePageMerged.body.profiles.find((p) => p.column === 'xa3')!;
    expect(merged.reverse).toBe(true);
    const pairs = merged.reverse_preview!;
    expect(pairs.slice(0, 3)).toEqual([
      { from: '1', to: '7' },
      { from: '2', to: '6' },
      { from: '3', to: '5' },
    ]);
    const note = await within(form).findByTestId('reverse-note');
    expect(note.textContent).toContain(ko.cleansingF7.reverseNote);
    await waitFor(() =>
      expect([...note.querySelectorAll('.reverse-pair')].map((x) => x.textContent)).toEqual([
        '1→7',
        '2→6',
        '3→5',
      ]),
    );
    // 카드 상세에서도 표시를 켜고 끈다 (set_reverse; 자료 값은 바꾸지 않음)
    fireEvent.click(screen.getByRole('button', { name: ko.cleansingF7.cardLabel('xa3') }));
    const toggle = await screen.findByRole('checkbox', { name: ko.cleansingF7.reverseToggle });
    expect((toggle as HTMLInputElement).checked).toBe(true);
    fireEvent.click(toggle);
    await screen.findByText(ko.cleansingF7.reverseOff('xa3'));
    expect(ops()).toEqual([{ op: 'set_reverse', params: { column: 'xa3', reverse: false }, reason: '' }]);
  });

  it('일괄 치환·라벨 편집은 접힌 "고급"에만', async () => {
    atCleansing();
    renderApp(`/projects/${PROJECT2.id}/cleansing`);
    const adv = await screen.findByTestId('cleansing-advanced');
    expect(adv.tagName).toBe('DETAILS');
    expect(adv.hasAttribute('open')).toBe(false);
    expect(within(adv).getByRole('heading', { name: '일괄 치환', hidden: true })).toBeTruthy();
    expect(within(adv).getByRole('heading', { name: ko.cleansingF7.labelsTitle, hidden: true })).toBeTruthy();
  });

  it('주소의 row·column 으로 수정 양식을 채운다 (확정 거부 목록의 링크), 결측 지정', async () => {
    atCleansing();
    renderApp(`/projects/${PROJECT2.id}/cleansing?row=5&column=gender`);
    const form = (await screen.findByRole('heading', { name: '값 수정 / 결측값 입력' })).closest('form')!;
    await waitFor(() => expect(within(form).getByTestId('edit-current').textContent).toBe('(결측)'));
    expect((within(form).getByLabelText('행 번호') as HTMLInputElement).value).toBe('5');
    fireEvent.change(within(form).getByLabelText('새 값'), { target: { value: '2' } });
    fireEvent.click(within(form).getByRole('button', { name: '값 바꾸기' }));
    await screen.findByText('변경을 저장했습니다 (새 스냅숏).');
    expect(ops()[0]!.params).toEqual({ row_id: 5, column: 'gender', old: null, new: 2 });
  });

  it('일괄 치환과 결측값 입력', async () => {
    atCleansing();
    renderApp(`/projects/${PROJECT2.id}/cleansing`);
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
    expect(ops()).toEqual([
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

  it('행 제외는 사유가 있어야 하고, 서버가 거부하면 한국어 문구와 코드', async () => {
    atCleansing();
    renderApp(`/projects/${PROJECT2.id}/cleansing`);
    const form = (await screen.findByRole('heading', { name: '행 제외 / 복원' })).closest('form')!;
    fireEvent.change(within(form).getByLabelText('행 번호 (쉼표로 구분)'), { target: { value: '3, 7' } });
    const submit = within(form).getByRole('button', { name: '행 제외' });
    expect(submit).toHaveProperty('disabled', true);
    fireEvent.change(within(form).getByLabelText('제외 사유 (필수)'), { target: { value: '불성실 응답' } });
    fireEvent.click(submit);
    await screen.findByText('변경을 저장했습니다 (새 스냅숏).');
    expect(ops()).toEqual([
      { op: 'exclude_row', params: { row_id: 3 }, reason: '불성실 응답' },
      { op: 'exclude_row', params: { row_id: 7 }, reason: '불성실 응답' },
    ]);
    server.use(http.post(`${P}/snapshots/:sid/changes`, () => reply(fx.errorReasonRequired)));
    fireEvent.change(within(form).getByLabelText('행 번호 (쉼표로 구분)'), { target: { value: '3' } });
    fireEvent.change(within(form).getByLabelText('제외 사유 (필수)'), { target: { value: ' x ' } });
    fireEvent.click(within(form).getByRole('button', { name: '행 제외' }));
    const alert = await within(form).findByRole('alert');
    expect(alert.textContent).toContain('행 제외에는 사유가 필요합니다.');
    expect(alert.textContent).toContain('reason_required');
  });

  it('역문항 표시: 후보 표시, 바뀐 문항만 set_reverse', async () => {
    atCleansing();
    renderApp(`/projects/${PROJECT2.id}/cleansing`);
    const form = (await screen.findByRole('heading', { name: /역코딩 표시/ })).closest('form')!;
    const xa3 = within(form).getByText('xa3').closest('label')!;
    expect(within(xa3).getByText('후보')).toBeTruthy();
    fireEvent.click(within(xa3).getByRole('checkbox'));
    fireEvent.click(within(form).getByRole('button', { name: '역문항 표시 저장' }));
    await screen.findByText('변경을 저장했습니다 (새 스냅숏).');
    expect(ops()).toEqual([{ op: 'set_reverse', params: { column: 'xa3', reverse: true }, reason: '' }]);
  });

  it('변경 기록 되돌리기 = 그 작업을 뺀 나머지를 원자료 스냅숏에 다시 적용', async () => {
    useF2({ workspace: fx2.wsRemarked });
    renderApp(`/projects/${PROJECT2.id}/cleansing`);
    const history = (await screen.findByRole('heading', { name: '변경 기록' })).closest('section')!;
    const entries = fx2.snapshotMerged.body.changes;
    const exclude = entries.find((e) => e.op === 'exclude_row')!;
    const item = within(history)
      .getAllByRole('listitem')
      .find((li) => li.querySelector('.history-seq')?.textContent === String(exclude.seq))!;
    expect(item.textContent).toContain('척도 밖 응답');
    fireEvent.click(within(item).getByRole('button', { name: `${exclude.seq}번 작업 되돌리기` }));
    const dialog = screen.getByRole('dialog', { name: '작업 되돌리기' });
    fireEvent.click(within(dialog).getByRole('button', { name: '되돌리기' }));
    await screen.findByText('작업을 뺀 기록으로 다시 적용했습니다.');
    expect(f2Calls.changes[0]!.sid).toBe(IDS2.raw);
    expect(ops()).toHaveLength(entries.length - 1);
    expect(ops().some((o) => o.op === 'exclude_row')).toBe(false);
  });

  it('자료 표와 클린징 완료 표시 (PUT P/workspace)', async () => {
    atCleansing();
    renderApp(`/projects/${PROJECT2.id}/cleansing`);
    const region = await screen.findByRole('region', { name: '현재 스냅숏 자료 표' });
    await within(region).findByRole('button', { name: '3행 선택' });
    expect(region.querySelector('td.is-out')?.textContent).toBe('9');
    fireEvent.click(screen.getByRole('button', { name: '클린징 완료' }));
    await screen.findByText('클린징을 완료로 표시했습니다.');
    expect(f2Calls.workspacePut).toEqual([{ steps: { '2': { done: true } } }]);
  });
});
