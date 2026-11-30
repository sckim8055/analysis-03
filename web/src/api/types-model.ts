// 6·7단계(연구모형·가설) 자료형.
// 바깥 응답 모양은 생성 타입(schema.d.ts)을 쓰고, 생성 타입이 `{[key]: unknown}` 으로만 적은 안쪽
// (그래프·대응 결과·가설 목록·계획 본문)은 서버 패키지(modelspec, planner)의 to_dict 를 옮겨 적는다.
import type { components } from './schema';
import type { MappingColumnType, MappingDoc, MappingVariableDoc } from './types-analysis';

type S = components['schemas'];

export type MatchResponseRaw = S['MatchResponse'];
export type HypothesesResponseRaw = S['HypothesesResponse'];
export type TemplateCatalogRaw = S['TemplateCatalog'];
export type TemplateCardRaw = S['TemplateCard'];
export type MatchRequest = S['MatchRequest'];
export type HypothesesRequest = S['HypothesesRequest'];

// ---- 그래프 (modelspec.graph) ----
export type Role = 'X' | 'M' | 'W' | 'Z' | 'Y' | 'COV';
export const ROLES: readonly Role[] = ['X', 'M', 'W', 'Z', 'Y', 'COV'];

export interface GraphNode {
  id: string;
  role: Role;
  variable: string | null;
  label: string | null;
}

export interface PathEdge {
  source: string;
  target: string;
}

export interface ModerationEdge {
  moderator: string;
  source: string;
  target: string;
  co_moderator: string | null;
}

export interface Graph {
  nodes: GraphNode[];
  paths: PathEdge[];
  moderations: ModerationEdge[];
  options: { cov_scope: 'all' };
  decisions: Record<string, unknown>[];
}

// ---- 대응 결과 (modelspec.matching.MatchResult.to_dict) ----
export interface GraphError {
  code: string;
  detail: Record<string, unknown>;
}

export interface EdgeDiff {
  kind: 'path' | 'moderation';
  source: string;
  target: string;
  moderators?: string[];
  /** 서버가 만든 사용자 용어 문장 (예: "신뢰성 → 성과") */
  text: string;
}

export interface Candidate {
  model: number;
  n_mediators: number;
  distance: number;
  assignment: Record<string, string | null>;
  missing_nodes: string[];
  extra_nodes: string[];
  missing: EdgeDiff[];
  extra: EdgeDiff[];
}

export interface MatchArguments {
  model: number;
  y: string | null;
  x: string | null;
  m: (string | null)[];
  w: string | null;
  z: string | null;
  cov: string[];
}

export interface MatchResult {
  status: 'matched' | 'ambiguous' | 'no_match' | 'regression' | 'error';
  model: number | null;
  n_mediators: number | null;
  assignment: Record<string, string> | null;
  arguments: MatchArguments | null;
  predictors: string[];
  candidates: Candidate[];
  matches: { model: number; n_mediators: number; assignment: Record<string, string> }[];
  errors: GraphError[];
  decisions: Record<string, unknown>[];
}

export interface ExpandedMatch {
  graph: Graph;
  match: MatchResult;
}

export interface MatchResponse {
  match: MatchResult;
  expanded: ExpandedMatch[];
  /** 다중 X·Y: 나눈 그래프가 모두 지원 모형·회귀인지 (T-41) */
  supported?: boolean;
}

// ---- 가설 (modelspec.hypotheses) ----
export type HypothesisKind = 'direct' | 'mediation' | 'moderation' | 'moderated_mediation';
export type Expected = '+' | '−' | null;

export interface HypothesisItem {
  id: string;
  key: string;
  kind: HypothesisKind;
  nodes: string[];
  roles: string[];
  variables: string[];
  labels: string[];
  expected: Expected;
  text: string;
  text_edited: boolean;
  analysis: Record<string, unknown>;
  children: HypothesisItem[];
  /** 서버 표시 번호 (H1, H1-1 …; T-41). id 는 내부 키라 번호로 보이지 않는다 */
  display_number?: string | null;
  /** X·Y 가 여럿일 때 이 가설이 속한 나눈 그래프 (노드 id; T-41) */
  expansion?: { x: string | null; y: string | null } | null;
}

export interface HypothesisList {
  status: 'ok' | 'error';
  model: number | null;
  items: HypothesisItem[];
  errors: GraphError[];
  decisions: Record<string, unknown>[];
}

/** 잠근 표시 번호 (T-41 가설 문서 numbers) */
export interface NumberSpec {
  number: string;
  locked: boolean;
}

export interface HypothesesResponse {
  hypotheses: HypothesisList;
  merged_with_version: number | null;
  match: MatchResult;
  /** 사용자가 바꾼 순서 (부모 id 목록; 바꾸지 않았으면 null = 기본 순서) */
  order?: string[] | null;
  numbers?: Record<string, NumberSpec>;
  display_numbers?: Record<string, string>;
}

export type MediationMethod = 'bootstrap' | 'sobel' | 'baron_kenny';
export type MultiIndexRule = 'any' | 'all' | 'manual';

export interface Criterion {
  method: MediationMethod | null;
  multi_index_rule: MultiIndexRule;
}

/** 가설 문서 본문 (server.schemas.HypothesesDoc) */
export interface HypothesesDocBody {
  hypotheses: HypothesisList;
  criteria: Record<string, Criterion>;
  overrides: Record<string, { status: string; reason: string }>;
  order?: string[] | null;
  numbers?: Record<string, NumberSpec>;
}

// ---- 템플릿 (planner.templates) ----
export interface TemplateCard {
  id: string;
  number: number | null;
  group: string | null;
  title: string;
  default_options_text?: string;
  shape?: Record<string, unknown>;
  graph: Graph;
  verified: boolean;
  verification: { status: string; reason?: string };
  hypothesis_kinds?: Record<string, number>;
}

export interface TemplateCatalog {
  groups: { id: string; title: string }[];
  templates: TemplateCard[];
  blank: TemplateCard;
}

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
