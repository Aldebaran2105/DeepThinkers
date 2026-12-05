"""Run independent OpenCode research rounds over aggregate-only context."""
import argparse
import contextlib
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid

from loop_watch import audit
from supervisor_experiments import JOBS

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'reports/autonomous_final_loop'
RUNS = ROOT/'experiments/autonomous_final_loop/supervisor'
LIMA = timezone(timedelta(hours=-5))
CUTOFF = datetime(2026,12,4,16,59,tzinfo=LIMA)
CONTEXT = ('Reto 3: conteos agregados MAE, cuatro cortes etiquetados y cinco folds históricos '
           'reutilizados. Referencia EBM+RFF acotada 122.80 rolling, 179.63 embargo, 17.30 normal. '
           'RFF por fuente y segmentos, ELSA, GMNet, puente proximal, duración calendario, '
           'encoder contrastivo, placebo, proyección por tarjeta, redondeo exacto y cota de shock '
           'invisible de una decisión ya investigados. No Kaggle, datos externos, septiembre, '
           'ajuste arbitrario de prevalencia ni exportaciones. Las simulaciones no son validación privada.')
TRANSIENT = ('429','503','502','timeout','econnreset','temporar','overloaded')


def now():
    return datetime.now(LIMA)


def atomic(path, text):
    temp = path.with_name(path.name+'.tmp')
    temp.write_text(text, encoding='utf-8')
    temp.replace(path)


@contextlib.contextmanager
def lock(path):
    with path.open('a+b') as f:
        if not f.tell():
            f.write(b'0'); f.flush()
        f.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as e:
            raise SystemExit('Ya hay un supervisor activo') from e
        yield


def executable():
    path=shutil.which('opencode.exe') or shutil.which('opencode')
    if not path:
        raise RuntimeError('OpenCode no está en PATH')
    path=Path(path)
    if os.name=='nt' and path.suffix.lower()!='.exe':
        path=path.parent/'node_modules/@opencode/cli/bin/opencode.exe'
        if not path.is_file():
            raise RuntimeError('No se halló el ejecutable nativo del shim npm')
    return str(path)


def stop_tree(p):
    if os.name=='nt':
        subprocess.run(['taskkill','/PID',str(p.pid),'/T','/F'],stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL,timeout=10,check=False)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(p.pid,signal.SIGKILL)
    if p.poll() is None:
        p.kill()
    p.wait(timeout=10)


def agent_result(path, allowed, review):
    events=[]
    for line in path.read_text(encoding='utf-8',errors='replace').splitlines():
        try:
            item=json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item,dict): events.append(item)
    if any(e.get('type')=='tool_use' for e in events):
        raise ValueError('Intento de usar herramientas en una ronda de solo agregados')
    for event in events:
        if event.get('type')=='error':
            if any(t in json.dumps(event).lower() for t in TRANSIENT):
                raise TimeoutError('Error transitorio informado en el flujo JSON de la CLI')
            raise ValueError('La CLI informó un error; revisar log local')
    ids={e['sessionID'] for e in events if e.get('sessionID')}
    if len(ids)!=1:
        raise ValueError('No se confirmó una única sesión independiente')
    text=''.join(e.get('part',{}).get('text','') for e in events if e.get('type')=='text').strip()
    if text.startswith('```') and text.endswith('```'):
        text=text.split('\n',1)[1].rsplit('```',1)[0].strip()
    obj=json.loads(text)
    choices={'review'} if review else set(allowed)|{'review'}
    if (not isinstance(obj,dict) or obj.get('job') not in choices or
            not isinstance(obj.get('reason'),str) or not obj['reason'].strip() or len(obj['reason'])>1500):
        raise ValueError('Respuesta fuera del protocolo')
    return ids.pop(),obj


