// 템플릿 선택 창 (계획서 4.6): GET /templates 의 네 묶음 카드 + 빈 캔버스.
// 카드 그림은 카드의 그래프를 캔버스와 같은 그리기(FlowCanvas)로 그린다 (저장한 그림 없음).
// 카드를 고르면 자리(X, M1, W, Y …)마다 맞는 종류의 매핑 변수를 고르게 하고 그래프를 만든다.
import { useMemo, useState } from 'react';
import { Badge } from '../../../components/Badge';
import { Button } from '../../../components/Button';
import { Dialog } from '../../../components/Dialog';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { ko } from '../../../i18n/ko';
import { useTemplates } from './api';
import { FlowCanvas } from './FlowCanvas';
import { autoLayout, emptyGraph } from './graphState';
import { displayName } from './Palette';
import { checkFill, fillTemplate, slotsOf, thumbnailGraph, type Fill } from './templates';
import type { Graph, MappedVariable, TemplateCard } from '../../../api/types-model';

export interface TemplatePickerProps {
  open: boolean;
  variables: readonly MappedVariable[];
  onClose: () => void;
  onCreate: (graph: Graph, card: TemplateCard) => void;
}

function Thumbnail({ card }: { card: TemplateCard }) {
  const state = useMemo(() => {
    const graph = thumbnailGraph(card);
    return { graph, positions: autoLayout(graph) };
  }, [card]);
  return (
    <div className="mv-thumb">
      <FlowCanvas state={state} mode="thumbnail" ariaLabel={ko.model.picker.thumbnail(card.title)} />
    </div>
  );
}

function VerifiedBadge({ card }: { card: TemplateCard }) {
  if (card.verified) return <Badge tone="ok">{ko.model.picker.verified}</Badge>;
  return (
    <span className="mv-unverified">
      <Badge tone="warn">{ko.model.picker.unverified}</Badge>
      {card.verification.reason ? <span className="mv-small muted">{card.verification.reason}</span> : null}
    </span>
  );
}

function Card({ card, onChoose }: { card: TemplateCard; onChoose: () => void }) {
  return (
    <li className="mv-card">
      <article aria-label={card.title}>
        <h4>
          {card.number !== null ? <span className="muted">{`${card.number}. `}</span> : null}
          {card.title}
        </h4>
        <Thumbnail card={card} />
        {card.default_options_text ? (
          <p className="mv-small">
            <span className="muted">{ko.model.picker.defaultOptions}: </span>
            {card.default_options_text}
          </p>
        ) : null}
        <VerifiedBadge card={card} />
        <div>
          <Button variant="primary" onClick={onChoose} aria-label={ko.model.picker.choose(card.title)}>
            {ko.common.select}
          </Button>
        </div>
      </article>
    </li>
  );
}

