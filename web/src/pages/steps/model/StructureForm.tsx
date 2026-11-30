// "구조 편집" 양식: 마우스 없이 캔버스와 같은 모형을 만든다 (변수 놓기·경로 추가·조절 추가·지우기).
// 캔버스와 같은 reducer 로 동작을 보내므로 두 화면이 언제나 같은 상태를 보여 준다.
import { useId, useState, type FormEvent } from 'react';
import { Button } from '../../../components/Button';
import { ko } from '../../../i18n/ko';
import { moderationId, nodeName, pathId, type Action } from './graphState';
import { displayName } from './Palette';
import { roleForType } from './templates';
import type { Graph, MappedVariable, ModerationEdge, Role } from '../../../api/types-model';

export interface StructureFormProps {
  graph: Graph;
  variables: readonly MappedVariable[];
  dispatch: (a: Action) => void;
  errors?: ReadonlyMap<string, string[]>;
}

const MOD: readonly Role[] = ['W', 'Z'];

function ErrorList({ messages }: { messages: string[] | undefined }) {
  if (!messages || messages.length === 0) return null;
  return (
    <ul className="mv-inline-errors" role="list">
      {messages.map((m) => (
        <li key={m}>{m}</li>
      ))}
    </ul>
  );
}

export function modText(graph: Graph, m: ModerationEdge): string {
  const ms = [m.moderator, m.co_moderator].filter((x): x is string => x !== null);
  return `${ms.map((x) => nodeName(graph, x)).join(' × ')} → (${nodeName(graph, m.source)} → ${nodeName(graph, m.target)})`;
}

