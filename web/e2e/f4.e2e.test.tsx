import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, describe, expect, it, vi } from 'vitest';
import { App } from '../src/App';
import { api, requestJson } from '../src/api/client';
import { ko } from '../src/i18n/ko';
import { saveWorkspace } from '../src/lib/workspace';

// 합성 자료만 쓴다. 분석은 서버와 함께 띄운 작업자(python -m server.worker)가 실행한다.
const SAV = resolve(process.cwd(), '../golden/synthetic/s1/syn_a.sav');
const MAPPING_VARS: [string, string, string[], string[]][] = [
  ['xa', 'independent', ['xa1', 'xa2', 'xa3', 'xa4'], ['xa3']],
  ['xb', 'control', ['xb1', 'xb2', 'xb3', 'xb4'], []],
  ['med', 'mediator', ['m1', 'm2', 'm3', 'm4', 'm5'], ['m4']],
  ['yv', 'dependent', ['y1', 'y2', 'y3', 'y4', 'y5'], []],
];
const GRAPH = {
  nodes: [
    { id: 'x', role: 'X', variable: 'xa' },
    { id: 'm', role: 'M', variable: 'med' },
    { id: 'y', role: 'Y', variable: 'yv' },
    { id: 'c1', role: 'COV', variable: 'xb' },
  ],
  paths: [
    { source: 'x', target: 'm' },
    { source: 'm', target: 'y' },
    { source: 'x', target: 'y' },
  ],
  moderations: [],
};
let projectId: string | null = null;

afterAll(async () => {
  if (projectId) await api.deleteProject(projectId);
});

describe('로컬 서버 연기 시험: 8·9단계', () => {
  it('계획 → 모두 실행(작업자) → 결과표 → 가설 요약 → 보고서 내려받기', async () => {
    const project = await api.createProject(`e2e 8·9단계 ${new Date().toISOString()}`);
    projectId = project.id;
    const up = await api.uploadFile(project.id, new File([readFileSync(SAV)], 'syn_a.sav'));
    const ops = Object.entries(up.structure.suggested_roles).flatMap(([column, s]) => [
      ...(s.role !== 'other' ? [{ op: 'set_role', params: { column, role: s.role }, reason: '' }] : []),
      ...(s.role === 'item'
        ? [
            {
              op: 'set_scale',
              params: { column, scale_min: s.scale_min, scale_max: s.scale_max },
              reason: '',
            },
          ]
        : []),
    ]);
    const changed = await api.postChanges(project.id, up.snapshot.id, ops);
    const ok = await api.confirmSample(project.id, changed.snapshot_id);
    if (!ok.confirmed) throw new Error('표본 확정 실패');
    const P = `/projects/${project.id}`;
    const mapping = {
      sample_snapshot_id: ok.snapshot_id,
      variables: MAPPING_VARS.map(([name, type, items, rev]) => ({
        name,
        type,
        sub_factors: [{ name, items: items.map((i) => ({ name: i, reverse: rev.includes(i) })) }],
      })),
    };
    await requestJson('PUT', `${P}/docs/mapping`, { json: { body: mapping } });
    await requestJson('PUT', `${P}/docs/model`, { json: { body: GRAPH } });
    const hl = await requestJson<{ hypotheses: unknown }>('POST', `${P}/model/hypotheses`, {
      json: { graph: GRAPH },
    });
    await requestJson('PUT', `${P}/docs/hypotheses`, { json: { body: { hypotheses: hl.hypotheses } } });
    saveWorkspace(project.id, {
      marks: {},
      headSnapshotId: ok.snapshot_id,
      sample: {
        snapshotId: ok.snapshot_id,
        n: ok.n,
        sampleHash: ok.sample_hash,
        snapshotHash: ok.snapshot_hash,
      },
    });

    render(<App initialPath={`/projects/${project.id}/analysis`} />);
    await screen.findByRole('heading', { name: ko.analysis.title }, { timeout: 20000 });
    fireEvent.click(await screen.findByRole('radio', { name: ko.analysis.bootOptions.custom }));
    fireEvent.change(screen.getByLabelText(ko.analysis.bootCustom), { target: { value: '1000' } });
    fireEvent.click(screen.getByRole('button', { name: ko.analysis.makePlan }));
    await screen.findByText(ko.analysis.planMade('1'), undefined, { timeout: 20000 });
    fireEvent.click(await screen.findByRole('button', { name: ko.analysis.runAll }));
    await screen.findByText(/분석 \d+개를 제출했습니다/, undefined, { timeout: 20000 });
    // 작업자가 끝낼 때까지 상태를 되풀이해 읽는다 (back-off)
    await waitFor(
      () => {
        for (const row of screen.getAllByTestId(/^status-/)) {
          expect(within(row).getByText(ko.analysis.statuses.done!)).toBeTruthy();
        }
      },
      { timeout: 90000, interval: 500 },
    );
    expect(screen.getByText(ko.analysis.idle)).toBeTruthy();

    fireEvent.click(screen.getByRole('link', { name: ko.analysis.tabs.results }));
    const menu = await screen.findByRole('navigation', { name: ko.analysis.menuLabel });
    fireEvent.click(within(menu).getAllByRole('link', { name: /^A001/ })[0]!);
    await waitFor(() => expect(screen.getAllByTestId('thesis-table').length).toBeGreaterThan(0), {
      timeout: 20000,
    });

    fireEvent.click(screen.getAllByRole('link', { name: ko.analysis.tabs.hypotheses })[0]!);
    await screen.findByTestId('hyp-H1', undefined, { timeout: 20000 });

    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    const nav = screen.getByRole('navigation', { name: ko.steps.navLabel });
    fireEvent.click(within(nav).getByRole('link', { name: /보고서/ }));
    await screen.findByText(ko.report.noticeOk, undefined, { timeout: 20000 });
    fireEvent.click(screen.getByRole('button', { name: ko.report.reportDocx }));
    expect(
      (await screen.findByTestId('report-missing-header', undefined, { timeout: 30000 })).textContent,
    ).toBe(ko.report.missingHeader('0'));
    expect((click.mock.contexts[0] as HTMLAnchorElement).download).toMatch(/^analysis03-report-.*\.docx$/);
  });
});
