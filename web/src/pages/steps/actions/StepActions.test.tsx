// F11 (3): 단계 이동 막대 — 9단계 모두 같은 막대, 저장하지 않은 변경 표시, 저장(바뀐 것이 없으면 꺼짐)·Ctrl+S,
// 다음 단계(먼저 저장)·이전, 잠긴 다음 단계는 이유 풍선, Alt+→/← (글자 입력 중에는 아님), 떠날 때 한 번 묻기.
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse, type JsonBodyType } from 'msw';
import { beforeAll, describe, expect, it } from 'vitest';
import { ko } from '../../../i18n/ko';
import { fx2, PROJECT2 } from '../../../test/fixtures-f2';
import { f2Calls, useF2 } from '../../../test/handlers-f2';
import { renderApp } from '../../../test/render';
import { STEP_ROUTES } from '../../../routes';
import { PROJECT, type Recorded } from '../../../test/fixtures';
import { fx67 } from '../../../test/fixtures-model';
import { API, reply, server } from '../../../test/server';
import { installFlowStubs } from '../model/testSupport';

beforeAll(installFlowStubs);

const t = ko.f11.actions;
const groupField = (range: string, field: string) => ko.f11.roles.groupField(range, field);

async function openUpload() {
  useF2({ workspace: fx2.wsUploaded });
  renderApp(`/projects/${PROJECT2.id}/upload`);
  // 제안(GET uploads/{id})이 온 뒤의 역할 표
  await waitFor(() =>
    expect((screen.getByLabelText(groupField('xa1–xa4', ko.upload.role)) as HTMLSelectElement).value).toBe(
      'item',
    ),
  );
  return screen.getByTestId('step-action-bar');
}

const nextButton = () => screen.getByTestId('sab-next');

