import { Activity, BarChart3, Bell, Building2, ChevronDown, Network, RefreshCw, UsersRound } from 'lucide-react';
import { useCallback, useEffect, useRef, useState, type CSSProperties, type FormEvent, type ReactNode } from 'react';
import { Background, BaseEdge, Controls, Handle, Position, ReactFlow, useInternalNode, useNodesState, type Edge, type EdgeProps, type Node, type NodeProps } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type Simulation, type SimulationLinkDatum, type SimulationNodeDatum } from 'd3-force';
import { ApiError, errorMessage, loadNetwork, login, type NetworkData } from './api';
import type { Access } from './Operations';
import { BranchDetails, NetworkSummary, count, hasSimulatedSignals, isSynthetic, type BranchView } from './NetworkViews';
import { branchSignals, signalLabels } from './branchSignals';

type BranchNode = Node<{ branch: BranchView; signals: ReturnType<typeof branchSignals> }, 'branch'>;
type Body = SimulationNodeDatum & { id: string; anchor: BranchNode['position'] };
type Link = SimulationLinkDatum<Body>;
const nodeDiameter = 134;
const missingUtilizationLabel = 'Sin dato de utilización';
const positions = [{ x: 360, y: 235 }, { x: 100, y: 100 }, { x: 625, y: 83 },
  { x: 681, y: 345 }, { x: 397, y: 483 }, { x: 91, y: 390 },
  { x: -94, y: 236 }, { x: 363, y: -32 }, { x: 865, y: 205 }, { x: 628, y: 549 }];

function BranchCircle({ data: { branch, signals: { load, alert, projection } } }: NodeProps<BranchNode>) {
  return <div className={`branch-circle${load ? ' has-utilization' : ''}${alert ? ' signal-attention' : ''}`}
    style={load ? { '--utilization': `${load.fillPercent}%` } as CSSProperties : undefined}>
    <Handle type="target" position={Position.Left} isConnectable={false} />
    <Building2 size={21} aria-hidden="true" /><strong>{branch.name}</strong>
    <span>{load?.label ?? missingUtilizationLabel}</span>
    {alert && <span className="node-status">{signalLabels.attention}</span>}
    {projection && <span className="node-projection">{projection.label}</span>}
    {hasSimulatedSignals(branch) && <span>Datos simulados</span>}
    {branch.credit && <span title={`Proyección histórica ${branch.credit.prediction_month}`}>{count(branch.credit.total_estimado)} créditos est.</span>}
    <Handle type="source" position={Position.Right} isConnectable={false} />
  </div>;
}

function RadialEdge({ id, source, target, style }: EdgeProps) {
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
  return <BaseEdge id={id} style={style} path={`M ${x + ux * fromRadius} ${y + uy * fromRadius} L ${x + dx - ux * toRadius} ${y + dy - uy * toRadius}`} />;
}

const nodeTypes = { branch: BranchCircle };
const edgeTypes = { radial: RadialEdge };

function buildMap(data: NetworkData) {
  const graphData = new Map(data.graph.nodes.map(node => [node.id, node.data]));
  const branches = data.branches.map((branch): BranchView => ({ ...branch,
    reading: data.statuses.get(branch.id)?.status ?? null, statusFailed: data.statuses.get(branch.id)?.failed ?? false,
    credit: graphData.get(branch.id)?.credit_prediction, operation: graphData.get(branch.id),
  }));
  const byId = new Map(branches.map(branch => [branch.id, branch]));
  const apiLayout = data.graph.nodes.some(node => node.position.x !== 0 || node.position.y !== 0);
  const columns = Math.ceil(Math.sqrt(data.graph.nodes.length));
  const nodes = data.graph.nodes.map((node, index): BranchNode => {
    const branch = byId.get(node.id) ?? { id: node.id, code: node.data.code, name: node.data.label, address: null,
      capacity: node.data.capacity, source: isSynthetic(node.data.source) || node.data.occupancy_synthetic ? 'simulated' : 'real',
      reading: null, statusFailed: false, credit: node.data.credit_prediction, operation: node.data };
    const position = apiLayout ? node.position : data.graph.nodes.length <= positions.length ? positions[index]
      : { x: index % columns * 205, y: Math.floor(index / columns) * 195 };
    const signals = branchSignals(branch);
    return { id: node.id, type: 'branch', position, data: { branch, signals },
      ariaLabel: `${branch.name}: ${[
        signals.load?.label ?? missingUtilizationLabel,
        signals.alert && signalLabels.attention,
        signals.projection?.label,
        hasSimulatedSignals(branch) && 'incluye datos simulados',
      ].filter(Boolean).join(', ')}. Ver detalle`,
    };
  });
  const nodeIds = new Set(nodes.map(node => node.id));
  const links = data.graph.edges.filter(edge => nodeIds.has(edge.source) && nodeIds.has(edge.target));
  const edges = links.map((edge): Edge => {
    const proposed = edge.type === 'recommendation';
    const simulated = edge.data.simulated || edge.data.synthetic;
    return { id: edge.id, source: edge.source, target: edge.target, type: 'radial',
      ariaLabel: proposed ? 'Propuesta simulada, no ejecutada' : `Posible apoyo${simulated ? ' simulado' : ''}`,
      style: proposed ? { stroke: '#7C3AED', strokeDasharray: '7 5' } : simulated ? { strokeDasharray: '2 4' } : undefined,
    };
  });
  return { branches, nodes, edges, proposals: links.filter(edge => edge.type === 'recommendation').length,
    syntheticLinks: links.some(edge => edge.data.simulated || edge.data.synthetic) };
}

