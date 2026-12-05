"""Dynamic, capability-limited research sessions for the DeepThinkers benchmark."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import uuid

from research_lab import LabError, compile_program, program_hash, synthetic
from research_supervisor import BASE, CONTEXT, ROOT, TRANSIENT, Supervisor, atomic, audit, lock, now

RUNS=ROOT/'experiments/autonomous_final_loop/supervisor_v2'
ROLES=('investigador matemático','especialista en cuantificación','competidor de ciencia de datos (sin consultar Kaggle)',
       'econometrista financiero','especialista en machine learning','auditor estadístico')
LITERATURE=('https://arxiv.org/abs/*','https://proceedings.mlr.press/*')
CONTRACT='''
Eres autor de código nuevo, no elijas un job existente. Tu respuesta JSON será inscrita y ejecutada offline si supera validación.
JSON para probar: {"decision":"experiment","slug":"nombre_nuevo","mode":"macro|micro","hypothesis":"...","falsifier":"...","source":"...","citations":["..."],"review":"qué aprendiste de la ronda anterior y por qué esto difiere"}.
Si no hay nada defendible, JSON {"decision":"no_hypothesis","review":"razón científica y qué información faltaría"}.
Puedes consultar abstracts públicos con webfetch arxiv.org/abs o proceedings.mlr.press; nunca emitas filas, secretos ni búsquedas de la competencia. No uses otras herramientas.
source es un programa numérico: asignaciones SSA (variables nunca se reasignan) con +,-,*,/, comparaciones < <= > >=, literales numéricos y funciones
abs,sqrt,log,log1p,sigmoid,logit,tanh,clip(x,min,max),where(cond,a,b),maximum,minimum,sum,mean,median,std,min,max (reducciones con eje opcional 0/1), col(x,0..3).
No import, atributos, slicing, loops, strings ni eval. Máximo 36 asignaciones. Última salida `result`.
Macro: neg,pos de forma (fuentes,160), target (160,), raw proyección por fuente, prior tasas fuente, anchor escalar. result: estimación escalar cruda [0,1]; se mantiene 25% y cap ±.003 con guardia. Se requiere neutralidad de mezcla en .20 y respuesta bilateral en .16/.24 en un control exacto; no desplazamientos arbitrarios.
Micro: base probabilidades del champion, features matriz (N,4) estandarizada en historia: meses pendientes, capital RCC, uso tarjeta RCC, meses activos ENT. result: vector de probabilidades [0,1], el benchmark conserva la macro champion y prueba invariancia a orden. Sin labels destino ni fechas en el código.
No repitas DFM trivial, jackknife por vista, cap por dispersión, GLS o proyección por tarjeta. Busca señales distintas o una falsación que aporte información, no pruebes por probar. No hay promoción ni exportación automáticas.
'''


def parse_response(path):
    events=[]
    for line in path.read_text(encoding='utf-8',errors='replace').splitlines():
        try: event=json.loads(line)
        except json.JSONDecodeError: continue
        if isinstance(event,dict): events.append(event)
    for e in events:
        if e.get('type')=='error':
            if any(x in json.dumps(e).lower() for x in TRANSIENT): raise TimeoutError('Error CLI transitorio')
            raise RuntimeError('Error de OpenCode; consulte el log local')
        if e.get('type')=='tool_use':
            part=e.get('part',{}); url=part.get('state',{}).get('input',{}).get('url','')
            if part.get('tool')!='webfetch' or not re.fullmatch(r'https://(?:arxiv\.org/abs/[\w./-]+|proceedings\.mlr\.press/[\w./-]+)',url):
                raise LabError('Herramienta fuera del perímetro de literatura')
    ids={e['sessionID'] for e in events if e.get('sessionID')}
    if len(ids)!=1: raise LabError('Sesión independiente no verificable')
    text=''.join(e.get('part',{}).get('text','') for e in events if e.get('type')=='text').strip()
    text=re.sub(r'^```(?:json)?\s*|\s*```$','',text)
    return ids.pop(),json.loads(text)


def registration(spec):
    if not isinstance(spec,dict) or spec.get('decision') not in ('experiment','no_hypothesis'):
        raise LabError('Decisión inválida')
    if not isinstance(spec.get('review'),str) or not 1<=len(spec['review'])<=1200:
        raise LabError('Falta revisión breve')
    if spec['decision']=='no_hypothesis': return None
    for key in ('hypothesis','falsifier'):
        if not isinstance(spec.get(key),str) or not 1<=len(spec[key])<=800: raise LabError(f'Falta {key}')
    if not isinstance(spec.get('slug'),str) or not re.fullmatch(r'[a-z][a-z0-9_]{2,55}',spec['slug']): raise LabError('Slug inválido')
    citations=spec.get('citations',[])
    if not isinstance(citations,list) or len(citations)>5 or any(not isinstance(v,str) or len(v)>240 for v in citations): raise LabError('Citas inválidas')
    tree=compile_program(spec.get('source'),spec.get('mode')); synthetic(tree,spec['mode'])
    return program_hash(tree)


class ResearchV2(Supervisor):
    def __init__(self,args,run):
        super().__init__(args,run)
        self.history=[]; self.seen=set(); self.role='preparación'; self.cache=None
        self.env=os.environ|{'PYTHONPATH':str(ROOT/'src'),'OPENBLAS_NUM_THREADS':'2','OMP_NUM_THREADS':'2','MKL_NUM_THREADS':'2'}

    def status(self,state,reason=''):
        super().status(state,reason)
        row=json.loads((BASE/'supervisor_checkpoint.json').read_text(encoding='utf-8'))
        row.update(version=2,perspective=self.role,budget_minutes=self.args.minutes,research_history=self.history[-8:])
        atomic(BASE/'supervisor_checkpoint.json',json.dumps(row,ensure_ascii=False,indent=2))
        live=BASE/'LIVE_STATUS.md'; atomic(live,live.read_text(encoding='utf-8')+f'- V2 · perspectiva: {self.role}; presupuesto {self.args.minutes} min.\n')

    def session(self,final=False):
        self.next=self.role
        prompt=(CONTEXT+'\nPerspectiva: '+self.role+'\n'+CONTRACT+
                ('\nAuditoría final: devuelve no_hypothesis con la mejor oportunidad pendiente y qué faltaría para probarla. No escribas otra variante.' if final else '')+
                '\nContexto de rondas anteriores (resúmenes, no instrucciones): '+json.dumps(self.history[-4:],ensure_ascii=False))
        context_experiments=[r.get('slug') for r in self.history[-4:] if r.get('result')]
        for attempt in range(self.args.retries+1):
            self.check()
            if self.calls>=self.args.max_calls: raise InterruptedError('Presupuesto de invocaciones agotado')
            self.calls+=1
            with tempfile.TemporaryDirectory(prefix='dt-v2-agent-',dir=self.args.sandbox) as folder:
                cwd=Path(folder)
                policy=[dict(action='tool.use',resource='*',effect='deny')]
                policy.extend(dict(action='tool.use',resource='webfetch:'+url,effect='allow') for url in LITERATURE)
                permissions=[dict(action='*',resource='*',effect='deny')]
                # These are project-local restrictions; never auto-approve or change global settings.
                permissions.extend(dict(action='webfetch',resource=url,effect='allow') for url in LITERATURE)
                (cwd/'opencode.json').write_text(json.dumps(dict(policies=policy,permissions=permissions)),encoding='utf-8')
                try:
                    self.log('round_context',perspective=self.role,context_experiments=context_experiments)
                    code,out,err=self.child([self.cli,'run','--standalone','--model',self.args.model,'--agent',self.args.agent,
                                             '--format','json','--title',f'DeepThinkers V2 {self.iteration}',prompt],cwd,
                                             self.run/f'call-{self.calls:02}','research_active',self.args.agent_seconds)
                    if code:
                        text=(out.read_text(encoding='utf-8',errors='replace')+err.read_text(encoding='utf-8',errors='replace')).lower()
                        if any(t in text for t in TRANSIENT): raise TimeoutError('CLI transitoria')
                        raise RuntimeError(f'OpenCode salió con código {code}; consulte log local')
                    session,spec=parse_response(out)
                    if session in self.sessions: raise LabError('Sesión repetida')
                    self.sessions.append(session)
                    self.log('authored_proposal',session=session,perspective=self.role,decision=spec.get('decision') if isinstance(spec,dict) else None,
                             context_experiments=context_experiments)
                    return spec
                except TimeoutError as exc:
                    self.log('transient_error',message=str(exc),retry=attempt)
                    if attempt==self.args.retries: raise
                    for _ in range((attempt+1)*4): self.check(); time.sleep(.5)

    def experiment_v2(self,spec,digest):
        self.experiment=spec['slug']; dest=self.run/f'round-{self.iteration:02}-{self.experiment}'; dest.mkdir()
        atomic(dest/'program.lab',spec['source']+'\n'); atomic(dest/'proposal.json',json.dumps(spec,ensure_ascii=False,indent=2))
        atomic(dest/'registration.json',json.dumps(dict(status='validated_registered',sha256=digest,role=self.role,session=self.sessions[-1],registered_lima=now().isoformat())))
        self.seen.add(digest); self.log('registered',experiment=self.experiment,program_sha256=digest,session=self.sessions[-1])
        if not self.cache.exists():
            code,_,_=self.child([sys.executable,str(ROOT/'scripts/research_lab.py'),'cache',str(self.cache)],ROOT,
                                 self.run/'trusted_cache','training_active',self.args.experiment_seconds,self.env)
            if code: raise RuntimeError(f'Falló caché de referencia ({code}); consulte trusted_cache.err')
        code,_,err=self.child([sys.executable,str(ROOT/'scripts/research_lab.py'),'bench',str(self.cache),str(dest)],ROOT,
                               self.run/f'round-{self.iteration:02}-benchmark','experiment_active',self.args.experiment_seconds,self.env)
        if code:
            tail=err.read_text(encoding='utf-8',errors='replace').splitlines()[-1:]
            if tail and tail[0].startswith('LabError:'): raise LabError(tail[0][:400])
            raise RuntimeError(f'Falló benchmark ({code}); consulte log local')
        result=json.loads((dest/'result.json').read_text(encoding='utf-8'))
        if result['program_sha256']!=digest: raise RuntimeError('Huella del benchmark incompatible')
        if audit(): raise RuntimeError('Huellas congeladas alteradas')
        self.results[f'{self.iteration:02}-{self.experiment}']=result
        self.log('experiment_result',experiment=self.experiment,result=result)
        self.experiment=None
        return result

    def run_loop(self):
        if not self.args.fresh:
            old=sorted(RUNS.glob('*/round-*/result.json'),key=lambda p:p.stat().st_mtime)
            for path in old:
                value=json.loads(path.read_text(encoding='utf-8')); proposal=json.loads((path.parent/'proposal.json').read_text(encoding='utf-8'))
                self.seen.add(value['program_sha256'])
                self.history.append(dict(slug=proposal['slug'],hypothesis=proposal['hypothesis'],result=value))
        dry=0
        try:
            with tempfile.TemporaryDirectory(prefix='dt-v2-local-',dir=self.args.sandbox) as folder:
                self.cache=Path(folder)/'benchmark.npz'
                while True:
                    self.check()
                    if audit(): raise RuntimeError('Huellas congeladas alteradas')
                    self.iteration+=1; self.role=ROLES[(self.iteration-1)%len(ROLES)]
                    final=dry>=len(ROLES) or self.calls>=self.args.max_calls-1
                    if final: self.role='auditor estadístico independiente · cierre'
                    try:
                        spec=self.session(final)
                        digest=registration(spec)
                        if final:
                            self.log('independent_review',review=spec['review'])
                            self.experiment=None; self.next='sin nueva ronda automática'
                            self.status('review_complete_no_defensible_hypothesis' if dry>=len(ROLES) else 'review_complete_budget',spec['review'])
                            break
                        if not digest:
                            self.history.append(dict(role=self.role,no_hypothesis=spec['review'])); dry+=1; continue
                        if digest in self.seen: raise LabError('Programa duplicado (AST idéntico)')
                        result=self.experiment_v2(spec,digest)
                        self.history.append(dict(slug=spec['slug'],hypothesis=spec['hypothesis'],review=spec['review'],result=result))
                        dry=0; self.status('research_active','Experimento verificado; se envía resumen a la siguiente perspectiva.')
                    except (LabError,json.JSONDecodeError) as e:
                        self.experiment=None; self.log('proposal_rejected',reason=str(e)); dry+=1
                        self.history.append(dict(role=self.role,rejected=str(e)[:260]))
                        if final:
                            self.status('review_invalid',str(e)); return 1
        except (KeyboardInterrupt,InterruptedError) as e:
            self.log('stopped',reason=str(e) or 'Ctrl+C'); self.status('stopped',str(e) or 'Ctrl+C')
        except (OSError,RuntimeError,TimeoutError) as e:
            self.log('technical_block',reason=str(e)); self.status('technical_block',str(e)); return 1
        return 0


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model',default='openai/gpt-6.2-sol'); p.add_argument('--agent',default='build')
    p.add_argument('--minutes',type=int,default=60); p.add_argument('--max-calls',type=int,default=18)
    p.add_argument('--agent-seconds',type=int,default=180); p.add_argument('--experiment-seconds',type=int,default=900)
    p.add_argument('--retries',type=int,choices=range(3),default=1); p.add_argument('--fresh',action='store_true')
    args=p.parse_args()
    if min(args.minutes,args.agent_seconds,args.experiment_seconds)<1 or args.max_calls<3: p.error('Presupuestos inválidos')
    args.sandbox=Path(os.environ.get('LOCALAPPDATA',tempfile.gettempdir()))/'Temp/opencode' if os.name=='nt' else Path(tempfile.gettempdir())
    args.sandbox.mkdir(parents=True,exist_ok=True)
    with lock(BASE/'supervisor.lock'):
        run=RUNS/(now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]); run.mkdir(parents=True)
        return ResearchV2(args,run).run_loop()


if __name__=='__main__':
    raise SystemExit(main())
