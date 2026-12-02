// 6단계 연구모형 빌더: 변수 목록 · 캔버스(+공변량 칩) · 모형 판정 패널 · 구조 편집 양식.
// 저장 = PUT /docs/model (버전). 판정 = POST /model/match (디바운스). 모형 상태는 graphState 하나.
import { useMutation } from '@tanstack/react-query';
import { useCallback, useEffect, useMemo, useReducer, useState } from 'react';
import { api } from '../../../api/client';
import { Button } from '../../../components/Button';
import { Collapsible } from '../../../components/Collapsible';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { useAfterDocSaved, useMappingDoc, useMatch, useModelDoc } from './api';
import { ApiErrorView, graphErrorsOf } from './ApiErrorView';
import { errorsByElement } from './describe';
import { missingVariablesOf, missingVariablesText } from './hypothesisProblems';
import { FlowCanvas } from './FlowCanvas';
import {
  graphKey,
  historyReducer,
  initialHistory,
  nodeName,
  normalizeGraph,
  toApiGraph,
  type Pos,
} from './graphState';
import { MatchPanel } from './MatchPanel';
import { useStepActions } from '../actions/StepActions';
import { Palette } from './Palette';
import { StructureForm } from './StructureForm';
import { TemplatePicker } from './TemplatePicker';
import { roleForType } from './templates';
import { modelVariables, type Graph, type GraphError, type MappedVariable } from '../../../api/types-model';
import { isTypingTarget, MATCH_DEBOUNCE_MS, useDebounced } from './util';
import './model.css';
import '../f7/model.css';

export function ModelStep({ debounceMs = MATCH_DEBOUNCE_MS }: { debounceMs?: number }) {
  const { project } = useWorkspace();
  const pid = project.id;
  const mapping = useMappingDoc(pid);
  const modelDoc = useModelDoc(pid);
  if (mapping.isLoading || modelDoc.isLoading) return <p className="muted">{ko.common.loading}</p>;
  const error = mapping.error ?? modelDoc.error;
  return (
    <section className="step mv-step">
      <h1>{ko.model.title}</h1>
      {error ? <ApiErrorView error={error} /> : null}
      {mapping.data === null ? <p className="notice notice-warn">{ko.model.needMapping}</p> : null}
      {mapping.data && modelDoc.data !== undefined ? (
        <ModelEditor
          pid={pid}
          variables={modelVariables(mapping.data.body)}
          saved={modelDoc.data}
          debounceMs={debounceMs}
        />
      ) : null}
    </section>
  );
}

interface EditorProps {
  pid: string;
  variables: MappedVariable[];
  saved: { version: number; body: Graph } | null;
  debounceMs: number;
}

