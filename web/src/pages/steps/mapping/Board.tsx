// 변수 매핑 보드: 변수 종류 열 → 변수 카드 → 하위요인 상자 → 문항 칩. 풀 = 매핑되지 않은 문항.
// 끌어 놓기는 @dnd-kit/core (마우스·터치), 키보드는 문항을 고른 뒤 "이동" 메뉴 (MoveMenu).
import { useDraggable, useDroppable } from '@dnd-kit/core';
import { useState, type MouseEvent } from 'react';
import type { VariableType } from '../../../api/types-analysis';
import { Badge } from '../../../components/Badge';
import { Button } from '../../../components/Button';
import { ko } from '../../../i18n/ko';
import { formatCount } from '../../../lib/counts';
import { CardMenu } from './CardMenu';
import { InlineName, NameForm } from './InlineName';
import { POOL, type DraftItem, type DraftSub, type DraftVar, type ElementErrors } from './model';

export const DROP_PREFIX = 'place:';
export const DRAG_PREFIX = 'item:';
/** F7: 변수 카드 끌기 (카드 머리) 와 변수 종류 열 놓기 */
export const VAR_DRAG_PREFIX = 'var:';
export const COL_DROP_PREFIX = 'col:';

/** F7: 카드 메뉴의 "다른 열로 이동" 항목 순서 (열 표시 순서) */
export const MOVE_ORDER: VariableType[] = [
  'independent',
  'mediator',
  'moderator',
  'dependent',
  'control',
  'other',
];

/** 끌어 놓은 곳의 id → 하위요인 id 또는 POOL (보드 밖이면 null). */
export function placeFromDroppable(id: string | number | undefined | null): string | null {
  if (typeof id !== 'string' || !id.startsWith(DROP_PREFIX)) return null;
  return id.slice(DROP_PREFIX.length);
}

/** 끌어 옮길 문항: 끈 문항이 선택에 들어 있으면 선택 전체, 아니면 그 문항 하나. */
export function namesForDrag(
  selection: ReadonlySet<string>,
  dragged: string,
  order: readonly string[],
): string[] {
  if (!selection.has(dragged)) return [dragged];
  return order.filter((n) => selection.has(n));
}

export interface BoardHandlers {
  selection: ReadonlySet<string>;
  /** 칩 누름 (shift = 같은 그릇 안 범위, 그 밖 = 고름/풂) */
  onItemClick: (name: string, container: string, order: readonly string[], e: MouseEvent) => void;
  onReverse: (subId: string, item: string, reverse: boolean) => void;
  onAddVariable: (type: VariableType, name: string) => void;
  onRenameVariable: (varId: string, name: string) => void;
  onSetType: (varId: string, type: VariableType) => void;
  onDeleteVariable: (varId: string) => void;
  onAddSub: (varId: string, name: string) => void;
  onRenameSub: (subId: string, name: string) => void;
  onDeleteSub: (subId: string) => void;
  errors: ElementErrors;
  /** 두 곳 이상에 있는 문항 */
  duplicates: ReadonlySet<string>;
  /** 표본의 문항 열이 아닌 이름 */
  foreign: ReadonlySet<string>;
}

function ErrorList({ messages, id }: { messages: string[] | undefined; id?: string }) {
  if (!messages || messages.length === 0) return null;
  return (
    <ul className="field-error" role="alert" id={id}>
      {messages.map((m, i) => (
        <li key={i}>{m}</li>
      ))}
    </ul>
  );
}

