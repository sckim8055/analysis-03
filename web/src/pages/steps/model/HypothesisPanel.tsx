// 가설 패널 (F7: 한 줄에 가설 하나인 촘촘한 표). 왼쪽 손잡이로 순서를 끌고(키보드: 행 메뉴의 위로·아래로),
// 번호 · 문장(한 줄, 넘치면 말줄임 — 편집할 때 전체를 펼쳐 보임) · 방향(+/−/없음) · 기준(해당할 때만) · 행 메뉴(⋯).
// 하위가설은 부모마다 접고 편다. 번호(H1, H1-1 …)는 서버가 순서·잠근 번호로 매긴다 (id 는 번호로 보이지 않음).
import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
} from '@dnd-kit/core';
import { useState } from 'react';
import { ko } from '../../../i18n/ko';
import { CardMenu } from '../mapping/CardMenu';
import type { CriteriaByKey, Edits, Numbers } from './hypothesisEdits';
import type {
  Expected,
  HypothesisItem,
  HypothesisList,
  MediationMethod,
  MultiIndexRule,
} from '../../../api/types-model';

export interface HypothesisPanelProps {
  list: HypothesisList;
  /** 부모 가설 id 의 표시 순서 */
  order: string[];
  numbers: Numbers;
  /** 순서·잠근 번호를 바꿨는데 아직 저장하지 않음 (보이는 번호는 저장 전 서버 번호) */
  numbersStale: boolean;
  onMove: (id: string, to: number) => void;
  onNumber: (id: string, spec: { number: string; locked: boolean } | null) => void;
  /** 노드 id → 화면 이름 (나눈 그래프 표시용) */
  nameOf?: (nodeId: string) => string;
  edits: Edits;
  criteria: CriteriaByKey;
  onEdit: (key: string, patch: { text?: string; expected?: Expected }) => void;
  onCriterion: (
    key: string,
    patch: { method?: MediationMethod | null; multi_index_rule?: MultiIndexRule },
  ) => void;
  focused: ReadonlySet<string>;
  onFocus: (id: string) => void;
}

const DIRECTIONS: { value: string; e: Expected; short: string; label: string }[] = [
  { value: 'plus', e: '+', short: ko.hypothesesF7.dirPlus, label: ko.hypotheses.expectedOptions.plus },
  { value: 'minus', e: '−', short: ko.hypothesesF7.dirMinus, label: ko.hypotheses.expectedOptions.minus },
  { value: 'none', e: null, short: ko.hypothesesF7.dirNone, label: ko.hypotheses.expectedOptions.none },
];

const DRAG = 'hyp:';

function numberOf(it: HypothesisItem): string {
  return it.display_number ?? '';
}

function Direction({ it, props }: { it: HypothesisItem; props: HypothesisPanelProps }) {
  const num = numberOf(it);
  return (
    <div className="hyp-dir" role="group" aria-label={ko.hypotheses.expected(num)}>
      {DIRECTIONS.map((d) => (
        <button
          key={d.value}
          type="button"
          className={it.expected === d.e ? 'is-on' : undefined}
          aria-pressed={it.expected === d.e}
          aria-label={d.label}
          title={d.label}
          onClick={() => props.onEdit(it.key, { expected: d.e })}
        >
          {d.short}
        </button>
      ))}
    </div>
  );
}

function Criterion({ it, props }: { it: HypothesisItem; props: HypothesisPanelProps }) {
  const num = numberOf(it);
  const crit = props.criteria[it.key];
  if (it.kind === 'mediation') {
    return (
      <select
        className="hyp-crit"
        aria-label={ko.hypotheses.criterion(num)}
        value={crit?.method ?? ''}
        onChange={(e) =>
          props.onCriterion(it.key, { method: (e.target.value || null) as MediationMethod | null })
        }
      >
        <option value="">{ko.hypotheses.criterionDefault}</option>
        {(['bootstrap', 'sobel', 'baron_kenny'] as const).map((m) => (
          <option key={m} value={m}>
            {ko.hypotheses.methods[m]}
          </option>
        ))}
      </select>
    );
  }
  if (it.kind === 'moderated_mediation') {
    return (
      <select
        className="hyp-crit"
        aria-label={ko.hypotheses.multiRule(num)}
        title={ko.hypotheses.multiRuleHint}
        value={crit?.multi_index_rule ?? 'any'}
        onChange={(e) => props.onCriterion(it.key, { multi_index_rule: e.target.value as MultiIndexRule })}
      >
        {(['any', 'all', 'manual'] as const).map((r) => (
          <option key={r} value={r}>
            {ko.hypotheses.multiRules[r]}
          </option>
        ))}
      </select>
    );
  }
  return null;
}