function ModelEditor({ pid, variables, saved, debounceMs }: EditorProps) {
  const afterSaved = useAfterDocSaved(pid);
  const toast = useToast();
  const [h, dispatch] = useReducer(historyReducer, saved, (s) =>
    initialHistory(s ? normalizeGraph(s.body) : undefined),
  );
  const [savedKey, setSavedKey] = useState(() => (saved ? graphKey(normalizeGraph(saved.body)) : null));
  const [savedVersion, setSavedVersion] = useState(saved?.version ?? null);
  const [selected, setSelected] = useState<string[]>([]);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [saveErrors, setSaveErrors] = useState<GraphError[]>([]);

  const graph = h.present.graph;
  const apiGraph = useMemo(() => toApiGraph(h.present), [h.present]);
  const graphJson = useMemo(() => JSON.stringify(apiGraph), [apiGraph]);
  const debouncedJson = useDebounced(graphJson, debounceMs);
  const debouncedGraph = useMemo(() => {
    const g = JSON.parse(debouncedJson) as Graph;
    return g.nodes.length === 0 ? null : g;
  }, [debouncedJson]);
  const match = useMatch(pid, debouncedGraph, debouncedJson);
  const dirty = graphKey(graph) !== savedKey;

  const errors = useMemo(() => {
    const list = [
      ...(match.data && debouncedJson === graphJson ? match.data.match.errors : []),
      ...saveErrors,
    ];
    return errorsByElement(list, graph);
  }, [match.data, debouncedJson, graphJson, saveErrors, graph]);

  const save = useMutation({
    mutationFn: () => api.putDoc<Graph>(pid, 'model', apiGraph),
    onSuccess: (res) => {
      setSaveErrors([]);
      setSavedKey(graphKey(normalizeGraph(res.body as Graph)));
      setSavedVersion(res.version);
      toast.show(res.created ? ko.model.saved(String(res.version)) : ko.model.savedSame, 'ok');
      afterSaved('model', res);
    },
    onError: (err) => setSaveErrors(graphErrorsOf(err)),
  });

  const place = useCallback(
    (v: MappedVariable, position?: Pos) => {
      const role = roleForType(v.type, graph.nodes);
      if (role === null) return;
      dispatch({ type: 'addNode', variable: v.name, role, label: v.label ?? null, position });
    },
    [graph.nodes],
  );

  const onDropVariable = useCallback(
    (name: string, position: Pos) => {
      const v = variables.find((x) => x.name === name);
      if (v) place(v, position);
    },
    [variables, place],
  );

  // 되돌리기 단축키 (Ctrl/⌘+Z, Ctrl/⌘+Shift+Z, Ctrl/⌘+Y): 글자 입력 중이거나 대화상자가 열려 있으면 쓰지 않는다
  useEffect(() => {
    if (pickerOpen) return;
    function onKeyDown(e: globalThis.KeyboardEvent) {
      if (isTypingTarget(e.target) || !(e.ctrlKey || e.metaKey)) return;
      const key = e.key.toLowerCase();
      if (key === 'z' && !e.shiftKey) {
        e.preventDefault();
        dispatch({ type: 'undo' });
      } else if ((key === 'z' && e.shiftKey) || key === 'y') {
        e.preventDefault();
        dispatch({ type: 'redo' });
      }
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [pickerOpen]);

  // F11: 단계 이동 막대와 아래 저장 단추가 같은 저장 (성공하면 true)
  const saveModel = useCallback(async () => {
    try {
      await save.mutateAsync();
      return true;
    } catch {
      return false;
    }
  }, [save]);
  useStepActions({ dirty, save: saveModel, saving: save.isPending });

  const covariates = graph.nodes.filter((n) => n.role === 'COV');
  // F11: 서버가 알려 준, 노드가 가리키지만 지금 매핑에 없는 변수 (마지막 판정 결과 기준)
  const missingText = match.data ? missingVariablesText(missingVariablesOf(match.data), true) : null;
  return (
    <div className="mv-editor">
      <p className="muted mv-small">{ko.modelF7.canvasHint}</p>
      <p className="mv-small">
        {savedVersion !== null ? ko.model.savedVersion(String(savedVersion)) : ko.model.notSaved}
        {dirty ? <strong className="mv-dirty">{` ${ko.model.unsaved}`}</strong> : null}
      </p>
      <div className="mv-toolbar" role="toolbar" aria-label={ko.model.toolbar}>
        <Button onClick={() => setPickerOpen(true)}>{ko.model.templates}</Button>
        <Button onClick={() => dispatch({ type: 'autoLayout' })}>{ko.model.autoLayout}</Button>
        <Button onClick={() => dispatch({ type: 'undo' })} disabled={h.past.length === 0}>
          {ko.model.undo}
        </Button>
        <Button onClick={() => dispatch({ type: 'redo' })} disabled={h.future.length === 0}>
          {ko.model.redo}
        </Button>
        <Button
          variant="danger"
          disabled={selected.length === 0}
          onClick={() => {
            dispatch({ type: 'removeElements', ids: selected });
            setSelected([]);
          }}
        >
          {ko.model.deleteSelected}
        </Button>
        <Button variant="primary" busy={save.isPending} onClick={() => void saveModel()}>
          {ko.model.save}
        </Button>
      </div>
      {save.error ? (
        <>
          <ApiErrorView error={save.error} />
          {saveErrors.length > 0 ? <p className="notice notice-danger">{ko.model.saveRefused}</p> : null}
        </>
      ) : null}
      {missingText ? (
        <p className="notice notice-danger" role="alert" data-testid="model-missing-variables">
          {missingText}
        </p>
      ) : null}
      <div className="mv-layout">
        <Palette variables={variables} graph={graph} onPlace={(v) => place(v)} />
        <div className="mv-center">
          <p className="visually-hidden">{ko.model.canvasHelp}</p>
          {graph.nodes.length === 0 ? <p className="muted">{ko.model.emptyCanvas}</p> : null}
          <FlowCanvas
            state={h.present}
            mode="edit"
            ariaLabel={ko.model.canvasLabel}
            dispatch={dispatch}
            selected={selected}
            onSelect={setSelected}
            errors={errors}
            onDropVariable={onDropVariable}
          />
          <section className="mv-covariates" aria-label={ko.model.covariates}>
            <h3>{ko.model.covariates}</h3>
            <p className="muted mv-small">{ko.model.covariatesHint}</p>
            {covariates.length === 0 ? <p className="muted">{ko.model.noCovariates}</p> : null}
            <ul className="mv-chips">
              {covariates.map((n) => (
                <li key={n.id} className="mv-chip">
                  <span>{nodeName(graph, n.id)}</span>
                  <Button
                    variant="ghost"
                    aria-label={ko.model.removeCovariate(nodeName(graph, n.id))}
                    onClick={() => dispatch({ type: 'removeNode', id: n.id })}
                  >
                    ×
                  </Button>
                </li>
              ))}
            </ul>
          </section>
        </div>
        <MatchPanel
          graph={graph}
          data={debouncedJson === graphJson ? match.data : undefined}
          error={match.error}
          pending={debouncedJson !== graphJson || match.isFetching}
        />
      </div>
      <Collapsible
        summary={ko.modelF7.formSummary}
        className="mv-form-collapse"
        testId="structure-form-collapse"
      >
        <StructureForm graph={graph} variables={variables} dispatch={dispatch} errors={errors} />
      </Collapsible>
      <TemplatePicker
        open={pickerOpen}
        variables={variables}
        onClose={() => setPickerOpen(false)}
        onCreate={(g, card) => {
          dispatch({ type: 'load', graph: g, record: true });
          setSelected([]);
          toast.show(ko.model.picker.replaced(card.title), 'info');
        }}
      />
    </div>
  );
}
