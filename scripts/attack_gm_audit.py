"""Controls for GMNet: exact compact recipe, data ablation and repeated initialization."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import expit

from breakthrough_gm import GM, md, nn, torch
from run_v8 import evaluate


def run(out):
    torch.set_num_threads(2); torch.use_deterministic_algorithms(True)
    md.CONFIG.update(bag=160,batch=12)
    fr,v7=[json.loads(Path(p).read_text()) for p in ('configs/frozen.json','configs/v7.json')]
    seed=fr['seed']; df,fields=md.load(Path('datos')); rows=[]; memo={}
    baseline=pd.read_csv('experiments/predictive_breakthrough/panel/folds.csv').query("scenario=='observed' and method=='ebm_cap'").set_index(['protocol','month'])
    for proto in ('rolling','embargo'):
        for month,i,j in md.splits(df[md.DATE],proto):
            tr,va=df.loc[i],df.loc[j]; g=pd.factorize(tr[md.DATE])[0]; y=tr[md.Y].to_numpy(); truth=va[md.Y].to_numpy()
            months=tuple(sorted(tr[md.DATE].dt.strftime('%Y-%m').unique())); key=dict(protocol=proto,month=month)
            d=md.fit_design(tr,fields,v7); x,z=[np.column_stack(md.matrix(d,f)) for f in (tr,va.drop(columns=md.Y))]
            beta,alpha=md.fit_shared(x,y,g,c=v7['C']); pcc=expit(z@beta+np.median(alpha))
            x,z=[torch.from_numpy(a.astype('float32')) for a in (x,z)]
            rg=np.random.default_rng(seed+1); grp=[tuple(rg.permutation(np.flatnonzero((g==m)&(y==c))) for c in (0,1)) for m in np.unique(g)]
            held=[tuple(a[:len(a)//5] for a in cell) for cell in grp]; pools=[tuple(a[len(a)//5:] for a in cell) for cell in grp]
            ctl=md.app(rg,held,256); parts=list(md.partitions(len(va),20,fr['partition_seeds']))
            arms=[('reproduction',seed,pools,.01),('init2',seed+101,pools,.01),('init3',seed+202,pools,.01),('strong_cka',seed,pools,.05)]
            if len(pools)>1: arms.append(('oldest_only_fixed_design',seed,pools[:1],.01))
            if len(pools)>1: arms.append(('latest_only_fixed_design',seed,pools[-1:],.01))
            anchor=float(baseline.at[(proto,month),'rate'])
            for name,netseed,bank,reg in arms:
                tag=months,name
                if tag not in memo:
                    torch.manual_seed(netseed); rg=np.random.default_rng(seed); mod=GM(x.shape[-1],True); opt=torch.optim.AdamW(mod.parameters(),lr=.002)
                    for k in range(420):
                        a,r=md.app(rg,bank,12); bag=x[a]
                        if k%2==0:
                            b,s=md.app(rg,bank,12); cut=np.rint(rg.beta(1,1,size=len(a))*a.shape[1]).astype(int)
                            mask=np.arange(a.shape[1])<cut[:,None]; bag=torch.where(torch.as_tensor(mask[...,None]),bag,x[b]); r=np.where(mask,y[a],y[b]).mean(1)
                        p,cka=mod(bag,True); loss=nn.functional.l1_loss(p,torch.tensor(r,dtype=p.dtype))+reg*cka
                        opt.zero_grad();loss.backward();opt.step()
                    memo[tag]=mod.eval()
                mod=memo[tag]
                with torch.no_grad():
                    a,r=ctl; pc=np.concatenate([mod(x[dd])[0].numpy() for dd in np.array_split(a,16)])
                    feat=torch.cat([mod.features(batch)[0] for batch in z.split(2048)]); rate=float(mod.head(feat.mean(0)))
                slope,intercept=np.polyfit(pc,r,1) if pc.std()>1e-6 else (0.,float(r.mean()))
                cal=float(np.clip(slope*rate+intercept,.001,.999)); control=float(abs(pc-r).mean())
                proposed=anchor+np.clip(.25*(rate-anchor),-.003,.003)
                for variant,t in [('raw',rate),('calibrated',cal),('rff_macro_cap',proposed)]:
                    rows.append(key|dict(method=name,variant=variant,training_months=';'.join(months),control_mae=control,cal_slope=slope,
                                         **evaluate(truth,md.reconcile(pcc,t,1),parts)))
            pd.DataFrame(rows).to_csv(out/'folds.csv',index=False);print(proto,month,flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True);run(a.out)