class Supervisor:
    def __init__(self,args,run):
        self.args=args; self.run=run; self.start=time.monotonic(); self.started=now().isoformat()
        self.iteration=0; self.calls=0; self.next='Elegir primera hipótesis'; self.agent_pid=None
        self.worker_pid=None; self.experiment=None; self.results={}; self.sessions=[]
        self.cli=executable()

    def status(self,state,reason=''):
        row=dict(state=state,reason=reason,pid=os.getpid(),agent_pid=self.agent_pid,worker_pid=self.worker_pid,
                 iteration=self.iteration,experiment=self.experiment,elapsed_s=round(time.monotonic()-self.start,1),
                 started_lima=self.started,updated_lima=now().isoformat(),cutoff_lima=CUTOFF.isoformat(),
                 calls=self.calls,max_calls=self.args.max_calls,latest_improvement=None,champion='ebm_cap',
                 next_hypothesis=self.next,resources={'cpu_threads':2,'gpu':'unused','active_children':int(bool(self.agent_pid or self.worker_pid))},
                 sessions=self.sessions,completed=self.results,run=self.run.relative_to(ROOT).as_posix())
        atomic(BASE/'supervisor_checkpoint.json',json.dumps(row,ensure_ascii=False,indent=2))
        atomic(BASE/'LIVE_STATUS.md',f'# Supervisor de investigación\n\n- Estado: **{state}**. {reason}\n'
               f'- Lima: {row["updated_lima"]}; corte {CUTOFF.isoformat()}.\n'
               f'- PID supervisor: {row["pid"]}; agente: {self.agent_pid}; ejecutor: {self.worker_pid}.\n'
               f'- Iteración: {self.iteration}; experimento: {self.experiment}; acumulado: {row["elapsed_s"]} s.\n'
               f'- OpenCode: {self.calls}/{self.args.max_calls} invocaciones; CPU máximo 2 hilos de cómputo configurados; GPU no usada.\n'
               f'- Siguiente: {self.next}.\n- Champion: EBM + mediana RFF acotada; sin mejora promovida.\n'
               f'- Resultados terminados: {", ".join(self.results) or "ninguno"}.\n- [Checkpoint](supervisor_checkpoint.json).\n')

    def log(self,event,**values):
        with (self.run/'events.jsonl').open('a',encoding='utf-8') as f:
            f.write(json.dumps(dict(event=event,time_lima=now().isoformat(),iteration=self.iteration,**values),ensure_ascii=False)+'\n')

    def check(self):
        if (BASE/'STOP_REQUESTED').exists(): raise InterruptedError('STOP_REQUESTED')
        if now()>=CUTOFF or time.monotonic()-self.start>=self.args.minutes*60:
            raise InterruptedError('Límite horario o de tiempo alcanzado')

    def child(self,cmd,cwd,prefix,state,timeout,env=None):
        self.check(); deadline=time.monotonic()+timeout
        out=prefix.with_suffix('.out'); err=prefix.with_suffix('.err')
        with out.open('wb') as fo,err.open('wb') as fe:
            p=subprocess.Popen(cmd,cwd=cwd,stdin=subprocess.DEVNULL,stdout=fo,stderr=fe,env=env,
                               start_new_session=os.name!='nt',creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=='nt' else 0)
            try:
                self.agent_pid=p.pid if state=='research_active' else None
                self.worker_pid=p.pid if state!='research_active' else None
                self.status(state); self.log('child_start',state=state,pid=p.pid)
                refresh=time.monotonic()+15
                while p.poll() is None:
                    self.check()
                    if time.monotonic()>=deadline or out.stat().st_size+err.stat().st_size>2_000_000:
                        raise TimeoutError('Límite de tiempo o de salida de la ronda')
                    if time.monotonic()>=refresh:
                        self.status(state); refresh=time.monotonic()+15
                    time.sleep(.5)
                self.log('child_exit',pid=p.pid,code=p.returncode)
                return p.returncode,out,err
            finally:
                if p.poll() is None: stop_tree(p)
                self.agent_pid=self.worker_pid=None

    def agent(self,allowed,review):
        prompt=(CONTEXT+'\n'+ ('Revisión científica final independiente: busca falsaciones y nuevas hipótesis; '
                 'distingue falta de señal de falta de un runner autorizado. Usa job review. ' if review else
                 'Elige un trabajo no ejecutado y justifica qué falsaría su hipótesis; si ninguno tiene sentido usa review. ')
                 +'No uses herramientas. Devuelve exclusivamente JSON con job y reason (máximo 900 caracteres). '
                 +'Opciones: '+json.dumps(allowed)+'\nResultados agregados verificados: '+json.dumps(self.results))
        # The final review is a new session, as are retries; no session continuation flags.
        for retry in range(self.args.retries+1):
            self.check()
            if self.calls>=self.args.max_calls: raise InterruptedError('Presupuesto de invocaciones agotado')
            self.calls+=1
            with tempfile.TemporaryDirectory(prefix='dt-research-',dir=self.args.sandbox) as tmp:
                cwd=Path(tmp)
                (cwd/'opencode.json').write_text(json.dumps({'policies':[{'action':'tool.use','resource':'*','effect':'deny'}],
                    'permissions':[{'action':'*','resource':'*','effect':'deny'}]}),encoding='utf-8')
                try:
                    code,out,err=self.child([self.cli,'run','--standalone','--model',self.args.model,'--agent',self.args.agent,
                                       '--format','json','--title',f'DeepThinkers ronda {self.iteration}',prompt],cwd,
                                      self.run/f'call-{self.calls:02}','research_active',self.args.agent_seconds)
                    if code:
                        detail=(err.read_text(encoding='utf-8',errors='replace')+out.read_text(encoding='utf-8',errors='replace')).lower()
                        if any(t in detail for t in TRANSIENT):
                            raise TimeoutError(f'CLI transitoria, código {code}')
                        raise RuntimeError(f'La CLI terminó con código {code}; ver logs locales')
                    session,obj=agent_result(out,allowed,review)
                    if session in self.sessions: raise ValueError('ID de sesión repetido')
                    self.sessions.append(session); self.log('agent_result',session=session,result=obj)
                    return obj
                except TimeoutError as e:
                    self.log('transient_error',message=str(e),retry=retry)
                    if retry==self.args.retries: raise
                    for _ in range(4*(retry+1)):
                        self.check(); time.sleep(.5)

    def loop(self):
        for job in JOBS:
            old=sorted(RUNS.glob(f'*/{job}/result.json'),key=lambda p:p.stat().st_mtime)
            if old and not self.args.fresh:
                self.results[job]=json.loads(old[-1].read_text(encoding='utf-8'))
        try:
            while True:
                self.check()
                if audit(): raise RuntimeError('Huellas congeladas alteradas')
                self.iteration+=1
                allowed={k:v for k,v in JOBS.items() if k not in self.results}
                self.next=' / '.join(allowed) or 'revisión científica independiente'
                final=not allowed or self.calls>=self.args.max_calls-1
                choice=self.agent(allowed,review=final)
                if choice['job']=='review':
                    if not final:
                        self.iteration+=1
                        self.next='revisión científica independiente'
                        choice=self.agent(allowed,review=True)
                    self.log('independent_review',summary=choice['reason'],unused_jobs=list(allowed))
                    self.next='ningún experimento registrado pendiente' if not allowed else 'revisar propuestas antes de registrar otra ejecución'
                    self.status('review_complete_queue_exhausted' if not allowed else 'review_complete_no_job_selected',choice['reason'])
                    break
                self.experiment=choice['job']; dest=self.run/self.experiment
                env=os.environ|{'PYTHONPATH':str(ROOT/'src'),'OMP_NUM_THREADS':'2','OPENBLAS_NUM_THREADS':'2','MKL_NUM_THREADS':'2'}
                phase='training_active' if self.experiment=='view_jackknife' else 'experiment_active'
                code,_,_=self.child([sys.executable,str(ROOT/'scripts/supervisor_experiments.py'),self.experiment,str(dest)],ROOT,
                                    self.run/self.experiment,phase,self.args.experiment_seconds,env)
                if code: raise RuntimeError(f'Experimento {self.experiment} falló: código {code}')
                self.results[self.experiment]=json.loads((dest/'result.json').read_text(encoding='utf-8'))
                self.log('experiment_result',experiment=self.experiment,result=self.results[self.experiment])
                self.experiment=None
                self.status('research_active','Resultado guardado; preparando nueva sesión independiente.')
        except (KeyboardInterrupt,InterruptedError) as e:
            self.log('stopped',reason=str(e) or 'Ctrl+C'); self.status('stopped',str(e) or 'Ctrl+C')
        except (OSError,RuntimeError,ValueError,TimeoutError) as e:
            self.log('technical_block',reason=str(e)); self.status('technical_block',str(e)); return 1
        return 0


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model',default='openai/gpt-6.2-sol'); p.add_argument('--agent',default='build')
    p.add_argument('--minutes',type=int,default=25); p.add_argument('--max-calls',type=int,default=5)
    p.add_argument('--agent-seconds',type=int,default=120); p.add_argument('--experiment-seconds',type=int,default=900)
    p.add_argument('--retries',type=int,choices=range(3),default=1); p.add_argument('--fresh',action='store_true')
    args=p.parse_args()
    if min(args.minutes,args.agent_seconds,args.experiment_seconds)<1 or args.max_calls<3:
        p.error('Límites positivos; mínimo tres invocaciones incluyendo revisión final')
    args.sandbox=Path(os.environ.get('LOCALAPPDATA',tempfile.gettempdir()))/'Temp/opencode' if os.name=='nt' else Path(tempfile.gettempdir())
    args.sandbox.mkdir(parents=True,exist_ok=True)
    with lock(BASE/'supervisor.lock'):
        run=RUNS/(now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]); run.mkdir(parents=True)
        supervisor=Supervisor(args,run)
        return supervisor.loop()


if __name__=='__main__':
    if '--v1' in sys.argv[1:]:
        sys.argv.remove('--v1')
        raise SystemExit(main())
    from research_supervisor_v2 import main as run_v2
    raise SystemExit(run_v2())
