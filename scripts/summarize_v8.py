"""Consolidate the hypothesis outcomes without evaluating the official portfolio."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import expit,logit


def main():
    p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    paths=sorted(a.run.glob('*-2025-*.json'))
    if len(paths)!=5: raise ValueError('Faltan checkpoints')
    rows=[]; anchors=[]; robustness=[]
    for f in paths:
        proto,month=f.stem.split('-',1); d=json.loads(f.read_text()); key=dict(protocol=proto,month=month)
        rows.extend(dict(**key,runtime_fold_s=d['runtime_s'],matrix_mb=d['matrix_mb'],**r) for r in d['metrics'])
        for name,r in d['diagnostics'].items():
            if not isinstance(r,dict) or 'strata' not in r: continue
            stats={c:np.average([g[c] for g in r['strata'] if g[c] is not None],weights=[g['weight'] for g in r['strata'] if g[c] is not None])
                   for c in ('sep_tv','curvature','min_tv','min_singular','em_gap','tv_y0','tv_y1')}
            for tol,limits in zip((.01,.02,.05),r['bounds']):
                anchors.append(dict(**key,partition=name,tolerance=tol,support=1-r['unsupported'],**stats,
                                    lower=limits[0] if limits else None,upper=limits[1] if limits else None))
        for scale,values in d['diagnostics']['bayes'].items():
            robustness.append(dict(**key,scale=float(scale),posterior_lo=values[0],posterior_median=values[1],posterior_hi=values[2]))
    df=pd.DataFrame(rows)
    df['error_pp']=100*(df.rate-df.actual_rate).abs(); df['bias_pp']=100*(df.rate-df.actual_rate)
    df['mae_excess']=df.mae-df.mae_lower_bound
    summary=[]
    for (h,m),d in df.groupby(['hypothesis','method']):
        r=d[d.protocol.eq('rolling')].set_index('month'); emb=d[d.protocol.eq('embargo')]
        summary.append(dict(hypothesis=h,method=m,jun=r.mae.get('2025-06'),jul=r.mae.get('2025-07'),aug=r.mae.get('2025-08'),
                            rolling_mean=r.mae.mean(),worst=r.mae.max(),J=r.mae.mean()+.25*r.mae.max(),embargo=emb.mae.mean(),
                            oracle=r.oracle_mae.mean(),macro_error_pp=r.error_pp.mean(),failures=int(d.mae.isna().sum()),
                            status={'baseline':'RETAINED','H1':'REJECTED','H4':'REJECTED','H5':'REJECTED','H6':'INCONCLUSIVE','H8':'ACCEPTED_DIAGNOSTIC'}[h]))
    prior=[];rng=np.random.default_rng(2026); u=rng.normal(logit(.2),.75,100000); err=rng.standard_t(4,len(u))
    for s in (.05,.15,.35):
        lo,med,hi=np.quantile(expit(u+s*err),[.05,.5,.95]);prior.append(dict(scale=s,prior_lo=lo,prior_median=med,prior_hi=hi))
    for h,m,s in [('H2','SEES','BLOCKED_BY_INFORMATION'),('H3','exact_window_recovery','BLOCKED_BY_INFORMATION'),
                  ('H7','centered_quadratic','REJECTED'),('H7','deep_quantification','BLOCKED_BY_INFORMATION')]:
        summary.append(dict(hypothesis=h,method=m,status=s))
    v6=pd.read_csv('experiments/v7-summary-v2/experiment_master.csv').set_index('method').loc['v6']
    summary.append(dict(hypothesis='baseline',method='v6_cached',jun=v6.MAE_Jun,jul=v6.MAE_Jul,aug=v6.MAE_Aug,
                        rolling_mean=v6.mean_MAE,worst=v6.worst_MAE,J=v6.J,embargo=v6.embargo_MAE,oracle=v6.oracle_MAE,status='REFERENCE'))
    a.out.mkdir(parents=True,exist_ok=True)
    for name,d in [('fold_metrics',df),('experiment_master',pd.DataFrame(summary)),('conditional_bounds',pd.DataFrame(anchors)),
                   ('prior_predictive',pd.DataFrame(prior)),('posterior_predictive',pd.DataFrame(robustness))]:
        d.to_csv(a.out/(name+'.csv'),mode='x',index=False)
    print(pd.DataFrame(summary)[['method','rolling_mean','J','embargo','oracle','status']].round(3).to_string(index=False))


if __name__=='__main__':main()
