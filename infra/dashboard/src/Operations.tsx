import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { ApiError, errorMessage, request, type Branch, type OccupancyPoint, type Opportunity, type PredictionStatus, type Profile, type QueuePoint, type Recommendation, type Scenario, type Series } from './api';

export type Access = { token: string; expire: () => void };
const fmt = new Intl.NumberFormat('es-PE', { maximumFractionDigits: 2 });
const number = (n?: number | null) => n == null ? '—' : fmt.format(n);
const pct = (n?: number | null) => n == null ? '—' : `${number(n * 100)}%`;
const when = (value?: string) => value ? new Date(value).toLocaleString('es-PE') : '—';
const descriptions: Record<string, string> = {
  available: 'Disponible', stale: 'Última copia válida (desactualizada)', unavailable: 'No disponible',
  operational_inputs_unavailable: 'Faltan datos operativos', branch_unmapped: 'Sin mapeo de sede',
  no_branches_with_operational_inputs: 'Ninguna sede tiene datos operativos suficientes',
  published_snapshot_unavailable: 'No hay una publicación validada', scenario_exceeds_simulation_limits: 'La carga supera el límite de simulación',
};
const describe = (value?: string) => value ? descriptions[value] ?? value : '—';

function useQuery<T>(path: string, { token, expire }: Access, version = 0) {
  const [attempt, retry] = useState(0);
  const [result, setResult] = useState<{ data?: T; error?: string }>({});
  useEffect(() => {
    const controller = new AbortController();
    setResult({});
    void request<T>(path, controller.signal, token).then(data => {
      if (!controller.signal.aborted) setResult({ data });
    }).catch(error => {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) expire();
      else setResult({ error: errorMessage(error) });
    });
    return () => controller.abort();
  }, [path, token, expire, version, attempt]);
  return { ...result, retry: () => retry(n => n + 1) };
}

function useAction<T>(path: string, { token, expire }: Access) {
  const [result, setResult] = useState<{ data?: T; error?: string; pending?: boolean }>({});
  const [controller] = useState(() => new AbortController());
  useEffect(() => () => controller.abort(), [controller]);
  async function run(body: object) {
    if (result.pending) return undefined;
    setResult({ pending: true });
    try {
      const data = await request<T>(path, controller.signal, token, body);
      if (!controller.signal.aborted) { setResult({ data }); return data; }
    } catch (error) {
      if (!controller.signal.aborted) {
        if (error instanceof ApiError && error.status === 401) expire();
        else setResult({ error: errorMessage(error) });
      }
    }
    return undefined;
  }
  return { ...result, run };
}

function Result<T>({ query, children }: { query: { data?: T; error?: string; retry: () => void }; children: (data: T) => ReactNode }) {
  if (query.error) return <p role="alert">{query.error} <button className="secondary" onClick={query.retry}>Reintentar</button></p>;
  return query.data === undefined ? <p role="status">Cargando desde la API…</p> : children(query.data);
}

function Table({ columns, rows }: { columns: string[]; rows: ReactNode[][] }) {
  return rows.length ? <div className="table-scroll" tabIndex={0}><table><thead><tr>{columns.map(col => <th key={col} scope="col">{col}</th>)}</tr></thead>
    <tbody>{rows.map((row, index) => <tr key={index}>{row.map((cell, i) => <td key={i}>{cell}</td>)}</tr>)}</tbody></table></div>
    : <p>No hay registros para mostrar.</p>;
}

function historyValue(value?: number | null) {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null;
}

const historyCell = (value?: number | null) => historyValue(value) === null ? 'Sin dato' : number(value);

