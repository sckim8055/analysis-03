// 6·7단계 API 호출과 react-query 훅 (요청은 모두 src/api/client.ts 의 requestJson 을 지난다).
import { useQuery } from '@tanstack/react-query';
import { ApiError, requestJson } from '../../../api/client';
import type {
  DocPutResult,
  DocRaw,
  Graph,
  HypothesesDocBody,
  HypothesesRequest,
  HypothesesResponse,
  HypothesesResponseRaw,
  MappingDocBody,
  MatchRequest,
  MatchResponse,
  MatchResponseRaw,
  PlanRequest,
  PlanSettingsBody,
  TemplateCatalog,
  TemplateCatalogRaw,
  WorkspaceView,
} from './types';

const p = encodeURIComponent;

export type ModelDocKind = 'mapping' | 'model' | 'hypotheses';

/** 문서 하나 (없으면 null). */
export interface Doc<T> {
  version: number;
  created_at: string;
  body: T;
}

async function getDocOrNull<T>(pid: string, kind: ModelDocKind | 'plan'): Promise<Doc<T> | null> {
  const path = kind === 'plan' ? `/projects/${p(pid)}/plan` : `/projects/${p(pid)}/docs/${p(kind)}`;
  try {
    const d = await requestJson<DocRaw>('GET', path);
    return { version: d.version, created_at: d.created_at, body: d.body as T };
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null;
    throw err;
  }
}

export const modelApi = {
  templates: async (): Promise<TemplateCatalog> =>
    (await requestJson<TemplateCatalogRaw>('GET', '/templates')) as unknown as TemplateCatalog,
  match: async (pid: string, graph: Graph): Promise<MatchResponse> => {
    const body: MatchRequest = { graph: graph as unknown as MatchRequest['graph'], others_as_cov: true };
    return (await requestJson<MatchResponseRaw>('POST', `/projects/${p(pid)}/model/match`, {
      json: body,
    })) as unknown as MatchResponse;
  },
  hypotheses: async (pid: string, graph: Graph): Promise<HypothesesResponse> => {
    const body: HypothesesRequest = { graph: graph as unknown as HypothesesRequest['graph'] };
    return (await requestJson<HypothesesResponseRaw>('POST', `/projects/${p(pid)}/model/hypotheses`, {
      json: body,
    })) as unknown as HypothesesResponse;
  },
  getDoc: getDocOrNull,
  putDoc: (pid: string, kind: ModelDocKind, body: unknown) =>
    requestJson<DocPutResult>('PUT', `/projects/${p(pid)}/docs/${p(kind)}`, { json: { body } }),
  makePlan: (pid: string, settings: PlanSettingsBody) => {
    const body: PlanRequest = { settings };
    return requestJson<DocPutResult>('POST', `/projects/${p(pid)}/plan`, { json: body });
  },
  workspace: (pid: string) => requestJson<WorkspaceView>('GET', `/projects/${p(pid)}/workspace`),
};

export const modelKeys = {
  templates: ['step67', 'templates'] as const,
  doc: (pid: string, kind: ModelDocKind | 'plan') => ['step67', 'doc', pid, kind] as const,
  match: (pid: string, graphJson: string) => ['step67', 'match', pid, graphJson] as const,
  hypotheses: (pid: string, graphJson: string) => ['step67', 'hypotheses', pid, graphJson] as const,
  workspace: (pid: string) => ['step67', 'workspace', pid] as const,
};

export function useTemplates() {
  return useQuery({ queryKey: modelKeys.templates, queryFn: modelApi.templates, staleTime: Infinity });
}

export function useMappingDoc(pid: string) {
  return useQuery({
    queryKey: modelKeys.doc(pid, 'mapping'),
    queryFn: () => getDocOrNull<MappingDocBody>(pid, 'mapping'),
  });
}

export function useModelDoc(pid: string) {
  return useQuery({
    queryKey: modelKeys.doc(pid, 'model'),
    queryFn: () => getDocOrNull<Graph>(pid, 'model'),
  });
}

export function useHypothesesDoc(pid: string) {
  return useQuery({
    queryKey: modelKeys.doc(pid, 'hypotheses'),
    queryFn: () => getDocOrNull<HypothesesDocBody>(pid, 'hypotheses'),
  });
}

export function usePlanDoc(pid: string) {
  return useQuery({
    queryKey: modelKeys.doc(pid, 'plan'),
    queryFn: () => getDocOrNull<{ settings: Record<string, unknown> }>(pid, 'plan'),
  });
}

/** 서버의 작업 상태 (단계 상태·문서 버전). 작업 공간 문맥에 없는 것만 여기서 읽는다. */
export function useWorkspaceView(pid: string) {
  return useQuery({ queryKey: modelKeys.workspace(pid), queryFn: () => modelApi.workspace(pid) });
}

/** 모형 판정 (graphJson 이 바뀔 때마다; 호출하는 쪽이 디바운스한 값을 준다). */
export function useMatch(pid: string, graph: Graph | null, graphJson: string) {
  return useQuery({
    queryKey: modelKeys.match(pid, graphJson),
    queryFn: () => modelApi.match(pid, graph!),
    enabled: graph !== null,
    staleTime: Infinity,
  });
}

export function useHypotheses(pid: string, graph: Graph | null, graphJson: string) {
  return useQuery({
    queryKey: modelKeys.hypotheses(pid, graphJson),
    queryFn: () => modelApi.hypotheses(pid, graph!),
    enabled: graph !== null,
  });
}

/** PlanSettingsBody 의 키 (저장된 계획 설정에서 서버가 채운 키를 빼고 보낼 때 씀). */
export const PLAN_SETTING_KEYS = [
  'unit',
  'sub_factor_entry',
  'mediation_criterion',
  'boot',
  'conf',
  'moments',
  'center',
  'comparison_group',
  'comparison_codes',
  'efa_scope',
  'efa_extraction',
  'efa_mineigen',
  'group_efa',
  'multicategorical',
] as const satisfies readonly (keyof PlanSettingsBody)[];
