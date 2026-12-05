"""Matched KDEy sensitivity: only change source references, keep scores fixed."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter1d
from scipy.special import expit
from sklearn.model_selection import train_test_split

from competitive import load
from run_v8 import evaluate
from tadq.data import DATE,Y,sha
from tadq.evaluation import partitions,reconcile,splits
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate,fit_design,matrix,quality
from accel_joint_scores import mix_ml


def main():
    p=argparse.ArgumentParser(); p.add_argument('--out',required=True,type=Path); args=p.parse_args(); args.out.mkdir(parents=True)
    paths=list(map(Path,['configs/v7.json','configs/frozen.json','configs/multisource/screen.json','datos/entrenamiento.csv','datos/diccionario.xlsx',__file__]))
    v7,fr,cfg=[json.loads(x.read_text()) for x in paths[:3]]
    (args.out/'manifest.json').write_text(json.dumps(dict(hashes={x.as_posix():sha(x) for x in paths},bandwidth=.03,bins=400),indent=2))
    frame,fields=load(Path('datos')); rows=[]; diag=[]; times=[]
    for protocol in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],protocol):
            tic=perf_counter(); tr,va=frame.loc[i],frame.loc[j]; y=tr[Y].to_numpy(); yt=va[Y].to_numpy(); g,months=pd.factorize(tr[DATE].dt.strftime('%Y-%m'),sort=True)
            design=fit_design(tr,fields,v7); x,xv=(np.column_stack(matrix(design,a)) for a in (tr,va)); beta,alpha=fit_shared(x,y,g,c=v7['C']); dv=xv@beta
            w=quality(design,va,v7)['weight']; hist=np.bincount(g,weights=y)/np.bincount(g)
            anchor=controlled_rate(hist,np.array([expit(dv+h).mean() for h in alpha]),w,.005,.12); raw=expit(dv+np.median(alpha))
            ix,hold=train_test_split(np.arange(len(y)),stratify=g*2+y,test_size=cfg['reference_fraction'],random_state=fr['seed']); d=fit_design(tr.iloc[ix],fields,v7)
            z,s,t=(np.column_stack(matrix(d,a)) for a in (tr.iloc[ix],tr.iloc[hold],va)); b,a=fit_shared(z,y[ix],g[ix],c=v7['C']); shift=np.median(a)
            size=400; bins=lambda x: np.minimum((size*x).astype(int),size-1)
            ref=bins(expit(s@b+shift)); tar=bins(expit(t@b+shift)); key=dict(protocol=protocol,month=month)
            h=np.array([[np.bincount(ref[(g[hold]==m)&(y[hold]==k)],minlength=size) for k in (0,1)] for m in np.unique(g)])
            n=h.sum(axis=2); smooth=gaussian_filter1d(h.astype(float),size*.03,axis=-1,mode='constant')+1e-9
            den=smooth/smooth.sum(axis=-1,keepdims=True)
            estimate=lambda pair:mix_ml(pair[1,tar]/pair[0,tar]); pool=(den*n[:,:,None]).sum(axis=0)/n.sum(axis=0)[:,None]
            each=[estimate(p) for p in den]; out={'kde_pool':estimate(pool),'kde_equal':estimate(den.mean(axis=0)), 'kde_median_source':float(np.median(each))}
            parts=list(partitions(len(va),20,fr['partition_seeds']))
            for method,rate in out.items(): rows.append(key|dict(method=method,family='KDE por fuente',representation='logistic',references=method,fallback=False,**evaluate(yt,reconcile(raw,anchor+w*(rate-anchor),w),parts)))
            grid=(np.arange(size)+.5)/size
            for j,m in enumerate(months):
                keep=np.arange(len(months))!=j
                dropped=(den[keep]*n[keep,:,None]).sum(axis=0)/n[keep].sum(axis=0)[:,None] if keep.any() else None
                diag.append(key|dict(source=m,source_only=each[j],drop_source=estimate(dropped) if dropped is not None else None,
                    pooled=out['kde_pool'],equal=out['kde_equal'],negative_mean=den[j,0]@grid,positive_mean=den[j,1]@grid,
                    negative_sd=np.sqrt(den[j,0]@(grid-den[j,0]@grid)**2),positive_sd=np.sqrt(den[j,1]@(grid-den[j,1]@grid)**2)))
            times.append(key|dict(seconds=perf_counter()-tic)); print(protocol,month,round(times[-1]['seconds'],2),flush=True)
    for name,table in [('fold_metrics',rows),('density_influence',diag),('runtime',times)]:pd.DataFrame(table).to_csv(args.out/f'{name}.csv',index=False)


if __name__=='__main__': main()
