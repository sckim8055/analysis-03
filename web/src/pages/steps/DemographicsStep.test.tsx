import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { ChangeRequest } from '../../api/types';
import { ko } from '../../i18n/ko';
import { fx2, IDS2, PROJECT2 } from '../../test/fixtures-f2';
import { f2Calls, useF2 } from '../../test/handlers-f2';
import { renderApp } from '../../test/render';

const ops = (i = 0) => (f2Calls.changes[i]!.body as ChangeRequest).operations;

async function card(column: string) {
  return screen.findByRole('article', { name: column });
}

const smallRows = (el: HTMLElement) =>
  [...el.querySelectorAll('tr.is-small')].map((tr) => tr.children[1]!.textContent!.split(' ')[0]);

describe('3단계 인구통계·분석 표본', () => {
  it('범주 수 한도(서버 /meta limits)를 고르는 곳에 보이고, 변수마다 서로 다른 값의 수 (서버 범주 목록 길이)', async () => {
    useF2({ workspace: fx2.wsPutStep2 });
    renderApp(`/projects/${PROJECT2.id}/demographics`);
    const note = await screen.findByTestId('category-limits');
    const l = fx2.meta.body.limits;
    expect(l).toMatchObject({
      frequency_categories: 200,
      crosstab_categories: 50,
      crosstab_cells: 2500,
      anova_groups: 20,
    });
    expect(note.textContent).toBe(ko.limits.categories('200', '50', '2,500', '20', '200'));
    const region = await card('region');
    expect(region.textContent).toContain(ko.limits.categoryCount('4'));
    // 합성 자료의 인구통계 변수는 모두 한도 안 (넘는 표시 없음)
    expect(screen.queryByTestId('category-limit-badges')).toBeNull();
  });

  it('인구통계 변수 선택: 바뀐 열만 set_role', async () => {
    useF2({ workspace: fx2.wsPutStep2 });
    renderApp(`/projects/${PROJECT2.id}/demographics`);
    const form = (await screen.findByRole('heading', { name: '인구통계 변수 선택' })).closest('form')!;
    const agegrp = within(form).getByText('agegrp').closest('label')!;
    expect(within(agegrp).getByRole('checkbox')).toHaveProperty('checked', true);
    expect(within(form).queryByText('xa1')).toBeNull();
    fireEvent.click(within(agegrp).getByRole('checkbox'));
    fireEvent.click(within(form.querySelector('.demo-check-row')!).getByText('nrm1'));
    fireEvent.click(within(form).getByRole('button', { name: '선택 저장' }));
    await screen.findByText('인구통계 변수를 저장했습니다.');
    expect(ops()).toEqual([
      { op: 'set_role', params: { column: 'agegrp', role: 'other' }, reason: '' },
      { op: 'set_role', params: { column: 'nrm1', role: 'demographic' }, reason: '' },
    ]);
  });

  it('소수 집단: 서버 범주 빈도(GET …/categories?threshold=)의 small 표시, 기준을 바꾸면 서버에 다시 묻는다', async () => {
    useF2({ workspace: fx2.wsRemarked });
    renderApp(`/projects/${PROJECT2.id}/demographics`);
    const region = await card('region');
    expect(smallRows(region)).toEqual(['3', '4']);
    const input = screen.getByLabelText('소수 집단 기준 (빈도 미만)') as HTMLInputElement;
    expect(input.value).toBe('30'); // 서버 메타 기본값
    fireEvent.change(input, { target: { value: '15' } });
    await waitFor(async () => expect(smallRows(await card('region'))).toEqual(['4']));
    fireEvent.change(input, { target: { value: '0' } });
    expect(screen.getByText('기준은 1~10000 의 정수입니다.')).toBeTruthy();
  });

  it('병합: 범주를 체크 → 한 줄 "새 범주 이름 [ ] [병합]" → 서버가 정한 다음 빈 코드로 변수명_r (코드 입력 없음)', async () => {
    useF2({ workspace: fx2.wsPutStep2 });
    renderApp(`/projects/${PROJECT2.id}/demographics`);
    const region = await card('region');
    expect(f2Calls.changes).toHaveLength(0);
    // 아무것도 고르지 않으면 병합 줄 대신 안내
    expect(within(region).queryByRole('button', { name: '병합' })).toBeNull();
    expect(within(region).getByText(ko.demographics.mergeIdle)).toBeTruthy();
    fireEvent.click(within(region).getByLabelText('범주 3 병합 대상'));
    // 하나만 고르면 막는다 (쉬운 말로 할 일을 알려 줌)
    fireEvent.change(within(region).getByLabelText('새 범주 이름'), { target: { value: '권역3·4' } });
    fireEvent.click(within(region).getByRole('button', { name: '병합' }));
    expect(within(region).getByText(ko.demographics.mergeNeedTwo)).toBeTruthy();
    fireEvent.click(within(region).getByLabelText('범주 4 병합 대상'));
    expect(within(region).getByText(ko.demographics.mergeHint('2', 'region_r'))).toBeTruthy();
    expect(within(region).queryByLabelText('새 코드')).toBeNull();
    fireEvent.click(within(region).getByRole('button', { name: '병합' }));
    await screen.findByText('새 변수 region_r 를 만들었습니다.');
    const next = fx2.categoriesFixed.body.variables.find((v) => v.column === 'region')!.next_code;
    expect(next).toBe(5); // 서버: region 코드 1~4 다음
    expect(f2Calls.changes[0]!.sid).toBe(IDS2.fixed);
    expect(ops()).toEqual([
      {
        op: 'recode_to_new_column',
        params: {
          source: 'region',
          new_name: 'region_r',
          mapping: [
            [3, next],
            [4, next],
          ],
          labels: { [String(next)]: '권역3·4' },
        },
        reason: '',
      },
    ]);
  });

  it('변수명_r 이 있는데 서버가 지금 정의(F8 derived_definitions)를 주지 않으면 병합을 막고 알린다; 라벨은 표 안의 칸에서 바로 (칸을 떠나면 저장)', async () => {
    // F2 기록은 F8 이전 서버의 응답이라 derived_definitions 가 없다 (다시 정의 화면은 DemographicsRemerge.test.tsx)
    useF2({ workspace: fx2.wsRemarked });
    renderApp(`/projects/${PROJECT2.id}/demographics`);
    const region = await card('region');
    expect(within(region).getByTestId('merge-exists').textContent).toBe(ko.remerge.unknown('region_r'));
    expect(within(region).getByLabelText('범주 3 병합 대상')).toHaveProperty('disabled', true);
    // 만든 열에는 원래 열 안내 (서버 derived_columns)
    const regionR = await card('region_r');
    expect(within(regionR).getByTestId('demo-derived').textContent).toBe(
      `${ko.demographics.derivedFrom('region')} ${ko.remerge.derivedHint('region')}`,
    );
    expect(within(regionR).queryByLabelText('범주 3 병합 대상')).toBeNull(); // 만든 열 자신은 고르지 않음
    expect(screen.getByTestId('label-hint').textContent).toBe(ko.demographics.labelHint);
    const gender = await card('gender');
    const l1 = within(gender).getByLabelText('1 라벨') as HTMLInputElement;
    expect(l1.value).toBe('남');
    expect(l1.placeholder).toBe('1');
    expect(within(gender).queryByRole('button', { name: '라벨 저장' })).toBeNull();
    // 바뀌지 않았으면 칸을 떠나도 저장하지 않는다
    fireEvent.blur(l1);
    expect(f2Calls.changes).toHaveLength(0);
    const l2 = within(gender).getByLabelText('2 라벨');
    fireEvent.change(l2, { target: { value: '여성' } });
    fireEvent.blur(l2);
    await screen.findByText('값 라벨을 저장했습니다.');
    expect(ops()).toEqual([
      {
        op: 'set_value_labels',
        params: { column: 'gender', labels: { '1': '남', '2': '여성' } },
        reason: '',
      },
    ]);
  });

  it('글자 범주: 서버 코드 제안(GET …/code-suggestion)으로 채우고, 확인 뒤 값을 코드로 바꿔 글자를 라벨로 남긴다', async () => {
    useF2({ workspace: fx2.wsText });
    renderApp(`/projects/${PROJECT2.id}/demographics`);
    const age = await card('agegrp');
    await within(age).findByText(/글자 범주입니다/);
    expect(within(age).getByTestId('code-basis').textContent).toContain('글자 속 숫자 순서');
    await waitFor(() =>
      expect((within(age).getByLabelText('20대 숫자 코드') as HTMLInputElement).value).toBe('1'),
    );
    expect((within(age).getByLabelText('30대 숫자 코드') as HTMLInputElement).value).toBe('2');
    expect((within(age).getByLabelText('40대 이상 숫자 코드') as HTMLInputElement).value).toBe('3');
    // 겹치는 코드는 막고, 어느 범주끼리 겹쳤는지 쉬운 말로 알린다
    fireEvent.change(within(age).getByLabelText('40대 이상 숫자 코드'), { target: { value: '2' } });
    fireEvent.click(within(age).getByRole('button', { name: '코드로 바꾸고 라벨 저장' }));
    expect(await within(age).findByText(ko.demographics.codeTaken('2', '30대', '40대 이상'))).toBeTruthy();
    fireEvent.change(within(age).getByLabelText('40대 이상 숫자 코드'), { target: { value: '' } });
    fireEvent.click(within(age).getByRole('button', { name: '코드로 바꾸고 라벨 저장' }));
    expect(await within(age).findByText(ko.demographics.codeEmpty('40대 이상'))).toBeTruthy();
    fireEvent.change(within(age).getByLabelText('40대 이상 숫자 코드'), { target: { value: '3' } });
    fireEvent.click(within(age).getByRole('button', { name: '코드로 바꾸고 라벨 저장' }));
    await screen.findByText('값 라벨을 저장했습니다.');
    expect(ops()).toEqual([
      {
        op: 'replace_values',
        params: {
          column: 'agegrp',
          mapping: [
            ['20대', 1],
            ['30대', 2],
            ['40대 이상', 3],
          ],
        },
        reason: '',
      },
      {
        op: 'set_value_labels',
        params: { column: 'agegrp', labels: { '1': '20대', '2': '30대', '3': '40대 이상' } },
        reason: '',
      },
    ]);
  });

  it('확정 거부: 문제 목록과 고칠 곳 링크', async () => {
    useF2({ workspace: fx2.wsCleansing });
    renderApp(`/projects/${PROJECT2.id}/demographics`);
    fireEvent.click(await screen.findByRole('button', { name: '분석 표본 확정' }));
    const box = await screen.findByText('확정할 수 없습니다. 아래 문제를 고치세요.');
    const list = box.parentElement!;
    const links = within(list).getAllByRole('link', { name: '고치러 가기' });
    expect(links.map((a) => a.getAttribute('href'))).toEqual([
      `/projects/${PROJECT2.id}/cleansing?row=3&column=xa1`,
      `/projects/${PROJECT2.id}/cleansing?row=5&column=gender`,
    ]);
    expect(screen.getByText('확정 전')).toBeTruthy();
  });

  it('확정: 서버 작업 상태로 위 막대에 N (해시는 접힌 "세부 정보(재현용)"에만), 4~9단계가 열린다', async () => {
    useF2({ workspace: fx2.wsPutCurrent });
    renderApp(`/projects/${PROJECT2.id}/demographics`);
    const nav = await screen.findByRole('navigation', { name: '단계' });
    await waitFor(() => expect(within(nav).getAllByText('잠김')).toHaveLength(6));
    useF2({ workspace: fx2.wsConfirmed }); // 확정 뒤 서버 작업 상태
    fireEvent.click(await screen.findByRole('button', { name: '분석 표본 확정' }));
    await screen.findByText('분석 표본을 확정했습니다 (N = 319).');
    const ok = fx2.confirmOk.body as Extract<typeof fx2.confirmOk.body, { confirmed: true }>;
    await waitFor(() => expect(screen.getByTestId('topbar-n').textContent).toBe('N = 319'));
    expect(screen.queryByTestId('topbar-hash')).toBeNull();
    expect(document.querySelector('.topbar')!.textContent).not.toContain(ok.sample_hash.slice(0, 12));
    const repro = await screen.findByTestId('sample-repro');
    expect(repro.tagName).toBe('DETAILS');
    expect(repro.hasAttribute('open')).toBe(false);
    expect(repro.textContent).toContain(ok.sample_hash);
    await waitFor(() => expect(within(nav).queryAllByText('잠김')).toHaveLength(0));
    expect(screen.getByTestId('sample-n').textContent).toBe('N = 319');
    expect(
      within(nav)
        .getByRole('link', { name: /변수 매핑/ })
        .getAttribute('href'),
    ).toBe(`/projects/${PROJECT2.id}/mapping`);
  });

  it('인구통계 작업 뒤에도 클린징은 완료 그대로 (서버 단계 상태; 다시 표시할 필요 없음)', async () => {
    useF2({ workspace: fx2.wsConfirmed });
    renderApp(`/projects/${PROJECT2.id}/demographics`);
    await screen.findByTestId('sample-n');
    expect(screen.queryByText(/재실행 필요 \(서버 사유:/)).toBeNull();
    expect(f2Calls.workspacePut).toEqual([]);
  });
});
