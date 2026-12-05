"""Fixed-weight attention/EBM comparison, with no target-label tuning."""
import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.special import expit,logit
from sklearn.model_selection import train_test_split

for name in ('deps-torch','deps-ebm'):
    sys.path.append(str(Path('artifacts/acceleration',name).resolve()))
import torch
from accel_multiview import family,train,tensor
from final_portfolio import CONFIGS,DATA
from competitive import load
from run_v8 import evaluate
from tadq.data import DATE,Y,sha
from tadq.evaluation import partitions,reconcile,splits
from tadq.research.final_portfolio import fit,infer
from tadq.research.v7 import fit_design,matrix


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--out',type=Path,required=True); a=parser.parse_args(); a.out.mkdir(parents=True)
    torch.set_num_threads(2); torch.set_num_interop_threads(1)
    cfg,v7,fr,views,e=[json.loads(p.read_text()) for p in CONFIGS]
    paths=CONFIGS+[Path(__file__),Path('scripts/accel_multiview.py'),Path('src/tadq/research/final_portfolio.py'),DATA/'entrenamiento.csv',DATA/'diccionario.xlsx']
    (a.out/'manifest.json').write_text(json.dumps(dict(hashes={p.as_posix():sha(p) for p in paths},torch=torch.__version__,seed=fr['seed']),indent=2))
    frame,fields=load(DATA); rows=[]; timings=[]
    for protocol in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],protocol):
            tic=perf_counter(); tr,va=frame.loc[i],frame.loc[j]; y=tr[Y].to_numpy(); g,_=pd.factorize(tr[DATE],sort=True)
            b=fit(tr,fields,v7,views['views'],e,fr['seed']); bank,diag=infer(b,va.drop(columns=Y),cfg)
            ids,_=train_test_split(np.arange(len(g)),stratify=g*2+y,test_size=.25,random_state=fr['seed']); d=fit_design(tr.iloc[ids],fields,v7)
            x,t=[tensor(np.column_stack(matrix(d,z))) for z in (tr,va)]; k=len(d['nums']); ix={}
            for n,c in enumerate(d['nums']): ix.setdefault(family(c),[]).extend([n,n+k])
            ix['other'].extend(range(2*k,t.shape[1])); m=train(x[ids],y[ids],g[ids],list(ix.values()),fr['seed'],False); at=m.predict(t)[0]
            w,rate=diag['quality'],diag['anchor']; eb=bank['ebm']; z=logit(np.clip(eb,1e-9,1-1e-9)); q=logit(np.clip(at,1e-9,1-1e-9));
            ps={'attention_recheck':at,'ebm_att_probability':(reconcile(at,rate,1)+eb)/2,'ebm_att_logit':expit((z+q)/2),'ebm_att_shrunk':expit(.75*z+.25*q)}
            parts=list(partitions(len(va),20,fr['partition_seeds'])); truth=va[Y].to_numpy(); key=dict(protocol=protocol,month=month); local=[]
            for name,p in ps.items(): local.append(key|dict(method=name,**evaluate(truth,reconcile(p,rate,w),parts)))
            rows.extend(local); timings.append(key|dict(seconds=perf_counter()-tic)); pd.DataFrame(local).to_csv(a.out/f'{protocol}-{month}.csv',index=False)
            print(protocol,month,round(timings[-1]['seconds'],2),flush=True)
    pd.DataFrame(rows).to_csv(a.out/'fold_metrics.csv',index=False); pd.DataFrame(timings).to_csv(a.out/'runtime.csv',index=False)


if __name__=='__main__': main()
