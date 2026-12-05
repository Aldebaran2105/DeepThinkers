"""Joint held-reference logistic/LightGBM scores: smoothed 2-D KDE and density odds."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter
from scipy.optimize import minimize_scalar
from scipy.special import expit,logit
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split

from competitive import load
from run_v8 import evaluate
from tadq.data import DATE,Y,CATS,sha
from tadq.evaluation import partitions,reconcile,splits
from tadq.models import fit_model,predict
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate,fit_design,matrix,quality


def mix_ml(lr):
    obj=lambda p: -np.log1p(p*(lr-1)).mean()
    f=minimize_scalar(obj,bounds=(0,1),method='bounded'); return min([0.,float(f.x),1.],key=obj)


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--out',type=Path,required=True);args=ap.parse_args();args.out.mkdir(parents=True)
    files=list(map(Path,['configs/v7.json','configs/frozen.json','datos/entrenamiento.csv','datos/diccionario.xlsx'])); v7,fr=[json.loads(p.read_text()) for p in files[:2]]
    (args.out/'manifest.json').write_text(json.dumps(dict(hashes={p.as_posix():sha(p) for p in files+[Path(__file__)]},seed=fr['seed'],bins=24),indent=2))
    frame,fields=load(Path('datos')); out=[]; runtime=[]
    for protocol in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],protocol):
            start=perf_counter(); tr,va=frame.loc[i],frame.loc[j]; y,yt=tr[Y].to_numpy(),va[Y].to_numpy(); g,_=pd.factorize(tr[DATE],sort=True)
            d=fit_design(tr,fields,v7); a,b=np.column_stack(matrix(d,tr)),np.column_stack(matrix(d,va)); v,alpha=fit_shared(a,y,g,c=v7['C']); w=quality(d,va,v7)['weight']; z=b@v
            h=np.bincount(g,weights=y)/np.bincount(g); anchor=controlled_rate(h,np.array([expit(z+t).mean() for t in alpha]),w,.005,.12); raw=expit(z+np.median(alpha))
            src,ref=train_test_split(np.arange(len(y)),stratify=g*2+y,test_size=.33,random_state=fr['seed']); d=fit_design(tr.iloc[src],fields,v7)
            ss,rr,tt=(np.column_stack(matrix(d,s)) for s in (tr.iloc[src],tr.iloc[ref],va)); v,alpha=fit_shared(ss,y[src],g[src],c=v7['C'])
            _lgb=fit_model('lightgbm',tr.iloc[src][list(fields)],y[src],CATS,dict(fr,threads=2))
            model,vocab=_lgb
            def scores(x,m):
                p=predict(model,vocab,'lightgbm',x[list(fields)],CATS)
                return np.c_[expit(m@v+np.median(alpha)),p]
            s,t=scores(tr.iloc[ref],rr),scores(va,tt); ys=y[ref]; n=24
            def indices(x): return np.clip(np.floor(n*x).astype(int),0,n-1)
            def lr_hist(fields):
                count=[]
                for label in (0,1):
                    x=indices(s[ys==label][:,fields]); ix=np.ravel_multi_index(x.T,(n,)*len(fields))
                    q=gaussian_filter(np.bincount(ix,minlength=n**len(fields)).reshape((n,)*len(fields)).astype(float),.85)+.25
                    count.append(q/q.sum())
                ix=tuple(indices(t[:,fields]).T); return count[1][ix]/count[0][ix]
            def expand(x):
                x=logit(np.clip(x,.001,.999)); a,b=x.T
                return np.column_stack([a,b,a*a,b*b,a*b])
            fit=LogisticRegression(C=.1).fit(expand(s),ys); ratio=np.exp(np.clip(fit.decision_function(expand(t))-logit(ys.mean()),-4,4))
            method={'smooth_joint':lr_hist([0,1]),'smooth_logistic':lr_hist([0]),'smooth_lightgbm':lr_hist([1]),'joint_density_ratio':ratio}
            folds=list(partitions(len(va),20,fr['partition_seeds'])); key=dict(protocol=protocol,month=month); rows=[]
            for name,lr in method.items():
                r=mix_ml(lr); p=reconcile(raw,anchor+w*(r-anchor),w)
                rows.append(key|dict(method=name,family='Scores conjuntos y densidades',lr_q01=float(np.quantile(lr,.01)),lr_q99=float(np.quantile(lr,.99)),**evaluate(yt,p,folds)))
            out.extend(rows); runtime.append(key|dict(method='fold_total',seconds=perf_counter()-start)); pd.DataFrame(rows).to_csv(args.out/f'{protocol}-{month}.csv',index=False)
            print(protocol,month,round(runtime[-1]['seconds'],2),flush=True)
    pd.DataFrame(out).to_csv(args.out/'fold_metrics.csv',index=False);pd.DataFrame(runtime).to_csv(args.out/'runtime.csv',index=False)


if __name__=='__main__': main()