function Row({
  it,
  props,
  child,
  index = 0,
}: {
  it: HypothesisItem;
  props: HypothesisPanelProps;
  child: boolean;
  index?: number;
}) {
  const t = ko.hypothesesF7;
  const { edits, onEdit, focused, onFocus } = props;
  const num = numberOf(it);
  const drop = useDroppable({ id: DRAG + it.id, disabled: child });
  const drag = useDraggable({ id: DRAG + it.id, disabled: child });
  const [editing, setEditing] = useState(false);
  const [open, setOpen] = useState(false);
  const edit = edits[it.key];
  const regenerated = edit?.expected !== undefined && !it.text_edited;
  const empty = it.text.trim() === '';
  const isFocused = focused.has(it.id);
  const spec = props.numbers[it.id];
  const last = props.order.length - 1;
  const hasCriterion = !child && (it.kind === 'mediation' || it.kind === 'moderated_mediation');
  const menu = child
    ? []
    : [
        ...(index > 0 ? [{ id: 'up', label: ko.hypotheses.moveUp(num) }] : []),
        ...(index < last ? [{ id: 'down', label: ko.hypotheses.moveDown(num) }] : []),
        spec?.locked
          ? { id: 'unlock', label: t.unlockNumber(num) }
          : { id: 'lock', label: t.lockNumberHint(num) },
      ];
  return (
    <li
      ref={child ? undefined : drop.setNodeRef}
      data-testid={child ? undefined : `hyp-row-${it.id}`}
      className={[
        'hyp-row',
        child ? 'is-child' : '',
        isFocused ? 'is-highlight' : '',
        drop.isOver ? 'is-over' : '',
        drag.isDragging ? 'is-dragging' : '',
      ]
        .filter(Boolean)
        .join(' ')}
    >
      <div className="hyp-line">
        {child ? (
          <span className="hyp-handle-space" aria-hidden="true" />
        ) : (
          <button
            type="button"
            ref={drag.setNodeRef}
            className="hyp-handle"
            aria-label={ko.hypotheses.dragHandle(num)}
            {...drag.attributes}
            {...drag.listeners}
          >
            {ko.mappingF7.handleGlyph}
          </button>
        )}
        <div className="hyp-num">
          <button
            type="button"
            className="hyp-num-btn"
            aria-pressed={isFocused}
            aria-label={ko.hypotheses.select(num)}
            title={ko.hypotheses.kinds[it.kind] ?? it.kind}
            onClick={() => onFocus(it.id)}
          >
            {num}
          </button>
          {spec?.locked ? (
            <input
              className="hyp-lock-input"
              type="text"
              size={4}
              maxLength={20}
              aria-label={ko.hypotheses.lockedNumber(num)}
              value={spec.number}
              onChange={(e) => props.onNumber(it.id, { number: e.target.value, locked: true })}
            />
          ) : null}
        </div>
        <input
          className={['hyp-text', empty ? 'is-empty' : '', it.text_edited ? 'is-edited' : '']
            .filter(Boolean)
            .join(' ')}
          type="text"
          aria-label={ko.hypotheses.text(num)}
          aria-invalid={empty || undefined}
          title={it.text}
          value={it.text}
          onFocus={() => setEditing(true)}
          onBlur={() => setEditing(false)}
          onChange={(e) => onEdit(it.key, { text: e.target.value })}
        />
        <Direction it={it} props={props} />
        {menu.length > 0 ? (
          <CardMenu
            label={t.rowMenu(num)}
            items={menu}
            onPick={(id) => {
              if (id === 'up') props.onMove(it.id, index - 1);
              else if (id === 'down') props.onMove(it.id, index + 1);
              else if (id === 'lock') props.onNumber(it.id, { number: spec?.number ?? num, locked: true });
              else props.onNumber(it.id, null);
            }}
          />
        ) : (
          <span className="hyp-menu-space" aria-hidden="true" />
        )}
      </div>
      {hasCriterion || it.children.length > 0 ? (
        <div className="hyp-sub-line">
          {it.children.length > 0 ? (
            <button
              type="button"
              className="hyp-toggle"
              aria-expanded={open}
              aria-label={t.toggleChildren(num, String(it.children.length))}
              onClick={() => setOpen((o) => !o)}
            >
              {open ? '▾' : '▸'} {t.childCount(String(it.children.length))}
            </button>
          ) : null}
          {hasCriterion ? (
            <label className="hyp-crit-label">
              <span className="muted">{t.criterionShort}</span>
              <Criterion it={it} props={props} />
            </label>
          ) : null}
        </div>
      ) : null}
      {editing || empty || regenerated ? (
        <div className="hyp-expanded">
          {editing ? (
            <p className="hyp-full">
              <span className="hyp-kind">{ko.hypotheses.kinds[it.kind] ?? it.kind}</span> {it.text}
            </p>
          ) : null}
          {editing && !child && it.expansion ? (
            <p className="muted mv-small">
              {ko.hypotheses.expansionOf(
                it.expansion.x ? (props.nameOf?.(it.expansion.x) ?? it.expansion.x) : '',
                it.expansion.y ? (props.nameOf?.(it.expansion.y) ?? it.expansion.y) : '',
              )}
            </p>
          ) : null}
          {empty ? (
            <p className="field-error" role="alert">
              {ko.hypotheses.textEmpty}
            </p>
          ) : null}
          {regenerated ? <p className="mv-small muted">{ko.hypotheses.regenerated}</p> : null}
        </div>
      ) : null}
      {it.text_edited ? <span className="visually-hidden">{ko.hypotheses.textEdited}</span> : null}
      {!child && it.expansion && !editing ? (
        <span className="visually-hidden">
          {ko.hypotheses.expansionOf(
            it.expansion.x ? (props.nameOf?.(it.expansion.x) ?? it.expansion.x) : '',
            it.expansion.y ? (props.nameOf?.(it.expansion.y) ?? it.expansion.y) : '',
          )}
        </span>
      ) : null}
      {it.children.length > 0 && open ? (
        <ul className="hyp-children" aria-label={ko.hypotheses.children(num)}>
          {it.children.map((c) => (
            <Row key={c.key} it={c} props={props} child />
          ))}
        </ul>
      ) : null}
    </li>
  );
}

