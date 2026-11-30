import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { MeasurementDocIn, SubmitResult } from '../../../api/types-analysis';
import { fx2, IDS2, PROJECT2 } from '../../../test/fixtures-f2';
import { f2Calls, useF2 } from '../../../test/handlers-f2';
import { renderApp } from '../../../test/render';
import { ko } from '../../../i18n/ko';

const url = `/projects/${PROJECT2.id}/measurement`;
const LONG = { timeout: 6000 };
const runId = (rec: { body: unknown }) => (rec.body as SubmitResult).run_id;
const group = (label: string) => screen.getByRole('region', { name: label });
const chipOf = (item: string) => screen.getByRole('button', { name: ko.measurementF7.excludeItem(item) });

function mapped() {
  useF2({ workspace: fx2.wsMapped, mappingDoc: fx2.mappingDoc, mappingVersions: fx2.mappingVersions });
}

async function waitAllTables() {
  await waitFor(() => expect(screen.getAllByText('KMO 와 Bartlett 의 검정')).toHaveLength(4), LONG);
  await waitFor(() => expect(screen.getAllByText('신뢰도 통계')).toHaveLength(7), LONG);
}

describe('5단계 요인분석·신뢰도', () => {
  it('확정 전 작업 상태: 설정을 바꾸면 서버(measurement_draft)에 두고, 다시 열면 이어 간다', async () => {
    mapped();
    renderApp(url);
    await waitAllTables();
    expect(f2Calls.docPut.filter((p) => p.kind === 'measurement_draft')).toHaveLength(0); // 처음 상태는 보내지 않음
    fireEvent.click(chipOf('xc3'));
    await waitFor(() => expect(f2Calls.docPut.some((p) => p.kind === 'measurement_draft')).toBe(true), LONG);
    const sent = f2Calls.docPut.find((p) => p.kind === 'measurement_draft')!.body as {
      excluded: { item: string }[];
      mapping_version: number;
    };
    expect(sent.excluded.map((e) => e.item)).toEqual(['xc3']);
    expect(sent.mapping_version).toBe(fx2.mappingDoc.body.version);
    const v = String((fx2.measurementDraftPut.body as { version: number }).version);
    expect(await screen.findByText(ko.measurement.draftSaved(v))).toBeTruthy();
  });

  it('저장된 작업 상태를 불러온다 (최소 고유값·제외 문항)', async () => {
    useF2({
      workspace: fx2.wsMapped,
      mappingDoc: fx2.mappingDoc,
      mappingVersions: fx2.mappingVersions,
      draftDoc: fx2.measurementDraftDoc,
    });
    renderApp(url);
    const d = fx2.measurementDraftDoc.body;
    expect(await screen.findByText(ko.measurement.draftRestored(String(d.version)), {}, LONG)).toBeTruthy();
    expect((screen.getByLabelText('최소 고유값 직접 입력') as HTMLInputElement).value).toBe('1.2');
    const chip = screen.getByRole('button', { name: ko.measurementF7.includeItem('xc3') });
    expect(chip.getAttribute('aria-pressed')).toBe('true');
    expect((screen.getByLabelText(ko.measurementF7.reasonOf('xc3')) as HTMLInputElement).value).toBe(
      '작업 중',
    );
  });

  it('매핑이 없으면 안내', async () => {
    useF2({ workspace: fx2.wsConfirmed });
    renderApp(url);
    expect(await screen.findByText('먼저 4단계에서 변수 매핑을 저장하세요.')).toBeTruthy();
  });

  it('기본 설정(변수별, 고유값 1)으로 서버에 분석을 넣고 작업 진행을 지켜본 뒤 변수마다 한 블록: 문항별 적재값·공통성·삭제 시 α 를 한 줄에 (서버 글자 그대로)', async () => {
    mapped();
    renderApp(url);
    expect(
      await screen.findByRole('heading', { name: '5단계 · 요인분석·신뢰도 (측정 모형 확정)' }),
    ).toBeTruthy();
    await waitAllTables();
    const factor = f2Calls.analyses.filter((a) => a.request.type === 'factor');
    expect(factor.map((a) => a.id)).toEqual(['efa-var1', 'efa-var2', 'efa-var3', 'efa-var4']);
    // 범위 기본값 = 변수별 (첫 번째 선택지)
    const scopes = screen.getAllByRole('radio', { name: /변수별|묶어서/ }) as HTMLInputElement[];
    expect(scopes.map((r) => [r.value, r.checked])).toEqual([
      ['variable', true],
      ['type', false],
      ['chosen', false],
    ]);
    expect(factor[0]!.request).toEqual({
      type: 'factor',
      items: ['xa1', 'xa2', 'xa3', 'xa4', 'xb1', 'xb2', 'xb3', 'xb4', 'xc1', 'xc2', 'xc3'],
      reverse: ['xa3'],
      mineigen: 1,
    });
    expect(
      f2Calls.analyses.filter((a) => a.request.type === 'reliability').map((a) => a.request.scale_name),
    ).toEqual(['xa', 'xb', 'xc', 'X', 'M', 'W', 'Y']);
    // 작업 진행: 독립변수 묶음은 대기 → 완료 (GET P/jobs/{id} 두 번)
    const xJob = (fx2.efaXSubmit.body as SubmitResult).job_id!;
    expect(f2Calls.jobGets.filter((j) => j === xJob).length).toBeGreaterThanOrEqual(2);
    const x = group('X');
    // 서버 문자열 그대로 (KMO 0.854) — 블록 맨 위 한 줄
    const kmo = fx2.efaXTables.body.tables[0]!.rows[0]![1]!.text;
    expect(within(x).getByTestId('kmo-line').textContent).toContain(kmo);
    // 문항 한 줄: 적재값(회전 성분 1~3) · 공통성(추출) · 수정 항목-전체 r · 삭제 시 α (하위요인 xa 척도)
    const relXa = fx2.relXaTables.body.tables.find((t) => t.title === '항목 총계 통계')!;
    const xa2Rel = relXa.rows.find((r) => r[0]!.text === 'xa2')!;
    const comm = fx2.efaXTables.body.tables.find((t) => t.title === '공통성')!;
    const xa2Comm = comm.rows.find((r) => r[0]!.text === 'xa2')!;
    const merged = x.querySelector('table.mitem-table')!;
    const xa2Row = [...merged.querySelectorAll('tbody tr')].find(
      (tr) => tr.firstElementChild?.textContent === 'xa2',
    )!;
    const cells = [...xa2Row.children].map((c) => c.getAttribute('data-source'));
    expect(cells).toEqual([
      null,
      null,
      'rotated_component_matrix/xa2/1',
      'rotated_component_matrix/xa2/2',
      'rotated_component_matrix/xa2/3',
      'communalities/xa2/extraction',
      'item_total/xa2/corrected_item_total_r',
      'item_total/xa2/alpha_if_deleted',
    ]);
    expect(xa2Row.children[5]!.textContent).toBe(xa2Comm[2]!.text);
    expect(xa2Row.children[6]!.textContent).toBe(xa2Rel[3]!.text);
    expect(xa2Row.children[7]!.textContent).toBe(xa2Rel[4]!.text);
    expect(within(x).getByTestId('alpha-line').textContent).toContain(
      fx2.relXaTables.body.tables[0]!.rows[0]![1]!.text,
    );
    expect(within(x).getAllByText('검증됨').length).toBeGreaterThan(0);
    expect(
      within(x).getByText(fx2.efaXTables.body.paragraphs[0]!.text.slice(0, 20), { exact: false }),
    ).toBeTruthy();
    expect(within(x).getByTestId('efa-no-suggestion')).toBeTruthy();
    // 작은 계수 숨김 (서버 hidden_loadings): xa1 의 성분 2·3 적재값은 숨김
    const hidden = x.querySelector('[data-source="rotated_component_matrix/xa1/2"]')!;
    expect(hidden.className).toContain('is-hidden-cell');
    expect(hidden.textContent).toBe('숨김 (작은 계수)');
    const rotated = fx2.efaXTables.body.tables.find((t) => t.title === '회전된 성분 행렬')!;
    const xa1 = rotated.rows.find((r) => r[0]!.text === 'xa1')!;
    expect(x.querySelector('[data-source="rotated_component_matrix/xa1/1"]')!.textContent).toBe(xa1[1]!.text);
  });

  it('기준값만 바꾸면 다시 계산하지 않고 제안만 다시 묻는다 (POST P/efa/suggest)', async () => {
    mapped();
    renderApp(url);
    await waitAllTables();
    const submitted = f2Calls.analyses.length;
    // F7: 0~1 전체 범위 (0 도 됨), 범위 밖만 막는다
    fireEvent.change(screen.getByLabelText('공통성 기준 직접 입력'), { target: { value: '1.5' } });
    expect(screen.getByText('0~1 사이의 숫자를 입력하세요.')).toBeTruthy();
    const slider = screen.getByRole('slider', { name: '공통성 기준' }) as HTMLInputElement;
    expect([slider.min, slider.max, slider.step]).toEqual(['0', '1', '0.05']);
    fireEvent.change(screen.getByLabelText('공통성 기준 직접 입력'), { target: { value: '0.7' } });
    const box = await screen.findByTestId('efa-suggestion', {}, LONG);
    expect(box.textContent).toContain('xa1');
    expect(box.textContent).toContain('① 공통성이 기준 미만');
    expect(box.textContent).toContain('기준 0.7');
    // 근거 셀은 서버가 그린 공통성 표에서 강조 (T-41 뒤로 공통성 표가 결과 표에 있음)
    expect(box.textContent).not.toContain('communalities/xa1/extraction');
    const evid = group('X').querySelector('[data-source="communalities/xa1/extraction"]')!;
    expect(evid.className).toContain('is-evidence');
    const row = within(group('X'))
      .getAllByRole('row')
      .find((r) => r.firstElementChild?.firstChild?.textContent === 'xa1')!;
    expect(row.className).toBe('is-flagged');
    expect(f2Calls.analyses.length).toBe(submitted);
    expect(f2Calls.suggest.at(-1)!.thresholds).toEqual({
      communality: 0.7,
      loading: 0.5,
      cross_loading: 0.4,
      cumulative_variance: 60,
      hide_below: 0.4,
    });
  });

  it('요인 수 고정: 묶음마다 슬라이더(기본 = 설계한 하위요인 수), "설계한 요인 구조와 다름" 경고와 제안', async () => {
    mapped();
    renderApp(url);
    await waitAllTables();
    fireEvent.click(screen.getByLabelText('요인 수 고정 (SPSS FACTORS)'));
    const k = screen.getByLabelText('X 요인 수 (설계 3개) 직접 입력') as HTMLInputElement;
    expect(k.value).toBe('3');
    fireEvent.change(k, { target: { value: '2' } });
    const x = () => group('X');
    await waitFor(() => expect(within(x()).getByText('설계한 요인 구조와 다름')).toBeTruthy(), LONG);
    expect(x().textContent).toContain('추출된 요인 2개 ≠ 설계한 하위요인 3개 (xa, xb, xc)');
    expect(x().textContent).toContain('xc1 (설계 xc → 요인 1, xa 와 묶임)');
    expect(x().textContent).toContain('누적 분산설명력이 기준(60%)보다 낮습니다.');
    expect(within(x()).getByTestId('efa-suggestion').textContent).toContain('xc1');
    expect(f2Calls.analyses.some((a) => a.request.factors === 2)).toBe(true);
    // 측정 모형 문서는 블록마다 요인 수를 적는다 (T-41 extraction.blocks) — 묶음마다 달라도 막지 않는다
    expect(screen.queryByText(/묶음마다 고정 요인 수가 다릅니다/)).toBeNull();
  });

  it('분석 취소: 진행 중인 작업에 취소 요청', async () => {
    mapped();
    renderApp(url);
    await waitAllTables();
    fireEvent.change(screen.getByLabelText('최소 고유값 직접 입력'), { target: { value: '1.5' } });
    const cancel = await screen.findByRole('button', { name: '분석 취소' }, LONG);
    fireEvent.click(cancel);
    await waitFor(() => expect(screen.getByText(/분석을 취소했습니다/)).toBeTruthy(), LONG);
    expect(f2Calls.cancel).toEqual([(fx2.cancelSubmit.body as SubmitResult).job_id]);
  });

  it('문항 제외 → 계산에서 빠진 요청으로 다시 분석, 확정 → 최초→최종 문항 수, 그 뒤 Harman', async () => {
    mapped();
    renderApp(url);
    await waitAllTables();
    // 문항을 한 번 누르면 제외 (취소선, 사유 칸 — 비우면 기본 사유)
    fireEvent.click(chipOf('xc3'));
    const reason = screen.getByLabelText(ko.measurementF7.reasonOf('xc3')) as HTMLInputElement;
    expect(reason.placeholder).toBe('사용자가 제외함');
    expect(
      screen.getByRole('button', { name: ko.measurementF7.includeItem('xc3') }).closest('li')!.className,
    ).toContain('is-excluded');
    await waitFor(
      () =>
        expect(
          f2Calls.analyses.some(
            (a) =>
              a.request.type === 'factor' &&
              (a.request.items as string[]).includes('xc1') &&
              !(a.request.items as string[]).includes('xc3'),
          ),
        ).toBe(true),
      LONG,
    );
    const confirm = screen.getByRole('button', { name: '분석 확정 및 승인' });
    await waitFor(() => expect(confirm).toHaveProperty('disabled', false), LONG);
    await waitAllTables();
    fireEvent.click(confirm);
    await screen.findByText('측정 모형을 확정했습니다 (버전 1).', {}, LONG);
    const body = f2Calls.docPut.find((d) => d.kind === 'measurement')!.body as MeasurementDocIn;
    expect(body).toEqual({
      sample_snapshot_id: IDS2.merged,
      mapping_version: 2,
      scope: { mode: 'variable', variables: null },
      extraction: { rule: 'eigen', min_eigenvalue: 1 },
      thresholds: {
        communality: 0.4,
        loading: 0.5,
        cross_loading: 0.4,
        cumulative_variance: 60,
        hide_below: 0.4,
      },
      excluded: [{ item: 'xc3', reason: '사용자가 제외함' }],
      efa_run_ids: [
        runId(fx2.efaXExSubmit),
        runId(fx2.efaMSubmit),
        runId(fx2.efaWSubmit),
        runId(fx2.efaYSubmit),
      ],
      reliability_run_ids: [
        runId(fx2.relXaSubmit),
        runId(fx2.relXbSubmit),
        runId(fx2.relXcExSubmit),
        runId(fx2.relXExSubmit),
        runId(fx2.relMSubmit),
        runId(fx2.relWSubmit),
        runId(fx2.relYSubmit),
      ],
    });
    const counts = (await screen.findByText('최초 → 최종 문항 수', {}, LONG)).closest('figure')!;
    const xRow = within(counts)
      .getAllByRole('row')
      .find((r) => r.className === 'is-total' && r.textContent?.startsWith('X'))!;
    expect([...xRow.children].map((c) => c.textContent)).toEqual(['X', '전체', '11', '10', 'xc3']);
    const harman = screen.getByRole('region', { name: /Harman 단일요인 검정/ });
    await waitFor(
      () => expect(within(harman).getByText(fx2.harmanTables.body.tables[0]!.rows[0]![2]!.text)).toBeTruthy(),
      LONG,
    );
    expect(within(harman).getAllByText('일부 미검증').length).toBeGreaterThan(0);
    expect(harman.textContent).toContain('골든 셀에서 다시 센 값');
    // 판정 기준은 표 주석 (프로젝트 설정의 Harman 기준)
    expect(harman.textContent).toContain(fx2.harmanTables.body.tables[0]!.notes[1]!);
    const req = f2Calls.analyses.find((a) => a.request.type === 'harman')!.request;
    expect((req.items as string[]).includes('xc3')).toBe(false);
    expect((req.items as string[]).length).toBe(24);
  });

  it('저장된 측정 모형을 불러오면 설정·제외 문항을 되살리고 문항 수 표를 보여 준다', async () => {
    useF2({ workspace: fx2.wsMeasured, mappingDoc: fx2.mappingDoc, measurementDoc: fx2.measurementDoc });
    renderApp(url);
    const counts = (await screen.findByText('최초 → 최종 문항 수', {}, LONG)).closest('figure')!;
    expect(counts.textContent).toContain('xc3 제외 사유: 요인분석 제거 제안');
    expect(screen.getByRole('button', { name: ko.measurementF7.includeItem('xc3') })).toBeTruthy();
    const changed = '확정한 측정 모형과 지금 설정이 다릅니다. 다시 확정해야 바뀐 설정이 적용됩니다.';
    // 서버 문서의 키 순서가 달라도 같은 설정이면 "다름" 이 아니다
    expect(screen.queryByText(changed)).toBeNull();
    // 복구하면 다시 분석하고, 확정한 것과 다르다고 알린다
    fireEvent.click(screen.getByRole('button', { name: ko.measurementF7.includeItem('xc3') }));
    expect(
      screen.getByText('확정한 측정 모형과 지금 설정이 다릅니다. 다시 확정해야 바뀐 설정이 적용됩니다.'),
    ).toBeTruthy();
  });

  it('서버가 측정 모형을 거부하면 코드와 한국어 문구', async () => {
    mapped();
    useF2({ measurementPut: fx2.measurementErrorRun });
    renderApp(url);
    await waitAllTables();
    const confirm = screen.getByRole('button', { name: '분석 확정 및 승인' });
    await waitFor(() => expect(confirm).toHaveProperty('disabled', false), LONG);
    fireEvent.click(confirm);
    expect(await screen.findByText(/근거 실행을 측정 모형에 쓸 수 없습니다/, {}, LONG)).toBeTruthy();
    expect(screen.getByText('run_not_usable')).toBeTruthy();
  });
});