function GraphAlerts({ nodes, inactive, openBranch }: {
  nodes: BranchNode[]; inactive: boolean; openBranch: (branch: BranchView, trigger: HTMLElement) => void;
}) {
  const entries = nodes.map(node => node.data);
  const alerts = entries.flatMap(({ branch, signals }) => signals.alert ? [{ branch, ...signals.alert }] : []);
  const projections = entries.flatMap(({ branch, signals }) => signals.projection ? [{ branch, ...signals.projection }] : []);
  return <details className="graph-alerts" inert={inactive}>
    <summary><Bell size={17} aria-hidden="true" /> Alertas ({alerts.length}) · Proyecciones ({projections.length})</summary>
    <div className="graph-alerts-body">
      <h2>Alertas operativas</h2>
      {!alerts.length ? <p>No se detectan alertas en los datos recibidos.</p> : <ul>
        {alerts.map(({ branch, reasons, action }) => <li className="signal-attention" key={branch.id}>
          <button type="button" className="text-btn" aria-label={`Ver detalle de ${branch.name}: ${signalLabels.attention}`}
            onClick={event => openBranch(branch, event.currentTarget)}>{branch.name}</button>
          {hasSimulatedSignals(branch) && <small>Incluye datos simulados</small>}
          <p>{reasons.join(' ')}</p><p><strong>Qué hacer:</strong> {action}</p>
        </li>)}
      </ul>}
      {projections.length > 0 && <><h2>Proyecciones históricas</h2><ul>
        {projections.map(({ branch, label, reason, action }) => <li className="signal-projection" key={branch.id}>
          <button type="button" className="text-btn" aria-label={`Ver detalle de ${branch.name}: ${label}`}
            onClick={event => openBranch(branch, event.currentTarget)}>{branch.name}</button>
          <p>{reason}</p><p><strong>Qué hacer:</strong> {action}</p>
        </li>)}
      </ul></>}
    </div>
  </details>;
}

