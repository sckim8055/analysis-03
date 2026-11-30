// 연구모형 캔버스 (@xyflow/react). 편집 캔버스·가설 강조 캔버스·템플릿 썸네일이 모두 이 그리기를 쓴다.
// - 노드 = 변수 (공변량 제외), 경로 = 직선 화살표, 조절 = 조절변수에서 경로 가운데 점(앵커)으로 가는 화살표.
//   3원 상호작용(W×Z)은 조절 화살표 하나 + 두 번째 조절변수에서 같은 점으로 가는 점선.
// - 상태는 모형 상태(graphState) 하나: 캔버스는 동작(Action)만 보낸다.
import {
  BaseEdge,
  Controls,
  Handle,
  MarkerType,
  NodeChangeset,
  Position,
  ReactFlow,
  ReactFlowProvider,
  getStraightPath,
  useReactFlow,
  type Connection,
  type Edge,
  type EdgeChangeset,
  type EdgeProps,
  type Node,
  type NodeProps,
} from '@xyflow/react';
import '@xyflow/react/style.css';
import { useCallback, useEffect, useMemo, useState, type DragEvent } from 'react';
import { ko } from '../../../i18n/ko';
import {
  ANCHOR_SIZE,
  NODE_H,
  NODE_W,
  anchorId,
  coModerationId,
  isCanvasNode,
  modAnchorId,
  moderationId,
  nodeName,
  parseAnchorId,
  parseModAnchorId,
  pathId,
  pathMidpoint,
  type Action,
  type ModelState,
  type Pos,
} from './graphState';
import type { Role } from '../../../api/types-model';

export const VARIABLE_MIME = 'application/x-analysis03-variable';

type VarData = {
  role: Role;
  name: string;
  highlighted: boolean;
  errors: string[];
};
type AnchorData = { label: string };
type VarNode = Node<VarData, 'variable'>;
type AnchorNode = Node<AnchorData, 'anchor'>;
type FlowNode = VarNode | AnchorNode;
type LineData = { label?: string; highlighted: boolean; error: boolean; dashed?: boolean };
type FlowEdge = Edge<LineData, 'path' | 'moderation'>;

const MOD_ROLES = new Set<Role>(['W', 'Z']);
const LABEL_AT = 0.32;

function VariableNode({ data, selected }: NodeProps<VarNode>) {
  const cls = [
    'mv-node',
    `mv-role-${data.role}`,
    selected ? 'is-selected' : '',
    data.highlighted ? 'is-highlight' : '',
    data.errors.length > 0 ? 'has-error' : '',
  ]
    .filter(Boolean)
    .join(' ');
  return (
    <div className={cls} title={data.errors.join('\n') || undefined}>
      <Handle type="target" id="in" position={Position.Left} />
      <span className="mv-node-role">{data.role === 'M' ? 'M' : data.role}</span>
      <span className="mv-node-name">{data.name}</span>
      {data.errors.length > 0 ? (
        <span className="mv-node-error" aria-hidden="true">
          !
        </span>
      ) : null}
      <Handle type="source" id="out" position={Position.Right} />
      {MOD_ROLES.has(data.role) ? (
        <Handle type="source" id="mod" position={data.role === 'W' ? Position.Bottom : Position.Top} />
      ) : null}
    </div>
  );
}

function PathAnchor({ data }: NodeProps<AnchorNode>) {
  return (
    <div className="mv-anchor" aria-label={data.label}>
      <Handle type="target" id="in" position={Position.Top} className="mv-anchor-handle" />
    </div>
  );
}

function lineClass(data: LineData | undefined, selected: boolean | undefined): string {
  return [
    'mv-line',
    data?.dashed ? 'is-dashed' : '',
    selected ? 'is-selected' : '',
    data?.highlighted ? 'is-highlight' : '',
    data?.error ? 'has-error' : '',
  ]
    .filter(Boolean)
    .join(' ');
}

function PathLine(props: EdgeProps<FlowEdge>) {
  const [path] = getStraightPath(props);
  // 라벨은 가운데(조절 연결점)를 피해 선의 앞쪽 1/3 지점에 둔다
  const labelX = props.sourceX + (props.targetX - props.sourceX) * LABEL_AT;
  const labelY = props.sourceY + (props.targetY - props.sourceY) * LABEL_AT;
  return (
    <BaseEdge
      path={path}
      markerEnd={props.markerEnd}
      className={lineClass(props.data, props.selected)}
      label={props.data?.label}
      labelX={labelX}
      labelY={labelY}
      labelShowBg
      labelBgPadding={[4, 2]}
      labelBgBorderRadius={3}
    />
  );
}