function FillForm({
  card,
  variables,
  onBack,
  onCreate,
}: {
  card: TemplateCard;
  variables: readonly MappedVariable[];
  onBack: () => void;
  onCreate: (graph: Graph) => void;
}) {
  const slots = useMemo(() => slotsOf(card), [card]);
  const [fill, setFill] = useState<Fill>({});
  const [covs, setCovs] = useState<string[]>([]);
  const [shown, setShown] = useState(false);
  const problems = checkFill(slots, fill, covs);
  const chosenElsewhere = (slot: string | null) =>
    new Set([
      ...Object.entries(fill)
        .filter(([k]) => k !== slot)
        .flatMap(([, v]) => v),
      ...(slot === null ? [] : covs),
    ]);

  function toggle(slot: string, name: string, multi: boolean) {
    setFill((f) => {
      const cur = f[slot] ?? [];
      if (!multi) return { ...f, [slot]: cur[0] === name ? [] : [name] };
      return { ...f, [slot]: cur.includes(name) ? cur.filter((x) => x !== name) : [...cur, name] };
    });
  }

  function problemText(): string[] {
    const label = (id: string | undefined) => slots.find((s) => s.nodeId === id)?.label ?? '';
    return problems.map((p) =>
      p.kind === 'empty'
        ? ko.model.picker.empty(label(p.slot))
        : p.kind === 'too_many'
          ? ko.model.picker.tooMany(label(p.slot))
          : ko.model.picker.duplicate(p.variable ?? ''),
    );
  }

  function create() {
    setShown(true);
    if (problems.length > 0) return;
    onCreate(fillTemplate(card, fill, variables, covs));
  }

  const controls = variables.filter((v) => v.type === 'control');
  return (
    <div className="mv-fill">
      <h3>{ko.model.picker.fillTitle(card.title)}</h3>
      <p className="muted mv-small">{ko.model.picker.fillHint}</p>
      <Thumbnail card={card} />
      {slots.map((s) => {
        const candidates = variables.filter((v) => v.type === s.type);
        const taken = chosenElsewhere(s.nodeId);
        const cur = fill[s.nodeId] ?? [];
        return (
          <fieldset key={s.nodeId} className="mv-slot">
            <legend>{ko.model.picker.slot(s.label, ko.model.roleNames[s.role] ?? s.role)}</legend>
            {candidates.length === 0 ? <p className="muted">{ko.model.picker.noCandidates}</p> : null}
            {candidates.map((v) => (
              <label key={v.name} className="mv-choice">
                <input
                  type={s.multi ? 'checkbox' : 'radio'}
                  name={`slot-${s.nodeId}`}
                  checked={cur.includes(v.name)}
                  disabled={taken.has(v.name)}
                  onChange={() => toggle(s.nodeId, v.name, s.multi)}
                />
                {displayName(v)}
              </label>
            ))}
          </fieldset>
        );
      })}
      {controls.length > 0 ? (
        <fieldset className="mv-slot">
          <legend>{ko.model.picker.covariates}</legend>
          {controls.map((v) => {
            const taken = chosenElsewhere(null);
            return (
              <label key={v.name} className="mv-choice">
                <input
                  type="checkbox"
                  checked={covs.includes(v.name)}
                  disabled={taken.has(v.name)}
                  onChange={() =>
                    setCovs((c) => (c.includes(v.name) ? c.filter((x) => x !== v.name) : [...c, v.name]))
                  }
                />
                {displayName(v)}
              </label>
            );
          })}
        </fieldset>
      ) : null}
      <p className="muted mv-small">{ko.model.picker.optionsNotStored}</p>
      {shown && problems.length > 0 ? (
        <ul className="field-error" role="alert">
          {problemText().map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ul>
      ) : null}
      <div className="step-actions">
        <Button onClick={onBack}>{ko.model.picker.back}</Button>
        <Button variant="primary" onClick={create}>
          {ko.model.picker.create}
        </Button>
      </div>
    </div>
  );
}

export function TemplatePicker({ open, variables, onClose, onCreate }: TemplatePickerProps) {
  const q = useTemplates();
  const [chosen, setChosen] = useState<TemplateCard | null>(null);
  const close = () => {
    setChosen(null);
    onClose();
  };
  const catalog = q.data;
  return (
    <Dialog open={open} title={ko.model.picker.title} onClose={close}>
      <div className="mv-picker">
        {q.error ? <ErrorNotice error={q.error} /> : null}
        {q.isLoading ? <p className="muted">{ko.common.loading}</p> : null}
        {catalog && chosen ? (
          <FillForm
            card={chosen}
            variables={variables}
            onBack={() => setChosen(null)}
            onCreate={(g) => {
              onCreate(g, chosen);
              close();
            }}
          />
        ) : null}
        {catalog && !chosen ? (
          <>
            <p className="muted mv-small">{ko.model.picker.intro}</p>
            {catalog.groups.map((g) => (
              <section key={g.id} aria-label={g.title} className="mv-card-group">
                <h3>{g.title}</h3>
                <ul className="mv-cards">
                  {catalog.templates
                    .filter((c) => c.group === g.id)
                    .map((c) => (
                      <Card key={c.id} card={c} onChoose={() => setChosen(c)} />
                    ))}
                </ul>
              </section>
            ))}
            <section aria-label={ko.model.picker.blank} className="mv-card-group">
              <h3>{ko.model.picker.blank}</h3>
              <p className="muted mv-small">{ko.model.picker.blankHint}</p>
              <VerifiedBadge card={catalog.blank} />
              <Button
                onClick={() => {
                  onCreate(emptyGraph(), catalog.blank);
                  close();
                }}
                aria-label={ko.model.picker.choose(catalog.blank.title)}
              >
                {catalog.blank.title}
              </Button>
            </section>
          </>
        ) : null}
      </div>
    </Dialog>
  );
}
