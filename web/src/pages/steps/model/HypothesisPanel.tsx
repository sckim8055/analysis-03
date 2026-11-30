// 가설 패널: 문장·기대 방향·판정 기준을 고치고, 부모 가설의 순서를 끌어 놓기 또는 키보드(위·아래 단추)로
// 바꾸며, 표시 번호를 잠근다. 번호(H1, H1-1 …)는 서버가 순서·잠근 번호로 매긴다 (id 는 번호로 보이지 않음).
import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
} from '@dnd-kit/core';
import { Badge } from '../../../components/Badge';
import { Button } from '../../../components/Button';
import { ko } from '../../../i18n/ko';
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

const EXPECTED: { value: string; e: Expected; label: string }[] = [
  { value: 'none', e: null, label: ko.hypotheses.expectedOptions.none },
  { value: 'plus', e: '+', label: ko.hypotheses.expectedOptions.plus },
  { value: 'minus', e: '−', label: ko.hypotheses.expectedOptions.minus },
];

function expectedValue(e: Expected): string {
  return EXPECTED.find((x) => x.e === e)?.value ?? 'none';
}

const DRAG = 'hyp:';

function numberOf(it: HypothesisItem): string {
  return it.display_number ?? '';
}

function OrderControls({
  it,
  index,
  props,
}: {
  it: HypothesisItem;
  index: number;
  props: HypothesisPanelProps;
}) {
  const num = numberOf(it);
  const { attributes, listeners, setNodeRef } = useDraggable({ id: DRAG + it.id });
  const spec = props.numbers[it.id];
  const last = props.order.length - 1;
  return (
    <div className="mv-hyp-order">
      <button
        type="button"
        ref={setNodeRef}
        className="mv-hyp-drag"
        aria-label={ko.hypotheses.dragHandle(num)}
        {...attributes}
        {...listeners}
      >
        ⠿
      </button>
      <Button
        variant="ghost"
        aria-label={ko.hypotheses.moveUp(num)}
        disabled={index === 0}
        onClick={() => props.onMove(it.id, index - 1)}
      >
        ↑
      </Button>
      <Button
        variant="ghost"
        aria-label={ko.hypotheses.moveDown(num)}
        disabled={index === last}
        onClick={() => props.onMove(it.id, index + 1)}
      >
        ↓
      </Button>
      <label className="mv-small">
        <input
          type="checkbox"
          checked={spec?.locked === true}
          onChange={(e) =>
            props.onNumber(it.id, e.target.checked ? { number: spec?.number ?? num, locked: true } : null)
          }
        />
        {ko.hypotheses.lockNumber(num)}
      </label>
      {spec?.locked ? (
        <input
          type="text"
          size={6}
          maxLength={20}
          aria-label={ko.hypotheses.lockedNumber(num)}
          value={spec.number}
          onChange={(e) => props.onNumber(it.id, { number: e.target.value, locked: true })}
        />
      ) : null}
    </div>
  );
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
  const { edits, criteria, onEdit, onCriterion, focused, onFocus } = props;
  const num = numberOf(it);
  const drop = useDroppable({ id: DRAG + it.id, disabled: child });
  const edit = edits[it.key];
  const crit = criteria[it.key];
  const regenerated = edit?.expected !== undefined && !it.text_edited;
  const empty = it.text.trim() === '';
  const isFocused = focused.has(it.id);
  return (
    <li
      ref={child ? undefined : drop.setNodeRef}
      data-testid={child ? undefined : `hyp-row-${it.id}`}
      className={[
        'mv-hyp',
        child ? 'is-child' : '',
        isFocused ? 'is-highlight' : '',
        drop.isOver ? 'is-over' : '',
      ]
        .filter(Boolean)
        .join(' ')}
    >
      <div className="mv-hyp-head">
        <button
          type="button"
          className="mv-hyp-id"
          aria-pressed={isFocused}
          aria-label={ko.hypotheses.select(num)}
          onClick={() => onFocus(it.id)}
        >
          {num}
        </button>
        <Badge tone="info">{ko.hypotheses.kinds[it.kind] ?? it.kind}</Badge>
        {it.text_edited ? <span className="mv-small muted">{ko.hypotheses.textEdited}</span> : null}
        {!child && it.expansion ? (
          <span className="mv-small muted">
            {ko.hypotheses.expansionOf(
              it.expansion.x ? (props.nameOf?.(it.expansion.x) ?? it.expansion.x) : '',
              it.expansion.y ? (props.nameOf?.(it.expansion.y) ?? it.expansion.y) : '',
            )}
          </span>
        ) : null}
      </div>
      {child ? null : <OrderControls it={it} index={index} props={props} />}
      <input
        className="mv-hyp-text"
        type="text"
        aria-label={ko.hypotheses.text(num)}
        aria-invalid={empty || undefined}
        value={it.text}
        onChange={(e) => onEdit(it.key, { text: e.target.value })}
      />
      {empty ? (
        <p className="field-error" role="alert">
          {ko.hypotheses.textEmpty}
        </p>
      ) : null}
      {regenerated ? <p className="mv-small muted">{ko.hypotheses.regenerated}</p> : null}
      <div className="mv-hyp-controls">
        <label>
          <span className="mv-small">{ko.hypotheses.expected(num)}</span>
          <select
            value={expectedValue(it.expected)}
            onChange={(e) =>
              onEdit(it.key, { expected: EXPECTED.find((x) => x.value === e.target.value)!.e })
            }
          >
            {EXPECTED.map((x) => (
              <option key={x.value} value={x.value}>
                {x.label}
              </option>
            ))}
          </select>
        </label>
        {it.kind === 'mediation' && !child ? (
          <label>
            <span className="mv-small">{ko.hypotheses.criterion(num)}</span>
            <select
              value={crit?.method ?? ''}
              onChange={(e) =>
                onCriterion(it.key, { method: (e.target.value || null) as MediationMethod | null })
              }
            >
              <option value="">{ko.hypotheses.criterionDefault}</option>
              {(['bootstrap', 'sobel', 'baron_kenny'] as const).map((m) => (
                <option key={m} value={m}>
                  {ko.hypotheses.methods[m]}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        {it.kind === 'moderated_mediation' && !child ? (
          <label>
            <span className="mv-small">{ko.hypotheses.multiRule(num)}</span>
            <select
              value={crit?.multi_index_rule ?? 'any'}
              onChange={(e) => onCriterion(it.key, { multi_index_rule: e.target.value as MultiIndexRule })}
            >
              {(['any', 'all', 'manual'] as const).map((r) => (
                <option key={r} value={r}>
                  {ko.hypotheses.multiRules[r]}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        {it.kind === 'moderated_mediation' && !child ? (
          <span className="mv-small muted">{ko.hypotheses.multiRuleHint}</span>
        ) : null}
      </div>
      {it.children.length > 0 ? (
        <ul className="mv-hyp-children" aria-label={ko.hypotheses.children(num)}>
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
  return (
    <section className="mv-hyp-panel panel" aria-labelledby="mv-hyp-title">
      <h2 id="mv-hyp-title">{ko.hypotheses.listTitle}</h2>
      <p className="mv-small muted">{ko.hypotheses.orderHint}</p>
      {props.numbersStale ? (
        <p className="mv-small mv-dirty" role="status">
          {ko.hypotheses.numbersStale}
        </p>
      ) : null}
      <DndContext
        sensors={sensors}
        onDragEnd={(e) => {
          const from = String(e.active.id).slice(DRAG.length);
          const to = e.over ? String(e.over.id).slice(DRAG.length) : null;
          if (to !== null && to !== from) props.onMove(from, props.order.indexOf(to));
        }}
      >
        <ol className="mv-hyp-list">
          {ordered.map((it, i) => (
            <Row key={it.key} it={it} props={props} child={false} index={i} />
          ))}
        </ol>
      </DndContext>
    </section>
  );
}