function NetworkMap({ data, reload, access }: { data: NetworkData; reload: () => void; access: Access }) {
  const [map] = useState(() => buildMap(data));
  const [nodes, setNodes, onNodesChange] = useNodesState(map.nodes);
  const [summary, showSummary] = useState(false);
  const [selected, selectBranch] = useState<BranchView | null>(null);
  const [leaving, setLeaving] = useState(false);
  const detail = useRef<HTMLDivElement>(null);
  const previousNode = useRef<HTMLElement | null>(null);
  const summaryButton = useRef<HTMLButtonElement>(null);
  const physics = useRef<Simulation<Body, Link> | null>(null);
  const dragged = useRef<string | null>(null);
  const failed = map.branches.filter(branch => branch.statusFailed).length;
  const simulated = isSynthetic(data.graph.source) || map.nodes.some(node => hasSimulatedSignals(node.data.branch)) || map.syntheticLinks;
  const open = summary || selected !== null;
  useEffect(() => () => { physics.current?.stop(); }, []);
  useEffect(() => { if (open) detail.current?.querySelector('h1')?.focus(); }, [open, selected]);

  function startDrag(node: BranchNode) {
    physics.current?.stop();
    dragged.current = node.id;
    const bodies: Body[] = nodes.map(item => ({
      id: item.id, x: item.position.x, y: item.position.y, anchor: item.position,
      fx: item.id === node.id ? node.position.x : null,
      fy: item.id === node.id ? node.position.y : null,
    }));
    const links: Link[] = map.edges.map(edge => ({ source: edge.source, target: edge.target }));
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
    if (Math.hypot(node.position.x - body.anchor.x, node.position.y - body.anchor.y) >= nodeDiameter) {
      simulation.stop();
      physics.current = null;
      dragged.current = null;
      return;
    }
    body.x = body.fx = node.position.x;
    body.y = body.fy = node.position.y;
    if (release) {
      dragged.current = null;
      simulation.alpha(.22).alphaTarget(0).restart();
    }
  }

  function openBranch(branch: BranchView, trigger: HTMLElement | null) {
    previousNode.current = trigger;
    setLeaving(false);
    selectBranch(branch);
  }

  return <>
    <div className="graph-stage" inert={open}>
      <ReactFlow nodes={nodes} edges={map.edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes} fitView
        fitViewOptions={{ padding: .23, maxZoom: 1.24 }} minZoom={.25} maxZoom={2.25}
        nodeDragThreshold={5} nodesConnectable={false} deleteKeyCode={null} elevateEdgesOnSelect={false}
        onNodeDragStart={(_, node) => startDrag(node)} onNodeDrag={(_, node) => drag(node)} onNodeDragStop={(_, node) => drag(node, true)}
        onNodesChange={onNodesChange}
        onNodeClick={(event, node) => openBranch(node.data.branch, event.currentTarget instanceof HTMLElement ? event.currentTarget : null)}
        proOptions={{ hideAttribution: true }}>
        <Background gap={26} size={1.3} color="#CBD5E1" bgColor="#fff" /><Controls showInteractive={false} />
      </ReactFlow>
    </div>
    <div className="graph-caption" inert={open}><h1>Red de sedes</h1>
      <p>{nodes.length} sedes en el mapa · {map.edges.length - map.proposals} conexiones de posible apoyo</p>
      {simulated && <p>Incluye datos simulados{map.syntheticLinks && ' · Apoyo simulado: línea punteada'}</p>}
      {data.summary.credit_opportunity?.available && <p>Crédito: proyección histórica {data.summary.credit_opportunity.prediction_month} · asignación simulada</p>}
      {map.proposals > 0 && <p>{map.proposals} propuestas simuladas, no ejecutadas (líneas moradas)</p>}
      {!nodes.length && <p>No hay sedes en el mapa. Consulta el directorio en Resumen.</p>}
      {failed > 0 && <p role="status">No se pudo consultar el estado de {failed} {failed === 1 ? 'sede' : 'sedes'}.</p>}
      <div className="graph-signal-legend" role="group" aria-label="Leyenda de utilización y alertas">
        <div className="graph-utilization-scale">
          <strong>Utilización operativa</strong>
          <span>0%</span><i aria-hidden="true" /><span>100%</span>
        </div>
        <p>Verde más intenso = mayor utilización, no mayor riesgo. Si falta la tasa de la API, se muestra la ocupación física respecto al aforo.</p>
        <ul role="list">
          <li className="signal-attention"><i aria-hidden="true" />Borde rojo: alerta actual</li>
          <li className="signal-missing"><i aria-hidden="true" />Gris: {missingUtilizationLabel.toLowerCase()}</li>
          <li className="signal-projection"><i aria-hidden="true" />Ámbar: proyección histórica</li>
        </ul>
      </div>
    </div>
    <GraphAlerts nodes={map.nodes} inactive={open} openBranch={openBranch} />
    <div className="graph-tools" inert={open}>
      <button type="button" className="secondary" onClick={reload}><RefreshCw size={16} /> Actualizar</button>
      <button type="button" ref={summaryButton} className="primary" onClick={() => showSummary(true)}><BarChart3 size={16} /> Resumen</button>
    </div>
    {open && <div key={selected?.id ?? 'summary'} ref={detail} className={`detail-screen ${leaving ? 'detail-leaving' : 'detail-entering'}`}
      onAnimationEnd={event => {
        if (!leaving || event.target !== event.currentTarget) return;
        if (selected) selectBranch(null);
        else showSummary(false);
        setLeaving(false);
        if (!(summary && selected)) requestAnimationFrame(() => (selected ? previousNode.current : summaryButton.current)?.focus());
      }} onKeyDown={event => { if (event.key === 'Escape') setLeaving(true); }}>
      {selected ? <BranchDetails branch={selected} fromSummary={summary} back={() => setLeaving(true)} access={access} />
        : <NetworkSummary summary={data.summary} branches={map.branches} back={() => setLeaving(true)} open={openBranch} access={access} reload={reload} />}
    </div>}
  </>;
}

type Session = Awaited<ReturnType<typeof login>>;
const expiredMessage = 'Tu sesión venció. Vuelve a iniciar sesión.';

