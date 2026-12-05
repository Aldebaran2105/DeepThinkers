"""Consolidate complete predictive panels; reject incomplete method histories."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd


def run(root, out):
    folds=[]; micro=[]; private=[]
    for name,relative in [('segment','segment'),('tabm','tabm'),('micro','micro'),('direct','direct/v2')]:
        path=root/relative
        for table,data in [('fold_metrics',folds),('micro_variance_analysis',micro),('private_evaluation_simulation',private)]:
            f=path/(table+'.csv')
            if f.exists(): data.append(pd.read_csv(f).assign(branch=name))
    f=pd.concat(folds,ignore_index=True); key=['branch','method']; assert not f.duplicated(key+['protocol','month']).any()
    complete=f.groupby(key).month.transform('size').eq(5); f=f.loc[complete].copy()
    assert len(f[f.branch.eq('segment')])>=60
    f['signed_pp']=100*(f.rate-f.actual_rate)
    prior=pd.read_csv('experiments/final_competitive_research/portfolio/fold_metrics.csv')
    base=f.query("branch=='segment' and method=='ebm_cap'").merge(prior.query("method=='ebm_cap'"),on=['protocol','month','method'])
    np.testing.assert_allclose(base.mae_x,base.mae_y,atol=1e-8,rtol=0)
    roll=f[f.protocol.eq('rolling')]; emb=f[f.protocol.eq('embargo')]
    cols={'rolling':roll,'embargo':emb,'normal':roll[roll.month.ne('2025-07')],'shock':roll[roll.month.eq('2025-07')]}
    summary=pd.DataFrame({k:x.groupby(key).mae.mean() for k,x in cols.items()})
    summary['oracle']=roll.groupby(key).oracle_mae.mean(); summary['macro_mae_pp']=roll.assign(err=roll.signed_pp.abs()).groupby(key).err.mean()
    p=pd.concat(private,ignore_index=True); observed=p[p.scenario.eq('observed')]; summary['private14_normal']=observed.query("protocol=='rolling' and month!='2025-07'").groupby(key).mae14.mean()
    s=pd.read_csv(root/'segment/stress.csv'); stress=s.pivot(index=['month','scenario'],columns='method',values='mae')
    summary['worst_stress_delta']=pd.Series({('segment',m):float((stress[m]-stress.ebm_cap).max()) for m in stress.columns})
    # Historical Pareto uses only mutually available metrics; stress evidence reported separately.
    eligible=summary.dropna(subset=['rolling','embargo','normal','shock','oracle']); objs=['rolling','embargo','normal','shock','oracle']
    eligible=eligible.loc[~eligible[objs].round(8).duplicated()]; vals=eligible[objs].to_numpy()
    mask=[not (((vals<=row+1e-9).all(1))&((vals<row-1e-9).any(1))).any() for row in vals]
    tables={'fold_metrics':f,'experiment_master':summary.reset_index(), 'pareto_candidates':eligible.loc[mask].reset_index(),
            'macro_error_analysis':f[['branch','method','protocol','month','rate','actual_rate','signed_pp']],
            'micro_variance_analysis':pd.concat(micro,ignore_index=True),'private_evaluation_simulation':p}
    cfg=Path('configs/final_competitive_research/delivery_selection.json'); frozen=json.loads(cfg.read_text())['sha256']
    old=json.loads(Path('artifacts/grand_final/v2/manifest.json').read_text())['verified_frozen_hashes']
    def h(path):
        with Path(path).open('rb') as handle: return hashlib.file_digest(handle,'sha256').hexdigest()
    for path,expected in (frozen|old).items(): assert h(path)==expected,path
    out.mkdir(parents=True)
    for n,x in tables.items(): x.to_csv(out/(n+'.csv'),index=False,mode='x')
    refs=set(root.rglob('*.csv')) | set(out.glob('*.csv')) | set(Path('scripts').glob('max_*.py')) | set(Path('configs/maximum_predictive').glob('*.json'))
    with (out/'manifest.json').open('x',encoding='utf-8') as handle:
        json.dump(dict(frozen_verified=len(frozen|old), hashes={p.as_posix():h(p) for p in sorted(refs)}),handle,indent=2)
    print(summary.round(4).to_string())


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True)
    args=ap.parse_args();run(args.root,args.out)