const nodeTypes = { variable: VariableNode, anchor: PathAnchor };
const edgeTypes = { path: PathLine, moderation: PathLine };

export type CanvasMode = 'edit' | 'view' | 'thumbnail';

export interface FlowCanvasProps {
  state: ModelState;
  mode: CanvasMode;
  ariaLabel: string;
  dispatch?: (a: Action) => void;
  /** 고른 요소 id (편집: 지우기 대상, 보기: 강조 연동) */
  selected?: readonly string[];
  onSelect?: (ids: string[]) => void;
  highlight?: ReadonlySet<string>;
  errors?: ReadonlyMap<string, string[]>;
  labels?: ReadonlyMap<string, string>;
  /** 변수 목록에서 끌어 놓은 변수 (편집 모드) */
  onDropVariable?: (variable: string, position: Pos) => void;
}

function buildNodes(p: FlowCanvasProps, selected: ReadonlySet<string>): FlowNode[] {
  const { graph, positions } = p.state;
  const out: FlowNode[] = [];
  for (const n of graph.nodes.filter(isCanvasNode)) {
    out.push({
      id: n.id,
      type: 'variable',
      position: positions[n.id] ?? { x: 0, y: 0 },
      width: NODE_W,
      height: NODE_H,
      selected: selected.has(n.id),
      ariaLabel: ko.model.nodeAria(ko.model.roleNames[n.role] ?? n.role, nodeName(graph, n.id)),
      data: {
        role: n.role,
        name: nodeName(graph, n.id),
        highlighted: p.highlight?.has(n.id) ?? false,
        errors: p.errors?.get(n.id) ?? [],
      },
    });
  }
  for (const e of graph.paths) {
    const s = positions[e.source];
    const t = positions[e.target];
    if (!s || !t) continue;
    const mid = pathMidpoint(s, t);
    out.push({
      id: anchorId(e.source, e.target),
      type: 'anchor',
      position: { x: mid.x - ANCHOR_SIZE / 2, y: mid.y - ANCHOR_SIZE / 2 },
      width: ANCHOR_SIZE,
      height: ANCHOR_SIZE,
      draggable: false,
      selectable: false,
      deletable: false,
      focusable: false,
      data: { label: ko.model.anchorAria(nodeName(graph, e.source), nodeName(graph, e.target)) },
    });
  }
  // F7: 편집 캔버스에서 2원 조절 화살표 가운데에 놓는 점 — 두 번째 조절변수를 이으면 3원 조절(W×Z)
  if (p.mode === 'edit') {
    for (const m of graph.moderations) {
      if (m.co_moderator !== null) continue;
      // 이 조절변수·경로의 3원 조절이 이미 있으면 놓는 점을 그리지 않는다
      if (
        graph.moderations.some(
          (x) =>
            x.co_moderator !== null &&
            x.source === m.source &&
            x.target === m.target &&
            (x.moderator === m.moderator || x.co_moderator === m.moderator),
        )
      )
        continue;
      const mp = positions[m.moderator];
      const s = positions[m.source];
      const t = positions[m.target];
      if (!mp || !s || !t) continue;
      const pm = pathMidpoint(s, t);
      const cx = (mp.x + NODE_W / 2 + pm.x) / 2;
      const cy = (mp.y + NODE_H / 2 + pm.y) / 2;
      out.push({
        id: modAnchorId(m),
        type: 'anchor',
        className: 'mv-mod-anchor-node',
        position: { x: cx - ANCHOR_SIZE / 2, y: cy - ANCHOR_SIZE / 2 },
        width: ANCHOR_SIZE,
        height: ANCHOR_SIZE,
        draggable: false,
        selectable: false,
        deletable: false,
        focusable: false,
        data: {
          label: ko.modelF7.modAnchorAria(
            nodeName(graph, m.moderator),
            nodeName(graph, m.source),
            nodeName(graph, m.target),
          ),
        },
      });
    }
  }
  return out;
}

