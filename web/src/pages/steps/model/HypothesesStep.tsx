// 7단계 가설 확정: 저장한 연구모형(읽기 전용 캔버스) + 가설 패널 + 분석 계획 미리보기.
// 목록 = POST /model/hypotheses (서버가 저장된 가설 문서와 병합). 저장 = PUT /docs/hypotheses.
// 가설별 판정 기준은 가설 문서가 아니라 verdicts 문서에 둔다: POST /hypotheses/{id}/criterion (저장된 가설은 고르는
// 즉시, 아직 저장하지 않은 가설은 가설을 저장한 뒤). 예전 가설 문서의 criteria 는 읽어서 시작값으로 쓰고, 저장할 때
// verdicts 로 옮긴다 (가설 문서에는 더 쓰지 않음).
// 기대 방향만 바꾼 항목의 기본 문장은 서버가 병합할 때 다시 만든다: 저장한 뒤 목록을 다시 받아
// 문장이 바뀌었으면 그 목록을 한 번 더 저장한다 (문서에 방향과 맞지 않는 문장이 남지 않게).
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { api } from '../../../api/client';
import { Button } from '../../../components/Button';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { useWorkspace } from '../../../state/WorkspaceContext';
import {
  modelKeys,
  useAfterDocSaved,
  useHypotheses,
  useHypothesesDoc,
  useModelDoc,
  useVerdictsDoc,
} from './api';
import { ApiErrorView } from './ApiErrorView';
import { edgeLabels, hypothesisElements } from './describe';
import { hypothesesProblems, missingVariablesOf } from './hypothesisProblems';
import { FlowCanvas } from './FlowCanvas';
import { autoLayout, nodeName, normalizeGraph } from './graphState';
import { HypothesisPanel } from './HypothesisPanel';
import {
  applyEdits,
  criteriaFromDoc,
  criteriaToSend,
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
import { useStepActions } from '../actions/StepActions';
import { qk } from '../../../api/hooks';
import type { Criterion, Graph, HypothesesDocBody, HypothesesResponse } from '../../../api/types-model';
import { stableJson } from './util';
import './model.css';
import '../f7/hypotheses.css';

export function HypothesesStep() {
  const { project } = useWorkspace();
  const pid = project.id;
  const modelDoc = useModelDoc(pid);
  const hypDoc = useHypothesesDoc(pid);
  const verdicts = useVerdictsDoc(pid);
  const graph = useMemo(() => (modelDoc.data ? normalizeGraph(modelDoc.data.body) : null), [modelDoc.data]);
  const graphJson = useMemo(() => (graph ? JSON.stringify(graph) : ''), [graph]);
  const hyps = useHypotheses(pid, graph, graphJson);

  let body = null;
  if (modelDoc.isLoading || hypDoc.isLoading || verdicts.isLoading || (graph !== null && hyps.isLoading)) {
    body = <p className="muted">{ko.common.loading}</p>;
  } else if (modelDoc.data === null) {
    body = <p className="notice notice-warn">{ko.hypotheses.needModel}</p>;
  } else if (graph && hyps.data && hypDoc.data !== undefined && verdicts.data !== undefined) {
    // F11: 오류 코드마다 다른 문장 (구조 오류·하위요인·매핑에 없는 변수), 코드만 보여 주지 않음
    const problems = hypothesesProblems(hyps.data, graph);
    const missing = missingVariablesOf(hyps.data);
    body =
      hyps.data.hypotheses.status === 'ok' ? (
        <>
          {problems.length > 0 ? (
            <div className="notice notice-danger" role="alert" data-testid="hyp-problems">
              <ul>
                {problems.map((p, i) => (
                  <li key={i}>{p}</li>
                ))}
              </ul>
            </div>
          ) : null}
          <HypothesesEditor
            key={`${graphJson}|${hypDoc.data?.version ?? 0}`}
            pid={pid}
            graph={graph}
            graphJson={graphJson}
            response={hyps.data}
            stored={hypDoc.data}
            verdicts={verdicts.data?.body.criteria ?? {}}
            saveBlocked={missing.length > 0 ? ko.f11.hypotheses.saveBlocked : null}
          />
        </>
      ) : (
        <div className="notice notice-warn" data-testid="hyp-problems">
          <p>{ko.f11.hypotheses.cannotMake}</p>
          <ul>
            {problems.map((p, i) => (
              <li key={i}>{p}</li>
            ))}
          </ul>
        </div>
      );
  }
  return (
    <section className="step mv-step">
      <h1>{ko.hypotheses.title}</h1>
      <p className="muted">{ko.hypotheses.intro}</p>
      <ApiErrorView error={modelDoc.error ?? hypDoc.error ?? verdicts.error ?? hyps.error} />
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
  /** verdicts 문서의 가설 id 별 판정 기준 (저장된 것) */
  verdicts: Record<string, Criterion>;
  /** F11: 저장을 막는 이유 (모형 변수가 매핑에 없음), 없으면 null */
  saveBlocked?: string | null;
}

function HypothesesEditor({
  pid,
  graph,
  graphJson,
  response,
  stored,
  verdicts,
  saveBlocked = null,
}: EditorProps) {
  const qc = useQueryClient();
  const afterSaved = useAfterDocSaved(pid);
  const toast = useToast();
  const base = response.hypotheses;
  const [edits, setEdits] = useState<Edits>({});
  // 시작값: verdicts 문서가 앞서고, 없으면 예전 가설 문서의 criteria (서버의 판정과 같은 순서)
  const storedCriteria = useMemo(
    () => criteriaFromDoc(base, { ...(stored?.body.criteria ?? {}), ...verdicts }),
    [base, stored, verdicts],
  );
  const [criteria, setCriteria] = useState<CriteriaByKey>(storedCriteria);
  const [sentCriteria, setSentCriteria] = useState<Record<string, Criterion>>(verdicts);
  const savedIds = useMemo(
    () => new Set(stored ? [...walk(stored.body.hypotheses.items)].map((x) => x.id) : []),
    [stored],
  );
  const [focus, setFocus] = useState<{ kind: 'hyp' | 'el'; id: string } | null>(null);

  // 표시 순서(부모 id)와 잠근 번호: 서버가 병합한 값에서 시작한다 (번호 자체는 서버가 매김)
  const serverOrder = useMemo(() => resolveOrder(base, response.order), [base, response.order]);
  const [order, setOrder] = useState<string[]>(serverOrder);
  const [numbers, setNumbers] = useState<Numbers>(() => ({ ...(response.numbers ?? {}) }));

  const list = useMemo(() => applyEdits(base, edits), [base, edits]);
  const body = useMemo(
    () => docBody(list, stored?.body.overrides ?? {}, order, numbers),
    [list, stored, order, numbers],
  );
  const numbersStale =
    order.join('|') !== serverOrder.join('|') || stableJson(numbers) !== stableJson(response.numbers ?? {});
  const differsFromStored =
    stored === null ||
    stableJson(withoutNumbers(stored.body.hypotheses)) !== stableJson(withoutNumbers(list)) ||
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

  /** verdicts 문서에 판정 기준을 보낸다 (가설 문서가 저장된 뒤에만; 바뀐 것만). 보낸 뒤의 verdicts 기준. */
  async function sendCriteria(target: HypothesesResponse['hypotheses'], already: Record<string, Criterion>) {
    let sent = already;
    for (const [id, c] of Object.entries(criteriaToSend(target, criteria, already))) {
      const res = await api.setHypothesisCriterion(pid, id, c);
      sent = res.body.criteria as unknown as Record<string, Criterion>;
    }
    return sent;
  }

  const save = useMutation({
    mutationFn: async () => {
      const first = await api.putDoc<HypothesesDocBody>(pid, 'hypotheses', body);
      // 저장한 문서와 다시 병합한 목록: 방향에 맞춘 기본 문장이 바뀌었으면 그 목록을 한 번 더 저장
      const again = await api.modelHypotheses(pid, graph);
      let res = first;
      let regenerated = false;
      if (
        again.hypotheses.status === 'ok' &&
        stableJson(withoutNumbers(again.hypotheses)) !== stableJson(withoutNumbers(list))
      ) {
        res = await api.putDoc<HypothesesDocBody>(
          pid,
          'hypotheses',
          docBody(again.hypotheses, stored?.body.overrides ?? {}, order, numbers),
        );
        regenerated = true;
      }
      const sent = await sendCriteria(
        again.hypotheses.status === 'ok' ? again.hypotheses : list,
        sentCriteria,
      );
      return { res, regenerated, again, sent };
    },
    onSuccess: ({ res, regenerated, again, sent }) => {
      setSentCriteria(sent);
      void qc.invalidateQueries({ queryKey: qk.doc(pid, 'verdicts', 'latest') });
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

  // 저장된 가설의 판정 기준은 고르는 즉시 verdicts 문서에 저장한다 (가설 문서 버전은 그대로 → 실행이 낡지 않음)
  const criterion = useMutation({
    mutationFn: async ({ id, c }: { id: string; key: string; c: Criterion; prev: Criterion | undefined }) =>
      api.setHypothesisCriterion(pid, id, c),
    onSuccess: (res, { id }) => {
      setSentCriteria(res.body.criteria as unknown as Record<string, Criterion>);
      qc.setQueryData(qk.doc(pid, 'verdicts', 'latest'), res);
      void qc.invalidateQueries({ queryKey: qk.planStatus(pid) });
      toast.show(ko.hypotheses.criterionSaved(numberOf(id)), 'ok');
    },
    onError: (_e, { key, prev }) =>
      setCriteria((c) =>
        prev === undefined
          ? Object.fromEntries(Object.entries(c).filter(([k]) => k !== key))
          : { ...c, [key]: prev },
      ),
  });

  function numberOf(id: string): string {
    return [...walk(list.items)].find((x) => x.id === id)?.display_number ?? id;
  }

  function changeCriterion(key: string, patch: Partial<Criterion>) {
    const prev = criteria[key];
    const next: Criterion = {
      method: prev?.method ?? null,
      multi_index_rule: prev?.multi_index_rule ?? 'any',
      ...patch,
    };
    setCriteria((c) => ({ ...c, [key]: next }));
    const it = [...walk(list.items)].find((x) => x.key === key);
    if (it && savedIds.has(it.id)) {
      const c: Criterion = {
        method: it.kind === 'mediation' ? next.method : null,
        multi_index_rule: next.multi_index_rule,
      };
      criterion.mutate({ id: it.id, key, c, prev });
    }
  }

  // F11: 단계 이동 막대와 아래 저장 단추가 같은 저장 (성공하면 true)
  const saveHypotheses = async () => {
    try {
      await save.mutateAsync();
      return true;
    } catch {
      return false;
    }
  };
  useStepActions({
    dirty: differsFromStored,
    save: saveHypotheses,
    saving: save.isPending,
    saveBlocked: saveBlocked ?? (empty.length > 0 ? ko.f11.actions.hypothesesEmptyText : null),
  });

  const unsavedCriteria = Object.keys(criteriaToSend(list, criteria, sentCriteria)).filter(
    (id) => !savedIds.has(id),
  );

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
          disabled={empty.length > 0 || saveBlocked !== null}
          title={saveBlocked ?? undefined}
          onClick={() => void saveHypotheses()}
        >
          {ko.hypotheses.save}
        </Button>
      </div>
      {save.error ? <ApiErrorView error={save.error} /> : null}
      {criterion.error ? <ApiErrorView error={criterion.error} /> : null}
      {unsavedCriteria.length > 0 ? (
        <p className="mv-small muted" data-testid="criteria-after-save">
          {ko.hypotheses.criteriaAfterSave(unsavedCriteria.map(numberOf).join(', '))}
        </p>
      ) : null}
      <div className="mv-hyp-layout hyp-f7">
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
          onCriterion={changeCriterion}
        />
      </div>
      <PlanPreview pid={pid} canMake={!differsFromStored && !save.isPending} />
    </div>
  );
}
