"""Compare end-to-end Deep Sets against a fixed score-histogram neural regressor."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.model_selection import train_test_split

from competitive import load
from run_v8 import evaluate
from tadq.data import DATE,Y,sha
from tadq.evaluation import partitions,reconcile,splits
from tadq.research.accel_bags import draw,DeepSet
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate,fit_design,matrix,quality


def fold(tr,va,fields,v7,seed,seeds,cfg):
    g,_=pd.factorize(tr[DATE],sort=True); y=tr[Y].to_numpy(); yt=va[Y].to_numpy()
    train,held=train_test_split(np.arange(len(tr)),stratify=g*2+y,test_size=.30,random_state=seed)
    d=fit_design(tr.iloc[train],fields,v7); a=np.column_stack(matrix(d,tr)); b=np.column_stack(matrix(d,va)); w=quality(d,va,v7)['weight']
    beta,alpha=fit_shared(a[train],y[train],g[train],c=v7['C']); z=b@beta
    h=np.bincount(g,weights=y)/np.bincount(g); r=controlled_rate(h,np.array([expit(z+t).mean() for t in alpha]),w,.005,.12)
    raw=expit(z+np.median(alpha)); folds=list(partitions(len(va),20,seeds))
    # An honest score map: fit on 70%; the score histogram learner uses the other 30%.
    s,t=expit(a@beta+np.median(alpha)),raw
    bins=cfg['histogram_bins']; grid=np.quantile(s[train],np.linspace(0,1,bins+1)[1:-1]); eye=np.eye(bins,dtype='f')
    rows=[]; times=[]; aux=[]
    for name,learned,x,xv,ix in [('deep_sets',True,a,b,train),('neural_fixed_histogram',False,eye[np.searchsorted(grid,s)],eye[np.searchsorted(grid,t)],held)]:
        tic=perf_counter(); x=x.astype('f',copy=False); xv=xv.astype('f',copy=False)
        arr=[tuple(x[ix[(g[ix]==m)&(y[ix]==j)]] for j in (0,1)) for m in np.unique(g)]
        model=DeepSet(x.shape[1],cfg['width'],seed,learned); model.fit(arr,cfg,seed)
        score=float(model.predict(xv)); chosen=r+w*(score-r)
        rows.append(dict(method=name,family='Cuantificación neuronal de bolsas',**evaluate(yt,reconcile(raw,chosen,w),folds)))
        valid=held if learned else train
        control=[tuple(x[valid[(g[valid]==m)&(y[valid]==j)]] for j in (0,1)) for m in np.unique(g)]
        # Control is honest for Deep Sets. Histogram control shares base scorer training;
        # exclude it from source simulation rather than labelling it validation.
        if learned:
            xx,yy=draw(np.random.default_rng(seed+1),control,300,cfg['bag_size'],cfg['simulated_rate_bounds'])
            err=float(abs(model.predict(xx)-yy).mean())
        else: err=None
        aux.append(dict(method=name,source_bag_mae=err,target_rate_raw=score))
        times.append(dict(method=name,seconds=perf_counter()-tic,kind='fit_evaluate'))
    return rows,times,aux


def main():
    p=argparse.ArgumentParser(); p.add_argument('--out',type=Path,required=True); a=p.parse_args(); a.out.mkdir(parents=True)
    cp,vp,fp=map(Path,['configs/acceleration/bags.json','configs/v7.json','configs/frozen.json']); data=Path('datos')
    cfg,v7,frozen=[json.loads(p.read_text()) for p in (cp,vp,fp)]
    hashes={str(p):sha(p) for p in (cp,vp,fp,data/'entrenamiento.csv',data/'diccionario.xlsx',Path(__file__),Path('src/tadq/research/accel_bags.py'))}
    (a.out/'manifest.json').write_text(json.dumps(dict(hashes=hashes,config=cfg,seeds=frozen['partition_seeds']),indent=2))
    frame,fields=load(data); rows=[]; times=[]
    for protocol in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],protocol):
            tic=perf_counter(); s,t,aux=fold(frame.loc[i],frame.loc[j],fields,v7,frozen['seed'],frozen['partition_seeds'],cfg)
            k=dict(month=month,protocol=protocol); total=perf_counter()-tic
            (a.out/f'{protocol}-{month}.json').write_text(json.dumps(dict(metrics=s,runtime=t,sensitivity=aux),default=lambda x:x.item()))
            rows.extend(k|m for m in s); times.extend(k|m for m in t); times.append(k|dict(method='fold_total',seconds=total,kind='wall'))
            print(protocol,month,round(total,1),flush=True)
    pd.DataFrame(rows).to_csv(a.out/'fold_metrics.csv',index=False); pd.DataFrame(times).to_csv(a.out/'runtime.csv',index=False)


if __name__=='__main__': main()