export function HypothesisPanel(props: HypothesisPanelProps) {
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor),
  );
  const byId = new Map(props.list.items.map((it) => [it.id, it]));
  const ordered = props.order.map((id) => byId.get(id)).filter((x): x is HypothesisItem => x !== undefined);
  const t = ko.hypothesesF7;
  return (
    <section className="mv-hyp-panel panel" aria-labelledby="mv-hyp-title">
      <h2 id="mv-hyp-title">{ko.hypotheses.listTitle}</h2>
      <p className="mv-small muted">{t.orderHint}</p>
      {props.numbersStale ? (
        <p className="mv-small mv-dirty" role="status">
          {ko.hypotheses.numbersStale}
        </p>
      ) : null}
      <div className="hyp-head" aria-hidden="true">
        <span />
        <span>{t.colNumber}</span>
        <span>{t.colText}</span>
        <span>{t.colDirection}</span>
        <span />
      </div>
      <DndContext
        sensors={sensors}
        onDragEnd={(e) => {
          const from = String(e.active.id).slice(DRAG.length);
          const to = e.over ? String(e.over.id).slice(DRAG.length) : null;
          if (to !== null && to !== from) props.onMove(from, props.order.indexOf(to));
        }}
      >
        <ol className="hyp-list">
          {ordered.map((it, i) => (
            <Row key={it.key} it={it} props={props} child={false} index={i} />
          ))}
        </ol>
      </DndContext>
    </section>
  );
}
