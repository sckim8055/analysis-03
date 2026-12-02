// F11 (2): 열 역할 묶음 표 — 묶음 줄, 묶음 전체 적용, 펼치기·접기, 일부 다름, 역할 거르기, 수 요약, 저장 내용,
// 열 500개 (접힌 묶음의 열 줄은 그리지 않음), 열이 많으면 미리보기를 접어 둠.
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { http, HttpResponse, type JsonBodyType } from 'msw';
import { describe, expect, it } from 'vitest';
import type { ChangeRequest, Codebook, SnapshotDetail } from '../../../api/types';
import { ko } from '../../../i18n/ko';
import { fx2, IDS2, PROJECT2 } from '../../../test/fixtures-f2';
import { f2Calls, useF2 } from '../../../test/handlers-f2';
import { renderApp } from '../../../test/render';
import { API, server } from '../../../test/server';

const t = ko.f11.roles;
const P = `${API}/projects/${PROJECT2.id}`;
const groupSelect = (range: string) =>
  screen.getByLabelText(t.groupField(range, ko.upload.role)) as HTMLSelectElement;
const groupMax = (range: string) =>
  screen.getByLabelText(t.groupField(range, ko.upload.scaleMax)) as HTMLInputElement;

async function openRoles() {
  useF2({ workspace: fx2.wsUploaded });
  renderApp(`/projects/${PROJECT2.id}/upload`);
  // 제안(GET uploads/{id})이 온 뒤의 표
  await waitFor(() => expect(groupSelect('xa1–xa4').value).toBe('item'));
  return screen.getByRole('region', { name: ko.upload.rolesTitle });
}

