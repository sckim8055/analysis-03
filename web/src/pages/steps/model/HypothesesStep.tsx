// 7단계 가설 확정: 저장한 연구모형(읽기 전용 캔버스) + 가설 패널 + 분석 계획 미리보기.
// 목록 = POST /model/hypotheses (서버가 저장된 가설 문서와 병합). 저장 = PUT /docs/hypotheses.
// 기대 방향만 바꾼 항목의 기본 문장은 서버가 병합할 때 다시 만든다: 저장한 뒤 목록을 다시 받아
// 문장이 바뀌었으면 그 목록을 한 번 더 저장한다 (문서에 방향과 맞지 않는 문장이 남지 않게).
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { api } from '../../../api/client';
import { Button } from '../../../components/Button';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { modelKeys, useAfterDocSaved, useHypotheses, useHypothesesDoc, useModelDoc } from './api';
import { ApiErrorView } from './ApiErrorView';
import { describeError, edgeLabels, hypothesisElements } from './describe';
import { FlowCanvas } from './FlowCanvas';
import { autoLayout, nodeName, normalizeGraph } from './graphState';
import { HypothesisPanel } from './HypothesisPanel';
import {
  applyEdits,
  criteriaFromDoc,
  criteriaToDoc,
  docBody,
  emptyTexts,
  moveTo,
  resolveOrder,
  walk,
  type Numbers,
  withoutNumbers,
  type CriteriaByKey,
  type Edits,
} from './hypothesisEdits';
import { PlanPreview } from './PlanPreview';
import type { Graph, HypothesesDocBody, HypothesesResponse } from '../../../api/types-model';
import { stableJson } from './util';
import './model.css';

export function HypothesesStep() {
  const { project } = useWorkspace();
  const pid = project.id;
  const modelDoc = useModelDoc(pid);
  const hypDoc = useHypothesesDoc(pid);
  const graph = useMemo(() => (modelDoc.data ? normalizeGraph(modelDoc.data.body) : null), [modelDoc.data]);
  const graphJson = useMemo(() => (graph ? JSON.stringify(graph) : ''), [graph]);
  const hyps = useHypotheses(pid, graph, graphJson);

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
  const afterSaved = useAfterDocSaved(pid);
  const toast = useToast();
  const base = response.hypotheses;
  const [edits, setEdits] = useState<Edits>({});
  const storedCriteria = useMemo(() => criteriaFromDoc(base, stored?.body.criteria), [base, stored]);
  const [criteria, setCriteria] = useState<CriteriaByKey>(storedCriteria);
  const [focus, setFocus] = useState<{ kind: 'hyp' | 'el'; id: string } | null>(null);

  // 표시 순서(부모 id)와 잠근 번호: 서버가 병합한 값에서 시작한다 (번호 자체는 서버가 매김)
  const serverOrder = useMemo(() => resolveOrder(base, response.order), [base, response.order]);
  const [order, setOrder] = useState<string[]>(serverOrder);
  const [numbers, setNumbers] = useState<Numbers>(() => ({ ...(response.numbers ?? {}) }));

  const list = useMemo(() => applyEdits(base, edits), [base, edits]);
  const criteriaDoc = useMemo(() => criteriaToDoc(list, criteria), [list, criteria]);
  const body = useMemo(
    () => docBody(list, criteriaDoc, stored?.body.overrides ?? {}, order, numbers),
    [list, criteriaDoc, stored, order, numbers],
  );
  const numbersStale =
    order.join('|') !== serverOrder.join('|') || stableJson(numbers) !== stableJson(response.numbers ?? {});
  const differsFromStored =
    stored === null ||
    stableJson(withoutNumbers(stored.body.hypotheses)) !== stableJson(withoutNumbers(list)) ||
    stableJson(stored.body.criteria ?? {}) !== stableJson(criteriaDoc) ||
    stableJson(stored.body.order ?? null) !== stableJson(body.order ?? null) ||
    stableJson(stored.body.numbers ?? {}) !== stableJson(body.numbers ?? {});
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
      const first = await api.putDoc<HypothesesDocBody>(pid, 'hypotheses', body);
      // 저장한 문서와 다시 병합한 목록: 방향에 맞춘 기본 문장이 바뀌었으면 그 목록을 한 번 더 저장
      const again = await api.modelHypotheses(pid, graph);
      if (
        again.hypotheses.status === 'ok' &&
        stableJson(withoutNumbers(again.hypotheses)) !== stableJson(withoutNumbers(list))
      ) {
        const second = await api.putDoc<HypothesesDocBody>(
          pid,
          'hypotheses',
          docBody(
            again.hypotheses,
            criteriaToDoc(again.hypotheses, criteria),
            stored?.body.overrides ?? {},
            order,
            numbers,
          ),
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
      afterSaved('hypotheses', res);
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
          nameOf={(id) => nodeName(graph, id)}
          order={order}
          numbers={numbers}
          numbersStale={numbersStale}
          onMove={(id, to) => setOrder((o) => moveTo(o, id, to))}
          onNumber={(id, spec) =>
            setNumbers((n) =>
              spec === null
                ? Object.fromEntries(Object.entries(n).filter(([k]) => k !== id))
                : { ...n, [id]: spec },
            )
          }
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