function HistoryBars<T extends { time: string }>({ label, unit, points, read }: {
  label: string; unit: string; points: T[]; read: (point: T) => number | null | undefined;
}) {
  const values = points.map(point => historyValue(read(point)));
  const measured = values.filter(value => value !== null);
  const missing = values.length - measured.length;
  const max = Math.max(0, ...measured);
  return <figure style={{ margin: '16px 0' }}>
    <figcaption><strong>{label} ({unit})</strong></figcaption>
    {measured.length === 0 ? <p>No hay valores para esta métrica en los registros devueltos.</p> : <>
      <p>{max === 0 ? 'Todos los valores disponibles son cero.' : `Escala: 0 a ${number(max)} ${unit}.`}{missing > 0 && ` ${missing} de ${values.length} registros sin dato (espacios sin barra).`}</p>
      <svg role="img" aria-label={`${label} en ${unit}: ${measured.length} valores disponibles, ${missing} sin dato. Fechas y valores en la tabla.`}
        width="100%" height="100" viewBox={`0 0 ${values.length * 10} 100`} preserveAspectRatio="none" style={{ display: 'block' }}>
        <path d={`M0 97 H${values.length * 10}`} stroke="currentColor" vectorEffect="non-scaling-stroke" />
        {values.map((value, index) => value === null ? null : value === 0
          ? <rect key={index} x={index * 10 + 2} y={94} width={6} height={2} fill="var(--blue)"><title>{when(points[index].time)}: 0 {unit}</title></rect>
          : <rect key={index} x={index * 10 + 2} y={97 - 92 * (value / max)} width={6} height={92 * (value / max)} fill="var(--blue)">
            <title>{when(points[index].time)}: {number(value)} {unit}</title>
          </rect>)}
      </svg>
    </>}
  </figure>;
}

function HistoryCoverage({ source, points, cadence }: { source?: string; points: { time: string }[]; cadence: string }) {
  const origin = source?.startsWith('MOCK') ? `${source} (simulada, no observada)` : source === 'mixed' ? 'Mixta (incluye datos simulados)' : source ?? 'No informada';
  return <>
    <p>Fuente: {origin} · {points.length} {cadence}.</p>
    <p>{points.length === 1 ? 'Fecha del único registro:' : 'Fechas de los registros devueltos:'} {when(points[0].time)}{points.length > 1 && ` a ${when(points[points.length - 1].time)}`}.</p>
    <p>Las barras siguen el orden de los registros, no la distancia entre fechas. Una marca en la base representa un cero informado.</p>
  </>;
}

function BranchHistorySeries({ query, byMinute, access }: { query: string; byMinute: boolean; access: Access }) {
  const occupancy = useQuery<Series<OccupancyPoint>>(`/analytics/occupancy?${query}&granularity=${byMinute ? 'minute' : 'hour'}`, access);
  const queues = useQuery<Series<QueuePoint>>(`/analytics/queues?${query}&limit=60`, access);
  return <>
    <h3>Ocupación estimada (Kalman)</h3>
    <Result query={occupancy}>{data => {
      const points = data.series ?? [];
      if (!data.available || !points.length) return <p>No hay estimaciones de ocupación para esta sede y periodo.</p>;
      return <>
        <HistoryCoverage source={data.source} points={points} cadence={`promedios por ${byMinute ? 'minuto' : 'hora'}`} />
        <HistoryBars label="Ocupación física estimada" unit="personas" points={points} read={p => p.state?.physical} />
        <details><summary>Ver tabla de ocupación estimada</summary>
          <Table columns={['Inicio del intervalo', 'Ocupación (personas)', 'En espera (personas)', 'En servicio (personas)', 'Estado del sensor']}
            rows={points.slice().reverse().map(p => [when(p.time), historyCell(p.state?.physical), historyCell(p.state?.waiting), historyCell(p.state?.serving), p.warmup ? 'Inicializando' : p.health ? describe(p.health) : 'Sin dato'])} />
        </details>
      </>;
    }}</Result>
    <h3>Colas y espera (hasta 60 registros más recientes del periodo)</h3>
    <Result query={queues}>{data => {
      const points = data.series ?? [];
      if (!data.available || !points.length) return <p>No hay registros de colas para esta sede y periodo.</p>;
      return <>
        <HistoryCoverage source={data.source} points={points} cadence="registros de telemetría" />
        <HistoryBars label="Tickets pendientes" unit="tickets" points={points} read={p => p.payload?.waiting_tickets} />
        <HistoryBars label="Espera media" unit="segundos" points={points} read={p => p.payload?.average_wait_seconds} />
        <details><summary>Ver tabla de colas y espera</summary>
          <Table columns={['Fecha', 'Tickets pendientes', 'Tickets en servicio', 'Espera media (s)', 'Ventanillas activas']}
            rows={points.slice().reverse().map(p => [when(p.time), historyCell(p.payload?.waiting_tickets), historyCell(p.payload?.active_services), historyCell(p.payload?.average_wait_seconds), historyCell(p.payload?.active_desks)])} />
        </details>
      </>;
    }}</Result>
  </>;
}

