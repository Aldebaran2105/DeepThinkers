"""Locally trained TabM and temporal out-of-sample weighting at fixed macro."""
import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar

from max_segment import CONFIGS, DATA, load, fit, infer, evaluate, matrix, partitions, reconcile, splits, private_scores, pair_stats, CFG, DATE, Y


def run(out):
    for p in ('artifacts/acceleration/deps-torch','artifacts/maximum_predictive/deps-tabm','artifacts/acceleration/deps-ebm'):
        sys.path.append(str(Path(p).resolve()))
    import torch
    from tabm import TabM
    torch.set_num_threads(2)
    screen,v7,fr,view,ebm=[json.loads(p.read_text()) for p in CONFIGS]
    cfg=json.loads(CFG.read_text()); frame,fields=load(DATA)
    cache={}; oof={}; rows=[]; micro=[]; sims=[]; times=[]
    for proto in ('rolling','embargo'):
        for month,i,j in splits(frame[DATE],proto):
            now=perf_counter(); tr,va=frame.loc[i],frame.loc[j]; y=va[Y].to_numpy(); anchor_dates=sorted(tr[DATE].dt.strftime('%Y-%m').unique())
            key=dict(protocol=proto,month=month)
            lookup=tuple(anchor_dates)
            if lookup not in cache:
                b=fit(tr,fields,v7,view['views'],ebm,fr['seed']); x=np.column_stack(matrix(b['d'],tr)); yy=tr[Y].to_numpy(); seed=fr['seed']
                torch.manual_seed(seed); rng=np.random.default_rng(seed); ix=rng.choice(len(x),min(80000,len(x)),replace=False)
                xt=torch.as_tensor(x[ix],dtype=torch.float32); yt=torch.as_tensor(yy[ix],dtype=torch.float32)
                net=TabM.make(n_num_features=x.shape[1],d_out=1,k=8,n_blocks=2,d_block=64,dropout=.1)
                opt=torch.optim.AdamW(net.parameters(),lr=.002,weight_decay=.0003)
                for e in range(8):
                    for idx in torch.randperm(len(xt)).split(768):
                        z=net(xt[idx]).squeeze(-1)
                        loss=torch.nn.functional.binary_cross_entropy_with_logits(z,yt[idx,None].expand_as(z))
                        opt.zero_grad(); loss.backward(); opt.step()
                cache[lookup]=b,net.eval()
            b,net=cache[lookup]; f=va.drop(columns=Y); bank,diag=infer(b,f,screen); p=bank['ebm_cap']; q=p.mean()
            with torch.no_grad():
                raw=np.concatenate([net(x).squeeze(-1).sigmoid().mean(1).numpy() for x in torch.as_tensor(np.column_stack(matrix(b['d'],f)),dtype=torch.float32).split(4096)])
            z=reconcile(raw,q,diag['quality']); parts=list(partitions(len(y),20,fr['partition_seeds'])); sizes=np.bincount(parts[0][1]); pool=[oof[m] for m in anchor_dates if m in oof]
            # Held-out scorer pairs centered under the same macro in their own month.
            def variance(w): return np.mean([((a+w*d)**2).mean() for a,d,_,_ in pool])+.0004*w*w
            def mae(w): return np.mean([np.abs(a+w*d).mean() for _,_,a,d in pool])+.3*w*w
            vw,mw=(float(minimize_scalar(f,bounds=(0,.5),method='bounded').x) if pool else .25 for f in (variance,mae))
            predictions={'ebm_cap':p,'tabm':z,'tabm_fixed':.75*p+.25*z,'tabm_oot_var':p+vw*(z-p),'tabm_oot_mae':p+mw*(z-p)}
            for name,pred in predictions.items():
                rows.append(key|dict(method=name,**evaluate(y,pred,parts)))
                s,var,bias,rmse=pair_stats(pred,y,sizes); micro.append(key|dict(method=name,residual_sample_variance=s,expected_lot_variance=var,common_macro_bias=bias,expected_lot_rmse=rmse))
            sims.extend(key|dict(scenario='observed',**d) for d in private_scores(y,predictions,range(cfg['private_seed'],cfg['private_seed']+cfg['private_partitions'])))
            if proto=='rolling':
                d=z-p; a=p-y; ac=a-a.mean()
                av=np.concatenate([np.bincount(l,weights=ac,minlength=20) for _,l,_ in parts]); dv=np.concatenate([np.bincount(l,weights=d,minlength=20) for _,l,_ in parts]); oof[month]=ac,d,av,dv
            times.append(key|dict(seconds=perf_counter()-now,oot_months=len(pool),var_weight=vw,mae_weight=mw,residual_correlation=np.corrcoef(p-y,z-y)[0,1]))
            print(proto,month,round(times[-1]['seconds'],1),flush=True)
            for name,data in [('fold_metrics',rows),('micro_variance_analysis',micro),('private_evaluation_simulation',sims),('tabm_weights',times)]:
                pd.DataFrame(data).to_csv(out/(name+'.csv'),index=False)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True);run(a.out)
