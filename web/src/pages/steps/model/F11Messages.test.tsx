// F11 (1): 가설을 만들지 못한 이유는 오류 코드마다 다른 문장으로, 모형 노드의 변수가 매핑에 없으면 그 이름과
// 고칠 곳을 적은 문장으로 보여 준다 (6·7단계). 응답은 기록한 고정 응답에 서버가 돌려줄 오류·필드만 바꾼 것.
import { screen, within } from '@testing-library/react';
import { http, HttpResponse, type JsonBodyType } from 'msw';
import { beforeAll, describe, expect, it } from 'vitest';
import { PROJECT, type Recorded } from '../../../test/fixtures';
import { ko } from '../../../i18n/ko';
import { fx67 } from '../../../test/fixtures-model';
import { renderApp } from '../../../test/render';
import { API, reply, server } from '../../../test/server';
import { installFlowStubs } from './testSupport';
import { hypothesisErrorText } from './hypothesisProblems';
import type { HypothesesResponse, MatchResponse } from '../../../api/types-model';

beforeAll(installFlowStubs);

const r = (x: Recorded<unknown>) => reply(x as Recorded<JsonBodyType>);
const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x)) as T;

function hypHandlers(list: HypothesesResponse) {
  server.use(
    http.get(`${API}/projects/:pid/docs/verdicts`, () => r(fx67.docVerdictsMissing)),
    http.get(`${API}/projects/:pid/docs/model`, () => r(fx67.docModel)),
    http.get(`${API}/projects/:pid/docs/hypotheses`, () => r(fx67.docHypothesesMissing)),
    http.post(`${API}/projects/:pid/model/hypotheses`, () =>
      HttpResponse.json(list as unknown as JsonBodyType),
    ),
    http.get(`${API}/projects/:pid/plan`, () => r(fx67.planMissing)),
  );
}

function errorList(code: string, detail: Record<string, unknown>): HypothesesResponse {
  const base = clone(fx67.hypothesesM7.body);
  return {
    ...base,
    hypotheses: { ...base.hypotheses, status: 'error', items: [], errors: [{ code, detail }] },
    missing_variables: [],
  };
}

async function openHypotheses() {
  renderApp(`/projects/${PROJECT.id}/hypotheses`);
  await screen.findByRole('heading', { level: 1, name: '가설' });
  return screen.findByTestId('hyp-problems');
}

describe('F11 가설 오류 문구 (7단계)', () => {
  it('invalid_sub_factors 는 "PROCESS 모형으로 판정되지 않음" 이 아니라 하위요인 문제로 안내한다', async () => {
    hypHandlers(errorList('invalid_sub_factors', { empty: ['med'], unknown: ['xb'] }));
    const box = await openHypotheses();
    expect(within(box).getByText(ko.f11.hypotheses.cannotMake)).toBeTruthy();
    expect(
      within(box).getByText(
        `${ko.f11.hypotheses.emptySubFactors('med')} ${ko.f11.hypotheses.unknownSubFactors('xb')}`,
      ),
    ).toBeTruthy();
    expect(box.textContent).not.toMatch(/PROCESS 모형·회귀로 판정되지/);
    expect(box.textContent).not.toMatch(/코드: invalid_sub_factors/);
    expect(screen.queryByText(ko.hypotheses.notMatched)).toBeNull();
  });

  it('not_matched 는 판정 결과를 말로 옮겨 구조를 고치라고 안내한다', async () => {
    hypHandlers(fx67.hypothesesNoMatch.body);
    const box = await openHypotheses();
    expect(within(box).getByText(ko.f11.hypotheses.notMatched(ko.model.match.noMatch))).toBeTruthy();
    expect(box.textContent).toMatch(/가설을 만들 수 없습니다/);
  });

  it('나눈 그래프가 판정되지 않음·모르는 코드도 각자의 문장 (코드만 보이지 않음)', () => {
    expect(hypothesisErrorText({ code: 'not_matched', detail: { status: 'expanded_not_matched' } })).toBe(
      ko.f11.hypotheses.expandedNotMatched,
    );
    const other = hypothesisErrorText({ code: 'something_new', detail: {} });
    expect(other).toBe(ko.f11.hypotheses.other('something_new'));
    expect(other.length).toBeGreaterThan('something_new'.length + 20);
  });

  it('모형 노드의 변수가 매핑에 없으면 이름과 고칠 곳을 보이고, 가설 저장을 막는다', async () => {
    hypHandlers({ ...clone(fx67.hypothesesM7.body), missing_variables: ['med1', 'gone'] });
    const box = await openHypotheses();
    expect(within(box).getByText(ko.f11.model.missingVariables('med1, gone'))).toBeTruthy();
    expect(ko.f11.model.missingVariables('med1')).toBe(
      '연구모형의 med1 이(가) 변수 매핑에 없습니다 — 6단계에서 바꾸거나 4단계에서 다시 만드세요.',
    );
    await screen.findByRole('region', { name: '가설 목록' });
    const save = screen.getByRole('button', { name: ko.hypotheses.save }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    expect(save.title).toBe(ko.f11.hypotheses.saveBlocked);
  });

  it('예전 기록(missing_variables 없음)과 정상 목록에는 안내가 없다', async () => {
    hypHandlers(fx67.hypothesesM7.body);
    renderApp(`/projects/${PROJECT.id}/hypotheses`);
    await screen.findByRole('region', { name: '가설 목록' });
    expect(screen.queryByTestId('hyp-problems')).toBeNull();
  });
});

describe('F11 매핑에 없는 모형 변수 (6단계)', () => {
  it('저장된 모형의 노드가 매핑에 없으면 이름을 적은 안내', async () => {
    const match: MatchResponse = { ...clone(fx67.matchM7.body), missing_variables: ['med1'] };
    server.use(
      http.get(`${API}/templates`, () => r(fx67.templates)),
      http.get(`${API}/projects/:pid/docs/mapping`, () => HttpResponse.json(fx67.docMapping.body)),
      http.get(`${API}/projects/:pid/docs/model`, () => r(fx67.putModelM7)),
      http.post(`${API}/projects/:pid/model/match`, () =>
        HttpResponse.json(match as unknown as JsonBodyType),
      ),
    );
    renderApp(`/projects/${PROJECT.id}/model`);
    const note = await screen.findByTestId('model-missing-variables');
    expect(note.textContent).toBe(ko.f11.model.missingVariablesHere('med1'));
  });
});