describe('F11 열 역할 묶음 표', () => {
  it('같은 무늬·같은 제안의 이웃 열은 접힌 묶음 한 줄, 낱 열은 그대로; 수 요약', async () => {
    const region = await openRoles();
    const xa = within(region).getByTestId('role-group-xa1');
    expect(within(xa).getByText(t.groupSummary('xa1–xa4', '4', '문항', '1–7'))).toBeTruthy();
    expect(within(region).getByTestId('role-group-nrm1').textContent).toContain(
      t.groupSummary('nrm1–nrm3', '3', '분석 제외', ''),
    );
    // 접힌 묶음의 열 줄은 없음, 낱 열(id, gender …)은 있음
    expect(screen.queryByLabelText('xa1 역할')).toBeNull();
    expect((screen.getByLabelText('gender 역할') as HTMLSelectElement).value).toBe('demographic');
    expect((screen.getByLabelText('id 역할') as HTMLSelectElement).value).toBe('other');
    expect(screen.getByTestId('role-counts').textContent).toBe('문항 25 · 인구통계 3 · 분석 제외 4');
    // 묶음 7개 (xa, xb, xc, m, w, y, nrm) + 낱 열 4개 (id, gender, agegrp, region)
    expect(within(region).getAllByRole('button', { expanded: false })).toHaveLength(7);
  });

  it('펼치기 단추는 키보드로 닿는 단추 (aria-expanded), 모두 펼치기·접기', async () => {
    await openRoles();
    const toggle = screen.getByRole('button', { name: t.expand('xa1–xa4') });
    expect(toggle.tagName).toBe('BUTTON');
    toggle.focus();
    expect(document.activeElement).toBe(toggle);
    fireEvent.click(toggle);
    expect(screen.getByRole('button', { name: t.collapse('xa1–xa4') }).getAttribute('aria-expanded')).toBe(
      'true',
    );
    expect(screen.getByLabelText('xa3 역할')).toBeTruthy();
    expect(screen.queryByLabelText('xb1 역할')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: t.expandAll }));
    expect(screen.getByLabelText('xb1 역할')).toBeTruthy();
    expect(screen.getByLabelText('nrm2 역할')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: t.collapseAll }));
    expect(screen.queryByLabelText('xa1 역할')).toBeNull();
  });

  it('묶음 줄에서 고르면 묶음 전체에 적용; 한 열을 따로 고치면 "일부 다름" 이고 접어도 그 열은 보인다', async () => {
    await openRoles();
    fireEvent.change(groupMax('xa1–xa4'), { target: { value: '5' } });
    fireEvent.click(screen.getByRole('button', { name: t.expand('xa1–xa4') }));
    for (const c of ['xa1', 'xa2', 'xa3', 'xa4'])
      expect((screen.getByLabelText(`${c} ${ko.upload.scaleMax}`) as HTMLInputElement).value).toBe('5');
    fireEvent.change(screen.getByLabelText(`xa2 ${ko.upload.scaleMax}`), { target: { value: '7' } });
    const xa = screen.getByTestId('role-group-xa1');
    expect(within(xa).getByText(t.mixed('1'))).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: t.collapse('xa1–xa4') }));
    expect(screen.getByLabelText('xa2 역할')).toBeTruthy();
    expect(screen.queryByLabelText('xa1 역할')).toBeNull();
    // 묶음 역할을 바꾸면 수 요약도 바뀐다
    fireEvent.change(groupSelect('y1–y5'), { target: { value: 'other' } });
    expect(screen.getByTestId('role-counts').textContent).toBe('문항 20 · 인구통계 3 · 분석 제외 9');
    expect(groupMax('y1–y5').disabled).toBe(true);
  });

  it('역할로 거르기: 그 역할의 낱 열·묶음만', async () => {
    const region = await openRoles();
    fireEvent.change(screen.getByLabelText(t.filter), { target: { value: 'demographic' } });
    expect(screen.getByLabelText('gender 역할')).toBeTruthy();
    expect(screen.queryByLabelText('id 역할')).toBeNull();
    expect(within(region).queryByTestId('role-group-xa1')).toBeNull();
    fireEvent.change(screen.getByLabelText(t.filter), { target: { value: 'other' } });
    expect(within(region).getByTestId('role-group-nrm1')).toBeTruthy();
    expect(screen.queryByLabelText('gender 역할')).toBeNull();
  });

  it('저장은 예전과 같이 열마다 set_role·set_scale (묶음은 화면 표시만)', async () => {
    await openRoles();
    fireEvent.change(groupSelect('nrm1–nrm3'), { target: { value: 'demographic' } });
    fireEvent.click(screen.getByRole('button', { name: ko.upload.saveRoles }));
    await screen.findByText(ko.upload.rolesSaved);
    expect(f2Calls.changes[0]!.sid).toBe(IDS2.raw);
    const ops = (f2Calls.changes[0]!.body as ChangeRequest).operations;
    const roles = Object.fromEntries(
      ops.filter((o) => o.op === 'set_role').map((o) => [String(o.params?.column), o.params?.role]),
    );
    expect(roles.nrm1).toBe('demographic');
    expect(roles.nrm2).toBe('demographic');
    expect(roles.nrm3).toBe('demographic');
    expect(ops.filter((o) => o.op === 'set_role')).toHaveLength(31);
    expect(ops.filter((o) => o.op === 'set_scale')).toHaveLength(25);
  });

  it('열 500개: 묶음 50줄만 그리고, 미리보기 표는 접어 둔다', async () => {
    const raw = fx2.snapshotRaw.body;
    const columns: string[] = [];
    const codebook: Codebook = {};
    const base = raw.codebook.xa1!;
    for (let p = 0; p < 50; p += 1)
      for (let i = 1; i <= 10; i += 1) {
        const c = `s${String(p)}_${String(i).padStart(2, '0')}`;
        columns.push(c);
        codebook[c] = { ...base, role: 'item', scale_min: 1, scale_max: 5 };
      }
    const big: SnapshotDetail = { ...raw, columns, codebook };
    useF2({ workspace: fx2.wsUploaded });
    server.use(
      http.get(`${P}/snapshots/:sid`, () => HttpResponse.json(big as unknown as JsonBodyType)),
      http.get(`${P}/uploads/:uid`, () => HttpResponse.json({}, { status: 404 })),
    );
    const start = performance.now();
    renderApp(`/projects/${PROJECT2.id}/upload`);
    const region = await screen.findByRole('region', { name: ko.upload.rolesTitle }, { timeout: 5000 });
    await waitFor(() => expect(within(region).getAllByTestId(/^role-group-/)).toHaveLength(50));
    expect(within(region).getAllByRole('combobox')).toHaveLength(51); // 묶음 50 + 거르기 1
    expect(screen.getByTestId('role-counts').textContent).toBe('문항 500 · 인구통계 0 · 분석 제외 0');
    const preview = screen.getByTestId('preview-collapse');
    expect(preview.tagName).toBe('DETAILS');
    expect(preview.hasAttribute('open')).toBe(false);
    expect(within(preview).getByText(t.previewSummary('500'))).toBeTruthy();
    // 모두 펼쳐도 그려진다 (jsdom 에서도 몇 초 안)
    fireEvent.click(screen.getByRole('button', { name: t.expandAll }));
    expect(within(region).getAllByRole('combobox')).toHaveLength(551);
    expect(performance.now() - start).toBeLessThan(15000);
  });
});
