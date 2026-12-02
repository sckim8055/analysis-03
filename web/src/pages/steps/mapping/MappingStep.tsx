// 4단계 변수 매핑 (계획서 4.4). 저장 = PUT P/docs/mapping (서버가 검사하고, 오류는 해당 요소 옆에 보여 줌).
import { DndContext, PointerSensor, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import { useQueryClient } from '@tanstack/react-query';
import { useMemo, useState, type MouseEvent } from 'react';
import { ApiError, api } from '../../../api/client';
import { qk, useDoc, useDocVersions } from '../../../api/hooks';
import type { MappingDoc, VariableType } from '../../../api/types-analysis';
import { Badge } from '../../../components/Badge';
import { Button } from '../../../components/Button';
import { Collapsible } from '../../../components/Collapsible';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { useToast } from '../../../components/Toast';
import { errorText, ko } from '../../../i18n/ko';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { useStepActions } from '../actions/StepActions';
import {
  COL_DROP_PREFIX,
  DRAG_PREFIX,
  VAR_DRAG_PREFIX,
  namesForDrag,
  placeFromDroppable,
  Pool,
  TypeColumn,
  UnusedColumn,
  type BoardHandlers,
  type ColumnDef,
} from './Board';
import { MoveMenu, type MoveTarget } from './MoveMenu';
import {
  addProposedVariable,
  addSubFactor,
  addVariable,
  deleteSubFactor,
  deleteVariable,
  duplicateItems,
  emptyDraft,
  errorsFromServer,
  foreignItems,
  fromDoc,
  moveItems,
  noErrors,
  POOL,
  rangeBetween,
  renameSubFactor,
  renameVariable,
  setColumn,
  setReverse,
  setVariableType,
  toDoc,
  unmappedItems,
  type Draft,
  type ElementErrors,
} from './model';
import { fromServer, type MappingSuggestion } from './suggest';
import { ColumnVariables } from './ColumnVariables';
import { saveDownload } from '../../../lib/download';
import '../steps-f2.css';
import '../f7/mapping.css';

export const MAIN_COLUMNS: ColumnDef[] = [
  { key: 'X', title: ko.mapping.columns.X, type: 'independent' },
  { key: 'M', title: ko.mapping.columns.M, type: 'mediator' },
  { key: 'WZ', title: ko.mapping.columns.WZ, type: 'moderator' },
  { key: 'Y', title: ko.mapping.columns.Y, type: 'dependent' },
];
export const EXTRA_COLUMNS: ColumnDef[] = [
  { key: 'COV', title: ko.mapping.columns.COV, type: 'control' },
  { key: 'G', title: ko.mapping.columns.G, type: 'other' },
];

/** F7: 카드를 놓은 곳 → 변수 종류 (열이면 그 열, 하위요인 상자이면 그 상자가 든 변수의 열; 그 밖은 null). */
export function typeAtDroppable(draft: Draft, id: string | number | undefined | null): VariableType | null {
  if (typeof id !== 'string') return null;
  if (id.startsWith(COL_DROP_PREFIX)) return id.slice(COL_DROP_PREFIX.length) as VariableType;
  const place = placeFromDroppable(id);
  if (place === null || place === POOL) return null;
  return draft.vars.find((v) => v.subs.some((s) => s.id === place))?.type ?? null;
}

function SuggestionPanel({
  suggestion,
  placed,
  onApply,
  onClose,
}: {
  suggestion: MappingSuggestion;
  placed: ReadonlySet<string>;
  onApply: () => void;
  onClose: () => void;
}) {
  return (
    <section className="panel suggestion-panel" aria-labelledby="suggest-title">
      <h3 id="suggest-title">{ko.mapping.suggestTitle}</h3>
      <p className="muted">{ko.mapping.suggestHint}</p>
      {suggestion.variables.length === 0 ? <p>{ko.mapping.suggestNone}</p> : null}
      <ul className="suggestion-list">
        {suggestion.variables.map((v) => (
          <li key={v.name}>
            <strong>{v.name}</strong> <Badge tone="info">{ko.mapping.typeNames[v.type]}</Badge>
            <ul>
              {v.subs.map((s) => (
                <li key={s.name}>
                  {v.subs.length > 1 ? <code>{s.name}</code> : null}
                  {v.subs.length > 1 ? ': ' : ''}
                  {s.items.map((i) => (
                    <span key={i} className={placed.has(i) ? 'suggest-item is-placed' : 'suggest-item'}>
                      {i}
                      {placed.has(i) ? (
                        <span className="visually-hidden"> {ko.mapping.alreadyPlaced}</span>
                      ) : null}{' '}
                    </span>
                  ))}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
      {suggestion.skipped.length > 0 ? (
        <p className="muted">{ko.mapping.suggestSkipped(suggestion.skipped.join(', '))}</p>
      ) : null}
      <div className="step-actions">
        <Button variant="primary" onClick={onApply} disabled={suggestion.variables.length === 0}>
          {ko.mapping.suggestApply}
        </Button>
        <Button onClick={onClose}>{ko.common.close}</Button>
      </div>
    </section>
  );
}

function VersionList({ onLoad }: { onLoad: (version: number) => void }) {
  const { project } = useWorkspace();
  const versions = useDocVersions(project.id, 'mapping');
  const list = [...(versions.data?.versions ?? [])].sort((a, b) => b.version - a.version);
  return (
    <Collapsible summary={ko.mappingF7.versionsSummary(String(list.length))} testId="mapping-versions">
      <section aria-labelledby="versions-title">
        <h2 id="versions-title" className="visually-hidden">
          {ko.mapping.versionsTitle}
        </h2>
        <ErrorNotice error={versions.error} />
        {list.length === 0 && versions.data ? <p className="muted">{ko.mapping.versionsEmpty}</p> : null}
        <ol className="history-list">
          {list.map((v) => (
            <li key={v.version}>
              <strong>{ko.mapping.versionN(String(v.version))}</strong>{' '}
              <span className="muted">{v.created_at}</span>{' '}
              <Button
                variant="ghost"
                onClick={() => onLoad(v.version)}
                aria-label={ko.mapping.loadVersionOf(String(v.version))}
              >
                {ko.mapping.loadVersion}
              </Button>
            </li>
          ))}
        </ol>
      </section>
    </Collapsible>
  );
}

function MappingBoard({ initial, savedDoc }: { initial: Draft; savedDoc: MappingDoc | null }) {
  const { project, head, ws, refreshWorkspace } = useWorkspace();
  const qc = useQueryClient();
  const toast = useToast();
  const [draft, setDraft] = useState<Draft>(initial);
  const [selection, setSelection] = useState<Set<string>>(new Set());
  const [anchor, setAnchor] = useState<{ name: string; container: string } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [errors, setErrors] = useState<ElementErrors>(noErrors());
  const [saveError, setSaveError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [suggestion, setSuggestion] = useState<MappingSuggestion | null>(null);
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }));

  const codebook = head?.codebook ?? {};
  const itemColumns = useMemo(
    () => (head?.columns ?? []).filter((c) => head?.codebook[c]?.role === 'item'),
    [head],
  );
  const reverseOf = (n: string) => codebook[n]?.reverse ?? false;
  const demographicColumns = useMemo(
    () => (head?.columns ?? []).filter((c) => head?.codebook[c]?.role === 'demographic'),
    [head],
  );
  const [exporting, setExporting] = useState(false);
  async function exportExcel() {
    setExporting(true);
    try {
      const r = await api.exportMapping(project.id);
      saveDownload(r);
      toast.show(ko.report.downloaded(r.filename), 'ok');
    } catch (err) {
      setSaveError(err);
    } finally {
      setExporting(false);
    }
  }
  const pool = unmappedItems(draft, itemColumns);
  const duplicates = useMemo(() => new Set(duplicateItems(draft)), [draft]);
  const foreign = useMemo(() => new Set(foreignItems(draft, itemColumns)), [draft, itemColumns]);
  const placed = useMemo(
    () => new Set(draft.vars.flatMap((v) => v.subs.flatMap((s) => s.items.map((i) => i.name)))),
    [draft],
  );
  const allOrder = useMemo(
    () => [...pool, ...draft.vars.flatMap((v) => v.subs.flatMap((s) => s.items.map((i) => i.name)))],
    [pool, draft],
  );
  const sampleId = ws.sample?.snapshotId;
  // F11: 저장한 직후(문서를 다시 받기 전)에도 "저장하지 않은 변경" 으로 보이지 않게, 마지막으로 저장한 초안을 기억
  const [savedDraft, setSavedDraft] = useState<Draft | null>(null);
  const dirty =
    draft !== savedDraft &&
    (savedDoc === null
      ? draft.vars.length > 0
      : JSON.stringify(toDoc(draft, savedDoc.sample_snapshot_id)) !==
        JSON.stringify(toDoc(fromDoc(savedDoc), savedDoc.sample_snapshot_id)));

  function change(next: Draft) {
    setDraft(next);
    setErrors(noErrors());
  }

  function move(names: string[], to: string) {
    if (names.length === 0) return;
    const res = moveItems(draft, names, to, reverseOf);
    if (!res.ok) {
      setNotice(ko.mapping.blockedDuplicate(res.blocked.join(', ')));
      return;
    }
    change(res.draft);
    setSelection(new Set());
    setNotice(null);
  }

  function onItemClick(name: string, container: string, order: readonly string[], e: MouseEvent) {
    setSelection((prev) => {
      const next = new Set(prev);
      if (e.shiftKey && anchor && anchor.container === container) {
        for (const n of rangeBetween(order, anchor.name, name)) next.add(n);
        return next;
      }
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });
    if (!e.shiftKey) setAnchor({ name, container });
  }

  function onDragEnd(e: DragEndEvent) {
    const activeId = String(e.active.id);
    if (activeId.startsWith(VAR_DRAG_PREFIX)) {
      // F7: 변수 카드를 다른 열에 놓으면 변수 종류가 바뀐다 (하위요인 상자 위에 놓아도 그 열)
      const varId = activeId.slice(VAR_DRAG_PREFIX.length);
      const type = typeAtDroppable(draft, e.over?.id);
      const v = draft.vars.find((x) => x.id === varId);
      if (type !== null && v !== undefined && v.type !== type) change(setVariableType(draft, varId, type));
      return;
    }
    const to = placeFromDroppable(e.over?.id);
    const dragged = activeId.slice(DRAG_PREFIX.length);
    if (to === null) return;
    move(namesForDrag(selection, dragged, allOrder), to);
  }

  const h: BoardHandlers = {
    selection,
    onItemClick,
    onReverse: (sid, item, rev) => change(setReverse(draft, sid, item, rev)),
    onAddVariable: (type: VariableType, name) => change(addVariable(draft, type, name)),
    onRenameVariable: (id, name) => change(renameVariable(draft, id, name)),
    onSetType: (id, type) => change(setVariableType(draft, id, type)),
    onDeleteVariable: (id) => change(deleteVariable(draft, id)),
    onAddSub: (id, name) => change(addSubFactor(draft, id, name)),
    onRenameSub: (id, name) => change(renameSubFactor(draft, id, name)),
    onDeleteSub: (id) => change(deleteSubFactor(draft, id)),
    errors,
    duplicates,
    foreign,
  };

  const targets: MoveTarget[] = [
    ...draft.vars.flatMap((v) =>
      v.subs.map((s) => ({
        id: s.id,
        label: v.subs.length > 1 ? ko.mapping.targetSub(v.name, s.name) : ko.mapping.targetVar(v.name),
      })),
    ),
    { id: POOL, label: ko.mapping.targetPool },
  ];

  const [suggesting, setSuggesting] = useState(false);
  async function openSuggestion() {
    setSuggesting(true);
    setSaveError(null);
    try {
      setSuggestion(fromServer(await api.suggestMapping(project.id, itemColumns)));
    } catch (err) {
      setSaveError(err);
    } finally {
      setSuggesting(false);
    }
  }

  function applySuggestion() {
    if (!suggestion) return;
    let next = draft;
    const blocked: string[] = [];
    for (const v of suggestion.variables) {
      const r = addProposedVariable(next, v, reverseOf);
      next = r.draft;
      blocked.push(...r.blocked);
    }
    change(next);
    setSuggestion(null);
    setNotice(blocked.length > 0 ? ko.mapping.blockedDuplicate(blocked.join(', ')) : null);
    toast.show(ko.mapping.suggestApplied, 'ok');
  }

  async function loadVersion(version: number) {
    setSaveError(null);
    try {
      const doc = await api.getDocBody<MappingDoc>(project.id, 'mapping', version);
      change(fromDoc(doc.body));
      setSelection(new Set());
      toast.show(ko.mapping.versionLoaded(String(version)), 'info');
    } catch (err) {
      setSaveError(err);
    }
  }

  /** 매핑 저장 (아래 단추와 단계 이동 막대가 같이 씀). 성공하면 true. */
  async function save(): Promise<boolean> {
    if (sampleId === undefined) return false;
    setBusy(true);
    setSaveError(null);
    setErrors(noErrors());
    try {
      const res = await api.putDoc<MappingDoc>(project.id, 'mapping', toDoc(draft, sampleId));
      setSavedDraft(draft);
      toast.show(
        res.created ? ko.mapping.saved(String(res.version)) : ko.mapping.savedSame(String(res.version)),
        'ok',
      );
      await Promise.all([
        qc.invalidateQueries({ queryKey: qk.docVersions(project.id, 'mapping') }),
        qc.invalidateQueries({ queryKey: ['doc', project.id, 'mapping'] }),
        refreshWorkspace(),
      ]);
      return true;
    } catch (err) {
      if (err instanceof ApiError && err.status === 422) {
        const el = errorsFromServer(
          draft,
          { code: err.code, detail: err.detail, message: err.serverMessage },
          mappingErrorText,
        );
        setErrors(el);
        if (el.general.length > 0) setSaveError(err);
        else setNotice(ko.mapping.saveFailedSeeBoard);
      } else {
        setSaveError(err);
      }
      return false;
    } finally {
      setBusy(false);
    }
  }
  useStepActions({
    dirty,
    save,
    saving: busy,
    saveBlocked: sampleId === undefined ? ko.f11.actions.needSample : null,
  });

  const byType = (t: VariableType) => draft.vars.filter((v) => v.type === t);
  return (
    <>
      <div className="board-toolbar">
        <MoveMenu
          count={selection.size}
          targets={targets}
          onMove={(to) =>
            move(
              allOrder.filter((n) => selection.has(n)),
              to,
            )
          }
        />
        <Button variant="ghost" onClick={() => setSelection(new Set())} disabled={selection.size === 0}>
          {ko.mapping.clearSelection}
        </Button>
        <Button busy={suggesting} onClick={() => void openSuggestion()}>
          {ko.mapping.suggestOpen}
        </Button>
        <span className="muted small">{ko.mapping.selectionHint}</span>
      </div>
      {notice ? (
        <p className="notice notice-warn" role="alert">
          {notice}
        </p>
      ) : null}
      {suggestion ? (
        <SuggestionPanel
          suggestion={suggestion}
          placed={placed}
          onApply={applySuggestion}
          onClose={() => setSuggestion(null)}
        />
      ) : null}
      <DndContext
        sensors={sensors}
        onDragEnd={onDragEnd}
        accessibility={{ screenReaderInstructions: { draggable: ko.mapping.dragInstructions } }}
      >
        <div className="mapping-layout">
          <Pool items={pool} h={h} />
          <div className="board">
            {MAIN_COLUMNS.map((c) => (
              <TypeColumn key={c.key} col={c} vars={byType(c.type)} h={h} />
            ))}
            <div className="board-extra">
              <TypeColumn col={EXTRA_COLUMNS[0]!} vars={byType('control')} h={h} compact />
              <UnusedColumn col={EXTRA_COLUMNS[1]!} vars={byType('other')} h={h} />
            </div>
          </div>
        </div>
      </DndContext>
      <ColumnVariables
        columns={demographicColumns}
        draft={draft}
        saved={savedDoc?.columns ?? []}
        derived={head?.derived_columns ?? []}
        onSet={(name, type) => change(setColumn(draft, name, type))}
      />
      {errors.general.length > 0 ? (
        <ul className="field-error" role="alert">
          {errors.general.map((m, i) => (
            <li key={i}>{m}</li>
          ))}
        </ul>
      ) : null}
      <ErrorNotice error={saveError} />
      <div className="step-actions">
        <Button variant="primary" onClick={() => void save()} busy={busy} disabled={sampleId === undefined}>
          {ko.mapping.save}
        </Button>
        {dirty ? <Badge tone="warn">{ko.mapping.unsaved}</Badge> : null}
        {savedDoc !== null ? (
          <Button busy={exporting} onClick={() => void exportExcel()}>
            {ko.mapping.excelDownload}
          </Button>
        ) : null}
      </div>
      <VersionList onLoad={(v) => void loadVersion(v)} />
    </>
  );
}

/** 매핑 검사 오류 코드 → 한국어 (문서 형식 오류는 doc:<pydantic type>). */
export function mappingErrorText(code: string): string {
  return ko.mapping.errors[code] ?? errorText(code);
}

export function MappingStep() {
  const { project, ws } = useWorkspace();
  const latest = useDoc<MappingDoc>(project.id, 'mapping');
  return (
    <section className="step step-wide mapping-step">
      <h1>{ko.mapping.title}</h1>
      <p className="muted small">{ko.mapping.intro}</p>
      {latest.data && ws.sample && latest.data.body.sample_snapshot_id !== ws.sample.snapshotId ? (
        <p className="notice notice-warn">{ko.mapping.otherSample}</p>
      ) : null}
      <ErrorNotice error={latest.error} />
      {latest.isLoading ? (
        <p className="muted">{ko.common.loading}</p>
      ) : (
        <MappingBoard
          key={latest.data ? `v${latest.data.version}` : 'new'}
          initial={latest.data ? fromDoc(latest.data.body) : emptyDraft()}
          savedDoc={latest.data?.body ?? null}
        />
      )}
    </section>
  );
}
