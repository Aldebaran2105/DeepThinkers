import { ArrowLeft, BarChart3, Building2, Gauge, UsersRound } from 'lucide-react';
import type { ReactNode } from 'react';
import type { Branch, BranchStatus, NetworkData, Summary } from './api';

export type BranchView = Branch & {
  reading: BranchStatus | null; statusFailed: boolean;
  credit?: NetworkData['graph']['nodes'][number]['data']['credit_prediction'];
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

export function BranchDetails({ branch, back, fromSummary }: { branch: BranchView; back: () => void; fromSummary: boolean }) {
  const { reading } = branch;
  const rate = occupancyRate(branch);
  const simulated = isSimulatedBranch(branch);
  const source = simulated ? 'Datos simulados' : reading?.source === 'unavailable' ? undefined : provenance(reading?.source);
  return <><ViewSidebar back={back} label={fromSummary ? 'Volver al resumen' : undefined} /><main className="branch-details">
    <header className="detail-title"><p className="executive-label">Vista de sede</p><h1 tabIndex={-1}>{branch.name}</h1>
      <p>{[branch.code, branch.address, source].filter(Boolean).join(' · ')}</p>
      {reading?.updated_at && <p>Estado actualizado: {at(reading.updated_at)}</p>}
      {branch.statusFailed && <p role="alert">No se pudo consultar el estado de esta sede. Usa Actualizar en el mapa para reintentar.</p>}
    </header>
    <Metrics items={[
      { icon: Gauge, label: 'Ocupación física', value: rate == null ? '—' : `${count(rate)}%`, detail: branchState(branch).label },
      { icon: Building2, label: 'Personas en sede', value: `${count(reading?.physical_occupancy)} / ${count(branch.capacity)}`, detail: 'Personas / capacidad' },
      { icon: BarChart3, label: 'En espera', value: count(reading?.waiting_customers), detail: `Tickets virtuales: ${count(reading?.virtual_tickets)}` },
      { icon: UsersRound, label: 'Personal presente', value: count(reading?.staff_present), detail: `Clientes en servicio: ${count(reading?.customers_in_service)}` },
    ]} />
    <div className="overview-grid">
      <Card title="Oportunidad crediticia" subtitle={branch.credit ? `Proyección histórica ${branch.credit.prediction_month} · asignación simulada` : undefined}>
        <p className="panel-message">{branch.credit
          ? `${count(branch.credit.total_estimado)} desembolsos estimados de ${count(branch.credit.clientes_asignados)} clientes evaluados. No equivale a visitas.`
          : 'No hay una proyección validada disponible.'}</p>
      </Card>
      <Card title="Aforo de la sede" subtitle="Consulta de solo lectura"><BranchTable branches={[branch]} /></Card>
    </div>
  </main></>;
}

export function NetworkSummary({ summary, branches, back, open }: {
  summary: NetworkData['summary']; branches: BranchView[]; back: () => void; open: (branch: BranchView, trigger: HTMLElement) => void;
}) {
  function metric(key: keyof Summary['metrics'], suffix = '') {
    const entry = summary.metrics[key];
    if (!entry.available || entry.value == null) return { value: '—', detail: 'Sin datos' };
    return { value: `${count(entry.value)}${suffix}`, detail: provenance(entry.provenance.source) };
  }
  const credit = summary.credit_opportunity;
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
    </Card>}
    <Card title="Sedes" subtitle="El aforo físico y los tickets son medidas distintas."><BranchTable branches={branches} open={open} /></Card>
  </main></>;
}
