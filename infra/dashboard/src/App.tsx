import { Activity, ArrowLeft, BarChart3, Building2, CalendarDays, ChevronDown, ClipboardPen, Gauge, Network, Pencil, Plus, Trash2, UsersRound, X } from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { Background, BaseEdge, Controls, Handle, Position, ReactFlow, addEdge, useEdgesState, useInternalNode, useNodesState, type Edge, type EdgeProps, type Node, type NodeProps, type OnConnect } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type Simulation, type SimulationLinkDatum, type SimulationNodeDatum } from 'd3-force';
import { branchStatus, count, demandSeries, initialBranches, occupancyRate, type Branch, type Period } from './demo';

function Card({ title, subtitle, action, children, extra = '' }: {
  title: string; subtitle?: string; action?: ReactNode; children: ReactNode; extra?: string;
}) {
  return <section className={`panel ${extra}`}>
    <div className="panel-heading">
      <div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>
      {action}
    </div>
    {children}
  </section>;
}

function DemandChart({ period, setPeriod, share }: {
  period: Period; share: number; setPeriod: (period: Period) => void;
}) {
  const series = demandSeries(period).map(point => ({ ...point, expected: Math.round(point.expected * share), previous: Math.round(point.previous * share) }));
  const chartMax = Math.max(100, Math.ceil(2400 * share / 100) * 100);
  const [selection, select] = useState<string | null>(null);
  const selected = series.find(point => point.label === selection);
  return <Card title="Demanda de crédito" subtitle="Solicitudes estimadas por semana" action={
    <label className="select-shell period"><CalendarDays size={16} aria-hidden="true" /><select aria-label="Periodo de demanda" value={period} onChange={event => {
      select(null);
      setPeriod(event.target.value as Period);
    }}><option>8 semanas</option><option>4 semanas</option></select><ChevronDown size={14} aria-hidden="true" /></label>
  }>
    <div className="legend"><span><i className="legend-current" /> Estimada</span><span><i className="legend-previous" /> Referencia</span></div>
    <div className="chart" aria-label="Comparación de demanda semanal">
      <div className="chart-axis" aria-hidden="true">{[chartMax, chartMax * .75, chartMax * .5, chartMax * .25, 0].map(value => <span key={value}>{count(value)}</span>)}</div>
      <div className="chart-body">
        <div className="chart-guides" aria-hidden="true"><span /><span /><span /><span /><span /></div>
        <div className="chart-columns">
          {series.map(point => <button type="button" className={`chart-column ${selection === point.label ? 'column-active' : ''}`} key={point.label}
            aria-label={`${point.label}: ${count(point.expected)} estimadas y ${count(point.previous)} de referencia`} aria-pressed={selection === point.label}
            onClick={() => select(selection === point.label ? null : point.label)}>
            <span className="bar bar-previous" style={{ height: `${point.previous / chartMax * 100}%` }} />
            <span className="bar bar-current" style={{ height: `${point.expected / chartMax * 100}%` }} />
            <span className="chart-date" aria-hidden="true">{point.label}</span>
          </button>)}
        </div>
      </div>
    </div>
    <p className="chart-summary" aria-live="polite">{selected
      ? `${selected.label} · ${count(selected.expected)} estimadas · ${count(selected.previous)} de referencia`
      : 'Selecciona una semana para ver el detalle.'}</p>
  </Card>;
}

function BranchTable({ branches, edit }: { branches: Branch[]; edit?: (branch: Branch) => void }) {
  return <div className="table-scroll" tabIndex={0} role="region" aria-label="Tabla de sedes">
    <table><thead><tr><th>Sede</th><th>Ocupación</th><th>Estado</th>{edit && <th>Registro manual</th>}</tr></thead>
      <tbody>{branches.map(branch => {
        const rate = occupancyRate(branch);
        const status = branchStatus(branch);
        return <tr key={branch.id}>
          <td><div className="branch-id"><span className="branch-icon"><Building2 size={17} /></span><span><strong>{branch.name}</strong><small>{branch.district}</small></span></div></td>
          <td><div className="occupation"><strong>{count(rate)}%</strong><progress className={status.type} aria-label={`Capacidad ocupada en ${branch.name}`} value={Math.min(rate, 100)} max={100} /><small>{branch.occupancy} / {branch.capacity}</small></div></td>
          <td><span className={`status ${status.type}`}>{status.label}</span></td>
          {edit && <td><button type="button" className="text-btn" aria-label={`Actualizar aforo en ${branch.name}`} onClick={() => edit(branch)}>Actualizar</button></td>}
        </tr>;
      })}</tbody>
    </table>
  </div>;
}

