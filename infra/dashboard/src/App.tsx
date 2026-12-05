import {
  Activity, ArrowDownRight, ArrowUpRight, BarChart3, Building2, CalendarDays,
  ChevronDown, CircleHelp, Clapperboard, Gauge, LayoutDashboard, LogOut, Menu, Network,
  Sparkles, UsersRound, X,
} from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import {
  assignStaff, branchStatus, count, demandSeries, initialBranches, occupancyRate, organizations, workers,
  type Assignment, type Branch, type OrganizationId, type Period,
} from './demo';

const sections = [
  { id: 'inicio', label: 'Resumen', icon: LayoutDashboard },
  { id: 'demanda', label: 'Demanda de crédito', icon: BarChart3 },
  { id: 'sedes', label: 'Sedes y aforo', icon: Building2 },
  { id: 'personal', label: 'Asignación de personal', icon: Network },
] as const;

type Section = typeof sections[number]['id'];

function Brand() {
  return <span className="brand"><span className="brand-icon" aria-hidden="true"><Activity size={23} strokeWidth={2.4} /></span>BLB<span className="brand-period">.</span></span>;
}

function DemoLabel() {
  return <span className="demo-label"><span aria-hidden="true" /> Modo demostración</span>;
}

function Landing({ enter }: { enter: () => void }) {
  return <div className="landing">
    <header className="landing-header page-width">
      <Brand />
      <DemoLabel />
    </header>
    <main className="page-width landing-main">
      <section className="cover" aria-labelledby="welcome">
        <div className="cover-photo" aria-hidden="true" />
        <div className="cover-content">
          <p className="eyebrow light"><Activity size={15} /> Operaciones comerciales</p>
          <h1 id="welcome">Inteligencia para<br className="desktop-break" /> tu red de <em>sedes.</em></h1>
          <p className="cover-text">Anticipa la demanda de crédito, revisa el aforo y planifica la distribución del personal desde un solo panel.</p>
          <button type="button" className="enter" onClick={enter}>Entrar</button>
        </div>
      </section>
      <section className="landing-modules" aria-label="Módulos del panel">
        {[
          { icon: BarChart3, name: 'Demanda de crédito', description: 'Proyecciones de demanda para planificar la atención.' },
          { icon: Building2, name: 'Sedes y aforo', description: 'Capacidad y ocupación de cada sede de la organización.' },
          { icon: UsersRound, name: 'Asignación de personal', description: 'Propuestas de cobertura según vacantes y tiempos de traslado.' },
        ].map(({ icon: Icon, name, description }) => <article className="feature" key={name}>
          <span className="feature-icon"><Icon size={22} /></span>
          <div><h2>{name}</h2><p>{description}</p></div>
        </article>)}
      </section>
    </main>
    <footer className="page-width landing-footer"><span>BLB · Data League 2026</span><span>Esta demo usa datos sintéticos.</span></footer>
  </div>;
}

function Card({ title, subtitle, action, children, extra = '' }: {
  title: string; subtitle?: string; action?: ReactNode; children: ReactNode; extra?: string;
}) {
  return <section className={`panel ${extra}`}>
    <div className="panel-heading">
      <div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>
      {action}
    </div>
    {children}
  </section>;
}

