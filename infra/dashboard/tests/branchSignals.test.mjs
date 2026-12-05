// Run with Node 22.18+: node --test tests/branchSignals.test.mjs
import assert from 'node:assert/strict';
import test from 'node:test';
import { branchSignals } from '../src/branchSignals.ts';

const percent = new Intl.NumberFormat('es-PE', { style: 'percent', maximumFractionDigits: 2 });
function branch(overrides = {}) {
  return {
    id: 'test', code: 'test', name: 'Prueba', address: null, source: 'real',
    capacity: 50, statusFailed: false,
    reading: { status: 'available', physical_occupancy: 20 },
    ...overrides,
  };
}

test('uses the API rate without rounding the color or requiring a status reading', () => {
  const result = branchSignals(branch({ statusFailed: true, operation: { utilization: 0.4225 } }));
  assert.deepEqual(result.load, { fillPercent: 42.25, label: `${percent.format(0.4225)} de utilización` });
  assert.equal(result.alert, null);
});

test('a real zero API rate takes precedence over physical occupancy', () => {
  assert.deepEqual(branchSignals(branch({ operation: { utilization: 0 } })).load,
    { fillPercent: 0, label: `${percent.format(0)} de utilización` });
});

test('falls back to occupancy over capacity when the API rate is missing or invalid', () => {
  for (const utilization of [undefined, null, -0.1, NaN, Infinity]) {
    assert.deepEqual(branchSignals(branch({ operation: { utilization } })).load,
      { fillPercent: 40, label: `${percent.format(0.4)} de aforo` });
  }
  assert.equal(branchSignals(branch({ reading: { physical_occupancy: 0 } })).load.fillPercent, 0);
});

test('never fills from failed readings, invalid occupancy, or nonpositive capacity', () => {
  for (const overrides of [
    { statusFailed: true }, { reading: null }, { reading: { status: 'available', physical_occupancy: null } },
    { reading: { physical_occupancy: -1 } }, { capacity: 0 }, { capacity: null }, { capacity: Infinity },
  ]) assert.equal(branchSignals(branch(overrides)).load, null);
});

test('shows rates above capacity as received, capping only the color', () => {
  const api = branchSignals(branch({ operation: { utilization: 1.25 } }));
  assert.deepEqual(api.load, { fillPercent: 100, label: `${percent.format(1.25)} de utilización` });
  assert.match(api.alert.reasons.join(' '), /Kalman/);

  const fallback = branchSignals(branch({ reading: { status: 'available', physical_occupancy: 60 } }));
  assert.deepEqual(fallback.load, { fillPercent: 100, label: `${percent.format(1.2)} de aforo` });
  assert.match(fallback.alert.reasons.join(' '), /Ocupación física/);
});

test('100% utilization is not itself an alert', () => {
  const result = branchSignals(branch({ operation: { utilization: 1 } }));
  assert.equal(result.load.fillPercent, 100);
  assert.equal(result.alert, null);
});

test('historical gap does not set utilization or trigger a current alert', () => {
  const result = branchSignals(branch({ reading: null, credit: { capacity_gap_visits: 20, prediction_month: '2025-10' } }));
  assert.equal(result.load, null);
  assert.equal(result.alert, null);
  assert.equal(result.projection.label, 'Brecha histórica');
  assert.match(result.projection.reason, /Escenario histórico.*2025-10/);
});

test('commercial priority alone does not imply a measured gap', () => {
  const result = branchSignals(branch({ reading: null, operation: { commercial_priority: 'high' } }));
  assert.equal(result.load, null);
  assert.equal(result.alert, null);
  assert.equal(result.projection.label, 'Prioridad histórica');
});

test('current alert and historical gap can coexist independently of utilization', () => {
  const result = branchSignals(branch({ reading: { status: 'saturated' }, operation: { capacity_gap_visits: 20 } }));
  assert.equal(result.load, null);
  assert.match(result.alert.reasons.join(' '), /saturada/);
  assert.ok(result.projection);

  const unstaffed = branchSignals(branch({ reading: null, operation: { utilization: 0.5, available_advisors: 0, pending_tickets: 2 } }));
  assert.equal(unstaffed.load.fillPercent, 50);
  assert.match(unstaffed.alert.reasons.join(' '), /personal de atención/);
  assert.equal(unstaffed.projection, null);
});