function OccupancyDialog({ branch, save, close }: { branch: Branch; save: (occupancy: number) => void; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
  }, []);
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = Number(new FormData(event.currentTarget).get('occupancy'));
    dialog.current?.close();
    save(value);
  }
  return <dialog ref={dialog} onClose={close} className="occupancy-dialog" aria-labelledby="occupancy-title">
    <div className="modal-heading"><span className="feature-icon"><ClipboardPen size={21} /></span><button className="icon-btn" type="button" onClick={() => dialog.current?.close()} aria-label="Cerrar"><X size={22} /></button></div>
    <h2 id="occupancy-title">Actualizar aforo</h2>
    <p>{branch.name} admite hasta {branch.capacity} personas.</p>
    <form onSubmit={submit}>
      <label htmlFor="people">Personas en la sede</label>
      <input id="people" name="occupancy" type="number" defaultValue={branch.occupancy} min={0} max={100000} step={1} required autoFocus />
      <div className="modal-actions"><button className="secondary" type="button" onClick={() => dialog.current?.close()}>Cancelar</button><button className="primary" type="submit">Guardar aforo</button></div>
    </form>
  </dialog>;
}

type BranchNode = Node<{ branch: Branch }, 'branch'>;
type Body = SimulationNodeDatum & { id: string; anchor: BranchNode['position'] };
type Link = SimulationLinkDatum<Body>;
const nodeDiameter = 134;
const dragReach = nodeDiameter;

const positions = [{ x: 360, y: 235 }, { x: 100, y: 100 }, { x: 625, y: 83 },
  { x: 681, y: 345 }, { x: 397, y: 483 }, { x: 91, y: 390 },
  { x: -94, y: 236 }, { x: 363, y: -32 }, { x: 865, y: 205 }, { x: 628, y: 549 }];
const connections = [[0, 1], [0, 2], [0, 3], [0, 4], [0, 5], [1, 5], [2, 3], [3, 4],
  [1, 6], [5, 6], [1, 7], [2, 7], [2, 8], [3, 8], [3, 9], [4, 9]];

function BranchCircle({ data, isConnectable }: NodeProps<BranchNode>) {
  const { branch } = data;
  return <div className={`branch-circle ${branchStatus(branch).type}`}>
    <Handle type="target" position={Position.Left} isConnectable={isConnectable} aria-label="Entrada de conexión" />
    <Building2 size={21} aria-hidden="true" /><strong>{branch.name}</strong><span>{count(occupancyRate(branch))}% de aforo</span><span className="node-status">{branchStatus(branch).label}</span>
    <Handle type="source" position={Position.Right} isConnectable={isConnectable} aria-label="Salida de conexión" />
  </div>;
}

const nodeTypes = { branch: BranchCircle };

function RadialEdge({ id, source, target }: EdgeProps) {
  const from = useInternalNode(source);
  const to = useInternalNode(target);
  if (!from || !to) return null;
  const fromRadius = (from.measured?.width ?? nodeDiameter) / 2;
  const toRadius = (to.measured?.width ?? nodeDiameter) / 2;
  const x = from.internals.positionAbsolute.x + fromRadius;
  const y = from.internals.positionAbsolute.y + fromRadius;
  const dx = to.internals.positionAbsolute.x + toRadius - x;
  const dy = to.internals.positionAbsolute.y + toRadius - y;
  const distance = Math.hypot(dx, dy);
  if (distance <= fromRadius + toRadius) return null;
  const ux = dx / distance;
  const uy = dy / distance;
  return <BaseEdge id={id} path={`M ${x + ux * fromRadius} ${y + uy * fromRadius} L ${x + dx - ux * toRadius} ${y + dy - uy * toRadius}`} />;
}

