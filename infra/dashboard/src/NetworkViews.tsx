import { ArrowLeft, BarChart3, Building2, Gauge, UsersRound } from 'lucide-react';
import { useState, type ReactNode } from 'react';
import type { Branch, BranchOperation, BranchStatus, NetworkData, Summary } from './api';
import { BranchHistory, Operations, type Access } from './Operations';
import { BranchDashboard } from './BranchDashboard';
import { branchSignals, signalLabels } from './branchSignals';

export type BranchView = Branch & {
  reading: BranchStatus | null; statusFailed: boolean;
  credit?: NetworkData['graph']['nodes'][number]['data']['credit_prediction'];
  operation?: BranchOperation;
};
const format = new Intl.NumberFormat('es-PE', { maximumFractionDigits: 1 });
export const count = (value: number | null | undefined) => value == null ? '—' : format.format(value);
const at = (value: string) => new Date(value).toLocaleString('es-PE');
export const isSynthetic = (source?: string) => /mock|simulat|synthetic/i.test(source ?? '');
const provenance = (source?: string) => isSynthetic(source) ? 'Simulado' : source === 'mixed' ? 'Incluye simulación' : source;
export const occupancyRate = ({ reading, capacity }: BranchView) =>
  reading?.physical_occupancy != null && capacity != null && capacity > 0 ? reading.physical_occupancy / capacity * 100 : null;

export function branchState(branch: BranchView) {
  if (branch.statusFailed) return { type: 'offline', label: 'Error de consulta' };
  if (branch.reading?.status === 'saturated') return { type: 'full', label: 'Saturada' };
  if (branch.reading?.status === 'available') return { type: 'normal', label: 'Disponible' };
  return { type: 'offline', label: 'Sin estado' };
}

export const isSimulatedBranch = (branch: BranchView) => branch.source === 'simulated' || isSynthetic(branch.reading?.source);
export const hasSimulatedSignals = (branch: BranchView) => isSimulatedBranch(branch) ||
  [branch.operation?.kalman_source, branch.operation?.queue_source, branch.operation?.advisor_source].some(source => isSynthetic(source ?? undefined));