function DemandChart({ organization, period, setPeriod }: {
  organization: OrganizationId; period: Period; setPeriod: (period: Period) => void;
}) {
  const series = demandSeries(organization, period);
  const [selection, select] = useState<string | null>(null);
  const selected = series.find(point => point.label === selection);
  return <Card title="Demanda de crédito" subtitle="Solicitudes estimadas por semana" action={
    <label className="select-shell period"><CalendarDays size={16} aria-hidden="true" /><select aria-label="Periodo de demanda" value={period} onChange={event => {
      select(null);
      setPeriod(event.target.value as Period);
    }}><option>8 semanas</option><option>4 semanas</option></select><ChevronDown size={14} aria-hidden="true" /></label>
  }>
    <div className="legend"><span><i className="legend-current" /> Estimada</span><span><i className="legend-previous" /> Referencia</span></div>
    <div className="chart" aria-label="Comparación de demanda semanal">
      <div className="chart-axis" aria-hidden="true">{[2400, 1800, 1200, 600, 0].map(value => <span key={value}>{count(value)}</span>)}</div>
      <div className="chart-body">
        <div className="chart-guides" aria-hidden="true"><span /><span /><span /><span /><span /></div>
        <div className="chart-columns">
          {series.map(point => <button type="button" className={`chart-column ${selection === point.label ? 'column-active' : ''}`} key={point.label}
            aria-label={`${point.label}: ${count(point.expected)} estimadas y ${count(point.previous)} de referencia`} aria-pressed={selection === point.label}
            onClick={() => select(selection === point.label ? null : point.label)}>
            <span className="bar bar-previous" style={{ height: `${point.previous / 24}%` }} />
            <span className="bar bar-current" style={{ height: `${point.expected / 24}%` }} />
            <span className="chart-date" aria-hidden="true">{point.label}</span>
          </button>)}
        </div>
      </div>
    </div>
    <p className="chart-summary" aria-live="polite">{selected
      ? `${selected.label} · ${count(selected.expected)} estimadas · ${count(selected.previous)} de referencia`
      : 'Selecciona una semana para ver el detalle.'}</p>
  </Card>;
}

function BranchTable({ branches, edit }: { branches: Branch[]; edit?: (branch: Branch) => void }) {
  return <div className="table-scroll" tabIndex={0} role="region" aria-label="Tabla de sedes">
    <table><thead><tr><th>Sede</th><th>Ocupación</th><th>Estado</th>{edit && <th>Simulación</th>}</tr></thead>
      <tbody>{branches.map(branch => {
        const rate = occupancyRate(branch);
        const status = branchStatus(branch);
        return <tr key={branch.id}>
          <td><div className="branch-id"><span className="branch-icon"><Building2 size={17} /></span><span><strong>{branch.name}</strong><small>{branch.district}</small></span></div></td>
          <td><div className="occupation"><strong>{count(rate)}%</strong><progress className={status.type} aria-label={`Capacidad ocupada en ${branch.name}`} value={Math.min(rate, 100)} max={100} /><small>{branch.occupancy} / {branch.capacity}</small></div></td>
          <td><span className={`status ${status.type}`}>{status.label}</span></td>
          {edit && <td><button type="button" className="text-btn" aria-label={`Simular aforo en ${branch.name}`} onClick={() => edit(branch)}>Simular</button></td>}
        </tr>;
      })}</tbody>
    </table>
  </div>;
}

function OccupancyDialog({ branch, save, close }: { branch: Branch; save: (occupancy: number) => void; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
  }, []);
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = Number(new FormData(event.currentTarget).get('occupancy'));
    dialog.current?.close();
    save(value);
  }
  return <dialog ref={dialog} onClose={close} className="occupancy-dialog" aria-labelledby="occupancy-title">
    <div className="modal-heading"><span className="feature-icon"><Clapperboard size={21} /></span><button className="icon-btn" type="button" onClick={() => dialog.current?.close()} aria-label="Cerrar"><X size={22} /></button></div>
    <h2 id="occupancy-title">Simular aforo</h2>
    <p>{branch.name} admite hasta {branch.capacity} personas.</p>
    <form onSubmit={submit}>
      <label htmlFor="people">Personas en la sede</label>
      <input id="people" name="occupancy" type="number" defaultValue={branch.occupancy} min={0} max={100000} step={1} required autoFocus />
      <div className="modal-actions"><button className="secondary" type="button" onClick={() => dialog.current?.close()}>Cancelar</button><button className="primary" type="submit">Aplicar simulación</button></div>
    </form>
  </dialog>;
}

