// 6·7단계(연구모형·가설) 자료형. 바탕은 생성 타입(schema.d.ts; T-41 부터 그래프·대응 결과·가설 목록의 모양이
// 적혀 있음)이고, 생성 타입이 그냥 string 으로 적은 값 가운데 화면이 값마다 갈라 그리는 것(노드 역할, 대응 상태,
// 가설 종류·기대 방향)만 서버 패키지(modelspec)의 값 목록으로 좁힌다. `{[key]: unknown}` (추가 필드 허용)은 뗀다.
import type { components } from './schema';
import type { MappingColumnType, MappingDoc, MappingVariableDoc } from './types-analysis';

type S = components['schemas'];
/** 생성 타입에서 `[key: string]: unknown` (추가 필드 허용) 을 떼어 이름 있는 필드만 남긴다 (한 겹). */
type K<T> = { [P in keyof T as string extends P ? never : number extends P ? never : P]: T[P] };

export type MatchRequest = S['MatchRequest'];
export type HypothesesRequest = S['HypothesesRequest'];

// ---- 그래프 (modelspec.graph) ----
export type Role = 'X' | 'M' | 'W' | 'Z' | 'Y' | 'COV';
export const ROLES: readonly Role[] = ['X', 'M', 'W', 'Z', 'Y', 'COV'];

export type GraphNode = Omit<K<S['GraphNode']>, 'role' | 'label'> & { role: Role; label: string | null };
export type PathEdge = K<S['GraphPath']>;
export type ModerationEdge = Omit<K<S['GraphModeration']>, 'co_moderator'> & { co_moderator: string | null };
export type Graph = Omit<K<S['Graph']>, 'nodes' | 'paths' | 'moderations' | 'options'> & {
  nodes: GraphNode[];
  paths: PathEdge[];
  moderations: ModerationEdge[];
  options: K<S['GraphOptions']>;
};

// ---- 대응 결과 (modelspec.matching.MatchResult.to_dict) ----
export type GraphError = K<S['GraphError']>;
export type EdgeDiff = K<S['EdgeDescription']>;
export type Candidate = K<S['MatchCandidate']>;
export type MatchStatus = 'matched' | 'ambiguous' | 'no_match' | 'regression' | 'error';
export type MatchResult = Omit<K<S['MatchResult']>, 'status'> & { status: MatchStatus };
export type ExpandedMatch = Omit<K<S['ExpandedGraph']>, 'graph' | 'match'> & {
  graph: Graph;
  match: MatchResult;
};
export type MatchResponse = Omit<K<S['MatchResponse']>, 'match' | 'expanded'> & {
  match: MatchResult;
  expanded: ExpandedMatch[];
};

// ---- 가설 (modelspec.hypotheses) ----
export type HypothesisKind = 'direct' | 'mediation' | 'moderation' | 'moderated_mediation';
export type Expected = '+' | '−' | null;

export type HypothesisItem = Omit<K<S['HypothesisItem']>, 'kind' | 'expected' | 'children'> & {
  kind: HypothesisKind;
  expected: Expected;
  children: HypothesisItem[];
};

export type HypothesisList = Omit<K<S['HypothesisList']>, 'status' | 'items'> & {
  status: 'ok' | 'error';
  items: HypothesisItem[];
};

/** 잠근 표시 번호 (T-41 가설 문서 numbers) */
export type NumberSpec = K<S['NumberSpec']>;

export type HypothesesResponse = Omit<K<S['HypothesesResponse']>, 'hypotheses' | 'match'> & {
  hypotheses: HypothesisList;
  match: MatchResult;
};

export type MediationMethod = 'bootstrap' | 'sobel' | 'baron_kenny';
export type MultiIndexRule = 'any' | 'all' | 'manual';

export interface Criterion {
  method: MediationMethod | null;
  multi_index_rule: MultiIndexRule;
}

/** 판정 문서 본문 (server.schemas.VerdictsDoc): 가설 id 별 수동 판정·판정 기준 (가설 문서와 따로 저장) */
export interface VerdictsDocBody {
  overrides: Record<string, { status: string; reason: string }>;
  criteria: Record<string, Criterion>;
}

/** 가설 문서 본문 (server.schemas.HypothesesDoc; criteria 는 예전 방식 — 이제 verdicts 문서에 둔다) */
export interface HypothesesDocBody {
  hypotheses: HypothesisList;
  criteria: Record<string, Criterion>;
  overrides: Record<string, { status: string; reason: string }>;
  order?: string[] | null;
  numbers?: Record<string, NumberSpec>;
}

// ---- 템플릿 (planner.templates) ----
/** 템플릿 카드. 빈 캔버스 카드(blank)는 번호·묶음이 없어 number·group 이 null 이다. */
export type TemplateCard = Omit<K<S['TemplateCard']>, 'graph' | 'number' | 'group' | 'verification'> & {
  graph: Graph;
  number: number | null;
  group: string | null;
  /** planner.templates 의 검증 표시 (생성 타입은 `{[key]: unknown}`) */
  verification: { status: string; reason?: string };
};

export type TemplateCatalog = Omit<K<S['TemplateCatalog']>, 'templates' | 'blank' | 'groups'> & {
  groups: { id: string; title: string }[];
  templates: TemplateCard[];
  blank: TemplateCard;
};

// ---- 매핑 문서 (server.schemas.MappingDoc): 4단계와 같은 타입 ----
export { VARIABLE_TYPES } from './types-analysis';
export type { VariableType } from './types-analysis';
/**
 * 연구모형에 놓을 수 있는 변수: 척도 변수(문항 묶음) 또는 열 변수(인구통계 열 하나; column 이 있음).
 * 열 변수의 조절변수 종류는 서버가 저장할 때 정한 값 (mapping.columns[].derived).
 */
export type MappedVariable = MappingVariableDoc & {
  column?: { type: MappingColumnType; moderator_kind: string | null; reference_code: number | null };
};
export type MappingDocBody = MappingDoc;

const COLUMN_VARIABLE_TYPE: Record<MappingColumnType, MappingVariableDoc['type']> = {
  X: 'independent',
  W: 'moderator',
  Z: 'moderator',
  COV: 'control',
  G: 'other',
};

/** 매핑 문서 → 연구모형 변수 목록 (척도 변수 다음에 열 변수). */
export function modelVariables(doc: MappingDoc): MappedVariable[] {
  return [
    ...doc.variables,
    ...(doc.columns ?? []).map((c) => ({
      name: c.name,
      label: c.label ?? null,
      type: COLUMN_VARIABLE_TYPE[c.type],
      sub_factors: [],
      column: {
        type: c.type,
        moderator_kind: c.derived?.moderator_kind ?? null,
        reference_code: c.derived?.reference_code ?? null,
      },
    })),
  ];
}