describe('F11 단계 이동 막대', () => {
  it('9단계 모두 같은 막대 (단계 제목; 1단계에는 이전 없음, 9단계에는 다음 없음)', async () => {
    for (const r of STEP_ROUTES) {
      useF2({ workspace: fx2.wsConfirmed });
      const { unmount } = renderApp(`/projects/${PROJECT2.id}/${r.path}`);
      const bar = await screen.findByTestId('step-action-bar');
      expect(within(bar).getByText(t.title(String(r.n), ko.steps.names[r.n - 1]!))).toBeTruthy();
      expect(within(bar).queryByRole('button', { name: t.prev }) !== null).toBe(r.n > 1);
      expect(within(bar).queryByTestId('sab-next') !== null).toBe(r.n < 9);
      unmount();
    }
  });

  it('1단계: 저장 전 제안은 "저장하지 않은 변경", Ctrl+S 로 저장 (아래 단추와 같은 처리)', async () => {
    const bar = await openUpload();
    expect(within(bar).getByTestId('sab-dirty').textContent).toContain(t.unsaved);
    const save = within(bar).getByRole('button', { name: t.save }) as HTMLButtonElement;
    expect(save.disabled).toBe(false);
    expect(save.getAttribute('aria-keyshortcuts')).toBe('Control+S');
    fireEvent.keyDown(window, { key: 's', ctrlKey: true });
    await screen.findByText(ko.upload.rolesSaved);
    expect(f2Calls.changes).toHaveLength(1);
    expect(f2Calls.workspacePut).toEqual([{ steps: { '1': { done: true } } }]);
  });

  it('다음 단계 →: 바뀐 것이 있으면 먼저 저장하고 이동', async () => {
    await openUpload();
    fireEvent.click(nextButton());
    await screen.findByRole('heading', { level: 1, name: '2단계 · 클린징' });
    expect(f2Calls.changes).toHaveLength(1);
  });

  it('저장이 실패하면(척도 오류) 이동하지 않는다', async () => {
    await openUpload();
    fireEvent.change(screen.getByLabelText(groupField('nrm1–nrm3', ko.upload.role)), {
      target: { value: 'item' },
    });
    fireEvent.click(nextButton());
    expect(await screen.findByText(/nrm1: 척도 최소·최대를/)).toBeTruthy();
    expect(await screen.findByText(t.saveFailed)).toBeTruthy();
    expect(screen.getByRole('heading', { level: 1, name: ko.upload.title })).toBeTruthy();
    expect(f2Calls.changes).toHaveLength(0);
  });

  it('왼쪽 단계 목록으로 떠나면 한 번 묻는다: 취소 / 버리고 이동 (저장하지 않음)', async () => {
    await openUpload();
    const nav = screen.getByRole('navigation', { name: '단계' });
    fireEvent.click(within(nav).getByRole('link', { name: /클린징/ }));
    const dialog = await screen.findByRole('dialog', { name: t.leaveTitle });
    expect(within(dialog).getByRole('button', { name: t.saveAndGo })).toBeTruthy();
    fireEvent.click(within(dialog).getByRole('button', { name: t.cancel }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByRole('heading', { level: 1, name: ko.upload.title })).toBeTruthy();
    fireEvent.click(within(nav).getByRole('link', { name: /클린징/ }));
    fireEvent.click(
      within(await screen.findByRole('dialog', { name: t.leaveTitle })).getByRole('button', {
        name: t.discardAndGo,
      }),
    );
    await screen.findByRole('heading', { level: 1, name: '2단계 · 클린징' });
    expect(f2Calls.changes).toHaveLength(0);
  });

  it('떠날 때 "저장하고 이동" 은 저장한 뒤 이동', async () => {
    await openUpload();
    const nav = screen.getByRole('navigation', { name: '단계' });
    fireEvent.click(within(nav).getByRole('link', { name: /클린징/ }));
    fireEvent.click(
      within(await screen.findByRole('dialog', { name: t.leaveTitle })).getByRole('button', {
        name: t.saveAndGo,
      }),
    );
    await screen.findByRole('heading', { level: 1, name: '2단계 · 클린징' });
    expect(f2Calls.changes).toHaveLength(1);
  });

  it('Alt+→ / Alt+←: 글자 입력 칸 안에서는 쓰지 않고, 밖에서는 다음·이전 단계 (바뀐 것이 없을 때 바로)', async () => {
    useF2({ workspace: fx2.wsUploaded });
    renderApp(`/projects/${PROJECT2.id}/cleansing`);
    await screen.findByRole('heading', { level: 1, name: '2단계 · 클린징' });
    const input = document.createElement('input');
    document.body.appendChild(input);
    fireEvent.keyDown(input, { key: 'ArrowRight', altKey: true });
    expect(screen.getByRole('heading', { level: 1, name: '2단계 · 클린징' })).toBeTruthy();
    input.remove();
    fireEvent.keyDown(window, { key: 'ArrowLeft', altKey: true });
    await screen.findByRole('heading', { level: 1, name: ko.upload.title });
    // 1단계는 저장 전 제안이 있어 Alt+→ 는 먼저 저장하고 다음 단계로
    await waitFor(() =>
      expect((screen.getByLabelText(groupField('xa1–xa4', ko.upload.role)) as HTMLSelectElement).value).toBe(
        'item',
      ),
    );
    fireEvent.keyDown(window, { key: 'ArrowRight', altKey: true });
    await screen.findByRole('heading', { level: 1, name: '2단계 · 클린징' });
    expect(f2Calls.changes).toHaveLength(1);
  });

  it('다음 단계가 잠겼으면 다음 단추는 꺼지고(키보드로 닿음) 이유 풍선을 보인다; 저장할 것이 없는 단계엔 저장 단추 없음', async () => {
    useF2({ workspace: fx2.wsUploaded });
    renderApp(`/projects/${PROJECT2.id}/demographics`);
    const bar = await screen.findByTestId('step-action-bar');
    const next = within(bar).getByTestId('sab-next');
    expect(next.getAttribute('aria-disabled')).toBe('true');
    const tip = screen.getByRole('tooltip');
    expect(next.getAttribute('aria-describedby')).toBe(tip.id);
    expect(tip.textContent).toBe(t.nextLocked(ko.steps.names[3]!));
    fireEvent.click(next);
    expect(screen.getByRole('heading', { level: 1, name: /인구통계/ })).toBeTruthy();
    expect(within(bar).queryByRole('button', { name: t.save })).toBeNull();
    expect(within(bar).queryByTestId('sab-dirty')).toBeNull();
  });

  it('6단계(연구모형): 변수를 놓으면 저장하지 않은 변경, 막대의 저장(Ctrl+S)은 아래 저장과 같은 PUT; 저장 실패면 다음 단계로 가지 않음', async () => {
    const puts: unknown[] = [];
    const r = (x: Recorded<unknown>) => reply(x as Recorded<JsonBodyType>);
    server.use(
      http.get(`${API}/templates`, () => r(fx67.templates)),
      http.get(`${API}/projects/:pid/docs/mapping`, () => HttpResponse.json(fx67.docMapping.body)),
      http.get(`${API}/projects/:pid/docs/model`, () => r(fx67.docModelMissing)),
      http.post(`${API}/projects/:pid/model/match`, () => r(fx67.matchNoMatch)),
      http.put(`${API}/projects/:pid/docs/model`, async ({ request }) => {
        puts.push(await request.json());
        return r(fx67.putModelInvalid);
      }),
    );
    renderApp(`/projects/${PROJECT.id}/model`);
    await screen.findByRole('heading', { level: 1, name: '연구모형' });
    const bar = screen.getByTestId('step-action-bar');
    const save = () => within(bar).getByRole('button', { name: t.save }) as HTMLButtonElement;
    fireEvent.click(await screen.findByRole('button', { name: '신뢰성 (xab) 캔버스에 놓기' }));
    await waitFor(() => expect(save().disabled).toBe(false));
    expect(within(bar).getByTestId('sab-dirty')).toBeTruthy();
    fireEvent.keyDown(window, { key: 's', ctrlKey: true });
    await waitFor(() => expect(puts).toHaveLength(1));
    // 서버가 거절 → 그대로 바뀐 상태, 다음 단계 → 는 다시 저장을 시도하고 실패하면 머묾
    fireEvent.click(within(bar).getByTestId('sab-next'));
    await waitFor(() => expect(puts).toHaveLength(2));
    expect(await screen.findByText(t.saveFailed)).toBeTruthy();
    expect(screen.getByRole('heading', { level: 1, name: '연구모형' })).toBeTruthy();
  });
});
