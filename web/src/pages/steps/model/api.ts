// 6·7단계 react-query 훅. 요청 함수는 모두 src/api/client.ts 의 api 하나에 있다.
// 문서(매핑·연구모형·가설)와 계획은 다른 단계와 같은 키(qk)를 쓴다 — 한 단계에서 저장하면 다른 단계도 새로 읽음.
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback } from 'react';
import { api } from '../../../api/client';
import { qk, useDoc } from '../../../api/hooks';
import type { DocKind } from '../../../api/types';
import type { DocPutResult } from '../../../api/types-analysis';
import type { Graph, HypothesesDocBody, MappingDocBody, VerdictsDocBody } from '../../../api/types-model';
import { useWorkspace } from '../../../state/WorkspaceContext';

export const modelKeys = {
  match: (pid: string, graphJson: string) => ['step67', 'match', pid, graphJson] as const,
  hypotheses: (pid: string, graphJson: string) => ['step67', 'hypotheses', pid, graphJson] as const,
};

export function useTemplates() {
  return useQuery({ queryKey: qk.templates, queryFn: api.templates, staleTime: Infinity });
}

export const useMappingDoc = (pid: string) => useDoc<MappingDocBody>(pid, 'mapping');
export const useModelDoc = (pid: string) => useDoc<Graph>(pid, 'model');
export const useHypothesesDoc = (pid: string) => useDoc<HypothesesDocBody>(pid, 'hypotheses');
/** 수동 판정·가설별 판정 기준 문서 (T-41 verdicts; 없으면 null) */
export const useVerdictsDoc = (pid: string) => useDoc<VerdictsDocBody>(pid, 'verdicts');

/**
 * 문서를 저장한 뒤: 캐시에 저장된 문서를 넣고, 버전 목록·작업 상태(단계 상태)·계획 상태를 다시 읽는다.
 * (서버가 문서 버전으로 단계 상태와 "계획이 낡음"을 정하므로)
 */
export function useAfterDocSaved(pid: string) {
  const qc = useQueryClient();
  const { refreshWorkspace } = useWorkspace();
  return useCallback(
    (kind: DocKind, res: DocPutResult) => {
      qc.setQueryData(qk.doc(pid, kind, 'latest'), res);
      void qc.invalidateQueries({ queryKey: qk.docVersions(pid, kind) });
      void qc.invalidateQueries({ queryKey: qk.planStatus(pid) });
      void refreshWorkspace();
    },
    [qc, pid, refreshWorkspace],
  );
}

/** 모형 판정 (graphJson 이 바뀔 때마다; 호출하는 쪽이 디바운스한 값을 준다). */
export function useMatch(pid: string, graph: Graph | null, graphJson: string) {
  return useQuery({
    queryKey: modelKeys.match(pid, graphJson),
    queryFn: () => api.matchModel(pid, graph!),
    enabled: graph !== null,
    staleTime: Infinity,
  });
}

export function useHypotheses(pid: string, graph: Graph | null, graphJson: string) {
  return useQuery({
    queryKey: modelKeys.hypotheses(pid, graphJson),
    queryFn: () => api.modelHypotheses(pid, graph!),
    enabled: graph !== null,
  });
}
