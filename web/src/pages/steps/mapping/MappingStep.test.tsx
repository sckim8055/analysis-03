import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { MappingDoc } from '../../../api/types-analysis';
import { ko } from '../../../i18n/ko';
import { fx2, IDS2, PROJECT2 } from '../../../test/fixtures-f2';
import { f2Calls, useF2 } from '../../../test/handlers-f2';
import { renderApp } from '../../../test/render';

const url = `/projects/${PROJECT2.id}/mapping`;
const pool = () => screen.getByRole('region', { name: /매핑되지 않은 문항/ });
const count = () => screen.getByTestId('unmapped-count').textContent;
const chip = (name: string, within_: HTMLElement = document.body) =>
  within(within_).getByRole('button', { name }) as HTMLButtonElement;
const sub = (label: string) => screen.getByRole('region', { name: label });

async function openEmpty() {
  useF2({ workspace: fx2.wsRemarked });
  renderApp(url);
  await screen.findByRole('heading', { name: '4단계 · 변수 매핑' });
  await waitFor(() => expect(count()).toBe('25개'));
}

describe('4단계 변수 매핑', () => {
  it('네 열 보드(X·M·W/Z·Y) + COV, "모형에 쓰지 않음"은 접혀 있음; 풀에는 문항 열 25개', async () => {
    await openEmpty();
    for (const name of ['독립변수 (X)', '매개변수 (M)', '조절변수 (W/Z)', '종속변수 (Y)', '통제변수 (COV)'])
      expect(screen.getByRole('heading', { name })).toBeTruthy();
    const unused = screen.getByTestId('unused-column');
    expect(unused.tagName).toBe('DETAILS');
    expect(unused.hasAttribute('open')).toBe(false);
    expect(unused.textContent).toContain('모형에 쓰지 않음');
    expect(screen.queryByText('기타·집단 (G)')).toBeNull();
    expect(within(pool()).getAllByRole('button')).toHaveLength(25);
    // 저장된 매핑이 없으면 매핑표 내려받기 단추가 없다
    expect(screen.queryByRole('button', { name: ko.mapping.excelDownload })).toBeNull();
  });

  it('열 변수: 인구통계 열을 W·COV 로 → 저장(columns), 조절변수 종류·기준 집단은 서버 값; 매핑표 xlsx', async () => {
    useF2({ workspace: fx2.wsMapped, mappingDoc: fx2.mappingDoc, mappingPut: fx2.mappingPutColumns });
    renderApp(url);
    await screen.findByRole('article', { name: '변수 X' });
    const panel = screen.getByRole('region', { name: ko.mapping.colVarsTitle });
    fireEvent.change(within(panel).getByLabelText(ko.mapping.colVarType('gender')), {
      target: { value: 'W' },
    });
    fireEvent.change(within(panel).getByLabelText(ko.mapping.colVarType('agegrp')), {
      target: { value: 'COV' },
    });
    expect(within(screen.getByTestId('colvar-gender')).getByText(ko.mapping.colVarAfterSave)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '매핑 저장' }));
    await waitFor(() => expect(f2Calls.docPut).toHaveLength(1));
    const sent = f2Calls.docPut[0]!.body as MappingDoc;
    expect(sent.columns).toEqual([
      { kind: 'column', name: 'gender', label: null, type: 'W' },
      { kind: 'column', name: 'agegrp', label: null, type: 'COV' },
    ]);
    // 저장 뒤 서버가 정한 조절변수 종류 (gender 2 코드 → 이분형, agegrp 3 코드 → 다범주·기준 1)
    const cols = fx2.mappingDocColumns.body.body.columns!;
    const g = await screen.findByTestId('colvar-gender');
    await waitFor(() =>
      expect(within(g).getByText(ko.mapping.moderatorKinds[cols[0]!.derived!.moderator_kind]!)).toBeTruthy(),
    );
    const a = screen.getByTestId('colvar-agegrp');
    expect(within(a).getByText(ko.mapping.moderatorKinds[cols[1]!.derived!.moderator_kind]!)).toBeTruthy();
    expect(within(a).getByText(String(cols[1]!.derived!.reference_code))).toBeTruthy();
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    fireEvent.click(screen.getByRole('button', { name: ko.mapping.excelDownload }));
    expect(await screen.findByText(/analysis03-mapping-v\d+-.*\.xlsx/)).toBeTruthy();
  });

  it('자동 제안은 제안으로만 보이고, 적용해야 보드에 들어간다 (역문항은 코드북에서)', async () => {
    await openEmpty();
    fireEvent.click(screen.getByRole('button', { name: '자동 제안 보기' }));
    const panel = await screen.findByRole('region', { name: '자동 제안 (서버, 문항 이름 규칙)' });
    expect(panel.textContent).toContain('xa');
    expect(count()).toBe('25개'); // 아직 적용 안 함
    fireEvent.click(within(panel).getByRole('button', { name: '제안 적용' }));
    await screen.findByText('제안을 보드에 넣었습니다. 확인한 뒤 저장하세요.');
    expect(count()).toBe('0개');
    const xCol = screen.getByRole('region', { name: '독립변수 (X)' });
    expect(within(xCol).getByRole('article', { name: '변수 xa' })).toBeTruthy();
    const xa = sub('xa › xa');
    expect((within(xa).getByLabelText('xa3 역문항') as HTMLInputElement).checked).toBe(true);
    expect((within(xa).getByLabelText('xa1 역문항') as HTMLInputElement).checked).toBe(false);
    expect(
      within(screen.getByRole('region', { name: '매개변수 (M)' })).getByRole('article', { name: '변수 m' }),
    ).toBeTruthy();
    // m4 는 코드북에 역문항 표시가 없어 사용자가 켠다
    fireEvent.click(within(sub('m › m')).getByLabelText('m4 역문항'));
    fireEvent.click(screen.getByRole('button', { name: '매핑 저장' }));
    await screen.findByText('매핑을 저장했습니다 (버전 2).');
    const body = f2Calls.docPut[0]!.body as MappingDoc;
    expect(f2Calls.docPut[0]!.kind).toBe('mapping');
    expect(body.sample_snapshot_id).toBe(IDS2.merged);
    expect(body.variables.map((v) => [v.name, v.type, v.sub_factors.map((s) => s.name)])).toEqual([
      ['xa', 'independent', ['xa']],
      ['xb', 'independent', ['xb']],
      ['xc', 'independent', ['xc']],
      ['m', 'mediator', ['m']],
      ['w', 'moderator', ['w']],
      ['y', 'dependent', ['y']],
    ]);
    expect(body.variables[3]!.sub_factors[0]!.items.find((i) => i.name === 'm4')).toEqual({
      name: 'm4',
      reverse: true,
    });
  });

  it('키보드: 변수 추가(인라인 이름), 문항 고르기(Shift 범위), "이동" 메뉴로 옮기기, 빼기', async () => {
    await openEmpty();
    const xCol = screen.getByRole('region', { name: '독립변수 (X)' });
    fireEvent.click(within(xCol).getByRole('button', { name: '독립변수 (X)에 변수 추가' }));
    const name = within(xCol).getByLabelText('변수 이름');
    fireEvent.change(name, { target: { value: '   ' } });
    fireEvent.submit(name.closest('form')!);
    expect(within(xCol).getByText('이름을 입력하세요.')).toBeTruthy();
    fireEvent.change(name, { target: { value: 'X' } });
    fireEvent.keyDown(name, { key: 'Enter' });
    fireEvent.submit(name.closest('form')!);
    expect(within(xCol).getByRole('article', { name: '변수 X' })).toBeTruthy();
    // 문항 고르기: xa1 누르고 Shift+xa4 → xa1~xa4
    fireEvent.click(chip('xa1', pool()));
    fireEvent.click(chip('xa4', pool()), { shiftKey: true });
    expect(chip('xa2', pool()).getAttribute('aria-pressed')).toBe('true');
    const menuButton = screen.getByRole('button', { name: '선택한 문항 이동 (4)' });
    fireEvent.click(menuButton);
    const menu = screen.getByRole('menu', { name: '옮길 곳' });
    const items = within(menu).getAllByRole('menuitem');
    expect(items.map((i) => i.textContent)).toEqual(['X', '매핑되지 않은 문항 (빼기)']);
    await waitFor(() => expect(document.activeElement).toBe(items[0]));
    fireEvent.keyDown(menu, { key: 'ArrowDown' });
    await waitFor(() => expect(document.activeElement).toBe(items[1]));
    fireEvent.keyDown(menu, { key: 'ArrowUp' });
    await waitFor(() => expect(document.activeElement).toBe(items[0]));
    fireEvent.click(items[0]!);
    expect(count()).toBe('21개');
    const xBox = sub('X › X');
    expect(
      within(xBox)
        .getAllByRole('button')
        .filter((b) => b.className.includes('item-chip'))
        .map((b) => b.textContent),
    ).toEqual(['xa1', 'xa2', 'xa3', 'xa4']);
    expect(document.activeElement).toBe(screen.getByRole('button', { name: '선택한 문항 이동 (0)' }));
    // Esc 로 메뉴 닫기
    fireEvent.click(chip('xa2', xBox));
    fireEvent.click(screen.getByRole('button', { name: '선택한 문항 이동 (1)' }));
    fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' });
    expect(screen.queryByRole('menu')).toBeNull();
    // 빼기
    fireEvent.click(screen.getByRole('button', { name: '선택한 문항 이동 (1)' }));
    fireEvent.click(
      within(screen.getByRole('menu')).getByRole('menuitem', { name: '매핑되지 않은 문항 (빼기)' }),
    );
    expect(count()).toBe('22개');
  });

  it('하위요인 추가·이름 바꾸기·삭제, 변수 종류 바꾸기(열 이동)', async () => {
    useF2({ workspace: fx2.wsMapped, mappingDoc: fx2.mappingDoc, mappingVersions: fx2.mappingVersions });
    renderApp(url);
    const card = await screen.findByRole('article', { name: '변수 X' });
    await waitFor(() => expect(count()).toBe('0개'));
    fireEvent.click(within(card).getByRole('button', { name: 'X에 하위요인 추가' }));
    fireEvent.change(within(card).getByLabelText('하위요인 이름'), { target: { value: 'xd' } });
    fireEvent.click(within(card).getByRole('button', { name: '만들기' }));
    expect(sub('X › xd')).toBeTruthy();
    fireEvent.click(within(sub('X › xc')).getByRole('button', { name: 'xc 이름 바꾸기' }));
    fireEvent.change(within(card).getByLabelText('하위요인 이름'), { target: { value: 'xc2b' } });
    fireEvent.click(within(card).getByRole('button', { name: '저장' }));
    expect(sub('X › xc2b')).toBeTruthy();
    fireEvent.click(within(card).getByRole('button', { name: '하위요인 xc2b 삭제 (문항은 풀로)' }));
    expect(count()).toBe('3개');
    expect(screen.getByText('저장하지 않은 변경 있음')).toBeTruthy();
    // 카드 앞면에는 종류 고르기가 없다: 카드를 다른 열로 끌거나 (키보드) 카드 메뉴 "다른 열로 이동"
    const w = screen.getByRole('article', { name: '변수 W' });
    expect(within(w).queryByRole('combobox')).toBeNull();
    fireEvent.click(within(w).getByRole('button', { name: ko.mappingF7.cardMenu('W') }));
    const menu = within(w).getByRole('menu');
    expect(within(menu).queryByRole('menuitem', { name: ko.mappingF7.moveTo('조절 (W/Z)') })).toBeNull();
    fireEvent.click(within(menu).getByRole('menuitem', { name: ko.mappingF7.moveTo('통제 (COV)') }));
    expect(
      within(screen.getByRole('region', { name: '통제변수 (COV)' })).getByRole('article', { name: '변수 W' }),
    ).toBeTruthy();
    // 다시 "모형에 쓰지 않음" 으로 (접힌 열에 들어감)
    fireEvent.click(
      within(screen.getByRole('article', { name: '변수 W' })).getByRole('button', {
        name: ko.mappingF7.cardMenu('W'),
      }),
    );
    fireEvent.click(screen.getByRole('menuitem', { name: ko.mappingF7.moveTo('모형에 쓰지 않음') }));
    expect(screen.queryByRole('article', { name: '변수 W' })).toBeNull();
    expect(screen.getByTestId('unused-column').textContent).toContain(ko.mappingF7.unusedCount('1'));
  });

  it('서버 검사 오류는 해당 요소 옆에 (이름이 겹친 하위요인)', async () => {
    useF2({
      workspace: fx2.wsMapped,
      mappingDoc: fx2.mappingDoc,
      mappingVersions: fx2.mappingVersions,
      mappingPut: fx2.mappingErrorDuplicateScore,
    });
    renderApp(url);
    await screen.findByRole('article', { name: '변수 X' });
    fireEvent.click(screen.getByRole('button', { name: '매핑 저장' }));
    expect(await within(sub('X › xa')).findByText('변수·하위요인 이름이 겹칩니다')).toBeTruthy();
    expect(screen.getByText('서버가 매핑을 받아들이지 않았습니다. 표시한 곳을 고치세요.')).toBeTruthy();
  });

  it('서버 오류 중 요소에 붙일 수 없는 것은 코드와 함께 아래에', async () => {
    useF2({ workspace: fx2.wsMapped, mappingDoc: fx2.mappingDoc, mappingPut: fx2.mappingErrorNotItem });
    renderApp(url);
    await screen.findByRole('article', { name: '변수 X' });
    fireEvent.click(screen.getByRole('button', { name: '매핑 저장' }));
    expect(await screen.findByText('gender: 문항(척도가 정해진 문항 역할) 열이 아닙니다')).toBeTruthy();
    expect(screen.getByText('not_item')).toBeTruthy();
  });

  it('한 문항이 두 곳에 있으면 서버가 거부(422 item_mapped_twice): 문항과 서버가 찾은 자리를 보인다', async () => {
    useF2({ workspace: fx2.wsMapped, mappingDoc: fx2.mappingDoc, mappingPut: fx2.mappingPutDuplicateItem });
    renderApp(url);
    await screen.findByRole('article', { name: '변수 X' });
    fireEvent.click(screen.getByRole('button', { name: '매핑 저장' }));
    const text = '한 문항이 두 곳에 들어 있습니다 (한 곳에서 빼세요): X/xa, X2/X2';
    expect(await screen.findByText(`xa1: ${text}`)).toBeTruthy();
    expect(within(sub('X › xa')).getByText(text)).toBeTruthy();
    expect(f2Calls.docPut).toHaveLength(1);
  });

  it('열 변수: 3단계 병합으로 만든 열은 원래 열을 알려 준다 (서버 derived_columns)', async () => {
    useF2({ workspace: fx2.wsMapped, mappingDoc: fx2.mappingDoc });
    renderApp(url);
    await screen.findByRole('article', { name: '변수 X' });
    const head = fx2.snapshotMerged.body;
    expect(head.derived_columns).toEqual([{ column: 'region_r', source: 'region', seq: expect.any(Number) }]);
    expect(screen.getByTestId('colvar-derived-region_r').textContent).toBe(
      ko.mappingF7.derivedFrom('region'),
    );
    expect(screen.queryByTestId('colvar-derived-region')).toBeNull();
  });

  it('버전 기록: 옛 버전을 보드에 불러온다 (저장 전)', async () => {
    useF2({ workspace: fx2.wsMapped, mappingDoc: fx2.mappingDoc, mappingVersions: fx2.mappingVersions });
    renderApp(url);
    await screen.findByRole('article', { name: '변수 W' });
    const versions = () => screen.getByRole('region', { name: '버전 기록' });
    await waitFor(() =>
      expect(
        within(versions())
          .getAllByRole('listitem')
          .map((li) => li.querySelector('strong')?.textContent),
      ).toEqual(['버전 2', '버전 1']),
    );
    fireEvent.click(within(versions()).getByRole('button', { name: '버전 1 불러오기' }));
    await screen.findByText('버전 1 를 보드에 불러왔습니다 (아직 저장하지 않음).');
    expect(screen.queryByRole('article', { name: '변수 W' })).toBeNull();
    expect(count()).toBe('4개');
  });
});
