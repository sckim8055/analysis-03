import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import type { ChangeRequest, RowsPage } from '../../api/types';
import { loadWorkspace } from '../../lib/workspace';
import { fx, IDS, PROJECT } from '../../test/fixtures';
import { renderApp, seedWorkspace } from '../../test/render';
import { API, reply, server, slice } from '../../test/server';

function seed(head: string, checks?: typeof fx.changesRoles.body) {
  seedWorkspace(PROJECT.id, {
    headSnapshotId: head,
    checks: checks
      ? { snapshotId: head, issues: checks.issues, small_groups: checks.small_groups }
      : undefined,
  });
}

function captureChanges(next = fx.changesMerged) {
  const calls: ChangeRequest[] = [];
  server.use(
    http.post(`${API}/projects/:pid/snapshots/:sid/changes`, async ({ request }) => {
      calls.push((await request.json()) as ChangeRequest);
      return reply(next);
    }),
  );
  return calls;
}

async function card(column: string) {
  return screen.findByRole('article', { name: column });
}

describe('3단계 인구통계·분석 표본', () => {
  it('인구통계 변수 선택: 바뀐 열만 set_role', async () => {
    seed(IDS.roles, fx.changesRoles.body);
    const calls = captureChanges(fx.changesCleansing);
    renderApp(`/projects/${PROJECT.id}/demographics`);
    const form = (await screen.findByRole('heading', { name: '인구통계 변수 선택' })).closest('form')!;
    const agegrp = within(form).getByText('agegrp').closest('label')!;
    expect(within(agegrp).getByRole('checkbox')).toHaveProperty('checked', true);
    // 문항 열은 고를 수 없다
    expect(within(form).queryByText('xa1')).toBeNull();
    fireEvent.click(within(agegrp).getByRole('checkbox'));
    fireEvent.click(within(form.querySelector('.check-grid')!).getByText('nrm1'));
    fireEvent.click(within(form).getByRole('button', { name: '선택 저장' }));
    await screen.findByText('인구통계 변수를 저장했습니다.');
    expect(calls[0]!.operations).toEqual([
      { op: 'set_role', params: { column: 'agegrp', role: 'other' }, reason: '' },
      { op: 'set_role', params: { column: 'nrm1', role: 'demographic' }, reason: '' },
    ]);
  });

  it('소수 집단: 기준(기본 30) 미만 범주를 빨간색, 기준을 바꿀 수 있다; 서버 기준 배지', async () => {
    seed(IDS.roles, fx.changesRoles.body);
    renderApp(`/projects/${PROJECT.id}/demographics`);
    const region = await card('region');
    await waitFor(() => expect(within(region).getAllByRole('row').length).toBe(5));
    const smallRows = () =>
      [...region.querySelectorAll('tr.is-small')].map((tr) => tr.children[1]!.textContent!.split(' ')[0]);
    expect(smallRows()).toEqual(['3', '4']);
    expect(within(region).getAllByText('서버 기준(30 미만) 소수 집단')).toHaveLength(2);
    fireEvent.change(screen.getByLabelText('소수 집단 기준 (빈도 미만)'), { target: { value: '13' } });
    expect(smallRows()).toEqual(['4']);
    fireEvent.change(screen.getByLabelText('소수 집단 기준 (빈도 미만)'), { target: { value: '0' } });
    expect(screen.getByText('기준은 1 이상의 정수입니다.')).toBeTruthy();
  });

  it('병합: 고른 범주를 새 코드·라벨로 합쳐 변수명_r 을 만든다 (자동 병합 없음)', async () => {
    seed(IDS.roles, fx.changesRoles.body);
    const calls = captureChanges();
    renderApp(`/projects/${PROJECT.id}/demographics`);
    const region = await card('region');
    await waitFor(() => expect(within(region).getAllByRole('row').length).toBe(5));
    expect(calls).toHaveLength(0);
    fireEvent.click(within(region).getByLabelText('범주 3 병합 대상'));
    fireEvent.click(within(region).getByLabelText('범주 4 병합 대상'));
    fireEvent.change(within(region).getByLabelText('새 코드'), { target: { value: '3' } });
    fireEvent.change(within(region).getByLabelText('새 라벨'), { target: { value: '권역3·4' } });
    fireEvent.click(within(region).getByRole('button', { name: '병합해 새 변수 만들기' }));
    await screen.findByText('새 변수 region_r 를 만들었습니다.');
    expect(calls[0]!.operations).toEqual([
      {
        op: 'recode_to_new_column',
        params: {
          source: 'region',
          new_name: 'region_r',
          mapping: [
            [3, 3],
            [4, 3],
          ],
          labels: { '3': '권역3·4' },
        },
        reason: '',
      },
    ]);
  });

  it('이미 변수명_r 이 있으면 병합 양식을 막는다; 숫자 범주 라벨 저장', async () => {
    seed(IDS.merged, fx.changesMerged.body);
    const calls = captureChanges();
    renderApp(`/projects/${PROJECT.id}/demographics`);
    const region = await card('region');
    expect(within(region).getByText('region_r 변수가 이미 있습니다.')).toBeTruthy();
    const gender = await card('gender');
    await waitFor(() =>
      expect((within(gender).getByLabelText('1 라벨') as HTMLInputElement).value).toBe('남'),
    );
    fireEvent.change(within(gender).getByLabelText('2 라벨'), { target: { value: '여성' } });
    fireEvent.click(within(gender).getByRole('button', { name: '라벨 저장' }));
    await screen.findByText('값 라벨을 저장했습니다.');
    expect(calls[0]!.operations).toEqual([
      {
        op: 'set_value_labels',
        params: { column: 'gender', labels: { '1': '남', '2': '여성' } },
        reason: '',
      },
    ]);
  });

  it('글자 범주: 코드를 모두 입력해야 하고, 값을 코드로 바꾼 뒤 글자를 라벨로 남긴다', async () => {
    seed(IDS.roles, fx.changesRoles.body);
    const base = fx.rowsRoles.body;
    const gi = base.columns.indexOf('gender');
    const textRows: RowsPage = {
      ...base,
      rows: base.rows.map((r) => ({
        ...r,
        values: r.values.map((v, i) => (i === gi ? (v === 1 ? '남자' : '여자') : v)),
      })),
    };
    server.use(
      http.get(`${API}/projects/:pid/snapshots/:sid/rows`, ({ request }) => {
        const u = new URL(request.url);
        return HttpResponse.json(
          slice(textRows, Number(u.searchParams.get('offset')), Number(u.searchParams.get('limit'))),
        );
      }),
    );
    const calls = captureChanges();
    renderApp(`/projects/${PROJECT.id}/demographics`);
    const gender = await card('gender');
    await within(gender).findByText(/글자 범주입니다/);
    fireEvent.change(within(gender).getByLabelText('남자 숫자 코드'), { target: { value: '1' } });
    fireEvent.click(within(gender).getByRole('button', { name: '코드로 바꾸고 라벨 저장' }));
    expect(await within(gender).findByText('모든 범주에 서로 다른 숫자 코드를 입력하세요.')).toBeTruthy();
    fireEvent.change(within(gender).getByLabelText('여자 숫자 코드'), { target: { value: '2' } });
    fireEvent.click(within(gender).getByRole('button', { name: '코드로 바꾸고 라벨 저장' }));
    await screen.findByText('값 라벨을 저장했습니다.');
    expect(calls[0]!.operations).toEqual([
      {
        op: 'replace_values',
        params: {
          column: 'gender',
          mapping: [
            ['남자', 1],
            ['여자', 2],
          ],
        },
        reason: '',
      },
      {
        op: 'set_value_labels',
        params: { column: 'gender', labels: { '1': '남자', '2': '여자' } },
        reason: '',
      },
    ]);
  });

  it('확정 거부: 문제 목록과 고칠 곳 링크', async () => {
    seed(IDS.cleansing, fx.changesCleansing.body);
    renderApp(`/projects/${PROJECT.id}/demographics`);
    fireEvent.click(await screen.findByRole('button', { name: '분석 표본 확정' }));
    const box = await screen.findByText('확정할 수 없습니다. 아래 문제를 고치세요.');
    const list = box.parentElement!;
    const links = within(list).getAllByRole('link', { name: '고치러 가기' });
    expect(links.map((a) => a.getAttribute('href'))).toEqual([
      `/projects/${PROJECT.id}/cleansing?row=3&column=xa1`,
      `/projects/${PROJECT.id}/cleansing?row=5&column=gender`,
    ]);
    expect(list.textContent).toContain('척도 밖 값');
    expect(list.textContent).toContain('결측');
    expect(loadWorkspace(PROJECT.id).sample).toBeUndefined();
    expect(screen.getByText('확정 전')).toBeTruthy();
  });

  it('확정: 위 막대에 N·해시, 4~9단계가 열린다', async () => {
    seed(IDS.merged, fx.changesMerged.body);
    renderApp(`/projects/${PROJECT.id}/demographics`);
    const nav = await screen.findByRole('navigation', { name: '단계' });
    await waitFor(() => expect(within(nav).getAllByText('잠김')).toHaveLength(6));
    fireEvent.click(await screen.findByRole('button', { name: '분석 표본 확정' }));
    await screen.findByText('분석 표본을 확정했습니다 (N = 319).');
    const ok = fx.confirmOk.body as Extract<typeof fx.confirmOk.body, { confirmed: true }>;
    expect(screen.getByTestId('topbar-n').textContent).toBe('N = 319');
    expect(screen.getByTestId('topbar-hash').textContent).toBe(ok.sample_hash.slice(0, 12));
    await waitFor(() => expect(within(nav).queryAllByText('잠김')).toHaveLength(0));
    expect(loadWorkspace(PROJECT.id).sample?.snapshotHash).toBe(ok.snapshot_hash);
    expect(
      within(nav)
        .getByRole('link', { name: /변수 매핑/ })
        .getAttribute('href'),
    ).toBe(`/projects/${PROJECT.id}/mapping`);
  });
});
