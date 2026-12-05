import type { ReactNode } from 'react';
import type { BranchView } from './NetworkViews';
import { BranchOperationsReadings } from './BranchOperationsReadings';
import { Horizon } from './Horizons';
import { BranchHistory, type Access } from './Operations';
import { branchSignals, signalLabels } from './branchSignals';

type Metric = { label: string; value?: number | null; source: string; color?: string };
const number = new Intl.NumberFormat('es-PE', { maximumFractionDigits: 2 });
const percent = new Intl.NumberFormat('es-PE', { style: 'percent', maximumFractionDigits: 1 });
const known = (value: number | null | undefined): value is number => value != null && Number.isFinite(value);
const sourceLabel = (source?: string | null) => !source || source === 'unavailable' ? 'fuente no informada'
  : /mock|simulat|synthetic/i.test(source) ? `${source} (simulado)` : source;
const grid = { display: 'grid', gap: 16, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 280px), 1fr))', alignItems: 'start' };

function Panel({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return <section className="panel">
    <div className="panel-heading"><div><h3>{title}</h3><p>{subtitle}</p></div></div>
    <div className="ops-branch-panel">{children}</div>
  </section>;
}

function Bars({ title, unit, metrics }: { title: string; unit: string; metrics: Metric[] }) {
  const max = Math.max(0, ...metrics.map(({ value }) => known(value) ? value : 0));
  return <figure aria-label={title} style={{ margin: 0 }}>
    <figcaption style={{ fontWeight: 700 }}>{title}</figcaption>
    {max > 0 && <small>Escala común: de 0 a {number.format(max)} {unit}</small>}
    <dl style={{ display: 'grid', gap: 12, margin: '8px 0 0' }}>
      {metrics.map(({ label, value, source, color }) => <div key={label}>
        <dt style={{ fontSize: '.85rem', fontWeight: 650 }}>{label}</dt>
        <dd style={{ margin: 0 }}>
          <strong>{known(value) ? `${number.format(value)} ${unit}` : 'Sin datos'}</strong>
          <small style={{ display: 'block', color: 'var(--muted)' }}>Fuente: {source}</small>
          {/* The labels and values above are the text equivalent of the decorative bars. */}
           {known(value) && max > 0 && <div aria-hidden="true" className="ops-bar-track">
             <div style={{ width: `${value / max * 100}%`, background: color }} />
          </div>}
        </dd>
      </div>)}
    </dl>
  </figure>;
}

function Details({ items }: { items: [string, string][] }) {
  return <dl style={{ ...grid, gap: 10, margin: 0, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 145px), 1fr))' }}>
    {items.map(([label, value]) => <div key={label}>
      <dt style={{ fontSize: '.82rem', color: 'var(--muted)' }}>{label}</dt>
      <dd style={{ margin: 0, fontWeight: 650, overflowWrap: 'anywhere' }}>{value}</dd>
    </div>)}
  </dl>;
}

