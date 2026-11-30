// 7단계 가설 확정: 저장한 연구모형(읽기 전용 캔버스) + 가설 패널 + 분석 계획 미리보기.
// 목록 = POST /model/hypotheses (서버가 저장된 가설 문서와 병합). 저장 = PUT /docs/hypotheses.
// 기대 방향만 바꾼 항목의 기본 문장은 서버가 병합할 때 다시 만든다: 저장한 뒤 목록을 다시 받아
// 문장이 바뀌었으면 그 목록을 한 번 더 저장한다 (문서에 방향과 맞지 않는 문장이 남지 않게).
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { qk } from '../../../api/hooks';
import { Button } from '../../../components/Button';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { modelApi, modelKeys, useHypotheses, useHypothesesDoc, useModelDoc, useWorkspaceView } from './api';
import { ApiErrorView } from './ApiErrorView';
import { describeError, edgeLabels, hypothesisElements } from './describe';
import { FlowCanvas } from './FlowCanvas';
import { autoLayout, normalizeGraph } from './graphState';
import { HypothesisPanel } from './HypothesisPanel';
import {
  applyEdits,
  criteriaFromDoc,
  criteriaToDoc,
  docBody,
  emptyTexts,
  walk,
  type CriteriaByKey,
  type Edits,
} from './hypothesisEdits';
import { staleText } from './ModelStep';
import { PlanPreview } from './PlanPreview';
import type { Graph, HypothesesDocBody, HypothesesResponse } from './types';
import { stableJson } from './util';
import './model.css';

export function HypothesesStep() {
  const { project } = useWorkspace();
  const pid = project.id;
  const modelDoc = useModelDoc(pid);
  const hypDoc = useHypothesesDoc(pid);
  const ws = useWorkspaceView(pid);
  const graph = useMemo(() => (modelDoc.data ? normalizeGraph(modelDoc.data.body) : null), [modelDoc.data]);
  const graphJson = useMemo(() => (graph ? JSON.stringify(graph) : ''), [graph]);
  const hyps = useHypotheses(pid, graph, graphJson);
  const stale = staleText(ws.data, 7);

  let body = null;
  if (modelDoc.isLoading || hypDoc.isLoading || (graph !== null && hyps.isLoading)) {
    body = <p className="muted">{ko.common.loading}</p>;
  } else if (modelDoc.data === null) {
    body = <p className="notice notice-warn">{ko.hypotheses.needModel}</p>;
  } else if (graph && hyps.data && hypDoc.data !== undefined) {
    body =
      hyps.data.hypotheses.status === 'ok' ? (
        <HypothesesEditor
          key={`${graphJson}|${hypDoc.data?.version ?? 0}`}
          pid={pid}
          graph={graph}
          graphJson={graphJson}
          response={hyps.data}
          stored={hypDoc.data}
        />
      ) : (
        <div className="notice notice-warn">
          <p>{ko.hypotheses.notMatched}</p>
          <ul>
            {[...hyps.data.match.errors, ...hyps.data.hypotheses.errors]
              .filter((e) => e.code !== 'not_matched')
              .map((e, i) => (
                <li key={i}>{describeError(e, graph)}</li>
              ))}
          </ul>
        </div>
      );
  }
  return (
    <section className="step mv-step">
      <h1>{ko.hypotheses.title}</h1>
      <p className="muted">{ko.hypotheses.intro}</p>
      {stale ? <p className="mv-stale">{stale}</p> : null}
      <ApiErrorView error={modelDoc.error ?? hypDoc.error ?? hyps.error} />
      {body}
    </section>
  );
}

interface EditorProps {
  pid: string;
  graph: Graph;
  graphJson: string;
  response: HypothesesResponse;
  stored: { version: number; body: HypothesesDocBody } | null;
}