function Welcome({ children }: { children: ReactNode }) {
  return <main className="welcome-page">
    <section className="graph-welcome" aria-labelledby="welcome-title">
      <div className="welcome-copy">
        <span className="welcome-eyebrow"><Network size={17} aria-hidden="true" /> Operaciones comerciales</span>
        <h1 id="welcome-title">Red de sedes</h1>
        <p>Consulta la utilización operativa de cada sede y sus alertas actuales. Explora por separado la proyección histórica de demanda de crédito para planificar recursos.</p>
        {children}
        <a className="welcome-link" href="#quienes-somos">Quiénes somos <ChevronDown size={17} aria-hidden="true" /></a>
      </div>
    </section>
    <section className="welcome-about" id="quienes-somos" aria-labelledby="about-title">
      <div>
        <h2 id="about-title">Quiénes somos</h2>
        <p>Somos DeepThinkers, el equipo detrás de Branch Load Balancer. Creamos BLB para ayudar a los gerentes comerciales a anticipar la demanda de crédito y planificar el personal por sede.</p>
      </div>
      <div className="welcome-about-detail">
        <span><BarChart3 size={20} aria-hidden="true" /> Pronóstico de demanda</span>
        <span><UsersRound size={20} aria-hidden="true" /> Planificación de personal</span>
      </div>
    </section>
  </main>;
}

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [pending, setPending] = useState(false);
  const [loginError, setLoginError] = useState('');
  const [loadError, setLoadError] = useState('');
  const [data, setData] = useState<NetworkData | null>(null);
  const [attempt, setAttempt] = useState(0);
  const loginRequest = useRef<AbortController | null>(null);
  useEffect(() => () => { loginRequest.current?.abort(); }, []);

  const endSession = useCallback((message = '') => {
    setSession(null);
    setData(null);
    setLoadError('');
    setLoginError(message);
  }, []);
  const expire = useCallback(() => endSession(expiredMessage), [endSession]);

  useEffect(() => {
    if (!session) return;
    const timer = window.setTimeout(expire, Math.max(0, session.expiresAt - Date.now()));
    return () => window.clearTimeout(timer);
  }, [session, expire]);

  useEffect(() => {
    if (!session) return;
    const controller = new AbortController();
    void loadNetwork(session.token, controller.signal).then(result => {
      if (!controller.signal.aborted) setData(result);
    }).catch(error => {
      if (controller.signal.aborted) return;
      controller.abort();
      if (error instanceof ApiError && error.status === 401) expire();
      else setLoadError(errorMessage(error));
    });
    return () => controller.abort();
  }, [session, attempt, expire]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loginRequest.current) return;
    const form = event.currentTarget;
    const credentials = new FormData(form);
    const password = form.elements.namedItem('password');
    if (password instanceof HTMLInputElement) password.value = '';
    const controller = new AbortController();
    loginRequest.current = controller;
    setPending(true);
    setLoginError('');
    try {
      const nextSession = await login(String(credentials.get('email')).trim(), String(credentials.get('password')), controller.signal);
      if (!controller.signal.aborted) setSession(nextSession);
    } catch (error) {
      if (!controller.signal.aborted) setLoginError(error instanceof ApiError && error.status === 401
        ? 'Correo o contraseña incorrectos.' : errorMessage(error));
    } finally {
      if (loginRequest.current === controller) loginRequest.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  function reload() {
    setData(null);
    setLoadError('');
    setAttempt(value => value + 1);
  }

  return <div className="graph-app" onKeyDown={event => {
    if (event.key === 'Enter' && event.target instanceof HTMLElement && event.target.classList.contains('react-flow__node')) event.target.click();
  }}>
    {session && data && <NetworkMap data={data} reload={reload} access={{ token: session.token, expire }} />}
    <header className="graph-header">
      <div className="graph-brand"><span><Activity size={23} /></span><div><strong>BLB</strong><small>Branch Load Balancer</small></div></div>
      {session && <div className="graph-session"><button type="button" className="secondary" onClick={() => endSession()}>Cerrar sesión</button></div>}
    </header>
    {!session && <Welcome>
      <form className="login-form" onSubmit={submit} aria-busy={pending}>
        <label htmlFor="email">Correo</label><input id="email" name="email" type="email" autoComplete="username" required />
        <label htmlFor="password">Contraseña</label><input id="password" name="password" type="password" autoComplete="current-password" required />
        <button type="submit" className="primary graph-enter" disabled={pending}>{pending ? 'Entrando…' : 'Entrar'}</button>
      </form>
      {pending && <p role="status">Verificando credenciales…</p>}
      {loginError && <p className="request-error" role="alert">{loginError}</p>}
    </Welcome>}
    {session && !data && (loadError ? <main className="graph-loading graph-load-error"><p className="request-error" role="alert">{loadError}</p>
      <button type="button" className="primary" onClick={reload}>Reintentar</button></main>
      : <main className="graph-loading" role="status"><span className="graph-spinner" aria-hidden="true" /><span>Cargando la red de sedes…</span></main>)}
  </div>;
}
