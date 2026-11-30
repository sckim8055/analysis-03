// 6·7단계(연구모형·가설) 고정 응답 기록 (파일 이름 step67_*.json) (record-fixtures.mjs 에서 부른다; 합성 자료 syn_a.sav 만 사용).
//
// 확정한 표본 스냅숏에 변수 매핑을 저장한 뒤, 템플릿 목록·모형 판정(대응/대응 없음/오류/다중 X·Y)·
// 연구모형 문서(모형 4·6·7·14·59)·가설 목록(새로 만들기·병합)·가설 문서 저장(정상/오류)·계획을 기록한다.
// 모형 그래프의 노드 id 는 화면과 같은 규칙(변수 이름)으로 만든다.

/** 합성 자료의 변수 매핑 (문항 이름만; 값 없음). */
function mappingBody(sampleSnapshotId) {
  const items = (names, reverse = []) => names.map((name) => ({ name, reverse: reverse.includes(name) }));
  return {
    sample_snapshot_id: sampleSnapshotId,
    variables: [
      {
        name: 'xab',
        label: '신뢰성',
        type: 'independent',
        sub_factors: [
          { name: 'xa', label: '정직성', items: items(['xa1', 'xa2', 'xa3', 'xa4'], ['xa3']) },
          { name: 'xb', label: '일관성', items: items(['xb1', 'xb2', 'xb3', 'xb4']) },
        ],
      },
      {
        name: 'xc',
        label: '전문성',
        type: 'independent',
        sub_factors: [{ name: 'xc', items: items(['xc1', 'xc2', 'xc3']) }],
      },
      {
        name: 'med1',
        label: '몰입',
        type: 'mediator',
        sub_factors: [{ name: 'med1', items: items(['m1', 'm2', 'm3']) }],
      },
      {
        name: 'med2',
        label: '만족',
        type: 'mediator',
        sub_factors: [{ name: 'med2', items: items(['m4', 'm5']) }],
      },
      {
        name: 'wv',
        label: '지지',
        type: 'moderator',
        sub_factors: [{ name: 'wv', items: items(['w1', 'w2', 'w3', 'w4']) }],
      },
      {
        name: 'yv',
        label: '성과',
        type: 'dependent',
        sub_factors: [{ name: 'yv', items: items(['y1', 'y2', 'y3']) }],
      },
      {
        name: 'ctl',
        label: '경력',
        type: 'control',
        sub_factors: [{ name: 'ctl', items: items(['y4', 'y5']) }],
      },
    ],
  };
}

const V = {
  xab: ['X', '신뢰성'],
  xc: ['X', '전문성'],
  med1: ['M', '몰입'],
  med2: ['M', '만족'],
  wv: ['W', '지지'],
  yv: ['Y', '성과'],
  ctl: ['COV', '경력'],
  gender: ['W', '성별'],
  yv2: ['Y', '충성'],
};

/** 화면과 같은 꼴의 그래프 (노드 id = 변수 이름). */
function graph(vars, paths, moderations = []) {
  return {
    nodes: vars.map((v) => ({ id: v, role: V[v][0], variable: v, label: V[v][1] })),
    paths: paths.map(([source, target]) => ({ source, target })),
    moderations: moderations.map(([moderator, source, target, co = null]) => ({
      moderator,
      source,
      target,
      co_moderator: co,
    })),
    options: { cov_scope: 'all' },
    decisions: [],
  };
}

const MED = [
  ['xab', 'med1'],
  ['med1', 'yv'],
  ['xab', 'yv'],
];

export const GRAPHS = {
  m4: graph(['xab', 'med1', 'yv', 'ctl'], MED),
  m6: graph(['xab', 'med1', 'med2', 'yv'], [...MED, ['xab', 'med2'], ['med1', 'med2'], ['med2', 'yv']]),
  m7: graph(['xab', 'med1', 'wv', 'yv'], MED, [['wv', 'xab', 'med1']]),
  m14: graph(['xab', 'med1', 'wv', 'yv'], MED, [['wv', 'med1', 'yv']]),
  m59: graph(['xab', 'med1', 'wv', 'yv'], MED, [
    ['wv', 'xab', 'med1'],
    ['wv', 'med1', 'yv'],
    ['wv', 'xab', 'yv'],
  ]),
  // X → M → Y 인데 X → Y 가 없음 (가까운 후보: 모형 4)
  noMatch: graph(
    ['xab', 'med1', 'yv'],
    [
      ['xab', 'med1'],
      ['med1', 'yv'],
    ],
  ),
  // 구조 오류: 조절변수에서 나가는 인과 경로 + 고립 노드
  error: graph(
    ['xab', 'med1', 'wv', 'yv'],
    [
      ['xab', 'yv'],
      ['wv', 'yv'],
    ],
  ),
  // X 둘 → M → Y (X 마다 나눔)
  multiX: graph(['xab', 'xc', 'med1', 'yv'], [...MED, ['xc', 'med1'], ['xc', 'yv']]),
  regression: graph(['xab', 'yv'], [['xab', 'yv']]),
  // 열 변수(인구통계 gender)를 W 로 쓰는 모형 7 (T-41 mapping.columns)
  m7Column: graph(['xab', 'med1', 'gender', 'yv'], MED, [['gender', 'xab', 'med1']]),
  // Y 둘 (X → M → Y 를 Y 마다 나눔; 둘째 Y 는 매핑의 yv2)
  twoY: graph(['xab', 'med1', 'yv', 'yv2'], [...MED, ['med1', 'yv2'], ['xab', 'yv2']]),
};

