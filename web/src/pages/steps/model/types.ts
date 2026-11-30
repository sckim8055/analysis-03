// 6·7단계(연구모형·가설) 자료형.
// 바깥 응답 모양은 생성 타입(schema.d.ts)을 쓰고, 생성 타입이 `{[key]: unknown}` 으로만 적은 안쪽
// (그래프·대응 결과·가설 목록·계획 본문)은 서버 패키지(modelspec, planner)의 to_dict 를 옮겨 적는다.
import type { components } from '../../../api/schema';

type S = components['schemas'];

export type MatchResponseRaw = S['MatchResponse'];
export type HypothesesResponseRaw = S['HypothesesResponse'];
export type TemplateCatalogRaw = S['TemplateCatalog'];
export type TemplateCardRaw = S['TemplateCard'];
export type WorkspaceView = S['Workspace'];
export type DocRaw = S['Doc'];
export type DocPutResult = S['DocPutResult'];
export type PlanSettingsBody = S['PlanSettingsBody'];
export type MatchRequest = S['MatchRequest'];
export type HypothesesRequest = S['HypothesesRequest'];
export type PlanRequest = S['PlanRequest'];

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
}

export interface HypothesisList {
  status: 'ok' | 'error';
  model: number | null;
  items: HypothesisItem[];
  errors: GraphError[];
  decisions: Record<string, unknown>[];
}

export interface HypothesesResponse {
  hypotheses: HypothesisList;
  merged_with_version: number | null;
  match: MatchResult;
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

// ---- 계획 (planner.build.Plan.to_dict 중 화면에 쓰는 부분) ----
export interface PlanIssue {
  code: string;
  level: 'error' | 'warning' | 'info';
  detail: Record<string, unknown>;
}

export interface PlanLink {
  hypothesis: string;
  parent: string | null;
  kind: HypothesisKind;
  analysis: string | null;
  criterion: string | null;
  multi_index_rule: string;
  separately_estimated: boolean;
  method: string | null;
  model: number | null;
  decision: Record<string, unknown> | null;
}

export interface PlanBody {
  settings: Record<string, unknown>;
  links: PlanLink[];
  issues: PlanIssue[];
  analyses: { id: string; section: string; purpose: string; separately_estimated: boolean }[];
}

// ---- 매핑 문서 (server.schemas.MappingDoc) ----
export type VariableType = 'independent' | 'mediator' | 'moderator' | 'dependent' | 'control' | 'other';
export const VARIABLE_TYPES: readonly VariableType[] = [
  'independent',
  'mediator',
  'moderator',
  'dependent',
  'control',
  'other',
];

export interface MappedVariable {
  name: string;
  label: string | null;
  type: VariableType;
  sub_factors: { name: string; label: string | null; items: { name: string; reverse: boolean }[] }[];
}

export interface MappingDocBody {
  sample_snapshot_id: string;
  variables: MappedVariable[];
}
