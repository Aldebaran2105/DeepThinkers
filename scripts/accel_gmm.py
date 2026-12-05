"""Feasible GMM with shrinkage and spectral truncation in a joint feature map."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.kernel_approximation import RBFSampler

from competitive import load
from run_v8 import evaluate
from tadq.data import DATE,Y,sha
from tadq.evaluation import partitions,reconcile,splits
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate,fit_design,matrix,quality


def moment_estimate(delta, shift, covariance, shrink, truncate):
    k=len(delta); cov=(1-shrink)*covariance+shrink*np.trace(covariance)/k*np.eye(k)
    eig,Q=np.linalg.eigh(cov); retained=eig>max(1e-15,truncate*eig[-1]); q=Q[:,retained].T
    if not retained.any(): return None,None,None
    d,x=q@delta,q@shift; weights=1/eig[retained]
    den=np.sum(weights*d*d)
    if den<1e-10: return None,None,None
    r=np.sum(weights*d*x)/den; e=x-np.clip(r,0,1)*d
    return float(np.clip(r,0,1)),float(np.sum(weights*e*e)),float(eig[-1]/eig[retained][0])


def sieve(a, b, y, seed):
    d=a.shape[1]; mapa=RBFSampler(gamma=1/(2*d),n_components=128,random_state=seed)
    s=mapa.fit_transform(a); t=mapa.transform(b)
    xx=[s[y==j] for j in (0,1)]; mu0,mu1=[w.mean(axis=0) for w in xx]; delta=mu1-mu0; offset=t.mean(axis=0)-mu0
    # Asymptotic covariance includes destination sampling and both reference means.
    p=float(np.clip((offset@delta)/(delta@delta),0,1))
    cv=np.cov(t,rowvar=False)/len(t)+sum((w**2)*np.cov(x,rowvar=False)/len(x) for w,x in zip([1-p,p],xx))
    yield 'joint_euclidean',p,None,None
    for name,s,r in [('gmm_ridge10',.1,0),('gmm_ridge50',.5,0),('gmm_spectral',0,.02)]:
        yield name,*moment_estimate(delta,offset,cv,s,r)


def main():
    p=argparse.ArgumentParser(); p.add_argument('--out',type=Path,required=True); u=p.parse_args(); u.out.mkdir(parents=True)
    paths=list(map(Path,['configs/v7.json','configs/frozen.json','configs/autonomous/screen.json','scripts/accel_gmm.py',
        'datos/entrenamiento.csv','datos/diccionario.xlsx','src/tadq/research/v7.py','src/tadq/research/regime.py']))
    v7,frozen,cfg=[json.loads(x.read_text()) for x in paths[:3]]; cols=list(dict.fromkeys(c for v in cfg['views'].values() for c in v)); data=Path('datos')
    (u.out/'manifest.json').write_text(json.dumps(dict(hashes={p.as_posix():sha(p) for p in paths},
        views=cols,seed=frozen['seed'],seeds=frozen['partition_seeds']),indent=2))
    frame,fields=load(data); rows=[]; runtime=[]
    for protocol in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],protocol):
            tic=perf_counter(); tr,va=frame.loc[i],frame.loc[j]; y,yt=tr[Y].to_numpy(),va[Y].to_numpy()
            d=fit_design(tr,fields,v7); a,b=np.column_stack(matrix(d,tr)),np.column_stack(matrix(d,va)); g,_=pd.factorize(tr[DATE],sort=True)
            beta,alpha=fit_shared(a,y,g,c=v7['C']); z=b@beta; raw=expit(z+np.median(alpha)); w=quality(d,va,v7)['weight']
            rates=np.bincount(g,weights=y)/np.bincount(g); anchor=controlled_rate(rates,np.array([expit(z+t).mean() for t in alpha]),w,.005,.12)
            ix=[d['nums'].index(c) for c in cols]; ix+= [k+len(d['nums']) for k in ix]; parts=list(partitions(len(va),20,frozen['partition_seeds']))
            result=[]
            for name,rate,discrepancy,condition in sieve(a[:,ix],b[:,ix],y,frozen['seed']):
                result.append(dict(protocol=protocol,month=month,method=name,family='DFM/GMM eficiente',fallback=rate is None,
                    discrepancy=discrepancy,condition=condition,**evaluate(yt,reconcile(raw,anchor+w*((rate if rate is not None else anchor)-anchor),w),parts)))
            rows.extend(result); runtime.append(dict(protocol=protocol,month=month,method='fold_total',kind='wall',seconds=perf_counter()-tic))
            pd.DataFrame(result).to_csv(u.out/f'{protocol}-{month}.csv',index=False); print(protocol,month,round(runtime[-1]['seconds'],2),flush=True)
    pd.DataFrame(rows).to_csv(u.out/'fold_metrics.csv',index=False); pd.DataFrame(runtime).to_csv(u.out/'runtime.csv',index=False)


if __name__=='__main__': main()
