import type { BranchView } from './NetworkViews';

export const signalLabels = {
  attention: 'Requiere atención',
  projection: 'Brecha proyectada',
  balanced: 'Balanceada',
  missing: 'Sin datos operativos',
} as const;

const number = new Intl.NumberFormat('es-PE', { maximumFractionDigits: 2 });
const percent = new Intl.NumberFormat('es-PE', { style: 'percent', maximumFractionDigits: 2 });
const known = (value: number | null | undefined): value is number => value != null && Number.isFinite(value);
const nonnegative = (value: number | null | undefined): value is number => known(value) && value >= 0;

export function branchSignals({ reading, statusFailed, capacity, operation, credit }: BranchView) {
  const status = statusFailed ? null : reading;
  const reasons: string[] = [];
  const occupied = status?.physical_occupancy;
  const utilization = operation?.utilization;
  const hasApiRate = nonnegative(utilization);
  const rate = hasApiRate ? utilization
    : nonnegative(occupied) && known(capacity) && capacity > 0 ? occupied / capacity : null;
  // Limit only the color scale: the label still shows actual utilization above 100%.
  const load = nonnegative(rate) ? {
    fillPercent: Math.min(rate, 1) * 100,
    label: `${percent.format(rate)} ${hasApiRate ? 'de utilización' : 'de aforo'}`,
  } : null;
  if (status?.status === 'saturated') reasons.push('La API reporta la sede saturada.');
  if (known(occupied) && known(capacity) && capacity >= 0 && occupied > capacity) {
    reasons.push(`Ocupación física: ${number.format(occupied)} personas para un aforo de ${number.format(capacity)}.`);
  }
  if (known(utilization) && utilization > 1) {
    reasons.push(`Utilización estimada por Kalman superior al 100% (${percent.format(utilization)}).`);
  }

  const staff = status?.staff_present ?? operation?.available_advisors;
  const queues = [
    [status?.waiting_customers, 'personas en espera'],
    [status?.virtual_tickets, 'tickets virtuales'],
    [operation?.pending_tickets, 'tickets pendientes'],
  ] as const;
  const positiveQueue = queues.find(([value]) => known(value) && value > 0);
  const unstaffed = staff === 0 && known(positiveQueue?.[0]);
  if (unstaffed) reasons.push(`No se registra personal de atención. Cola de ${positiveQueue[1]}: ${number.format(positiveQueue[0])}.`);

  const alert = reasons.length ? {
    reasons,
    action: unstaffed
      ? 'Confirma la cola y la dotación; revisa los turnos y coordina un refuerzo de atención si se confirma.'
      : 'Verifica la ocupación y gestiona el ingreso según el aforo. Contrasta la cola y la dotación antes de decidir un refuerzo.',
  } : null;

  const gap = operation?.capacity_gap_visits ?? credit?.capacity_gap_visits;
  const highPriority = operation?.commercial_priority === 'high' || credit?.commercial_priority === 'high';
  const positiveGap = known(gap) && gap > 0;
  const projection = positiveGap || highPriority ? {
    label: positiveGap ? 'Brecha histórica' : 'Prioridad histórica',
    reason: `${positiveGap ? `Brecha estimada de ${number.format(gap)} visitas` : 'Prioridad comercial alta'}. Escenario histórico${credit?.prediction_month ? ` (${credit.prediction_month})` : ''}, no una alerta actual.`,
    action: 'Revisa los supuestos de demanda y capacidad comercial antes de usar la proyección para planificar turnos.',
  } : null;

  const current: Exclude<keyof typeof signalLabels, 'projection'> = alert ? 'attention' : status?.status === 'available' ? 'balanced' : 'missing';
  return { load, current, alert, projection };
}
