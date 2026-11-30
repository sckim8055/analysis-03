// 왼쪽 변수 목록: 매핑한 변수를 종류별로 묶어 보여 준다. 끌어서 캔버스에 놓거나 "놓기" 단추(키보드)로 놓는다.
import type { DragEvent } from 'react';
import { Button } from '../../../components/Button';
import { ko } from '../../../i18n/ko';
import { VARIABLE_MIME } from './FlowCanvas';
import type { Graph, MappedVariable, VariableType } from '../../../api/types-model';
import { VARIABLE_TYPES } from '../../../api/types-model';

export interface PaletteProps {
  variables: readonly MappedVariable[];
  graph: Graph;
  onPlace: (variable: MappedVariable) => void;
}

export function displayName(v: Pick<MappedVariable, 'name' | 'label'>): string {
  return v.label ? `${v.label} (${v.name})` : v.name;
}

/** 열 변수 표시 (서버가 정한 조절변수 종류) */
export function columnNote(v: MappedVariable): string | null {
  if (!v.column) return null;
  const kind = v.column.moderator_kind
    ? (ko.mapping.moderatorKinds[v.column.moderator_kind] ?? v.column.moderator_kind)
    : '';
  return ko.model.columnVariable(kind);
}

export function Palette({ variables, graph, onPlace }: PaletteProps) {
  const used = new Set(graph.nodes.map((n) => n.variable));
  const groups = VARIABLE_TYPES.map((type) => ({
    type,
    vars: variables.filter((v) => v.type === type),
  })).filter((g) => g.vars.length > 0);

  function onDragStart(e: DragEvent<HTMLLIElement>, v: MappedVariable) {
    e.dataTransfer.setData(VARIABLE_MIME, v.name);
    e.dataTransfer.effectAllowed = 'copy';
  }

  return (
    <nav className="mv-palette panel" aria-label={ko.model.palette}>
      <h2>{ko.model.palette}</h2>
      <p className="muted mv-small">{ko.model.paletteHint}</p>
      {groups.map((g) => (
        <section key={g.type} className="mv-palette-group" aria-label={ko.model.typeNames[g.type]}>
          <h3>{ko.model.typeNames[g.type as VariableType]}</h3>
          {g.type === 'other' ? <p className="muted mv-small">{ko.model.otherNotPlaceable}</p> : null}
          <ul>
            {g.vars.map((v) => {
              const placed = used.has(v.name);
              const placeable = g.type !== 'other' && !placed;
              return (
                <li
                  key={v.name}
                  className={['mv-palette-item', placed ? 'is-placed' : ''].filter(Boolean).join(' ')}
                  draggable={placeable}
                  onDragStart={placeable ? (e) => onDragStart(e, v) : undefined}
                >
                  <span className="mv-palette-name">{displayName(v)}</span>
                  {columnNote(v) ? <span className="muted mv-small">{columnNote(v)}</span> : null}
                  {placed ? (
                    <span className="muted mv-small">{ko.model.placed}</span>
                  ) : g.type !== 'other' ? (
                    <Button
                      variant="ghost"
                      onClick={() => onPlace(v)}
                      aria-label={ko.model.placeVariable(displayName(v))}
                    >
                      {ko.model.place}
                    </Button>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </nav>
  );
}
