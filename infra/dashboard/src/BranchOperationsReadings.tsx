import { Activity, Camera, Ticket } from 'lucide-react';
import { useEffect, useState } from 'react';
import { ApiError, errorMessage, request, type BranchOperations } from './api';
import type { Access } from './Operations';

type ReadingMeta = { observed_at: string | null; synthetic: boolean };
type Result = { data: BranchOperations } | { error: string };
const numeric = new Intl.NumberFormat('es-PE', { maximumFractionDigits: 2 });
const dateTime = new Intl.DateTimeFormat('es-PE', { dateStyle: 'medium', timeStyle: 'long' });
const readingValue = (value?: number | null, unit = '') => value != null && Number.isFinite(value) ? `${numeric.format(value)} ${unit}`.trim() : 'Sin datos';
const healthLabels: Record<string, string> = {
  HEALTHY: 'Saludable', DEGRADED: 'Degradado', OFFLINE: 'Sin conexión', WARMING_UP: 'Inicializando', UNKNOWN: 'No informado',
};

function ReadingCard({ title, Icon, explanation, reading, values, estimate = false }: {
  title: string; Icon: typeof Activity; explanation: string; reading: ReadingMeta | null;
  values: [label: string, value: string][]; estimate?: boolean;
}) {
  const date = reading?.observed_at ? new Date(reading.observed_at) : null;
  return <article className="ops-reading">
    <header><span className="ops-reading-icon"><Icon size={18} aria-hidden="true" /></span><h4>{title}</h4></header>
    <p>{explanation}</p>
    {reading ? <>
      <dl className="ops-reading-values">
        {values.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
      <footer className="ops-reading-meta">
        <p>Procedencia: <strong className={`ops-provenance${reading.synthetic ? ' ops-provenance-synthetic' : ''}`}>
          {reading.synthetic ? 'Simulada' : 'No simulada'}
        </strong></p>
        <p>{estimate ? 'Fecha de estimación' : 'Fecha de observación'}: {date && Number.isFinite(date.getTime())
          ? <time dateTime={date.toISOString()}>{dateTime.format(date)}</time> : 'No informada'}</p>
      </footer>
    </> : <p>Sin datos para esta sede.</p>}
  </article>;
}

export function BranchOperationsReadings({ branchId, access: { token, expire } }: { branchId: string; access: Access }) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<Result | null>(null);
  function refresh() {
    setResult(null);
    setAttempt(value => value + 1);
  }

  useEffect(() => {
    const controller = new AbortController();
    void request<BranchOperations>(`/branches/${encodeURIComponent(branchId)}/operations`, controller.signal, token)
      .then(data => {
        if (controller.signal.aborted) return;
        setResult(data?.branch_id === branchId ? { data } : { error: 'La API no devolvió datos válidos para esta sede.' });
      }).catch(error => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) expire();
        else setResult({ error: errorMessage(error) });
      });
    return () => controller.abort();
  }, [branchId, token, expire, attempt]);

  const data = result && 'data' in result ? result.data : null;
  const { yolo, wavetec, kalman, pilot } = data ?? {};
  return <section className="panel ops-readings">
    <div className="ops-readings-header"><h3>Señales operativas por fuente</h3>
      <button type="button" className="secondary" onClick={refresh} disabled={!result}>
        {result && 'error' in result ? 'Reintentar' : 'Actualizar señales'}
      </button>
    </div>
    {!result && <p role="status">Consultando las últimas señales de la sede…</p>}
    {result && 'error' in result && <p role="alert">{result.error}</p>}
    {data && <>
      <div className="ops-readings-grid">
        <ReadingCard title="YOLO · Conteo visual" Icon={Camera} reading={yolo ?? null}
          explanation="Cuenta personas en el campo de la cámara. El conteo no equivale al número de tickets."
          values={[[ 'Personas contadas', readingValue(yolo?.people_count) ]]} />
        <ReadingCard title="Wavetec · Colas" Icon={Ticket} reading={wavetec ?? null}
          explanation="Registra turnos en espera y su espera media. Un ticket no demuestra presencia física."
          values={[[ 'Tickets en espera', readingValue(wavetec?.waiting_tickets) ], [ 'Espera media', readingValue(wavetec?.average_wait_seconds, 's') ]]} />
        <ReadingCard title="Kalman · Ocupación estimada" Icon={Activity} reading={kalman ?? null} estimate
          explanation="Combina mediciones disponibles para estimar la ocupación. En inicialización, aún tiene pocas observaciones."
          values={[
            ['Personas estimadas', readingValue(kalman?.estimated_people)],
            ['Inicialización', kalman?.warmup == null ? 'No informada' : kalman.warmup ? 'En curso' : 'No activa'],
            ['Salud', kalman?.health ? healthLabels[kalman.health.toUpperCase()] ?? kalman.health : 'No informada'],
          ]} />
      </div>
      {pilot && pilot.assets.length === 0 && <p><strong>Piloto visual:</strong> Sin capturas aprobadas.</p>}
    </>}
  </section>;
}