/** 둘째 종속변수를 넣은 매핑: 통제변수(ctl, 문항 y4·y5)를 종속변수 yv2(충성)로 바꾼다. */
function twoYMapping(sampleSnapshotId) {
  const base = mappingBody(sampleSnapshotId);
  return {
    ...base,
    variables: base.variables.map((v) =>
      v.name === 'ctl'
        ? {
            ...v,
            name: 'yv2',
            label: '충성',
            type: 'dependent',
            sub_factors: [{ ...v.sub_factors[0], name: 'yv2' }],
          }
        : v,
    ),
  };
}

export async function recordModelFixtures({ call, save: saveAs, must, pid, sampleSnapshotId }) {
  // 다른 단계의 고정 응답과 이름이 겹치지 않게 접두어를 붙인다.
  const save = (name, rec) => saveAs(`step67_${name}`, rec);
  await save('templates', await call('GET', '/templates'));

  const mapping = must(
    await call('PUT', `/projects/${pid}/docs/mapping`, { body: mappingBody(sampleSnapshotId) }),
    200,
    'mapping',
  );
  await save('doc_mapping', { status: 200, body: mapping });
  await save('doc_model_missing', await call('GET', `/projects/${pid}/docs/model`));
  await save('doc_hypotheses_missing', await call('GET', `/projects/${pid}/docs/hypotheses`));

  // 모형 판정
  for (const [name, g] of Object.entries({
    m4: GRAPHS.m4,
    m6: GRAPHS.m6,
    m7: GRAPHS.m7,
    m14: GRAPHS.m14,
    m59: GRAPHS.m59,
    no_match: GRAPHS.noMatch,
    error: GRAPHS.error,
    multi_x: GRAPHS.multiX,
    regression: GRAPHS.regression,
  })) {
    await save(`match_${name}`, await call('POST', `/projects/${pid}/model/match`, { graph: g }));
  }
  await save(
    'match_malformed',
    await call('POST', `/projects/${pid}/model/match`, { graph: { nodes: 'x' } }),
  );

  // 연구모형 문서 (버전): 4 → 6 → 14 → 59 → 7 (마지막이 지금 모형)
  for (const name of ['m4', 'm6', 'm14', 'm59', 'm7']) {
    await save(`put_model_${name}`, await call('PUT', `/projects/${pid}/docs/model`, { body: GRAPHS[name] }));
  }
  await save('put_model_invalid', await call('PUT', `/projects/${pid}/docs/model`, { body: GRAPHS.error }));
  await save('doc_model', await call('GET', `/projects/${pid}/docs/model`));

  // 가설: 저장 문서 없이 새로 → 고쳐서 저장 → 다른 구조(59)로 다시 만들면 병합
  const fresh = must(
    await call('POST', `/projects/${pid}/model/hypotheses`, { graph: GRAPHS.m7 }),
    200,
    'hypotheses',
  );
  await save('hypotheses_m7', { status: 200, body: fresh });
  await save(
    'hypotheses_no_match',
    await call('POST', `/projects/${pid}/model/hypotheses`, { graph: GRAPHS.noMatch }),
  );
  const list = structuredClone(fresh.hypotheses);
  const h1 = list.items[0];
  h1.expected = '+';
  const h2 = list.items[1];
  h2.text = '신뢰성은 몰입을 높일 것이다.';
  h2.text_edited = true;
  const mediation = list.items.find((i) => i.kind === 'mediation');
  const criteria = { [mediation.id]: { method: 'sobel', multi_index_rule: 'any' } };
  await save(
    'put_hypotheses',
    await call('PUT', `/projects/${pid}/docs/hypotheses`, {
      body: { hypotheses: list, criteria, overrides: {} },
    }),
  );
  const direct = list.items.find((i) => i.kind === 'direct');
  await save(
    'put_hypotheses_invalid',
    await call('PUT', `/projects/${pid}/docs/hypotheses`, {
      body: { hypotheses: list, criteria: { [direct.id]: { method: 'sobel' } }, overrides: {} },
    }),
  );
  await save('doc_hypotheses', await call('GET', `/projects/${pid}/docs/hypotheses`));
  // 가설별 판정 기준은 verdicts 문서 (T-41: POST hypotheses/{id}/criterion; 가설 문서 버전을 올리지 않음)
  await save('doc_verdicts_missing', await call('GET', `/projects/${pid}/docs/verdicts`));
  await save(
    'criterion_put',
    await call('POST', `/projects/${pid}/hypotheses/${mediation.id}/criterion`, {
      method: 'bootstrap',
      multi_index_rule: 'any',
    }),
  );
  await save(
    'criterion_invalid',
    await call('POST', `/projects/${pid}/hypotheses/${direct.id}/criterion`, {
      method: 'sobel',
      multi_index_rule: 'any',
    }),
  );
  await save('doc_verdicts', await call('GET', `/projects/${pid}/docs/verdicts`));
  // 뒤 기록(계획 등)이 예전과 같은 기준(가설 문서의 sobel)을 쓰도록 되돌린다
  await save(
    'criterion_restore',
    await call('POST', `/projects/${pid}/hypotheses/${mediation.id}/criterion`, {
      method: 'sobel',
      multi_index_rule: 'any',
    }),
  );
  await save(
    'hypotheses_m7_merged',
    await call('POST', `/projects/${pid}/model/hypotheses`, { graph: GRAPHS.m7 }),
  );
  await save(
    'hypotheses_m59_merged',
    await call('POST', `/projects/${pid}/model/hypotheses`, { graph: GRAPHS.m59 }),
  );

  // 계획 (분석 단위 하위요인, 단독 투입)
  await save('plan_missing', await call('GET', `/projects/${pid}/plan`));
  await save(
    'plan_sub_factor',
    await call('POST', `/projects/${pid}/plan`, {
      settings: { unit: 'sub_factor', sub_factor_entry: 'single' },
    }),
  );
  await save('plan_get', await call('GET', `/projects/${pid}/plan`));
  await save('workspace', await call('GET', `/projects/${pid}/workspace`));
  // 가설 순서·번호 (T-41): 저장된 문서에 둘째 부모를 맨 앞으로 옮긴 순서와 잠근 번호 → 다시 병합한 목록
  const stored = must(await call('GET', `/projects/${pid}/docs/hypotheses`), 200, 'get hyp').body;
  const ids = stored.hypotheses.items.map((i) => i.id);
  const reordered = [ids[1], ids[0], ...ids.slice(2)];
  await save(
    'put_hypotheses_reordered',
    await call('PUT', `/projects/${pid}/docs/hypotheses`, {
      body: { ...stored, order: reordered, numbers: { [ids[2]]: { number: 'H9', locked: true } } },
    }),
  );
  await save(
    'hypotheses_m7_reordered',
    await call('POST', `/projects/${pid}/model/hypotheses`, { graph: GRAPHS.m7 }),
  );
  // X 둘(T-41): 저장되고, 가설은 나눈 그래프마다 한 줄 번호로
  await save('put_model_multi_x', await call('PUT', `/projects/${pid}/docs/model`, { body: GRAPHS.multiX }));
  await save(
    'hypotheses_multi_x',
    await call('POST', `/projects/${pid}/model/hypotheses`, { graph: GRAPHS.multiX }),
  );
  // 열 변수: 매핑에 gender 를 조절(W) 열 변수로 더한 뒤 그 열을 W 로 쓰는 모형 7 판정
  const withColumns = {
    ...mappingBody(sampleSnapshotId),
    columns: [{ kind: 'column', name: 'gender', label: '성별', type: 'W' }],
  };
  await save(
    'doc_mapping_columns',
    await call('PUT', `/projects/${pid}/docs/mapping`, { body: withColumns }),
  );
  await save(
    'match_m7_column',
    await call('POST', `/projects/${pid}/model/match`, { graph: GRAPHS.m7Column, others_as_cov: true }),
  );
  // 위 막대(비교 집단 선택기)가 읽는 확정 표본의 범주 빈도 (서버 기본 기준)
  await save(
    'categories_sample',
    await call('GET', `/projects/${pid}/snapshots/${sampleSnapshotId}/categories`),
  );
  // Y 둘: 매핑에 둘째 종속변수(yv2)를 넣고, X → M → (Y, Y2) 모형을 판정·저장·가설 목록으로
  await save(
    'doc_mapping_two_y',
    await call('PUT', `/projects/${pid}/docs/mapping`, { body: twoYMapping(sampleSnapshotId) }),
  );
  await save('match_two_y', await call('POST', `/projects/${pid}/model/match`, { graph: GRAPHS.twoY }));
  await save('put_model_two_y', await call('PUT', `/projects/${pid}/docs/model`, { body: GRAPHS.twoY }));
  await save(
    'hypotheses_two_y',
    await call('POST', `/projects/${pid}/model/hypotheses`, { graph: GRAPHS.twoY }),
  );
}