function AssignmentPanel({ branches }: { branches: Branch[] }) {
  const [selected, setSelected] = useState(workers.map(worker => worker.id));
  const [result, setResult] = useState<Assignment[] | null>(null);
  const vacancies = branches.reduce((total, branch) => total + Math.max(0, branch.target - branch.staff), 0);
  return <div className="assignment-grid">
    <Card title="Personal disponible" subtitle={`${selected.length} seleccionados · ${vacancies} vacantes por cubrir`}>
      <div className="worker-list">{workers.map(worker => <label key={worker.id} className="worker">
        <span className="branch-icon"><UsersRound size={17} /></span><span>{worker.id}</span><input type="checkbox" checked={selected.includes(worker.id)} onChange={event => {
          const checked = event.target.checked;
          setSelected(current => checked ? [...current, worker.id] : current.filter(id => id !== worker.id));
          setResult(null);
        }} />
      </label>)}</div>
      <button type="button" className="primary assignment-action" disabled={!selected.length} onClick={() => setResult(assignStaff(branches, selected))}><Sparkles size={18} /> Calcular propuesta</button>
    </Card>
    <Card title="Propuesta de cobertura" subtitle="Optimización por vacantes y tiempo de traslado">
      {result?.length ? <div aria-live="polite"><div className="assignment-total"><strong>{result.length}</strong> vacantes cubiertas <span>·</span> {result.reduce((total, item) => total + item.minutes, 0)} min de traslado</div>
        <div className="table-scroll"><table><thead><tr><th>Colaborador</th><th>Sede</th><th>Traslado</th></tr></thead><tbody>{result.map(item =>
          <tr key={item.worker}><td>{item.worker}</td><td>{item.branch}</td><td>{item.minutes} min</td></tr>)}</tbody></table></div>
      </div> : <div className="empty" aria-live="polite"><span className="feature-icon"><Network size={23} /></span><strong>{result ? 'Sin vacantes compatibles' : 'Aún no hay una propuesta'}</strong><p>{result ? 'Revisa el personal seleccionado y los cupos de las sedes.' : 'Selecciona al personal disponible y calcula la distribución.'}</p></div>}
    </Card>
  </div>;
}