export function BranchHistory({ branchId, access }: { branchId: string; access: Access }) {
  const [{ hours, end }, setPeriod] = useState(() => ({ hours: 1, end: Date.now() }));
  const from = new Date(end - hours * 3600000).toISOString();
  const to = new Date(end).toISOString();
  const query = new URLSearchParams({ branch_id: branchId, from, to }).toString();
  const refresh = (windowHours: number) => setPeriod({ hours: windowHours, end: Date.now() });
  return <section className="panel operations-panel">
    <h2>Historial operativo</h2>
    <label>Periodo <select value={hours} onChange={e => refresh(Number(e.target.value))}><option value="1">1 hora</option><option value="6">6 horas</option><option value="24">24 horas</option></select></label>{' '}
    <button className="secondary" onClick={() => refresh(hours)}>Actualizar historial</button>
    <p>Periodo consultado (hora local): {when(from)} a {when(to)}.</p>
    <BranchHistorySeries key={query} query={query} byMinute={hours === 1} access={access} />
  </section>;
}

export function Operations({ access, branches, onRefresh, onBranch }: { access: Access; branches: Branch[]; onRefresh: () => void; onBranch: (id: string, trigger: HTMLElement) => void }) {
  const [tab, setTab] = useState<'credit' | 'simulation' | 'recommendations'>('credit');
  const names = new Map(branches.map(branch => [branch.id, branch.name]));
  return <section aria-label="Herramientas operativas" className="panel operations-panel">
    <h2>Herramientas operativas</h2>
    <nav aria-label="Herramientas" className="operations-tabs">
      <button className={tab === 'credit' ? 'primary' : 'secondary'} aria-pressed={tab === 'credit'} onClick={() => setTab('credit')}>Oportunidad por sede</button>
      <button className={tab === 'simulation' ? 'primary' : 'secondary'} aria-pressed={tab === 'simulation'} onClick={() => setTab('simulation')}>Simular recursos</button>
      <button className={tab === 'recommendations' ? 'primary' : 'secondary'} aria-pressed={tab === 'recommendations'} onClick={() => setTab('recommendations')}>Recomendaciones</button>
    </nav>
    {tab === 'credit' && <Credit access={access} names={names} onRefresh={onRefresh} onBranch={onBranch} />}
    {tab === 'simulation' && <Simulation access={access} names={names} />}
    {tab === 'recommendations' && <Recommendations access={access} names={names} />}
  </section>;
}

function Credit({ access, names, onRefresh, onBranch }: { access: Access; names: Map<string, string>; onRefresh: () => void; onBranch: (id: string, trigger: HTMLElement) => void }) {
  const [version, setVersion] = useState(0);
  const profile = useQuery<Profile>('/auth/me', access);
  const status = useQuery<PredictionStatus>('/predictions/status', access, version);
  const opportunity = useQuery<Opportunity>('/analytics/opportunity', access, version);
  const refresh = useAction<PredictionStatus>('/predictions/refresh', access);
  return <>
    <Result query={status}>{data => <p>Sincronización: <strong>{describe(data.status)}</strong> · Validación: {data.verification ?? '—'} · Último éxito: {when(data.last_success_at)} {data.reason && `· ${data.reason}`}</p>}</Result>
    <div className="operations-tabs">
      <button className="secondary" onClick={() => setVersion(n => n + 1)}>Consultar de nuevo</button>
      {profile.data?.role === 'ADMIN' && <button className="secondary" disabled={refresh.pending} onClick={async () => {
        const result = await refresh.run({});
        if (result) { setVersion(n => n + 1); if (result.refresh === 'updated') onRefresh(); }
      }}>{refresh.pending ? 'Sincronizando…' : 'Sincronizar con la fuente'}</button>}
    </div>
    {refresh.error && <p role="alert">{refresh.error}</p>}
    {refresh.data && <p role="status">Resultado de la sincronización: {refresh.data.refresh ?? describe(refresh.data.status)}</p>}
    <Result query={opportunity}>{data => data.available ? <>
      <p>Proyección histórica {data.prediction_month}. Asignación por sede simulada; capacidad y brecha son estimaciones de escenario, no desembolsos.</p>
      <Table columns={['Posición', 'Sede', 'Cartera', 'Desembolsos est.', 'Tasa', 'Participación', 'Capacidad (visitas)', 'Brecha (visitas)']} rows={data.branches.map(row => [
        number(row.opportunity_rank), row.branch_id && names.has(row.branch_id) ? <button className="text-btn" onClick={e => onBranch(row.branch_id!, e.currentTarget)}>{names.get(row.branch_id)}</button> : row.id_sede,
        number(row.clientes_asignados), number(row.total_estimado), pct(row.expected_disbursement_rate), pct(row.share_of_opportunity), number(row.commercial_capacity_available_visits), number(row.capacity_gap_visits),
      ])} /></> : <p>No hay una proyección validada disponible.</p>}</Result>
  </>;
}

