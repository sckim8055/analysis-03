// 가설 패널: 서버가 만든 순서 그대로(번호 자동, 순서 바꾸기 없음) 문장·기대 방향·판정 기준을 고친다.
import { Badge } from '../../../components/Badge';
import { ko } from '../../../i18n/ko';
import type { CriteriaByKey, Edits } from './hypothesisEdits';
import type {
  Expected,
  HypothesisItem,
  HypothesisList,
  MediationMethod,
  MultiIndexRule,
} from '../../../api/types-model';

export interface HypothesisPanelProps {
  list: HypothesisList;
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

function Row({ it, props, child }: { it: HypothesisItem; props: HypothesisPanelProps; child: boolean }) {
  const { edits, criteria, onEdit, onCriterion, focused, onFocus } = props;
  const edit = edits[it.key];
  const crit = criteria[it.key];
  const regenerated = edit?.expected !== undefined && !it.text_edited;
  const empty = it.text.trim() === '';
  const isFocused = focused.has(it.id);
  return (
    <li
      className={['mv-hyp', child ? 'is-child' : '', isFocused ? 'is-highlight' : '']
        .filter(Boolean)
        .join(' ')}
    >
      <div className="mv-hyp-head">
        <button
          type="button"
          className="mv-hyp-id"
          aria-pressed={isFocused}
          aria-label={ko.hypotheses.select(it.id)}
          onClick={() => onFocus(it.id)}
        >
          {it.id}
        </button>
        <Badge tone="info">{ko.hypotheses.kinds[it.kind] ?? it.kind}</Badge>
        {it.text_edited ? <span className="mv-small muted">{ko.hypotheses.textEdited}</span> : null}
      </div>
      <input
        className="mv-hyp-text"
        type="text"
        aria-label={ko.hypotheses.text(it.id)}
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
          <span className="mv-small">{ko.hypotheses.expected(it.id)}</span>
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
            <span className="mv-small">{ko.hypotheses.criterion(it.id)}</span>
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
            <span className="mv-small">{ko.hypotheses.multiRule(it.id)}</span>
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
        <ul className="mv-hyp-children" aria-label={ko.hypotheses.children(it.id)}>
          {it.children.map((c) => (
            <Row key={c.key} it={c} props={props} child />
          ))}
        </ul>
      ) : null}
    </li>
  );
}

export function HypothesisPanel(props: HypothesisPanelProps) {
  return (
    <section className="mv-hyp-panel panel" aria-labelledby="mv-hyp-title">
      <h2 id="mv-hyp-title">{ko.hypotheses.listTitle}</h2>
      <p className="mv-small muted">{ko.hypotheses.orderReadOnly}</p>
      <ol className="mv-hyp-list">
        {props.list.items.map((it) => (
          <Row key={it.key} it={it} props={props} child={false} />
        ))}
      </ol>
    </section>
  );
}