function HypothesesEditor({ pid, graph, graphJson, response, stored }: EditorProps) {
  const qc = useQueryClient();
  const toast = useToast();
  const base = response.hypotheses;
  const [edits, setEdits] = useState<Edits>({});
  const storedCriteria = useMemo(() => criteriaFromDoc(base, stored?.body.criteria), [base, stored]);
  const [criteria, setCriteria] = useState<CriteriaByKey>(storedCriteria);
  const [focus, setFocus] = useState<{ kind: 'hyp' | 'el'; id: string } | null>(null);

  const list = useMemo(() => applyEdits(base, edits), [base, edits]);
  const criteriaDoc = useMemo(() => criteriaToDoc(list, criteria), [list, criteria]);
  const body = useMemo(
    () => docBody(list, criteriaDoc, stored?.body.overrides ?? {}),
    [list, criteriaDoc, stored],
  );
  const differsFromStored =
    stored === null ||
    stableJson(stored.body.hypotheses) !== stableJson(list) ||
    stableJson(stored.body.criteria ?? {}) !== stableJson(criteriaDoc);
  const empty = emptyTexts(list);

  const state = useMemo(() => ({ graph, positions: autoLayout(graph) }), [graph]);
  const labels = useMemo(() => edgeLabels(list.items, graph), [list.items, graph]);
  const { highlight, focusedHyps } = useMemo(() => {
    const hl = new Set<string>();
    const fh = new Set<string>();
    if (focus?.kind === 'hyp') {
      const it = [...walk(list.items)].find((x) => x.id === focus.id);
      if (it) for (const id of hypothesisElements(it, graph)) hl.add(id);
      fh.add(focus.id);
    } else if (focus?.kind === 'el') {
      hl.add(focus.id);
      for (const it of list.items) if (hypothesisElements(it, graph).includes(focus.id)) fh.add(it.id);
    }
    return { highlight: hl, focusedHyps: fh };
  }, [focus, list.items, graph]);

  const save = useMutation({
    mutationFn: async () => {
      const first = await modelApi.putDoc(pid, 'hypotheses', body);
      // 저장한 문서와 다시 병합한 목록: 방향에 맞춘 기본 문장이 바뀌었으면 그 목록을 한 번 더 저장
      const again = await modelApi.hypotheses(pid, graph);
      if (again.hypotheses.status === 'ok' && stableJson(again.hypotheses) !== stableJson(list)) {
        const second = await modelApi.putDoc(
          pid,
          'hypotheses',
          docBody(again.hypotheses, criteriaToDoc(again.hypotheses, criteria), stored?.body.overrides ?? {}),
        );
        return { res: second, regenerated: true, again };
      }
      return { res: first, regenerated: false, again };
    },
    onSuccess: ({ res, regenerated, again }) => {
      toast.show(
        regenerated
          ? ko.hypotheses.savedRegenerated(String(res.version))
          : ko.hypotheses.saved(String(res.version)),
        'ok',
      );
      qc.setQueryData(modelKeys.hypotheses(pid, graphJson), again);
      qc.setQueryData(modelKeys.doc(pid, 'hypotheses'), {
        version: res.version,
        created_at: res.created_at,
        body: res.body,
      });
      void qc.invalidateQueries({ queryKey: modelKeys.workspace(pid) });
      void qc.invalidateQueries({ queryKey: qk.docs(pid) });
    },
  });

  return (
    <div className="mv-editor">
      <p className="mv-small muted">
        {response.merged_with_version !== null
          ? ko.hypotheses.merged(String(response.merged_with_version))
          : ko.hypotheses.fresh}
        {differsFromStored ? <strong className="mv-dirty">{` ${ko.hypotheses.unsaved}`}</strong> : null}
      </p>
      <div className="step-actions">
        <Button
          variant="primary"
          busy={save.isPending}
          disabled={empty.length > 0}
          onClick={() => save.mutate()}
        >
          {ko.hypotheses.save}
        </Button>
      </div>
      {save.error ? <ApiErrorView error={save.error} /> : null}
      <div className="mv-hyp-layout">
        <div className="mv-center">
          <p className="mv-small muted">{ko.hypotheses.highlightHint}</p>
          <FlowCanvas
            state={state}
            mode="view"
            ariaLabel={ko.hypotheses.canvasLabel}
            selected={focus?.kind === 'el' ? [focus.id] : []}
            onSelect={(ids) => setFocus(ids[0] ? { kind: 'el', id: ids[0] } : null)}
            highlight={highlight}
            labels={labels}
          />
        </div>
        <HypothesisPanel
          list={list}
          edits={edits}
          criteria={criteria}
          focused={focusedHyps}
          onFocus={(id) => setFocus((f) => (f?.kind === 'hyp' && f.id === id ? null : { kind: 'hyp', id }))}
          onEdit={(key, patch) => setEdits((e) => ({ ...e, [key]: { ...e[key], ...patch } }))}
          onCriterion={(key, patch) =>
            setCriteria((c) => ({
              ...c,
              [key]: {
                method: c[key]?.method ?? null,
                multi_index_rule: c[key]?.multi_index_rule ?? 'any',
                ...patch,
              },
            }))
          }
        />
      </div>
      <PlanPreview pid={pid} canMake={!differsFromStored && !save.isPending} />
    </div>
  );
}
