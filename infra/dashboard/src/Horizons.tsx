import { Activity, CalendarDays } from 'lucide-react';
import { useId, type ReactNode } from 'react';
import './horizons.css';

export const horizonMessage = 'Anticipamos la demanda futura y adaptamos los recursos a la realidad operativa.';

export function Horizon({ type, children }: { type: 'monthly' | 'operational'; children: ReactNode }) {
  const id = useId();
  const monthly = type === 'monthly';
  const Icon = monthly ? CalendarDays : Activity;
  return <section className={`horizon horizon-${type}`} aria-labelledby={id}>
    <header className="horizon-header">
      <span className="horizon-icon"><Icon size={22} aria-hidden="true" /></span>
      <div>
        <p className="horizon-eyebrow">{monthly ? 'Horizonte mensual' : 'Horizonte operativo'}</p>
        <h2 id={id}>{monthly ? 'Planificación de demanda' : 'Operación de la red'}</h2>
        <p>{monthly ? 'SageMaker · Proyección histórica y asignación por sede simulada.' : 'Últimos datos operativos disponibles; pueden incluir simulación.'}</p>
      </div>
    </header>
    {children}
  </section>;
}

export function DecisionEngine({ children }: { children: ReactNode }) {
  const id = useId();
  return <section className="horizon decision-engine" aria-labelledby={id}>
    <header className="horizon-header">
      <div><p className="horizon-eyebrow">De la información a la decisión</p>
        <h2 id={id}>Motor de simulación y recursos</h2>
        <p>Evalúa escenarios hipotéticos. Las propuestas no ejecutan traslados ni representan ahorros reales.</p>
      </div>
    </header>
    <dl className="decision-engine-grid">
      <div><dt>SimPy</dt><dd>Simula la atención y la espera para la carga del escenario.</dd></div>
      <div><dt>OR-Tools</dt><dd>Evalúa reasignaciones de personal según el presupuesto y las restricciones.</dd></div>
      <div><dt>Neo4j</dt><dd>Consulta las conexiones de apoyo si están disponibles; el resultado identifica la fuente utilizada.</dd></div>
    </dl>
    {children}
  </section>;
}