const edgeTypes = { radial: RadialEdge };

function seed() {
  const branches = initialBranches;
  return {
    nodes: branches.map((branch, index): BranchNode => ({
      id: branch.id, type: 'branch', position: positions[index], data: { branch },
      ariaLabel: `Sede ${branch.name}`,
    })),
    edges: connections.filter(pair => pair.every(index => index < branches.length)).map(([source, target]): Edge => ({
      id: `${source}-${target}`, source: branches[source].id, target: branches[target].id, type: 'radial',
    })),
  };
}

function BranchDetails({ branch, back, update }: {
  branch: Branch; back: () => void; update: (branch: Branch) => void;
}) {
  const [period, setPeriod] = useState<Period>('8 semanas');
  const [editingOccupancy, setEditingOccupancy] = useState(false);
  const share = branch.capacity / initialBranches.reduce((total, item) => total + item.capacity, 0);
  const expected = demandSeries(period).reduce((total, point) => total + Math.round(point.expected * share), 0);
  return <><aside className="detail-sidebar" aria-label="Navegación"><p>Operación de red</p><button type="button" className="secondary" onClick={back}><ArrowLeft size={17} /> Volver al mapa</button></aside><main className="branch-details">
    <header className="detail-title"><p className="executive-label">Vista ejecutiva</p><h1 tabIndex={-1}>{branch.name}</h1><p>{branch.district} · Cifras ilustrativas</p></header>
    <div className="metrics">
      {[
        { icon: BarChart3, label: 'Solicitudes estimadas', value: count(expected), detail: period },
        { icon: Gauge, label: 'Ocupación', value: `${count(occupancyRate(branch))}%`, detail: branchStatus(branch).label },
        { icon: Building2, label: 'Personas en sede', value: `${branch.occupancy} / ${branch.capacity}`, detail: 'Dato de demostración' },
        { icon: UsersRound, label: 'Vacantes operativas', value: count(Math.max(0, branch.target - branch.staff)), detail: `${branch.staff} de ${branch.target} colaboradores` },
      ].map(({ icon: Icon, label, value, detail }) => <article className="metric" key={label}><span className="metric-icon"><Icon size={19} /></span><p>{label}</p><strong>{value}</strong><small>{detail}</small></article>)}
    </div>
    <div className="overview-grid">
      <DemandChart period={period} setPeriod={setPeriod} share={share} />
      <Card title="Aforo de la sede" subtitle="Registro manual de demostración"><BranchTable branches={[branch]} edit={() => setEditingOccupancy(true)} /></Card>
    </div>
    {editingOccupancy && <OccupancyDialog branch={branch} close={() => setEditingOccupancy(false)} save={occupancy => {
      update({ ...branch, occupancy });
      setEditingOccupancy(false);
    }} />}
  </main></>;
}

