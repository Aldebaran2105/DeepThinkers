"""Exact small-portfolio conditional counts; also check the centered-loss identity."""
import argparse
import json
from pathlib import Path

import numpy as np

from tadq.evaluation import reconcile


def conditional_lot(p, other, total):
    def pmf(values):
        a=np.array([1.])
        for q in values: a=np.convolve(a,[1-q,q])
        return a
    a,b=pmf(p),pmf(other)
    j=total-np.arange(len(a)); use=(j>=0)&(j<len(b))
    out=np.zeros(len(a)); out[use]=a[use]*b[j[use]]
    return out/out.sum()


def experiment():
    rng=np.random.default_rng(2026); rows=[]
    for n in (100,500,1000):
        for spread in (.5,1.5):
            for delta in (-.07,.07):
                z=rng.normal(-1.5,spread,n); p=1/(1+np.exp(-z)); total=round(n*(p.mean()+delta))
                til=reconcile(p,total/n,1); m=n//10; t=np.arange(m+1)
                a=conditional_lot(p[:m],p[m:],total); b=conditional_lot(til[:m],til[m:],total)
                assert np.max(abs(a-b))<1e-12
                med=np.searchsorted(np.cumsum(a),.5); pred=np.rint(til[:m].sum())
                rows.append(dict(n=n,spread=spread,delta=delta,conditional_mean=float(t@a),tilted_mean=float(til[:m].sum()),
                                 regret=float((abs(t-pred)-abs(t-med))@a)))
    r=rng.normal(size=100);r-=r.mean(); theory=20*80/99*(r@r/100)
    rm=np.array([r[rng.choice(100,20,replace=False)].sum() for _ in range(20000)])
    sq=rm**2
    return dict(conditioned=rows,centered_loss_theory=theory,mc_mean=sq.mean(),mc_se=sq.std(ddof=1)/np.sqrt(len(sq)))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    d=experiment()
    with a.out.open('x',encoding='utf-8') as f: json.dump(d,f,indent=2)
    print('max_regret',max(r['regret'] for r in d['conditioned']),'variance',d['centered_loss_theory'],d['mc_mean'],d['mc_se'])
