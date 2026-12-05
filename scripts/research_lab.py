"""Numerical research language and trusted historical benchmark for supervisor V2."""
import argparse
import ast
import hashlib
import json
import operator
from pathlib import Path
import sys

import numpy as np
from scipy.special import expit, logit

MACRO = set('neg pos target anchor raw prior'.split())
MICRO = set('features base'.split())
FUNCTIONS = dict(abs=np.abs, sqrt=np.sqrt, log=np.log, log1p=np.log1p, sigmoid=expit,
                 logit=logit, tanh=np.tanh, clip=np.clip, where=np.where,
                 maximum=np.maximum, minimum=np.minimum, sum=np.sum, mean=np.mean,
                 median=np.median, std=np.std, min=np.min, max=np.max, col=lambda x,i:x[:,i])
BINARY = {ast.Add:operator.add, ast.Sub:operator.sub, ast.Mult:operator.mul, ast.Div:operator.truediv}
COMPARE = {ast.Lt:operator.lt, ast.LtE:operator.le, ast.Gt:operator.gt, ast.GtE:operator.ge}
FEATURES = ('MESES_PENDIENTES_MAX','SALCAP_TOT_RCC','MTOUSO_TARJETA_RCC','NRO_MESES_ACTIVO_ENT_ULT60M')


class LabError(ValueError):
    pass


def compile_program(source, mode):
    if mode not in ('macro','micro') or not isinstance(source,str) or not 1<=len(source)<=4200:
        raise LabError('Modo o tamaño inválido')
    try:
        tree=ast.parse(source)
    except SyntaxError as exc:
        raise LabError('Sintaxis del lab inválida') from exc
    env={n:{n} for n in (MACRO if mode=='macro' else MICRO)}
    if len(tree.body)>36 or sum(1 for _ in ast.walk(tree))>480:
        raise LabError('Programa demasiado complejo')

    def validate(node):
        if isinstance(node,ast.Constant) and type(node.value) in (int,float) and abs(node.value)<=1000:
            return set()
        if isinstance(node,ast.Name) and node.id in env:
            return env[node.id]
        if isinstance(node,ast.UnaryOp) and type(node.op) in (ast.USub,ast.UAdd):
            return validate(node.operand)
        if isinstance(node,ast.BinOp) and type(node.op) in BINARY:
            return validate(node.left)|validate(node.right)
        if isinstance(node,ast.Compare) and len(node.ops)==1 and type(node.ops[0]) in COMPARE:
            return validate(node.left)|validate(node.comparators[0])
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in FUNCTIONS and not node.keywords:
            # Explicit signatures prevent arbitrary NumPy keyword/positional capabilities.
            name=node.func.id; args=node.args
            arity = (1,2) if name in {'sum','mean','median','std','min','max'} else (2,) if name in {'maximum','minimum','col'} else (3,) if name in {'clip','where'} else (1,)
            if len(args) not in arity: raise LabError('Aridad inválida')
            if len(args)==2 and name not in {'maximum','minimum'}:
                idx=args[1]
                if not isinstance(idx,ast.Constant) or type(idx.value) is not int or idx.value not in range(4 if name=='col' else 2):
                    raise LabError('Eje o columna inválidos')
            return set().union(*(validate(a) for a in args))
        raise LabError(f'Construcción no admitida: {type(node).__name__}')

    for statement in tree.body:
        if not isinstance(statement,ast.Assign) or len(statement.targets)!=1 or not isinstance(statement.targets[0],ast.Name):
            raise LabError('Solo se aceptan asignaciones numéricas simples')
        key=statement.targets[0].id
        if key in env or key in FUNCTIONS or key.startswith('_') or len(key)>40:
            raise LabError('Variable reservada o reasignada')
        env[key]=validate(statement.value)
    if not env.get('result',set()).intersection({'target','raw'} if mode=='macro' else {'features','base'}):
        raise LabError('Falta result dependiente de la señal permitida; no tasas fijas')
    return tree