function NetworkMap({ entered }: { entered: boolean }) {
  const [nodes, setNodes, onNodesChange] = useNodesState<BranchNode>(seed().nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(seed().edges);
  const [editing, setEditing] = useState(false);
  const [current, setCurrent] = useState<string | null>(null);
  const [leaving, setLeaving] = useState(false);
  const detail = useRef<HTMLDivElement>(null);
  const previousNode = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (current && !editing) detail.current?.querySelector('h1')?.focus();
  }, [current, editing]);
  const [adding, setAdding] = useState(false);
  const selected = nodes.find(node => node.id === current);
  const physics = useRef<Simulation<Body, Link> | null>(null);
  const dragged = useRef<string | null>(null);
  useEffect(() => () => { physics.current?.stop(); }, []);

  function startDrag(node: BranchNode) {
    physics.current?.stop();
    dragged.current = node.id;
    const bodies: Body[] = nodes.map(item => ({
      id: item.id, x: item.position.x, y: item.position.y, anchor: item.position,
      fx: item.id === node.id ? node.position.x : null,
      fy: item.id === node.id ? node.position.y : null,
    }));
    const links: Link[] = edges.map(edge => ({ source: edge.source, target: edge.target }));
    physics.current = forceSimulation<Body>(bodies)
      .force('links', forceLink<Body, Link>(links).id(item => item.id).distance(245).strength(.30))
      .force('repulsion', forceManyBody().strength(-1250).distanceMax(425))
      .force('collision', forceCollide<Body>(nodeDiameter / 2 + 10).iterations(3))
      .force('horizontal', forceX<Body>(item => item.anchor.x).strength(.022))
      .force('vertical', forceY<Body>(item => item.anchor.y).strength(.022))
      .velocityDecay(.52).alpha(.55).alphaDecay(.085).alphaTarget(.32);
    const indexed = new Map(bodies.map(body => [body.id, body]));
    physics.current.on('tick', () => setNodes(items => items.map(item => {
      const body = indexed.get(item.id);
      if (item.id === dragged.current || body?.x === undefined || body.y === undefined) return item;
      return { ...item, position: { x: body.x, y: body.y } };
    })));
  }

  function drag(node: BranchNode, release = false) {
    const simulation = physics.current;
    const body = simulation?.nodes().find(item => item.id === node.id);
    if (!simulation || !body) return;
    const distance = Math.hypot(node.position.x - body.anchor.x, node.position.y - body.anchor.y);
    if (distance >= dragReach) {
      simulation.stop();
      physics.current = null;
      dragged.current = null;
      return;
    }
    body.x = node.position.x;
    body.y = node.position.y;
    body.fx = node.position.x;
    body.fy = node.position.y;
    if (release) {
      dragged.current = null;
      simulation.alpha(.22).alphaTarget(0).restart();
    }
  }
  useEffect(() => {
    if (!entered) {
      setCurrent(null);
      setEditing(false);
      setAdding(false);
    }
  }, [entered]);
  const update = (branch: Branch) => setNodes(items => items.map(node => node.id === branch.id
    ? { ...node, ariaLabel: `Sede ${branch.name}`, data: { branch } } : node));
  const connect: OnConnect = connection => {
    if (connection.source === connection.target) return;
    setEdges(items => items.some(edge => (edge.source === connection.source && edge.target === connection.target)
      || (edge.target === connection.source && edge.source === connection.target))
      ? items : addEdge({ ...connection, type: 'radial' }, items));
  };

  function saveName(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = String(new FormData(event.currentTarget).get('name')).trim();
    if (!name) return;
    if (selected && !adding) {
      update({ ...selected.data.branch, name });
      return;
    }
    const id = crypto.randomUUID();
    const anchor = nodes[0]?.position ?? { x: 360, y: 235 };
    setNodes(items => [...items, { id, type: 'branch', position: { x: anchor.x + 140, y: anchor.y + 125 },
      data: { branch: { id, name, district: 'Sin distrito', occupancy: 0, capacity: 80, staff: 0, target: 8 } },
      ariaLabel: `Sede ${name}`,
    }]);
    setCurrent(id);
    setAdding(false);
  }

  function remove() {
    setNodes(items => items.filter(node => node.id !== current));
    setEdges(items => items.filter(edge => edge.source !== current && edge.target !== current));
    setCurrent(null);
  }

  return <>
    <div className="graph-stage" inert={Boolean(selected && !editing)}>
      <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes} fitView
        fitViewOptions={{ padding: .23, maxZoom: 1.24 }} minZoom={.25} maxZoom={2.25}
        nodesDraggable={entered} nodeDragThreshold={5} nodesConnectable={entered && editing} elementsSelectable={entered}
        onNodeDragStart={(_, node) => startDrag(node)} onNodeDrag={(_, node) => drag(node)} onNodeDragStop={(_, node) => drag(node, true)}
        deleteKeyCode={null} elevateEdgesOnSelect={false} onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} onConnect={connect}
        onNodeClick={(event, node) => {
          previousNode.current = event.currentTarget instanceof HTMLElement ? event.currentTarget : null;
          setLeaving(false);
          setAdding(false);
          setCurrent(node.id);
        }}
        onEdgeClick={(_, edge) => {
          if (editing) setEdges(items => items.map(item => ({ ...item, selected: item.id === edge.id })));
        }}
        onPaneClick={() => { setCurrent(null); setAdding(false); }} nodesFocusable={entered} edgesFocusable={entered && editing}
        proOptions={{ hideAttribution: true }}>
        <Background gap={26} size={1.3} color="#CBD5E1" bgColor="#fff" />
        {entered && <Controls showInteractive={false} />}
      </ReactFlow>
    </div>
    {entered && <div className="graph-caption"><h1>Red de sedes</h1><p>{nodes.length} sedes · {edges.length} conexiones · Datos sintéticos</p></div>}
    {entered && <div className="graph-tools">
      <button type="button" className={editing ? 'primary' : 'secondary'} aria-pressed={editing} onClick={() => {
        setEditing(mode => !mode);
        setAdding(false);
        setCurrent(null);
      }}><Pencil size={16} /> {editing ? 'Terminar edición' : 'Editar grafo'}</button>
      {editing && <>
        <button type="button" className="secondary" onClick={() => { setAdding(true); setCurrent(null); }}><Plus size={16} /> Agregar sede</button>
        <button type="button" className="secondary" disabled={!edges.some(edge => edge.selected)} onClick={() => setEdges(items => items.filter(edge => !edge.selected))}><Trash2 size={16} /> Quitar conexión</button>
      </>}
    </div>}
    {entered && editing && <aside className="graph-editor">
      <strong>Editar red</strong><p>Arrastra las sedes. Une sus conectores para crear una relación o selecciona una línea para quitarla.</p>
      {(selected || adding) && <form key={selected?.id ?? 'new'} onSubmit={saveName}>
        <label htmlFor="branch-name">Nombre de la sede</label>
        <input id="branch-name" name="name" defaultValue={selected?.data.branch.name ?? ''} maxLength={40} required />
        <div className="editor-actions"><button type="submit" className="primary">{adding ? 'Agregar' : 'Guardar'}</button>
          {selected && <button type="button" className="secondary" onClick={remove}>Quitar sede</button>}</div>
      </form>}
    </aside>}
    {entered && selected && !editing && <div ref={detail} className={`detail-screen ${leaving ? 'detail-leaving' : 'detail-entering'}`}
      onAnimationEnd={event => {
        if (!leaving || event.target !== event.currentTarget) return;
        setCurrent(null);
        setLeaving(false);
        requestAnimationFrame(() => previousNode.current?.focus());
      }}
      onKeyDown={event => {
        if (event.key === 'Escape' && !(event.target instanceof Element && event.target.closest('dialog'))) setLeaving(true);
      }}>
      <BranchDetails key={selected.id} branch={selected.data.branch} update={update} back={() => setLeaving(true)} />
    </div>}
  </>;
}

