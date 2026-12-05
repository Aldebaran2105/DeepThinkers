import type { ReactNode } from 'react';
import type { BranchView } from './NetworkViews';

type Metric = { label: string; value?: number | null; source: string; color?: string };
const number = new Intl.NumberFormat('es-PE', { maximumFractionDigits: 2 });
const percent = new Intl.NumberFormat('es-PE', { style: 'percent', maximumFractionDigits: 1 });
const known = (value: number | null | undefined): value is number => value != null && Number.isFinite(value);
const sourceLabel = (source?: string | null) => !source || source === 'unavailable' ? 'fuente no informada'
  : /mock|simulat|synthetic/i.test(source) ? `${source} (simulado)` : source;
const grid = { display: 'grid', gap: 16, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 280px), 1fr))', alignItems: 'start' };

function Panel({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return <section className="panel">
    <div className="panel-heading"><div><h2>{title}</h2><p>{subtitle}</p></div></div>
    <div style={{ padding: '0 20px 20px', display: 'grid', gap: 16 }}>{children}</div>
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
          {known(value) && max > 0 && <div aria-hidden="true" style={{ height: 8, marginTop: 5, background: '#E2E8F0', borderRadius: 4, overflow: 'hidden' }}>
            <div style={{ height: '100%', width: `${value / max * 100}%`, background: color ?? '#2563EB' }} />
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

export function BranchDashboard({ branch }: { branch: BranchView }) {
  const { capacity, reading, credit, operation } = branch;
  const occupied = reading?.physical_occupancy;
  const balance = known(capacity) && known(occupied) ? capacity - occupied : null;
  const excess = balance != null && balance < 0;
  const occupancyRate = known(capacity) && capacity > 0 && known(occupied) ? percent.format(occupied / capacity) : 'Sin datos';
  const readingSource = `Estado de sede · ${sourceLabel(reading?.source)}`;
  const capacitySource = `Catálogo de sedes${branch.source === 'simulated' ? ' · sede simulada' : ''}`;
  const gap = operation?.capacity_gap_visits ?? credit?.capacity_gap_visits;
  const priority = operation?.commercial_priority ?? credit?.commercial_priority;

  return <section aria-label={`Indicadores de ${branch.name}`} style={{ display: 'grid', gap: 16 }}>
    <div style={grid}>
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
    <Panel title="Proyección crediticia · SageMaker" subtitle="Proyección histórica con asignación simulada por sede. Los desembolsos estimados no equivalen a visitas.">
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
        <h3 style={{ fontSize: '.92rem' }}>Escenario comercial · visitas proyectadas</h3>
        <Details items={[
          ['Capacidad comercial disponible', known(credit?.commercial_capacity_available_visits) ? `${number.format(credit.commercial_capacity_available_visits)} visitas` : 'Sin datos'],
          ['Brecha de capacidad comercial', known(gap) ? `${number.format(gap)} visitas` : 'Sin datos'],
          ['Prioridad comercial', priority === 'high' ? 'Alta' : priority === 'low' ? 'Baja' : priority && priority !== 'unavailable' ? priority : 'Sin datos'],
          ['Fuente', operation?.capacity_gap_visits != null || (operation?.commercial_priority && operation.commercial_priority !== 'unavailable') ? 'Escenario comercial del grafo operativo' : 'Escenario comercial de la API'],
        ]} />
      </>}
    </Panel>
  </section>;
}