function Dashboard({ exit }: { exit: () => void }) {
  const [section, setSection] = useState<Section>('inicio');
  const [organizationId, setOrganization] = useState<OrganizationId>('ande');
  const [allBranches, setAllBranches] = useState(initialBranches);
  const [period, setPeriod] = useState<Period>('8 semanas');
  const [activeBranch, setActiveBranch] = useState<Branch | null>(null);
  const [message, setMessage] = useState('');
  const [menu, setMenu] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, [section]);
  const org = organizations.find(item => item.id === organizationId)!;
  const branches = allBranches[organizationId];
  const series = demandSeries(organizationId, period);
  const expected = series.reduce((total, point) => total + point.expected, 0);
  const reference = series.reduce((total, point) => total + point.previous, 0);
  const variation = Math.round((expected - reference) / reference * 100);
  const full = branches.filter(branch => branch.occupancy >= branch.capacity).length;
  const vacancies = branches.reduce((total, branch) => total + Math.max(0, branch.target - branch.staff), 0);
  function navigate(next: Section) {
    setMenu(false);
    setMessage('');
    setSection(next);
  }
  function save(occupancy: number) {
    if (!activeBranch) return;
    setAllBranches(current => ({
      ...current,
      [organizationId]: current[organizationId].map(branch => branch.id === activeBranch.id ? { ...branch, occupancy } : branch),
    }));
    setMessage(`Aforo simulado en ${activeBranch.name}: ${occupancy} personas.`);
    setActiveBranch(null);
  }
  const page = sections.find(item => item.id === section)!;
  return <div className="workspace">
    <aside id="dashboard-sidebar" className={`sidebar ${menu ? 'sidebar-open' : ''}`} aria-label="Panel lateral">
      <div className="sidebar-brand"><Brand /></div>
      <label className="org-switch"><span className="org-avatar">{org.initials}</span><span className="org-copy"><span className="org-label">Organización</span><strong>{org.name}</strong></span><ChevronDown size={16} aria-hidden="true" />
        <select aria-label="Organización" value={org.id} onChange={event => {
          setOrganization(event.target.value as OrganizationId);
          setMessage('');
          setMenu(false);
        }}>{organizations.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select>
      </label>
      <nav className="section-nav" aria-label="Navegación del panel">
        {sections.map(({ id, label, icon: Icon }) => <button type="button" key={id} aria-current={id === section ? 'page' : undefined} onClick={() => navigate(id)}><Icon size={19} /><span>{label}</span></button>)}
      </nav>
      <button type="button" className="leave" onClick={exit}><LogOut size={19} /> Salir del panel</button>
    </aside>
    <div className="workspace-main">
      <header className="topbar"><div className="flex items-center gap-3">
        <button type="button" className="icon-btn menu-toggle" aria-label={menu ? 'Cerrar navegación' : 'Abrir navegación'} aria-expanded={menu} aria-controls="dashboard-sidebar" onClick={() => setMenu(current => !current)}>{menu ? <X size={22} /> : <Menu size={22} />}</button>
        <span>Centro de operaciones</span></div><DemoLabel /></header>
      <main className="dashboard-content">
        <header className="page-heading"><div><h1 ref={heading} tabIndex={-1}>{section === 'inicio' ? 'Resumen comercial' : page.label}</h1>
          <p>{section === 'inicio' ? `Vista general de la operación de ${org.name}.` : org.name}</p></div>
          {section === 'inicio' && <span className="date-stamp"><CalendarDays size={17} /> Escenario de diciembre 2026</span>}
        </header>
        {section === 'inicio' && <>
          <section className="dashboard-banner">
            <div className="dashboard-banner-photo" aria-hidden="true" />
            <div><p className="eyebrow light"><Sparkles size={14} /> Planificación comercial</p><h2>Demanda y aforo en una sola vista</h2>
              <button className="banner-link" type="button" onClick={() => navigate('demanda')}>Ver demanda de crédito</button></div>
          </section>
          <div className="metrics">
            {[
              { icon: UsersRound, value: count(org.active), label: 'Clientes en cartera', detail: 'Cohorte de demostración', color: 'blue' },
              { icon: BarChart3, value: count(expected), label: 'Solicitudes estimadas', detail: `+${variation}% frente a la referencia`, color: 'violet' },
              { icon: Gauge, value: `${full} de ${branches.length}`, label: 'Sedes al límite de aforo', detail: 'Según el aforo simulado', color: 'orange' },
              { icon: Network, value: count(vacancies), label: 'Vacantes operativas', detail: 'Cupos sin cubrir', color: 'green' },
            ].map(({ icon: Icon, value, label, detail, color }) => <article className="metric" key={label}><span className={`metric-icon ${color}`}><Icon size={19} /></span><p>{label}</p><strong>{value}</strong><small>{detail}</small></article>)}
          </div>
          <div className="overview-grid">
            <DemandChart key={organizationId} organization={organizationId} period={period} setPeriod={setPeriod} />
            <Card title="Ocupación por sede" subtitle="Sedes con mayor ocupación" action={<button type="button" className="text-btn" onClick={() => navigate('sedes')}>Ver sedes</button>}>
              <BranchTable branches={[...branches].sort((a, b) => occupancyRate(b) - occupancyRate(a)).slice(0, 3)} />
            </Card>
          </div>
        </>}
        {section === 'demanda' && <div className="demand-grid">
          <DemandChart key={organizationId} organization={organizationId} period={period} setPeriod={setPeriod} />
          <Card title="Detalle de la proyección" subtitle={period}>
            <div className="projection-values"><div><span>Solicitudes estimadas</span><strong>{count(expected)}</strong></div><div><span>Solicitudes de referencia</span><strong>{count(reference)}</strong></div>
              <div><span>Variación estimada</span><strong className="trend">{variation >= 0 ? <ArrowUpRight size={22} /> : <ArrowDownRight size={22} />}{variation}%</strong></div></div>
            <div className="info-box"><CircleHelp size={19} /><span>La demo muestra una proyección sintética. El modelo del entorno operativo se ejecuta en Amazon SageMaker.</span></div>
          </Card>
        </div>}
        {section === 'sedes' && <><div className="notice" role="status">{message}</div><Card title="Aforo por sede" subtitle={`${branches.length} sedes · observaciones de ticketería simuladas`}>
          <BranchTable branches={branches} edit={setActiveBranch} />
        </Card></>}
        {section === 'personal' && <AssignmentPanel key={organizationId} branches={branches} />}
        <footer className="dashboard-footer"><span>BLB</span><span>Datos sintéticos · Data League 2026</span></footer>
      </main>
    </div>
    {activeBranch && <OccupancyDialog branch={activeBranch} save={save} close={() => setActiveBranch(null)} />}
  </div>;
}

export function App() {
  const [entered, setEntered] = useState(false);
  return entered ? <Dashboard exit={() => { setEntered(false); window.scrollTo(0, 0); }} /> : <Landing enter={() => { setEntered(true); window.scrollTo(0, 0); }} />;
}
