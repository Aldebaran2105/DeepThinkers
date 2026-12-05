"""Summarize locked comparisons; no access to competition test data."""
import argparse
import json
from pathlib import Path

import pandas as pd


def main():
    p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);p.add_argument('--out',type=Path,required=True); a=p.parse_args()
    cfg=json.loads(Path('configs/v7.json').read_text()); parts=[]; stress=[]; folds=[]; pairs=[]; audit=None
    paths=sorted(a.run.glob('rolling-*.json'))+sorted(a.run.glob('embargo-*.json'))
    if len(paths)!=5: raise ValueError('Se requieren cinco folds completos')
    a.out.mkdir(parents=True)
    for f in paths:
        proto,month=f.stem.split('-',1); key=dict(protocol=proto,month=month); d=json.loads(f.read_text())
        ref=d['metrics'][0]['seed_mae']
        for m in d['metrics']:
            row=m.copy(); values=row.pop('seed_mae')
            folds.append(dict(**key,runtime_s=d['seconds'],**row))
            for i,(base,cur) in enumerate(zip(ref,values)):
                pairs.append(dict(**key,method=m['method'],partition_idx=i,delta=cur-base))
        parts.extend(dict(**key,**r) for r in d['partition'])
        stress.extend(dict(**key,**r) for r in d['stress'])
        if d['audit']: audit=d['audit']
    s=pd.DataFrame(stress); fs=pd.DataFrame(folds); pr=pd.DataFrame(parts); paired=pd.DataFrame(pairs)
    keys=['protocol','month','mode','seed','decision']
    merged=pr.merge(pr[pr.method.eq('v6')][keys+['mae6','mae14','mae20']],
                    on=keys,suffixes=('','_v6'),validate='many_to_one')
    merged['rank_flip_6_14']=(merged.mae6-merged.mae6_v6)*(merged.mae14-merged.mae14_v6)<0
    merged['rank_flip_6_20']=(merged.mae6-merged.mae6_v6)*(merged.mae20-merged.mae20_v6)<0
    quality=s[s.scenario.isin(['mask6_exact','income_half','block_ent','scale_income','outlier','unknown','mcar10'])]
    # Quality perturbations have equal row counts and lot counts across arms.
    fault=quality.groupby('method').mae.mean(); worst=quality.groupby('method').mae.max()
    master=fs[fs.protocol.eq('rolling')].pivot(index='method',columns='month',values='mae')
    master.columns=['MAE_Jun','MAE_Jul','MAE_Aug']; months=master.columns.tolist()
    master['mean_MAE']=master[months].mean(axis=1); master['worst_MAE']=master[months].max(axis=1)
    master['J']=master.mean_MAE+.25*master.worst_MAE
    master['normal_MAE']=master[['MAE_Jun','MAE_Aug']].mean(axis=1)
    master['oracle_MAE']=fs[fs.protocol.eq('rolling')].groupby('method').oracle_mae.mean()
    master['embargo_MAE']=fs[fs.protocol.eq('embargo')].groupby('method').mae.mean()
    master['quality_stress_MAE']=fault; master['quality_stress_worst']=worst
    ref=master.loc['v6']; master['J_diff_v6']=master.J-ref.J
    master['eligible']=(master.index.isin(['v7_simple','v7_full','guard_only'])
        &(master.J<=ref.J+cfg['selection_max_j_loss'])
        &(master.normal_MAE<=ref.normal_MAE+cfg['selection_max_normal_loss'])
        &(master.embargo_MAE<=ref.embargo_MAE+cfg['selection_max_embargo_loss'])
        &(master.quality_stress_MAE<=(1-cfg['selection_min_stress_improvement'])*ref.quality_stress_MAE))
    rank=master[master.eligible].sort_values('J')
    selected=str(rank.index[0]) if len(rank) else None
    # If none passes, freeze one operational challenger, explicitly not recommended for upload.
    challenger=str(master.loc[['v7_simple','v7_full','guard_only']].sort_values('J').index[0])
    decision=dict(selected=selected,challenger=challenger,thresholds={k:v for k,v in cfg.items() if k.startswith('selection_')})
    for name,d in [('experiment_master',master.reset_index()),('fold_metrics',fs),('stress',s),('paired',paired),('partition',merged)]:
        d.to_csv(a.out/(name+'.csv'),index=False,mode='x')
    (a.out/'decision.json').write_text(json.dumps(decision,indent=2),encoding='utf-8')
    (a.out/'audit.json').write_text(json.dumps(audit,indent=2),encoding='utf-8')
    print(master[['MAE_Jun','MAE_Jul','MAE_Aug','J','oracle_MAE','embargo_MAE','quality_stress_MAE','eligible']].round(3).to_string())
    print(decision)


if __name__=='__main__': main()
