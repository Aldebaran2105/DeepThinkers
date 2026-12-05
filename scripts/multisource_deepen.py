"""Stress the per-source median and isolate integration with the frozen EBM."""
import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from joblib import parallel_config
from scipy.special import expit
from sklearn.kernel_approximation import RBFSampler

from competitive import load
from run_multisource import reference
from run_v7 import stress_cases
from run_v8 import evaluate
from tadq.data import DATE,Y,sha
from tadq.evaluation import partitions,reconcile,splits,metrics
from tadq.research.multisource import project
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate,fit_design,matrix,quality


def main():
    p=argparse.ArgumentParser(); p.add_argument('--out',required=True,type=Path); args=p.parse_args(); args.out.mkdir(parents=True)
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))
    from interpret.glassbox import ExplainableBoostingClassifier
    paths=list(map(Path,['configs/v7.json','configs/frozen.json','configs/multisource/screen.json','configs/autonomous/screen.json','configs/acceleration/micro.json']))
    v7,fr,cfg,old,ebm=[json.loads(x.read_text()) for x in paths]
    inputs=paths+[Path(__file__),Path('scripts/run_multisource.py'),Path('src/tadq/research/multisource.py'),Path('datos/entrenamiento.csv'),Path('datos/diccionario.xlsx')]
    (args.out/'manifest.json').write_text(json.dumps(dict(hashes={x.as_posix():sha(x) for x in inputs},seed=fr['seed']),indent=2))
    frame,fields=load(Path('datos')); rows=[]; stress=[]; times=[]
    for protocol in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],protocol):
            tic=perf_counter(); tr,va=frame.loc[i],frame.loc[j]; y=tr[Y].to_numpy(); yt=va[Y].to_numpy(); g,_=pd.factorize(tr[DATE],sort=True)
            d=fit_design(tr,fields,v7); x=np.column_stack(matrix(d,tr)); b,a=fit_shared(x,y,g,c=v7['C']); hist=np.bincount(g,weights=y)/np.bincount(g)
            views=[]
            for cols in old['views'].values():
                ix=[d['nums'].index(c) for c in cols]; ix += [k+len(d['nums']) for k in ix]
                sampler=RBFSampler(gamma=.5/len(cols),n_components=32,random_state=fr['seed']); z=sampler.fit_transform(x[:,ix]); views.append((ix,sampler,reference(z,y,g)[0]))
            mu=np.concatenate([q[2] for q in views],axis=2)
            model=ExplainableBoostingClassifier(**ebm['ebm'],random_state=fr['seed'],n_jobs=ebm['threads'])
            with parallel_config(backend='threading'): model.fit(x,y)
            def predict(f):
                x=np.column_stack(matrix(d,f)); z=x@b; w=quality(d,f,v7)['weight']; raw=expit(z+np.median(a));
                base=controlled_rate(hist,np.array([expit(z+h).mean() for h in a]),w,.005,.12)
                if w:
                    t=np.concatenate([m.transform(x[:,j]).mean(axis=0) for j,m,_ in views]); r=float(np.median([project(q,t)[0] for q in mu])); e=expit(model.decision_function(x))
                else: r=base; e=raw
                adapt=base+w*np.clip(cfg['shrink']*(r-base),-cfg['blend_cap'],cfg['blend_cap'])
                return w,{k:reconcile(p,rr,w) for k,p,rr in [('deep_v7',raw,base),('deep_ebm',e,base),('deep_direct',raw,base+w*(r-base)),
                    ('deep_cap',raw,adapt),('deep_ebm_cap',e,adapt)]}
            key=dict(protocol=protocol,month=month); clean,pred=predict(va); parts=list(partitions(len(va),20,fr['partition_seeds'])); local=[]
            for k,x in pred.items(): local.append(key|dict(method=k,family='Ablación mediana por fuente',representation='RFF/EBM',references='mediana mensual o macro v7',fallback=False,**evaluate(yt,x,parts)))
            rows.extend(local)
            if protocol=='rolling':
                rng=np.random.default_rng(fr['seed']); u=rng.random(len(yt)); bp=pred['deep_v7']
                # Reconciliation changes logits by a constant on these clean folds.
                outcomes=[(f'level_{v:+.2f}',va,(u<reconcile(bp,bp.mean()+v,1)).astype(int),20,False) for v in cfg['scenario_shifts']]
                outcomes+=list(stress_cases(va,yt,bp,fields,fr['seed']))
                for name,f,label,k,unequal in outcomes:
                    if unequal or name in ('small_unequal','large_unequal'): continue
                    w,bank=(clean,pred) if f is va else predict(f); lots=list(partitions(len(f),20,fr['partition_seeds']))
                    for method,x in bank.items(): stress.append(key|dict(scenario=name,method=method,quality=w,mae=metrics(label,x,lots,20,probability=False)['mae']))
            times.append(key|dict(seconds=perf_counter()-tic)); (args.out/f'{protocol}-{month}.json').write_text(json.dumps(local,default=lambda x:x.item(),allow_nan=False)); print(protocol,month,round(times[-1]['seconds'],2),flush=True)
    for name,table in [('fold_metrics',rows),('stress',stress),('runtime',times)]: pd.DataFrame(table).to_csv(args.out/f'{name}.csv',index=False)


if __name__=='__main__': main()