function ItemChip({
  item,
  container,
  order,
  h,
  subId,
}: {
  item: DraftItem | { name: string; reverse?: undefined };
  container: string;
  order: readonly string[];
  h: BoardHandlers;
  subId?: string;
}) {
  const { attributes, listeners, setNodeRef, isDragging, transform } = useDraggable({
    id: DRAG_PREFIX + item.name,
    data: { name: item.name },
  });
  const selected = h.selection.has(item.name);
  const dup = h.duplicates.has(item.name);
  const foreign = h.foreign.has(item.name);
  const errs = h.errors.items[item.name];
  const cls = [
    'item-chip',
    selected ? 'is-selected' : '',
    isDragging ? 'is-dragging' : '',
    errs || dup || foreign ? 'is-invalid' : '',
  ]
    .filter(Boolean)
    .join(' ');
  return (
    <li className="item-chip-row">
      <button
        type="button"
        ref={setNodeRef}
        {...attributes}
        {...listeners}
        role="button"
        tabIndex={0}
        className={cls}
        style={transform ? { transform: `translate3d(${transform.x}px, ${transform.y}px, 0)` } : undefined}
        aria-pressed={selected}
        aria-invalid={errs || dup || foreign ? true : undefined}
        onClick={(e) => h.onItemClick(item.name, container, order, e)}
      >
        {item.name}
      </button>
      {dup ? <Badge tone="danger">{ko.mapping.duplicateBadge}</Badge> : null}
      {foreign ? <Badge tone="danger">{ko.mapping.foreignBadge}</Badge> : null}
      {subId !== undefined && item.reverse !== undefined ? (
        <label className="check reverse-check">
          <input
            type="checkbox"
            checked={item.reverse}
            onChange={(e) => h.onReverse(subId, item.name, e.target.checked)}
          />
          <span className="visually-hidden">{item.name} </span>
          {ko.mapping.reverse}
        </label>
      ) : null}
      {errs ? (
        <span className="field-error" role="alert">
          {errs.join(' · ')}
        </span>
      ) : null}
    </li>
  );
}

function SubFactorBox({ v, s, h }: { v: DraftVar; s: DraftSub; h: BoardHandlers }) {
  const { setNodeRef, isOver } = useDroppable({ id: DROP_PREFIX + s.id });
  const order = s.items.map((i) => i.name);
  const single = v.subs.length === 1;
  return (
    <section
      ref={setNodeRef}
      className={['sub-box', isOver ? 'is-over' : ''].filter(Boolean).join(' ')}
      aria-label={ko.mapping.subLabel(v.name, s.name)}
      data-testid={`sub-${s.id}`}
    >
      {single ? null : (
        <header className="sub-box-header">
          <InlineName
            name={s.name}
            label={ko.mapping.subNameLabel}
            onRename={(n) => h.onRenameSub(s.id, n)}
          />
          <Button
            variant="ghost"
            onClick={() => h.onDeleteSub(s.id)}
            aria-label={ko.mapping.deleteSubOf(s.name)}
          >
            {ko.common.delete}
          </Button>
        </header>
      )}
      <ErrorList messages={h.errors.subs[s.id]} />
      {s.items.length === 0 ? <p className="muted drop-hint">{ko.mapping.dropHere}</p> : null}
      <ul className="item-list">
        {s.items.map((i) => (
          <ItemChip key={i.name} item={i} container={s.id} order={order} h={h} subId={s.id} />
        ))}
      </ul>
    </section>
  );
}

function VariableCard({ v, h }: { v: DraftVar; h: BoardHandlers }) {
  const [addingSub, setAddingSub] = useState(false);
  const nItems = v.subs.reduce((a, s) => a + s.items.length, 0);
  const { attributes, listeners, setNodeRef, isDragging, transform } = useDraggable({
    id: VAR_DRAG_PREFIX + v.id,
    data: { varId: v.id },
  });
  const menuItems = [
    ...MOVE_ORDER.filter((t) => t !== v.type).map((t) => ({
      id: `type:${t}`,
      label: ko.mappingF7.moveTo(ko.mapping.typeNames[t] ?? t),
    })),
    { id: 'delete', label: ko.mappingF7.deleteVar, danger: true },
  ];
  return (
    <article
      ref={setNodeRef}
      className={['var-card', isDragging ? 'is-dragging' : ''].filter(Boolean).join(' ')}
      aria-label={ko.mapping.varLabel(v.name)}
      data-testid={`var-${v.id}`}
      style={transform ? { transform: `translate3d(${transform.x}px, ${transform.y}px, 0)` } : undefined}
    >
      <header className="var-card-header">
        <span
          className="var-card-handle"
          {...listeners}
          {...attributes}
          role="presentation"
          tabIndex={-1}
          title={ko.mappingF7.dragCard}
        >
          {ko.mappingF7.handleGlyph}
        </span>
        <InlineName
          name={v.name}
          label={ko.mapping.varNameLabel}
          onRename={(n) => h.onRenameVariable(v.id, n)}
        />
        <span className="muted small var-card-count">{ko.mapping.itemCount(formatCount(nItems))}</span>
        <CardMenu
          label={ko.mappingF7.cardMenu(v.name)}
          items={menuItems}
          onPick={(id) => {
            if (id === 'delete') h.onDeleteVariable(v.id);
            else h.onSetType(v.id, id.slice('type:'.length) as VariableType);
          }}
        />
      </header>
      <ErrorList messages={h.errors.vars[v.id]} />
      {v.subs.map((s) => (
        <SubFactorBox key={s.id} v={v} s={s} h={h} />
      ))}
      {addingSub ? (
        <NameForm
          label={ko.mapping.subNameLabel}
          submitText={ko.common.create}
          onSubmit={(n) => {
            h.onAddSub(v.id, n);
            setAddingSub(false);
          }}
          onCancel={() => setAddingSub(false)}
        />
      ) : (
        <Button
          variant="ghost"
          className="add-sub"
          onClick={() => setAddingSub(true)}
          aria-label={ko.mapping.addSubTo(v.name)}
        >
          {ko.mapping.addSub}
        </Button>
      )}
    </article>
  );
}