def run_program(tree, inputs):
    env=dict(inputs)
    def safe(op,*args):
        shape=np.broadcast_shapes(*(np.shape(x) for x in args))
        if np.prod(shape,dtype=np.int64)>500_000: raise LabError('Operación demasiado grande')
        return op(*args)
    def evaluate(n):
        if isinstance(n,ast.Constant): return n.value
        if isinstance(n,ast.Name): return env[n.id]
        if isinstance(n,ast.UnaryOp): return (-1 if isinstance(n.op,ast.USub) else 1)*evaluate(n.operand)
        if isinstance(n,ast.BinOp): return safe(BINARY[type(n.op)],evaluate(n.left),evaluate(n.right))
        if isinstance(n,ast.Compare): return safe(COMPARE[type(n.ops[0])],evaluate(n.left),evaluate(n.comparators[0]))
        args=[evaluate(a) for a in n.args]; name=n.func.id
        if name in {'maximum','minimum','where','clip'}: return safe(FUNCTIONS[name],*args)
        return FUNCTIONS[name](*args)
    with np.errstate(all='raise',under='ignore'):
        for line in tree.body:
            try: env[line.targets[0].id]=evaluate(line.value)
            except (ValueError,TypeError,IndexError,FloatingPointError) as e: raise LabError('Programa numéricamente inválido: '+str(e)) from e
    answer=np.asarray(env['result'])
    if not np.isfinite(answer).all(): raise LabError('Resultado no finito')
    return answer


def synthetic(tree, mode):
    if mode=='macro':
        n=np.zeros((2,5)); p=np.array([[.2,.5,.1,.3,.3],[.2,.5,.1,.3,.3]])
        for a in (.2,.32):
            def scenario(r): return run_program(tree,dict(neg=n,pos=p,target=r*p[0],anchor=a,raw=np.full(2,r),prior=np.full(2,a)))
            neutral,low,high=[scenario(r) for r in (a,a-.04,a+.04)]
            if any(x.ndim!=0 or not 0<=x<=1 for x in (neutral,low,high)):
                raise LabError('Macro debe ser escalar en [0,1]')
            if abs(neutral-a)>1e-6 or not(low<neutral<high):
                raise LabError('Falla neutralidad exacta o respuesta bilateral en mezcla sintética')
    else:
        v=np.linspace(.08,.6,13); x=np.arange(52).reshape(13,4)/20
        a=run_program(tree,dict(base=v,features=x)); b=run_program(tree,dict(base=v[::-1],features=x[::-1]))
        if a.shape!=v.shape or not np.allclose(a,b[::-1]) or np.any((a<0)|(a>1)):
            raise LabError('Micro debe devolver probabilidades por fila, equivariantes al orden')
    return {'passed':True,'mode':mode}


def build_cache(path):
    from autonomous_loop import before_stop
    from max_segment import CONFIGS, DATA, DATE,Y,fit,infer,load,matrix,stress_cases
    from tadq.evaluation import splits
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))
    screen,v7,fr,views,ebm=[json.loads(p.read_text()) for p in CONFIGS]
    data,fields=load(DATA)
    if set(data[DATE].dt.strftime('%Y-%m'))!={'2025-05','2025-06','2025-07','2025-08'}:
        raise RuntimeError('La caché solo acepta los cuatro cortes históricos')
    slots=[]; bank={}
    for protocol in ('rolling','embargo'):
        for month,i,j in splits(data[DATE],protocol):
            before_stop()
            tr,va=data.loc[i],data.loc[j]; f=va.drop(columns=Y); y=va[Y].to_numpy()
            b=fit(tr,fields,v7,views['views'],ebm,fr['seed']); n=b['n']; prior=n[:,1]/n.sum(axis=1)
            def gather(frame):
                p,q=infer(b,frame,screen); x=np.column_stack(matrix(b['d'],frame))
                target=np.concatenate([m.transform(x[:,idx]).mean(0) for _,idx,m in b['mappers']]); mu=b['mu']; d=mu[:,1]-mu[:,0]
                raw=np.clip(np.sum(d*(target-mu[:,0]),axis=1)/np.maximum(np.sum(d*d,axis=1),1e-14),0,1)
                feat=x[:,[b['d']['nums'].index(c) for c in FEATURES]].astype('float32')
                return dict(neg=mu[:,0],pos=mu[:,1],target=target,raw=raw,prior=prior,anchor=q['anchor'],quality=q['quality'],base=p['ebm'],champ=p['ebm_cap'],features=feat)
            initial=gather(f); cases=[('observed',y,initial)]
            for name,fx,yy,_,_ in stress_cases(va,y,initial['champ'],fields,fr['seed']):
                if name in ('low_demand','shock_intercept'): cases.append((name,yy,initial))
                if name in ('mask6_exact','covariate_mix'): cases.append((name,yy,gather(fx.drop(columns=Y))))
            for name,yy,item in cases:
                idx=len(slots); slots.append((protocol,month,name))
                for k,v in item.items(): bank[f'{idx}_{k}']=v
                bank[f'{idx}_y']=yy
            print(protocol,month,flush=True)
    np.savez(path,keys=np.array(slots),seeds=np.array(fr['partition_seeds']),**bank)


