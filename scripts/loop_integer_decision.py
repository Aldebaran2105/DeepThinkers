"""Compare integer decisions without changing the frozen scorer or its macro."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from scipy.fft import irfft, next_fast_len, rfft

from autonomous_loop import before_stop
from max_segment import CONFIGS, DATA, DATE, Y, fit, infer, load, stress_cases
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits


def poisson_pmf(p):
    if len(p)==0:return np.array([1.])
    laws=np.stack((1-p,p),axis=1)
    while len(laws)>1:
        pairs=len(laws)//2; width=laws.shape[1]; size=2*width-1
        if width<=9:
            merged=np.zeros((pairs,size))
            for k in range(width):
                merged[:,k:k+width]+=laws[:2*pairs:2,k,None]*laws[1:2*pairs:2]
        else:
            n=next_fast_len(size,real=True)
            merged=irfft(rfft(laws[:2*pairs:2],n=n)*rfft(laws[1:2*pairs:2],n=n),n=n)[:,:size]
        if len(laws)%2:
            merged=np.vstack((merged,np.pad(laws[-1],(0,width-1))))
        laws=merged
    out=np.maximum(laws[0,:len(p)+1],0)
    return out/out.sum()


def decisions(p,lot):
    k=int(lot.max())+1
    sizes=np.bincount(lot,minlength=k); mean=aggregate(p,lot,k); floor=np.floor(mean).astype(int)
    baseline=round_counts(mean,sizes); potential=np.full(k,np.inf)
    for i in range(k):
        if floor[i]<sizes[i] and mean[i]-floor[i]>1e-12:
            potential[i]=2*poisson_pmf(p[lot==i])[:floor[i]+1].sum()-1
    marginal=floor+(potential<0); coherent=floor.copy()
    need=int(baseline.sum()-floor.sum()); order=np.argsort(potential,kind='stable')[:need]
    assert np.isfinite(potential[order]).all()
    coherent[order]+=1
    expected_gain=float(np.where(coherent!=baseline,(baseline-coherent)*np.where(np.isfinite(potential),potential,0),0).sum()/k)
    assert expected_gain>=-1e-12 and coherent.sum()==baseline.sum()
    return {'restos':baseline,'median_exact':marginal,'coherent_exact':coherent},expected_gain


def run(out):
    before_stop()
    sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))
    screen,v7,fr,views,ebm=[json.loads(p.read_text()) for p in CONFIGS]; df,fields=load(DATA)
    assert set(df[DATE].dt.strftime('%Y-%m'))=={'2025-05','2025-06','2025-07','2025-08'}
    stress=json.loads(Path('configs/final_predictive_attack/research.json').read_text()); rows=[]
    for proto in ('rolling','embargo'):
        for month,i,j in splits(df[DATE],proto):
            before_stop()
            tr,va=df.loc[i],df.loc[j]; y=va[Y].to_numpy(); X=va.drop(columns=Y)
            b=fit(tr,fields,v7,views['views'],ebm,fr['seed']); bank,_=infer(b,X,screen); p=bank['ebm_cap']
            # Stress cases are fixed; 128 paired partitions for the observed case and
            # the archived 20-lot partition seeds for the oracle and stress.
            cases=[('observed',p,y),('oracle',reconcile(p,y.mean(),1),y)]
            for n,f,q,_,_ in stress_cases(va,y,bank['v7'],fields,fr['seed']):
                if n in ('low_demand','shock_intercept'):cases.append((n,p,q))
                if n in ('covariate_mix','mask6_exact'):cases.append((n,infer(b,f.drop(columns=Y),screen)[0]['ebm_cap'],q))
            for scenario, prob, actual in cases:
                sets=[('fold',fr['partition_seeds'])]
                if scenario=='observed':sets.append(('paired',range(stress['seed_start'],stress['seed_start']+stress['partitions'])))
                for sample,seeds in sets:
                    for seed,lot,order in partitions(len(y),20,seeds):
                        before_stop()
                        fitted,gain=decisions(prob,lot); truth=aggregate(actual,lot,20)
                        for method,count in fitted.items():
                            e=count-truth
                            rows.append(dict(protocol=proto,month=month,scenario=scenario,seed=seed,sample=sample,method=method,
                                             mae=np.abs(e).mean(),mae14=np.abs(e[order[:14]]).mean(),signed_counts=e.mean(),
                                             diff_count_lots=np.sum(count!=fitted['restos']),expected_coherent_gain=gain))
            pd.DataFrame(rows).to_csv(out/'integer.csv',index=False)
            print(proto,month,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(); args.out.mkdir(parents=True); run(args.out)