function Simulation({ access, names }: { access: Access; names: Map<string, string> }) {
  const scenario = useAction<Scenario>('/optimization/resources/commercial', access);
  const data = scenario.data;
  const optimized = data?.optimization;
  const baseline = optimized?.baseline_no_transfer ?? optimized?.baseline;
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const entries = Array.from(new FormData(event.currentTarget)).filter(([, value]) => value !== '');
    void scenario.run(Object.fromEntries(entries.map(([key, value]) => [key, Number(value)])));
  }
  return <>
    <p>SimPy y OR-Tools se ejecutan en el servidor. Escenario hipotético con datos operativos disponibles; no realiza traslados ni mide ahorros reales.</p>
    <form className="operations-form" onSubmit={submit}>
      <label>Presupuesto (PEN)<input name="budget" type="number" min="0" max="1000000" step="0.01" placeholder="Por defecto" /></label>
      <label>Horizonte (min)<input name="horizon_minutes" type="number" min="1" max="480" step="1" placeholder="Por defecto" /></label>
      <label>Captación (0–1)<input name="capture_rate" type="number" min="0" max="1" step="any" placeholder="Por defecto" /></label>
      <label>Atención presencial (0–1)<input name="in_person_share" type="number" min="0" max="1" step="any" placeholder="Por defecto" /></label>
      <label>Minutos por atención<input name="minutes_per_visit" type="number" min="1" max="480" step="any" placeholder="Por defecto" /></label>
      <button className="primary" disabled={scenario.pending}>{scenario.pending ? 'Simulando…' : 'Ejecutar simulación'}</button>
    </form>
    {scenario.error && <p role="alert">{scenario.error}</p>}
    {data && <div role="status">
      {data.status === 'unavailable' ? <p>Simulación no disponible: {describe(data.reason)}.</p> : <>
        <p>Periodo histórico: {data.snapshot?.prediction_month ?? '—'} · Grafo: {data.support_graph?.source ?? '—'} · Conexiones elegibles: {number(data.support_graph?.edge_count)}</p>
        <p>Estado del optimizador: {describe(optimized?.status)} · Visitas atendidas sin traslado: {number(baseline?.served_demand)} · Con propuesta: {number(optimized?.optimized?.served_demand)} · Coste de traslado: {number(optimized?.optimized?.transfer_cost)} PEN.</p>
        <h3>Traslados propuestos, no ejecutados</h3>
        <Table columns={['Origen', 'Destino', 'Asesores', 'Viaje (min)', 'Coste unitario (PEN)']} rows={(optimized?.transfers ?? []).map(move => [names.get(move.origin) ?? move.origin, names.get(move.target) ?? move.target, move.staff, number(move.travel_minutes), number(move.cost)])} />
      </>}
      <h3>Carga proyectada y cola simulada por sede</h3>
      <Table columns={['Sede', 'Visitas estimadas', 'Brecha', 'Atendidos (SimPy)', 'Espera media (min)']} rows={data.branches.map(branch => [names.get(branch.branch_id) ?? branch.branch_code, number(branch.load.expected_visits_horizon), number(branch.load.gap_visits), number(branch.simpy_baseline?.served), number(branch.simpy_baseline?.mean_wait_minutes)])} />
      {data.excluded_branches.length > 0 && <><h3>Sedes excluidas</h3><ul>{data.excluded_branches.map((branch, i) => <li key={i}>{names.get(branch.branch_id ?? '') ?? branch.id_sede ?? 'Sede sin identificar'}: {describe(branch.reason)}</li>)}</ul></>}
    </div>}
  </>;
}

function Recommendations({ access, names }: { access: Access; names: Map<string, string> }) {
  const query = useQuery<Recommendation[]>('/recommendations', access);
  return <><p>Propuestas registradas por la API. No implican ejecución.</p><button className="secondary" onClick={query.retry}>Actualizar recomendaciones</button>
    <Result query={query}>{rows => <Table columns={['Fecha', 'Sede', 'Tipo', 'Estado', 'Fuente']} rows={rows.map(row => [when(row.created_at), row.branch_id ? names.get(row.branch_id) ?? row.branch_id : 'Red', row.kind, row.status, row.source])} />}</Result>
  </>;
}