function buildEdges(p: FlowCanvasProps, selected: ReadonlySet<string>): FlowEdge[] {
  const { graph, positions } = p.state;
  const marker = { type: MarkerType.ArrowClosed, width: 18, height: 18, color: 'var(--color-text)' };
  const roleOf = (id: string) => graph.nodes.find((n) => n.id === id)?.role;
  const out: FlowEdge[] = [];
  for (const e of graph.paths) {
    if (!positions[e.source] || !positions[e.target]) continue;
    const id = pathId(e.source, e.target);
    out.push({
      id,
      type: 'path',
      source: e.source,
      target: e.target,
      sourceHandle: 'out',
      targetHandle: 'in',
      markerEnd: marker,
      selected: selected.has(id),
      ariaLabel: ko.model.pathAria(nodeName(graph, e.source), nodeName(graph, e.target)),
      data: {
        label: p.labels?.get(id),
        highlighted: p.highlight?.has(id) ?? false,
        error: p.errors?.has(id) ?? false,
      },
    });
  }
  for (const m of graph.moderations) {
    if (!positions[m.moderator] || !positions[m.source] || !positions[m.target]) continue;
    const id = moderationId(m);
    const anchor = anchorId(m.source, m.target);
    const base = {
      highlighted: p.highlight?.has(id) ?? false,
      error: p.errors?.has(id) ?? false,
    };
    const names = [m.moderator, m.co_moderator].filter((x): x is string => x !== null);
    const aria = ko.model.moderationAria(
      names.map((x) => nodeName(graph, x)).join(' × '),
      nodeName(graph, m.source),
      nodeName(graph, m.target),
    );
    const handle = (who: string) => (MOD_ROLES.has(roleOf(who) ?? 'X') ? 'mod' : 'out');
    const label = [m.co_moderator ? ko.model.threeWay : '', p.labels?.get(id) ?? '']
      .filter(Boolean)
      .join(' ');
    out.push({
      id,
      type: 'moderation',
      source: m.moderator,
      target: anchor,
      sourceHandle: handle(m.moderator),
      targetHandle: 'in',
      markerEnd: marker,
      selected: selected.has(id),
      ariaLabel: aria,
      data: { ...base, label: label || undefined },
    });
    if (m.co_moderator && positions[m.co_moderator]) {
      const cid = coModerationId(m);
      out.push({
        id: cid,
        type: 'moderation',
        source: m.co_moderator,
        target: anchor,
        sourceHandle: handle(m.co_moderator),
        targetHandle: 'in',
        selected: selected.has(id),
        ariaLabel: aria,
        data: { ...base, dashed: true },
      });
    }
  }
  return out;
}

/** co 선(c:…)은 그 조절(m:…)과 같은 요소로 다룬다. */
function canonicalId(id: string): string {
  return id.startsWith('c:') ? `m:${id.slice(2)}` : id;
}