export function BranchDashboard({ branch, access, simulatedSignals }: { branch: BranchView; access: Access; simulatedSignals: boolean }) {
  const { capacity, reading, credit, operation } = branch;
  const occupied = reading?.physical_occupancy;
  const balance = known(capacity) && known(occupied) ? capacity - occupied : null;
  const excess = balance != null && balance < 0;
  const occupancyRate = known(capacity) && capacity > 0 && known(occupied) ? percent.format(occupied / capacity) : 'Sin datos';
  const readingSource = `Estado de sede · ${sourceLabel(reading?.source)}`;
  const capacitySource = `Catálogo de sedes${branch.source === 'simulated' ? ' · sede simulada' : ''}`;
  const gap = operation?.capacity_gap_visits ?? credit?.capacity_gap_visits;
  const priority = operation?.commercial_priority ?? credit?.commercial_priority;
  const { load, alert, projection } = branchSignals(branch);

  return <>
    <Horizon type="operational">
      <Panel title="Estado de la sede" subtitle="Aforo, utilización y alertas según los últimos datos disponibles.">
        {reading?.updated_at && <p>Estado actualizado: <time dateTime={reading.updated_at}>{new Date(reading.updated_at).toLocaleString('es-PE')}</time></p>}
        {branch.statusFailed && <p role="alert">No se pudo consultar el estado de esta sede. Usa Actualizar en el mapa para reintentar.</p>}
        <div className={`ops-status ${alert ? 'signal-attention' : !load ? 'signal-missing' : ''}`}>
          {load && <p><strong>{load.label}</strong></p>}
          {alert ? <><strong>{signalLabels.attention}</strong><p>{alert.reasons.join(' ')}</p><p><b>Qué hacer:</b> {alert.action}</p></>
            : <p>{load ? 'Los datos recibidos no activan alertas operativas.' : signalLabels.missing}</p>}
          {simulatedSignals && <small>Incluye datos simulados</small>}
        </div>
      </Panel>
      <BranchOperationsReadings key={branch.id} branchId={branch.id} access={access} />
      <div className="ops-branch-grid">
      <Panel title="Aforo físico" subtitle="Capacidad y ocupación presencial. No incluye tickets virtuales.">
        <Bars title="Capacidad, ocupación y cupos" unit="personas" metrics={[
          { label: 'Capacidad registrada', value: capacity, source: capacitySource, color: '#475569' },
          { label: 'Ocupación física', value: occupied, source: readingSource, color: excess ? '#B91C1C' : undefined },
          { label: 'Cupos disponibles', value: balance == null ? null : Math.max(0, balance), source: 'Capacidad registrada menos ocupación física', color: '#047857' },
          ...(excess ? [{ label: 'Exceso sobre el aforo', value: -balance, source: 'Ocupación física menos capacidad registrada', color: '#B91C1C' }] : []),
        ]} />
        <Details items={[
          ['Ocupación sobre capacidad', occupancyRate],
          ...(operation ? [
            ['Ocupación estimada (Kalman)', known(operation.kalman_estimated_occupancy) ? `${number.format(operation.kalman_estimated_occupancy)} personas` : 'Sin datos'],
            ['Utilización estimada (Kalman)', known(operation.utilization) ? percent.format(operation.utilization) : 'Sin datos'],
            ['Fuente de las estimaciones', `Grafo operativo · ${sourceLabel(operation.kalman_source)}`],
          ] as [string, string][] : []),
        ]} />
      </Panel>
      <Panel title="Atención y personal" subtitle="Personas y tickets se muestran en escalas separadas; no se suman.">
        <Bars title="Personas" unit="personas" metrics={[
          { label: 'Personal presente', value: reading?.staff_present, source: readingSource },
          { label: 'Clientes en espera', value: reading?.waiting_customers, source: readingSource },
          { label: 'Clientes en servicio', value: reading?.customers_in_service, source: readingSource },
          ...(operation ? [{ label: 'Asesores disponibles (grafo)', value: operation.available_advisors, source: `Grafo operativo · ${sourceLabel(operation.advisor_source)}` }] : []),
        ]} />
        <Bars title="Tickets" unit="tickets" metrics={[
          { label: 'Tickets virtuales', value: reading?.virtual_tickets, source: readingSource },
          ...(operation ? [{ label: 'Tickets pendientes', value: operation.pending_tickets, source: `Grafo operativo · ${sourceLabel(operation.queue_source)}` }] : []),
        ]} />
      </Panel>
      </div>
      <BranchHistory branchId={branch.id} access={access} />
    </Horizon>
    <Horizon type="monthly">
    <Panel title="Proyección crediticia" subtitle="Los desembolsos estimados no equivalen a visitas.">
      {credit ? <Details items={[
        ['Mes de predicción', credit.prediction_month ?? 'Sin datos'],
        ['Versión del modelo', credit.model_version ?? 'Sin datos'],
        ['Clientes asignados', known(credit.clientes_asignados) ? `${number.format(credit.clientes_asignados)} clientes` : 'Sin datos'],
        ['Desembolsos estimados', known(credit.total_estimado) ? `${number.format(credit.total_estimado)} desembolsos` : 'Sin datos'],
        ['Tasa esperada de desembolso', known(credit.expected_disbursement_rate) ? percent.format(credit.expected_disbursement_rate) : 'Sin datos'],
        ['Puesto por oportunidad', known(credit.opportunity_rank) ? number.format(credit.opportunity_rank) : 'Sin datos'],
        ['Participación en la oportunidad', known(credit.share_of_opportunity) ? percent.format(credit.share_of_opportunity) : 'Sin datos'],
      ]} /> : <p>No hay una proyección validada para esta sede.</p>}
      {(credit || known(gap) || (priority && priority !== 'unavailable')) && <>
         <h4>Escenario comercial · visitas proyectadas</h4>
        <Details items={[
          ['Capacidad comercial disponible', known(credit?.commercial_capacity_available_visits) ? `${number.format(credit.commercial_capacity_available_visits)} visitas` : 'Sin datos'],
          ['Brecha de capacidad comercial', known(gap) ? `${number.format(gap)} visitas` : 'Sin datos'],
          ['Prioridad comercial', priority === 'high' ? 'Alta' : priority === 'low' ? 'Baja' : priority && priority !== 'unavailable' ? priority : 'Sin datos'],
          ['Fuente', operation?.capacity_gap_visits != null || (operation?.commercial_priority && operation.commercial_priority !== 'unavailable') ? 'Escenario comercial del grafo operativo' : 'Escenario comercial de la API'],
        ]} />
       </>}
       {projection && <div className="ops-status signal-projection"><strong>{signalLabels.projection}</strong>
         <p>{projection.reason}</p><p><b>Qué hacer:</b> {projection.action}</p>
       </div>}
    </Panel>
    </Horizon>
  </>;
}
