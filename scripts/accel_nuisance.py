"""Project historically observed class drift out of the joint RFF moments."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from sklearn.kernel_approximation import RBFSampler
from scipy.special import expit

from competitive import load
from run_v8 import evaluate
from tadq.data import DATE,Y,sha
from tadq.evaluation import reconcile,partitions,splits
from tadq.research.v7 import fit_design,matrix,quality,controlled_rate
from tadq.research.regime import fit_shared
from tadq.research.autonomous import project_mixture


def nuisance(s,t,y,g):
    means=np.stack([[s[(g==m)&(y==j)].mean(axis=0) for j in (0,1)] for m in np.unique(g)])
    f0,f1=means.mean(axis=0); raw=project_mixture(f0,f1,t)
    center=means-means.mean(axis=0); u,sv,_=np.linalg.svd(center.reshape(-1,s.shape[1]).T,full_matrices=False)
    u=u[:,sv>1e-9]; d=f1-f0
    for strength in (.5,1.):
        def apply(v): return v-strength*(u@(u.T@v))
        p=project_mixture(apply(f0),apply(f1),apply(t)); p['rank']=u.shape[1]; p['strength']=strength
        p['separation_ratio']=np.linalg.norm(apply(d))/max(np.linalg.norm(d),1e-12); p['raw_control']=raw['rate']
        yield p


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--out',type=Path,required=True); args=ap.parse_args();args.out.mkdir(parents=True)
    inputs=list(map(Path,['configs/v7.json','configs/frozen.json','configs/autonomous/screen.json','datos/entrenamiento.csv','datos/diccionario.xlsx']))
    v7,fr,cfg=[json.loads(p.read_text()) for p in inputs[:3]]; fields_used=list(dict.fromkeys(c for v in cfg['views'].values() for c in v))
    (args.out/'manifest.json').write_text(json.dumps(dict(hashes={p.as_posix():sha(p) for p in [*inputs,Path(__file__)]},columns=fields_used,seed=fr['seed']),indent=2))
    frame,fields=load(Path('datos')); out=[]; times=[]
    for proto in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],proto):
            start=perf_counter(); tr,va=frame.loc[i],frame.loc[j]; g,_=pd.factorize(tr[DATE],sort=True); y=tr[Y].to_numpy(); yt=va[Y].to_numpy()
            d=fit_design(tr,fields,v7); a,b=np.column_stack(matrix(d,tr)),np.column_stack(matrix(d,va)); w=quality(d,va,v7)['weight']
            beta,alpha=fit_shared(a,y,g,c=v7['C']); z=b@beta; raw=expit(z+np.median(alpha)); h=np.bincount(g,weights=y)/np.bincount(g)
            anchor=controlled_rate(h,np.array([expit(z+t).mean() for t in alpha]),w,.005,.12)
            ix=[d['nums'].index(c) for c in fields_used]; ix +=[k+len(d['nums']) for k in ix]
            rff=RBFSampler(gamma=.5/len(ix),n_components=128,random_state=fr['seed']); s=rff.fit_transform(a[:,ix]); t=rff.transform(b[:,ix]).mean(axis=0)
            lots=list(partitions(len(va),20,fr['partition_seeds'])); key=dict(protocol=proto,month=month); rows=[]
            for p in nuisance(s,t,y,g):
                rr=p.pop('rate'); fallback=p['rank']==0 or rr is None; r=anchor if fallback else anchor+w*(rr-anchor)
                rows.append(key|dict(method=f'nuisance_remove_{p["strength"]:g}',family='DFM proyección de drift',fallback=fallback,**p,**evaluate(yt,reconcile(raw,r,w),lots)))
            out.extend(rows); times.append(key|dict(method='fold_total',kind='wall',seconds=perf_counter()-start))
            pd.DataFrame(rows).to_csv(args.out/f'{proto}-{month}.csv',index=False); print(proto,month,round(times[-1]['seconds'],2),flush=True)
    pd.DataFrame(out).to_csv(args.out/'fold_metrics.csv',index=False); pd.DataFrame(times).to_csv(args.out/'runtime.csv',index=False)


if __name__=='__main__': main()
