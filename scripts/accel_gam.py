"""Regularized logistic GAM with monthly intercepts and common financial curves."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.preprocessing import SplineTransformer

from competitive import load
from run_v8 import evaluate
from tadq.data import DATE,Y,sha
from tadq.evaluation import partitions,reconcile,splits
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate,fit_design,matrix,quality


def main():
    p=argparse.ArgumentParser();p.add_argument('--out',required=True,type=Path); a=p.parse_args(); a.out.mkdir(parents=True)
    cp,fp=map(Path,['configs/v7.json','configs/frozen.json']); v7,frozen=[json.loads(z.read_text()) for z in (cp,fp)]; data=Path('datos')
    rows=[]; timings=[]; configs=[(5,.025),(7,.015)]
    paths=[cp,fp,Path(__file__),data/'entrenamiento.csv',data/'diccionario.xlsx',Path('src/tadq/research/v7.py'),Path('src/tadq/research/regime.py')]
    (a.out/'manifest.json').write_text(json.dumps(dict(configs=configs,hashes={p.as_posix():sha(p) for p in paths}),indent=2))
    frame,fields=load(data)
    for protocol in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],protocol):
            tic=perf_counter(); tr,va=frame.loc[i],frame.loc[j]; y,yt=tr[Y].to_numpy(),va[Y].to_numpy(); g,_=pd.factorize(tr[DATE],sort=True)
            d=fit_design(tr,fields,v7); b,e=matrix(d,tr); v,f=matrix(d,va); x,xv=np.c_[b,e],np.c_[v,f]
            beta,alpha=fit_shared(x,y,g,c=v7['C']); w=quality(d,va,v7)['weight']; z=xv@beta
            rates=np.bincount(g,weights=y)/np.bincount(g); r=controlled_rate(rates,np.array([expit(z+t).mean() for t in alpha]),w,.005,.12)
            # Select smooth financial variables by dispersion, not by target outcomes or month identification.
            k=len(d['nums']); ix=[n for n,c in enumerate(d['nums']) if c!='ANTIGÜEDAD_SF' and tr[c].nunique()>30]
            parts=list(partitions(len(va),20,frozen['partition_seeds'])); result=[]
            for n,c in configs:
                step=perf_counter(); f=SplineTransformer(n_knots=n,degree=2,knots='uniform',include_bias=False)
                s,t=f.fit_transform(x[:,ix]),f.transform(xv[:,ix])
                # Preserve robust linear terms and shrink nonlinear corrections more strongly.
                b2,a2=fit_shared(np.c_[x,s*.75],y,g,c=c); pred=expit(np.c_[xv,t*.75]@b2+np.median(a2))
                result.append(dict(protocol=protocol,month=month,family='GAM regularizado',method=f'gam_knots_{n}',**evaluate(yt,reconcile(pred,r,w),parts)))
                timings.append(dict(protocol=protocol,month=month,method=f'gam_knots_{n}',kind='fit_evaluate',seconds=perf_counter()-step))
            timings.append(dict(protocol=protocol,month=month,method='fold_total',kind='wall',seconds=perf_counter()-tic)); rows.extend(result)
            pd.DataFrame(result).to_csv(a.out/f'{protocol}-{month}.csv',index=False); print(protocol,month,round(timings[-1]['seconds'],2),flush=True)
    pd.DataFrame(rows).to_csv(a.out/'fold_metrics.csv',index=False);pd.DataFrame(timings).to_csv(a.out/'runtime.csv',index=False)


if __name__=='__main__': main()