export interface ColumnDef {
  key: string;
  title: string;
  type: VariableType;
}

export function TypeColumn({
  col,
  vars,
  h,
  compact = false,
}: {
  col: ColumnDef;
  vars: DraftVar[];
  h: BoardHandlers;
  compact?: boolean;
}) {
  const { setNodeRef, isOver } = useDroppable({ id: COL_DROP_PREFIX + col.type });
  return (
    <section
      ref={setNodeRef}
      className={['board-col', compact ? 'board-col-compact' : '', isOver ? 'is-over' : '']
        .filter(Boolean)
        .join(' ')}
      aria-labelledby={`col-${col.key}`}
    >
      <h3 id={`col-${col.key}`} className="board-col-title">
        {col.title}
      </h3>
      <TypeColumnBody col={col} vars={vars} h={h} />
    </section>
  );
}

function TypeColumnBody({ col, vars, h }: { col: ColumnDef; vars: DraftVar[]; h: BoardHandlers }) {
  const [adding, setAdding] = useState(false);
  return (
    <>
      {vars.map((v) => (
        <VariableCard key={v.id} v={v} h={h} />
      ))}
      {adding ? (
        <NameForm
          label={ko.mapping.varNameLabel}
          submitText={ko.common.create}
          onSubmit={(n) => {
            h.onAddVariable(col.type, n);
            setAdding(false);
          }}
          onCancel={() => setAdding(false)}
        />
      ) : (
        <Button
          variant="ghost"
          className="add-var"
          onClick={() => setAdding(true)}
          aria-label={ko.mapping.addVarTo(col.title)}
        >
          {ko.mapping.addVar}
        </Button>
      )}
    </>
  );
}

/** F7: "모형에 쓰지 않음" 열 — 기본은 접힘. 접혀 있어도 머리줄에 변수 카드를 놓을 수 있다. */
export function UnusedColumn({ col, vars, h }: { col: ColumnDef; vars: DraftVar[]; h: BoardHandlers }) {
  const { setNodeRef, isOver } = useDroppable({ id: COL_DROP_PREFIX + col.type });
  const [open, setOpen] = useState(false);
  return (
    <details
      ref={setNodeRef}
      className={['board-col', 'board-col-compact', 'board-col-unused', isOver ? 'is-over' : '']
        .filter(Boolean)
        .join(' ')}
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
      data-testid="unused-column"
    >
      <summary className="board-col-title">
        {col.title} <span className="muted small">{ko.mappingF7.unusedCount(formatCount(vars.length))}</span>
      </summary>
      {open ? <TypeColumnBody col={col} vars={vars} h={h} /> : null}
    </details>
  );
}

export function Pool({ items, h }: { items: string[]; h: BoardHandlers }) {
  const { setNodeRef, isOver } = useDroppable({ id: DROP_PREFIX + POOL });
  return (
    <section
      ref={setNodeRef}
      className={['pool', isOver ? 'is-over' : ''].filter(Boolean).join(' ')}
      aria-labelledby="pool-title"
    >
      <h3 id="pool-title">
        {ko.mapping.poolTitle}{' '}
        <Badge tone={items.length > 0 ? 'warn' : 'ok'}>
          <span data-testid="unmapped-count">{ko.mapping.unmapped(formatCount(items.length))}</span>
        </Badge>
      </h3>
      {items.length === 0 ? <p className="muted">{ko.mapping.poolEmpty}</p> : null}
      <ul className="item-list">
        {items.map((n) => (
          <ItemChip key={n} item={{ name: n }} container={POOL} order={items} h={h} />
        ))}
      </ul>
    </section>
  );
}
