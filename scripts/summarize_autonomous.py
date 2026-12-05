"""Export aggregate fold data, paired deltas and the hypothesis matrix."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--run',type=Path,required=True); ap.add_argument('--out',type=Path,required=True)
    a=ap.parse_args(); paths=sorted(a.run.glob('*-2025-*.json'))
    if len(paths)!=5: raise ValueError('Se requieren cinco checkpoints')
    all_folds=[]; moments=[]; stress=[]; regions=[]; paired=[]
    for f in paths:
        protocol,month=f.stem.split('-',1); d=json.loads(f.read_text()); key=dict(protocol=protocol,month=month)
        base=d['metrics']['v7']
        for name,m in d['metrics'].items():
            all_folds.append(dict(**key,method=name,**m,delta_mae=m['mae']-base['mae'],
                delta_oracle=m['oracle_mae']-base['oracle_mae'],error_pp=m['abs_rate_error']*100,
                fixed_total_headroom=max(0.,m['mae']-m['mae_lower_bound'])))
        moments.extend(dict(**key,**m) for m in d['moments'])
        for s in d['stress']:
            for name,mae in s['mae'].items():
                stress.append(dict(**key,scenario=s['scenario'],weight=s['weight'],method=name,mae=mae,
                                   regret=s['regret'][name],delta=s['mae'][name]-s['mae']['v7']))
        for r in d['contamination']:
            bounds=r['total'] or [None,None]
            regions.append(dict(**key,eps=r['eps'],lower=bounds[0],upper=bounds[1],
                required_18=d['eps_required']['0.18'],required_20=d['eps_required']['0.2'],
                required_28=d['eps_required']['0.28']))
    df=pd.DataFrame(all_folds); s=pd.DataFrame(stress); rows=[]
    for name,g in df.groupby('method'):
        roll=g[g.protocol=='rolling'].set_index('month'); emb=g[g.protocol=='embargo']; st=s[s.method==name]
        rows.append(dict(method=name,jun=roll.mae.get('2025-06'),jul=roll.mae.get('2025-07'),aug=roll.mae.get('2025-08'),
            rolling=roll.mae.mean(),worst=roll.mae.max(),J=roll.mae.mean()+.25*roll.mae.max(),embargo=emb.mae.mean(),
            oracle=roll.oracle_mae.mean(),embargo_oracle=emb.oracle_mae.mean(),error_pp=roll.error_pp.mean(),
            embargo_error_pp=emb.error_pp.mean(),stress=st.mae.mean(),stress_regret=st.regret.mean(),
            status='REFERENCE' if name=='v7' else 'NOT_PROMOTED'))
    v6=pd.read_csv('experiments/v7-summary-v2/experiment_master.csv').query("method=='v6'").iloc[0]
    rows.append(dict(method='v6_previo',jun=v6.MAE_Jun,jul=v6.MAE_Jul,aug=v6.MAE_Aug,rolling=v6.mean_MAE,
        worst=v6.worst_MAE,J=v6.J,embargo=v6.embargo_MAE,oracle=v6.oracle_MAE,status='REFERENCE'))
    # Stress scope differs from the previous quality panel, so leave its v6 cell null.
    a.out.mkdir(parents=True,exist_ok=True)
    for name,tab in [('experiment_master',pd.DataFrame(rows)),('fold_metrics',df),('moments',pd.DataFrame(moments)),
                     ('contamination',pd.DataFrame(regions)),('stress',s)]:
        tab.to_csv(a.out/f'{name}.csv',index=False,mode='x')


if __name__=='__main__': main()