export function App() {
  const [phase, setPhase] = useState<'welcome' | 'loading' | 'graph'>('welcome');
  const entered = phase === 'graph';
  useEffect(() => {
    if (phase !== 'loading') return;
    const timer = window.setTimeout(() => setPhase('graph'), 750);
    return () => window.clearTimeout(timer);
  }, [phase]);
  return <div className="graph-app" onKeyDown={event => {
    if (event.key === 'Enter' && event.target instanceof HTMLElement && event.target.classList.contains('react-flow__node')) {
      event.target.click();
    }
  }}>
    {entered && <NetworkMap entered={entered} />}
    <header className="graph-header">
      <div className="graph-brand"><span><Activity size={23} /></span><div><strong>BLB</strong><small>Branch Load Balancer</small></div></div>
      {entered ? <div className="graph-session"><span className="bank-name">Banco Ande</span><button type="button" className="secondary" onClick={() => setPhase('welcome')}>Salir</button></div>
        : phase === 'welcome' && <button type="button" className="primary graph-enter" onClick={() => setPhase('loading')}>Entrar</button>}
    </header>
    {phase === 'welcome' && <main className="graph-welcome"><div><Network size={20} /> Operaciones comerciales</div><h1>Red de sedes</h1><p>Mapa de demostración</p></main>}
    {phase === 'loading' && <main className="graph-loading" role="status"><span className="graph-spinner" aria-hidden="true" /><span>Cargando la red de sedes</span></main>}
  </div>;
}
