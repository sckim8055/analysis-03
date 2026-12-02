import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import type { ChangeRequest } from '../../api/types';
import { ko } from '../../i18n/ko';
import { fx2, IDS2, PROJECT2 } from '../../test/fixtures-f2';
import { fx6 } from '../../test/fixtures-f6';
import { f2Calls, useF2 } from '../../test/handlers-f2';
import { renderApp } from '../../test/render';
import { API, reply, server } from '../../test/server';

const upload = fx2.upload.body;
const P = `${API}/projects/${PROJECT2.id}`;

describe('1단계 업로드', () => {
  it('자료가 없으면 파일 놓기·구글 링크 양식, 2단계 이후는 잠김, 한도는 서버 메타', async () => {
    useF2({ workspace: fx2.wsEmpty });
    renderApp(`/projects/${PROJECT2.id}/upload`);
    expect(await screen.findByRole('heading', { name: '1단계 · 업로드' })).toBeTruthy();
    expect(screen.getByRole('button', { name: '파일 고르기' })).toBeTruthy();
    expect(screen.getByLabelText('공유 링크 ("링크가 있는 사용자 보기")')).toBeTruthy();
    // 한도 (서버 GET /meta: 파일 크기·행·열·셀 예산)
    expect((await screen.findByTestId('upload-limit')).textContent).toBe(
      ko.upload.limits('50 MB', '200,000', '1,000', '5,000,000'),
    );
    const nav = screen.getByRole('navigation', { name: '단계' });
    expect(within(nav).getAllByRole('link')).toHaveLength(1);
    expect(within(nav).getAllByText('잠김')).toHaveLength(8);
    expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe('0');
  });

  it('csv 를 고르면 인코딩 선택이 나오고, 올리면 서버 작업 상태·업로드 목록으로 구조·앞뒤 5행·제안 역할을 보여 준다', async () => {
    useF2({ workspace: fx2.wsEmpty });
    let encoding: string | null = null;
    server.use(
      http.post(`${P}/uploads`, async ({ request }) => {
        encoding = String((await request.formData()).get('encoding'));
        useF2({ workspace: fx2.wsUploaded }); // 서버가 새 원자료를 지금 스냅숏으로 삼음
        return reply(fx2.upload);
      }),
    );
    renderApp(`/projects/${PROJECT2.id}/upload`);
    await screen.findByTestId('upload-limit');
    fireEvent.change(screen.getByTestId('filedrop-input'), {
      target: { files: [new File(['a\n1\n'], 'syn.csv')] },
    });
    fireEvent.change(screen.getByLabelText('인코딩 (csv)'), { target: { value: 'cp949' } });
    fireEvent.click(screen.getByRole('button', { name: '올리기' }));
    expect(await screen.findByText('업로드했습니다.')).toBeTruthy();
    expect(encoding).toBe('cp949');
    await screen.findByRole('heading', { name: '자료 구조' });
    expect(screen.getByTestId('structure-n').textContent).toBe('320');
    expect(await screen.findByText(upload.upload.sha256)).toBeTruthy();
    expect(screen.getByText(upload.upload.original_name)).toBeTruthy();
    const first = await screen.findByRole('heading', { name: '앞 5행' });
    const firstTable = first.parentElement!.querySelector('table')!;
    expect(within(firstTable).getAllByRole('row')).toHaveLength(6);
    const last = screen.getByRole('heading', { name: '뒤 5행' }).parentElement!.querySelector('table')!;
    expect(within(last).getAllByRole('row').at(-1)!.textContent).toContain('320');
    // 역할 표: 서버 업로드 기록(GET P/uploads/{id})의 제안 값으로 채움 (F11: 같은 무늬 열은 묶음 한 줄)
    await waitFor(() =>
      expect((screen.getByLabelText('xa1–xa4 역할 (묶음 전체)') as HTMLSelectElement).value).toBe('item'),
    );
    fireEvent.click(screen.getByRole('button', { name: '모두 펼치기' }));
    expect((screen.getByLabelText('xa1 척도 최대') as HTMLInputElement).value).toBe('7');
    expect((screen.getByLabelText('gender 역할') as HTMLSelectElement).value).toBe('demographic');
    expect((screen.getByLabelText('id 역할') as HTMLSelectElement).value).toBe('other');
    // 브라우저 저장소에 작업 상태를 두지 않는다
    expect(window.localStorage.length).toBe(0);
  });

  it('변수명이 비었거나 겹치면 업로드를 막는 문제를 보여 준다', async () => {
    useF2({ workspace: fx2.wsEmpty });
    server.use(
      http.post(`${P}/uploads`, () =>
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
    renderApp(`/projects/${PROJECT2.id}/upload`);
    await screen.findByTestId('upload-limit');
    fireEvent.change(screen.getByTestId('filedrop-input'), {
      target: { files: [new File(['x'], 'bad.xlsx')] },
    });
    expect(screen.getByLabelText('시트 이름 (xlsx, 비우면 첫 시트)')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '올리기' }));
    const box = await screen.findByRole('alert');
    expect(within(box).getByText('업로드를 막는 문제')).toBeTruthy();
    expect(box.textContent).toContain('C열');
    expect(box.textContent).toContain('A열, D열');
  });

  it('역할 저장: 바뀐 것만 set_role·set_scale 로 보내고 서버에 1단계 완료 표시', async () => {
    useF2({ workspace: fx2.wsUploaded });
    renderApp(`/projects/${PROJECT2.id}/upload`);
    await waitFor(() =>
      expect((screen.getByLabelText('xa1–xa4 역할 (묶음 전체)') as HTMLSelectElement).value).toBe('item'),
    );
    fireEvent.click(screen.getByRole('button', { name: '모두 펼치기' }));
    const select = screen.getByLabelText('nrm1 역할');
    expect((screen.getByLabelText('xa1 역할') as HTMLSelectElement).value).toBe('item');
    fireEvent.change(select, { target: { value: 'item' } });
    fireEvent.click(screen.getByRole('button', { name: '역할 저장' }));
    // nrm1 을 문항으로 바꾸고 척도를 비우면 저장하지 않는다
    expect(await screen.findByText(/nrm1: 척도 최소·최대를/)).toBeTruthy();
    expect(f2Calls.changes).toHaveLength(0);
    fireEvent.change(select, { target: { value: 'other' } });
    fireEvent.click(screen.getByRole('button', { name: '역할 저장' }));
    await screen.findByText('열 역할을 저장했습니다.');
    expect(f2Calls.changes[0]!.sid).toBe(IDS2.raw);
    const ops = (f2Calls.changes[0]!.body as ChangeRequest).operations;
    expect(ops.filter((o) => o.op === 'set_role')).toHaveLength(28);
    expect(ops.filter((o) => o.op === 'set_scale')).toHaveLength(25);
    expect(f2Calls.workspacePut).toEqual([{ steps: { '1': { done: true } } }]);
    const nav = screen.getByRole('navigation', { name: '단계' });
    await waitFor(() => expect(within(nav).getAllByText('완료')).toHaveLength(1));
  });

  it('엑셀 내려받기, 서버에 업로드 기록이 없으면 그렇다고 알린다', async () => {
    useF2({ workspace: fx2.wsPutStep1 });
    let asked = false;
    server.use(
      http.get(`${P}/uploads`, () => HttpResponse.json({ uploads: [] })),
      http.get(`${P}/snapshots/:sid/export.xlsx`, () => {
        asked = true;
        return new HttpResponse(new Uint8Array([80, 75]), {
          headers: { 'Content-Disposition': 'attachment; filename="analysis03-step1.xlsx"' },
        });
      }),
    );
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    renderApp(`/projects/${PROJECT2.id}/upload`);
    fireEvent.click(await screen.findByRole('button', { name: '현재 스냅숏 엑셀 내려받기' }));
    await screen.findByText('엑셀 파일을 내려받았습니다.');
    expect(asked).toBe(true);
    expect(click).toHaveBeenCalledTimes(1);
    expect(
      screen.getByText('서버에 이 스냅숏의 업로드 기록이 없어 원본 파일 정보를 보여 줄 수 없습니다.'),
    ).toBeTruthy();
  });

  describe('비동기 업로드 (T-43: 202 → 상태 확인)', () => {
    const LONG = { timeout: 8000 };

    async function chooseAndSubmit(name = 'syn_a.sav') {
      renderApp(`/projects/${PROJECT2.id}/upload`);
      await screen.findByTestId('upload-limit');
      fireEvent.change(screen.getByTestId('filedrop-input'), { target: { files: [new File(['x'], name)] } });
      fireEvent.click(screen.getByRole('button', { name: '올리기' }));
    }

    it('202 이면 "파일을 읽는 중"과 서버 상태를 보이고, 끝나면(done) 자료 구조', async () => {
      useF2({ workspace: fx2.wsEmpty });
      const id = fx6.uploadAccepted.body.upload.id;
      let polls = 0;
      server.use(
        http.post(`${P}/uploads`, () => reply(fx6.uploadAccepted)),
        http.get(`${P}/uploads/:uid`, ({ params }) => {
          if (params.uid !== id) return undefined; // 다른 업로드는 F2 세트로
          polls += 1;
          if (polls === 1) return reply(fx6.uploadStatusPending);
          useF2({ workspace: fx2.wsUploaded }); // 서버가 읽기를 끝내고 새 원자료를 지금 스냅숏으로 삼음
          return reply(fx6.uploadStatusDone);
        }),
      );
      await chooseAndSubmit();
      const region = await screen.findByRole('region', { name: ko.upload.ingestTitle });
      expect(within(region).getByTestId('ingest-status').textContent).toBe(
        ko.upload.ingestStatus('syn_a.sav', ko.upload.ingestStates.queued!),
      );
      expect(within(region).getByRole('button', { name: ko.upload.cancelIngest })).toBeTruthy();
      expect(await screen.findByText('업로드했습니다.', undefined, LONG)).toBeTruthy();
      expect(polls).toBe(2);
      await screen.findByRole('heading', { name: '자료 구조' });
      expect(screen.getByTestId('structure-n').textContent).toBe('320');
      expect(screen.queryByRole('region', { name: ko.upload.ingestTitle })).toBeNull();
    });

    it('화면을 떠났다 돌아오면 서버 목록의 읽는 중(queued) 업로드를 다시 따라간다', async () => {
      useF2({ workspace: fx2.wsEmpty });
      const item = fx6.uploadAccepted.body.upload;
      expect(item.status).toBe('queued');
      server.use(
        http.get(`${P}/uploads`, () => HttpResponse.json({ uploads: [item] })),
        http.get(`${P}/uploads/:uid`, ({ params }) => {
          if (params.uid !== item.id) return undefined;
          useF2({ workspace: fx2.wsUploaded });
          return reply(fx6.uploadStatusDone);
        }),
      );
      renderApp(`/projects/${PROJECT2.id}/upload`);
      expect((await screen.findByTestId('ingest-status')).textContent).toBe(
        ko.upload.ingestStatus(item.original_name, ko.upload.ingestStates.queued!),
      );
      expect(await screen.findByText('업로드했습니다.', undefined, LONG)).toBeTruthy();
    });

    it('취소: POST jobs/{id}/cancel → 서버가 cancelled 로 바꾸면 취소 알림', async () => {
      useF2({ workspace: fx2.wsEmpty });
      const { upload, job_id } = fx6.uploadCancelAccepted.body;
      let cancelled = false;
      let cancelPath = '';
      server.use(
        http.post(`${P}/uploads`, () => reply(fx6.uploadCancelAccepted)),
        http.post(`${P}/jobs/:jid/cancel`, ({ params }) => {
          cancelPath = String(params.jid);
          cancelled = true;
          return reply(fx6.uploadCancelJob);
        }),
        http.get(`${P}/uploads/:uid`, ({ params }) =>
          params.uid !== upload.id
            ? undefined
            : cancelled
              ? reply(fx6.uploadStatusCancelled)
              : reply(fx6.uploadStatusPending),
        ),
      );
      await chooseAndSubmit();
      const cancel = await screen.findByRole('button', { name: ko.upload.cancelIngest });
      cancel.focus();
      expect(document.activeElement).toBe(cancel);
      fireEvent.click(cancel);
      expect(await screen.findByText(ko.upload.cancelled, undefined, LONG)).toBeTruthy();
      expect(cancelPath).toBe(job_id);
      const alert = await screen.findByRole('alert');
      expect(alert.textContent).toContain(ko.errors.cancelled);
      expect(alert.textContent).toContain('cancelled');
      expect(screen.queryByRole('region', { name: ko.upload.ingestTitle })).toBeNull();
    });

    it('읽기 실패(failed): 서버 오류 코드와 detail 의 행·열·셀 수로 한국어 문구 (셀 예산)', async () => {
      useF2({ workspace: fx2.wsEmpty });
      const id = fx6.uploadCellsAccepted.body.upload.id;
      server.use(
        http.post(`${P}/uploads`, () => reply(fx6.uploadCellsAccepted)),
        http.get(`${P}/uploads/:uid`, ({ params }) =>
          params.uid === id ? reply(fx6.uploadStatusFailed) : undefined,
        ),
      );
      await chooseAndSubmit('cells.csv');
      const alert = await screen.findByRole('alert', undefined, LONG);
      expect(alert.textContent).toContain(
        ko.errorUi.tooManyUploadCells('5,001', '1,000', '5,001,000', '5,000,000'),
      );
      expect(alert.textContent).toContain('too_many_cells');
      expect(alert.textContent).toContain(fx6.uploadStatusFailed.body.error!.message);
    });
  });

  describe('읽기 오류 (서버 422; T-43 의 새 코드)', () => {
    it.each([
      ['DOCTYPE 이 든 xlsx', 'doctype.xlsx', fx6.uploadDoctype, ko.errors.xlsx_parse_error!],
      ['열 1,001개', 'wide.csv', fx6.uploadTooManyColumns, ko.errorUi.tooManyColumns('1,001', '1,000')],
    ])('%s', async (_t, name, rec, text) => {
      useF2({ workspace: fx2.wsEmpty });
      server.use(http.post(`${P}/uploads`, () => reply(rec)));
      renderApp(`/projects/${PROJECT2.id}/upload`);
      await screen.findByTestId('upload-limit');
      fireEvent.change(screen.getByTestId('filedrop-input'), { target: { files: [new File(['x'], name)] } });
      fireEvent.click(screen.getByRole('button', { name: '올리기' }));
      const alert = await screen.findByRole('alert');
      expect(alert.textContent).toContain(text);
      expect(alert.textContent).toContain(rec.body.error.code);
      expect(alert.textContent).toContain(rec.body.error.message);
    });

    it('제어 문자가 든 변수명: 위치(control_characters)와 서버 메시지', async () => {
      useF2({ workspace: fx2.wsEmpty });
      server.use(http.post(`${P}/uploads`, () => reply(fx6.uploadHeaderControl)));
      renderApp(`/projects/${PROJECT2.id}/upload`);
      await screen.findByTestId('upload-limit');
      fireEvent.change(screen.getByTestId('filedrop-input'), {
        target: { files: [new File(['x'], 'ctl.csv')] },
      });
      fireEvent.click(screen.getByRole('button', { name: '올리기' }));
      const box = await screen.findByRole('alert');
      expect(within(box).getByText('업로드를 막는 문제')).toBeTruthy();
      expect(within(box).getByTestId('control-characters').textContent).toBe(`${ko.upload.controlNames}: 1`);
      expect(box.textContent).toContain(fx6.uploadHeaderControl.body.error.message);
      expect(box.textContent).toContain('invalid_header');
    });
  });
});
