"""Consolidate completed experiments; never selects or reads official X."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,required=True); p.add_argument('--out',type=Path,required=True); a=p.parse_args(); a.out.mkdir(parents=True,exist_ok=True)
    tables=[]
    for f in sorted(a.root.glob('*/fold_metrics.csv')):
        if f.parent.name in ('transport','convex','dr','portfolio','micro'):
            t=pd.read_csv(f); t['branch']=f.parent.name; tables.append(t)
    old=pd.read_csv('experiments/multisource/signed_errors.csv'); t=old[(old.method.isin(['v6','attention_views','rff10'])) & old.branch.isin(['previous_v7','multiview','multisource'])]; tables.append(t)
    folds=pd.concat(tables,ignore_index=True); folds['month']=folds.month.astype(str).str[:7]
    sims=pd.read_csv(a.root/'portfolio/competitive_score_distribution.csv')
    normal=sims[sims.scenario=='observed']; levels=sims[sims.scenario.str.startswith('level_')].groupby(['scenario','method'])['mean'].mean().unstack()
    regrets=levels.sub(levels.min(axis=1),axis=0)
    rows=[]; sigs={}
    for (branch,method),x in folds.groupby(['branch','method']):
        rr=x[x.protocol=='rolling'].set_index('month'); ee=x[x.protocol=='embargo']; n=rr.mae.count()
        if rr.index.duplicated().any(): raise ValueError((branch,method))
        j=rr.mae.get('2025-07',np.nan); jun=rr.mae.get('2025-06',np.nan); aug=rr.mae.get('2025-08',np.nan)
        c=normal[(normal.method==method)&(normal.month!='2025-07')] if branch=='portfolio' else normal.iloc[:0]
        wl=levels[method].max() if branch=='portfolio' and method in levels else None
        rg=regrets[method].max() if branch=='portfolio' and method in regrets else None
        rows.append(dict(branch=branch,method=method,jun=jun,jul=j,aug=aug,rolling=rr.mae.mean() if n==3 else None,
                         embargo=ee.mae.mean() if ee.mae.count()==2 else None,normal=(jun+aug)/2,oracle=rr.oracle_mae.mean() if rr.oracle_mae.count()==3 else None,
                         J=rr.mae.mean()+.25*rr.mae.max() if n==3 else None,macro_pp=(100*(rr.rate-rr.actual_rate).abs()).mean(),
                         worst_level=wl,worst_regret=rg,lt_15_normal=c['lt_15'].mean(),lt_16_normal=c['lt_16.166666'].mean(),folds=x.mae.count()))
        sigs[branch,method]=tuple(np.round(x.sort_values(['protocol','month'])[['mae','rate','oracle_mae']].to_numpy().ravel(),9))
    m=pd.DataFrame(rows); objs=['normal','jul','embargo','oracle']; eligible=m[m.folds.eq(5)].dropna(subset=objs).copy()
    eligible['signature']=[sigs[r.branch,r.method] for r in eligible.itertuples()]; eligible=eligible.sort_values('branch',key=lambda c:c.ne('portfolio')).drop_duplicates('signature').drop(columns='signature')
    v=eligible[objs].to_numpy(); mask=[not (((v<=r+1e-8).all(axis=1))&((v<r-1e-8).any(axis=1))).any() for r in v]
    levels=levels.reindex(['level_-0.10','level_-0.03','level_+0.00','level_+0.03','level_+0.10'])
    region=[]
    for i in range(11):
        for j in range(11-i):
            down,up=i/10,j/10; central=1-down-up; score=np.array([down/2,down/2,central,up/2,up/2])@levels.to_numpy()
            best=score.min()
            region.extend(dict(down=down,normal=central,up=up,method=k,expected_mae=best)
                          for k,v in zip(levels.columns,score) if np.isclose(v,best,rtol=0,atol=1e-8))
    for name,x in [('fold_metrics',folds),('experiment_master',m),('competitive_score_distribution',sims),('pareto_candidates',eligible.loc[mask]),('loss_scenarios',levels.reset_index()),('regret_scenarios',regrets.reset_index()),('decision_regions',pd.DataFrame(region))]:
        x.to_csv(a.out/(name+'.csv'),mode='x',index=False)


if __name__=='__main__': main()