export function StructureForm({ graph, variables, dispatch, errors }: StructureFormProps) {
  const id = useId();
  const used = new Set(graph.nodes.map((n) => n.variable));
  const free = variables.filter((v) => v.type !== 'other' && !used.has(v.name));
  const nodes = graph.nodes.filter((n) => n.role !== 'COV');
  const moderators = graph.nodes.filter((n) => MOD.includes(n.role));

  const [variable, setVariable] = useState('');
  const [modRole, setModRole] = useState<Role>('W');
  const [source, setSource] = useState('');
  const [target, setTarget] = useState('');
  const [moderator, setModerator] = useState('');
  const [path, setPath] = useState('');
  const [co, setCo] = useState('');
  const [problem, setProblem] = useState<string | null>(null);

  const chosen = variables.find((v) => v.name === variable);

  function addNode(e: FormEvent) {
    e.preventDefault();
    if (!chosen) return;
    const role = chosen.type === 'moderator' ? modRole : roleForType(chosen.type, graph.nodes);
    if (role === null) return;
    dispatch({ type: 'addNode', variable: chosen.name, role, label: chosen.label ?? null });
    setVariable('');
  }

  function addPath(e: FormEvent) {
    e.preventDefault();
    if (!source || !target) {
      setProblem(ko.model.form.needTwo);
      return;
    }
    setProblem(null);
    dispatch({ type: 'addPath', source, target });
  }

  function addModeration(e: FormEvent) {
    e.preventDefault();
    const p = graph.paths.find((x) => pathId(x.source, x.target) === path);
    if (!moderator || !p) {
      setProblem(ko.model.form.needModeration);
      return;
    }
    setProblem(null);
    dispatch({
      type: 'addModeration',
      moderator,
      source: p.source,
      target: p.target,
      co_moderator: co || null,
    });
  }

  return (
    <section className="mv-form panel" aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`}>{ko.model.form.title}</h2>
      <p className="muted mv-small">{ko.model.form.hint}</p>
      {problem ? (
        <p className="field-error" role="alert">
          {problem}
        </p>
      ) : null}
      <div className="mv-form-grid">
        <form onSubmit={addNode} aria-label={ko.model.form.addNode}>
          <h3>{ko.model.form.addNode}</h3>
          <label className="field">
            <span className="field-label">{ko.model.form.variable}</span>
            <select value={variable} onChange={(e) => setVariable(e.target.value)}>
              <option value="">{ko.model.form.choose}</option>
              {free.map((v) => (
                <option key={v.name} value={v.name}>
                  {`${displayName(v)} · ${ko.model.typeNames[v.type] ?? v.type}`}
                </option>
              ))}
            </select>
          </label>
          {chosen?.type === 'moderator' ? (
            <label className="field">
              <span className="field-label">{ko.model.form.role}</span>
              <select value={modRole} onChange={(e) => setModRole(e.target.value as Role)}>
                {MOD.map((r) => (
                  <option key={r} value={r}>
                    {ko.model.roleNames[r]}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
          <Button type="submit" disabled={!chosen}>
            {ko.model.form.addNodeButton}
          </Button>
        </form>

        <form onSubmit={addPath} aria-label={ko.model.form.addPath}>
          <h3>{ko.model.form.addPath}</h3>
          <label className="field">
            <span className="field-label">{ko.model.form.source}</span>
            <select value={source} onChange={(e) => setSource(e.target.value)}>
              <option value="">{ko.model.form.choose}</option>
              {nodes.map((n) => (
                <option key={n.id} value={n.id}>
                  {nodeName(graph, n.id)}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">{ko.model.form.target}</span>
            <select value={target} onChange={(e) => setTarget(e.target.value)}>
              <option value="">{ko.model.form.choose}</option>
              {nodes.map((n) => (
                <option key={n.id} value={n.id}>
                  {nodeName(graph, n.id)}
                </option>
              ))}
            </select>
          </label>
          <Button type="submit">{ko.model.form.addPathButton}</Button>
        </form>

        <form onSubmit={addModeration} aria-label={ko.model.form.addModeration}>
          <h3>{ko.model.form.addModeration}</h3>
          <label className="field">
            <span className="field-label">{ko.model.form.moderator}</span>
            <select value={moderator} onChange={(e) => setModerator(e.target.value)}>
              <option value="">{ko.model.form.choose}</option>
              {moderators.map((n) => (
                <option key={n.id} value={n.id}>
                  {nodeName(graph, n.id)}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">{ko.model.form.path}</span>
            <select value={path} onChange={(e) => setPath(e.target.value)}>
              <option value="">{ko.model.form.choose}</option>
              {graph.paths.map((p) => (
                <option key={pathId(p.source, p.target)} value={pathId(p.source, p.target)}>
                  {`${nodeName(graph, p.source)} → ${nodeName(graph, p.target)}`}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">{ko.model.form.coModerator}</span>
            <select value={co} onChange={(e) => setCo(e.target.value)}>
              <option value="">{ko.model.form.noCoModerator}</option>
              {moderators
                .filter((n) => n.id !== moderator)
                .map((n) => (
                  <option key={n.id} value={n.id}>
                    {nodeName(graph, n.id)}
                  </option>
                ))}
            </select>
          </label>
          <Button type="submit">{ko.model.form.addModerationButton}</Button>
        </form>
      </div>

      <div className="mv-form-lists">
        <section aria-label={ko.model.form.nodes}>
          <h3>{ko.model.form.nodes}</h3>
          {graph.nodes.length === 0 ? <p className="muted">{ko.model.form.none}</p> : null}
          <ul className="mv-element-list">
            {graph.nodes.map((n) => {
              const name = nodeName(graph, n.id);
              return (
                <li key={n.id}>
                  <span className={`mv-role-chip mv-role-${n.role}`}>{n.role}</span>
                  <span>{name}</span>
                  {MOD.includes(n.role) ? (
                    <select
                      aria-label={ko.model.form.changeRole(name)}
                      value={n.role}
                      onChange={(e) => dispatch({ type: 'setRole', id: n.id, role: e.target.value as Role })}
                    >
                      {MOD.map((r) => (
                        <option key={r} value={r}>
                          {ko.model.roleNames[r]}
                        </option>
                      ))}
                    </select>
                  ) : null}
                  <Button
                    variant="ghost"
                    aria-label={ko.model.form.removeNode(name)}
                    onClick={() => dispatch({ type: 'removeNode', id: n.id })}
                  >
                    {ko.model.form.remove}
                  </Button>
                  <ErrorList messages={errors?.get(n.id)} />
                </li>
              );
            })}
          </ul>
        </section>
        <section aria-label={ko.model.form.paths}>
          <h3>{ko.model.form.paths}</h3>
          {graph.paths.length === 0 ? <p className="muted">{ko.model.form.none}</p> : null}
          <ul className="mv-element-list">
            {graph.paths.map((p) => {
              const text = `${nodeName(graph, p.source)} → ${nodeName(graph, p.target)}`;
              const pid = pathId(p.source, p.target);
              return (
                <li key={pid}>
                  <span>{text}</span>
                  <Button
                    variant="ghost"
                    aria-label={ko.model.form.removePath(text)}
                    onClick={() => dispatch({ type: 'removePath', source: p.source, target: p.target })}
                  >
                    {ko.model.form.remove}
                  </Button>
                  <ErrorList messages={errors?.get(pid)} />
                </li>
              );
            })}
          </ul>
        </section>
        <section aria-label={ko.model.form.moderations}>
          <h3>{ko.model.form.moderations}</h3>
          {graph.moderations.length === 0 ? <p className="muted">{ko.model.form.none}</p> : null}
          <ul className="mv-element-list">
            {graph.moderations.map((m) => {
              const text = modText(graph, m);
              const mid = moderationId(m);
              return (
                <li key={mid}>
                  <span>{text}</span>
                  <Button
                    variant="ghost"
                    aria-label={ko.model.form.removeModeration(text)}
                    onClick={() => dispatch({ type: 'removeModeration', moderation: m })}
                  >
                    {ko.model.form.remove}
                  </Button>
                  <ErrorList messages={errors?.get(mid)} />
                </li>
              );
            })}
          </ul>
        </section>
      </div>
    </section>
  );
}
