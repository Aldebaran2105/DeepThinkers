"""Collect completed arms and compute a Pareto front without tuning fold weights."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,default=Path('experiments/acceleration')); p.add_argument('--out',type=Path); a=p.parse_args()
    out=a.out or a.root; out.mkdir(exist_ok=True,parents=True)
    folds=[]; times=[]
    branches=('bags','conditional','domains','gam','gmm','integration','joint-scores','micro','multiview','nuisance','quant','representation')
    for branch in branches:
        source=a.root/branch/'fold_metrics.csv'
        if not source.exists(): continue
        x=pd.read_csv(source); x['branch']=source.parent.name
        x['month']=x.month.astype(str).str[:7]; folds.append(x)
        t=source.with_name('runtime.csv')
        if t.exists(): times.append(pd.read_csv(t).assign(branch=source.parent.name))
    hist=pd.read_csv('experiments/autonomous/fold_metrics.csv')
    folds.append(hist.assign(branch='previous_autonomous',family='Referencia programa autónomo'))
    hist=pd.read_csv('experiments/v8/fold_metrics.csv')
    folds.append(hist.assign(branch='previous_v8',family=hist.hypothesis))
    hist=pd.read_csv('experiments/v7-summary-v2/fold_metrics.csv')
    folds.append(hist.loc[hist.method.eq('v6')].assign(branch='previous_v7',family='Referencia'))
    df=pd.concat(folds,ignore_index=True,sort=False)
    keys=['branch','method','protocol','month']
    if df.duplicated(keys).any():
        raise ValueError('Folds duplicados en el consolidado')
    df['bias_pp']=100*(df.rate-df.actual_rate); df['abs_error_pp']=df.bias_pp.abs()
    ref=df[(df.branch=='previous_autonomous')&(df.method=='v7')].set_index(['protocol','month'])
    anc=df.join(ref[['mae','oracle_mae']].rename(columns={'mae':'ref_mae','oracle_mae':'ref_oracle_mae'}),on=['protocol','month'])
    anc['delta_v7']=anc.mae-anc.ref_mae; anc['delta_oracle_v7']=anc.oracle_mae-anc.ref_oracle_mae
    rows=[]
    for (branch,name), d in anc.groupby(['branch','method']):
        roll=d[d.protocol=='rolling'].set_index('month'); em=d[d.protocol=='embargo']; n=roll.mae.count(); j=roll.mae.get('2025-07',np.nan)
        jun,aug=[roll.mae.get(m,np.nan) for m in ('2025-06','2025-08')]
        rows.append(dict(branch=branch,method=name,family=d['family'].iloc[0],jun=jun,jul=j,aug=aug,
            normal=(jun+aug)/2,rolling=roll.mae.mean() if n==3 else None,
            embargo=em.mae.mean() if em.mae.count()==2 else None,oracle=roll.oracle_mae.mean() if roll.oracle_mae.count()==3 else None,
            macro_pp=roll.abs_error_pp.mean() if n==3 else None,J=roll.mae.mean()+.25*roll.mae.max() if n==3 else None,
            folds=d.mae.count(),active_folds=(~d['fallback'].eq(True)).sum() if 'fallback' in d and d['fallback'].notna().any() else None))
    master=pd.DataFrame(rows)
    objectives=['normal','jul','embargo','oracle']; eligible=master.dropna(subset=objectives).copy(); v=eligible[objectives].to_numpy()
    front=np.array([not np.any(((v<=row+1e-8).all(axis=1))&((v<row-1e-8).any(axis=1))) for row in v])
    stress_runtime=a.root/'blend-stress'/'runtime.csv'
    if stress_runtime.exists(): times.append(pd.read_csv(stress_runtime).assign(branch='blend-stress',protocol='rolling',method='fold_total'))
    runs=pd.concat(times,ignore_index=True,sort=False) if times else pd.DataFrame()
    if not runs.empty:
        # Keep granular rows but flag which durations can be summed without double counting.
        runs['count_in_total']=runs['method'].eq('fold_total') | runs['stage'].eq('fold_total') | runs.branch.isin(['domains','representation'])
        runs['wall_seconds']=runs['seconds'].combine_first(runs['runtime_s'])
    products={'fold_metrics':anc,'experiment_master':master,'pareto_candidates':eligible.loc[front].sort_values('normal'),
              'runtime':runs}
    for filename,data in products.items(): data.to_csv(out/f'{filename}.csv',index=False,mode='x')


if __name__=='__main__': main()
