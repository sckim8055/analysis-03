import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import type { ChangeRequest } from '../../api/types';
import { fx, IDS, PROJECT } from '../../test/fixtures';
import { renderApp, seedWorkspace } from '../../test/render';
import { API, reply, server } from '../../test/server';
import { loadWorkspace } from '../../lib/workspace';

const upload = fx.upload.body;

function emptyProject() {
  let list: typeof fx.snapshotsList.body.snapshots = [];
  server.use(
    http.get(`${API}/projects/:pid/snapshots`, () => HttpResponse.json({ snapshots: list })),
    http.post(`${API}/projects/:pid/uploads`, () => {
      list = [upload.snapshot];
      return reply(fx.upload);
    }),
  );
}

describe('1단계 업로드', () => {
  it('자료가 없으면 파일 놓기·구글 링크 양식, 2단계 이후는 잠김', async () => {
    emptyProject();
    renderApp(`/projects/${PROJECT.id}/upload`);
    expect(await screen.findByRole('heading', { name: '1단계 · 업로드' })).toBeTruthy();
    expect(screen.getByRole('button', { name: '파일 고르기' })).toBeTruthy();
    expect(screen.getByLabelText('공유 링크 ("링크가 있는 사용자 보기")')).toBeTruthy();
    const nav = screen.getByRole('navigation', { name: '단계' });
    expect(within(nav).getAllByRole('link')).toHaveLength(1);
    expect(within(nav).getAllByText('잠김')).toHaveLength(8);
    expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe('0');
  });

  it('csv 를 고르면 인코딩 선택이 나오고, 올리면 구조·앞뒤 5행·제안된 역할을 보여 준다', async () => {
    emptyProject();
    let encoding: string | null = null;
    server.use(
      http.post(`${API}/projects/:pid/uploads`, async ({ request }) => {
        encoding = String((await request.formData()).get('encoding'));
        return reply(fx.upload);
      }),
    );
    renderApp(`/projects/${PROJECT.id}/upload`);
    await screen.findByRole('heading', { name: '1단계 · 업로드' });
    fireEvent.change(screen.getByTestId('filedrop-input'), {
      target: { files: [new File(['a\n1\n'], 'syn.csv')] },
    });
    fireEvent.change(screen.getByLabelText('인코딩 (csv)'), { target: { value: 'cp949' } });
    // 업로드 후 서버 목록에 원자료가 생긴다
    server.use(
      http.get(`${API}/projects/:pid/snapshots`, () => HttpResponse.json({ snapshots: [upload.snapshot] })),
    );
    fireEvent.click(screen.getByRole('button', { name: '올리기' }));
    expect(await screen.findByText('업로드했습니다.')).toBeTruthy();
    expect(encoding).toBe('cp949');
    await screen.findByRole('heading', { name: '자료 구조' });
    expect(screen.getByTestId('structure-n').textContent).toBe('320');
    expect(screen.getByText(upload.upload.sha256)).toBeTruthy();
    expect(screen.getByText(upload.upload.original_name)).toBeTruthy();
    const first = await screen.findByRole('heading', { name: '앞 5행' });
    const firstTable = first.parentElement!.querySelector('table')!;
    expect(within(firstTable).getAllByRole('row')).toHaveLength(6);
    const last = screen.getByRole('heading', { name: '뒤 5행' }).parentElement!.querySelector('table')!;
    expect(within(last).getAllByRole('row').at(-1)!.textContent).toContain('320');
    // 역할 표: 제안 값으로 채움
    expect((screen.getByLabelText('xa1 역할') as HTMLSelectElement).value).toBe('item');
    expect((screen.getByLabelText('xa1 척도 최대') as HTMLInputElement).value).toBe('7');
    expect((screen.getByLabelText('gender 역할') as HTMLSelectElement).value).toBe('demographic');
    expect((screen.getByLabelText('id 역할') as HTMLSelectElement).value).toBe('other');
    expect(loadWorkspace(PROJECT.id).upload?.sha256).toBe(upload.upload.sha256);
  });

  it('변수명이 비었거나 겹치면 업로드를 막는 문제를 보여 준다', async () => {
    emptyProject();
    server.use(
      http.post(`${API}/projects/:pid/uploads`, () =>
        HttpResponse.json(
          {
            error: {
              code: 'invalid_header',
              message: '열 이름이 비었거나 겹침 (자동으로 바꾸지 않음)',
              detail: { empty: ['C열'], duplicates: { q1: ['A열', 'D열'] } },
            },
          },
          { status: 422 },
        ),
      ),
    );
    renderApp(`/projects/${PROJECT.id}/upload`);
    await screen.findByRole('heading', { name: '1단계 · 업로드' });
    fireEvent.change(screen.getByTestId('filedrop-input'), {
      target: { files: [new File(['x'], 'bad.xlsx')] },
    });
    expect(screen.getByLabelText('시트 이름 (xlsx, 비우면 첫 시트)')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '올리기' }));
    const box = await screen.findByRole('alert');
    expect(within(box).getByText('업로드를 막는 문제')).toBeTruthy();
    expect(box.textContent).toContain('C열');
    expect(box.textContent).toContain('q1');
    expect(box.textContent).toContain('A열, D열');
  });

  it('역할 저장: 바뀐 것만 set_role·set_scale 로 보내고 1단계 완료', async () => {
    seedWorkspace(PROJECT.id, {
      headSnapshotId: IDS.raw,
      upload: { ...upload.upload, encoding: upload.encoding, baseSnapshotId: IDS.raw },
      suggestedRoles: upload.structure.suggested_roles,
    });
    let sent: ChangeRequest | null = null;
    let target = '';
    server.use(
      http.post(`${API}/projects/:pid/snapshots/:sid/changes`, async ({ request, params }) => {
        sent = (await request.json()) as ChangeRequest;
        target = String(params.sid);
        return reply(fx.changesRoles);
      }),
    );
    renderApp(`/projects/${PROJECT.id}/upload`);
    const select = await screen.findByLabelText('nrm1 역할');
    fireEvent.change(select, { target: { value: 'item' } });
    fireEvent.click(screen.getByRole('button', { name: '역할 저장' }));
    // nrm1 을 문항으로 바꾸고 척도를 비우면 저장하지 않는다
    expect(await screen.findByText(/nrm1: 척도 최소·최대를/)).toBeTruthy();
    expect(sent).toBeNull();
    fireEvent.change(select, { target: { value: 'other' } });
    fireEvent.click(screen.getByRole('button', { name: '역할 저장' }));
    await screen.findByText('열 역할을 저장했습니다.');
    expect(target).toBe(IDS.raw);
    const ops = sent!.operations;
    // 기타(id, nrm1~3)는 원자료의 기본 역할과 같아 보내지 않는다: 문항 25 + 인구통계 3
    expect(ops.filter((o) => o.op === 'set_role')).toHaveLength(28);
    expect(ops.filter((o) => o.op === 'set_scale')).toHaveLength(25);
    expect(ops.find((o) => o.op === 'set_scale' && o.params?.column === 'xa1')?.params).toEqual({
      column: 'xa1',
      scale_min: 1,
      scale_max: 7,
    });
    await waitFor(() =>
      expect(loadWorkspace(PROJECT.id).marks[1]?.nOps).toBe(fx.snapshotRoles.body.changes.length),
    );
    expect(loadWorkspace(PROJECT.id).headSnapshotId).toBe(IDS.roles);
    const nav = screen.getByRole('navigation', { name: '단계' });
    await waitFor(() => expect(within(nav).getByText('완료')).toBeTruthy());
  });

  it('엑셀 내려받기', async () => {
    seedWorkspace(PROJECT.id, { headSnapshotId: IDS.roles });
    let asked = false;
    server.use(
      http.get(`${API}/projects/:pid/snapshots/:sid/export.xlsx`, () => {
        asked = true;
        return new HttpResponse(new Uint8Array([80, 75]), {
          headers: { 'Content-Disposition': 'attachment; filename="analysis03-step1.xlsx"' },
        });
      }),
    );
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    renderApp(`/projects/${PROJECT.id}/upload`);
    fireEvent.click(await screen.findByRole('button', { name: '현재 스냅숏 엑셀 내려받기' }));
    await screen.findByText('엑셀 파일을 내려받았습니다.');
    expect(asked).toBe(true);
    expect(click).toHaveBeenCalledTimes(1);
    expect(
      screen.getByText('이 브라우저에서 올린 기록이 없어 원본 파일 정보를 보여 줄 수 없습니다.'),
    ).toBeTruthy();
  });
});
