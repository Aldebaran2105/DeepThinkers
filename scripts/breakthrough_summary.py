"""Aggregate historical and portfolio results. Writes only to a fresh directory."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from tadq.data import sha


def run(panel, gm, out):
    folds=pd.read_csv(panel/'folds.csv'); sims=pd.read_csv(panel/'paired_14.csv'); ctl=pd.read_csv(panel/'same_source_controls.csv')
    observed=folds.query("scenario=='observed'").copy(); key=['protocol','month','method','scenario']
    assert not folds.duplicated(key).any() and not sims.duplicated(key).any()
    assert observed.groupby('method').size().eq(5).all()
    assert folds.query("protocol=='rolling'").groupby('method').size().eq(21).all()
    assert folds[key].merge(sims[key],on=key,validate='one_to_one').shape[0]==len(folds)==len(sims)
    old=pd.read_csv('experiments/final_competitive_research/fold_metrics.csv')
    for current,oldkey,branch in [('ebm_cap','ebm_cap','portfolio'),('v6_frozen','v6','previous_v7'),('v7_frozen','v7','portfolio')]:
        f=observed[observed.method.eq(current)].merge(old.query('method==@oldkey and branch==@branch'),on=['protocol','month'])
        assert len(f)==5,current
        np.testing.assert_allclose(f.mae_x,f.mae_y,atol=1e-7,rtol=0)
    normal=observed.query("protocol=='rolling' and month!='2025-07'")
    summary=observed.pivot_table(index='method',columns='protocol',values='mae')
    summary['normal']=normal.groupby('method').mae.mean()
    summary['shock']=observed.query("protocol=='rolling' and month=='2025-07'").set_index('method').mae
    summary['oracle']=observed.query("protocol=='rolling'").groupby('method').oracle_mae.mean()
    for name,t in [('normal',sims.query("protocol=='rolling' and month!='2025-07' and scenario=='observed'")),
                   ('shock',sims.query("protocol=='rolling' and month=='2025-07' and scenario=='observed'")),
                   ('stress',sims.query("scenario!='observed'"))]:
        s=t.groupby('method'); summary[f'mae14_{name}']=s.mae14.mean(); summary[f'replace_{name}']=s.delta_replace_v6.mean()
    stress=folds.query("scenario!='observed'").pivot(index=['protocol','month','scenario'],columns='method',values='mae')
    summary['worst_stress_delta']=stress.sub(stress.ebm_cap,axis=0).max()
    summary['lower_stress']=stress.xs('low_demand',level='scenario').mean()
    summary['upper_stress']=stress.xs('shock_intercept',level='scenario').mean()
    scenario_groups={'normal':sims.query("protocol=='rolling' and scenario=='observed' and month!='2025-07'"),
                     'observed_shock':sims.query("protocol=='rolling' and scenario=='observed' and month=='2025-07'"),
                     'positive':sims.query("scenario in ['shock_intercept','top_shock']"),
                     'negative':sims.query("scenario=='low_demand'"),
                     'composition':sims.query("scenario=='covariate_mix'"),
                     'quality':sims.query("scenario in ['mask6_exact','mcar10']")}
    regimes=pd.DataFrame({k:v.groupby('method').delta_replace_v6.mean() for k,v in scenario_groups.items()})
    regimes['worst_regime_delta']=regimes.max(axis=1)
    # Where a tradeoff exists, solve the two-regime mixture crossing analytically.
    # This is sensitivity to an assumed probability, never fitted regime odds.
    for ref in ('observed_shock','positive'):
        good=regimes[ref]; bad=regimes['composition']; denom=bad-good
        regimes[f'break_even_composition_vs_{ref}']=(-good/denom.where(denom>0)).where((good<0)&(bad>0))
    # Same-month controls balanced over scores and splits: no pooling across score representations.
    control=ctl.melt(id_vars=['protocol','month','split','source_index','reference','truth'],value_vars=['rff','kde','sweep'],var_name='quantifier',value_name='estimate')
    control['absolute_error']=(control.estimate-control.truth).abs()
    csum=control.groupby(['quantifier','reference']).absolute_error.agg(['mean','median','count']).reset_index()
    neural=pd.read_csv(gm/'folds.csv'); assert neural.groupby('method').size().eq(5).all()
    nsum=neural.pivot_table(index='method',columns='protocol',values='mae')
    frozen=json.loads(Path('configs/final_competitive_research/delivery_selection.json').read_text())['sha256'] | json.loads(Path('artifacts/grand_final/v2/manifest.json').read_text())['verified_frozen_hashes']
    for path,ref in frozen.items(): assert sha(Path(path))==ref,path
    out.mkdir(parents=True)
    for n,t in [('master',summary.reset_index()),('replacement_regimes',regimes.reset_index()),('reference_control_summary',csum),('gm_summary',nsum.reset_index())]:
        t.to_csv(out/(n+'.csv'),index=False)
    inputs=[*panel.glob('*.csv'),*panel.glob('*.json'),*gm.glob('*.csv'),*out.glob('*.csv'),*Path('scripts').glob('breakthrough*.py'),Path('scripts/max_direct.py'),Path('tests/test_breakthrough.py')]
    identification=panel.parent/'identification.csv'
    if identification.exists(): inputs.append(identification)
    (out/'manifest.json').write_text(json.dumps(dict(frozen_hashes=frozen,sha256={p.as_posix():sha(p) for p in inputs}),indent=2))
    print(summary.round(3).to_string()); print(csum.round(4).to_string(index=False)); print(nsum.round(3).to_string())


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for item in ('panel','gm','out'): p.add_argument('--'+item,type=Path,required=True)
    a=p.parse_args(); run(a.panel,a.gm,a.out)