def add_result(path, folds):
    import pandas as pd
    m=pd.DataFrame(folds); m.to_csv(path/'folds.csv',index=False)
    d=m[m.scenario.eq('observed')]; roll=d[d.protocol.eq('rolling')]
    summary={k:round(float(v.delta.mean()),6) for k,v in {'rolling':roll,'embargo':d[d.protocol.eq('embargo')],
                  'normal':roll[~roll.month.eq('2025-07')],'shock':roll[roll.month.eq('2025-07')]}.items()}
    return {'delta_mae':summary,'delta_mae14':m.groupby('scenario').delta14.mean().round(5).to_dict(),
            'non_july_improved':int((d[(~d.month.eq('2025-07'))].delta<-.5).sum()),
            'oracle_delta':round(float(d.oracle_delta.mean()),6),'retrospective':True}


def benchmark(cache, dest):
    from attack_research import panel
    from tadq.evaluation import aggregate, partitions, reconcile
    spec=json.loads((dest/'proposal.json').read_text(encoding='utf-8'))
    registered=json.loads((dest/'registration.json').read_text(encoding='utf-8'))
    source=(dest/'program.lab').read_text(encoding='utf-8')
    tree=compile_program(source.rstrip('\n'),spec['mode']); mode=spec['mode']
    if source.rstrip('\n')!=spec['source'].rstrip('\n') or registered['sha256']!=program_hash(tree):
        raise RuntimeError('El código no coincide con el registro anterior al benchmark')
    check=synthetic(tree,mode); rows=[]; archive=json.loads(Path('configs/final_predictive_attack/research.json').read_text())
    with np.load(cache,allow_pickle=False) as z:
        for i,(protocol,month,scenario) in enumerate(z['keys']):
            get=lambda n:z[f'{i}_{n}']; p=get('champ'); y=get('y'); weight=float(get('quality'))
            q=p.copy()
            if weight and mode=='macro':
                inp={k:get(k) for k in MACRO}; val=run_program(tree,inp)
                if val.ndim!=0 or not 0<=val<=1: raise LabError('Estimación macro fuera del contrato')
                a=float(inp['anchor']); r=a+weight*np.clip(.25*(float(val)-a),-.003,.003)
                q=reconcile(get('base'),r,1)
            if weight and mode=='micro':
                q=run_program(tree,{k:(p if k=='base' else get(k)) for k in MICRO})
                if q.shape!=p.shape or np.any((q<0)|(q>1)): raise LabError('Probabilidades micro inválidas')
                q=reconcile(q,float(p.mean()),1)
            parts=list(partitions(len(p),20,z['seeds'])); mae=lambda a:float(np.mean([abs(aggregate(a-y,l,20)).mean() for _,l,_ in parts]))
            paired,_=panel(y,{'champion':p,'challenger':q},range(archive['seed_start'],archive['seed_start']+archive['partitions']))
            master=mae(p); cand=mae(q); truth=float(y.mean()); oracle=mae(reconcile(q,truth,1))-mae(reconcile(p,truth,1))
            rows.append(dict(protocol=protocol,month=month,scenario=scenario,champion_mae=master,challenger_mae=cand,
                             delta=cand-master,delta14=float((paired['challenger']-paired['champion']).mean()),
                             oracle_delta=oracle,signed_pp=100*float(q.mean()-truth)))
    expected={('rolling','2025-06'),('rolling','2025-07'),('rolling','2025-08'),('embargo','2025-07'),('embargo','2025-08')}
    observed=[(r['protocol'],r['month']) for r in rows if r['scenario']=='observed']
    if len(observed)!=len(expected) or set(observed)!=expected:
        raise RuntimeError('Benchmark histórico incompleto')
    out=add_result(dest,rows)|{'synthetic':check,'program_sha256':program_hash(tree),'status':'screened_not_promoted'}
    (dest/'result.json').write_text(json.dumps(out,allow_nan=False,indent=2),encoding='utf-8')


def program_hash(tree):
    return hashlib.sha256(ast.dump(tree,include_attributes=False).encode()).hexdigest()


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('command',choices=['cache','bench']); p.add_argument('cache',type=Path); p.add_argument('dest',type=Path,nargs='?'); a=p.parse_args()
    if a.command=='cache': build_cache(a.cache)
    else: benchmark(a.cache,a.dest)