function Card({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return <section className="panel"><div className="panel-heading"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div></div>{children}</section>;
}

function Metrics({ items }: { items: { icon: typeof Gauge; label: string; value: string; detail?: string }[] }) {
  return <div className="metrics">{items.map(({ icon: Icon, label, value, detail }) =>
    <article className="metric" key={label}><span className="metric-icon"><Icon size={19} /></span><p>{label}</p><strong>{value}</strong>{detail && <small>{detail}</small>}</article>,
  )}</div>;
}

function BranchTable({ branches, open }: { branches: BranchView[]; open?: (branch: BranchView, trigger: HTMLElement) => void }) {
  if (!branches.length) return <p className="panel-message">No hay sedes registradas.</p>;
  return <div className="table-scroll" tabIndex={0} role="region" aria-label="Tabla de sedes">
    <table><thead><tr><th>Sede</th><th>Ocupación física</th><th>Estado</th></tr></thead>
      <tbody>{branches.map(branch => {
        const rate = occupancyRate(branch);
        const { type, label } = branchState(branch);
        return <tr key={branch.id}>
          <td><div className="branch-id"><span className="branch-icon"><Building2 size={17} /></span><div>
            {open ? <button type="button" className="text-btn" onClick={event => open(branch, event.currentTarget)}>{branch.name}</button> : <strong>{branch.name}</strong>}
            <small>{branch.code}{isSimulatedBranch(branch) && ' · Simulada'}</small>
          </div></div></td>
          <td><div className="occupation"><strong>{rate == null ? '—' : `${count(rate)}%`}</strong>
            {rate != null && <progress className={type} aria-label={`Capacidad ocupada en ${branch.name}`} value={Math.min(rate, 100)} max={100} />}
            <small>{count(branch.reading?.physical_occupancy)} / {count(branch.capacity)}</small></div></td>
          <td><span className={`status ${type}`}>{label}</span></td>
        </tr>;
      })}</tbody>
    </table>
  </div>;
}

export function ViewSidebar({ back, label = 'Volver al mapa' }: { back: () => void; label?: string }) {
  return <aside className="detail-sidebar" aria-label="Navegación"><p>Operación de red</p><button type="button" className="secondary" onClick={back}><ArrowLeft size={17} /> {label}</button></aside>;
}

export function BranchDetails({ branch, back, fromSummary, access }: { branch: BranchView; back: () => void; fromSummary: boolean; access: Access }) {
  const { reading } = branch;
  const { current, alert, projection } = branchSignals(branch);
  const simulated = isSimulatedBranch(branch);
  const source = simulated ? 'Datos simulados' : reading?.source === 'unavailable' ? undefined : provenance(reading?.source);
  return <><ViewSidebar back={back} label={fromSummary ? 'Volver al resumen' : undefined} /><main className="branch-details">
    <header className="detail-title"><p className="executive-label">Vista de sede</p><h1 tabIndex={-1}>{branch.name}</h1>
      <p>{[branch.code, branch.address, source].filter(Boolean).join(' · ')}</p>
      {reading?.updated_at && <p>Estado actualizado: {at(reading.updated_at)}</p>}
      {branch.statusFailed && <p role="alert">No se pudo consultar el estado de esta sede. Usa Actualizar en el mapa para reintentar.</p>}
    </header>
    <Card title="Semáforo de la sede">
      <div className="detail-signals">
        <div className={`signal-${current}`}>
          <strong>{signalLabels[current]}</strong>
          {alert ? <><p>{alert.reasons.join(' ')}</p><p><b>Qué hacer:</b> {alert.action}</p></>
            : <p>{current === 'balanced' ? 'La API reporta disponibilidad y las señales recibidas no activan alertas.' : 'No hay datos suficientes para confirmar el estado operativo.'}</p>}
          {hasSimulatedSignals(branch) && <small>Incluye datos simulados</small>}
        </div>
        {projection && <div className="signal-projection"><strong>{signalLabels.projection}</strong>
          <p>{projection.reason}</p><p><b>Qué hacer:</b> {projection.action}</p>
        </div>}
      </div>
    </Card>
    <BranchDashboard branch={branch} />
    <BranchHistory branchId={branch.id} access={access} />
  </main></>;
}

export function NetworkSummary({ summary, branches, back, open, access, reload }: {
  summary: NetworkData['summary']; branches: BranchView[]; back: () => void; open: (branch: BranchView, trigger: HTMLElement) => void;
  access: Access; reload: () => void;
}) {
  const [search, setSearch] = useState('');
  const normal = (value: string) => value.toLocaleLowerCase('es-PE').normalize('NFD').replace(/\p{Diacritic}/gu, '');
  const filtered = branches.filter(branch => normal(`${branch.name} ${branch.code}`).includes(normal(search.trim())));
  function metric(key: keyof Summary['metrics'], suffix = '') {
    const entry = summary.metrics[key];
    if (!entry.available || entry.value == null) return { value: '—', detail: 'Sin datos' };
    return { value: `${count(entry.value)}${suffix}`, detail: provenance(entry.provenance.source) };
  }
  const credit = summary.credit_opportunity;
  const names = new Map(branches.map(branch => [branch.id, branch.name]));
  const ranked = (credit?.branches ?? []).filter(row => Number.isFinite(row.total_estimado) && row.total_estimado >= 0)
    .slice().sort((a, b) => b.total_estimado - a.total_estimado).slice(0, 5);
  const creditScale = Math.max(1, ...ranked.map(row => row.total_estimado));
  return <><ViewSidebar back={back} /><main className="branch-details">
    <header className="detail-title"><p className="executive-label">Vista ejecutiva</p><h1 tabIndex={-1}>Resumen de la red</h1>
      <p>{count(summary.total_branches)} sedes · {count(summary.simulated_branch_count)} simuladas · {at(summary.time)}</p>
      <p>{count(summary.active_recommendations)} recomendaciones propuestas, no ejecutadas.</p>
    </header>
    <Metrics items={[
      { icon: Building2, label: 'Personas estimadas (Kalman)', ...metric('occupancy') },
      { icon: BarChart3, label: 'Tickets pendientes', ...metric('pending_tickets') },
      { icon: Gauge, label: 'Espera media', ...metric('average_wait', ' s') },
      { icon: UsersRound, label: 'Asesores disponibles', ...metric('available_advisors') },
    ]} />
    {credit?.available && <Card title="Oportunidad crediticia" subtitle={`Proyección histórica ${credit.prediction_month} · asignación por sede simulada`}>
      <Metrics items={[
        { icon: BarChart3, label: 'Desembolsos estimados', value: count(credit.expected_count) },
        { icon: UsersRound, label: 'Cartera evaluada', value: count(credit.cohort_size) },
        { icon: Gauge, label: 'Tasa esperada', value: credit.expected_disbursement_rate == null ? '—' : `${count(credit.expected_disbursement_rate * 100)}%` },
      ]} />
      <p className="panel-message">Modelo: {credit.model_version} · Corte: {credit.as_of?.slice(0, 10)} · Sincronización: {credit.status ?? '—'}</p>
      {ranked.length > 0 && <figure className="operations-panel">
        <figcaption>Hasta cinco sedes con mayor número de desembolsos estimados</figcaption>
        <ol>{ranked.map(row => <li className="credit-bar" key={row.id_sede}>
          <span>{names.get(row.branch_id ?? '') ?? row.id_sede}</span>
          <span className="credit-bar-track" aria-hidden="true"><span style={{ width: `${100 * row.total_estimado / creditScale}%` }} /></span>
          <strong>{count(row.total_estimado)}</strong>
        </li>)}</ol>
      </figure>}
    </Card>}
    <Card title="Sedes" subtitle="El aforo físico y los tickets son medidas distintas.">
      <div className="operations-panel"><label>Buscar sede <input className="branch-search" type="search" value={search} onChange={e => setSearch(e.target.value)} placeholder="Nombre o código" /></label>
        <p>{filtered.length} de {branches.length} sedes</p></div>
      {filtered.length > 0 ? <BranchTable branches={filtered} open={open} /> : <p className="panel-message">No hay sedes que coincidan con la búsqueda.</p>}
    </Card>
    <Operations access={access} branches={branches} onRefresh={reload} onBranch={(id, trigger) => {
      const branch = branches.find(item => item.id === id);
      if (branch) open(branch, trigger);
    }} />
  </main></>;
}