function Inner(props: FlowCanvasProps) {
  const { mode, dispatch, onSelect, onDropVariable } = props;
  const edit = mode === 'edit';
  const thumb = mode === 'thumbnail';
  const selected = useMemo(() => new Set(props.selected ?? []), [props.selected]);
  const derived = useMemo(() => buildNodes(props, selected), [props, selected]);
  const edges = useMemo(() => buildEdges(props, selected), [props, selected]);
  const [nodes, setNodes] = useState<FlowNode[]>(derived);
  const flow = useReactFlow();

  // 모형 상태 → 캔버스 노드 (캔버스가 잰 크기 정보는 유지)
  useEffect(() => {
    setNodes((prev) => {
      const old = new Map(prev.map((n) => [n.id, n]));
      return derived.map((d) => {
        const o = old.get(d.id);
        return (o ? { ...o, ...d, measured: o.measured } : d) as FlowNode;
      });
    });
  }, [derived]);

  // 변수가 늘거나 줄면 (단추·양식으로 놓은 변수가 화면 밖에 있지 않게) 화면에 맞춘다
  const nodeCount = derived.length;
  useEffect(() => {
    if (thumb) return;
    const t = window.setTimeout(() => void flow.fitView({ padding: 0.15 }), 50);
    return () => window.clearTimeout(t);
  }, [nodeCount, flow, thumb]);

  const select = useCallback(
    (changes: { id: string; type: string; selected?: boolean }[]) => {
      if (!onSelect) return;
      const next = new Set(selected);
      let changed = false;
      for (const c of changes) {
        if (c.type !== 'select') continue;
        const id = canonicalId(c.id);
        if (c.selected && !next.has(id)) {
          next.add(id);
          changed = true;
        } else if (!c.selected && next.has(id)) {
          next.delete(id);
          changed = true;
        }
      }
      if (changed) onSelect([...next]);
    },
    [onSelect, selected],
  );

  const onNodesChange = useCallback(
    (changes: NodeChangeset<FlowNode>) => {
      const list = changes.toArray().filter((c) => c.type !== 'remove');
      setNodes((prev) => new NodeChangeset<FlowNode>(list).applyTo(prev));
      for (const c of list) {
        if (c.type === 'position' && c.position && dispatch && edit) {
          dispatch({ type: 'move', id: c.id, position: c.position });
        }
      }
      select(list as { id: string; type: string; selected?: boolean }[]);
    },
    [dispatch, edit, select],
  );

  const onEdgesChange = useCallback(
    (changes: EdgeChangeset<FlowEdge>) =>
      select(changes.toArray() as { id: string; type: string; selected?: boolean }[]),
    [select],
  );

  const onConnect = useCallback(
    (c: Connection) => {
      if (!dispatch) return;
      const mod = parseModAnchorId(c.target, props.state.graph.moderations);
      if (mod) {
        dispatch({ type: 'addThreeWay', moderation: mod, co_moderator: c.source });
        return;
      }
      const path = parseAnchorId(c.target);
      if (path) dispatch({ type: 'addModeration', moderator: c.source, ...path });
      else if (!c.target.startsWith('a:') && !c.target.startsWith('ma:'))
        dispatch({ type: 'addPath', source: c.source, target: c.target });
    },
    [dispatch, props.state.graph.moderations],
  );

  const onDelete = useCallback(
    ({ nodes: ns, edges: es }: { nodes: FlowNode[]; edges: FlowEdge[] }) => {
      if (!dispatch) return;
      const ids = [...ns.map((n) => n.id), ...es.map((e) => canonicalId(e.id))];
      if (ids.length > 0) dispatch({ type: 'removeElements', ids });
      onSelect?.([]);
    },
    [dispatch, onSelect],
  );

  const onDrop = useCallback(
    (e: DragEvent<HTMLDivElement>) => {
      const variable = e.dataTransfer.getData(VARIABLE_MIME);
      if (!variable || !onDropVariable) return;
      e.preventDefault();
      const pos = flow.screenToFlowPosition({ x: e.clientX, y: e.clientY });
      onDropVariable(variable, { x: pos.x - NODE_W / 2, y: pos.y - NODE_H / 2 });
    },
    [flow, onDropVariable],
  );

  const ariaLabelConfig = useMemo(
    () => ({
      'node.a11yDescription.default': ko.model.flow.nodeDescription,
      'node.a11yDescription.keyboardDisabled': ko.model.flow.nodeDescriptionNoKeys,
      'node.a11yDescription.ariaLiveMessage': ({
        direction,
        x,
        y,
      }: {
        direction: string;
        x: number;
        y: number;
      }) => ko.model.flow.moved(ko.model.flow.directions[direction] ?? direction, String(x), String(y)),
      'edge.a11yDescription.default': ko.model.flow.edgeDescription,
      'controls.ariaLabel': ko.model.flow.controls,
      'controls.zoomIn.ariaLabel': ko.model.flow.zoomIn,
      'controls.zoomOut.ariaLabel': ko.model.flow.zoomOut,
      'controls.fitView.ariaLabel': ko.model.flow.fitView,
      'controls.interactive.ariaLabel': ko.model.flow.interactive,
      'minimap.ariaLabel': ko.model.flow.minimap,
      'handle.ariaLabel': ko.model.flow.handle,
    }),
    [],
  );

  return (
    <div
      className={`mv-canvas mv-canvas-${mode}`}
      onDragOver={edit ? (e) => e.preventDefault() : undefined}
      onDrop={edit ? onDrop : undefined}
      {...(thumb ? { role: 'img', 'aria-label': props.ariaLabel } : { 'aria-label': props.ariaLabel })}
    >
      <ReactFlow<FlowNode, FlowEdge>
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onConnect={edit ? onConnect : undefined}
        onDelete={edit ? onDelete : undefined}
        onNodeDragStart={edit && dispatch ? () => dispatch({ type: 'checkpoint' }) : undefined}
        nodesDraggable={edit}
        nodesConnectable={edit}
        elementsSelectable={!thumb}
        nodesFocusable={!thumb}
        edgesFocusable={!thumb}
        deleteKeyCode={edit ? ['Delete', 'Backspace'] : null}
        panOnDrag={!thumb}
        zoomOnScroll={!thumb}
        zoomOnPinch={!thumb}
        zoomOnDoubleClick={false}
        preventScrolling={!thumb}
        fitView
        minZoom={0.2}
        maxZoom={2}
        proOptions={{ hideAttribution: true }}
        ariaLabelConfig={ariaLabelConfig}
      >
        {thumb ? null : <Controls showInteractive={false} />}
      </ReactFlow>
    </div>
  );
}

export function FlowCanvas(props: FlowCanvasProps) {
  return (
    <ReactFlowProvider>
      <Inner {...props} />
    </ReactFlowProvider>
  );
}
