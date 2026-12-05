"""Summarize paired portfolio and individual results without inferring on September."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from attack_research import POOL
from tadq.data import sha


def run(panel,gm,out):
    f=pd.read_csv(panel/'folds.csv'); p=pd.read_csv(panel/'portfolios.csv'); c=pd.read_csv(panel/'composition.csv')
    clean=f.query("scenario=='observed'")
    assert clean.groupby('method').size().eq(5).all()
    assert p.groupby(['protocol','month','scenario']).size().eq(56).all()
    assert not p.duplicated(['protocol','month','scenario','trio']).any()
    assert p.trio.nunique()==56 and set(clean.method)>=set(POOL)
    hist=pd.read_csv('experiments/predictive_breakthrough/summary/master.csv').set_index('method')
    individual=clean.pivot_table(index='method',columns='protocol',values='mae')
    individual['normal']=clean.query("protocol=='rolling' and month!='2025-07'").groupby('method').mae.mean()
    individual['july']=clean.query("protocol=='rolling' and month=='2025-07'").groupby('method').mae.mean()
    for k,j in [('ebm_cap','ebm_cap'),('v6','v6_frozen'),('v7','v7_frozen'),('seg_cap','seg_cap'),('confirmed','confirmed_0.5')]:
        np.testing.assert_allclose(individual.loc[k,['rolling','embargo']],hist.loc[j,['rolling','embargo']],atol=1e-7,rtol=0)
    groups={'normal':"protocol=='rolling' and scenario=='observed' and month!='2025-07'",'july':"protocol=='rolling' and scenario=='observed' and month=='2025-07'",
            'embargo':"protocol=='embargo' and scenario=='observed'",'positive':"scenario in ['shock_intercept','top_shock']",'negative':"scenario=='low_demand'",
            'composition_light':"scenario in ['score_1.25','score_1.5','card_1.25','card_1.5']",'composition_heavy':"scenario in ['score_2','score_3','card_2','card_3']",
            'quality':"scenario in ['mask6_exact','mcar10']"}
    regimes=pd.DataFrame({k:p.query(v).groupby('trio').delta.mean() for k,v in groups.items()}); regimes['worst']=regimes.max(axis=1)
    # Contrast oracle coverage with a policy that cannot choose after observing the outcome.
    # Uniform pre-choice is an illustrative fixed policy, not a Kaggle rule.
    lookup=f.set_index(['protocol','month','scenario','method']).mae14
    fixed=p.copy()
    def prechoice(row):
        key=(row.protocol,row.month,row.scenario)
        return np.mean([lookup[(*key,k)] for k in row.trio.split('+')])
    fixed['uniform_prechoice_mae14']=[prechoice(r) for r in fixed.itertuples(index=False)]
    fixed['selection_advantage']=fixed.uniform_prechoice_mae14-fixed.mae14
    profiles=[]
    # Aggregate scenario groups, not arbitrary numbers of pseudo-lots. Weights are illustrative, never estimates.
    for j in (0,.1,.25):
        for comp in (0,.05,.2,.4):
            for neg in (0,.05,.2):
                normal=1-j-comp-neg
                if normal<0:continue
                for comp_reg in ('composition_light','composition_heavy'):
                    val=normal*regimes.normal+j*regimes.july+comp*regimes[comp_reg]+neg*regimes.negative
                    for trio,d in val.items(): profiles.append(dict(trio=trio,w_normal=normal,w_july=j,w_composition=comp,w_negative=neg,composition=comp_reg,delta=d))
    # Diagnostic stress equivalent of a convex model mixture is not an actual submitted portfolio.
    raw=pd.read_csv(gm/'folds.csv'); assert raw.query("method=='reproduction' and variant=='raw'").shape[0]==5
    gm_summary=raw.pivot_table(index=['method','variant'],columns='protocol',values='mae')
    old=pd.read_csv('experiments/predictive_breakthrough/gm/folds.csv').query("method=='full_cka_mix'")
    rr=raw.query("method=='reproduction' and variant=='raw'").merge(old,on=['protocol','month'],validate='one_to_one')
    np.testing.assert_allclose(rr.mae_x,rr.mae_y,rtol=0,atol=1e-7)
    lock=Path('configs/final_predictive_attack/seg_cap.json'); expected=json.loads(lock.read_text())['sha256']; assert all(sha(Path(k))==v for k,v in expected.items())
    path=Path('artifacts/FINAL_PREDICTIVE_ATTACK_UPLOAD/DeepThinkers_RFF_Segmented.csv')
    assert sha(path)==json.loads(Path('artifacts/final_predictive_attack/replica-a/manifest.json').read_text())['csv_sha256']
    out.mkdir(parents=True)
    for n,t in [('individual',individual.reset_index()),('regimes',regimes.reset_index()),('weight_sensitivity',pd.DataFrame(profiles)),('gm_summary',gm_summary.reset_index()),('fixed_policy_comparison',fixed)]:
        t.to_csv(out/(n+'.csv'),index=False)
    paths=[lock, path, *panel.glob('*.csv'), *gm.glob('*.csv'), *out.glob('*.csv'),*Path('scripts').glob('attack_*.py'),Path('configs/final_predictive_attack/research.json')]
    (out/'manifest.json').write_text(json.dumps({k.as_posix():sha(k) for k in paths},indent=2))
    print(individual.round(3).to_string());print(regimes.loc[['ebm_cap+v7+v6','ebm_cap+v7+seg_cap','ebm_cap+v6+seg_cap']].round(3).to_string());print(gm_summary.round(3).to_string())


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('panel','gm','out'):p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args();run(a.panel,a.gm,a.out)
