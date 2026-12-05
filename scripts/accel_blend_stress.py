"""Audit the 10% macro correction under the existing frozen stress generator."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.kernel_approximation import RBFSampler

from competitive import load
from run_v7 import stress_cases
from tadq.data import DATE,Y,sha
from tadq.evaluation import metrics,partitions,reconcile,splits
from tadq.research.autonomous import project_mixture
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate,fit_design,matrix,quality


def main():
    p=argparse.ArgumentParser(); p.add_argument('--out',type=Path,required=True); a=p.parse_args(); a.out.mkdir(parents=True)
    vpath,spath,fpath=[Path(x) for x in ('configs/v7.json','configs/autonomous/screen.json','configs/frozen.json')]
    v7,cfg,frozen=[json.loads(x.read_text()) for x in (vpath,spath,fpath)]; data=Path('datos'); frame,fields=load(data)
    hashes={x.as_posix():sha(x) for x in [vpath,spath,fpath,Path(__file__),Path('scripts/run_v7.py'),data/'entrenamiento.csv',data/'diccionario.xlsx']}
    (a.out/'manifest.json').write_text(json.dumps(dict(hashes=hashes,weight=.1,seeds=frozen['partition_seeds']),indent=2))
    rows=[]; timings=[]
    for month,i,j in splits(frame[DATE],'rolling'):
        start=perf_counter(); tr,va=frame.loc[i],frame.loc[j]; y=tr[Y].to_numpy(); yt=va[Y].to_numpy(); g,_=pd.factorize(tr[DATE],sort=True)
        d=fit_design(tr,fields,v7); x=np.column_stack(matrix(d,tr)); b=np.column_stack(matrix(d,va)); beta,alpha=fit_shared(x,y,g,c=v7['C'])
        rates=np.bincount(g,weights=y)/np.bincount(g); views=[]
        for cols in cfg['views'].values():
            ix=[d['nums'].index(c) for c in cols]; ix += [k+len(d['nums']) for k in ix]
            k=RBFSampler(gamma=.5/len(cols),n_components=cfg['rff_components'],random_state=frozen['seed']).fit(x[:,ix])
            f=k.transform(x[:,ix]); views.append((ix,k,f[y==0].mean(axis=0),f[y==1].mean(axis=0)))
        def baseline(x,w):
            z=x@beta; r=controlled_rate(rates,np.array([expit(z+t).mean() for t in alpha]),w,.005,.12)
            return expit(z+np.median(alpha)),r
        raw,r=baseline(b,1); clean=reconcile(raw,r,1)
        use=('mask6_exact','block_ent','scale_income','mcar10','shock_intercept','low_demand','top_shock','covariate_mix')
        scenarios=[('clean',va,yt,20,False),*stress_cases(va,yt,clean,fields,frozen['seed'])]
        for scenario,f,label,_,_ in scenarios:
            if scenario!='clean' and scenario not in use: continue
            m=np.column_stack(matrix(d,f)); w=quality(d,f,v7)['weight']; raw,anchor=baseline(m,w)
            if w>0:
                tar=np.concatenate([k.transform(m[:,ix]).mean(axis=0) for ix,k,_,_ in views]); neg,pos=[np.concatenate([v[idx] for v in views]) for idx in (2,3)]
                adaptive=project_mixture(neg,pos,tar)['rate']
            else: adaptive=None
            target=anchor if adaptive is None else anchor+w*.1*(adaptive-anchor)
            fs=list(partitions(len(f),20,frozen['partition_seeds'])); vals=[]
            for name,r in [('v7',anchor),('rff_blend10',target)]:
                m=metrics(label,reconcile(raw,r,w),fs,20,probability=False); m.pop('partitions'); vals.append(m['mae'])
                rows.append(dict(month=month,scenario=scenario,method=name,weight=w,raw_adaptive=adaptive,**m))
            for row in rows[-2:]: row['delta_vs_v7']=row['mae']-vals[0]
        timings.append(dict(month=month,seconds=perf_counter()-start))
        print(month,round(timings[-1]['seconds'],2),flush=True)
    pd.DataFrame(rows).to_csv(a.out/'stress.csv',index=False); pd.DataFrame(timings).to_csv(a.out/'runtime.csv',index=False)


if __name__=='__main__': main()
